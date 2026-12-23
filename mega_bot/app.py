"""MEGA BOT powered by the official python-bale-bot SDK."""
from __future__ import annotations

import asyncio
import logging
import re
import json
import time
from datetime import datetime
from zoneinfo import ZoneInfo
from typing import Any

import asyncpg
from pyrobale.client import Client as BaleClient
from pyrobale.objects import InlineKeyboardMarkup
from pyrobale.objects.inputfile import InputFile

from .gif_text import (
    download_media,
    get_font_path,
    make_animation_with_text,
    make_photo_with_text,
)


log = logging.getLogger("mega_bot")
TEHRAN = ZoneInfo("Asia/Tehran")
GROUPS_PER_PAGE = 6


def _value(obj: Any, *names: str, default=None):
    for name in names:
        if isinstance(obj, dict):
            value = obj.get(name)
        else:
            value = getattr(obj, name, None)
        if value is not None:
            return value
    return default


def _user_data(user):
    if not user:
        return None
    return {
        "id": _value(user, "id"),
        "first_name": _value(user, "first_name", "name", default=""),
        "username": _value(user, "username"),
    }


def _chat_data(chat):
    if not chat:
        return None
    chat_type = _value(chat, "type")
    if hasattr(chat_type, "value"):
        chat_type = chat_type.value
    return {
        "id": _value(chat, "id"),
        "type": chat_type,
        "title": _value(chat, "title", default=""),
    }


def _file_data(file_obj):
    if not file_obj:
        return None
    return {
        "file_id": _value(file_obj, "file_id"),
        "mime_type": _value(file_obj, "mime_type"),
        "file_name": _value(file_obj, "file_name"),
        "file_size": _value(file_obj, "file_size"),
        "width": _value(file_obj, "width"),
        "height": _value(file_obj, "height"),
    }


def _message_data(message, include_reply: bool = True):
    if not message:
        return None
    forwarded_from = _user_data(_value(message, "forward_from"))
    forwarded_chat = _chat_data(_value(message, "forward_from_chat"))
    sender = _user_data(_value(message, "from_user", "user", "author"))
    chat = _chat_data(_value(message, "chat"))
    document = _file_data(_value(message, "document"))
    video = _file_data(_value(message, "video"))
    audio = _file_data(_value(message, "audio"))
    animation = _file_data(_value(message, "animation"))
    sticker = _file_data(_value(message, "sticker"))
    video_note = _file_data(_value(message, "video_note"))
    photos = _value(message, "photos", "photo", default=[]) or []
    photos = [_file_data(photo) for photo in photos]
    new_members = _value(message, "new_chat_members", default=[]) or []
    if hasattr(new_members, "new_chat_members"):
        new_members = new_members.new_chat_members or []
    replied = _value(message, "reply_to_message") if include_reply else None
    return {
        "message_id": _value(message, "message_id", "id"),
        "from": sender,
        "chat": chat,
        "text": _value(message, "text"),
        "caption": _value(message, "caption"),
        "photo": photos or None,
        "video": video,
        "audio": audio,
        "voice": _file_data(_value(message, "voice")),
        "animation": animation,
        "sticker": sticker,
        "video_note": video_note,
        "document": document,
        "reply_to_message": _message_data(replied, include_reply=False) if replied else None,
        "forward_from": forwarded_from,
        "forward_from_chat": forwarded_chat,
        "new_chat_members": [_user_data(user) for user in new_members],
        "left_chat_member": _user_data(_value(message, "left_chat_member")),
    }


