"""Owner log notification settings for MEGA BOT."""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any
from zoneinfo import ZoneInfo

from config import OWNER_ID

log = logging.getLogger(__name__)
TEHRAN = ZoneInfo("Asia/Tehran")

KEYS = (
    ("user_new", "👤 کاربر جدید"),
    ("group_new", "👥 گروه جدید"),
    ("spy_start", "🕵️ بازی جاسوس"),
    ("gif_made", "🎞 ساخت GIF"),
    ("anon_msg", "📨 پیام ناشناس"),
)

DEFAULTS = {k: True for k, _ in KEYS}


class OwnerLogs:
    def __init__(self, bot: Any) -> None:
        self.bot = bot
        self.db = bot.db

    async def ensure_tables(self) -> None:
        await self.db.pool.execute(
            """
            CREATE TABLE IF NOT EXISTS owner_log_settings (
              setting_key TEXT PRIMARY KEY,
              enabled BOOLEAN NOT NULL DEFAULT TRUE,
              updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            );
            CREATE TABLE IF NOT EXISTS owner_log_seen (
              kind TEXT NOT NULL,
              ref_id TEXT NOT NULL,
              created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
              PRIMARY KEY (kind, ref_id)
            );
            """
        )
        for k, _ in KEYS:
            await self.db.pool.execute(
                """
                INSERT INTO owner_log_settings (setting_key, enabled)
                VALUES ($1, TRUE) ON CONFLICT DO NOTHING
                """,
                k,
            )

    async def is_enabled(self, key: str) -> bool:
        await self.ensure_tables()
        row = await self.db.pool.fetchrow(
            "SELECT enabled FROM owner_log_settings WHERE setting_key=$1", key
        )
        if not row:
            return bool(DEFAULTS.get(key, True))
        return bool(row["enabled"])

    async def toggle(self, key: str) -> bool:
        await self.ensure_tables()
        cur = await self.is_enabled(key)
        newv = not cur
        await self.db.pool.execute(
            """
            INSERT INTO owner_log_settings (setting_key, enabled, updated_at)
            VALUES ($1,$2,NOW())
            ON CONFLICT (setting_key) DO UPDATE SET enabled=$2, updated_at=NOW()
            """,
            key, newv,
        )
        return newv

    async def panel_text_kb(self) -> tuple[str, dict]:
        await self.ensure_tables()
        lines = ["📋 لاگ‌ها", "هر مورد را جداگانه روشن یا خاموش کنید:", ""]
        rows = []
        for key, label in KEYS:
            on = await self.is_enabled(key)
            mark = "🟢 فعال" if on else "🔴 غیرفعال"
            lines.append(f"{label}: {mark}")
            rows.append([(f"{label} — {'خاموش' if on else 'روشن'}", f"olog:tog:{key}")])
        rows.append([("↩️ بازگشت به /owner", "admin:page:0"), ("✖️ بستن", "close")])
        from .keyboards import inline
        return "\n".join(lines), inline(rows)

    async def _once(self, kind: str, ref: str) -> bool:
        """Return True if first time (should notify)."""
        await self.ensure_tables()
        try:
            await self.db.pool.execute(
                "INSERT INTO owner_log_seen (kind, ref_id) VALUES ($1,$2)",
                kind, str(ref),
            )
            return True
        except Exception:
            return False

    async def _send(self, text: str) -> None:
        if not OWNER_ID:
            return
        try:
            await self.bot.safe_send(int(OWNER_ID), text, parse_mode=None, skip_ad=True, permanent=True)
        except Exception:
            log.exception("owner log send")

    async def notify_new_user(self, user: dict) -> None:
        if not await self.is_enabled("user_new"):
            return
        uid = int(user.get("id") or user.get("user_id") or 0)
        if not uid or not await self._once("user_new", str(uid)):
            return
        name = (user.get("first_name") or "").strip() or "—"
        un = (user.get("username") or "").strip()
        uname = f"@{un}" if un else "—"
        now = datetime.now(TEHRAN).strftime("%Y-%m-%d %H:%M")
        await self._send(
            f"👤 کاربر جدید\n"
            f"شناسه: {uid}\n"
            f"نام: {name}\n"
            f"یوزرنیم: {uname}\n"
            f"زمان: {now}"
        )

    async def notify_new_group(self, chat: dict) -> None:
        if not await self.is_enabled("group_new"):
            return
        cid = int(chat.get("id") or 0)
        if not cid or not await self._once("group_new", str(cid)):
            return
        title = (chat.get("title") or "").strip() or "—"
        now = datetime.now(TEHRAN).strftime("%Y-%m-%d %H:%M")
        await self._send(
            f"👥 گروه جدید\n"
            f"شناسه: {cid}\n"
            f"نام: {title}\n"
            f"زمان: {now}"
        )

    async def notify_spy_start(self, user_label: str, group_label: str) -> None:
        if not await self.is_enabled("spy_start"):
            return
        await self._send(
            "🕵️ شروع بازی جاسوس\n\n"
            f"👤 کاربر: {user_label}\n"
            f"👥 گروه: {group_label}\n\n"
            f"کاربر {user_label} در گروه {group_label} بازی جاسوس را استارت کرد."
        )

    async def notify_gif(self, user_label: str) -> None:
        if not await self.is_enabled("gif_made"):
            return
        now = datetime.now(TEHRAN).strftime("%Y-%m-%d %H:%M")
        await self._send(
            f"🎞 یک GIF جدید ساخته شد.\n\n👤 سازنده: {user_label}\nزمان ساخت: {now}"
        )

    async def notify_anon_message(
        self, sender_id: int, recipient_id: int, content_type: str, content: str
    ) -> None:
        if not await self.is_enabled("anon_msg"):
            return
        type_fa = {
            "text": "متن",
            "photo": "عکس",
            "video": "فیلم",
            "animation": "گیف",
            "voice": "ویس",
            "audio": "صوت",
            "document": "فایل",
            "sticker": "استیکر",
        }.get(content_type, content_type)
        body = content if content_type == "text" else type_fa
        now = datetime.now(TEHRAN).strftime("%Y-%m-%d %H:%M")
        await self._send(
            "📨 پیام ناشناس\n"
            f"فرستنده: {sender_id}\n"
            f"گیرنده: {recipient_id}\n"
            f"زمان: {now}\n"
            f"نوع: {type_fa}\n"
            f"محتوا: {body[:3500]}"
        )

    async def handle_callback(self, query: dict) -> bool:
        data = (query.get("data") or "").strip()
        if not data.startswith("olog:"):
            return False
        uid = int((query.get("from") or {}).get("id") or 0)
        cb = query.get("id")
        message = query.get("message") or {}
        chat_id = int((message.get("chat") or {}).get("id") or 0)
        mid = int(message.get("message_id") or 0)
        if uid != int(OWNER_ID):
            await self.bot._cb_alert(cb, "⛔ فقط مالک.")
            return True
        parts = data.split(":")
        if parts[1] == "panel":
            text, kb = await self.panel_text_kb()
            await self.bot._cb_ack(cb)
            await self.bot.safe_edit(chat_id, mid, text, kb)
            return True
        if parts[1] == "tog" and len(parts) > 2:
            key = parts[2]
            if key not in dict(KEYS):
                await self.bot._cb_alert(cb, "کلید نامعتبر")
                return True
            await self.toggle(key)
            text, kb = await self.panel_text_kb()
            await self.bot._cb_ack(cb)
            await self.bot.safe_edit(chat_id, mid, text, kb)
            return True
        await self.bot._cb_ack(cb)
        return True
