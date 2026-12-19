"""Peyk handlers for World War NG — menus/callbacks aligned with reference."""
from __future__ import annotations

import logging
from typing import Any, Callable, Optional

from peyk import F

from bot.peyk_adapt import inline_markup_from_rows, reply_markup_from_rows
from bot.ui import menus_v4 as v4
from bot.ui.menus_v4 import (
    BTN_ALLY,
    BTN_COUNTRY,
    BTN_ECO,
    BTN_GUIDE,
    BTN_HOME,
    BTN_INV,
    BTN_MIL,
    BTN_MORE,
    BTN_OWNER,
    BTN_PICK,
    BTN_SHOP,
    BTN_TICKET,
    BTN_WORLD,
    MAIN_REPLY_BUTTONS,
)

log = logging.getLogger("worldwar.ng")

# Labels that NG owns exclusively (legacy text_router must ignore these)
NG_OWNED_TEXTS = set(MAIN_REPLY_BUTTONS) | {
    "🏠 خانه",
    "⬅️ بازگشت به منو",
    "بازگشت",
    "منو",
}


def _uid(obj) -> Optional[int]:
    user = getattr(obj, "from_user", None) or getattr(obj, "user", None)
    if user is None and hasattr(obj, "message"):
        user = getattr(obj.message, "from_user", None)
    if user is None:
        return None
    raw = getattr(user, "id", None)
    try:
        return int(raw) if raw is not None else None
    except (TypeError, ValueError):
        return None


def _names(message):
    user = getattr(message, "from_user", None) or getattr(message, "user", None)
    if user is None:
        return None, None
    username = getattr(user, "username", None)
    first = getattr(user, "first_name", None) or ""
    last = getattr(user, "last_name", None) or ""
    return username, ((first + " " + last).strip() or None)


async def _answer(message, text: str, reply_markup=None):
    text = str(text)[:4000]
    for fn_name in ("answer", "reply"):
        fn = getattr(message, fn_name, None)
        if callable(fn):
            try:
                await fn(text, reply_markup=reply_markup)
                return
            except TypeError:
                try:
                    await fn(text)
                    return
                except Exception:
                    pass
            except Exception:
                log.exception("answer via %s", fn_name)
    log.error("could not answer message")


async def _cb_answer(query, text: str = "", show_alert: bool = False):
    try:
        await query.answer(text or "", show_alert=show_alert)
    except Exception:
        pass


def _catalog(game):
    cat = getattr(game, "catalog", None)
    if callable(cat):
        try:
            cat = cat()
        except Exception:
            cat = None
    if isinstance(cat, dict) and cat:
        return cat
    try:
        from modules.ng.catalog import CATALOG
        return CATALOG
    except Exception:
        return {}


