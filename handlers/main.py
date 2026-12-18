import logging

from peyk import Bot, F

from config import PLATFORM_LABELS, MAX_BOTS_PER_USER, MAX_ACTIVE_BOTS_PER_USER
from keyboards import (
    main_keyboard,
    bot_list_keyboard,
    bot_actions_keyboard,
    delete_bot_keyboard,
    settings_keyboard,
)

logger = logging.getLogger(__name__)


async def _delete_sensitive_message(message):
    """Best-effort deletion of a private message containing a bot token."""
    try:
        delete_method = getattr(message, "delete", None)
        if callable(delete_method):
            result = delete_method()
            if hasattr(result, "__await__"):
                await result
            return True
        bot = getattr(message, "bot", None)
        chat_id = getattr(message, "chat_id", None)
        message_id = getattr(message, "message_id", None)
        delete_method = getattr(bot, "delete_message", None)
        if callable(delete_method) and chat_id is not None and message_id is not None:
            result = delete_method(chat_id, message_id)
            if hasattr(result, "__await__"):
                await result
            return True
    except Exception:
        logger.warning("Could not delete a private token message on this platform")
    return False


async def _answer(message, text, **kwargs):
    # Rubika's normalized Message.answer() always adds reply_to_message_id.
    # Send through the bound Bot facade instead, so the platform renderer can
    # produce a native chat_keypad and the request does not depend on reply
    # metadata being accepted by every Rubika chat/update type.
    bot = getattr(message, "bot", None)
    if getattr(bot, "platform", None) == "rubika":
        chat_id = getattr(message, "chat_id", None)
        if chat_id is not None:
            try:
                await bot.send_message(chat_id, text, **kwargs)
                return
            except Exception as exc:
                logger.exception("Rubika facade send failed")
                # Retry only an explicit API rejection. A timeout may mean the
                # first message was accepted, so retrying could duplicate it.
                if getattr(exc, "error_code", None) is not None:
                    try:
                        # Last-resort text-only send via the native client:
                        # no keyboard and no reply_to_message_id.
                        await bot.client.send_message(str(chat_id), str(text))
                        return
                    except Exception:
                        logger.exception("Rubika native text fallback failed")
                return

    try:
        await message.answer(text, **kwargs)
    except Exception as exc:
        logger.exception("Could not send bot response")
        # A platform may reject a keyboard payload while still accepting text.
        # Retry only explicit API errors; network timeouts could have sent already.
        if kwargs.get("reply_markup") is not None and getattr(exc, "error_code", None) is not None:
            fallback = dict(kwargs)
            fallback.pop("reply_markup", None)
            try:
                await message.answer(text, **fallback)
            except Exception:
                logger.exception("Text-only fallback failed for bot response")