def _member_change_data(update):
    if not update:
        return None
    chat = _chat_data(_value(update, "chat"))
    actor = _user_data(_value(update, "from_user", "from"))
    old_member = _value(update, "old_chat_member") or {}
    new_member = _value(update, "new_chat_member") or {}
    def member_data(member):
        return {
            "status": _value(member, "status"),
            "user": _user_data(_value(member, "user")),
        }
    return {
        "chat": chat,
        "from": actor,
        "old_chat_member": member_data(old_member),
        "new_chat_member": member_data(new_member),
    }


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
        self.db: asyncpg.Pool | None = None
        self.bot_id: int | None = None
        self._member_status_cache: dict[tuple[int, int], tuple[float, str | None]] = {}
        self.client = BaleClient(token=token)
        self._register_events()

    def _keyboard(self, rows):
        if rows is None:
            return None
        markup = InlineKeyboardMarkup()
        for row_index, row in enumerate(rows):
            if row_index:
                markup.add_row()
            for item in row:
                button_args = {"text": item.get("text", "")}
                if item.get("callback_data") is not None:
                    button_args["callback_data"] = item["callback_data"]
                elif item.get("url") is not None:
                    button_args["url"] = item["url"]
                else:
                    continue
                markup.add_button(**button_args)
                style = item.get("style")
                if style:
                    markup.inline_keyboard[-1][-1]["style"] = style
        return markup

    async def api(self, method: str, **data):
        try:
            if method == "getChatMember":
                wanted_id = int(data["user_id"])
                # Bale may reject getChatMember with permission_denied even when
                # the bot can read the chat's administrator list. Use that list
                # for role checks instead of requiring member-ban permissions.
                administrators = await self.client.get_chat_administrators(data["chat_id"])
                for member in administrators or []:
                    user = _value(member, "user")
                    if int(_value(user, "id", default=0) or 0) == wanted_id:
                        return {"ok": True, "result": {
                            "status": _value(member, "status", default="administrator"),
                            "user": _user_data(user),
                        }}
                return {"ok": True, "result": {
                    "status": "member",
                    "user": {"id": wanted_id},
                }}
            if method == "getMe":
                user = self.client.me or await self.client.get_me()
                return {"ok": user is not None, "result": _user_data(user)}
            if method == "deleteMessage":
                result = await self.client.delete_message(data["chat_id"], data["message_id"])
                return {"ok": bool(result), "result": result}
            if method == "promoteChatMember":
                payload = dict(data)
                chat_id, user_id = payload.pop("chat_id"), payload.pop("user_id")
                result = await self.client.promote_chat_member(chat_id, user_id, **payload)
                return {"ok": bool(result), "result": result}
            if method == "unbanChatMember":
                result = await self.client.unban_chat_member(data["chat_id"], data["user_id"])
                return {"ok": bool(result), "result": result}
            raise ValueError(f"Unsupported PyroBale operation: {method}")
        except Exception as exc:
            log.warning("PyroBale %s failed: %s", method, exc)
            return {"ok": False, "description": str(exc)}

    async def send(self, chat_id: int, text: str, keyboard=None):
        return await self.client.send_message(
            chat_id, text, reply_markup=self._keyboard(keyboard)
        )

    async def edit(self, chat_id: int, message_id: int, text: str, keyboard=None):
        return await self.client.edit_message(
            chat_id, message_id, text, reply_markup=self._keyboard(keyboard)
        )

    async def answer_callback(self, callback_id: str, text: str = "", show_alert: bool = False):
        return await self.client.answer_callback_query(
            callback_id, text=text or None, show_alert=show_alert
        )

    def _register_events(self):
        @self.client.on_ready()
        async def on_ready():
            await self.client.make_post(
                self.client.requests_base + "/deleteWebhook", data={}
            )
            await self.init_db()
            self.bot_id = int(_value(self.client.me, "id") or 0)
            log.info("MEGA BOT started through PyroBale as id %s", self.bot_id)

        @self.client.on_message()
        async def on_message(message):
            try:
                await self.handle_update({"message": _message_data(message)})
            except Exception:
                log.exception("Message handling failed")

        @self.client.on_edited_message()
        async def on_edited_message(message):
            try:
                await self.handle_update({"edited_message": _message_data(message)})
            except Exception:
                log.exception("Edited-message handling failed")

        @self.client.on_callback_query()
        async def on_callback_query(callback):
            try:
                await self.handle_update({"callback_query": {
                    "id": _value(callback, "id"),
                    "data": _value(callback, "data", default=""),
                    "from": _user_data(_value(callback, "from_user", "user")),
                    "message": _message_data(_value(callback, "message")),
                }})
            except Exception:
                log.exception("Callback handling failed")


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
            await conn.execute("""
                CREATE TABLE IF NOT EXISTS mega_group_settings (
                    chat_id BIGINT PRIMARY KEY,
                    settings JSONB NOT NULL DEFAULT '{}'::jsonb,
                    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                )
            """)
            await conn.execute("""
                CREATE TABLE IF NOT EXISTS mega_group_warnings (
                    chat_id BIGINT NOT NULL,
                    user_id BIGINT NOT NULL,
                    last_warned_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                    PRIMARY KEY(chat_id, user_id)
                )
            """)
            await conn.execute("""
                CREATE TABLE IF NOT EXISTS mega_group_filters (
                    id BIGSERIAL PRIMARY KEY,
                    chat_id BIGINT NOT NULL,
                    phrase TEXT NOT NULL,
                    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                    UNIQUE(chat_id, phrase)
                )
            """)
            await conn.execute("""
                CREATE TABLE IF NOT EXISTS mega_admin_bans (
                    id BIGSERIAL PRIMARY KEY,
                    chat_id BIGINT NOT NULL,
                    admin_id BIGINT NOT NULL,
                    banned_user_id BIGINT NOT NULL,
                    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                )
            """)
            await conn.execute("""
                CREATE TABLE IF NOT EXISTS mega_group_schedules (
                    id BIGSERIAL PRIMARY KEY,
                    chat_id BIGINT NOT NULL,
                    start_time TIME NOT NULL,
                    end_time TIME NOT NULL,
                    created_by BIGINT NOT NULL,
                    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                )
            """)
            await conn.execute("""
                CREATE TABLE IF NOT EXISTS mega_private_states (
                    user_id BIGINT PRIMARY KEY,
                    state JSONB NOT NULL DEFAULT '{}'::jsonb,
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

    async def get_member_status(self, chat_id: int, user_id: int) -> str | None:
        if not chat_id or not user_id:
            return None
        key = (int(chat_id), int(user_id))
        now = time.monotonic()
        cached = self._member_status_cache.get(key)
        if cached and now - cached[0] < 8:
            return cached[1]
        result = await self.api("getChatMember", chat_id=chat_id, user_id=user_id)
        member = result.get("result") or {}
        status = member.get("status") if result.get("ok") else None
        self._member_status_cache[key] = (now, status)
        if len(self._member_status_cache) > 2000:
            cutoff = now - 8
            self._member_status_cache = {
                cache_key: value for cache_key, value in self._member_status_cache.items()
                if value[0] >= cutoff
            }
        return status

    async def is_admin(self, chat_id: int, user_id: int) -> bool:
        status = await self.get_member_status(chat_id, user_id)
        return status in ("creator", "administrator", "owner")

    def home_keyboard(self):
        return [
            [{"text": "افزودن به گروه➕️", "callback_data": "add_group"}],
            [{"text": "راهنما و دستورات", "callback_data": "help"}],
            [{"text": "گروه های من", "callback_data": "my_groups:0"}],
        ]

    async def start_private(self, chat_id: int):
        message = (
            f"{greeting()}\n\n"
            f"سلام به نسخه v{self.version} مگا بات خوش اومدی ✨️\n"
            "بگو چیکار کنیم؟😎"
        )
        await self.send(chat_id, message, self.home_keyboard())

    async def show_add_group(self, chat_id: int, message_id: int):
        text = (
            "راهنمای افزودن مگا بات به گروه 🌑\n\n"
            "۱. روی «افزودن به گروه➕️» بزن و گروهت رو انتخاب کن.\n"
            "۲. مگا بات رو به گروه اضافه کن.\n"
            "۳. از تنظیمات اعضای گروه، مگا بات رو مدیر کن و دسترسی‌های لازم رو بده.\n"
            "۴. برگرد داخل گروه و عبارت «پنل» رو ارسال کن.\n\n"
            "اگر پنل نمایش داده نشد، بررسی کن ربات هنوز عضو گروه و مدیر باشه."
        )
        await self.edit(chat_id, message_id, text,
                        [[{"text": "بازگشت به منو", "callback_data": "home", "style": "primary"}]])

    async def show_groups(self, chat_id: int, user_id: int, message_id: int, page: int = 0):
        if not self.db:
            await self.edit(chat_id, message_id, "دیتابیس هنوز آماده نیست؛ کمی بعد دوباره امتحان کن.",
                            [[{"text": "بازگشت به منو", "callback_data": "home", "style": "primary"}]])
            return

        async with self.db.acquire() as conn:
            rows = await conn.fetch("SELECT chat_id, title FROM mega_groups ORDER BY LOWER(title), chat_id")

        valid = []
        for row in rows:
            group_id = int(row["chat_id"])
            try:
                user_admin, bot_admin = await asyncio.gather(
                    self.is_admin(group_id, user_id),
                    self.is_admin(group_id, self.bot_id),
                )
                if user_admin and bot_admin:
                    valid.append((group_id, row["title"]))
            except Exception:
                log.debug("Could not verify group %s", group_id, exc_info=True)

        total_pages = max(1, (len(valid) + GROUPS_PER_PAGE - 1) // GROUPS_PER_PAGE)
        page = max(0, min(page, total_pages - 1))
        page_rows = valid[page * GROUPS_PER_PAGE:(page + 1) * GROUPS_PER_PAGE]

        if not valid:
            body = "فعلاً گروهی پیدا نشد که هم تو و هم مگا بات در آن مدیر باشید.\n\n"
            body += "ربات رو به گروه اضافه کن، مدیرش کن و داخل گروه یک پیام بفرست."
        else:
            body = f"گروه‌های من 🌑\n\nتعداد گروه‌ها: {len(valid)}\nصفحه {page + 1} از {total_pages}\n"
        keyboard = [
            [{"text": title[:60], "callback_data": f"group:{group_id}"}]
            for group_id, title in page_rows
        ]
        navigation = []
        if page > 0:
            navigation.append({"text": "قبلی ◀️", "callback_data": f"my_groups:{page - 1}"})
        if page < total_pages - 1:
            navigation.append({"text": "بعدی ▶️", "callback_data": f"my_groups:{page + 1}"})
        if navigation:
            keyboard.append(navigation)
        keyboard.append([{"text": "بازگشت به منو", "callback_data": "home", "style": "primary"}])
        await self.edit(chat_id, message_id, body, keyboard)

    async def show_group_detail(self, chat_id: int, message_id: int, group_id: int, user_id: int):
        async with self.db.acquire() as conn:
            row = await conn.fetchrow(
                "SELECT title FROM mega_groups WHERE chat_id=$1", group_id
            )
        if not row or not await self.is_admin(group_id, user_id) or not await self.is_admin(group_id, self.bot_id):
            await self.edit(chat_id, message_id, "این گروه در دسترس نیست یا دسترسی مدیریت آن تأیید نشد.",
                            [[{"text": "بازگشت به گروه‌های من", "callback_data": "my_groups:0", "style": "primary"}]])
            return
        await self.edit(
            chat_id, message_id,
            f"گروه: {row['title']}\nشناسه: {group_id}\n\nمگا بات و شما در این گروه مدیر هستید. 🌑",
            [[{"text": "بازگشت به گروه‌های من", "callback_data": "my_groups:0", "style": "primary"}],
             [{"text": "بازگشت به منو", "callback_data": "home", "style": "primary"}]],
        )

    def panel_greeting(self) -> str:
        hour = datetime.now(TEHRAN).hour
        if 5 <= hour < 12:
            return "صبح بخیر"
        if 12 <= hour < 16:
            return "ظهر بخیر"
        if 16 <= hour < 20:
            return "عصر بخیر"
        if 20 <= hour < 24:
            return "شب بخیر"
        return "بامداد بخیر"

    def group_panel_keyboard(self, group_id: int):
        return [
            [{"text": "قفل و دسترسی 🔐", "callback_data": f"gsection:locks:{group_id}"}],
            [{"text": "خوشامد 🎉", "callback_data": f"gsection:welcome:{group_id}"}],
            [{"text": "قوانین 📜", "callback_data": f"gsection:rules:{group_id}"}],
            [{"text": "لاگ 📋", "callback_data": f"gsection:logs:{group_id}"}],
            [{"text": "آمار گروه 📊", "callback_data": f"gsection:stats:{group_id}"}],
            [{"text": "بستن پنل ✖️", "callback_data": f"gclose:{group_id}", "style": "danger"}],
        ]

    async def show_group_panel(self, target_chat_id: int, group_id: int, user_id: int,
                               message_id: int | None = None):
        status = await self.get_member_status(group_id, user_id)
        if status not in ("creator", "administrator", "owner"):
            text = "⛔ فقط مدیران و مالک گروه می‌تونن پنل رو باز کنن."
            if message_id:
                await self.edit(target_chat_id, message_id, text, [])
            else:
                await self.send(target_chat_id, text)
            return
        role = "مالک" if status in ("creator", "owner") else "مدیر"
        title = (
            f"سلام {role} عزیز! {self.panel_greeting()} 🌙\n\n"
            "چه کمکی از دستم برمیاد؟\n\n"
            "پنل مدیریت گروه آماده‌ست. 🌑"
        )
        keyboard = self.group_panel_keyboard(group_id)
        if message_id:
            await self.edit(target_chat_id, message_id, title, keyboard)
        else:
            await self.send(target_chat_id, title, keyboard)

    async def show_panel_location_choice(self, chat_id: int, message_id: int,
                                         group_id: int, user_id: int):
        status = await self.get_member_status(group_id, user_id)
        if status not in ("creator", "administrator", "owner"):
            await self.edit(chat_id, message_id,
                            "⛔ فقط مدیران و مالک گروه می‌تونن پنل رو باز کنن.", [])
            return
        role = "مالک" if status in ("creator", "owner") else "مدیر"
        text = (
            f"سلام {role} عزیز! {self.panel_greeting()} 🌙\n\n"
            "چه کمکی از دستم برمیاد؟\n\n"
            "پنل رو برات کجا باز کنم؟"
        )
        keyboard = [
            [{"text": "پیوی 💬", "callback_data": f"gopenpv:{group_id}"}],
            [{"text": "گروه 👥", "callback_data": f"gopengroup:{group_id}"}],
        ]
        # The command message belongs to the user, so Bale does not allow
        # the bot to edit it. Send the choice as a new bot-owned message.
        await self.send(chat_id, text, keyboard)



    LOCK_LABELS = {
        "photo": "عکس", "video": "ویدیو", "voice": "ویس", "audio": "صوت",
        "animation": "گیف", "video_note": "ویدیو گرد",
        "sticker": "استیکر", "document": "فایل",
        "profanity": "فحش", "english": "انگلیسی",
        "forward": "فوروارد", "link": "لینک و آیدی",
    }

    async def get_group_settings(self, chat_id: int) -> dict:
        if not self.db:
            return {}
        async with self.db.acquire() as conn:
            row = await conn.fetchrow(
                "SELECT settings FROM mega_group_settings WHERE chat_id=$1", chat_id
            )
        if not row or not row["settings"]:
            return {}
        raw = row["settings"]
        return json.loads(raw) if isinstance(raw, str) else dict(raw)

    async def save_group_settings(self, chat_id: int, settings: dict):
        async with self.db.acquire() as conn:
            await conn.execute("""
                INSERT INTO mega_group_settings(chat_id, settings, updated_at)
                VALUES($1, $2::jsonb, NOW())
                ON CONFLICT(chat_id) DO UPDATE
                SET settings=EXCLUDED.settings, updated_at=NOW()
            """, chat_id, json.dumps(settings, ensure_ascii=False))

    async def set_private_state(self, user_id: int, state: dict):
        async with self.db.acquire() as conn:
            await conn.execute("""
                INSERT INTO mega_private_states(user_id, state, updated_at)
                VALUES($1, $2::jsonb, NOW())
                ON CONFLICT(user_id) DO UPDATE
                SET state=EXCLUDED.state, updated_at=NOW()
            """, user_id, json.dumps(state, ensure_ascii=False))

    async def get_private_state(self, user_id: int) -> dict:
        if not self.db:
            return {}
        async with self.db.acquire() as conn:
            row = await conn.fetchrow(
                "SELECT state FROM mega_private_states WHERE user_id=$1", user_id
            )
        if not row or not row["state"]:
            return {}
        raw = row["state"]
        return json.loads(raw) if isinstance(raw, str) else dict(raw)

    async def clear_private_state(self, user_id: int):
        if self.db:
            async with self.db.acquire() as conn:
                await conn.execute("DELETE FROM mega_private_states WHERE user_id=$1", user_id)

    async def request_private_input(self, chat_id: int, message_id: int, user_id: int,
                                    group_id: int, state: dict, prompt: str,
                                    back_callback: str):
        await self.set_private_state(user_id, {"group_id": int(group_id), **state})
        keyboard = [[{"text": "بازگشت", "callback_data": back_callback, "style": "primary"}]]
        if int(chat_id) == int(user_id):
            await self.edit(chat_id, message_id, prompt, keyboard)
            return
        await self.edit(
            chat_id, message_id,
            "برای ادامه، پیوی مگا بات رو باز کن و پیام راهنما رو دنبال کن.",
            []
        )
        try:
            await self.send(user_id, prompt, keyboard)
        except Exception as exc:
            log.warning("Could not send private input prompt to %s: %s", user_id, exc)
            await self.send(chat_id, "ابتدا در پیوی مگا بات /start را بزن و دوباره این گزینه را انتخاب کن.")

    async def handle_private_input(self, user_id: int, text: str) -> bool:
        state = await self.get_private_state(user_id)
        if not state:
            return False
        group_id = int(state.get("group_id") or 0)
        if not group_id:
            await self.clear_private_state(user_id)
            return False
        if not await self.is_admin(group_id, user_id):
            await self.clear_private_state(user_id)
            await self.send(user_id, "دسترسی مدیریت این گروه برای ثبت تغییر تأیید نشد.")
            return True

        kind = state.get("type")
        if kind == "filter_add":
            async with self.db.acquire() as conn:
                await conn.execute(
                    "INSERT INTO mega_group_filters(chat_id,phrase) VALUES($1,$2) ON CONFLICT DO NOTHING",
                    group_id, text[:100]
                )
            confirmation = "عبارت به فهرست فیلترهای گروه اضافه شد."
        elif kind == "filter_edit":
            async with self.db.acquire() as conn:
                result = await conn.execute(
                    "UPDATE mega_group_filters SET phrase=$1 WHERE id=$2 AND chat_id=$3",
                    text[:100], int(state["filter_id"]), group_id
                )
            confirmation = "عبارت فیلتر ویرایش شد." if result.endswith(" 1") else "عبارت موردنظر پیدا نشد."
        elif kind == "schedule_add":
            normalized = text.translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789"))
            match = re.search(r"(\d{1,2}):(\d{2})\s*(?:تا|[-–])\s*(\d{1,2}):(\d{2})", normalized)
            if not match:
                await self.send(user_id, "فرمت زمان درست نیست. نمونه: 22:00 تا 07:00")
                return True
            sh, sm, eh, em = map(int, match.groups())
            if sh > 23 or eh > 23 or sm > 59 or em > 59 or (sh == eh and sm == em):
                await self.send(user_id, "ساعت واردشده معتبر نیست یا شروع و پایان یکسان است.")
                return True
            async with self.db.acquire() as conn:
                await conn.execute(
                    "INSERT INTO mega_group_schedules(chat_id,start_time,end_time,created_by) VALUES($1,$2::time,$3::time,$4)",
                    group_id, f"{sh:02d}:{sm:02d}", f"{eh:02d}:{em:02d}", user_id
                )
            confirmation = f"قفل زمان‌بندی برای گروه ثبت شد: {sh:02d}:{sm:02d} تا {eh:02d}:{em:02d}"
        else:
            await self.clear_private_state(user_id)
            return False

        await self.clear_private_state(user_id)
        await self.send(user_id, f"انجام شد. {confirmation}")
        return True

    def lock_menu(self, chat_id: int, settings: dict):
        keyboard = [[{"text": "مدیا و محتوا", "callback_data": f"lockcat:media:{chat_id}", "style": "primary"}],
                    [{"text": "چت و فیلتر", "callback_data": f"lockcat:chat:{chat_id}", "style": "primary"}],
                    [{"text": "خیانت ادمین", "callback_data": f"lockcat:betrayal:{chat_id}", "style": "danger"}],
                    [{"text": "بازگشت به پنل", "callback_data": f"gback:{chat_id}", "style": "primary"}]]
        return keyboard

    def media_lock_keyboard(self, chat_id: int, settings: dict):
        locks = settings.get("locks", {})
        keyboard = []
        for key, label in self.LOCK_LABELS.items():
            enabled = bool(locks.get(key, False))
            state = "روشن" if enabled else "خاموش"
            keyboard.append([{"text": f"{state} | {label}",
                              "callback_data": f"locktoggle:{key}:{chat_id}",
                              "style": "success" if enabled else "danger"}])
        keyboard.append([{"text": "بازگشت", "callback_data": f"lockcat:root:{chat_id}", "style": "primary"}])
        return keyboard

    async def show_lock_category(self, chat_id: int, message_id: int, group_id: int, category: str):
        settings = await self.get_group_settings(group_id)
        if category == "root":
            text = "🔐 تنظیمات قفل و دسترسی\n\nیک بخش را انتخاب کن:"
            keyboard = self.lock_menu(group_id, settings)
        elif category == "media":
            text = "🎞 قفل‌های محتوا\n\nوضعیت هر قفل با لمس دکمه تغییر می‌کند."
            keyboard = self.media_lock_keyboard(group_id, settings)
        elif category == "chat":
            keyboard = []
            for key, label in (("members", "قفل چت ممبرها"), ("all", "قفل چت همه")):
                enabled = bool(settings.get("chat_locks", {}).get(key, False))
                state = "روشن" if enabled else "خاموش"
                keyboard.append([{"text": f"{state} | {label}",
                                  "callback_data": f"chatlock:{key}:{group_id}",
                                  "style": "success" if enabled else "danger"}])
            keyboard += [
                [{"text": "تنظیمات فیلترها", "callback_data": f"filters:{group_id}"}],
                [{"text": "قفل زمان‌بندی‌شده", "callback_data": f"schedule:{group_id}"}],
                [{"text": "بازگشت", "callback_data": f"lockcat:root:{group_id}", "style": "primary"}],
            ]
            text = "💬 چت و فیلتر\n\nوضعیت قفل‌ها را انتخاب کن:"
        elif category == "betrayal":
            enabled = bool(settings.get("admin_betrayal", False))
            keyboard = [[{"text": "خاموش کردن" if enabled else "روشن کردن",
                          "callback_data": f"betrayal:{group_id}",
                          "style": "danger" if enabled else "success"}],
                        [{"text": "بازگشت", "callback_data": f"lockcat:root:{group_id}",
                          "style": "primary"}]]
            text = ("🛡 خیانت ادمین\n\nاگر مدیری در ۳۰ دقیقه ۳ عضو یا بیشتر را مسدود کند، "
                    "ربات تلاش می‌کند دسترسی مدیریتی او را لغو و عضو آخر را آزاد کند."
                    if not enabled else "🛡 این قابلیت روشن است.")
        else:
            return
        await self.edit(chat_id, message_id, text, keyboard)

    async def warn_and_delete(self, chat_id: int, message: dict, reason: str):
        msg_id = message.get("message_id")
        sender = message.get("from") or {}
        user_id = sender.get("id")
        if not msg_id or not user_id:
            return
        await self.api("deleteMessage", chat_id=chat_id, message_id=msg_id)
        if self.db:
            async with self.db.acquire() as conn:
                row = await conn.fetchrow("""
                    SELECT last_warned_at FROM mega_group_warnings
                    WHERE chat_id=$1 AND user_id=$2
                """, chat_id, int(user_id))
                should_warn = not row or await conn.fetchval(
                    "SELECT $1::timestamptz <= NOW() - INTERVAL '5 hours'",
                    row["last_warned_at"]
                )
                if should_warn:
                    await conn.execute("""
                        INSERT INTO mega_group_warnings(chat_id,user_id,last_warned_at)
                        VALUES($1,$2,NOW())
                        ON CONFLICT(chat_id,user_id) DO UPDATE SET last_warned_at=NOW()
                    """, chat_id, int(user_id))
        else:
            should_warn = True
        if should_warn:
            name = sender.get("first_name") or "کاربر"
            notice = (f"⚠️ اخطار دوستانه برای {name}\n\n"
                      f"پیامت به‌دلیل رعایت‌نشدن قوانین گروه حذف شد.\n"
                      f"دلیل: {reason}\n\nلطفاً قوانین گروه را رعایت کن. 🌿")
            try:
                await self.send(int(user_id), notice)
            except Exception:
                await self.send(chat_id, notice)

    async def moderate_group_message(self, chat_id: int, message: dict) -> bool:
        sender = message.get("from") or {}
        user_id = int(sender.get("id") or 0)
        if not user_id:
            return False

        settings = await self.get_group_settings(chat_id)
        locks = settings.get("locks", {})
        chat_locks = settings.get("chat_locks", {})
        scheduled_lock = False
        intervals = []
        if self.db:
            now = datetime.now(TEHRAN).time().replace(tzinfo=None)
            async with self.db.acquire() as conn:
                intervals = await conn.fetch(
                    "SELECT start_time, end_time FROM mega_group_schedules WHERE chat_id=$1",
                    chat_id
                )
            for interval in intervals:
                start, end = interval["start_time"], interval["end_time"]
                if start <= end:
                    scheduled_lock = scheduled_lock or (start <= now < end)
                else:
                    scheduled_lock = scheduled_lock or (now >= start or now < end)

        text = (message.get("text") or message.get("caption") or "").strip()
        filters = []
        if text and self.db:
            async with self.db.acquire() as conn:
                filters = await conn.fetch(
                    "SELECT phrase FROM mega_group_filters WHERE chat_id=$1", chat_id
                )

        has_content_lock = any(bool(value) for value in locks.values())
        has_member_lock = bool(chat_locks.get("members") or scheduled_lock)
        has_any_filter = bool(filters)
        needs_admin_check = (
            not chat_locks.get("all")
            and (has_content_lock or has_member_lock or has_any_filter)
        )
        if not chat_locks.get("all") and not needs_admin_check:
            return False

        is_admin = False
        if needs_admin_check:
            member = await self.api("getChatMember", chat_id=chat_id, user_id=user_id)
            if not member.get("ok"):
                log.debug("Cannot verify member permissions in group %s; moderation skipped", chat_id)
                return False
            status = (member.get("result") or {}).get("status")
            is_admin = status in ("creator", "administrator", "owner")

        if chat_locks.get("all") or (has_member_lock and not is_admin):
            reason = "قفل زمان‌بندی‌شدهٔ چت فعال است" if scheduled_lock else "ارسال پیام در این زمان مجاز نیست"
            await self.warn_and_delete(chat_id, message, reason)
            return True
        if is_admin:
            return False

        reason = None
        if message.get("photo") and locks.get("photo"):
            reason = "ارسال عکس قفل است"
        elif (message.get("video") or message.get("video_note")) and locks.get("video"):
            reason = "ارسال ویدیو قفل است"
        elif message.get("voice") and locks.get("voice"):
            reason = "ارسال ویس قفل است"
        elif message.get("audio") and locks.get("audio"):
            reason = "ارسال صوت قفل است"
        elif (message.get("animation") or message.get("document") and
              (message.get("document") or {}).get("mime_type") == "image/gif") and locks.get("animation"):
            reason = "ارسال گیف قفل است"
        elif message.get("sticker") and locks.get("sticker"):
            reason = "ارسال استیکر قفل است"
        elif message.get("document") and locks.get("document"):
            reason = "ارسال فایل قفل است"
        elif message.get("forward_from") or message.get("forward_from_chat") or message.get("forward_origin"):
            if locks.get("forward"):
                reason = "ارسال پیام فورواردی قفل است"
        if not reason and text and locks.get("english") and any("a" <= ch.lower() <= "z" for ch in text):
            reason = "ارسال متن انگلیسی قفل است"
        if not reason and text and locks.get("link") and re.search(r"(https?://|www\.|t\.me/|ble\.ir/|@[A-Za-z0-9_]{3,})", text, re.I):
            reason = "ارسال لینک و آیدی قفل است"
        if not reason and text and locks.get("profanity"):
            bad_terms = settings.get("profanity_terms") or ["احمق", "بی‌شعور", "عوضی", "حرومزاده", "بی ادب"]
            if any(term and term.casefold() in text.casefold() for term in bad_terms):
                reason = "استفاده از واژه نامناسب مجاز نیست"
        if not reason and text and any(
            row["phrase"].casefold() in text.casefold() for row in filters
        ):
            reason = "این عبارت در فهرست فیلترهای گروه قرار دارد"
        if reason:
            await self.warn_and_delete(chat_id, message, reason)
            return True
        return False

    async def show_filters(self, chat_id: int, message_id: int, group_id: int):
        async with self.db.acquire() as conn:
            rows = await conn.fetch("SELECT id, phrase FROM mega_group_filters WHERE chat_id=$1 ORDER BY id", group_id)
        keyboard = []
        for row in rows:
            keyboard.append([
                {"text": f"✏️ {row['phrase'][:35]}", "callback_data": f"filteredit:{row['id']}:{group_id}"},
                {"text": "❌", "callback_data": f"filterdel:{row['id']}:{group_id}"}
            ])
        keyboard += [[{"text": "➕ افزودن عبارت فیلتر", "callback_data": f"filteradd:{group_id}"}],
                     [{"text": " بازگشت", "callback_data": f"lockcat:chat:{group_id}"}]]
        keyboard[-1][0]["text"] = " بازگشت"
        await self.edit(chat_id, message_id, "🧩 فیلترهای گروه\n\nبرای ویرایش یا حذف، روی عبارت موردنظر بزن:", keyboard)

    async def show_schedules(self, chat_id: int, message_id: int, group_id: int):
        async with self.db.acquire() as conn:
            rows = await conn.fetch(
                "SELECT id, start_time, end_time FROM mega_group_schedules WHERE chat_id=$1 ORDER BY id",
                group_id
            )
        keyboard = []
        for row in rows:
            start = row["start_time"].strftime("%H:%M")
            end = row["end_time"].strftime("%H:%M")
            keyboard.append([{"text": f"❌ {start} تا {end}", "callback_data": f"scheduledel:{row['id']}:{group_id}"}])
        keyboard += [
            [{"text": "➕ افزودن بازه زمانی", "callback_data": f"scheduleadd:{group_id}"}],
            [{"text": " بازگشت", "callback_data": f"lockcat:chat:{group_id}"}]
        ]
        description = "⏰ قفل زمان‌بندی‌شده\n\nدر بازه‌های ثبت‌شده، ارسال پیام برای ممبرها قفل می‌شود."
        if not rows:
            description += "\nهنوز بازه‌ای ثبت نشده است."
        else:
            description += "\nبرای حذف هر بازه روی آن بزن."
        await self.edit(chat_id, message_id, description, keyboard)

    async def check_admin_betrayal(self, update: dict):
        event = update.get("chat_member") or {}
        chat = event.get("chat") or {}
        old = event.get("old_chat_member") or {}
        new = event.get("new_chat_member") or {}
        actor = event.get("from") or {}
        target = (new.get("user") or {})
        if chat.get("type") not in ("group", "supergroup") or not actor.get("id") or not target.get("id"):
            return
        if old.get("status") not in ("member", "restricted") or new.get("status") != "kicked":
            return
        group_id, admin_id, banned_id = int(chat["id"]), int(actor["id"]), int(target["id"])
        settings = await self.get_group_settings(group_id)
        if not settings.get("admin_betrayal"):
            return
        if admin_id in (self.bot_id, self.owner_id):
            return
        async with self.db.acquire() as conn:
            await conn.execute("INSERT INTO mega_admin_bans(chat_id,admin_id,banned_user_id) VALUES($1,$2,$3)",
                               group_id, admin_id, banned_id)
            count = await conn.fetchval("""
                SELECT COUNT(*) FROM mega_admin_bans
                WHERE chat_id=$1 AND admin_id=$2 AND created_at > NOW() - INTERVAL '30 minutes'
            """, group_id, admin_id)
        if count == 3:
            actor_status = await self.api("getChatMember", chat_id=group_id, user_id=admin_id)
            current_status = (actor_status.get("result") or {}).get("status")
            if current_status != "administrator":
                return
            demote = await self.api("promoteChatMember", chat_id=group_id, user_id=admin_id,
                                    can_change_info=False, can_delete_messages=False,
                                    can_invite_users=False, can_restrict_members=False,
                                    can_pin_messages=False, can_promote_members=False)
            await self.api("unbanChatMember", chat_id=group_id, user_id=banned_id)
            await self.send(group_id,
                "🛡️ **هشدار امنیتی گروه**\n\n"
                "به‌دلیل ثبت سه مسدودسازی در بازهٔ ۳۰ دقیقه، دسترسی مدیریتی این مدیر لغو شد.\n"
                "ربات درخواست لغو مسدودسازی عضو آخر را نیز ارسال کرد.")
            if not demote.get("ok"):
                log.warning("Admin demotion failed for %s in %s: %s", admin_id, group_id, demote)

    async def handle_gif_text(self, chat_id: int, command_message_id: int,
                             replied: dict, overlay_text: str):
        media_type = None
        media = None
        filename = "media.bin"

        photos = replied.get("photo") or []
        if photos:
            media_type = "photo"
            media = photos[-1]
            filename = "photo.jpg"
        elif replied.get("video"):
            media_type = "video"
            media = replied["video"]
            filename = media.get("file_name") or "video.mp4"
        elif replied.get("animation"):
            media_type = "animation"
            media = replied["animation"]
            filename = media.get("file_name") or (
                "animation.gif" if "gif" in (media.get("mime_type") or "").lower()
                else "animation.mp4"
            )
        elif replied.get("document"):
            candidate = replied["document"]
            mime = (candidate.get("mime_type") or "").lower()
            name = candidate.get("file_name") or "media.bin"
            if mime == "image/gif" or name.lower().endswith(".gif"):
                media_type, media, filename = "animation", candidate, name
            elif mime.startswith("video/") or name.lower().endswith(
                (".mp4", ".mov", ".webm", ".m4v", ".mkv")
            ):
                media_type, media, filename = "video", candidate, name

        file_id = (media or {}).get("file_id")
        if not file_id:
            await self.send(chat_id, "روی یک عکس، ویدیو یا گیف ریپلای کن و بعد دستور «گیف متن» رو بفرست.")
            return

        if int((media or {}).get("file_size") or 0) > 20 * 1024 * 1024:
            await self.send(chat_id, "حجم فایل بیشتر از ۲۰ مگابایت است؛ یک فایل سبک‌تر بفرست.")
            return

        status_message = await self.send(chat_id, "دارم متن رو روی فایل قرار می‌دم؛ چند لحظه صبر کن… 🎬")
        try:
            raw, detected_name = await download_media(self.client, file_id)
            filename = filename or detected_name
            font_path = await get_font_path()

            if media_type == "photo":
                output = await asyncio.to_thread(
                    make_photo_with_text, raw, overlay_text, font_path
                )
                await self.client.send_photo(
                    chat_id,
                    InputFile(output, file_name="mega-gif-text.jpg"),
                    caption="✨ ساخته‌شده با مگا بات",
                    reply_to_message_id=command_message_id,
                )
            else:
                output = await make_animation_with_text(
                    raw, filename or detected_name, overlay_text, font_path
                )
                await self.client.send_animation(
                    chat_id,
                    InputFile(output, file_name="mega-gif-text.gif"),
                    caption="✨ ساخته‌شده با مگا بات",
                    reply_to_message_id=command_message_id,
                )

            if status_message and getattr(status_message, "id", None):
                try:
                    await self.client.delete_message(chat_id, status_message.id)
                except Exception:
                    pass
        except Exception as exc:
            log.exception("GIF text processing failed")
            if status_message and getattr(status_message, "id", None):
                try:
                    await self.client.edit_message(
                        chat_id,
                        status_message.id,
                        "❌ نتونستم این فایل رو پردازش کنم.\n"
                        "فرمت یا حجم فایل ممکنه پشتیبانی نشه؛ یک عکس، ویدیو یا گیف دیگه امتحان کن.",
                    )
                    return
                except Exception:
                    pass
            await self.send(chat_id, "❌ پردازش فایل ناموفق بود؛ یک فایل دیگه امتحان کن.")

    async def handle_update(self, update: dict):
        # Diagnostic trace: confirms which update types Bale actually delivers.
        log.info("Received update fields: %s", list(update.keys()))
        if update.get("chat_member"):
            await self.check_admin_betrayal(update)
            return
        member_update = update.get("my_chat_member")
        if member_update:
            chat = member_update.get("chat") or {}
            if chat.get("type") in ("group", "supergroup"):
                await self.remember_group(chat)
                old_member = member_update.get("old_chat_member") or {}
                new_member = member_update.get("new_chat_member") or {}
                old_status = old_member.get("status")
                new_status = new_member.get("status")
                active_statuses = ("member", "administrator", "creator")
                if new_status in active_statuses and old_status not in active_statuses:
                    welcome = (
                        "سلام به همه اعضای گروه! 👋❤️\n\n"
                        "خیلی خوشحالم که به جمع گرم شما دعوت شدم و قراره از این به بعد کنارتون باشم! 🌙✨️\n\n"
                        "من مگا بات هستم؛ برای مدیریت بهتر گروه و فراهم‌کردن امکانات مختلف، در کنار شما قرار گرفتم.\n\n"
                        "برای اینکه بتونید از تمام قابلیت‌ها و امکانات من استفاده کنید، لطفاً از بخش تنظیمات اعضای گروه، من رو به‌عنوان مدیر (ادمین) انتخاب کنید و دسترسی‌های لازم رو بهم بدید. ⚙️\n\n"
                        "بعد از مدیر شدن، کافیه عبارت «پنل» رو داخل گروه ارسال کنید تا راهنمای شروع و پنل مدیریت براتون نمایش داده بشه.\n\n"
                        "امیدوارم حضورم براتون مفید باشه و تجربه خوبی در کنار هم داشته باشیم! ❤️\n\n"
                        "با آرزوی روزهای خوب برای همگی؛ مگا بات 🌑"
                    )
                    await self.send(int(chat["id"]), welcome)
            return

        callback = update.get("callback_query")
        if callback:
            data = callback.get("data", "")
            message = callback.get("message") or {}
            chat_id = (message.get("chat") or {}).get("id")
            message_id = message.get("message_id")
            user_id = (callback.get("from") or {}).get("id")
            # A failed callback acknowledgement must not cancel the actual
            # button action. Bale can occasionally time out on this lightweight API.
            if callback.get("id"):
                try:
                    await self.answer_callback(callback["id"])
                except Exception:
                    log.warning("Callback acknowledgement failed; continuing action", exc_info=True)
            if not chat_id or not message_id or not user_id:
                return
            if data == "home" or data.startswith(("filters:", "schedule:", "gback:", "gclose:")):
                await self.clear_private_state(int(user_id))
            if data.startswith(("lockcat:", "locktoggle:", "chatlock:", "betrayal:",
                                "filters:", "filterdel:", "filteradd:", "filteredit:",
                                "schedule:", "scheduleadd:", "scheduledel:")):
                parts = data.split(":")
                try:
                    guarded_group_id = int(parts[-1])
                    actor_status = await self.get_member_status(guarded_group_id, int(user_id))
                    if actor_status not in ("creator", "administrator", "owner"):
                        await self.send(int(user_id), "فقط مدیران گروه اجازه تغییر تنظیمات را دارند.")
                        return
                except (ValueError, TypeError):
                    return
            if data == "home":
                text = (
                    f"{greeting()}\n\n"
                    f"سلام به نسخه v{self.version} مگا بات خوش اومدی ✨️\n"
                    "بگو چیکار کنیم؟😎"
                )
                await self.edit(int(chat_id), int(message_id), text, self.home_keyboard())
            elif data.startswith("gopenpv:"):
                group_id = int(data.split(":", 1)[1])
                await self.show_group_panel(int(user_id), group_id, int(user_id))
                await self.edit(int(chat_id), int(message_id),
                                "پنل مدیریت به گفت‌وگوی خصوصی‌ات ارسال شد. 💬", [])
            elif data.startswith("gopengroup:"):
                group_id = int(data.split(":", 1)[1])
                await self.show_group_panel(int(chat_id), group_id, int(user_id), int(message_id))
            elif data.startswith("gsection:"):
                _, section, group_id = data.split(":", 2)
                if section == "locks":
                    await self.show_lock_category(int(chat_id), int(message_id), int(group_id), "root")
                    return
                section_names = {
                    "locks": "قفل و دسترسی",
                    "welcome": "خوشامد",
                    "rules": "قوانین",
                    "logs": "لاگ",
                    "stats": "آمار گروه",
                }
                await self.edit(int(chat_id), int(message_id),
                                f"بخش «{section_names.get(section, 'پنل')}» برای این گروه در مرحله بعدی تکمیل می‌شه. 🌑",
                                [[{"text": "بازگشت به پنل", "callback_data": f"gback:{group_id}", "style": "primary"}],
                                 [{"text": "بستن پنل ✖️", "callback_data": f"gclose:{group_id}", "style": "danger"}]])
            elif data.startswith("lockcat:"):
                _, category, group_id = data.split(":", 2)
                await self.show_lock_category(int(chat_id), int(message_id), int(group_id), category)
            elif data.startswith("locktoggle:"):
                _, key, group_id = data.split(":", 2)
                group_id = int(group_id)
                settings = await self.get_group_settings(group_id)
                settings.setdefault("locks", {})[key] = not settings.get("locks", {}).get(key, False)
                await self.save_group_settings(group_id, settings)
                await self.show_lock_category(int(chat_id), int(message_id), group_id, "media")
            elif data.startswith("chatlock:"):
                _, key, group_id = data.split(":", 2)
                group_id = int(group_id)
                settings = await self.get_group_settings(group_id)
                settings.setdefault("chat_locks", {})[key] = not settings.get("chat_locks", {}).get(key, False)
                await self.save_group_settings(group_id, settings)
                await self.show_lock_category(int(chat_id), int(message_id), group_id, "chat")
            elif data.startswith("betrayal:"):
                group_id = int(data.split(":", 1)[1])
                settings = await self.get_group_settings(group_id)
                settings["admin_betrayal"] = not settings.get("admin_betrayal", False)
                await self.save_group_settings(group_id, settings)
                await self.show_lock_category(int(chat_id), int(message_id), group_id, "betrayal")
            elif data.startswith("filters:"):
                await self.show_filters(int(chat_id), int(message_id), int(data.split(":", 1)[1]))
            elif data.startswith("filterdel:"):
                _, filter_id, group_id = data.split(":", 2)
                async with self.db.acquire() as conn:
                    await conn.execute("DELETE FROM mega_group_filters WHERE id=$1 AND chat_id=$2",
                                       int(filter_id), int(group_id))
                await self.show_filters(int(chat_id), int(message_id), int(group_id))
            elif data.startswith("filteredit:"):
                _, filter_id, group_id = data.split(":", 2)
                await self.request_private_input(
                    int(chat_id), int(message_id), int(user_id), int(group_id),
                    {"type": "filter_edit", "filter_id": int(filter_id)},
                    "متن جدید عبارت فیلتر را در پیوی مگا بات بفرست:",
                    f"filters:{group_id}",
                )
            elif data.startswith("filteradd:"):
                group_id = int(data.split(":", 1)[1])
                await self.request_private_input(
                    int(chat_id), int(message_id), int(user_id), group_id,
                    {"type": "filter_add"},
                    "عبارت موردنظر را همین‌جا در پیوی بفرست تا به فیلترهای همین گروه اضافه شود.",
                    f"filters:{group_id}",
                )
            elif data.startswith("schedule:"):
                await self.show_schedules(int(chat_id), int(message_id), int(data.split(":", 1)[1]))
            elif data.startswith("scheduleadd:"):
                group_id = int(data.split(":", 1)[1])
                await self.request_private_input(
                    int(chat_id), int(message_id), int(user_id), group_id,
                    {"type": "schedule_add"},
                    "بازه را در همین پیوی به این شکل بفرست:\n22:00 تا 07:00\n\nدر این ساعت‌ها پیام اعضای گروه قفل می‌شود.",
                    f"schedule:{group_id}",
                )
            elif data.startswith("scheduledel:"):
                _, schedule_id, group_id = data.split(":", 2)
                async with self.db.acquire() as conn:
                    await conn.execute("DELETE FROM mega_group_schedules WHERE id=$1 AND chat_id=$2",
                                       int(schedule_id), int(group_id))
                await self.show_schedules(int(chat_id), int(message_id), int(group_id))
            elif data.startswith("gback:"):
                group_id = int(data.split(":", 1)[1])
                await self.show_group_panel(int(chat_id), group_id, int(user_id), int(message_id))
            elif data.startswith("gclose:"):
                await self.edit(int(chat_id), int(message_id), "پنل مدیریت بسته شد. 🌑", [])
            elif data == "add_group":
                await self.show_add_group(int(chat_id), int(message_id))
            elif data == "help":
                # Help is intentionally empty for now.
                return
            elif data.startswith("my_groups:"):
                try:
                    page = int(data.split(":", 1)[1])
                except ValueError:
                    page = 0
                await self.show_groups(int(chat_id), int(user_id), int(message_id), page)
            elif data.startswith("group:"):
                try:
                    group_id = int(data.split(":", 1)[1])
                except ValueError:
                    return
                await self.show_group_detail(int(chat_id), int(message_id), group_id, int(user_id))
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
            group_text = (message.get("text") or "").strip()
            group_command = " ".join(group_text.replace("\u200c", " ").split())
            group_command_base = group_command.split("@", 1)[0].strip().casefold()
            if group_command_base in ("/start", "/استارت", "start", "استارت"):
                sender_id = int((message.get("from") or {}).get("id") or 0)
                log.info("Group start command matched: chat=%s sender=%s", chat_id, sender_id)
                if sender_id:
                    await self.show_panel_location_choice(
                        int(chat_id), int(message.get("message_id") or 0),
                        int(chat_id), sender_id
                    )
                return

            # Bale reports a newly added bot through the message service field
            # "new_chat_members". Check the actual bot ID before welcoming.
            new_members = message.get("new_chat_members") or []
            if self.bot_id and any(
                int(member.get("id", 0)) == self.bot_id for member in new_members
            ):
                welcome = (
                    "سلام به همه اعضای گروه! 👋❤️\n\n"
                    "خیلی خوشحالم که به جمع گرم شما دعوت شدم و قراره از این به بعد کنارتون باشم! 🌙✨️\n\n"
                    "من مگا بات هستم؛ برای مدیریت بهتر گروه و فراهم‌کردن امکانات مختلف، در کنار شما قرار گرفتم.\n\n"
                    "برای اینکه بتونید از تمام قابلیت‌ها و امکانات من استفاده کنید، لطفاً از بخش تنظیمات اعضای گروه، من رو به‌عنوان مدیر (ادمین) انتخاب کنید و دسترسی‌های لازم رو بهم بدید. ⚙️\n\n"
                    "بعد از مدیر شدن، کافیه عبارت «پنل» رو داخل گروه ارسال کنید تا راهنمای شروع و پنل مدیریت براتون نمایش داده بشه.\n\n"
                    "امیدوارم حضورم براتون مفید باشه و تجربه خوبی در کنار هم داشته باشیم! ❤️\n\n"
                    "با آرزوی روزهای خوب برای همگی؛ مگا بات 🌑"
                )
                await self.send(int(chat_id), welcome)

            text = (message.get("text") or "").strip()
            sender_id = int((message.get("from") or {}).get("id", 0))
            left_member = message.get("left_chat_member") or {}
            actor = message.get("from") or {}
            if left_member.get("id") and actor.get("id") and int(left_member["id"]) != int(actor["id"]):
                await self.check_admin_betrayal({
                    "chat_member": {
                        "chat": chat,
                        "from": actor,
                        "old_chat_member": {"status": "member", "user": left_member},
                        "new_chat_member": {"status": "kicked", "user": left_member},
                    }
                })
            normalized_text = " ".join(text.replace("\u200c", " ").split())
            gif_match = re.match(r"^گیف\s+متن(?:\s*[:：]\s*|\s+)?(.*)$", normalized_text)
            if gif_match:
                overlay_text = (gif_match.group(1) or "").strip()
                replied = message.get("reply_to_message") or {}
                if not replied:
                    await self.send(int(chat_id),
                                    "برای استفاده، روی عکس، ویدیو یا گیف ریپلای کن و بنویس:\n"
                                    "گیف متن متن دلخواه")
                elif not overlay_text:
                    await self.send(int(chat_id),
                                    "متن روی فایل رو هم بعد از دستور بنویس؛ مثلاً:\n"
                                    "گیف متن سلام به همه ❤️")
                else:
                    await self.handle_gif_text(int(chat_id), int(message.get("message_id")),
                                               replied, overlay_text)
                return
            command_text = normalized_text.split("@", 1)[0].strip().casefold()
            sender_id = int((message.get("from") or {}).get("id") or 0)
            log.info(
                "Group message classified: chat=%s sender=%s has_text=%s length=%s panel=%s",
                chat_id, sender_id, bool(text), len(text), command_text in ("پنل", "panel", "/panel")
            )
            if command_text in ("پنل", "panel", "/panel") or command_text.startswith(("پنل ", "پنل:", "پنل：", "panel ")):
                log.info("Group panel command matched in chat %s", chat_id)
                await self.show_panel_location_choice(
                    int(chat_id), int(message.get("message_id") or 0),
                    int(chat_id), sender_id
                )
                return
            if await self.moderate_group_message(int(chat_id), message):
                return
            return
        text = (message.get("text") or "").strip()
        normalized_private = " ".join(text.replace("\u200c", " ").split())
        private_command = normalized_private.split("@", 1)[0].strip().casefold()
        log.info(
            "Private message classified: chat=%s has_text=%s length=%s start=%s",
            chat_id, bool(text), len(text), private_command in ("/start", "/استارت", "start", "استارت")
        )
        if private_command in ("/start", "/استارت", "start", "استارت"):
            await self.start_private(int(chat_id))
            return
        sender_id = int((message.get("from") or {}).get("id") or chat_id)
        if text and await self.handle_private_input(sender_id, text):
            return

    def run(self):
        self.client.run(timeout=self.poll_timeout)