def register_ng_handlers(bot, game, settings: dict, *, is_owner_fn: Callable[[Any], bool]):
    def main_kb(message):
        return reply_markup_from_rows(v4.main_rows(is_owner=is_owner_fn(message)))

    async def ensure_player(message):
        pid = _uid(message)
        if not pid:
            return None
        username, display = _names(message)
        try:
            await game.touch_player(pid, username, display)
        except Exception:
            log.exception("touch_player")
        return pid

    async def player_code(pid: int) -> Optional[str]:
        for sql in (
            "SELECT country_code FROM ng_countries WHERE owner_player_id=$1 AND COALESCE(is_destroyed,0)=0 LIMIT 1",
            "SELECT country_code FROM ng_countries WHERE owner_player_id=$1 LIMIT 1",
            "SELECT country_code FROM countries WHERE owner_player_id=$1 LIMIT 1",
        ):
            try:
                row = await game.db.fetchrow(sql, (int(pid),))
                if row and row.get("country_code"):
                    return row["country_code"]
            except Exception:
                continue
        return None

    async def show_home(message):
        pid = await ensure_player(message)
        code = await player_code(pid) if pid else None
        label = None
        if code:
            try:
                row = await game.db.fetchrow(
                    "SELECT name_fa, flag FROM ng_countries WHERE country_code=$1", (code,)
                )
                if row:
                    label = f"{row.get('flag') or ''} {row.get('name_fa') or code}".strip()
            except Exception:
                label = code
        await _answer(message, v4.main_menu_text(bool(code), label), main_kb(message))

    async def show_country(message):
        pid = await ensure_player(message)
        if not pid:
            return
        code = await player_code(pid)
        if not code:
            await _answer(message, "هنوز کشوری انتخاب نکرده‌اید.\nبا «🗺 انتخاب کشور» شروع کنید.", main_kb(message))
            return
        try:
            text = await game.country_card(code)
        except Exception:
            log.exception("country_card")
            text = f"کشور فعال: {code}"
        await _answer(message, text, main_kb(message))

    async def show_economy(message):
        pid = await ensure_player(message)
        if not pid:
            return
        code = await player_code(pid)
        if not code:
            await _answer(message, "ابتدا کشور انتخاب کنید.", main_kb(message))
            return
        try:
            text = await game.economy_card(code)
        except Exception:
            log.exception("economy_card")
            text = "وضعیت اقتصاد در دسترس نیست."
        await _answer(message, text, main_kb(message))

    async def show_shop(message):
        catalog = _catalog(game)
        await _answer(
            message,
            v4.shop_hub_text(),
            inline_markup_from_rows(v4.shop_hub_rows(catalog)),
        )

    async def show_inv(message):
        await _answer(message, v4.inv_hub_text(), inline_markup_from_rows(v4.inv_hub_rows()))

    async def show_more(message):
        await _answer(message, v4.more_hub_text(), inline_markup_from_rows(v4.more_hub_rows()))

    async def show_world(message):
        pid = await ensure_player(message)
        code = await player_code(pid) if pid else None
        try:
            if hasattr(game, "world_news") and hasattr(game.world_news, "summary_text"):
                text = await game.world_news.summary_text()
            elif code and hasattr(game, "oil_panel_text"):
                text = "🌍 نقشه جهان\n" + (await game.country_card(code))[:1500]
            else:
                text = "🌍 نقشه جهان\nاز بخش‌های بیشتر برای گزارش و دیپلماسی استفاده کنید."
        except Exception:
            log.exception("world")
            text = "🌍 نقشه جهان"
        await _answer(message, text, main_kb(message))

    async def show_ally(message):
        pid = await ensure_player(message)
        if not pid:
            return
        a = None
        try:
            if hasattr(game, "alliances") and hasattr(game.alliances, "my_alliance"):
                a = await game.alliances.my_alliance(pid)
        except Exception:
            log.exception("my_alliance")
        if a:
            text = f"🤝 اتحاد شما: {a.get('name')}\nظرفیت: {a.get('max_members')}"
            rows = [
                [("👥 اعضا", f"ng:amembers:{a['id']}"), ("🏦 خزانه", f"ng:atreasure:{a['id']}")],
                [("🚪 خروج از اتحاد", "ng:aleave")],
                [("🔙 بازگشت", "ng:back"), ("🏠 خانه", "ng:home")],
            ]
        else:
            text = "🤝 اتحاد نظامی\nهنوز در اتحادی نیستید."
            rows = [
                [("➕ ساخت اتحاد", "ng:acreate")],
                [("📋 فهرست اتحادها", "ng:oally")],
                [("🔙 بازگشت", "ng:back"), ("🏠 خانه", "ng:home")],
            ]
        await _answer(message, text, inline_markup_from_rows(rows))

    async def show_pick(message):
        pid = await ensure_player(message)
        if not pid:
            return
        if await player_code(pid):
            await _answer(message, "شما هم‌اکنون یک کشور دارید.", main_kb(message))
            return
        try:
            countries = await game.list_countries()
        except Exception:
            log.exception("list_countries")
            countries = []
        free = [
            c for c in countries
            if not c.get("owner_player_id")
            and str(c.get("entity_type") or "country") not in ("group", "hacker", "special")
        ]
        rows = []
        for c in free[:50]:
            rows.append([(
                f"{c.get('flag') or ''} {c.get('name_fa') or c.get('country_code')}",
                f"ng:claim:{c['country_code']}",
            )])
        if not rows:
            rows.append([("کشوری آزاد نیست", "ng:noop")])
        rows.append([("🏠 خانه", "ng:home")])
        await _answer(message, "🗺 انتخاب کشور\nیک کشور آزاد را انتخاب کنید:", inline_markup_from_rows(rows))

    async def show_guide(message):
        rows = [
            [("🏛 کشور و اقتصاد", "ng:guide:country"), ("⚔️ نظامی", "ng:guide:mil")],
            [("🛒 فروشگاه و انبار", "ng:guide:shop"), ("🤝 اتحاد", "ng:guide:ally")],
            [("🏠 خانه", "ng:home")],
        ]
        await _answer(
            message,
            "📖 راهنمای بازی\n\nبخش موردنظر را انتخاب کنید.",
            inline_markup_from_rows(rows),
        )

    async def show_ticket(message):
        rows = [
            [("🆕 تیکت جدید", "ng:tix:new")],
            [("📋 تیکت‌های من", "ng:tix:mine")],
            [("🏠 خانه", "ng:home")],
        ]
        await _answer(message, "🎫 پشتیبانی\nیکی از گزینه‌ها را انتخاب کنید:", inline_markup_from_rows(rows))

    async def show_mil(message):
        await _answer(
            message,
            "⚔️ بخش نظامی\nعملیات موردنظر را انتخاب کنید:",
            inline_markup_from_rows(v4.mil_menu_rows()),
        )

    # ── Reply keyboard ────────────────────────────────────────────────
    @bot.message(F.text.in_(list(NG_OWNED_TEXTS)))
    async def on_main_reply(message):
        text = (getattr(message, "text", None) or "").strip()
        try:
            if text in (BTN_HOME, "🏠 خانه", "منو", "بازگشت", "⬅️ بازگشت به منو"):
                await show_home(message)
            elif text == BTN_COUNTRY:
                await show_country(message)
            elif text == BTN_ECO:
                await show_economy(message)
            elif text == BTN_SHOP:
                await show_shop(message)
            elif text == BTN_INV:
                await show_inv(message)
            elif text == BTN_MORE:
                await show_more(message)
            elif text == BTN_WORLD:
                await show_world(message)
            elif text == BTN_ALLY:
                await show_ally(message)
            elif text == BTN_PICK:
                await show_pick(message)
            elif text == BTN_GUIDE:
                await show_guide(message)
            elif text == BTN_TICKET:
                await show_ticket(message)
            elif text == BTN_MIL:
                await show_mil(message)
            elif text == BTN_OWNER:
                if is_owner_fn(message):
                    await _answer(
                        message,
                        "🛡 پنل مدیریت\nاز callbackهای مدیریتی و دستور /admin استفاده کنید.",
                        main_kb(message),
                    )
                else:
                    await show_home(message)
            else:
                await show_home(message)
        except Exception:
            log.exception("on_main_reply %s", text)
            await _answer(message, "خطای داخلی. دوباره تلاش کنید.", main_kb(message))

    # ── Callbacks ng:* ────────────────────────────────────────────────
    @bot.callback_query(F.data.startswith("ng:"))
    async def on_ng_callback(query):
        data = getattr(query, "data", None) or ""
        message = getattr(query, "message", None)
        await _cb_answer(query)
        if message is None:
            return
        pid = _uid(query) or _uid(message)

        async def out(text, rows=None, use_main=False):
            kb = main_kb(message) if use_main else inline_markup_from_rows(rows or [[("🏠 خانه", "ng:home")]])
            await _answer(message, text, kb)

        try:
            if data in ("ng:home", "ng:busy", "ng:cancel"):
                await show_home(message)
                return
            if data in ("ng:back", "ng:v4:more:hub"):
                await show_more(message)
                return
            if data == "ng:noop":
                return

            # claim country
            if data.startswith("ng:claim:"):
                code = data.split(":")[-1]
                if not pid:
                    return
                try:
                    un, disp = _names(message)
                    await game.touch_player(pid, un, disp)
                    result = await game.claim(pid, code)
                    msg = result.get("message") if isinstance(result, dict) else str(result)
                    await out(msg or f"✅ کشور {code} ثبت شد.", use_main=True)
                except Exception as e:
                    log.exception("claim")
                    await out(f"❌ {e}", use_main=True)
                return

            # more hubs — exact reference callbacks
            if data == "ng:v4:more:mil":
                await out("⚔️ عملیات نظامی", v4.mil_menu_rows())
                return
            if data == "ng:v4:more:diplo":
                await out("🕊 دیپلماسی", v4.diplo_menu_rows())
                return
            if data == "ng:v4:more:oil":
                code = await player_code(pid) if pid else None
                body = "🛢 نفت و انرژی"
                if code:
                    try:
                        body = await game.oil_panel_text(code)
                    except Exception:
                        log.exception("oil_panel")
                rows = [[("🔄 بروزرسانی", "ng:v4:more:oil")], [("🔙 بازگشت", "ng:v4:more:hub"), ("🏠 خانه", "ng:home")]]
                await out(body, rows)
                return
            if data == "ng:v4:more:industry":
                await out("🏭 صنعت/کارگاه", v4.industry_menu_rows())
                return
            if data == "ng:v4:more:docs":
                await out("📜 قانون‌ها و بیانیه‌ها", v4.docs_menu_rows())
                return
            if data == "ng:v4:more:info":
                await out("📊 گزارش و دعوت", v4.info_menu_rows())
                return
            if data == "ng:v4:more:support":
                await out("💎 حمایت\nاز منوی اصلی «🎫 پشتیبانی» نیز در دسترس است.", [[("🎫 تیکت", "ng:tix:menu"), ("🏠 خانه", "ng:home")]])
                return

            # shop / inv categories
            if data.startswith("ng:v4:shop:"):
                cat = data.split(":")[-1]
                catalog = _catalog(game)
                items = [m for m in catalog.values() if (m.get("category") or "other") == cat] if catalog else []
                if not items:
                    await out(f"دسته {cat}\nآیتمی نیست.", v4.shop_hub_rows(catalog))
                    return
                await out(f"🛒 دسته {cat}", v4.shop_item_rows(items, cat))
                return
            if data.startswith("ng:v4:inv:"):
                await show_inv(message)
                return
            if data in ("ng:cart", "ng:checkout"):
                await out("🛒 سبد خرید\nبرای تکمیل خرید از منوی فروشگاه اقدام کنید.", [[("🛒 فروشگاه", "ng:v4:shop:hub"), ("🏠 خانه", "ng:home")]])
                return

            # military
            if data == "ng:atkmenu":
                await out(
                    "⚔️ منوی حمله\nهدف و نوع حمله را انتخاب کنید (نسخه Peyk).",
                    [[("🔙 بازگشت", "ng:v4:more:mil"), ("🏠 خانه", "ng:home")]],
                )
                return
            if data in ("ng:more:npt", "ng:more:ctrl"):
                code = await player_code(pid) if pid else None
                if not code:
                    await out("ابتدا کشور انتخاب کنید.", use_main=True)
                    return
                try:
                    c = await game.db.fetchrow("SELECT * FROM ng_countries WHERE country_code=$1", (code,))
                    st = "عضو NPT" if c and int(c.get("npt_member") or 0) else "غیرعضو NPT"
                except Exception:
                    st = "نامشخص"
                await out(
                    f"⚖ پیمان NPT\nوضعیت: {st}",
                    [[("عضویت در NPT", "ng:npt:join"), ("خروج از NPT", "ng:npt:leave")], [("🏠 خانه", "ng:home")]],
                )
                return

            # alliances
            if data in ("ng:go:ally", "ng:amy", "ng:oally"):
                await show_ally(message)
                return
            if data == "ng:acreate":
                await out("برای ساخت اتحاد، نام اتحاد را در پیام بعدی بفرستید (به‌زودی).", [[("🏠 خانه", "ng:home")]])
                return

            # workshop / market / trade shortcuts
            if data == "ng:more:workshop":
                code = await player_code(pid) if pid else None
                body = "🏭 کارگاه"
                if code:
                    try:
                        body = await game.workshop_status(code)
                    except Exception:
                        log.exception("workshop")
                await out(str(body), [[("⬆️ ارتقا", "ng:ws:up")], [("🔙 بازگشت", "ng:v4:more:industry"), ("🏠 خانه", "ng:home")]])
                return
            if data == "ng:ws:status":
                await on_ng_callback.__wrapped__(query) if False else None
                code = await player_code(pid) if pid else None
                body = "🏭 وضعیت کارگاه"
                if code:
                    try:
                        body = await game.workshop_status(code)
                    except Exception:
                        pass
                await out(str(body), [[("🏠 خانه", "ng:home")]])
                return
            if data in ("ng:more:mkt", "ng:more:trade"):
                await out("این بخش از منوی صنعت/بازار در دسترس است.", v4.industry_menu_rows())
                return

            # info
            if data == "ng:more:report":
                await out("📊 گزارش جهان\nاز اخبار و نقشه جهان استفاده کنید.", v4.info_menu_rows())
                return
            if data == "ng:more:ref":
                body = "🎁 دعوت دوستان"
                if pid and hasattr(game, "referral_panel_text"):
                    try:
                        body = await game.referral_panel_text(pid)
                    except Exception:
                        log.exception("referral")
                await out(str(body), [[("🏠 خانه", "ng:home")]])
                return
            if data == "ng:more:about":
                await out(
                    "ℹ️ درباره بازی\nWORLD WAR — نسخه Peyk\nحقوق: استودیو دارک‌نایت",
                    [[("🏠 خانه", "ng:home")]],
                )
                return

            # tickets
            if data in ("ng:tix:menu", "ng:tix:new", "ng:tix:mine"):
                await show_ticket(message)
                return

            # spin
            if data == "ng:spin":
                await out("🎰 چرخ شانس\nاین بخش به‌زودی روی Peyk کامل می‌شود.", [[("🏠 خانه", "ng:home")]])
                return

            # blocked systems
            if data.startswith("ng:pshop"):
                await out("فروشگاه پولی در این نسخه فعال نیست.", use_main=True)
                return
            if data.startswith("ng:leg") or data.startswith("ng:legendary"):
                await out("سیستم Legendary در این نسخه وجود ندارد.", use_main=True)
                return

            log.info("unhandled ng callback: %s", data)
            await out("این مسیر در حال اتصال کامل است.", [[("📂 بخش‌های بیشتر", "ng:v4:more:hub"), ("🏠 خانه", "ng:home")]])
        except Exception:
            log.exception("on_ng_callback %s", data)
            await _answer(message, "خطای داخلی.", main_kb(message))
