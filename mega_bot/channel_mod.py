"""Channel / discussion comment moderation for MEGA BOT.

Bale API limitations: full channel-comment APIs may be incomplete.
We store per-channel settings and enforce filters when the bot receives
messages in a chat marked as a managed channel discussion (or the channel itself
if updates are delivered).
"""
from __future__ import annotations

import logging
import re
import time
from typing import Any

from .anti_abuse import detect_links, detect_advertisement
from .profanity import contains_profanity

log = logging.getLogger(__name__)


class ChannelMod:
    def __init__(self, bot: Any) -> None:
        self.bot = bot
        self.db = bot.db
        self.api = bot.api
        self._recent: dict[tuple[int, int], list[str]] = {}

    async def ensure_tables(self) -> None:
        await self.db.pool.execute(
            """
            CREATE TABLE IF NOT EXISTS channel_moderation_settings (
              channel_id BIGINT PRIMARY KEY,
              enabled BOOLEAN NOT NULL DEFAULT FALSE,
              filter_ads BOOLEAN NOT NULL DEFAULT TRUE,
              filter_links BOOLEAN NOT NULL DEFAULT TRUE,
              filter_spam BOOLEAN NOT NULL DEFAULT TRUE,
              filter_duplicate BOOLEAN NOT NULL DEFAULT TRUE,
              filter_profanity BOOLEAN NOT NULL DEFAULT TRUE,
              banned_words TEXT NOT NULL DEFAULT '',
              updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            );
            CREATE TABLE IF NOT EXISTS channel_moderation_logs (
              id BIGSERIAL PRIMARY KEY,
              channel_id BIGINT NOT NULL,
              user_id BIGINT,
              reason TEXT NOT NULL,
              snippet TEXT,
              created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            );
            """
        )

    async def get_settings(self, channel_id: int) -> dict:
        await self.ensure_tables()
        row = await self.db.pool.fetchrow(
            "SELECT * FROM channel_moderation_settings WHERE channel_id=$1", int(channel_id)
        )
        if not row:
            return {
                "channel_id": int(channel_id),
                "enabled": False,
                "filter_ads": True,
                "filter_links": True,
                "filter_spam": True,
                "filter_duplicate": True,
                "filter_profanity": True,
                "banned_words": "",
            }
        return dict(row)

    async def toggle_flag(self, channel_id: int, flag: str) -> dict:
        st = await self.get_settings(channel_id)
        if flag == "enabled":
            st["enabled"] = not bool(st.get("enabled"))
        elif flag in st and flag.startswith("filter_"):
            st[flag] = not bool(st.get(flag))
        await self.db.pool.execute(
            """
            INSERT INTO channel_moderation_settings
              (channel_id, enabled, filter_ads, filter_links, filter_spam, filter_duplicate, filter_profanity, banned_words, updated_at)
            VALUES ($1,$2,$3,$4,$5,$6,$7,$8,NOW())
            ON CONFLICT (channel_id) DO UPDATE SET
              enabled=EXCLUDED.enabled,
              filter_ads=EXCLUDED.filter_ads,
              filter_links=EXCLUDED.filter_links,
              filter_spam=EXCLUDED.filter_spam,
              filter_duplicate=EXCLUDED.filter_duplicate,
              filter_profanity=EXCLUDED.filter_profanity,
              banned_words=EXCLUDED.banned_words,
              updated_at=NOW()
            """,
            int(channel_id),
            bool(st["enabled"]),
            bool(st["filter_ads"]),
            bool(st["filter_links"]),
            bool(st["filter_spam"]),
            bool(st["filter_duplicate"]),
            bool(st["filter_profanity"]),
            str(st.get("banned_words") or ""),
        )
        return await self.get_settings(channel_id)

    def panel_kb(self, channel_id: int, st: dict) -> dict:
        from .keyboards import inline

        def m(flag: str, label: str) -> tuple:
            on = bool(st.get(flag))
            return (f"{'🟢' if on else '🔴'} {label}", f"chmod:tog:{channel_id}:{flag}")

        return inline([
            [m("enabled", "وضعیت مدیریت کامنت")],
            [m("filter_ads", "فیلتر تبلیغات")],
            [m("filter_links", "فیلتر لینک‌ها")],
            [m("filter_spam", "فیلتر اسپم")],
            [m("filter_duplicate", "فیلتر پیام تکراری")],
            [m("filter_profanity", "فیلتر کلمات ممنوعه")],
            [("📋 گزارش تخلفات", f"chmod:logs:{channel_id}")],
            [("✖️ بستن", "close")],
        ])

    async def show_panel(self, chat_id: int, channel_id: int) -> None:
        st = await self.get_settings(channel_id)
        text = (
            "💬 مدیریت کامنت کانال\n\n"
            f"کانال/چت: `{channel_id}`\n"
            "تنظیمات فقط روی همین شناسه اعمال می‌شود.\n\n"
            "⚠️ اگر API بله کامنت کانال را به ربات تحویل ندهد، فیلترها فقط روی پیام‌های "
            "دریافتی واقعی اعمال می‌شوند."
        )
        await self.bot.safe_send(chat_id, text, self.panel_kb(channel_id, st), parse_mode="Markdown")

    async def check_message(self, chat_id: int, uid: int, text: str, msg: dict) -> str | None:
        """Return reason if should delete, else None."""
        st = await self.get_settings(chat_id)
        if not st.get("enabled"):
            return None
        t = text or msg.get("caption") or ""
        if st.get("filter_links"):
            try:
                if detect_links(t).hit or detect_links(msg.get("caption") or "").hit:
                    return "لینک"
            except Exception:
                pass
        if st.get("filter_ads"):
            try:
                if detect_advertisement(t).hit:
                    return "تبلیغ"
            except Exception:
                pass
        if st.get("filter_profanity"):
            words = [w.strip() for w in str(st.get("banned_words") or "").split(",") if w.strip()]
            low = t.lower()
            if any(w.lower() in low for w in words) or contains_profanity(t):
                return "کلمه ممنوع"
        if st.get("filter_duplicate") and t.strip():
            key = (int(chat_id), int(uid))
            bucket = self._recent.setdefault(key, [])
            norm = re.sub(r"\s+", " ", t.strip().lower())
            if norm in bucket[-5:]:
                return "پیام تکراری"
            bucket.append(norm)
            if len(bucket) > 20:
                self._recent[key] = bucket[-20:]
        if st.get("filter_spam") and t:
            if len(t) > 800 or (len(set(t)) < 4 and len(t) > 20):
                return "اسپم"
        return None

    async def log_violation(self, channel_id: int, user_id: int, reason: str, snippet: str) -> None:
        await self.ensure_tables()
        await self.db.pool.execute(
            """
            INSERT INTO channel_moderation_logs (channel_id, user_id, reason, snippet)
            VALUES ($1,$2,$3,$4)
            """,
            int(channel_id), int(user_id), reason, (snippet or "")[:200],
        )

    async def handle_callback(self, query: dict) -> bool:
        data = (query.get("data") or "").strip()
        if not data.startswith("chmod:"):
            return False
        from config import OWNER_ID
        uid = int((query.get("from") or {}).get("id") or 0)
        cb = query.get("id")
        message = query.get("message") or {}
        chat_id = int((message.get("chat") or {}).get("id") or 0)
        mid = int(message.get("message_id") or 0)
        parts = data.split(":")
        # chmod:tog:CHANNEL:flag
        if parts[1] == "tog" and len(parts) >= 4:
            cid = int(parts[2])
            # only owner or chat admin of that channel
            if uid != int(OWNER_ID):
                try:
                    if not await self.bot._is_chat_admin(cid, uid):
                        await self.bot._cb_alert(cb, "⛔ فقط مدیر کانال یا مالک.")
                        return True
                except Exception:
                    await self.bot._cb_alert(cb, "⛔ مجاز نیستید.")
                    return True
            st = await self.toggle_flag(cid, parts[3])
            await self.bot._cb_ack(cb)
            await self.bot.safe_edit(
                chat_id, mid,
                f"💬 مدیریت کامنت کانال `{cid}`",
                self.panel_kb(cid, st),
            )
            return True
        if parts[1] == "logs" and len(parts) >= 3:
            cid = int(parts[2])
            rows = await self.db.pool.fetch(
                """
                SELECT reason, user_id, snippet, created_at FROM channel_moderation_logs
                WHERE channel_id=$1 ORDER BY id DESC LIMIT 15
                """,
                cid,
            )
            lines = [f"📋 گزارش تخلفات کانال {cid}", ""]
            if not rows:
                lines.append("موردی ثبت نشده.")
            else:
                for r in rows:
                    lines.append(f"• {r['reason']} | uid={r['user_id']} | {(r['snippet'] or '')[:40]}")
            await self.bot._cb_ack(cb)
            await self.bot.safe_send(chat_id, "\n".join(lines), parse_mode=None)
            return True
        await self.bot._cb_ack(cb)
        return True
