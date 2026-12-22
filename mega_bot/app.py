"""Bale API polling and private /start experience for MEGA BOT v3."""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime
from zoneinfo import ZoneInfo

import aiohttp
import asyncpg

log = logging.getLogger("mega_bot")
TEHRAN = ZoneInfo("Asia/Tehran")
API_BASE = "https://tapi.bale.ai/bot{token}/{method}"


def greeting() -> str:
    hour = datetime.now(TEHRAN).hour
    if 6 <= hour < 12:
        return "صبح بخیر..✨️"
    if 12 <= hour < 16:
        return "ظهر بخیر"
    if 16 <= hour < 20:
        return "عجب غروب دل انگیزیه😌"
    if 20 <= hour < 24:
        return "شب بخیر.."
    return "بامداد بخیر😌"


class MegaBot:
    def __init__(self, token: str, database_url: str, owner_id: int,
                 version: str = "3.0.0", poll_timeout: int = 25):
        self.token = token
        self.database_url = database_url
        self.owner_id = owner_id
        self.version = version
        self.poll_timeout = poll_timeout
        self.session: aiohttp.ClientSession | None = None
        self.db: asyncpg.Pool | None = None
        self.offset = 0
        self.bot_id: int | None = None

    async def api(self, method: str, **data):
        assert self.session is not None
        url = API_BASE.format(token=self.token, method=method)
        async with self.session.post(url, json=data, timeout=aiohttp.ClientTimeout(total=40)) as response:
            payload = await response.json(content_type=None)
            if not payload.get("ok"):
                log.warning("Bale API %s failed: %s", method, payload)
            return payload

    async def send(self, chat_id: int, text: str, keyboard=None):
        data = {"chat_id": chat_id, "text": text}
        if keyboard:
            data["reply_markup"] = {"inline_keyboard": keyboard}
        return await self.api("sendMessage", **data)

    async def answer_callback(self, callback_id: str, text: str = ""):
        await self.api("answerCallbackQuery", callback_query_id=callback_id, text=text)

    async def init_db(self):
        self.db = await asyncpg.create_pool(self.database_url, min_size=1, max_size=5)
        async with self.db.acquire() as conn:
            await conn.execute("""
                CREATE TABLE IF NOT EXISTS mega_groups (
                    chat_id BIGINT PRIMARY KEY,
                    title TEXT NOT NULL DEFAULT '',
                    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                )
            """)

    async def remember_group(self, chat: dict):
        if not self.db or not chat.get("id"):
            return
        async with self.db.acquire() as conn:
            await conn.execute("""
                INSERT INTO mega_groups(chat_id, title, updated_at)
                VALUES($1, $2, NOW())
                ON CONFLICT(chat_id) DO UPDATE
                SET title=EXCLUDED.title, updated_at=NOW()
            """, int(chat["id"]), chat.get("title") or "گروه بدون نام")

    async def is_admin(self, chat_id: int, user_id: int) -> bool:
        result = await self.api("getChatMember", chat_id=chat_id, user_id=user_id)
        member = result.get("result") or {}
        return member.get("status") in ("creator", "administrator", "owner")

    def home_keyboard(self):
        return [
            [{"text": "افزودن به گروه➕️", "url": "https://ble.ir/megabalebot"}],
            [{"text": "راهنما و دستورات", "callback_data": "help"}],
            [{"text": "گروه های من", "callback_data": "my_groups"}],
        ]

    async def start_private(self, chat_id: int):
        message = (
            f"{greeting()}\n\n"
            f"سلام به نسخه v{self.version} مگا بات خوش اومدی ✨️\n"
            "بگو چیکار کنیم؟😎"
        )
        await self.send(chat_id, message, self.home_keyboard())

    async def show_help(self, chat_id: int):
        text = (
            "راهنمای افزودن مگا بات به گروه 🌑\n\n"
            "۱. روی «افزودن به گروه➕️» بزن و گروهت رو انتخاب کن.\n"
            "۲. مگا بات رو به گروه اضافه کن.\n"
            "۳. از تنظیمات اعضای گروه، مگا بات رو مدیر کن و دسترسی‌های لازم رو بده.\n"
            "۴. برگرد داخل گروه و عبارت «پنل» رو ارسال کن.\n\n"
            "اگر پنل نمایش داده نشد، بررسی کن ربات هنوز عضو گروه و مدیر باشه."
        )
        await self.send(chat_id, text, [[{"text": "بازگشت به منو", "callback_data": "home"}]])

    async def show_groups(self, chat_id: int, user_id: int):
        if not self.db:
            await self.send(chat_id, "دیتابیس هنوز آماده نیست؛ کمی بعد دوباره امتحان کن.")
            return
        async with self.db.acquire() as conn:
            rows = await conn.fetch("SELECT chat_id, title FROM mega_groups ORDER BY title")
        valid = []
        for row in rows:
            group_id = int(row["chat_id"])
            try:
                user_admin, bot_admin = await asyncio.gather(
                    self.is_admin(group_id, user_id),
                    self.is_admin(group_id, self.bot_id),
                )
                if user_admin and bot_admin:
                    valid.append(row["title"])
            except Exception:
                log.debug("Could not verify group %s", group_id, exc_info=True)
        if valid:
            body = "گروه‌هایی که تو و مگا بات در آن‌ها مدیر هستید:\n\n" + "\n".join(
                f"• {name}" for name in valid
            )
        else:
            body = "فعلاً گروهی پیدا نشد که هم تو و هم مگا بات در آن مدیر باشید.\n\n"
            body += "ربات رو به گروه اضافه کن، مدیرش کن و داخل گروه یک پیام بفرست."
        await self.send(chat_id, body, [[{"text": "بازگشت به منو", "callback_data": "home"}]])

    async def handle_update(self, update: dict):
        callback = update.get("callback_query")
        if callback:
            data = callback.get("data", "")
            message = callback.get("message") or {}
            chat_id = (message.get("chat") or {}).get("id")
            user_id = (callback.get("from") or {}).get("id")
            await self.answer_callback(callback["id"])
            if not chat_id or not user_id:
                return
            if data == "home":
                await self.start_private(chat_id)
            elif data == "help":
                await self.show_help(chat_id)
            elif data == "my_groups":
                await self.show_groups(chat_id, int(user_id))
            return

        message = update.get("message") or update.get("edited_message")
        if not message:
            return
        chat = message.get("chat") or {}
        chat_id = chat.get("id")
        if not chat_id:
            return
        if chat.get("type") in ("group", "supergroup"):
            await self.remember_group(chat)
            text = (message.get("text") or "").strip()
            if text == "پنل":
                await self.send(chat_id, "برای استفاده از پنل، در گفت‌وگوی خصوصی ربات /start رو بزن.")
            return
        text = (message.get("text") or "").strip()
        if text.startswith("/start") or text in ("استارت", "start", "/استارت"):
            await self.start_private(int(chat_id))

    async def run(self):
        self.session = aiohttp.ClientSession()
        try:
            await self.init_db()
            me = await self.api("getMe")
            self.bot_id = int((me.get("result") or {}).get("id"))
            log.info("MEGA BOT started as bot id %s", self.bot_id)
            while True:
                try:
                    result = await self.api(
                        "getUpdates", offset=self.offset,
                        timeout=self.poll_timeout,
                        allowed_updates=["message", "edited_message", "callback_query", "my_chat_member"],
                    )
                    for update in result.get("result") or []:
                        self.offset = max(self.offset, int(update["update_id"]) + 1)
                        try:
                            await self.handle_update(update)
                        except Exception:
                            log.exception("Update handling failed")
                except asyncio.CancelledError:
                    raise
                except Exception:
                    log.exception("Polling failed")
                    await asyncio.sleep(3)
        finally:
            if self.db:
                await self.db.close()
            await self.session.close()
