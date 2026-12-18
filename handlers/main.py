import asyncio
import logging

from peyk import Bot, F
from peyk.keyboard import ReplyKeyboardBuilder

from config import PLATFORM_LABELS, OWNER_IDS, MAX_BOTS_PER_USER, MAX_ACTIVE_BOTS_PER_USER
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

    owner_id = str(OWNER_IDS.get(platform, "") or "")

    def owner_keyboard(rows):
        keyboard = ReplyKeyboardBuilder()
        sizes = []
        for row in rows:
            labels = list(row)
            if not labels:
                continue
            for label in labels:
                keyboard.button(text=label)
            sizes.append(len(labels))
        if sizes:
            keyboard.adjust(*sizes)
        return keyboard.as_markup(resize_keyboard=True, is_persistent=True)

    def owner_root_keyboard():
        return owner_keyboard([
            ("👥 لیست کاربران",),
            ("🤖 مدیریت ربات‌ها",),
            ("🛡 بن کاربر", "♻️ آنبن کاربر"),
            ("✉️ پیام شخصی", "📊 آمار کاربران"),
            ("📢 پیام همگانی",),
            ("↩️ بستن پنل",),
        ])

    def platform_keyboard(back=True):
        rows = [
            ("بله", "سروش"),
            ("تلگرام",),
        ]
        if back:
            rows.append(("انصراف",))
        return owner_keyboard(rows)

    def platform_from_label(label):
        return {
            "بله": "bale",
            "سروش": "splus",
            "سروش‌پلاس": "splus",
            "تلگرام": "telegram",
        }.get(label)

    def platform_label_for(key):
        return {"bale": "بله", "splus": "سروش", "telegram": "تلگرام"}.get(key, key)

    async def show_owner_users(message, selected_platform=None, offset=0):
        users = await manager.db.list_platform_users(selected_platform, offset=offset, limit=8)
        if not users:
            await _answer(message, "هنوز کاربری در این بخش ثبت نشده است.", reply_markup=owner_root_keyboard())
            return
        rows = []
        for item in users:
            label = f"👤 {platform_label_for(item.platform)} | {item.user_id}"
            rows.append((label,))
        nav = []
        if offset > 0:
            nav.append("⬅️ صفحه قبل")
        if len(users) == 8:
            nav.append("صفحه بعد ➡️")
        if nav:
            rows.append(tuple(nav))
        rows.append(("↩️ بازگشت به پنل مالک",))
        manager.set_state(platform, str(message.from_user.id),
                           f"owner_users:{selected_platform or 'all'}:{offset}")
        await _answer(message, "👥 فهرست کاربران\nبرای مشاهده جزئیات، روی کاربر موردنظر بزن:", reply_markup=owner_keyboard(rows))

    async def show_owner_user(message, target_platform, target_id):
        item = await manager.db.get_platform_user(target_platform, target_id)
        if not item:
            await _answer(message, "این کاربر در فهرست ثبت‌شده‌ها پیدا نشد.", reply_markup=owner_root_keyboard())
            return
        manager.set_state(platform, str(message.from_user.id), f"owner_user_detail:{target_platform}:{target_id}")
        status = "مسدود" if item.is_banned else "فعال"
        username = f"@{item.username}" if item.username else "ثبت نشده"
        await _answer(
            message,
            "👤 جزئیات کاربر\n\n"
            f"پیام‌رسان: {platform_label_for(target_platform)}\n"
            f"شناسه: {target_id}\n"
            f"نام: {item.first_name or 'ثبت نشده'}\n"
            f"نام کاربری: {username}\n"
            f"وضعیت: {status}\n"
            f"تعداد پیام‌ها: {item.message_count}",
            reply_markup=owner_keyboard([
                ("🚫 بن همین کاربر", "♻️ آنبن همین کاربر"),
                ("✉️ پیام به همین کاربر",),
                ("↩️ بازگشت به فهرست",),
            ]),
        )

    async def send_owner_broadcast(target, body):
        # Use the shared manager registry, not the platform of the owner panel
        # currently receiving the command.
        targets = ["bale", "splus", "telegram"] if target == "all" else [target]
        sent = failed = skipped = 0
        details = []
        for target_platform in targets:
            sender = manager.main_bots.get(target_platform)
            recipients = await manager.db.platform_user_ids(target_platform)
            if sender is None:
                skipped += 1
                details.append(
                    f"{platform_label_for(target_platform)}: ربات مادر متصل نیست "
                    f"(کاربر ثبت‌شده: {len(recipients)})"
                )
                logger.warning(
                    "Owner broadcast skipped: platform=%s; connected_platforms=%s",
                    target_platform, sorted(manager.main_bots.keys())
                )
                continue
            platform_sent = platform_failed = 0
            for recipient in recipients:
                try:
                    await sender.send_message(recipient, body)
                    sent += 1
                    platform_sent += 1
                except Exception:
                    failed += 1
                    platform_failed += 1
                    logger.exception(
                        "Owner broadcast delivery failed: platform=%s",
                        target_platform
                    )
                await asyncio.sleep(0.06)
            details.append(
                f"{platform_label_for(target_platform)}: موفق {platform_sent} | ناموفق {platform_failed}"
            )
        return sent, failed, skipped, details

    async def show_owner_bot_categories(message):
        await _answer(
            message,
            "🤖 مدیریت ربات‌های ساخته‌شده\nدسته‌بندی موردنظر را انتخاب کن:",
            reply_markup=owner_keyboard([
                ("🌐 همه ربات‌ها",),
                ("ربات‌های بله", "ربات‌های تلگرام"),
                ("ربات‌های روبیکا", "ربات‌های سروش"),
                ("↩️ بازگشت به پنل مالک",),
            ]),
        )

    async def show_managed_bots(message, selected_platform=None, offset=0):
        records = await manager.db.list_all_bots(selected_platform, offset=offset, limit=8)
        if not records:
            await _answer(message, "در این دسته هنوز رباتی ثبت نشده است.", reply_markup=owner_root_keyboard())
            return
        rows = []
        for record in records:
            name = record.username or record.display_name or f"ربات {record.id}"
            label = PLATFORM_LABELS.get(record.platform, record.platform)
            rows.append((f"🤖 #{record.id} | {label} | {name}",))
        nav = []
        if offset:
            nav.append("⬅️ صفحه قبل")
        if len(records) == 8:
            nav.append("صفحه بعد ➡️")
        if nav:
            rows.append(tuple(nav))
        rows.append(("↩️ بازگشت به دسته‌بندی",))
        manager.set_state(platform, str(message.from_user.id),
                          f"owner_managed_bots:{selected_platform or 'all'}:{offset}")
        await _answer(message, "🤖 فهرست ربات‌ها\nبرای مدیریت، روی ربات موردنظر بزن:", reply_markup=owner_keyboard(rows))

    async def show_managed_bot_detail(message, record):
        running = manager.running.get(record.id)
        live = bool(running and not running[1].done())
        warning_count = await manager.db.bot_warning_count(record.id)
        warnings = await manager.db.list_bot_warnings(record.id)
        platform_name = PLATFORM_LABELS.get(record.platform, record.platform)
        name = record.username or record.display_name or f"ربات {record.id}"
        if record.is_admin_banned:
            status = "⛔ مسدود توسط مدیریت"
        elif live:
            status = "🟢 در حال اجرا"
        elif record.is_active:
            status = "🟡 فعال ولی در حال اجرا نیست"
        else:
            status = "⚫ متوقف توسط مالک"
        lines = [
            "🛠 مدیریت ربات ساخته‌شده",
            "",
            f"شناسه ربات‌ساز: #{record.id}",
            f"شناسه ربات: {record.bot_user_id}",
            f"نام: {name}",
            f"پیام‌رسان: {platform_name}",
            f"شناسه سازنده: {record.owner_id}",
            f"وضعیت: {status}",
            f"اخطارها: {warning_count}/3",
        ]
        if warnings:
            lines += ["", "📋 سابقه اخطارها:"]
            for item in warnings[-3:]:
                lines.append(f"{item.warning_number}/3 — {item.reason}")
        rows = []
        if record.is_admin_banned:
            rows.append((f"♻️ رفع مسدودیت ربات #{record.id}",))
        else:
            rows.append((f"🚫 مسدودسازی ربات #{record.id}",))
        rows.append((f"⚠️ ثبت اخطار برای ربات #{record.id}",))
        rows.append(("↩️ بازگشت به فهرست ربات‌ها",))
        await _answer(message, "\n".join(lines), reply_markup=owner_keyboard(rows))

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
        banned = await manager.db.record_platform_user(
            platform, user.id, getattr(user, "username", ""), getattr(user, "first_name", "")
        )
        if banned and str(user.id) != owner_id:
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
            "👤 پروفایل شما\n\n"
            f"🆔 آیدی عددی: `{user.id}`\n"
            f"🔗 نام کاربری: {username_text}\n"
            f"🌐 پلتفرم: {platform_label}",
        )

    @bot.command("owner")
    async def owner_panel(message):
        if not manager.claim_message(platform, message):
            return
        user = message.from_user
        if not user or not owner_id or str(user.id) != owner_id:
            await _answer(message, "⛔ دسترسی به پنل مالک ندارید.")
            return
        await manager.db.record_platform_user(
            platform, user.id, getattr(user, "username", ""), getattr(user, "first_name", "")
        )
        chat = getattr(message, "chat", None)
        chat_type = getattr(chat, "type", "")
        chat_type = getattr(chat_type, "value", chat_type)
        if str(chat_type).lower() not in {"private", ""}:
            await _answer(message, "برای امنیت، پنل مالک را در گفت‌وگوی خصوصی باز کن.")
            return
        manager.clear_state(platform, str(user.id))
        counts = await manager.db.platform_user_counts()
        total = sum(counts.values())
        await _answer(
            message,
            "🛡 پنل مالک Dkgap\n\n"
            f"مجموع کاربران ثبت‌شده: {total}\n"
            f"بله: {counts.get('bale', 0)}\n"
            f"سروش: {counts.get('splus', 0)} | تلگرام: {counts.get('telegram', 0)}\n\n"
            "عملیات موردنظر را انتخاب کن:",
            reply_markup=owner_root_keyboard(),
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
        banned = await manager.db.record_platform_user(
            platform, user.id, getattr(user, "username", ""), getattr(user, "first_name", "")
        )
        if banned and uid != owner_id:
            return
        state = manager.get_state(platform, uid)

        if uid == owner_id and owner_id:
            if text == "↩️ بستن پنل":
                manager.clear_state(platform, uid)
                await _answer(message, "پنل مالک بسته شد.", reply_markup=main_keyboard())
                return

            if text == "👥 لیست کاربران":
                # The owner list is global, regardless of which mother bot opened the panel.
                await show_owner_users(message, None, 0)
                return
            if text == "🌐 کاربران همه پیام‌رسان‌ها":
                await show_owner_users(message, None, 0)
                return
            if text == "🤖 مدیریت ربات‌ها":
                manager.clear_state(platform, uid)
                await show_owner_bot_categories(message)
                return
            if text == "🌐 همه ربات‌ها":
                await show_managed_bots(message, None, 0)
                return
            bot_category_map = {
                "ربات‌های بله": "bale",
                "ربات‌های تلگرام": "telegram",
                "ربات‌های روبیکا": "rubika",
                "ربات‌های سروش": "splus",
            }
            if text in bot_category_map:
                await show_managed_bots(message, bot_category_map[text], 0)
                return
            if text == "📊 آمار کاربران":
                counts = await manager.db.platform_user_counts()
                total = sum(counts.values())
                await _answer(
                    message,
                    "📊 آمار کاربران\n\n"
                    f"کل (مجموع شناسه‌ها در پیام‌رسان‌ها): {total}\n"
                    f"بله: {counts.get('bale', 0)}\n"
                    f"سروش: {counts.get('splus', 0)}\n"
                    f"تلگرام: {counts.get('telegram', 0)}",
                    reply_markup=owner_root_keyboard(),
                )
                return
            if text in {"🛡 بن کاربر", "♻️ آنبن کاربر", "✉️ پیام شخصی"}:
                action = {"🛡 بن کاربر": "ban", "♻️ آنبن کاربر": "unban", "✉️ پیام شخصی": "dm"}[text]
                manager.set_state(platform, uid, f"owner_{action}_platform")
                prompt = "پیام‌رسان کاربر را انتخاب کن:" if action != "dm" else "پیام‌رسان مقصد را انتخاب کن:"
                await _answer(message, prompt, reply_markup=platform_keyboard())
                return
            if text == "📢 پیام همگانی":
                manager.set_state(platform, uid, "owner_broadcast_target")
                await _answer(
                    message,
                    "مقصد ارسال همگانی را انتخاب کن:",
                    reply_markup=owner_keyboard([
                        ("همگانی به پیام‌رسان بله",),
                        ("همگانی به سروش", "همگانی به تلگرام"),
                        ("همگانی به همه پیام‌رسان‌ها",),
                        ("انصراف",),
                    ]),
                )
                return

            if state and state.startswith("owner_managed_bots:"):
                _, selected, raw_offset = state.split(":", 2)
                offset = int(raw_offset)
                selected_platform = None if selected == "all" else selected
                if text == "صفحه بعد ➡️":
                    await show_managed_bots(message, selected_platform, offset + 8)
                    return
                if text == "⬅️ صفحه قبل":
                    await show_managed_bots(message, selected_platform, max(0, offset - 8))
                    return
                if text == "↩️ بازگشت به دسته‌بندی":
                    manager.clear_state(platform, uid)
                    await show_owner_bot_categories(message)
                    return
                if text.startswith("🤖 #"):
                    try:
                        bot_id = int(text.split("|", 1)[0].replace("🤖 #", "").strip())
                    except ValueError:
                        await _answer(message, "شناسه ربات نامعتبر است.")
                        return
                    record = await manager.db.get_bot(bot_id)
                    if record:
                        manager.set_state(platform, uid, f"owner_managed_bot:{bot_id}")
                        await show_managed_bot_detail(message, record)
                    else:
                        await _answer(message, "ربات پیدا نشد.", reply_markup=owner_root_keyboard())
                    return

            if state and state.startswith("owner_managed_bot:"):
                try:
                    bot_id = int(state.split(":", 1)[1])
                except ValueError:
                    manager.clear_state(platform, uid)
                    await _answer(message, "شناسه ربات نامعتبر است.", reply_markup=owner_root_keyboard())
                    return
                record = await manager.db.get_bot(bot_id)
                if not record:
                    manager.clear_state(platform, uid)
                    await _answer(message, "ربات پیدا نشد.", reply_markup=owner_root_keyboard())
                    return
                if text == f"🚫 مسدودسازی ربات #{bot_id}":
                    ok, result = await manager.moderate_bot(bot_id, True)
                    await _answer(message, result, reply_markup=owner_root_keyboard())
                    manager.clear_state(platform, uid)
                    return
                if text == f"♻️ رفع مسدودیت ربات #{bot_id}":
                    ok, result = await manager.moderate_bot(bot_id, False)
                    await _answer(message, result, reply_markup=owner_root_keyboard())
                    manager.clear_state(platform, uid)
                    return
                if text == f"⚠️ ثبت اخطار برای ربات #{bot_id}":
                    manager.set_state(platform, uid, f"owner_warning_reason:{bot_id}")
                    await _answer(message, "دلیل اخطار را بفرست. این دلیل برای سازندهٔ ربات ارسال و در سابقه ذخیره می‌شود.", reply_markup=owner_keyboard([("انصراف",)]))
                    return
                if text == "↩️ بازگشت به فهرست ربات‌ها":
                    manager.clear_state(platform, uid)
                    await show_managed_bots(message, None, 0)
                    return

            if state and state.startswith("owner_warning_reason:"):
                try:
                    bot_id = int(state.split(":", 1)[1])
                except ValueError:
                    manager.clear_state(platform, uid)
                    await _answer(message, "شناسه ربات نامعتبر است.", reply_markup=owner_root_keyboard())
                    return
                if text == "انصراف":
                    manager.clear_state(platform, uid)
                    await _answer(message, "ثبت اخطار لغو شد.", reply_markup=owner_root_keyboard())
                    return
                if not text.strip():
                    await _answer(message, "دلیل اخطار نمی‌تواند خالی باشد.")
                    return
                record = await manager.db.get_bot(bot_id)
                if not record:
                    manager.clear_state(platform, uid)
                    await _answer(message, "ربات پیدا نشد.", reply_markup=owner_root_keyboard())
                    return
                warning_id, warning_number, auto_banned = await manager.db.add_bot_warning(bot_id, text.strip())
                if not warning_id:
                    manager.clear_state(platform, uid)
                    await _answer(message, "ثبت اخطار ناموفق بود.", reply_markup=owner_root_keyboard())
                    return
                sender = manager.main_bots.get(record.platform)
                delivery = "در صف ارسال قرار گرفت؛ پس از اتصال ربات مادر ارسال می‌شود."
                if sender is not None:
                    notice = (
                        f"⚠️ اخطار {warning_number}/3 برای ربات شما\n"
                        f"شناسه ربات: #{record.id}\n"
                        f"دلیل: {text.strip()}\n"
                    )
                    if auto_banned:
                        notice += "⛔ با ثبت اخطار سوم، ربات شما توسط مدیریت ربات‌ساز مسدود شده است."
                    try:
                        await sender.send_message(record.owner_id, notice)
                        await manager.db.mark_bot_warning_delivered(warning_id)
                        delivery = "برای سازنده ارسال شد."
                    except Exception:
                        logger.warning("Immediate moderation warning delivery failed for bot_id=%s", bot_id, exc_info=True)
                if auto_banned:
                    await manager.stop(bot_id)
                manager.clear_state(platform, uid)
                await _answer(
                    message,
                    f"اخطار {warning_number}/3 ثبت شد.\n{delivery}"
                    + ("\n⛔ ربات با اخطار سوم به‌صورت خودکار مسدود شد." if auto_banned else ""),
                    reply_markup=owner_root_keyboard(),
                )
                return

            if state and state.startswith("owner_users:"):
                _, selected, raw_offset = state.split(":", 2)
                offset = int(raw_offset)
                selected_platform = None if selected == "all" else selected
                if text == "صفحه بعد ➡️":
                    await show_owner_users(message, selected_platform, offset + 8)
                    return
                if text == "⬅️ صفحه قبل":
                    await show_owner_users(message, selected_platform, max(0, offset - 8))
                    return
                if text == "↩️ بازگشت به پنل مالک":
                    manager.clear_state(platform, uid)
                    await _answer(message, "پنل مالک", reply_markup=owner_root_keyboard())
                    return
                if text.startswith("👤 ") and " | " in text:
                    label, target_id = text[len("👤 "):].split(" | ", 1)
                    target_platform = platform_from_label(label)
                    if target_platform:
                        await show_owner_user(message, target_platform, target_id.strip())
                    return

            if state and state.startswith("owner_user_detail:"):
                _, target_platform, target_id = state.split(":", 2)
                if text == "🚫 بن همین کاربر" or text == "♻️ آنبن همین کاربر":
                    changed = await manager.db.set_platform_user_banned(
                        target_platform, target_id, text == "🚫 بن همین کاربر"
                    )
                    await _answer(
                        message,
                        "وضعیت کاربر به‌روزرسانی شد." if changed else "کاربر پیدا نشد.",
                        reply_markup=owner_root_keyboard(),
                    )
                    manager.clear_state(platform, uid)
                    return
                if text == "✉️ پیام به همین کاربر":
                    manager.set_state(platform, uid, f"owner_dm_text:{target_platform}:{target_id}")
                    await _answer(message, "متن پیام خصوصی را بفرست:", reply_markup=owner_keyboard([("انصراف",)]))
                    return
                if text == "↩️ بازگشت به فهرست":
                    manager.clear_state(platform, uid)
                    await show_owner_users(message, None, 0)
                    return

            if state in {"owner_ban_platform", "owner_unban_platform", "owner_dm_platform"}:
                target_platform = platform_from_label(text)
                if not target_platform:
                    if text == "انصراف":
                        manager.clear_state(platform, uid)
                        await _answer(message, "عملیات لغو شد.", reply_markup=owner_root_keyboard())
                    else:
                        await _answer(message, "یکی از پیام‌رسان‌های فهرست را انتخاب کن.", reply_markup=platform_keyboard())
                    return
                action = state.split("_")[1]
                manager.set_state(platform, uid, f"owner_{action}_id:{target_platform}")
                await _answer(message, "شناسه عددی کاربر را بفرست:", reply_markup=owner_keyboard([("انصراف",)]))
                return

            if state and state.startswith("owner_ban_id:"):
                target_platform = state.split(":", 1)[1]
                if not text.isdigit():
                    await _answer(message, "شناسه باید عددی باشد. دوباره بفرست یا انصراف را بزن.")
                    return
                changed = await manager.db.set_platform_user_banned(target_platform, text, True)
                manager.clear_state(platform, uid)
                await _answer(message, "کاربر بن شد." if changed else "این کاربر در آن پیام‌رسان ثبت نشده است.", reply_markup=owner_root_keyboard())
                return

            if state and state.startswith("owner_unban_id:"):
                target_platform = state.split(":", 1)[1]
                if not text.isdigit():
                    await _answer(message, "شناسه باید عددی باشد. دوباره بفرست یا انصراف را بزن.")
                    return
                changed = await manager.db.set_platform_user_banned(target_platform, text, False)
                manager.clear_state(platform, uid)
                await _answer(message, "کاربر آنبن شد." if changed else "این کاربر در آن پیام‌رسان ثبت نشده است.", reply_markup=owner_root_keyboard())
                return

            if state and state.startswith("owner_dm_id:"):
                target_platform = state.split(":", 1)[1]
                if not text.isdigit():
                    await _answer(message, "شناسه باید عددی باشد. دوباره بفرست یا انصراف را بزن.")
                    return
                target_user = await manager.db.get_platform_user(target_platform, text)
                if not target_user:
                    await _answer(message, "کاربر در فهرست این پیام‌رسان پیدا نشد.", reply_markup=owner_root_keyboard())
                    manager.clear_state(platform, uid)
                    return
                manager.set_state(platform, uid, f"owner_dm_text:{target_platform}:{text}")
                await _answer(message, "متن پیام خصوصی را بفرست:", reply_markup=owner_keyboard([("انصراف",)]))
                return

            if state and state.startswith("owner_dm_text:"):
                _, target_platform, target_id = state.split(":", 2)
                if text == "انصراف":
                    manager.clear_state(platform, uid)
                    await _answer(message, "ارسال لغو شد.", reply_markup=owner_root_keyboard())
                    return
                sender = manager.main_bots.get(target_platform)
                target_user = await manager.db.get_platform_user(target_platform, target_id)
                if not sender or not target_user:
                    result = "ربات مادر این پیام‌رسان در حال حاضر متصل نیست یا کاربر پیدا نشد."
                else:
                    try:
                        await sender.send_message(target_id, text)
                        result = "پیام خصوصی ارسال شد."
                    except Exception:
                        logger.exception("Owner direct message failed on %s", target_platform)
                        result = "ارسال پیام ناموفق بود؛ ممکن است کاربر ربات را مسدود کرده باشد."
                manager.clear_state(platform, uid)
                await _answer(message, result, reply_markup=owner_root_keyboard())
                return

            if state == "owner_broadcast_target":
                mapping = {
                    "همگانی به پیام‌رسان بله": "bale",
                    "همگانی به سروش": "splus",
                    "همگانی به تلگرام": "telegram",
                    "همگانی به همه پیام‌رسان‌ها": "all",
                }
                target = mapping.get(text)
                if not target:
                    if text == "انصراف":
                        manager.clear_state(platform, uid)
                        await _answer(message, "ارسال لغو شد.", reply_markup=owner_root_keyboard())
                    else:
                        await _answer(message, "مقصد را از دکمه‌ها انتخاب کن.")
                    return
                manager.set_state(platform, uid, f"owner_broadcast_text:{target}")
                await _answer(message, "متن پیام همگانی را بفرست. قبل از ارسال، پیش‌نمایش و تأیید می‌گیری.", reply_markup=owner_keyboard([("انصراف",)]))
                return

            if state and state.startswith("owner_broadcast_text:"):
                target = state.split(":", 1)[1]
                if text == "انصراف":
                    manager.clear_state(platform, uid)
                    await _answer(message, "ارسال لغو شد.", reply_markup=owner_root_keyboard())
                    return
                manager.set_state(platform, uid + ":owner_broadcast_text", text)
                manager.set_state(platform, uid, f"owner_broadcast_confirm:{target}")
                target_label = "همه پیام‌رسان‌ها" if target == "all" else platform_label_for(target)
                await _answer(
                    message,
                    f"پیش‌نمایش همگانی برای {target_label}:\n\n{text}\n\nبرای ارسال «تأیید ارسال» و برای لغو «انصراف» را بزن.",
                    reply_markup=owner_keyboard([("تأیید ارسال", "انصراف")]),
                )
                return

            if state and state.startswith("owner_broadcast_confirm:"):
                target = state.split(":", 1)[1]
                if text != "تأیید ارسال":
                    manager.clear_state(platform, uid)
                    manager.clear_state(platform, uid + ":owner_broadcast_text")
                    await _answer(message, "ارسال لغو شد.", reply_markup=owner_root_keyboard())
                    return
                body = manager.get_state(platform, uid + ":owner_broadcast_text") or ""
                manager.clear_state(platform, uid)
                manager.clear_state(platform, uid + ":owner_broadcast_text")
                await _answer(message, "ارسال همگانی شروع شد؛ نتیجه تا پایان محاسبه می‌شود...")
                sent, failed, skipped, details = await send_owner_broadcast(target, body)
                details_text = "\n".join(details) if details else "موردی برای ارسال وجود نداشت."
                await _answer(
                    message,
                    f"✅ ارسال همگانی تمام شد.\nموفق: {sent}\nناموفق: {failed}\nپیام‌رسان‌های بدون اتصال: {skipped}\n\nجزئیات هر پیام‌رسان:\n{details_text}",
                    reply_markup=owner_root_keyboard(),
                )
                return

            if text == "انصراف" and state and state.startswith("owner_"):
                manager.clear_state(platform, uid)
                manager.clear_state(platform, uid + ":owner_broadcast_text")
                await _answer(message, "عملیات لغو شد.", reply_markup=owner_root_keyboard())
                return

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
                "👤 پروفایل شما\n\n"
                f"🆔 آیدی عددی: `{user.id}`\n"
                f"🔗 نام کاربری: {username_text}\n"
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
