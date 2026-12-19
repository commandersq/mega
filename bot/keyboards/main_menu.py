"""Cross-platform Persian game menus — aligned with reference menus_v4."""
from __future__ import annotations

from bot.ui.menus_v4 import (
    main_menu_text as ng_main_menu_text,
    main_rows,
    more_hub_rows,
    more_hub_text,
)
from bot.peyk_adapt import inline_markup_from_rows, reply_markup_from_rows
from peyk.keyboard import InlineButton, InlineKeyboardBuilder


def main_menu_text(has_country: bool = False, country_label: str | None = None) -> str:
    return ng_main_menu_text(has_country, country_label)


def main_menu_keyboard(is_owner: bool = False):
    return reply_markup_from_rows(main_rows(is_owner=is_owner))


def more_menu_keyboard():
    return reply_markup_from_rows([
        ["🤝 اتحادها", "🕊 پیمان صلح"],
        ["🛢 نفت و انرژی", "🏭 صنعت و کارگاه"],
        ["📜 قوانین و بیانیه‌ها", "📊 گزارش‌ها"],
        ["🎁 دعوت دوستان", "ℹ️ درباره بازی"],
        ["🎫 پشتیبانی"],
        ["⬅️ بازگشت به منو", "🏠 خانه"],
    ])


def more_hub_inline():
    return inline_markup_from_rows(more_hub_rows())


def country_menu_keyboard():
    return reply_markup_from_rows([
        ["🏛 کنترل کشور"],
        ["✅ عضویت NPT", "🚪 خروج NPT"],
        ["📦 انبار", "💰 اقتصاد"],
        ["🛒 فروشگاه", "📜 گزارش"],
        ["🔙 بازگشت", "🏠 خانه"],
    ])


def countries_page_text(total: int, page: int, pages: int) -> str:
    return (
        "🗺 انتخاب کشور\n"
        "━━━━━━━━━━━━\n"
        f"تعداد کل: {total:,}\n"
        f"صفحه {page + 1} از {pages}\n\n"
        "یک کشور آزاد را انتخاب کنید."
    )


def countries_page_keyboard(rows: list[dict], *, page: int = 0, pages: int = 1):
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
            builder.row(
                InlineButton(text=pair[0][0], callback_data=pair[0][1]),
                InlineButton(text=pair[1][0], callback_data=pair[1][1]),
                width=2,
            )
            pair = []
    if pair:
        builder.row(InlineButton(text=pair[0][0], callback_data=pair[0][1]), width=1)
    nav = []
    if page > 0:
        nav.append(InlineButton(text="⬅️ قبلی", callback_data=f"ww:countries:{page - 1}"))
    if page + 1 < pages:
        nav.append(InlineButton(text="بعدی ➡️", callback_data=f"ww:countries:{page + 1}"))
    if nav:
        builder.row(*nav, width=len(nav))
    builder.row(InlineButton(text="🏠 خانه", callback_data="ng:home"), width=1)
    return builder.as_markup()


def management_help() -> str:
    return (
        "🏛 کنترل کشور\n"
        "از دکمه‌های همین منو استفاده کنید.\n"
        "بازگشت: خانه"
    )