def register_main_handlers(bot: Bot, manager, state_key: str):
    # Each mother bot manages child bots on its own messenger platform.
    platform = state_key
    platform_label = PLATFORM_LABELS[platform]

    async def show_bot_list(message, uid):
        records = await manager.db.list_bots(uid, platform=platform)
        if not records:
            await _answer(
                message,
                f"هنوز رباتی در پلتفرم {platform_label} ثبت نکرده‌ای.",
                reply_markup=main_keyboard(),
            )
            return

        lines = [f"🤖 ربات‌های شما در {platform_label}:", ""]
        for record in records:
            name = record.username or record.display_name or f"ربات {record.id}"
            status = "🟢 روشن" if record.is_active else "⚫ متوقف"
            lines.append(f"#{record.id} | {name} | {status}")
        lines.append("")
        lines.append("برای مدیریت هر ربات، دکمه مربوط به شناسه آن را انتخاب کن.")
        await _answer(
            message,
            "\n".join(lines),
            reply_markup=bot_list_keyboard(records),
        )

    async def show_bot_details(message, record):
        status = "🟢 روشن" if record.is_active else "⚫ متوقف"
        platform_name = PLATFORM_LABELS.get(record.platform, record.platform)
        name = record.username or record.display_name or f"ربات {record.id}"
        await _answer(
            message,
            "🛠 مدیریت ربات\n\n"
            f"شناسه: #{record.id}\n"
            f"نام: {name}\n"
            f"پلتفرم: {platform_name}\n"
            f"وضعیت ذخیره‌شده: {status}\n\n"
            "عملیات موردنظر را انتخاب کن:",
            reply_markup=bot_actions_keyboard(record.id, record.is_active),
        )

    @bot.command("start")
    async def start(message):
        if not manager.claim_message(platform, message):
            return
        user = message.from_user
        if not user:
            return
        manager.clear_state(platform, str(user.id))
        total_count, active_count = await manager.db.bot_counts(str(user.id), platform)
        first_name = getattr(user, "first_name", None) or getattr(user, "username", None) or "کاربر"
        welcome = (
            f"سلام {first_name} عزیز، خیلی خوش اومدی به ربات‌ساز دارکنایت!\n"
            "میتونی از طریق دکمه‌های کیبوردی تغییراتت رو انجام بدی (: \n\n"
            f"ربات در پلتفرم {platform_label} ران می‌باشد.\n"
            f"تعداد ربات‌های فعال شما: {active_count}/{MAX_ACTIVE_BOTS_PER_USER}\n"
            f"تعداد ربات‌های ثبت‌شده: {total_count}/{MAX_BOTS_PER_USER}\n"
            "━━━━━━━━━━━━━━\n"
            "دارکنایت استدیو؛ شما لایق بهترین‌ها هستید."
        )
        await _answer(message, welcome, reply_markup=main_keyboard())

    @bot.command("p")
    async def profile_command(message):
        if not manager.claim_message(platform, message):
            return
        user = message.from_user
        if not user:
            return
        username = getattr(user, "username", None)
        username_text = f"@{username.lstrip('@')}" if username else "ندارد"
        await _answer(
            message,
            "👤 پروفایل شما\\n\\n"
            f"🆔 آیدی عددی: `{user.id}`\\n"
            f"🔗 نام کاربری: {username_text}\\n"
            f"🌐 پلتفرم: {platform_label}",
        )

    @bot.command("panel")
    async def panel(message):
        if not manager.claim_message(platform, message):
            return
        if message.from_user:
            manager.clear_state(platform, str(message.from_user.id))
            await _answer(message, "منوی اصلی ربات‌ساز", reply_markup=main_keyboard())

    @bot.message(F.text)
    async def text_router(message):
        if not manager.claim_message(platform, message):
            return
        user = message.from_user
        if not user or message.text is None:
            return

        uid = str(user.id)
        text = message.text.strip()
        state = manager.get_state(platform, uid)

        if text.startswith("/"):
            return

        if text == "انصراف":
            manager.clear_state(platform, uid)
            await _answer(message, "عملیات لغو شد.", reply_markup=main_keyboard())
            return

        menu_buttons = {
            "➕ افزودن ربات",
            "➕ افزودن ربات جدید",
            "⚙️ تنظیمات ربات",
            "↩️ بازگشت به منوی اصلی",
            "🤖 ربات‌های من",
            "📖 راهنمای استفاده",
            "🎧 پشتیبانی",
            "↩️ منوی اصلی",
        }
        if state == "awaiting_token" and text not in menu_buttons:
            chat = getattr(message, "chat", None)
            chat_type = getattr(chat, "type", "")
            chat_type = getattr(chat_type, "value", chat_type)
            if str(chat_type).lower() != "private":
                await _answer(
                    message,
                    "برای امنیت، توکن ربات را فقط در گفت‌وگوی خصوصی با ربات مادر ارسال کن.",
                    reply_markup=main_keyboard(),
                )
                return

            manager.clear_state(platform, uid)
            # Remove the credential message before token validation or logging.
            token_message_deleted = await _delete_sensitive_message(message)
            try:
                ok, result, bot_id = await manager.register(uid, text, platform)
            except Exception:
                logger.exception("Bot registration failed for platform=%s", platform)
                await _answer(
                    message,
                    "ثبت ربات با خطای داخلی روبه‌رو شد. کمی بعد دوباره تلاش کن.",
                    reply_markup=main_keyboard(),
                )
                return
            if not token_message_deleted:
                result += "\n⚠️ پیام توکن به‌صورت خودکار حذف نشد؛ آن را دستی از گفت‌وگو پاک کن."
            await _answer(message, result, reply_markup=main_keyboard())
            return
        if state == "awaiting_token" and text in menu_buttons:
            manager.clear_state(platform, uid)

        if state and state.startswith("delete_confirm:"):
            try:
                bot_id = int(state.split(":", 1)[1])
            except (TypeError, ValueError):
                manager.clear_state(platform, uid)
                await _answer(message, "درخواست حذف نامعتبر بود.", reply_markup=main_keyboard())
                return

            if text == f"تأیید حذف #{bot_id}":
                manager.clear_state(platform, uid)
                deleted = await manager.delete(bot_id, uid)
                await _answer(
                    message,
                    "✅ ربات و اطلاعات آماری آن حذف شد." if deleted else "ربات پیدا نشد یا قبلاً حذف شده است.",
                    reply_markup=main_keyboard(),
                )
                return

        if text in {"پروفایل", "👤 پروفایل"}:
            username = getattr(user, "username", None)
            username_text = f"@{username.lstrip('@')}" if username else "ندارد"
            await _answer(
                message,
                "👤 پروفایل شما\\n\\n"
                f"🆔 آیدی عددی: `{user.id}`\\n"
                f"🔗 نام کاربری: {username_text}\\n"
                f"🌐 پلتفرم: {platform_label}",
                reply_markup=main_keyboard(),
            )
            return

        if text == "↩️ منوی اصلی":
            manager.clear_state(platform, uid)
            await _answer(message, "منوی اصلی", reply_markup=main_keyboard())
            return

        if text == "🤖 بازگشت به ربات‌های من" or text == "🤖 ربات‌های من":
            manager.clear_state(platform, uid)
            await show_bot_list(message, uid)
            return

        if text == "⚙️ تنظیمات ربات":
            manager.clear_state(platform, uid)
            await _answer(message, "⚙️ تنظیمات ربات\nیکی از بخش‌های زیر را انتخاب کن:", reply_markup=settings_keyboard())
            return

        if text == "↩️ بازگشت به منوی اصلی":
            manager.clear_state(platform, uid)
            await _answer(message, "منوی اصلی", reply_markup=main_keyboard())
            return

        if text in {"➕ افزودن ربات", "➕ افزودن ربات جدید"}:
            records = await manager.db.list_bots(uid, platform=platform)
            if len(records) >= MAX_BOTS_PER_USER:
                await _answer(
                    message,
                    f"⛔ هر {MAX_BOTS_PER_USER} اسلات شما در این پلتفرم پر است. "
                    "ابتدا یکی از ربات‌هایت را حذف کن.",
                    reply_markup=bot_list_keyboard(records),
                )
                return

            manager.set_state(platform, uid, "awaiting_token")
            await _answer(
                message,
                f"توکن ربات {platform_label} را ارسال کن.\n"
                f"ربات‌های ثبت‌شده: {len(records)}/{MAX_BOTS_PER_USER}\n"
                "⚠️ پیام حاوی توکن پس از دریافت باید از گفت‌وگو حذف شود؛ توکن را فقط در چت خصوصی بفرست.\n"
                "برای لغو، «انصراف» یا /panel را بزن.",
            )
            return

        if text in {"📖 راهنمای استفاده", "📖 راهنما"}:
            await _answer(
                message,
                "📖 راهنمای استفاده\n"
                f"۱. این ربات‌ساز روی {platform_label} کار می‌کند.\n"
                "۲. «افزودن ربات» را بزن و توکن ربات همین پلتفرم را بفرست.\n"
                "۳. پس از تأیید توکن، ربات اختصاصی اجرا می‌شود.\n"
                "۴. از «ربات‌های من» می‌توانی ربات را روشن، متوقف، راه‌اندازی مجدد یا حذف کنی.\n"
                "۵. در ربات اختصاصی /start یا /panel را بزن.",
                reply_markup=main_keyboard(),
            )
            return

        if text == "🎧 پشتیبانی":
            await _answer(
                message,
                "برای پشتیبانی، از راه ارتباطی رسمی مالک ربات‌ساز استفاده کن.",
                reply_markup=main_keyboard(),
            )
            return

        prefixes = (
            ("🛠 مدیریت #", "details"),
            ("▶️ روشن کردن #", "resume"),
            ("⏸ توقف #", "pause"),
            ("🔄 راه‌اندازی مجدد #", "restart"),
            ("📊 آمار #", "stats"),
            ("🗑 حذف #", "delete"),
        )
        for prefix, action in prefixes:
            if not text.startswith(prefix):
                continue
            try:
                bot_id = int(text[len(prefix):].strip())
            except ValueError:
                await _answer(message, "شناسه ربات معتبر نیست.", reply_markup=main_keyboard())
                return

            record = await manager.get_owned_record(bot_id, uid)
            if not record or record.platform != platform:
                await _answer(message, "ربات موردنظر پیدا نشد یا متعلق به شما نیست.", reply_markup=main_keyboard())
                return

            if action == "details":
                await show_bot_details(message, record)
            elif action == "resume":
                ok, result = await manager.resume(bot_id, uid)
                fresh = await manager.get_owned_record(bot_id, uid)
                await _answer(message, result, reply_markup=bot_actions_keyboard(bot_id, bool(fresh and fresh.is_active)))
            elif action == "pause":
                ok, result = await manager.pause(bot_id, uid)
                await _answer(message, result, reply_markup=bot_actions_keyboard(bot_id, False))
            elif action == "restart":
                ok, result = await manager.restart(bot_id, uid)
                fresh = await manager.get_owned_record(bot_id, uid)
                await _answer(message, result, reply_markup=bot_actions_keyboard(bot_id, bool(fresh and fresh.is_active)))
            elif action == "stats":
                stats = await manager.db.get_stats(bot_id)
                await _answer(
                    message,
                    f"📊 آمار ربات #{bot_id}\n\n"
                    f"کل اعضا: {stats['users']}\n"
                    f"عضو جدید امروز: {stats['today_new']}\n"
                    f"فعال امروز: {stats['active_today']}\n"
                    f"مجموع پیام‌ها: {stats['messages']}",
                    reply_markup=bot_actions_keyboard(bot_id, record.is_active),
                )
            elif action == "delete":
                manager.set_state(platform, uid, f"delete_confirm:{bot_id}")
                await _answer(
                    message,
                    f"⚠️ حذف ربات #{bot_id} دائمی است و آمار ذخیره‌شده آن نیز پاک می‌شود.\n"
                    f"برای تأیید، «تأیید حذف #{bot_id}» را بزن.",
                    reply_markup=delete_bot_keyboard(bot_id),
                )
            return

        await _answer(message, "از دکمه‌های منو استفاده کن یا /panel را بزن.", reply_markup=main_keyboard())
