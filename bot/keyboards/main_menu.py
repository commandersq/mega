"""Cross-platform Persian game menus built with Peyk keyboards."""
from __future__ import annotations

from peyk.keyboard import ReplyButton, ReplyKeyboardBuilder


MAIN_MENU_ROWS = (
    ("🏛 کشور من", "💰 وضعیت اقتصاد"),
    ("⚔️ بخش نظامی", "🛒 فروشگاه جنگ"),
    ("📦 انبار تجهیزات", "🤝 اتحاد نظامی"),
    ("🌍 نقشه جهان", "📂 بخش‌های بیشتر"),
    ("🎫 پشتیبانی", "📖 راهنمای بازی"),
    ("🗺 انتخاب کشور",),
)

MORE_MENU_ROWS = (
    ("🤝 اتحادها", "🕊 پیمان صلح"),
    ("🛢 نفت و انرژی", "🏭 صنعت و کارگاه"),
    ("📜 قوانین و بیانیه‌ها", "📊 گزارش‌ها"),
    ("🎁 دعوت دوستان", "ℹ️ درباره بازی"),
    ("🎫 پشتیبانی",),
    ("⬅️ بازگشت به منو", "🏠 خانه"),
)


COUNTRY_MENU_ROWS = (
    ("🏛 کنترل کشور",),
    ("✅ عضویت NPT", "🚪 خروج NPT"),
    ("📦 انبار", "💰 اقتصاد"),
    ("🛒 فروشگاه", "📜 گزارش"),
    ("🔙 بازگشت", "🏠 خانه"),
)


def _reply_keyboard(rows: tuple[tuple[str, ...], ...]):
    builder = ReplyKeyboardBuilder(resize_keyboard=True, is_persistent=True)
    for row in rows:
        builder.row(*(ReplyButton(text=label) for label in row), width=len(row))
    return builder.as_markup()


def main_menu_keyboard(is_owner: bool = False):
    rows = list(MAIN_MENU_ROWS)
    if is_owner:
        rows.append(("🛡 پنل مدیریت",))
    return _reply_keyboard(tuple(rows))


def more_menu_keyboard():
    return _reply_keyboard(MORE_MENU_ROWS)


def country_menu_keyboard():
    return _reply_keyboard(COUNTRY_MENU_ROWS)

def countries_page_keyboard(rows: list[dict], page: int, total_pages: int):
    builder = ReplyKeyboardBuilder(resize_keyboard=True, is_persistent=True)
    pair = []
    for country in rows:
        flag = country.get("flag") or ""
        name = country.get("name_fa") or country.get("name_en") or country.get("country_code")
        label = f"{flag} {name}".strip()[:60]
        pair.append(ReplyButton(text=label))
        if len(pair) == 2:
            builder.row(*pair, width=2)
            pair = []
    if pair:
        builder.row(*pair, width=len(pair))
    nav = []
    if page > 0:
        nav.append(ReplyButton(text="⬅️ صفحه قبل"))
    if page + 1 < total_pages:
        nav.append(ReplyButton(text="➡️ صفحه بعد"))
    if nav:
        builder.row(*nav, width=len(nav))
    builder.row(ReplyButton(text="🏠 خانه"))
    return builder.as_markup()


def main_menu_text() -> str:
    return (
        "🎮 منوی اصلی WORLD WAR\n\n"
        "🏛 کشور و مدیریت — وضعیت کشور، اقتصاد و انتخاب کشور\n"
        "🛒 اقتصاد — فروشگاه، منابع، بازار آزاد و تجارت\n"
        "🤝 دیپلماسی — روابط خارجی، اتحاد و پیمان صلح\n"
        "📊 گزارش‌ها و اخبار جهان\n"
        "🎫 پشتیبانی و تنظیمات\n\n"
        "برای بازگشت از دکمه «⬅️ بازگشت به منو» استفاده کن."
    )


def countries_page_text(rows: list[dict], page: int, per_page: int = 10) -> str:
    start = page * per_page
    chunk = rows[start : start + per_page]
    lines = [f"🌍 انتخاب کشور (صفحه {page + 1})", "برای انتخاب، روی دکمهٔ نام کشور بزنید.", ""]
    for r in chunk:
        flag = r.get("flag") or ""
        name = r.get("name_fa") or r.get("name_en") or r.get("country_code")
        code = r.get("country_code")
        status = "❌ گرفته‌شده" if r.get("owner_player_id") else "✅ آزاد"
        lines.append(f"{flag} {name} ({code}) — {status}")
    total_pages = max(1, (len(rows) + per_page - 1) // per_page)
    lines.extend(["", f"صفحه {page + 1}/{total_pages}", "برای بازگشت از دکمهٔ خانه استفاده کنید."])
    return "\n".join(lines)


def management_help() -> str:
    return (
        "🏛 مدیریت کشور — دستورات فعال:\n"
        "• داشبورد کشور: «کشور من»\n"
        "• مالیات 0.15   ← نرخ ۰ تا ۰.۵\n"
        "• مخارج 0.12\n"
        "• سرمایه‌گذاری industry 1000\n"
        "• انتصاب finance علی رضایی\n"
        "• برکناری finance\n"
        "• تیک اقتصادی   ← یک دوره بودجه\n"
        "بازگشت: منو"
    )
