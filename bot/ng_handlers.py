"""Peyk handlers for World War NG menus — aligned with reference callbacks."""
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


def _uid(message) -> Optional[int]:
    user = getattr(message, "from_user", None) or getattr(message, "user", None)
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
    display = (first + " " + last).strip() or None
    return username, display


async def _answer(message, text: str, reply_markup=None):
    text = str(text)[:4000]
    try:
        await message.answer(text, reply_markup=reply_markup)
    except Exception:
        try:
            await message.reply(text, reply_markup=reply_markup)
        except Exception:
            log.exception("answer failed")


async def _cb_answer(query, text: str = "", show_alert: bool = False):
    try:
        await query.answer(text or "", show_alert=show_alert)
    except Exception:
        pass


def register_ng_handlers(bot, game, settings: dict, *, is_owner_fn: Callable[[Any], bool]):
    """Register NG reply-button and ng:* callback routes on a Peyk Bot."""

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
        try:
            row = await game.db.fetchrow(
                "SELECT country_code FROM ng_countries WHERE owner_player_id=$1 AND COALESCE(is_destroyed,0)=0 LIMIT 1",
                (int(pid),),
            )
            if row:
                return row.get("country_code")
        except Exception:
            log.exception("player_code")
        try:
            # fallback older schema
            row = await game.db.fetchrow(
                "SELECT country_code FROM countries WHERE owner_player_id=$1 LIMIT 1",
                (int(pid),),
            )
            if row:
                return row.get("country_code")
        except Exception:
            pass
        return None

    async def show_home(message):
        pid = await ensure_player(message)
        code = await player_code(pid) if pid else None
        label = None
        if code:
            try:
                row = await game.db.fetchrow(
                    "SELECT name_fa, flag FROM ng_countries WHERE country_code=$1",
                    (code,),
                )
                if row:
                    label = f"{row.get('flag') or ''} {row.get('name_fa') or code}".strip()
            except Exception:
                label = code
        await _answer(
            message,
            v4.main_menu_text(bool(code), label),
            reply_markup=main_kb(message),
        )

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
        from bot.ui.menus_v4 import shop_hub_rows, shop_hub_text
        catalog = getattr(game, "catalog", None) or {}
        if callable(catalog):
            try:
                catalog = catalog()
            except Exception:
                catalog = {}
        if not isinstance(catalog, dict) or not catalog:
            try:
                from modules.ng.catalog import CATALOG
                catalog = CATALOG
            except Exception:
                catalog = {}
        await _answer(message, shop_hub_text(), inline_markup_from_rows(shop_hub_rows(catalog)))

    async def show_inv(message):
        from bot.ui.menus_v4 import inv_hub_rows, inv_hub_text
        await _answer(message, inv_hub_text(), inline_markup_from_rows(inv_hub_rows()))

    async def show_more(message):
        await _answer(message, v4.more_hub_text(), inline_markup_from_rows(v4.more_hub_rows()))

    async def show_world(message):
        try:
            text = await game.world_overview_text() if hasattr(game, "world_overview_text") else "🌍 نقشه جهان"
        except Exception:
            log.exception("world")
            text = "🌍 نقشه جهان"
        await _answer(message, text, main_kb(message))

    async def show_ally(message):
        pid = await ensure_player(message)
        if not pid:
            return
        try:
            a = await game.alliances.my_alliance(pid) if hasattr(game, "alliances") else None
        except Exception:
            a = None
            log.exception("my_alliance")
        if a:
            text = f"🤝 اتحاد شما: {a.get('name')}\nاعضا: {a.get('max_members')}"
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
        code = await player_code(pid)
        if code:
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
        for c in free[:40]:
            rows.append([(
                f"{c.get('flag') or ''} {c.get('name_fa') or c.get('country_code')}",
                f"ng:claim:{c['country_code']}",
            )])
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
            "📖 راهنمای بازی\n\nبخش موردنظر را انتخاب کنید. همه توضیحات بر اساس امکانات واقعی بازی نوشته شده‌اند.",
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
        rows = [
            [("⚔️ حمله", "ng:atkmenu"), ("🛡 دفاع", "ng:defmenu")],
            [("🏋️ آموزش", "ng:train"), ("☢️ هسته‌ای", "ng:nuke")],
            [("🔙 بازگشت", "ng:back"), ("🏠 خانه", "ng:home")],
        ]
        await _answer(message, "⚔️ بخش نظامی\nعملیات موردنظر را انتخاب کنید:", inline_markup_from_rows(rows))

    # ── Reply keyboard routes ─────────────────────────────────────────
    @bot.message(F.text.in_(list(MAIN_REPLY_BUTTONS)))
    async def on_main_reply(message):
        text = (getattr(message, "text", None) or "").strip()
        try:
            if text in (BTN_HOME,):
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
                    await _answer(message, "🛡 پنل مدیریت\nاز دستور /admin نیز می‌توانید استفاده کنید.", main_kb(message))
                else:
                    await show_home(message)
            else:
                await show_home(message)
        except Exception:
            log.exception("on_main_reply %s", text)
            await _answer(message, "خطای داخلی. دوباره تلاش کنید.", main_kb(message))

    # ── Callback routes ───────────────────────────────────────────────
    @bot.callback_query(F.data.startswith("ng:"))
    async def on_ng_callback(query):
        data = getattr(query, "data", None) or ""
        message = getattr(query, "message", None)
        await _cb_answer(query)
        if message is None:
            return
        pid = _uid(message) or _uid(query)
        try:
            if data in ("ng:home", "ng:busy"):
                await show_home(message)
                return
            if data == "ng:back":
                await show_more(message)
                return
            if data == "ng:cancel":
                await show_home(message)
                return
            if data.startswith("ng:claim:"):
                code = data.split(":")[-1]
                if not pid:
                    return
                try:
                    await game.touch_player(pid, *_names(message)[:2] if False else (None, None))
                    result = await game.claim(pid, code)
                    msg = result.get("message") if isinstance(result, dict) else str(result)
                    await _answer(message, msg or f"✅ کشور {code} ثبت شد.", main_kb(message))
                except Exception as e:
                    log.exception("claim")
                    await _answer(message, f"❌ {e}", main_kb(message))
                return
            if data.startswith("ng:v4:more:"):
                key = data.split(":")[-1]
                # Sub-hubs from reference more_hub
                mapping = {
                    "mil": ("⚔️ عملیات نظامی", [[("⚔️ حمله", "ng:atkmenu"), ("🛡 دفاع", "ng:defmenu")], [("🏠 خانه", "ng:home")]]),
                    "diplo": ("🕊 دیپلماسی", [[("🤝 اتحاد", "ng:amy"), ("🕊 صلح", "ng:peace")], [("🏠 خانه", "ng:home")]]),
                    "oil": ("🛢 نفت و انرژی", [[("🛢 وضعیت نفت", "ng:oil:status")], [("🏠 خانه", "ng:home")]]),
                    "industry": ("🏭 صنعت/کارگاه", [[("🏭 کارگاه", "ng:ws:status")], [("🏠 خانه", "ng:home")]]),
                    "docs": ("📜 قانون‌ها و بیانیه‌ها", [[("📋 قوانین", "ng:ctrl:laws")], [("🏠 خانه", "ng:home")]]),
                    "info": ("📊 گزارش و دعوت", [[("📊 گزارش", "ng:more:report"), ("🎁 دعوت", "ng:more:ref")], [("🏠 خانه", "ng:home")]]),
                    "support": ("💎 حمایت", [[("🏠 خانه", "ng:home")]]),
                    "hub": (v4.more_hub_text(), v4.more_hub_rows()),
                }
                title, rows = mapping.get(key, (v4.more_hub_text(), v4.more_hub_rows()))
                if key == "hub":
                    await _answer(message, title, inline_markup_from_rows(rows))
                else:
                    await _answer(message, title, inline_markup_from_rows(rows))
                return
            if data.startswith("ng:v4:shop:"):
                await show_shop(message)
                return
            if data.startswith("ng:v4:inv:"):
                await show_inv(message)
                return
            if data.startswith("ng:pshop"):
                await _answer(message, "این بخش در نسخه Peyk فعال نیست.", main_kb(message))
                return
            if data.startswith("ng:leg") or data.startswith("ng:legendary"):
                await _answer(message, "سیستم Legendary در این نسخه وجود ندارد.", main_kb(message))
                return
            # Default: acknowledge unknown ng callback without crashing
            log.info("unhandled ng callback: %s pid=%s", data, pid)
            await _answer(message, "این بخش در حال اتصال کامل به نسخه Peyk است.", main_kb(message))
        except Exception:
            log.exception("on_ng_callback %s", data)
            await _answer(message, "خطای داخلی.", main_kb(message))
