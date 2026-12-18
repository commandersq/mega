import asyncio
import logging

from peyk import Bot, F
from keyboards import owner_keyboard, owner_entry_keyboard, cancel_keyboard, confirm_delete_keyboard

logger = logging.getLogger(__name__)

OWNER_MENU = {
    "⚙️ مدیریت ربات", "📊 آمار اعضا", "📢 ارسال همگانی", "🗑️ حذف ربات",
    "👥 مدیریت کاربران", "🛡️ مدیران", "⌨️ تنظیم کیبورد", "🔎 جستجوی کاربر",
    "➕ افزودن مدیر", "📋 فهرست مدیران", "➕ ساخت دکمه", "📑 فهرست دکمه‌ها",
    "📃 فهرست کاربران", "انصراف", "🛠 پنل مدیریت",
}


async def _answer(message, text, **kwargs):
    bot = getattr(message, "bot", None)
    if getattr(bot, "platform", None) == "rubika":
        chat_id = getattr(message, "chat_id", None)
        if chat_id is not None:
            try:
                await bot.send_message(chat_id, text, **kwargs)
                return
            except Exception:
                logger.exception("Rubika child-bot facade send failed")
                return
    try:
        await message.answer(text, **kwargs)
    except Exception:
        logger.exception("Could not send child-bot response")


def _owner_keyboard():
    from peyk.keyboard import ReplyKeyboardBuilder
    kb = ReplyKeyboardBuilder()
    for label in ("⚙️ مدیریت ربات", "📊 آمار اعضا", "📢 ارسال همگانی",
                  "👥 مدیریت کاربران", "🛡️ مدیران", "⌨️ تنظیم کیبورد",
                  "🔎 جستجوی کاربر", "🗑️ حذف ربات"):
        kb.button(text=label)
    kb.adjust(2, 2, 2, 2)
    return kb.as_markup(resize_keyboard=True, is_persistent=True)


def _simple_keyboard(*labels):
    from peyk.keyboard import ReplyKeyboardBuilder
    kb = ReplyKeyboardBuilder()
    for label in labels:
        kb.button(text=label)
    kb.adjust(2)
    return kb.as_markup(resize_keyboard=True, is_persistent=True)


