"""Bale API polling and private menu experience for MEGA BOT."""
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
GROUPS_PER_PAGE = 6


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
        if keyboard is not None:
            data["reply_markup"] = {"inline_keyboard": keyboard}
        return await self.api("sendMessage", **data)

    async def edit(self, chat_id: int, message_id: int, text: str, keyboard=None):
        data = {"chat_id": chat_id, "message_id": message_id, "text": text}
        if keyboard is not None:
            data["reply_markup"] = {"inline_keyboard": keyboard}
        return await self.api("editMessageText", **data)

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
        if not chat_id or not user_id:
            return False
        result = await self.api("getChatMember", chat_id=chat_id, user_id=user_id)
        member = result.get("result") or {}
        return member.get("status") in ("creator", "administrator", "owner")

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
                        [[{"text": "بازگشت به منو", "callback_data": "home"}]])

    async def show_groups(self, chat_id: int, user_id: int, message_id: int, page: int = 0):
        if not self.db:
            await self.edit(chat_id, message_id, "دیتابیس هنوز آماده نیست؛ کمی بعد دوباره امتحان کن.",
                            [[{"text": "بازگشت به منو", "callback_data": "home"}]])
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
        keyboard.append([{"text": "بازگشت به منو", "callback_data": "home"}])
        await self.edit(chat_id, message_id, body, keyboard)

    async def show_group_detail(self, chat_id: int, message_id: int, group_id: int, user_id: int):
        async with self.db.acquire() as conn:
            row = await conn.fetchrow(
                "SELECT title FROM mega_groups WHERE chat_id=$1", group_id
            )
        if not row or not await self.is_admin(group_id, user_id) or not await self.is_admin(group_id, self.bot_id):
            await self.edit(chat_id, message_id, "این گروه در دسترس نیست یا دسترسی مدیریت آن تأیید نشد.",
                            [[{"text": "بازگشت به گروه‌های من", "callback_data": "my_groups:0"}]])
            return
        await self.edit(
            chat_id, message_id,
            f"گروه: {row['title']}\nشناسه: {group_id}\n\nمگا بات و شما در این گروه مدیر هستید. 🌑",
            [[{"text": "بازگشت به گروه‌های من", "callback_data": "my_groups:0"}],
             [{"text": "بازگشت به منو", "callback_data": "home"}]],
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
        member = await self.api("getChatMember", chat_id=group_id, user_id=user_id)
        status = (member.get("result") or {}).get("status")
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
        member = await self.api("getChatMember", chat_id=group_id, user_id=user_id)
        status = (member.get("result") or {}).get("status")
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

    async def handle_update(self, update: dict):
        # Diagnostic trace: confirms which update types Bale actually delivers.
        log.info("Received update fields: %s", list(update.keys()))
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
            await self.answer_callback(callback["id"])
            if not chat_id or not message_id or not user_id:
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
                section_names = {
                    "locks": "قفل و دسترسی",
                    "welcome": "خوشامد",
                    "rules": "قوانین",
                    "logs": "لاگ",
                    "stats": "آمار گروه",
                }
                await self.edit(int(chat_id), int(message_id),
                                f"بخش «{section_names.get(section, 'پنل')}» برای این گروه در مرحله بعدی تکمیل می‌شه. 🌑",
                                [[{"text": "بازگشت به پنل", "callback_data": f"gback:{group_id}"}],
                                 [{"text": "بستن پنل ✖️", "callback_data": f"gclose:{group_id}", "style": "danger"}]])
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
            normalized_text = " ".join(text.replace("\\u200c", " ").split())
            command_text = normalized_text.split("@", 1)[0].strip()
            log.info("Group message received: chat_id=%s user_id=%s text=%r",
                     chat_id, (message.get("from") or {}).get("id"), text)
            if command_text == "پنل":
                log.info("Group panel command matched in chat %s", chat_id)
                await self.show_panel_location_choice(int(chat_id), int(message.get("message_id")),
                                                       int(chat_id), int((message.get("from") or {}).get("id", 0)))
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
