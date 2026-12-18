from peyk.keyboard import ReplyKeyboardBuilder


def _build_keyboard(rows):
    """Create a platform-neutral reply keyboard."""
    keyboard = ReplyKeyboardBuilder()
    row_sizes = []
    for row in rows:
        labels = list(row)
        if not labels:
            continue
        for label in labels:
            keyboard.button(text=label)
        row_sizes.append(len(labels))
    if row_sizes:
        keyboard.adjust(*row_sizes)
    return keyboard.as_markup(resize_keyboard=True, is_persistent=True)


def main_keyboard():
    return _build_keyboard([
        ("⚙️ تنظیمات ربات",),
        ("🎧 پشتیبانی", "📖 راهنما"),
    ])


def settings_keyboard():
    return _build_keyboard([
        ("➕ افزودن ربات جدید", "🤖 ربات‌های من"),
        ("↩️ بازگشت به منوی اصلی",),
    ])


def bot_list_keyboard(records):
    rows = []
    for record in records:
        name = record.username or record.display_name or f"ربات {record.id}"
        status = "🟢" if record.is_active else "⚫"
        rows.append((f"🛠 مدیریت #{record.id}",))
    rows.append(("➕ افزودن ربات", "↩️ منوی اصلی"))
    return _build_keyboard(rows)


def bot_actions_keyboard(bot_id, is_active):
    rows = [
        (f"📊 آمار #{bot_id}",),
        (f"🔄 راه‌اندازی مجدد #{bot_id}",),
    ]
    if is_active:
        rows.append((f"⏸ توقف #{bot_id}",))
    else:
        rows.append((f"▶️ روشن کردن #{bot_id}",))
    rows.extend([
        (f"🗑 حذف #{bot_id}",),
        ("🤖 بازگشت به ربات‌های من", "↩️ منوی اصلی"),
    ])
    return _build_keyboard(rows)


def delete_bot_keyboard(bot_id):
    return _build_keyboard([
        (f"تأیید حذف #{bot_id}", "انصراف"),
    ])


def owner_entry_keyboard():
    return _build_keyboard([
        ("🛠 پنل مدیریت",),
    ])


def owner_keyboard():
    return _build_keyboard([
        ("⚙️ مدیریت ربات", "📊 آمار اعضا"),
        ("📢 ارسال همگانی", "🗑️ حذف ربات"),
    ])


def cancel_keyboard():
    return _build_keyboard([("انصراف",)])


def confirm_delete_keyboard():
    return _build_keyboard([("تأیید حذف", "انصراف")])
