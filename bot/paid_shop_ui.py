"""UI handlers for paid (toman) shop — full operational callbacks."""
from __future__ import annotations

import logging
from modules.ng.paid_shop import (
    PaidShopError,
    PaidShopService,
    PRODUCT_ATOM,
    PRODUCT_COUNTRY,
    PRODUCT_HP2000,
    PRODUCT_HP_FILL,
    PRODUCT_TREASURY,
    TREASURY_MAX,
    TREASURY_MIN,
    TREASURY_TOMAN_PER_UNIT,
    TREASURY_UNIT,
    HP2000_PRICE,
    HP_FILL_PRICE,
    ATOM_PRICE,
    COUNTRY_PRICE,
    STATUS_AWAITING_REVIEW,
    STATUS_PENDING_PAYMENT,
    STATUS_APPROVED,
    STATUS_REJECTED,
)

log = logging.getLogger(__name__)

async def _send_photo_to_chat(bot, chat_id: int, file_id: str, caption: str = "") -> bool:
    """Send a real photo message using InputFile shim(file_id). Never edit another message."""
    if not bot or not file_id or not chat_id:
        return False
    caption = str(caption or "")[:1024]
    try:
        from bot.bale_shim import InputFile
    except Exception:
        InputFile = None
    # Try several calling conventions used across bale versions
    attempts = []
    if InputFile is not None:
        try:
            photo = InputFile(str(file_id))
        except Exception:
            photo = str(file_id)
        attempts.extend([
            lambda: bot.send_photo(int(chat_id), photo, caption=caption),
            lambda: bot.send_photo(chat_id=int(chat_id), photo=photo, caption=caption),
            lambda: bot.send_photo(int(chat_id), photo=photo, caption=caption),
        ])
    attempts.extend([
        lambda: bot.send_photo(int(chat_id), str(file_id), caption=caption),
        lambda: bot.send_photo(int(chat_id), photo=str(file_id), caption=caption),
    ])
    last_err = None
    for fn in attempts:
        try:
            await fn()
            return True
        except Exception as e:
            last_err = e
            continue
    log.exception("send photo failed chat=%s err=%s", chat_id, last_err)
    return False


async def _send_text_to_chat(bot, chat_id: int, text: str, kb=None) -> bool:
    if not bot or not chat_id:
        return False
    body = str(text)[:3500]
    try:
        if kb is not None:
            try:
                await bot.send_message(int(chat_id), body, components=kb)
                return True
            except TypeError:
                pass
            try:
                await bot.send_message(int(chat_id), body, reply_markup=kb)
                return True
            except Exception:
                pass
        await bot.send_message(int(chat_id), body)
        return True
    except Exception:
        log.exception("send text failed chat=%s", chat_id)
        return False


LABELS = {
    PRODUCT_TREASURY: "💰 خزانه",
    PRODUCT_HP2000: "❤️ ظرفیت جون ۲۰۰۰",
    PRODUCT_HP_FILL: "💉 پر کردن جون",
    PRODUCT_ATOM: "☢️ بمب اتم",
    PRODUCT_COUNTRY: "🏳️ کشور شخصی",
}


def pshop_home_kb():
    return [
        [("💰 خرید خزانه", "ng:pshop:tre"), ("❤️ جون ۲۰۰۰", "ng:pshop:hp2")],
        [("💉 پر کردن جون", "ng:pshop:hpf"), ("☢️ بمب اتم", "ng:pshop:atom")],
        [("🏳️ کشور شخصی", "ng:pshop:cty")],
        [("🛒 سبد", "ng:pshop:cart"), ("💳 تسویه حساب", "ng:pshop:pay")],
        [("🔙 بازگشت", "ng:v4:more:hub"), ("🏠 خانه", "ng:home")],
    ]


def pshop_home_text():
    return (
        "🛍️ فروشگاه آیتم پولی\n"
        "━━━━━━━━━━━━\n"
        "خرید با تومان واقعی (کارت‌به‌کارت / پاکت هدیه)\n"
        "پس از پرداخت، مالک سفارش را بررسی و تحویل می‌دهد.\n\n"
        "بدون کشور هم می‌توانید بخرید؛ اعتبار تا زمان گرفتن کشور نگه داشته می‌شود."
    )