def register_child_handlers(bot: Bot, bot_id: int, owner_id: str, manager, platform="bale"):
    @bot.command("start")
    async def start(message):
        if not manager.claim_message(bot_id, message):
            return
        user = message.from_user
        if not user:
            return
        await manager.db.record_message(bot_id, str(user.id))
        if (
            await manager.db.is_banned(bot_id, user.id)
            or await manager.db.is_platform_user_banned(platform, user.id)
        ):
            return
        await _answer(message, "سلام! به ربات خوش آمدید. 🤖")
        if str(user.id) == owner_id:
            await _answer(message, "شما مالک این ربات هستید. برای مدیریت /panel را بزنید.",
                          reply_markup=owner_entry_keyboard())

    @bot.command("panel")
    async def panel(message):
        if not manager.claim_message(bot_id, message):
            return
        user = message.from_user
        if user and str(user.id) == owner_id:
            manager.clear_state(bot_id, owner_id)
            await _answer(message, "پنل مدیریت ربات", reply_markup=_owner_keyboard())
        else:
            await _answer(message, "اجازه دسترسی به پنل مدیریت را ندارید.")

    @bot.command("stats")
    async def stats_command(message):
        if not manager.claim_message(bot_id, message):
            return
        user = message.from_user
        if user and str(user.id) == owner_id:
            stats = await manager.db.get_stats(bot_id)
            await _answer(message, _stats_text(stats), reply_markup=_owner_keyboard())

    @bot.message(F.text)
    async def messages(message):
        if not manager.claim_message(bot_id, message):
            return
        user = message.from_user
        if not user or message.text is None:
            return
        uid = str(user.id)
        text = message.text.strip()
        await manager.db.record_message(bot_id, uid)
        if (
            await manager.db.is_banned(bot_id, uid)
            or await manager.db.is_platform_user_banned(platform, uid)
        ):
            return

        is_owner = uid == owner_id
        admin = await manager.db.get_admin(bot_id, uid) if not is_owner else None
        level = 0 if is_owner else (admin.level if admin else 99)
        if not is_owner and not admin:
            custom = await manager.db.get_button(bot_id, text)
            if custom:
                if custom.is_ticket:
                    ticket_id = await manager.db.add_ticket(bot_id, uid, custom.response or "درخواست پشتیبانی")
                    await _answer(message, "درخواست شما ثبت شد. کد پیگیری: " + str(ticket_id))
                    await bot.send_message(owner_id, f"🎫 تیکت جدید #{ticket_id}\nکاربر: {uid}\nموضوع: {custom.response}")
                else:
                    await _answer(message, custom.response or "برای این دکمه پاسخی ثبت نشده است.")
                return
            await _answer(message, "پیامت دریافت شد.")
            return

        state = manager.get_state(bot_id, uid)
        if text.startswith("/") and text != "/panel":
            return

        if state == "broadcast_preview":
            if text in {"تأیید ارسال", "تأیید"}:
                manager.clear_state(bot_id, uid)
                recipients = await manager.db.user_ids(bot_id)
                sent = failed = 0
                await _answer(message, f"ارسال پیام برای {len(recipients)} کاربر شروع شد...")
                for recipient in recipients:
                    try:
                        await bot.send_message(recipient, manager.get_state(bot_id, uid + ":broadcast_text") or "")
                        sent += 1
                        await asyncio.sleep(0.08)
                    except Exception:
                        failed += 1
                await _answer(message, f"پایان ارسال همگانی.\nموفق: {sent}\nناموفق: {failed}", reply_markup=_owner_keyboard())
                return
            manager.clear_state(bot_id, uid)
            await _answer(message, "ارسال لغو شد.", reply_markup=_owner_keyboard())
            return

        if state == "broadcast_text":
            if text == "انصراف":
                manager.clear_state(bot_id, uid)
                await _answer(message, "لغو شد.", reply_markup=_owner_keyboard())
                return
            manager.set_state(bot_id, uid + ":broadcast_text", text)
            manager.set_state(bot_id, uid, "broadcast_preview")
            await _answer(message, "پیش‌نمایش پیام همگانی:\n\n" + text + "\n\nبرای ارسال «تأیید ارسال» و برای لغو «انصراف» را بفرست.",
                          reply_markup=_simple_keyboard("تأیید ارسال", "انصراف"))
            return

        if state == "add_admin":
            manager.clear_state(bot_id, uid)
            parts = text.split()
            target = parts[0].lstrip("@")
            if not target.isdigit():
                await _answer(message, "فعلاً افزودن مدیر فقط با شناسه عددی امکان‌پذیر است.")
            else:
                level_value = 3
                if len(parts) > 1 and parts[1].isdigit():
                    level_value = max(1, min(3, int(parts[1])))
                await manager.db.add_admin(bot_id, target, level_value)
                await _answer(message, f"مدیر {target} با سطح {level_value} ثبت شد.")
            return

        if state == "search_user":
            manager.clear_state(bot_id, uid)
            found = await manager.db.find_users(bot_id, text.lstrip("@"))
            if not found:
                await _answer(message, "کاربری پیدا نشد.")
            else:
                await _answer(message, "\n".join(f"شناسه: {x.user_id} | پیام‌ها: {x.message_count}" for x in found))
            return

        if state == "add_button_label":
            manager.set_state(bot_id, uid + ":button_label", text)
            manager.set_state(bot_id, uid, "add_button_response")
            await _answer(message, "متن پاسخ این دکمه را بفرست. برای دکمه پشتیبانی بنویس: /ticket")
            return

        if state == "add_button_response":
            label = manager.get_state(bot_id, uid + ":button_label")
            manager.clear_state(bot_id, uid)
            manager.clear_state(bot_id, uid + ":button_label")
            ticket = text == "/ticket"
            await manager.db.save_button(bot_id, label, "درخواست پشتیبانی" if ticket else text, ticket)
            await _answer(message, f"دکمه «{label}» ذخیره شد.", reply_markup=_owner_keyboard())
            return

        if state == "delete_confirm":
            manager.clear_state(bot_id, uid)
            if text == "تأیید حذف":
                await _answer(message, "درخواست حذف ثبت شد.")
                asyncio.create_task(manager.delete(bot_id, owner_id))
            else:
                await _answer(message, "حذف لغو شد.", reply_markup=_owner_keyboard())
            return

        if text in {"🛠 پنل مدیریت", "↩️ بازگشت"}:
            await _answer(message, "پنل مدیریت ربات", reply_markup=_owner_keyboard())
        elif text == "⚙️ مدیریت ربات":
            stats = await manager.db.get_stats(bot_id)
            me = await bot.me()
            await _answer(message, f"مدیریت @{me.username or 'bot'}\n\n{_stats_text(stats)}", reply_markup=_owner_keyboard())
        elif text in {"📊 آمار اعضا", "/stats"}:
            await _answer(message, _stats_text(await manager.db.get_stats(bot_id)), reply_markup=_owner_keyboard())
        elif text == "📢 ارسال همگانی":
            manager.set_state(bot_id, uid, "broadcast_text")
            await _answer(message, "متن پیام همگانی را ارسال کن. پیش از ارسال، پیش‌نمایش و تأیید می‌گیریم.", reply_markup=cancel_keyboard())
        elif text == "🛡️ مدیران":
            admins = await manager.db.list_admins(bot_id)
            lines = [f"{a.user_id} — سطح {a.level}" for a in admins] or ["هنوز مدیری ثبت نشده."]
            await _answer(message, "\n".join(lines), reply_markup=_simple_keyboard("➕ افزودن مدیر", "↩️ بازگشت"))
        elif text == "➕ افزودن مدیر":
            if level != 0:
                await _answer(message, "فقط مالک می‌تواند مدیر اضافه کند.")
            else:
                manager.set_state(bot_id, uid, "add_admin")
                await _answer(message, "شناسه عددی مدیر و در صورت تمایل سطح ۱ تا ۳ را بفرست. مثال: 123456 2", reply_markup=cancel_keyboard())
        elif text == "👥 مدیریت کاربران" or text == "📃 فهرست کاربران":
            users = await manager.db.list_users(bot_id, 0, 10)
            lines = [f"{i+1}. {x.user_id} | پیام: {x.message_count}" for i, x in enumerate(users)] or ["هنوز کاربری ثبت نشده."]
            await _answer(message, "👥 ده کاربر اخیر:\n" + "\n".join(lines) + "\nبرای جستجو از دکمه جستجوی کاربر استفاده کن.")
        elif text == "🔎 جستجوی کاربر":
            manager.set_state(bot_id, uid, "search_user")
            await _answer(message, "شناسه عددی کاربر را بفرست.", reply_markup=cancel_keyboard())
        elif text.startswith("بن ") or text.startswith("آنبن "):
            if level > 2:
                await _answer(message, "سطح دسترسی شما برای مدیریت مسدودسازی کافی نیست.")
            else:
                parts = text.split(maxsplit=1)
                if len(parts) == 2 and parts[1].isdigit():
                    await manager.db.set_banned(bot_id, parts[1], text.startswith("بن "))
                    await _answer(message, "وضعیت مسدودسازی به‌روزرسانی شد.")
        elif text == "⌨️ تنظیم کیبورد":
            buttons = await manager.db.list_buttons(bot_id)
            lines = [f"• {b.label}" + (" [پشتیبانی]" if b.is_ticket else "") for b in buttons] or ["هنوز دکمه‌ای نساخته‌ای."]
            await _answer(message, "دکمه‌های اختصاصی:\n" + "\n".join(lines), reply_markup=_simple_keyboard("➕ ساخت دکمه", "📑 فهرست دکمه‌ها", "↩️ بازگشت"))
        elif text == "➕ ساخت دکمه":
            manager.set_state(bot_id, uid, "add_button_label")
            await _answer(message, "نام دکمه جدید را بفرست.", reply_markup=cancel_keyboard())
        elif text == "📑 فهرست دکمه‌ها":
            buttons = await manager.db.list_buttons(bot_id)
            await _answer(message, "\n".join(f"{b.id}. {b.label}: {b.response}" for b in buttons) or "دکمه‌ای ثبت نشده.")
        elif text == "🗑️ حذف ربات":
            manager.set_state(bot_id, uid, "delete_confirm")
            await _answer(message, "برای حذف دائمی «تأیید حذف» را بفرست.", reply_markup=confirm_delete_keyboard())
        elif text == "انصراف":
            manager.clear_state(bot_id, uid)
            await _answer(message, "به پنل برگشتی.", reply_markup=_owner_keyboard())
        else:
            await _answer(message, "از گزینه‌های پنل استفاده کن.", reply_markup=_owner_keyboard())


def _stats_text(stats):
    return (
        "📊 آمار ربات\n"
        f"کل اعضا: {stats['users']}\n"
        f"عضو جدید امروز: {stats['today_new']}\n"
        f"فعال امروز: {stats['active_today']}\n"
        f"مجموع پیام‌ها: {stats['messages']}\n"
        "گروه‌ها: در API فعلی قابل شمارش نیستند."
    )
