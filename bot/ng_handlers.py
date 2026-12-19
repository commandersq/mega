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

NG_OWNED_TEXTS = set(MAIN_REPLY_BUTTONS) | {
    "🏠 خانه",
    "⬅️ بازگشت به منو",
    "بازگشت",
    "منو",
    "🏠 خانه",
}


def _uid(obj) -> Optional[int]:
    user = getattr(obj, "from_user", None) or getattr(obj, "user", None)
    if user is None and hasattr(obj, "message"):
        user = getattr(getattr(obj, "message", None), "from_user", None)
    if user is None:
        raw = getattr(obj, "sender_id", None)
        try:
            return int(raw) if raw is not None else None
        except (TypeError, ValueError):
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
    bot = getattr(message, "bot", None)
    chat_id = None
    chat = getattr(message, "chat", None)
    if chat is not None:
        chat_id = getattr(chat, "id", None)
    if chat_id is None:
        chat_id = getattr(message, "chat_id", None) or getattr(message, "sender_id", None)

    # Prefer reply_markup-aware APIs
    for fn_name in ("answer", "reply"):
        fn = getattr(message, fn_name, None)
        if not callable(fn):
            continue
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
            log.debug("answer via %s failed", fn_name, exc_info=True)

    if bot is not None and chat_id is not None and hasattr(bot, "send_message"):
        try:
            await bot.send_message(chat_id, text, reply_markup=reply_markup)
            return
        except TypeError:
            try:
                await bot.send_message(chat_id, text)
                return
            except Exception:
                log.exception("bot.send_message failed")
        except Exception:
            log.exception("bot.send_message failed")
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