def _tre_kb():
    return [
        [("➖ ۱M", "ng:pshop:tre:-1"), ("➕ ۱M", "ng:pshop:tre:+1")],
        [("➖ ۱۰M", "ng:pshop:tre:-10"), ("➕ ۱۰M", "ng:pshop:tre:+10")],
        [("➖ ۱۰۰M", "ng:pshop:tre:-100"), ("➕ ۱۰۰M", "ng:pshop:tre:+100")],
        [("✅ افزودن به سبد", "ng:pshop:tre:add"), ("🔄 ریست", "ng:pshop:tre:rst")],
        [("🔙 فروشگاه", "ng:pshop:home")],
    ]


def _atom_kb():
    return [
        [("➖۱", "ng:pshop:atom:-1"), ("➕۱", "ng:pshop:atom:+1")],
        [("➖۱۰", "ng:pshop:atom:-10"), ("➕۱۰", "ng:pshop:atom:+10")],
        [("✅ افزودن به سبد", "ng:pshop:atom:add")],
        [("🔙 فروشگاه", "ng:pshop:home")],
    ]


def _tre_text(amt: int) -> str:
    cost = (amt // TREASURY_UNIT) * TREASURY_TOMAN_PER_UNIT
    return (
        "💰 خرید خزانه\n"
        f"حداقل {TREASURY_MIN:,} | حداکثر {TREASURY_MAX:,}\n"
        "هر ۱۰۰ میلیون = ۱٬۰۰۰ تومان\n\n"
        f"مقدار انتخابی: {amt:,}\n"
        f"هزینه: {cost:,} تومان"
    )


async def _ensure_shop(game) -> PaidShopService:
    shop = getattr(game, "paid_shop", None)
    if shop is None:
        from modules.ng.paid_shop import PaidShopService as PSS
        shop = PSS(game.db, game=game)
        game.paid_shop = shop
    try:
        await shop.ensure_schema()
    except Exception:
        log.exception("pshop ensure_schema")
    return shop


async def handle_pshop_callback(game, pid, data, out, ik, _set_pending, _clear_pending, _get_pending, message=None):
    shop = await _ensure_shop(game)
    pid = int(pid)
    parts = (data or "").split(":")
    # ng:pshop | ng:pshop:home | ng:pshop:tre | ng:pshop:tre:+1 | ng:pshop:own:ok:12
    action = parts[2] if len(parts) > 2 else "home"
    sub = parts[3] if len(parts) > 3 else ""

    # ── Home ──────────────────────────────────────────────
    if action in ("home", "", "menu"):
        try:
            await _clear_pending(game, pid)
        except Exception:
            pass
        await out(pshop_home_text(), ik(pshop_home_kb()))
        return True

    # ── Treasury ──────────────────────────────────────────
    if action == "tre":
        st = await _get_pending(game, pid) or {}
        amt = int(st.get("amount") or TREASURY_MIN) if st.get("kind") == "pshop_tre" else TREASURY_MIN
        if not sub or sub in ("open", "menu"):
            amt = TREASURY_MIN if not sub or sub == "open" else amt
            if sub == "open" or not sub:
                amt = TREASURY_MIN
            await _set_pending(game, pid, "pshop_tre", amount=amt)
            await out(_tre_text(amt), ik(_tre_kb()))
            return True
        if sub == "+1":
            amt = min(TREASURY_MAX, amt + TREASURY_UNIT)
        elif sub == "+10":
            amt = min(TREASURY_MAX, amt + 10 * TREASURY_UNIT)
        elif sub == "+100":
            amt = min(TREASURY_MAX, amt + 100 * TREASURY_UNIT)
        elif sub == "-1":
            amt = max(TREASURY_MIN, amt - TREASURY_UNIT)
        elif sub == "-10":
            amt = max(TREASURY_MIN, amt - 10 * TREASURY_UNIT)
        elif sub == "-100":
            amt = max(TREASURY_MIN, amt - 100 * TREASURY_UNIT)
        elif sub == "rst":
            amt = TREASURY_MIN
        elif sub == "add":
            try:
                msg = await shop.add_treasury(pid, int(amt))
            except PaidShopError as e:
                await out(str(e), ik([[("🔙 فروشگاه", "ng:pshop:home")]]))
                return True
            await _clear_pending(game, pid)
            await out(msg + "\n\n" + pshop_home_text(), ik(pshop_home_kb()))
            return True
        else:
            await out(_tre_text(amt), ik(_tre_kb()))
            return True
        await _set_pending(game, pid, "pshop_tre", amount=amt)
        await out(_tre_text(amt), ik(_tre_kb()))
        return True

    # ── HP 2000 ───────────────────────────────────────────
    if action == "hp2":
        try:
            msg = await shop.add_hp2000(pid)
            await out(msg, ik([[("🛒 سبد", "ng:pshop:cart"), ("🔙 فروشگاه", "ng:pshop:home")]]))
        except PaidShopError as e:
            await out(str(e), ik([[("🔙 فروشگاه", "ng:pshop:home")]]))
        return True

    # ── HP fill ───────────────────────────────────────────
    if action == "hpf":
        try:
            msg = await shop.add_hp_fill(pid)
            await out(msg, ik([[("🛒 سبد", "ng:pshop:cart"), ("🔙 فروشگاه", "ng:pshop:home")]]))
        except PaidShopError as e:
            await out(str(e), ik([[("🔙 فروشگاه", "ng:pshop:home")]]))
        return True

    # ── Atoms ─────────────────────────────────────────────
    if action == "atom":
        st = await _get_pending(game, pid) or {}
        qty = int(st.get("qty") or 1) if st.get("kind") == "pshop_atom" else 1
        if not sub or sub == "open":
            qty = 1
            await _set_pending(game, pid, "pshop_atom", qty=qty)
            await out(
                f"☢️ بمب اتم\nهر عدد: {ATOM_PRICE:,} تومان\nتعداد: {qty}\nجمع: {qty * ATOM_PRICE:,} تومان",
                ik(_atom_kb()),
            )
            return True
        if sub == "+1":
            qty = min(1000, qty + 1)
        elif sub == "+10":
            qty = min(1000, qty + 10)
        elif sub == "-1":
            qty = max(1, qty - 1)
        elif sub == "-10":
            qty = max(1, qty - 10)
        elif sub == "add":
            try:
                msg = await shop.add_atoms(pid, qty)
            except PaidShopError as e:
                await out(str(e), ik([[("🔙 فروشگاه", "ng:pshop:home")]]))
                return True
            await _clear_pending(game, pid)
            await out(msg, ik([[("🛒 سبد", "ng:pshop:cart"), ("🔙 فروشگاه", "ng:pshop:home")]]))
            return True
        await _set_pending(game, pid, "pshop_atom", qty=qty)
        await out(
            f"☢️ بمب اتم\nهر عدد: {ATOM_PRICE:,} تومان\nتعداد: {qty}\nجمع: {qty * ATOM_PRICE:,} تومان",
            ik(_atom_kb()),
        )
        return True

    # ── Personal country ──────────────────────────────────
    if action == "cty":
        await _set_pending(game, pid, "pshop_cty_name")
        await out(
            f"🏳️ کشور شخصی — {COUNTRY_PRICE:,} تومان\n"
            "شامل: نام اختصاصی، رهبر، ۳ اتم رایگان، خزانه بالای ۵۰۰ میلیون\n"
            "(ساخت نهایی دستی توسط مالک پس از تأیید پرداخت)\n\n"
            "نام کشور را بفرستید (۱ تا ۱۶ کاراکتر):",
            ik([[("❌ انصراف", "ng:pshop:home")]]),
        )
        return True

    # ── Cart ──────────────────────────────────────────────
    if action == "cart":
        try:
            items = await shop.cart_list(pid)
            text = shop.format_cart(items)
            rows = []
            for it in items:
                code = it.get("product_code") or ""
                label = LABELS.get(code, code)
                rows.append([(f"🗑 حذف {label}", f"ng:pshop:rm:{code}")])
            if items:
                rows.append([("💳 تسویه حساب", "ng:pshop:pay"), ("🗑 خالی کردن سبد", "ng:pshop:clear")])
            rows.append([("🔙 فروشگاه", "ng:pshop:home")])
            await out(text, ik(rows))
        except Exception as e:
            log.exception("pshop cart")
            await out(
                f"خطا در بارگذاری سبد: {type(e).__name__}\nدوباره تلاش کنید.",
                ik([[("🔙 فروشگاه", "ng:pshop:home")]]),
            )
        return True

    if action == "rm" and sub:
        try:
            await shop.cart_remove(pid, sub)
            items = await shop.cart_list(pid)
            text = shop.format_cart(items)
            rows = [[(f"🗑 حذف {LABELS.get(it.get('product_code'), it.get('product_code'))}", f"ng:pshop:rm:{it.get('product_code')}")] for it in items]
            if items:
                rows.append([("💳 تسویه حساب", "ng:pshop:pay"), ("🗑 خالی کردن سبد", "ng:pshop:clear")])
            rows.append([("🔙 فروشگاه", "ng:pshop:home")])
            await out(text, ik(rows))
        except Exception as e:
            log.exception("pshop rm")
            await out(f"خطا در حذف: {type(e).__name__}", ik([[("🛒 سبد", "ng:pshop:cart")]]))
        return True

    if action == "clear":
        try:
            await shop.cart_clear(pid)
            await out("🗑 سبد خالی شد.", ik(pshop_home_kb()))
        except Exception as e:
            log.exception("pshop clear")
            await out(f"خطا: {type(e).__name__}", ik(pshop_home_kb()))
        return True

    # ── Checkout ──────────────────────────────────────────
    if action == "pay":
        try:
            items = await shop.cart_list(pid)
            if not items:
                await out("سبد خرید خالی است.", ik(pshop_home_kb()))
                return True
            await out(
                shop.format_cart(items) + "\n\nروش پرداخت را انتخاب کنید:",
                ik([
                    [("💳 کارت‌به‌کارت", "ng:pshop:method:card")],
                    [("🎁 پاکت هدیه", "ng:pshop:method:packet")],
                    [("🔙 سبد", "ng:pshop:cart")],
                ]),
            )
        except Exception as e:
            log.exception("pshop pay")
            await out(f"خطا در تسویه: {type(e).__name__}", ik(pshop_home_kb()))
        return True

    if action == "method" and sub in ("card", "packet"):
        try:
            order = await shop.create_order(pid, sub)
        except PaidShopError as e:
            await out(str(e), ik(pshop_home_kb()))
            return True
        except Exception as e:
            log.exception("pshop create_order")
            await out(f"خطا در ثبت سفارش: {type(e).__name__}", ik(pshop_home_kb()))
            return True
        text = shop.payment_text(order)
        if sub == "packet":
            await _set_pending(game, pid, "pshop_pay", order_id=int(order["id"]), method="packet")
            kb = [[("✅ پرداخت کردم", f"ng:pshop:paid:{order['id']}")], [("🔙 فروشگاه", "ng:pshop:home")]]
            await out(text, ik(kb))
        else:
            # Card: immediately wait for receipt photo
            await _set_pending(game, pid, "pshop_receipt", order_id=int(order["id"]), method="card")
            kb = [[("❌ انصراف", "ng:pshop:home")]]
            await out(
                text
                + chr(10) + chr(10)
                + "📸 اکنون عکس رسید واریزی را همین‌جا ارسال کنید."
                + chr(10)
                + "فقط عکس را بفرستید؛ نیازی به دکمه اضافه نیست.",
                ik(kb),
            )
        return True

    if action == "paid" and sub.isdigit():
        oid = int(sub)
        try:
            order = await shop.get_order(oid)
            if not order or int(order["player_id"]) != pid:
                await out("سفارش یافت نشد.", ik(pshop_home_kb()))
                return True
            method = order.get("payment_method") or "card"
            if method == "packet":
                order = await shop.mark_awaiting_review(oid, pid)
                await _notify_owner_order(game, order)
                await _clear_pending(game, pid)
                await out(
                    f"✅ سفارش #{oid} برای بررسی مالک ثبت شد.",
                    ik(pshop_home_kb()),
                )
            else:
                await _set_pending(game, pid, "pshop_receipt", order_id=oid)
                await out(
                    "📸 لطفاً عکس رسید واریزی را همین‌جا ارسال کنید.",
                    ik([[("❌ انصراف", "ng:pshop:home")]]),
                )
        except PaidShopError as e:
            await out(str(e), ik(pshop_home_kb()))
        except Exception as e:
            log.exception("pshop paid")
            await out(f"خطا: {type(e).__name__}", ik(pshop_home_kb()))
        return True


    # ── Owner order browser ───────────────────────────────
    # ng:pshop:olist | ng:pshop:olist:pending:0 | ng:pshop:olist:all:0
    # ng:pshop:oview:ID
    if action == "olist":
        owner_ok = False
        try:
            if game.owner_id and int(pid) == int(game.owner_id):
                owner_ok = True
            for x in getattr(game, "_extra_owner_ids", set()) or set():
                if int(pid) == int(x):
                    owner_ok = True
                    break
            if not owner_ok and hasattr(game, "is_owner") and game.is_owner(pid):
                owner_ok = True
        except Exception:
            owner_ok = bool(getattr(game, "is_owner", lambda _p: False)(pid))
        if not owner_ok:
            await out("❌ فقط مالک")
            return True
        filt = sub or "pending"
        try:
            page = int(parts[4]) if len(parts) > 4 else 0
        except Exception:
            page = 0
        page = max(0, page)
        per = 8
        status = STATUS_AWAITING_REVIEW if filt == "pending" else None
        try:
            total = await shop.count_orders(status)
            orders = await shop.list_orders(status, limit=per, offset=page * per)
        except Exception as e:
            log.exception("olist")
            await out(f"خطا در خواندن سفارش‌ها: {type(e).__name__}")
            return True
        title = "🟡 سفارش‌های منتظر بررسی" if filt == "pending" else "📋 تاریخچه همه سفارش‌ها"
        pages = max(1, (total + per - 1) // per)
        lines = [title, f"صفحه {page+1}/{pages} — کل: {total}", "━━━━━━━━━━━━"]
        rows = []
        if not orders:
            lines.append("موردی نیست.")
        for o in orders:
            lines.append(shop.format_order_brief(o))
            rows.append([(f"🔎 سفارش #{o['id']}", f"ng:pshop:oview:{o['id']}")])
        nav = []
        if page > 0:
            nav.append(("◀️ قبلی", f"ng:pshop:olist:{filt}:{page-1}"))
        if (page + 1) * per < total:
            nav.append(("▶️ بعدی", f"ng:pshop:olist:{filt}:{page+1}"))
        if nav:
            rows.append(nav)
        rows.append([
            ("🟡 منتظرها", "ng:pshop:olist:pending:0"),
            ("📋 همه", "ng:pshop:olist:all:0"),
        ])
        rows.append([("🔙 پنل مالک", "ng:opanel"), ("🏠 خانه", "ng:home")])
        await out(chr(10).join(lines), ik(rows))
        return True

    if action == "oview" and sub.isdigit():
        owner_ok = False
        try:
            if game.owner_id and int(pid) == int(game.owner_id):
                owner_ok = True
            for x in getattr(game, "_extra_owner_ids", set()) or set():
                if int(pid) == int(x):
                    owner_ok = True
                    break
            if not owner_ok and hasattr(game, "is_owner") and game.is_owner(pid):
                owner_ok = True
        except Exception:
            owner_ok = bool(getattr(game, "is_owner", lambda _p: False)(pid))
        if not owner_ok:
            await out("❌ فقط مالک")
            return True
        oid = int(sub)
        order = await shop.get_order(oid)
        if not order:
            await out("سفارش یافت نشد.", ik([[("📋 سفارش‌ها", "ng:pshop:olist:pending:0")]]))
            return True
        try:
            pl = await game.db.fetchrow(
                "SELECT username, display_name FROM ng_players WHERE player_id=$1",
                (int(order["player_id"]),),
            )
        except Exception:
            pl = None
        uname = (pl or {}).get("username") if pl else None
        dname = (pl or {}).get("display_name") if pl else None
        label = f"{dname or ''} @{uname} ({order['player_id']})".strip() if pl else str(order["player_id"])
        text = shop.owner_order_text(order, label)
        st = str(order.get("status") or "")
        rows = []
        if st == STATUS_AWAITING_REVIEW:
            rows.append([
                ("✅ تأیید", f"ng:pshop:own:ok:{oid}"),
                ("❌ رد", f"ng:pshop:own:no:{oid}"),
            ])
        if order.get("receipt_file_id"):
            rows.append([("🖼 دیدن عکس فیش", f"ng:pshop:own:rcpt:{oid}")])
        rows.append([
            ("🟡 منتظرها", "ng:pshop:olist:pending:0"),
            ("📋 همه", "ng:pshop:olist:all:0"),
        ])
        rows.append([("🔙 پنل مالک", "ng:opanel")])
        await out(text, ik(rows))
        return True

    # ── Owner actions: ng:pshop:own:ok:ID ─────────────────
    if action == "own" and len(parts) >= 5:
        op = parts[3]
        try:
            oid = int(parts[4])
        except Exception:
            await out("شناسه سفارش نامعتبر.")
            return True
        owner_ok = False
        try:
            if game.owner_id and int(pid) == int(game.owner_id):
                owner_ok = True
            for x in getattr(game, "_extra_owner_ids", set()) or set():
                if int(pid) == int(x):
                    owner_ok = True
        except Exception:
            pass
        if not owner_ok:
            await out("⛔ فقط مالک.")
            return True
        if op == "ok":
            try:
                notes = await shop.approve_order(oid, pid)
                order = await shop.get_order(oid)
                await out(notes)
                if order:
                    await _notify_player(game, int(order["player_id"]), notes)
            except PaidShopError as e:
                await out(str(e))
            except Exception as e:
                log.exception("pshop approve")
                await out(f"خطا در تأیید: {type(e).__name__}")
            return True
        if op == "no":
            await _set_pending(game, pid, "pshop_reject", order_id=oid)
            await out(f"دلیل رد سفارش #{oid} را بنویسید:")
            return True
        if op == "rcpt":
            # NEVER edit the owner order message — always send a NEW photo message.
            order = await shop.get_order(oid)
            fid = (order or {}).get("receipt_file_id")
            bot = getattr(game, "_bot_ref", None)
            if not fid:
                await _send_text_to_chat(bot, pid, f"رسیدی برای سفارش #{oid} ثبت نشده است.")
                return True
            ok = await _send_photo_to_chat(
                bot, pid, str(fid), caption=f"🖼 رسید واریزی سفارش #{oid}"
            )
            if not ok:
                await _send_text_to_chat(
                    bot,
                    pid,
                    f"❌ نتوانستم تصویر رسید سفارش #{oid} را ارسال کنم. ممکن است file_id منقضی شده باشد؛ از کاربر بخواهید دوباره رسید بفرستد.",
                )
            return True

    await out(pshop_home_text(), ik(pshop_home_kb()))
    return True


async def _notify_owner_order(game, order):
    shop = await _ensure_shop(game)
    pid = int(order["player_id"])
    try:
        pl = await game.db.fetchrow(
            "SELECT username, display_name FROM ng_players WHERE player_id=$1", (pid,)
        )
    except Exception:
        pl = None
    uname = (pl or {}).get("username") if pl else None
    dname = (pl or {}).get("display_name") if pl else None
    label = f"{dname or ''} @{uname} ({pid})".strip() if pl else str(pid)
    text = shop.owner_order_text(order, label)
    oids = set()
    if getattr(game, "owner_id", None):
        oids.add(int(game.owner_id))
    for x in getattr(game, "_extra_owner_ids", set()) or set():
        try:
            oids.add(int(x))
        except Exception:
            pass
    bot = getattr(game, "_bot_ref", None)
    if not bot:
        log.warning("paid_shop: no bot ref for owner notify")
        return
    from bot.ng_ui import ik
    kb_rows = [
        [("✅ تأیید", f"ng:pshop:own:ok:{order['id']}"), ("❌ رد", f"ng:pshop:own:no:{order['id']}")],
        [("🖼 رسید", f"ng:pshop:own:rcpt:{order['id']}")],
    ]
    markup = ik(kb_rows)
    for oid in oids:
        try:
            try:
                await bot.send_message(oid, text[:3500], components=markup)
            except TypeError:
                try:
                    await bot.send_message(oid, text[:3500], reply_markup=markup)
                except Exception:
                    await bot.send_message(oid, text[:3500])
            fid = order.get("receipt_file_id")
            if fid:
                ok = await _send_photo_to_chat(
                    bot, oid, str(fid), caption=f"🖼 رسید واریزی سفارش #{order['id']}"
                )
                if not ok:
                    log.warning("could not send receipt photo to owner %s order %s", oid, order.get("id"))
        except Exception:
            log.exception("notify owner %s", oid)


async def _notify_player(game, pid, text):
    bot = getattr(game, "_bot_ref", None)
    if not bot:
        return
    try:
        await bot.send_message(int(pid), str(text)[:3500])
    except Exception:
        log.exception("notify player %s", pid)


async def handle_pshop_text(game, pid, text, reply, ik, _set_pending, _clear_pending, _get_pending, message=None):
    """Handle typed input while a paid-shop pending step is active.

    Must return True for ANY pshop_* kind so ng_ui does not treat the
    pending as expired and wipe the flow.
    """
    st = await _get_pending(game, pid)
    if not st:
        return False
    kind = str(st.get("kind") or "")
    if not kind.startswith("pshop_"):
        return False

    shop = await _ensure_shop(game)
    raw = (text or "").strip()
    low = raw.lower()
    cancel_words = {"لغو", "انصراف", "cancel", "/cancel", "منو", "بازگشت"}
    if low in cancel_words or raw in cancel_words:
        await _clear_pending(game, pid)
        await reply(message, "عملیات فروشگاه پولی لغو شد.", ik(pshop_home_kb()))
        return True

    def _parse_int(s: str):
        s2 = (s or "").strip().translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789"))
        s2 = s2.replace(",", "").replace("_", "").replace(" ", "")
        try:
            return int(float(s2))
        except Exception:
            return None

    if kind == "pshop_cty_name":
        name = raw
        if not (1 <= len(name) <= 16):
            await reply(message, "نام کشور ۱ تا ۱۶ کاراکتر.", ik([[("❌ انصراف", "ng:pshop:home")]]))
            return True
        await _set_pending(game, pid, "pshop_cty_leader", country_name=name)
        await reply(message, "نام رهبر را بفرستید (۱ تا ۱۶ کاراکتر):", ik([[("❌ انصراف", "ng:pshop:home")]]))
        return True

    if kind == "pshop_cty_leader":
        leader = raw
        if not (1 <= len(leader) <= 16):
            await reply(message, "نام رهبر ۱ تا ۱۶ کاراکتر.", ik([[("❌ انصراف", "ng:pshop:home")]]))
            return True
        try:
            msg = await shop.add_country(pid, st.get("country_name") or "", leader)
            await _clear_pending(game, pid)
            await reply(message, msg, ik(pshop_home_kb()))
        except PaidShopError as e:
            await reply(message, str(e), ik([[("❌ انصراف", "ng:pshop:home")]]))
        except Exception as e:
            log.exception("pshop cty")
            await reply(message, f"خطا: {type(e).__name__}", ik(pshop_home_kb()))
        return True

    if kind == "pshop_reject":
        oid = int(st.get("order_id") or 0)
        reason = raw[:500] or "بدون توضیح"
        if not oid:
            await _clear_pending(game, pid)
            await reply(message, "شناسه سفارش نامعتبر است. دوباره از دکمه رد اقدام کنید.")
            return True
        try:
            # reject_order(order_id, owner_id, reason) — order first!
            actor = int(pid)
            order = await shop.reject_order(oid, actor, reason)
            await _clear_pending(game, pid)
            text = f"❌ سفارش #{oid} رد شد.\nدلیل: {reason}"
            await reply(
                message,
                text,
                ik([[("📋 سفارش‌ها", "ng:pshop:olist:pending:0")], [("🔙", "ng:pshop:home")]]),
            )
            try:
                if order:
                    await _notify_player(
                        game,
                        int(order["player_id"]),
                        f"❌ سفارش #{oid} رد شد.\nدلیل: {reason}",
                    )
            except Exception:
                log.exception("notify player reject")
        except PaidShopError as e:
            await reply(message, f"❌ {e}", ik([[("📋 سفارش‌ها", "ng:pshop:olist:pending:0")]]))
        except Exception as e:
            log.exception("pshop reject text")
            await reply(message, f"خطا: {e}")
        return True

    if kind == "pshop_tre":
        n = _parse_int(raw)
        if n is None:
            amt = int(st.get("amount") or TREASURY_MIN)
            await reply(
                message,
                "برای تنظیم مقدار خزانه از دکمه‌های ➕/➖ استفاده کنید یا یک عدد بفرستید.\nبرای لغو: لغو",
                ik(_tre_kb()),
            )
            return True
        if 0 < n < TREASURY_MIN:
            n = n * TREASURY_UNIT
        n = max(TREASURY_MIN, min(TREASURY_MAX, int(n)))
        await _set_pending(game, pid, "pshop_tre", amount=n)
        await reply(message, _tre_text(n), ik(_tre_kb()))
        return True

    if kind == "pshop_atom":
        n = _parse_int(raw)
        atom_kb = [
            [("➖۱", "ng:pshop:atom:-1"), ("➕۱", "ng:pshop:atom:+1")],
            [("➖۱۰", "ng:pshop:atom:-10"), ("➕۱۰", "ng:pshop:atom:+10")],
            [("✅ افزودن به سبد", "ng:pshop:atom:add")],
            [("🔙 فروشگاه", "ng:pshop:home")],
        ]
        if n is None or n < 1:
            await reply(
                message,
                "تعداد بمب را با دکمه‌ها انتخاب کنید یا یک عدد بفرستید.\nبرای لغو: لغو",
                ik(atom_kb),
            )
            return True
        n = max(1, min(100, int(n)))
        await _set_pending(game, pid, "pshop_atom", qty=n)
        await reply(message, f"☢️ تعداد بمب اتم: {n}\nقیمت تقریبی در سبد هنگام افزودن محاسبه می‌شود.", ik(atom_kb))
        return True

    if kind == "pshop_pay":
        await reply(
            message,
            "در مرحله پرداخت هستید.\nاز دکمه‌های کارت‌به‌کارت / پاکت و سپس «پرداخت کردم» استفاده کنید.\nبرای لغو: لغو",
            ik([
                [("💳 کارت‌به‌کارت", "ng:pshop:pay:card"), ("🎁 پاکت", "ng:pshop:pay:packet")],
                [("🔙 فروشگاه", "ng:pshop:home")],
            ]),
        )
        return True

    if kind == "pshop_receipt":
        await reply(
            message,
            "📸 در این مرحله فقط عکس رسید را ارسال کنید (نه متن).\nاگر می‌خواهید انصراف دهید بنویسید: لغو",
            ik([[("❌ انصراف", "ng:pshop:home")]]),
        )
        return True

    # Any other pshop_* pending: keep state, guide user
    await reply(
        message,
        "این پیام برای مرحله فعلی فروشگاه پولی قابل استفاده نیست.\nاز دکمه‌های همان منو استفاده کنید یا بنویسید: لغو",
        ik([[("🛒 سبد", "ng:pshop:cart"), ("🔙 فروشگاه", "ng:pshop:home")]]),
    )
    return True


async def handle_pshop_photo(game, pid, message, reply, ik, _set_pending, _clear_pending, _get_pending, file_id: str | None = None):
    """Save receipt photo, notify owner, thank the user with a NEW message."""
    st = await _get_pending(game, pid)
    if not st:
        return False
    kind = str(st.get("kind") or "")
    if kind not in ("pshop_receipt", "pshop_pay"):
        return False
    oid = int(st.get("order_id") or 0)
    if not oid:
        return False

    if not file_id:
        photos = None
        if isinstance(message, dict):
            photos = message.get("photo")
        else:
            photos = getattr(message, "photo", None) or getattr(message, "photos", None)
        if photos:
            if isinstance(photos, list) and photos:
                last = photos[-1]
                file_id = last.get("file_id") if isinstance(last, dict) else (
                    getattr(last, "file_id", None) or getattr(last, "id", None)
                )
            elif isinstance(photos, dict):
                file_id = photos.get("file_id") or photos.get("id")
        if not file_id and isinstance(message, dict):
            doc = message.get("document") or {}
            file_id = doc.get("file_id")
        if not file_id and message is not None and not isinstance(message, dict):
            doc = getattr(message, "document", None)
            if doc is not None:
                file_id = getattr(doc, "file_id", None) or getattr(doc, "id", None)

    bot = getattr(game, "_bot_ref", None)
    if not file_id:
        await _send_text_to_chat(bot, int(pid), "عکس رسید معتبر نیست. دوباره به‌صورت عکس ارسال کنید.")
        return True

    shop = await _ensure_shop(game)
    try:
        order = await shop.mark_awaiting_review(int(oid), int(pid), receipt_file_id=str(file_id))
    except PaidShopError as e:
        await _send_text_to_chat(bot, int(pid), str(e))
        return True
    except Exception:
        log.exception("mark_awaiting_review")
        await _send_text_to_chat(bot, int(pid), "خطا در ثبت رسید. دوباره تلاش کنید.")
        return True

    await _clear_pending(game, pid)

    try:
        await _notify_owner_order(game, order)
    except Exception:
        log.exception("notify owner after receipt")

    thanks = (
        "درود دوست عزیز ❤️"
        + chr(10) + chr(10)
        + "از اعتماد شما به جنگ جهانی ممنونیم!"
        + chr(10) + chr(10)
        + "رسید پرداخت شما با موفقیت دریافت شد و درخواست خریدتان برای بررسی مالک ارسال شد."
        + chr(10) + chr(10)
        + "محصولات پس از تأیید مالک به حساب شما اضافه خواهند شد."
        + chr(10) + chr(10)
        + "لطفاً کمی صبور باشید؛ درخواست شما در حال بررسی است."
        + chr(10) + chr(10)
        + "از همراهی شما سپاسگزاریم ❤️"
    )
    kb = None
    try:
        kb = ik([[("متوجه شدم و بازگشت به منوی اصلی", "ng:home")]])
    except Exception:
        kb = None
    # Prefer reply on original message; fall back to direct send (never silent)
    sent = False
    try:
        if message is not None and not isinstance(message, dict) and hasattr(message, "reply"):
            await reply(message, thanks, kb)
            sent = True
    except Exception:
        log.exception("reply thanks failed")
    if not sent:
        await _send_text_to_chat(bot, int(pid), thanks, kb=kb)
    return True
