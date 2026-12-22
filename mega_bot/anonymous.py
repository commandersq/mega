"""Anonymous messaging system for MEGA BOT (Persian UX)."""
from __future__ import annotations

import logging
import secrets
import time
from datetime import datetime, timezone
from typing import Any

log = logging.getLogger(__name__)

PENDING_TTL = 900  # 15 min


def _now() -> datetime:
    return datetime.now(timezone.utc)


def new_token() -> str:
    return secrets.token_urlsafe(18).replace("-", "").replace("_", "")[:28]


class AnonymousService:
    def __init__(self, bot: Any) -> None:
        self.bot = bot
        self.db = bot.db
        self.api = bot.api
        self._pending: dict[int, dict] = {}  # uid -> {kind, target_id, msg_id, exp}

    async def ensure_tables(self) -> None:
        await self.db.pool.execute(
            """
            CREATE TABLE IF NOT EXISTS anonymous_links (
              user_id BIGINT PRIMARY KEY,
              token TEXT NOT NULL UNIQUE,
              active BOOLEAN NOT NULL DEFAULT TRUE,
              created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            );
            CREATE INDEX IF NOT EXISTS anonymous_links_token_idx ON anonymous_links(token);

            CREATE TABLE IF NOT EXISTS anonymous_messages (
              id BIGSERIAL PRIMARY KEY,
              sender_id BIGINT NOT NULL,
              recipient_id BIGINT NOT NULL,
              body TEXT,
              content_type TEXT NOT NULL DEFAULT 'text',
              file_id TEXT,
              caption TEXT,
              reply_to_id BIGINT,
              status TEXT NOT NULL DEFAULT 'sent',
              delivered_at TIMESTAMPTZ,
              read_at TIMESTAMPTZ,
              created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            );
            CREATE INDEX IF NOT EXISTS anonymous_messages_recipient_idx
              ON anonymous_messages(recipient_id, created_at DESC);
            CREATE INDEX IF NOT EXISTS anonymous_messages_sender_idx
              ON anonymous_messages(sender_id, created_at DESC);

            CREATE TABLE IF NOT EXISTS anonymous_blocks (
              blocker_id BIGINT NOT NULL,
              blocked_id BIGINT NOT NULL,
              created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
              PRIMARY KEY (blocker_id, blocked_id)
            );
            """
        )

    async def get_or_create_link(self, user_id: int) -> str:
        await self.ensure_tables()
        row = await self.db.pool.fetchrow(
            "SELECT token, active FROM anonymous_links WHERE user_id=$1", int(user_id)
        )
        if row and row.get("token"):
            return str(row["token"])
        for _ in range(5):
            tok = new_token()
            try:
                await self.db.pool.execute(
                    """
                    INSERT INTO anonymous_links (user_id, token, active)
                    VALUES ($1,$2,TRUE)
                    ON CONFLICT (user_id) DO UPDATE SET token=EXCLUDED.token
                    """,
                    int(user_id), tok,
                )
                return tok
            except Exception:
                log.exception("anon token insert")
        raise RuntimeError("token_failed")

    async def resolve_token(self, token: str) -> int | None:
        await self.ensure_tables()
        tok = (token or "").strip()
        if not tok or len(tok) < 8:
            return None
        row = await self.db.pool.fetchrow(
            "SELECT user_id, active FROM anonymous_links WHERE token=$1", tok
        )
        if not row or not row.get("active", True):
            return None
        return int(row["user_id"])

    def link_url(self, token: str) -> str:
        uname = (getattr(self.bot, "bot_username", None) or "bot").lstrip("@")
        return f"https://ble.ir/{uname}?start={token}"

    async def is_blocked(self, blocker_id: int, blocked_id: int) -> bool:
        await self.ensure_tables()
        row = await self.db.pool.fetchrow(
            "SELECT 1 FROM anonymous_blocks WHERE blocker_id=$1 AND blocked_id=$2",
            int(blocker_id), int(blocked_id),
        )
        return bool(row)

    async def block(self, blocker_id: int, blocked_id: int) -> None:
        await self.ensure_tables()
        await self.db.pool.execute(
            """
            INSERT INTO anonymous_blocks (blocker_id, blocked_id)
            VALUES ($1,$2) ON CONFLICT DO NOTHING
            """,
            int(blocker_id), int(blocked_id),
        )

    def set_pending(self, uid: int, kind: str, **kw) -> None:
        self._pending[int(uid)] = {"kind": kind, "exp": time.time() + PENDING_TTL, **kw}

    def pop_pending(self, uid: int) -> dict | None:
        p = self._pending.pop(int(uid), None)
        if not p:
            return None
        if float(p.get("exp") or 0) < time.time():
            return None
        return p

    def get_pending(self, uid: int) -> dict | None:
        p = self._pending.get(int(uid))
        if not p:
            return None
        if float(p.get("exp") or 0) < time.time():
            self._pending.pop(int(uid), None)
            return None
        return p

    async def display_name(self, uid: int) -> str:
        try:
            u = await self.db.pool.fetchrow(
                "SELECT first_name, username FROM users WHERE user_id=$1", int(uid)
            )
            if u:
                name = (u.get("first_name") or "").strip()
                un = (u.get("username") or "").strip()
                if name and un:
                    return f"{name} | @{un}"
                if name:
                    return name
                if un:
                    return f"@{un}"
        except Exception:
            pass
        return f"کاربر {uid}"

    def _extract_content(self, msg: dict) -> tuple[str, str | None, str | None, str | None]:
        """Return content_type, body, file_id, caption."""
        caption = (msg.get("caption") or "") or None
        text = (msg.get("text") or "") or None
        if msg.get("photo"):
            photos = msg["photo"]
            best = photos[-1] if isinstance(photos, list) else photos
            return "photo", None, best.get("file_id"), caption
        if msg.get("video"):
            return "video", None, (msg["video"] or {}).get("file_id"), caption
        if msg.get("animation"):
            return "animation", None, (msg["animation"] or {}).get("file_id"), caption
        if msg.get("voice"):
            return "voice", None, (msg["voice"] or {}).get("file_id"), caption
        if msg.get("audio"):
            return "audio", None, (msg["audio"] or {}).get("file_id"), caption
        if msg.get("document"):
            return "document", None, (msg["document"] or {}).get("file_id"), caption
        if msg.get("sticker"):
            return "sticker", None, (msg["sticker"] or {}).get("file_id"), None
        if text:
            return "text", text, None, None
        return "unknown", None, None, None

    async def store_and_deliver(
        self,
        sender_id: int,
        recipient_id: int,
        msg: dict,
        *,
        reply_to_id: int | None = None,
    ) -> tuple[bool, str]:
        await self.ensure_tables()
        if int(sender_id) == int(recipient_id):
            return False, "نمی‌توانید به خودتان پیام ناشناس بفرستید."
        if await self.is_blocked(recipient_id, sender_id):
            return False, "ارسال این پیام ممکن نیست."
        ctype, body, file_id, caption = self._extract_content(msg)
        if ctype == "unknown":
            return False, "این نوع پیام پشتیبانی نمی‌شود. متن یا رسانه معتبر بفرستید."
        if ctype == "text" and not (body or "").strip():
            return False, "متن پیام خالی است."
        row = await self.db.pool.fetchrow(
            """
            INSERT INTO anonymous_messages
              (sender_id, recipient_id, body, content_type, file_id, caption, reply_to_id, status, delivered_at)
            VALUES ($1,$2,$3,$4,$5,$6,$7,'delivered',NOW())
            RETURNING id
            """,
            int(sender_id), int(recipient_id), body, ctype, file_id, caption, reply_to_id,
        )
        mid = int(row["id"])
        ok = await self._send_to_recipient(recipient_id, mid, ctype, body, file_id, caption, is_reply=bool(reply_to_id))
        if not ok:
            return False, "تحویل پیام به گیرنده ناموفق بود. ممکن است پیوی ربات را استارت نکرده باشد."
        # owner log
        try:
            from .owner_logs import OwnerLogs
            ol = getattr(self.bot, "owner_logs", None) or OwnerLogs(self.bot)
            await ol.notify_anon_message(sender_id, recipient_id, ctype, body or caption or "")
        except Exception:
            log.exception("anon owner log")
        return True, "پیام ناشناس ارسال شد ✅"

    def _inbox_kb(self, msg_id: int) -> dict:
        from .keyboards import inline
        return inline([
            [
                ("💬 پاسخ", f"anon:reply:{msg_id}"),
                ("🚫 بلاک", f"anon:block:{msg_id}"),
            ],
            [("👁 مشاهده پیام", f"anon:read:{msg_id}")],
        ])

    async def _send_to_recipient(
        self,
        recipient_id: int,
        msg_id: int,
        ctype: str,
        body: str | None,
        file_id: str | None,
        caption: str | None,
        *,
        is_reply: bool,
    ) -> bool:
        head = "📨 شما یک پیام جدید دارید:" if not is_reply else "📨 پاسخ ناشناس جدید:"
        kb = self._inbox_kb(msg_id)
        try:
            if ctype == "text":
                await self.bot.safe_send(
                    recipient_id,
                    f"{head}\n\n{body}",
                    kb,
                    parse_mode=None,
                    skip_ad=True,
                    permanent=True,
                )
                return True
            # media: caption intro + resend file
            intro = head
            await self.bot.safe_send(recipient_id, intro, parse_mode=None, skip_ad=True, permanent=True)
            cap = (caption or "")[:1000]
            if ctype == "photo" and file_id:
                await self.api.send_photo(recipient_id, file_id, caption=cap or None, reply_markup=kb)
            elif ctype == "video" and file_id:
                await self.api.call("sendVideo", {"chat_id": recipient_id, "video": file_id, "caption": cap or "", "reply_markup": kb})
            elif ctype == "animation" and file_id:
                await self.api.call("sendAnimation", {"chat_id": recipient_id, "animation": file_id, "caption": cap or "", "reply_markup": kb})
            elif ctype == "voice" and file_id:
                await self.api.call("sendVoice", {"chat_id": recipient_id, "voice": file_id, "reply_markup": kb})
            elif ctype == "audio" and file_id:
                await self.api.call("sendAudio", {"chat_id": recipient_id, "audio": file_id, "caption": cap or "", "reply_markup": kb})
            elif ctype == "document" and file_id:
                await self.api.send_document(recipient_id, file_id, caption=cap or None, reply_markup=kb)
            elif ctype == "sticker" and file_id:
                await self.api.call("sendSticker", {"chat_id": recipient_id, "sticker": file_id, "reply_markup": kb})
            else:
                await self.bot.safe_send(recipient_id, f"{head}\n\n[رسانه غیرقابل‌نمایش]", kb, parse_mode=None, skip_ad=True)
            return True
        except Exception:
            log.exception("deliver anon to %s", recipient_id)
            return False

    async def mark_read(self, viewer_id: int, msg_id: int) -> tuple[bool, str]:
        await self.ensure_tables()
        row = await self.db.pool.fetchrow(
            "SELECT * FROM anonymous_messages WHERE id=$1", int(msg_id)
        )
        if not row:
            return False, "پیام یافت نشد."
        if int(row["recipient_id"]) != int(viewer_id):
            return False, "⛔ این پیام برای شما نیست."
        if row.get("read_at"):
            return True, "قبلاً مشاهده شده."
        await self.db.pool.execute(
            "UPDATE anonymous_messages SET read_at=NOW(), status='read' WHERE id=$1 AND read_at IS NULL",
            int(msg_id),
        )
        # notify sender once
        try:
            await self.bot.safe_send(
                int(row["sender_id"]),
                "👁 پیام شما توسط کاربر دیده شد.",
                parse_mode=None,
                skip_ad=True,
                permanent=True,
            )
        except Exception:
            log.exception("read receipt notify")
        return True, "وضعیت: خوانده‌شده."

    async def inbox_page(self, user_id: int, page: int = 0) -> tuple[str, dict]:
        await self.ensure_tables()
        per = 8
        off = max(0, int(page)) * per
        rows = await self.db.pool.fetch(
            """
            SELECT id, content_type, body, created_at, read_at, status
            FROM anonymous_messages
            WHERE recipient_id=$1
            ORDER BY created_at DESC
            LIMIT $2 OFFSET $3
            """,
            int(user_id), per, off,
        )
        total = await self.db.pool.fetchval(
            "SELECT COUNT(*) FROM anonymous_messages WHERE recipient_id=$1", int(user_id)
        )
        lines = ["📨 پیام‌های دریافتی اخیر", ""]
        if not rows:
            lines.append("پیامی نیست.")
        else:
            for r in rows:
                unread = "🆕 " if not r.get("read_at") else ""
                ts = r["created_at"]
                tss = ts.strftime("%Y-%m-%d %H:%M") if ts else "—"
                ctype = r["content_type"] or "text"
                preview = (r.get("body") or f"[{ctype}]")[:40]
                lines.append(f"{unread}#{r['id']} | {ctype} | {tss}\n{preview}")
        from .keyboards import inline
        nav = []
        if page > 0:
            nav.append(("⬅️ قبلی", f"anon:inbox:{page-1}"))
        if (page + 1) * per < int(total or 0):
            nav.append(("بعدی ➡️", f"anon:inbox:{page+1}"))
        rows_kb = []
        for r in rows or []:
            rows_kb.append([(f"#{r['id']} باز کردن", f"anon:open:{r['id']}")])
        if nav:
            rows_kb.append(nav)
        rows_kb.append([("↩️ بازگشت", "anon:menu")])
        return "\n".join(lines), inline(rows_kb)

    async def handle_callback(self, query: dict) -> bool:
        data = (query.get("data") or "").strip()
        if not data.startswith("anon:"):
            return False
        await self.ensure_tables()
        user = query.get("from") or {}
        uid = int(user.get("id") or 0)
        message = query.get("message") or {}
        chat_id = int((message.get("chat") or {}).get("id") or 0)
        mid = int(message.get("message_id") or 0)
        cb = query.get("id")
        parts = data.split(":")
        action = parts[1] if len(parts) > 1 else ""

        if action == "menu":
            await self.bot._cb_ack(cb)
            await self.show_menu(chat_id)
            return True

        if action == "link":
            await self.bot._cb_ack(cb)
            tok = await self.get_or_create_link(uid)
            url = self.link_url(tok)
            await self.bot.safe_send(
                chat_id,
                f"🔗 لینک ناشناس شما:\n\n`{url}`\n\n"
                "📩 این لینک را برای هر کسی بفرستید تا بتواند به‌صورت ناشناس با شما صحبت کند.",
                parse_mode="Markdown",
                skip_ad=True,
                permanent=True,
            )
            return True

        if action == "inbox":
            page = int(parts[2]) if len(parts) > 2 and parts[2].isdigit() else 0
            await self.bot._cb_ack(cb)
            text, kb = await self.inbox_page(uid, page)
            await self.bot.safe_edit(chat_id, mid, text, kb)
            return True

        if action in ("reply", "block", "read", "open"):
            try:
                msg_id = int(parts[2])
            except Exception:
                await self.bot._cb_alert(cb, "داده نامعتبر")
                return True
            row = await self.db.pool.fetchrow(
                "SELECT * FROM anonymous_messages WHERE id=$1", msg_id
            )
            if not row or int(row["recipient_id"]) != uid:
                await self.bot._cb_alert(cb, "⛔ دسترسی ندارید.")
                return True
            if action == "block":
                await self.block(uid, int(row["sender_id"]))
                await self.bot._cb_alert(cb, "🚫 کاربر بلاک شد. دیگر نمی‌تواند به شما پیام ناشناس بدهد.")
                return True
            if action == "read" or action == "open":
                ok, info = await self.mark_read(uid, msg_id)
                await self.bot._cb_alert(cb, info)
                if action == "open":
                    body = row.get("body") or f"[{row.get('content_type')}]"
                    await self.bot.safe_send(
                        chat_id,
                        f"📨 پیام #{msg_id}\nنوع: {row.get('content_type')}\n\n{body or ''}",
                        self._inbox_kb(msg_id),
                        parse_mode=None,
                        skip_ad=True,
                    )
                return True
            if action == "reply":
                self.set_pending(uid, "anon_reply", target_msg=msg_id, target_user=int(row["sender_id"]))
                await self.bot._cb_ack(cb)
                await self.bot.safe_send(
                    chat_id,
                    "✍️ پاسخ ناشناس خود را بفرستید (متن یا رسانه).\nبرای انصراف: /cancel",
                    parse_mode=None,
                    skip_ad=True,
                )
                return True
        await self.bot._cb_ack(cb)
        return True

    async def show_menu(self, chat_id: int) -> None:
        from .keyboards import inline
        await self.bot.safe_send(
            chat_id,
            "🕵️ پیام ناشناس\n\n"
            "از این بخش می‌توانید لینک اختصاصی بگیرید یا پیام‌های دریافتی را ببینید.",
            inline([
                [("🔗 لینک ناشناس من", "anon:link")],
                [("📨 پیام‌های دریافتی اخیر", "anon:inbox:0")],
                [("✖️ بستن", "close")],
            ]),
            parse_mode=None,
            skip_ad=True,
        )

    async def handle_start_payload(self, sender_id: int, chat_id: int, payload: str) -> bool:
        """Deep-link start=token. Returns True if handled."""
        tok = (payload or "").strip()
        if not tok or tok in ("start", "استارت"):
            return False
        # ignore known internal payloads
        if tok.startswith("gj") or tok.startswith("fj"):
            return False
        target = await self.resolve_token(tok)
        if not target:
            return False
        if int(target) == int(sender_id):
            await self.bot.safe_send(chat_id, "این لینک متعلق به خود شماست.", parse_mode=None)
            return True
        if await self.is_blocked(target, sender_id):
            await self.bot.safe_send(chat_id, "ارسال پیام به این کاربر ممکن نیست.", parse_mode=None)
            return True
        name = await self.display_name(target)
        self.set_pending(sender_id, "anon_compose", target_user=int(target))
        await self.bot.safe_send(
            chat_id,
            f"🕵️‍♂️ شما در حال ارسال پیام ناشناس به {name} هستید\n\n"
            "✍️ هر چه می‌خواهد دل تنگت بگو:\n"
            "(متن، عکس، فیلم، گیف، ویس، فایل یا استیکر)\n\n"
            "برای انصراف: /cancel",
            parse_mode=None,
            skip_ad=True,
            permanent=True,
        )
        return True

    async def handle_private_message(self, uid: int, chat_id: int, msg: dict, text: str) -> bool:
        if text in ("/cancel", "لغو", "انصراف"):
            if self.pop_pending(uid):
                await self.bot.safe_send(chat_id, "لغو شد.", parse_mode=None)
                return True
            return False
        p = self.get_pending(uid)
        if not p:
            if text.strip() in ("🕵️ پیام ناشناس", "پیام ناشناس", "پیام‌ ناشناس"):
                await self.show_menu(chat_id)
                return True
            return False
        kind = p.get("kind")
        if kind == "anon_compose":
            target = int(p["target_user"])
            ok, info = await self.store_and_deliver(uid, target, msg)
            self.pop_pending(uid)
            await self.bot.safe_send(chat_id, info, parse_mode=None, skip_ad=True)
            return True
        if kind == "anon_reply":
            target = int(p["target_user"])
            reply_to = int(p.get("target_msg") or 0) or None
            ok, info = await self.store_and_deliver(uid, target, msg, reply_to_id=reply_to)
            self.pop_pending(uid)
            if ok and reply_to:
                try:
                    await self.db.pool.execute(
                        "UPDATE anonymous_messages SET status='replied' WHERE id=$1",
                        reply_to,
                    )
                except Exception:
                    pass
            await self.bot.safe_send(chat_id, info, parse_mode=None, skip_ad=True)
            return True
        return False
