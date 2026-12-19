"""Cross-platform Persian game menus built with Peyk keyboards."""
from __future__ import annotations

from peyk.keyboard import InlineKeyboardBuilder, ReplyButton, ReplyKeyboardBuilder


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

def countries_page_keyboard(rows: list[dict], *, page: int = 0, pages: int = 1):
    """Inline country picker with stable page navigation and compact country callbacks."""
    builder = InlineKeyboardBuilder()
    pair = []
    for country in rows:
        flag = country.get("flag") or ""
        name = country.get("name_fa") or country.get("name_en") or country.get("country_code")
        code = str(country.get("country_code") or "").upper()
        if not code:
            continue
        pair.append((f"{flag} {name}".strip()[:55], f"ww:country:{code}"))
        if len(pair) == 2:
            builder.row(*(builder.button(text=label, callback_data=data) for label, data in pair), width=2)
            pair = []
    if pair:
        builder.row(*(builder.button(text=label, callback_data=data) for label, data in pair), width=len(pair))
    nav = []
    if page > 0:
        nav.append(builder.button(text="⬅️ قبلی", callback_data=f"ww:countries:{page - 1}"))
    if page + 1 < pages:
        nav.append(builder.button(text="بعدی ➡️", callback_data=f"ww:countries:{page + 1}"))
    if nav:
        builder.row(*nav, width=len(nav))
    builder.row(builder.button(text="⬅️ بازگشت به منو", callback_data="ww:menu"))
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


def countries_page_text(rows: list[dict], *, page: int = 0, pages: int = 1, total: int = 0) -> str:
    lines = [
        "🗺 انتخاب کشور",
        "━━━━━━━━━━━━━━",
        f"صفحه {page + 1} از {pages} | کشورهای آزاد: {total}",
        "کشورهای آزاد را از دکمه‌های زیر انتخاب کنید.",
        "هر بازیکن فقط می‌تواند یک کشور داشته باشد.",
        "",
    ]
    for r in rows:
        flag = r.get("flag") or ""
        name = r.get("name_fa") or r.get("name_en") or r.get("country_code")
        lines.append(f"{flag} {name}")
    if not rows:
        lines.append("در حال حاضر کشور آزادی برای انتخاب وجود ندارد.")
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