class NGUI:
    """Shared UI actions usable from message router and callbacks."""

    def __init__(self, game, settings: dict, is_owner_fn: Callable[[Any], bool]):
        self.game = game
        self.settings = settings or {}
        self.is_owner_fn = is_owner_fn

    def main_kb(self, message):
        return reply_markup_from_rows(v4.main_rows(is_owner=self.is_owner_fn(message)))

    async def ensure_player(self, message):
        pid = _uid(message)
        if not pid:
            return None
        username, display = _names(message)
        try:
            await self.game.touch_player(pid, username, display)
        except Exception:
            log.exception("touch_player")
        return pid

    async def player_code(self, pid: int) -> Optional[str]:
        for sql in (
            "SELECT country_code FROM ng_countries WHERE owner_player_id=$1 AND COALESCE(is_destroyed,0)=0 LIMIT 1",
            "SELECT country_code FROM ng_countries WHERE owner_player_id=$1 LIMIT 1",
            "SELECT country_code FROM ng_players WHERE player_id=$1 LIMIT 1",
        ):
            try:
                row = await self.game.db.fetchrow(sql, (int(pid),))
                if row and row.get("country_code"):
                    return row["country_code"]
            except Exception:
                continue
        return None

    async def show_home(self, message):
        pid = await self.ensure_player(message)
        code = await self.player_code(pid) if pid else None
        label = None
        if code:
            try:
                row = await self.game.db.fetchrow(
                    "SELECT name_fa, flag FROM ng_countries WHERE country_code=$1", (code,)
                )
                if row:
                    label = f"{row.get('flag') or ''} {row.get('name_fa') or code}".strip()
            except Exception:
                label = code
        await _answer(message, v4.main_menu_text(bool(code), label), self.main_kb(message))

    async def show_country(self, message):
        pid = await self.ensure_player(message)
        if not pid:
            await _answer(message, "شناسه کاربر یافت نشد.", self.main_kb(message))
            return
        code = await self.player_code(pid)
        if not code:
            await _answer(
                message,
                "هنوز کشوری انتخاب نکرده‌اید.\nبا «🗺 انتخاب کشور» شروع کنید.",
                self.main_kb(message),
            )
            return
        try:
            text = await self.game.country_card(code)
        except Exception:
            log.exception("country_card")
            text = f"کشور فعال: {code}"
        await _answer(message, text, self.main_kb(message))

    async def show_economy(self, message):
        pid = await self.ensure_player(message)
        if not pid:
            return
        code = await self.player_code(pid)
        if not code:
            await _answer(message, "ابتدا کشور انتخاب کنید.", self.main_kb(message))
            return
        try:
            text = await self.game.economy_card(code)
        except Exception:
            log.exception("economy_card")
            text = "وضعیت اقتصاد در دسترس نیست."
        await _answer(message, text, self.main_kb(message))

    async def show_shop(self, message):
        catalog = _catalog(self.game)
        await _answer(
            message,
            v4.shop_hub_text(),
            inline_markup_from_rows(v4.shop_hub_rows(catalog)),
        )

    async def show_inv(self, message):
        await _answer(message, v4.inv_hub_text(), inline_markup_from_rows(v4.inv_hub_rows()))

    async def show_more(self, message):
        await _answer(message, v4.more_hub_text(), inline_markup_from_rows(v4.more_hub_rows()))

    async def show_world(self, message):
        try:
            rows = await self.game.db.fetch(
                """
                SELECT country_code, name_fa, flag, owner_player_id
                FROM ng_countries
                WHERE COALESCE(is_destroyed,0)=0
                ORDER BY name_fa
                LIMIT 30
                """
            )
        except Exception:
            rows = []
            log.exception("world list")
        lines = ["🌍 نقشه جهان", "━━━━━━━━━━━━"]
        for r in rows or []:
            own = "👤" if r.get("owner_player_id") else "🔓"
            lines.append(f"{own} {r.get('flag') or ''} {r.get('name_fa') or r.get('country_code')}")
        if len(lines) == 2:
            lines.append("داده‌ای نیست.")
        await _answer(message, "\n".join(lines)[:4000], self.main_kb(message))

    async def show_ally(self, message):
        pid = await self.ensure_player(message)
        if not pid:
            return
        a = None
        try:
            if hasattr(self.game, "alliances") and hasattr(self.game.alliances, "my_alliance"):
                a = await self.game.alliances.my_alliance(pid)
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

    async def show_pick(self, message):
        pid = await self.ensure_player(message)
        if not pid:
            return
        if await self.player_code(pid):
            await _answer(message, "شما هم‌اکنون یک کشور دارید.", self.main_kb(message))
            return
        try:
            countries = await self.game.list_countries()
        except Exception:
            log.exception("list_countries")
            countries = []
        free = [
            c for c in countries
            if not c.get("owner_player_id")
            and str(c.get("entity_type") or "country") not in ("group", "hacker", "special", "staff_hidden")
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

    async def show_guide(self, message):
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

    async def show_ticket(self, message):
        rows = [
            [("🆕 تیکت جدید", "ng:tix:new")],
            [("📋 تیکت‌های من", "ng:tix:mine")],
            [("🏠 خانه", "ng:home")],
        ]
        await _answer(message, "🎫 پشتیبانی\nیکی از گزینه‌ها را انتخاب کنید:", inline_markup_from_rows(rows))

    async def show_mil(self, message):
        await _answer(
            message,
            "⚔️ بخش نظامی\nعملیات موردنظر را انتخاب کنید:",
            inline_markup_from_rows(v4.mil_menu_rows()),
        )

    async def show_owner(self, message):
        pid = await self.ensure_player(message)
        if not pid or not (self.is_owner_fn(message) or self.game.is_owner(pid)):
            await _answer(message, "دسترسی ندارید.", self.main_kb(message))
            return
        summary = "🛡 پنل مالک"
        try:
            if hasattr(self.game, "owner_admin_summary"):
                summary = await self.game.owner_admin_summary()
        except Exception:
            log.exception("owner_admin_summary")
        rows = [
            [("📊 خلاصه", "ng:owner:summary"), ("👥 بازیکنان", "ng:owner:players")],
            [("🏳 کشورها", "ng:owner:countries"), ("🎫 تیکت‌ها", "ng:tix:menu")],
            [("🏠 خانه", "ng:home")],
        ]
        await _answer(message, str(summary)[:4000], inline_markup_from_rows(rows))

    async def handle_text(self, message, text: str) -> bool:
        """Return True if handled."""
        text = (text or "").strip()
        if not text:
            return False
        # Normalize ZWNJ variants
        t = text.replace("\u200c", "").replace("‌", "")
        mapping = {
            BTN_HOME.replace("\u200c", ""): "home",
            "خانه": "home",
            "منو": "home",
            "بازگشت": "home",
            "⬅️ بازگشت به منو".replace("\u200c", ""): "home",
            BTN_COUNTRY.replace("\u200c", ""): "country",
            BTN_ECO.replace("\u200c", ""): "eco",
            BTN_SHOP.replace("\u200c", ""): "shop",
            BTN_INV.replace("\u200c", ""): "inv",
            BTN_MORE.replace("\u200c", ""): "more",
            BTN_WORLD.replace("\u200c", ""): "world",
            BTN_ALLY.replace("\u200c", ""): "ally",
            BTN_PICK.replace("\u200c", ""): "pick",
            BTN_GUIDE.replace("\u200c", ""): "guide",
            BTN_TICKET.replace("\u200c", ""): "ticket",
            BTN_MIL.replace("\u200c", ""): "mil",
            BTN_OWNER.replace("\u200c", ""): "owner",
        }
        # Also match exact originals
        actions = {
            BTN_HOME: "home", BTN_COUNTRY: "country", BTN_ECO: "eco", BTN_SHOP: "shop",
            BTN_INV: "inv", BTN_MORE: "more", BTN_WORLD: "world", BTN_ALLY: "ally",
            BTN_PICK: "pick", BTN_GUIDE: "guide", BTN_TICKET: "ticket", BTN_MIL: "mil",
            BTN_OWNER: "owner", "🏠 خانه": "home", "منو": "home", "بازگشت": "home",
            "⬅️ بازگشت به منو": "home",
        }
        action = actions.get(text) or mapping.get(t)
        if not action:
            # fuzzy contains for stubborn clients
            for label, act in (
                ("کشور من", "country"), ("وضعیت اقتصاد", "eco"), ("فروشگاه جنگ", "shop"),
                ("انبار تجهیزات", "inv"), ("بخش", "more"), ("نقشه جهان", "world"),
                ("اتحاد نظامی", "ally"), ("انتخاب کشور", "pick"), ("راهنمای بازی", "guide"),
                ("پشتیبانی", "ticket"), ("بخش نظامی", "mil"), ("پنل مدیریت", "owner"),
            ):
                if label in text:
                    action = act
                    break
        if not action:
            return False
        try:
            if action == "home":
                await self.show_home(message)
            elif action == "country":
                await self.show_country(message)
            elif action == "eco":
                await self.show_economy(message)
            elif action == "shop":
                await self.show_shop(message)
            elif action == "inv":
                await self.show_inv(message)
            elif action == "more":
                await self.show_more(message)
            elif action == "world":
                await self.show_world(message)
            elif action == "ally":
                await self.show_ally(message)
            elif action == "pick":
                await self.show_pick(message)
            elif action == "guide":
                await self.show_guide(message)
            elif action == "ticket":
                await self.show_ticket(message)
            elif action == "mil":
                await self.show_mil(message)
            elif action == "owner":
                await self.show_owner(message)
            return True
        except Exception:
            log.exception("handle_text action=%s", action)
            await _answer(message, "خطای داخلی. دوباره تلاش کنید.", self.main_kb(message))
            return True


def register_ng_handlers(bot, game, settings: dict, *, is_owner_fn: Callable[[Any], bool]):
    ui = NGUI(game, settings, is_owner_fn)
    bot._ng_ui = ui  # discoverable by world_runtime text_router

    # Text reply-buttons are handled via world_runtime text_router -> bot._ng_ui
    # to avoid double-handling with Peyk multi-handlers.

    @bot.callback_query(F.data.startswith("ng:"))
    async def on_ng_callback(query):
        data = getattr(query, "data", None) or ""
        message = getattr(query, "message", None)
        await _cb_answer(query)
        if message is None:
            return
        pid = _uid(query) or _uid(message)

        async def out(text, rows=None, use_main=False):
            kb = ui.main_kb(message) if use_main else inline_markup_from_rows(rows or [[("🏠 خانه", "ng:home")]])
            await _answer(message, text, kb)

        try:
            if data in ("ng:home", "ng:busy", "ng:cancel"):
                await ui.show_home(message)
                return
            if data in ("ng:back", "ng:v4:more:hub"):
                await ui.show_more(message)
                return
            if data == "ng:noop":
                return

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

            if data == "ng:v4:more:mil":
                await out("⚔️ عملیات نظامی", v4.mil_menu_rows())
                return
            if data == "ng:v4:more:diplo":
                await out("🕊 دیپلماسی", v4.diplo_menu_rows())
                return
            if data == "ng:v4:more:oil":
                code = await ui.player_code(pid) if pid else None
                body = "🛢 نفت و انرژی"
                if code:
                    try:
                        body = await game.oil_panel_text(code)
                    except Exception:
                        log.exception("oil_panel")
                rows = [[("🔄 بروزرسانی", "ng:v4:more:oil")], [("🔙 بازگشت", "ng:v4:more:hub"), ("🏠 خانه", "ng:home")]]
                await out(str(body), rows)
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
                await out("💎 حمایت", [[("🎫 تیکت", "ng:tix:menu"), ("🏠 خانه", "ng:home")]])
                return

            if data.startswith("ng:v4:shop:"):
                cat = data.split(":")[-1]
                if cat == "hub":
                    await ui.show_shop(message)
                    return
                catalog = _catalog(game)
                items = [m for m in catalog.values() if (m.get("category") or "other") == cat] if catalog else []
                if not items:
                    await out(f"دسته {cat}\nآیتمی نیست.", v4.shop_hub_rows(catalog))
                    return
                await out(f"🛒 دسته {cat}", v4.shop_item_rows(items, cat))
                return
            if data.startswith("ng:v4:inv:"):
                await ui.show_inv(message)
                return
            if data in ("ng:cart", "ng:checkout"):
                await out("🛒 سبد خرید", [[("🛒 فروشگاه", "ng:v4:shop:hub"), ("🏠 خانه", "ng:home")]])
                return

            if data == "ng:atkmenu":
                await out("⚔️ منوی حمله", [[("🔙 بازگشت", "ng:v4:more:mil"), ("🏠 خانه", "ng:home")]])
                return
            if data in ("ng:more:npt", "ng:more:ctrl"):
                code = await ui.player_code(pid) if pid else None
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

            if data in ("ng:go:ally", "ng:amy", "ng:oally"):
                await ui.show_ally(message)
                return
            if data == "ng:acreate":
                await out("ساخت اتحاد به‌زودی با پیام متنی کامل می‌شود.", [[("🏠 خانه", "ng:home")]])
                return

            if data in ("ng:more:workshop", "ng:ws:status"):
                code = await ui.player_code(pid) if pid else None
                body = "🏭 کارگاه"
                if code:
                    try:
                        body = await game.workshop_status(code)
                    except Exception:
                        log.exception("workshop")
                await out(str(body), [[("🔙 بازگشت", "ng:v4:more:industry"), ("🏠 خانه", "ng:home")]])
                return
            if data in ("ng:more:mkt", "ng:more:trade"):
                await out("بازار / تجارت", v4.industry_menu_rows())
                return

            if data == "ng:more:report":
                await out("📊 گزارش جهان", v4.info_menu_rows())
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
                await out("ℹ️ WORLD WAR — نسخه Peyk\nحقوق: استودیو دارک‌نایت", [[("🏠 خانه", "ng:home")]])
                return

            if data.startswith("ng:tix"):
                await ui.show_ticket(message)
                return
            if data == "ng:spin":
                await out("🎰 چرخ شانس", [[("🏠 خانه", "ng:home")]])
                return
            if data.startswith("ng:owner"):
                await ui.show_owner(message)
                return
            if data.startswith("ng:pshop"):
                await out("فروشگاه پولی در این نسخه فعال نیست.", use_main=True)
                return
            if data.startswith("ng:leg"):
                await out("سیستم Legendary وجود ندارد.", use_main=True)
                return

            log.info("unhandled ng callback: %s", data)
            await out("این مسیر در حال تکمیل است.", [[("📂 بخش‌های بیشتر", "ng:v4:more:hub"), ("🏠 خانه", "ng:home")]])
        except Exception:
            log.exception("on_ng_callback %s", data)
            await _answer(message, "خطای داخلی.", ui.main_kb(message))
