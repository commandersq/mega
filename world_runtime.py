"""Safe shared world runtime: country selection, public administration and economy."""
from __future__ import annotations

import json
import logging
from contextlib import asynccontextmanager
from pathlib import Path
from datetime import datetime, timezone

from database.interface import Database
from peyk import F
from engine.world_engine import WorldEngine
from engine.economy_engine import EconomyEngine
from engine.ai_engine import AIEngine
from engine.world_ticker import WorldTicker
from modules.countries.management import CountryManagement
from modules.trade.service import TradeService, TradeError
from modules.news.service import NewsService
from modules.diplomacy.alliances import AllianceService, AllianceError
from modules.diplomacy.peace import PeaceService, PeaceError
from modules.support.service import SupportService, TicketError
from modules.diplomacy.aid import AidService, AidError
from modules.markets.service import MarketService, MarketError, CATEGORY_FA, LIMITED_CATEGORIES
from bot.keyboards.main_menu import (main_menu_text, countries_page_text, management_help, main_menu_keyboard, more_menu_keyboard, country_menu_keyboard, countries_page_keyboard)
from bot.handlers.start import WELCOME
from modules.ng.game import Game
from bot.ng_handlers import register_ng_handlers
from bot.ng_ui import register_handlers as register_ng_ui_handlers

log = logging.getLogger("worldwar.world")
ROOT = Path(__file__).resolve().parent
MIGRATIONS = (
    "001_initial.sql",
    "002_player_briefing.sql",
    "003_country_management.sql",
    "004_safe_trade.sql",
    "004_phase4_economy.sql",
    "005_safe_market.sql",
    "006_safe_alliances.sql",
    "007_peace_diplomacy.sql",
    "008_support_tickets.sql",
    "010_new_generation.sql",
    "011_workshop_npt_settings.sql",
    "012_war_test_membership.sql",
    "013_membership_cache_nuke.sql",
    "014_owner_panel_users.sql",
    "015_military_catalog_note.sql",
    "016_cyber_defense.sql",
    "017_alliances_referral_owner_away.sql",
    "018_alliance_system_v2.sql",
    "019_defense_wear_double_hp.sql",
    "019_fast_attack_cd.sql",
    "020_country_control.sql",
    "021_finance_ops.sql",
    "022_equipment_stats.sql",
    "024_donations_owners_snapshots.sql",
    "025_anonymous_hacker.sql",
    "026_platform_player_ids_bigint.sql",
    "027_platform_forced_membership.sql",
)
SEED_PATH = ROOT / "data" / "countries" / "seed_2020.json"


class PgDatabase(Database):
    def __init__(self, pool):
        self.pool = pool

    async def connect(self): return None
    async def close(self): return None

    async def execute(self, sql, args=()):
        return await self.pool.execute(sql, *args)

    async def fetch(self, sql, args=()):
        rows = await self.pool.fetch(sql, *args)
        return [dict(row) for row in rows]

    async def fetchrow(self, sql, args=()):
        row = await self.pool.fetchrow(sql, *args)
        return dict(row) if row else None

    async def fetchval(self, sql, args=()):
        return await self.pool.fetchval(sql, *args)

    async def health_check(self):
        return await self.fetchval("SELECT 1") == 1

    @asynccontextmanager
    async def transaction(self):
        async with self.pool.acquire() as conn:
            async with conn.transaction():
                yield PgTransaction(conn)

    async def migrate(self):
        raise RuntimeError("Use the allow-listed safe migration runner.")


class PgTransaction:
    def __init__(self, conn):
        self.conn = conn

    async def execute(self, sql, args=()):
        return await self.conn.execute(sql, *args)

    async def fetch(self, sql, args=()):
        rows = await self.conn.fetch(sql, *args)
        return [dict(row) for row in rows]

    async def fetchrow(self, sql, args=()):
        row = await self.conn.fetchrow(sql, *args)
        return dict(row) if row else None

    async def fetchval(self, sql, args=()):
        return await self.conn.fetchval(sql, *args)

    async def health_check(self):
        return await self.fetchval("SELECT 1") == 1


async def _migrate_safe(pool):
    async with pool.acquire() as conn:
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS ww_schema_migrations (
                version TEXT PRIMARY KEY,
                applied_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            )
        """)
        for filename in MIGRATIONS:
            applied = await conn.fetchval(
                "SELECT 1 FROM ww_schema_migrations WHERE version=$1", filename
            )
            if applied:
                continue
            sql = (ROOT / "database" / "migrations" / filename).read_text(encoding="utf-8")
            async with conn.transaction():
                await conn.execute(sql)
                await conn.execute(
                    "INSERT INTO ww_schema_migrations(version) VALUES($1) ON CONFLICT DO NOTHING",
                    filename,
                )

        # Additive columns needed by the country dashboard.
        for statement in (
            "ALTER TABLE country_baselines ADD COLUMN IF NOT EXISTS leader_name TEXT",
            "ALTER TABLE country_baselines ADD COLUMN IF NOT EXISTS leader_title TEXT",
            "ALTER TABLE country_baselines ADD COLUMN IF NOT EXISTS government_type TEXT",
            "ALTER TABLE country_baselines ADD COLUMN IF NOT EXISTS flag TEXT",
            "ALTER TABLE countries ADD COLUMN IF NOT EXISTS flag TEXT",
        ):
            await conn.execute(statement)

        # The reference SQL is portable, but PostgreSQL needs defaults for generated IDs.
        for table in ("events", "news_items", "treaties", "sanctions"):
            sequence = f"ww_{table}_id_seq"
            await conn.execute(f"CREATE SEQUENCE IF NOT EXISTS {sequence}")
            await conn.execute(
                f"ALTER TABLE {table} ALTER COLUMN id SET DEFAULT nextval('{sequence}')"
            )
            await conn.execute(
                f"SELECT setval('{sequence}', GREATEST(COALESCE((SELECT MAX(id) FROM {table}), 0) + 1, 1), false)"
            )


async def _seed_countries(db):
    data = json.loads(SEED_PATH.read_text(encoding="utf-8"))
    count = 0
    for country in data["countries"]:
        code = country["country_code"]
        gdp = country.get("gdp_usd") or 0
        population = country.get("population") or 0
        await db.execute(
            """
            INSERT INTO country_baselines(
                country_code,name_en,name_fa,region,capital,population_ref,gdp_ref,
                currency_code,reference_date,source_note,confidence,meta_json,
                leader_name,leader_title,government_type,flag
            ) VALUES($1,$2,$3,$4,$5,$6,$7,$8,'2020-01-01',
                     'Historical public baseline; fictional game simulation','medium',$9,
                     $10,$11,$12,$13)
            ON CONFLICT(country_code) DO NOTHING
            """,
            (
                code, country.get("name_en") or code, country.get("name_fa"),
                country.get("region"), country.get("capital"), population, gdp,
                country.get("currency_code"),
                json.dumps({"currency_name": country.get("currency_name"), "sectors": country.get("sectors", [])}, ensure_ascii=False),
                country.get("leader_name"), country.get("leader_title"),
                country.get("government_type"), country.get("flag"),
            ),
        )
        await db.execute(
            """
            INSERT INTO countries(country_code,controlled_by,name_en,name_fa,population,treasury,stability,flag)
            VALUES($1,'ai',$2,$3,$4,0,50,$5)
            ON CONFLICT(country_code) DO NOTHING
            """,
            (code, country.get("name_en") or code, country.get("name_fa"), population, country.get("flag")),
        )
        count += 1
    log.info("Safe country baseline ready: %s countries", count)


async def bootstrap_world(pool):
    await _migrate_safe(pool)
    db = PgDatabase(pool)
    await _seed_countries(db)
    world = WorldEngine(db)
    await world.ensure_initialized()
    economy = EconomyEngine(db)
    management = CountryManagement(db, world, economy)
    await management.ensure_schema()
    async with pool.acquire() as conn:
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS ww_player_identity (
                id BIGSERIAL PRIMARY KEY,
                platform TEXT NOT NULL,
                external_id TEXT NOT NULL,
                username TEXT,
                display_name TEXT,
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                UNIQUE(platform, external_id)
            )
        """)
    trade = TradeService(db)
    market = MarketService(db, world)
    news_service = NewsService(db, world)
    alliances = AllianceService(db)
    peace = PeaceService(db)
    support = SupportService(db)
    aid = AidService(db)
    await market.ensure_seed()
    ai = AIEngine(db, world, management)
    ticker = WorldTicker(db, world, ai, market=market, interval_seconds=300)
    # NG Game core (reference World War systems, without legendary/paid-shop)
    owner_id = 0
    try:
        import os
        import config as _cfg
        # Prefer bale owner; also accept OWNER_ID env
        for key in ("OWNER_ID",):
            if os.getenv(key):
                owner_id = int(os.getenv(key))
                break
        if not owner_id:
            ids = getattr(_cfg, "OWNER_IDS", {}) or {}
            for plat in ("bale", "telegram", "splus", "rubika"):
                raw = str(ids.get(plat) or "").strip()
                if raw.isdigit() and int(raw) > 0:
                    owner_id = int(raw)
                    break
        if not owner_id:
            owner_id = int(getattr(_cfg, "OWNER_ID", 0) or 0)
    except Exception:
        log.exception("resolve owner_id")
        owner_id = 0
    from bot.platform_ids import encode_pid, all_config_owner_pids
    # Namespace primary owner as bale (legacy config OWNER_ID)
    primary = encode_pid("bale", owner_id) if owner_id else 0
    # Prefer platform-specific primary from OWNER_IDS.bale if present
    try:
        import config as _cfg
        bale_oid = str((getattr(_cfg, "OWNER_IDS", {}) or {}).get("bale") or "").strip()
        if bale_oid.isdigit():
            primary = encode_pid("bale", int(bale_oid))
    except Exception:
        pass
    game = Game(db, owner_id=primary)
    try:
        all_owners = all_config_owner_pids()
        if primary:
            all_owners.discard(int(primary))
        game._extra_owner_ids = set(all_owners)
        log.info("owners primary=%s extra=%s", primary, game._extra_owner_ids)
    except Exception:
        log.exception("extra owner ids")
    try:
        await game.bootstrap()
        log.info("NG Game bootstrap complete")
    except Exception:
        log.exception("NG Game bootstrap failed (non-fatal for legacy runtime)")
    # Force-bind UN to every configured owner id (platform-namespaced)
    try:
        from bot.platform_ids import all_config_owner_pids
        owner_ids = set(all_config_owner_pids())
        if game.owner_id:
            owner_ids.add(int(game.owner_id))
        for oid in owner_ids:
            try:
                await game.ensure_un_country()
                await game.bind_owner_un(int(oid))
                log.info("UN bound for owner id=%s", oid)
            except Exception:
                log.exception("UN bind owner %s", oid)
    except Exception:
        log.exception("owner UN bootstrap bind")
    return {
        "db": db,
        "world": world,
        "economy": economy,
        "management": management,
        "trade": trade,
        "market": market,
        "news": news_service,
        "alliances": alliances,
        "peace": peace,
        "support": support,
        "aid": aid,
        "ticker": ticker,
        "game": game,
    }


async def _identity(pool, platform, message, *, count_start=False):
    user = getattr(message, "from_user", None)
    external_id = getattr(message, "sender_id", None)
    if external_id is None and user is not None:
        external_id = getattr(user, "id", None)
    if external_id is None:
        raise ValueError("Peyk message has no sender id")
    username = getattr(user, "username", None) if user is not None else None
    first = getattr(user, "first_name", "") if user is not None else ""
    last = getattr(user, "last_name", "") if user is not None else ""
    display = " ".join(x for x in (first, last) if x).strip() or None
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """
            INSERT INTO ww_player_identity(platform,external_id,username,display_name)
            VALUES($1,$2,$3,$4)
            ON CONFLICT(platform,external_id) DO UPDATE SET
                username=COALESCE(EXCLUDED.username,ww_player_identity.username),
                display_name=COALESCE(EXCLUDED.display_name,ww_player_identity.display_name)
            RETURNING id,username,display_name
            """,
            platform, str(external_id), username, display,
        )
        pid = int(row["id"])
        await conn.execute(
            """
            INSERT INTO players(player_id,username,display_name,joined_at,last_seen_at,is_active)
            VALUES($1,$2,$3,NOW()::text,NOW()::text,1)
            ON CONFLICT(player_id) DO UPDATE SET
                username=COALESCE(EXCLUDED.username,players.username),
                display_name=COALESCE(EXCLUDED.display_name,players.display_name),
                last_seen_at=NOW()::text,is_active=1
            """,
            pid, row["username"], row["display_name"],
        )
        return pid, row["username"], row["display_name"]


async def _player_country(db, player_id):
    row = await db.fetchrow("SELECT country_code FROM players WHERE player_id=$1", (player_id,))
    return (row or {}).get("country_code")


async def _claim(pool, db, player_id, code):
    code = code.upper().strip()
    async with pool.acquire() as conn:
        async with conn.transaction():
            player = await conn.fetchrow(
                "SELECT country_code FROM players WHERE player_id=$1 FOR UPDATE", player_id
            )
            if not player:
                return "❌ ابتدا از دکمهٔ شروع ربات استفاده کنید."
            if player["country_code"]:
                return "❌ شما از قبل یک کشور دارید."
            country = await conn.fetchrow(
                "SELECT country_code,name_fa,name_en,owner_player_id FROM countries WHERE country_code=$1 FOR UPDATE",
                code,
            )
            if not country:
                return "❌ کد کشور پیدا نشد."
            if country["owner_player_id"] is not None:
                return "❌ این کشور قبلاً انتخاب شده است."
            await conn.execute(
                "UPDATE countries SET owner_player_id=$1,controlled_by='player',updated_at=NOW()::text WHERE country_code=$2",
                player_id, code,
            )
            await conn.execute("UPDATE players SET country_code=$1 WHERE player_id=$2", code, player_id)
    return f"✅ تبریک! کشور {country['name_fa'] or country['name_en']} ({code}) به شما واگذار شد."


def register_world_handlers(bot, pool, world, settings):
    async def safe_answer(message, body, reply_markup=None):
        try:
            plat = str(settings.get("platform") or "")
            chat = getattr(message, "chat", None)
            chat_id = getattr(chat, "id", None) if chat is not None else None
            if chat_id is None:
                chat_id = getattr(message, "chat_id", None)
            if chat_id is None:
                raw_chat = getattr(message, "_chat", None)
                chat_id = raw_chat() if callable(raw_chat) else raw_chat
            # Prefer explicit send_message on rubika/telegram (answer() often no-ops)
            if plat in ("rubika", "telegram") or chat_id is not None:
                if chat_id is None:
                    raise ValueError(f"{plat or 'platform'} message has no chat id")
                last_err = None
                for cid in (str(chat_id), chat_id):
                    try:
                        await bot.send_message(cid, str(body), reply_markup=reply_markup)
                        return True
                    except TypeError:
                        try:
                            await bot.send_message(cid, str(body))
                            return True
                        except Exception as e:
                            last_err = e
                    except Exception as e:
                        last_err = e
                if last_err:
                    raise last_err
            await message.answer(body, reply_markup=reply_markup)
            return True
        except Exception as exc:
            log.warning(
                "message delivery failed | platform=%s | error=%s",
                settings["platform"],
                type(exc).__name__,
            )
            return False

    db = world["db"]
    management = world["management"]
    trade = world["trade"]
    market = world["market"]
    news_service = world["news"]
    alliances = world["alliances"]
    peace = world["peace"]
    support = world["support"]
    aid = world["aid"]

    def _external_id(message):
        user = getattr(message, "from_user", None)
        value = getattr(message, "sender_id", None)
        if value is None and user is not None:
            value = getattr(user, "id", None)
        return str(value) if value is not None else ""

    def _is_owner(message):
        owner = str(settings.get("owner_id") or "")
        return bool(owner) and _external_id(message) == owner

    async def get_pid(message):
        return (await _identity(pool, settings["platform"], message))[0]

    async def show_countries(message, page=0):
        pid = await get_pid(message)
        existing = await _player_country(db, pid)
        if existing:
            await safe_answer(
                message,
                "شما هم‌اکنون یک کشور دارید. برای مشاهدهٔ کشور خود از دکمهٔ «🏛 کشور من» استفاده کنید.",
                reply_markup=main_menu_keyboard(_is_owner(message)),
            )
            return
        page = max(0, int(page))
        total = int(await db.fetchval(
            "SELECT COUNT(*) FROM countries WHERE owner_player_id IS NULL AND controlled_by='ai'"
        ) or 0)
        page_size = 20
        pages = max(1, (total + page_size - 1) // page_size)
        page = min(page, pages - 1)
        rows = await db.fetch(
            """
            SELECT c.country_code,c.name_fa,c.name_en,c.flag,c.owner_player_id
            FROM countries c
            WHERE c.owner_player_id IS NULL AND c.controlled_by='ai'
            ORDER BY c.name_fa NULLS LAST,c.country_code
            LIMIT $1 OFFSET $2
            """,
            (page_size, page * page_size),
        )
        await safe_answer(
            message,
            countries_page_text(rows, page=page, pages=pages, total=total),
            reply_markup=countries_page_keyboard(rows, page=page, pages=pages),
        )

    @bot.callback_query(F.data.startswith("ww:country:"))
    async def country_picker_callback(query):
        data = str(getattr(query, "data", "") or "")
        code = data.removeprefix("ww:country:").strip().upper()
        message = getattr(query, "message", None)
        sender = getattr(query, "from_user", None)
        external_id = str(getattr(sender, "id", "") or "")
        if not code or message is None or not external_id:
            await query.answer("درخواست انتخاب کشور نامعتبر است.", show_alert=True)
            return
        platform = settings["platform"]
        row = await db.fetchrow(
            "SELECT id FROM ww_player_identity WHERE platform=$1 AND external_id=$2",
            (platform, external_id),
        )
        if not row:
            await query.answer("ابتدا ربات را با دکمهٔ شروع فعال کنید.", show_alert=True)
            return
        pid = int(row["id"])
        result = await _claim(pool, db, pid, code)
        await query.answer("درخواست ثبت شد.")
        await safe_answer(message, result, reply_markup=country_menu_keyboard() if result.startswith("✅") else main_menu_keyboard(_is_owner(message)))
        if result.startswith("✅"):
            await show_country(message)

    @bot.callback_query(F.data.startswith("ww:countries:"))
    async def country_picker_page(query):
        message = getattr(query, "message", None)
        try:
            page = max(0, int(str(getattr(query, "data", "")).rsplit(":", 1)[-1]))
        except (TypeError, ValueError):
            page = 0
        await query.answer()
        if message is not None:
            await show_countries(message, page)

    @bot.callback_query(F.data == "ww:menu")
    async def country_picker_back(query):
        message = getattr(query, "message", None)
        await query.answer()
        if message is not None:
            await safe_answer(message, main_menu_text(), reply_markup=main_menu_keyboard(_is_owner(message)))

    async def show_country(message):
        pid = await get_pid(message)
        code = await _player_country(db, pid)
        if not code:
            await safe_answer(message, "هنوز کشوری انتخاب نکرده‌ای. از دکمه «🗺 انتخاب کشور» استفاده کن.", reply_markup=main_menu_keyboard(_is_owner(message)))
            return
        await safe_answer(message, await management.dashboard(code), reply_markup=country_menu_keyboard())

    async def show_economy(message):
        pid = await get_pid(message)
        code = await _player_country(db, pid)
        if not code:
            await safe_answer(message, "ابتدا از دکمه «🗺 انتخاب کشور» یک کشور انتخاب کن.", reply_markup=main_menu_keyboard(_is_owner(message)))
            return
        await safe_answer(message, await management.dashboard(code), reply_markup=country_menu_keyboard())

    
    # --- NG (reference) menus & callbacks via Peyk ---
    game = world.get("game")
    def _owner_msg(message):
        try:
            from bot.platform_ids import encode_pid, all_config_owner_pids
            uid = getattr(getattr(message, "from_user", None), "id", None)
            if uid is None:
                uid = getattr(message, "sender_id", None)
            if uid is None:
                return False
            uid = encode_pid(settings.get("platform") or "bale", int(uid))
            if game is not None and game.is_owner(uid):
                return True
            if uid in all_config_owner_pids():
                return True
            return False
        except Exception:
            return False
    if game is not None:
        # Full reference UI (menus, callbacks, owner/staff) adapted for Peyk
        try:
            register_ng_ui_handlers(bot, {"game": game, "settings": settings, "platform": settings.get("platform")})
            log.info("Full NG UI registered for platform=%s", settings.get("platform"))
        except Exception:
            log.exception("register_ng_ui_handlers failed")
            # Fallback lightweight handlers
            try:
                register_ng_handlers(bot, game, settings, is_owner_fn=_owner_msg)
                log.info("Fallback NG handlers registered for platform=%s", settings.get("platform"))
            except Exception:
                log.exception("register_ng_handlers failed")
    else:
        log.error("NG Game missing — reply buttons will be limited")

    @bot.command("start")
    async def start(message):
        # Prefer full NG UI (critical for Telegram where /start is command-only)
        ng_handler = settings.get("_ng_on_message")
        if callable(ng_handler):
            try:
                try:
                    if not getattr(message, "text", None):
                        message.text = "/start"
                    if not getattr(message, "content", None):
                        message.content = "/start"
                except Exception:
                    pass
                await ng_handler(message)
                return
            except Exception:
                log.exception("NG start delegate failed on %s", settings["platform"])
        try:
            pid, _, _ = await _identity(pool, settings["platform"], message, count_start=True)
            total = await db.fetchval("SELECT COUNT(*) FROM players WHERE is_active=1")
            await safe_answer(message, 
                WELCOME + "\n\n" + main_menu_text()
                + f"\n\n🆔 شناسه بازیکن: {pid}\n👥 بازیکنان ثبت‌شده: {total}",
                reply_markup=main_menu_keyboard(_is_owner(message)),
            )
        except Exception:
            log.exception("start failed on %s", settings["platform"])
            await safe_answer(message, "❌ فعلاً در ثبت اطلاعات مشکلی پیش آمد. کمی بعد دوباره /start را بزن.")

    @bot.command("help")
    async def help_command(message):
        await safe_answer(message,
            "📖 راهنمای WORLD WAR\n\n"
            "از دکمه‌های منوی پایین استفاده کنید:\n"
            "• 🗺 انتخاب کشور\n"
            "• 🏛 کشور من / 💰 وضعیت اقتصاد\n"
            "• 🛒 فروشگاه جنگ / 📦 انبار تجهیزات\n"
            "• ⚔️ بخش نظامی / 🤝 اتحاد نظامی\n"
            "• 📂 بخش‌های بیشتر / 🎫 پشتیبانی\n\n"
            "/start — شروع مجدد\n/menu — منوی اصلی\n/status — وضعیت ربات\n\n"
            "این ربات یک بازی داستانی و سرگرمی است."
        )

    @bot.command("menu")
    async def menu(message):
        ng_handler = settings.get("_ng_on_message")
        if callable(ng_handler):
            try:
                try:
                    message.text = "/start"
                    message.content = "/start"
                except Exception:
                    pass
                await ng_handler(message)
                return
            except Exception:
                log.exception("NG menu delegate failed")
        await get_pid(message)
        await safe_answer(message, main_menu_text(), reply_markup=main_menu_keyboard(_is_owner(message)))

    @bot.command("countries")
    async def countries(message):
        parts = (getattr(message, "text", "") or "").split()
        page = 0
        if len(parts) > 1:
            try:
                page = max(0, int(parts[1]) - 1)
            except ValueError:
                page = 0
        await show_countries(message, page)

    @bot.command("claim")
    async def claim(message):
        pid = await get_pid(message)
        parts = (getattr(message, "text", "") or "").split()
        if len(parts) < 2:
            await safe_answer(message, "نمونه: /claim IR")
            return
        await safe_answer(message, await _claim(pool, db, pid, parts[1]))

    @bot.command("country")
    async def country(message):
        await show_country(message)

    @bot.command("profile")
    async def profile(message):
        pid = await get_pid(message)
        row = await db.fetchrow(
            "SELECT username,display_name,joined_at,country_code,is_active FROM players WHERE player_id=$1",
            (pid,),
        )
        name = (row or {}).get("display_name") or (f"@{row['username']}" if row and row.get("username") else "بازیکن")
        country = (row or {}).get("country_code")
        country_name = None
        if country:
            c = await db.fetchrow("SELECT name_fa,name_en,flag FROM countries WHERE country_code=$1",(country,))
            if c:
                country_name = f"{c.get('flag') or ''} {c.get('name_fa') or c.get('name_en') or country}"
        await safe_answer(
            message,
            f"👤 پروفایل بازیکن\\n\\nنام: {name}\\nشناسه داخلی: {pid}\\n"
            f"پیام‌رسان: {settings['platform']}\\nکشور: {country_name or 'انتخاب نشده'}\\n"
            f"وضعیت: {'فعال' if row and row.get('is_active') else 'غیرفعال'}"
        )

    @bot.command("settings")
    async def settings_command(message):
        pid = await get_pid(message)
        code = await _player_country(db, pid)
        await safe_answer(
            message,
            "⚙️ تنظیمات حساب\\n\\n"
            f"پیام‌رسان فعال: {settings['platform']}\\n"
            f"شناسه داخلی بازی: {pid}\\n"
            f"کشور انتخاب‌شده: {code or 'ندارد'}\\n\\n"
            "برای تغییر کشور ابتدا باید از مدیریت بازی درخواست آزادسازی ثبت شود."
        )

    @bot.command("management")
    async def management_help_command(message):
        await safe_answer(message, management_help())

    async def show_alliances(message):
        rows = await alliances.list_active()
        if not rows:
            await safe_answer(message, "🤝 اتحادهای جهان\n\nهنوز اتحادی ساخته نشده است.\nساخت اتحاد: /alliance-create NAME")
            return
        lines = ["🤝 اتحادهای فعال جهان", ""]
        for row in rows[:20]:
            lines.append(f"#{row['id']} | {row['name']} | اعضا: {row['member_count']}/{row['max_members']} | خزانه: {float(row['treasury']):,.0f}")
        lines.extend(["", "برای مشاهده اتحاد خود: /alliance"])
        await safe_answer(message, "\n".join(lines)[:3500])

    async def show_my_alliance(message):
        pid = await get_pid(message)
        country = await _player_country(db, pid)
        if not country:
            await safe_answer(message, "ابتدا کشور انتخاب کن.")
            return
        member = await alliances.member_of(country)
        if not member:
            await safe_answer(message, "کشور شما عضو اتحادی نیست.\n/alliances برای مشاهده اتحادها")
            return
        members = await alliances.members(member["alliance_id"])
        lines = [
            f"🤝 اتحاد «{member['name']}»",
            f"شناسه: #{member['alliance_id']}",
            f"نقش شما: {member['role']}",
            f"خزانه اتحاد: {float(member['treasury']):,.0f} / {float(member['treasury_cap']):,.0f}",
            "",
            "اعضا:",
        ]
        for item in members:
            lines.append(f"• {item.get('flag') or ''} {item.get('name_fa') or item['country_code']} ({item['country_code']}) — {item['role']}")
        lines.extend(["", "واریز: /alliance-deposit AMOUNT", "برداشت بنیان‌گذار: /alliance-withdraw AMOUNT", "تقسیم خزانه: /alliance-split"])
        await safe_answer(message, "\n".join(lines)[:3500])

    @bot.command("alliances")
    async def alliances_list(message):
        await show_alliances(message)

    @bot.command("alliance")
    async def alliance_info(message):
        await show_my_alliance(message)

    @bot.command("alliance-create")
    async def alliance_create(message):
        pid = await get_pid(message)
        country = await _player_country(db, pid)
        name = (getattr(message, "text", "") or "").split(maxsplit=1)
        if not country:
            await safe_answer(message, "ابتدا کشور انتخاب کن.")
            return
        if len(name) < 2:
            await safe_answer(message, "نمونه: /alliance-create اتحاد پارس")
            return
        try:
            await safe_answer(message, await alliances.create(pid, country, name[1]))
        except AllianceError as exc:
            await safe_answer(message, f"❌ {exc}")

    @bot.command("alliance-join")
    async def alliance_join(message):
        pid = await get_pid(message)
        country = await _player_country(db, pid)
        parts = (getattr(message, "text", "") or "").split()
        if not country:
            await safe_answer(message, "ابتدا کشور انتخاب کن.")
            return
        try:
            await safe_answer(message, await alliances.join(pid, country, int(parts[1])))
        except (AllianceError, ValueError, IndexError) as exc:
            await safe_answer(message, f"❌ {exc}")

    @bot.command("alliance-leave")
    async def alliance_leave(message):
        pid = await get_pid(message)
        country = await _player_country(db, pid)
        try:
            await safe_answer(message, await alliances.leave(pid, country))
        except AllianceError as exc:
            await safe_answer(message, f"❌ {exc}")

    @bot.command("alliance-deposit")
    async def alliance_deposit(message):
        pid = await get_pid(message)
        country = await _player_country(db, pid)
        parts = (getattr(message, "text", "") or "").split()
        try:
            await safe_answer(message, await alliances.deposit(pid, country, float(parts[1])))
        except (AllianceError, ValueError, IndexError, TypeError) as exc:
            await safe_answer(message, f"❌ {exc}")

    @bot.command("alliance-withdraw")
    async def alliance_withdraw(message):
        pid = await get_pid(message)
        country = await _player_country(db, pid)
        parts = (getattr(message, "text", "") or "").split()
        try:
            await safe_answer(message, await alliances.withdraw(pid, country, float(parts[1])))
        except (AllianceError, ValueError, IndexError, TypeError) as exc:
            await safe_answer(message, f"❌ {exc}")

    @bot.command("alliance-pay")
    async def alliance_pay(message):
        pid = await get_pid(message)
        country = await _player_country(db, pid)
        parts = (getattr(message, "text", "") or "").split()
        try:
            await safe_answer(message, await alliances.pay_member(pid, country, parts[1].upper(), float(parts[2])))
        except (AllianceError, ValueError, IndexError, TypeError) as exc:
            await safe_answer(message, f"❌ {exc}")

    @bot.command("alliance-kick")
    async def alliance_kick(message):
        pid = await get_pid(message)
        country = await _player_country(db, pid)
        parts = (getattr(message, "text", "") or "").split()
        try:
            await safe_answer(message, await alliances.kick(pid, country, parts[1].upper()))
        except (AllianceError, ValueError, IndexError, TypeError) as exc:
            await safe_answer(message, f"❌ {exc}")

    @bot.command("alliance-rename")
    async def alliance_rename(message):
        pid = await get_pid(message)
        country = await _player_country(db, pid)
        parts = (getattr(message, "text", "") or "").split(maxsplit=1)
        try:
            await safe_answer(message, await alliances.rename(pid, country, parts[1]))
        except (AllianceError, ValueError, IndexError, TypeError) as exc:
            await safe_answer(message, f"❌ {exc}")

    @bot.command("alliance-split")
    async def alliance_split(message):
        pid = await get_pid(message)
        country = await _player_country(db, pid)
        try:
            await safe_answer(message, await alliances.equal_split(pid, country))
        except AllianceError as exc:
            await safe_answer(message, f"❌ {exc}")

    @bot.command("alliance-expand-members")
    async def alliance_expand_members(message):
        pid = await get_pid(message)
        country = await _player_country(db, pid)
        parts = (getattr(message, "text", "") or "").split()
        try:
            await safe_answer(message, await alliances.expand_members(pid, country, int(parts[1])))
        except (AllianceError, ValueError, IndexError, TypeError) as exc:
            await safe_answer(message, f"❌ {exc}")

    @bot.command("alliance-expand-treasury")
    async def alliance_expand_treasury(message):
        pid = await get_pid(message)
        country = await _player_country(db, pid)
        parts = (getattr(message, "text", "") or "").split()
        try:
            await safe_answer(message, await alliances.expand_treasury(pid, country, float(parts[1])))
        except (AllianceError, ValueError, IndexError, TypeError) as exc:
            await safe_answer(message, f"❌ {exc}")

    @bot.command("alliance-dissolve")
    async def alliance_dissolve(message):
        pid = await get_pid(message)
        country = await _player_country(db, pid)
        try:
            await safe_answer(message, await alliances.dissolve(pid, country))
        except AllianceError as exc:
            await safe_answer(message, f"❌ {exc}")

    
    @bot.command("owner")
    @bot.command("panel")
    async def owner_panel(message):
        ng_ui = getattr(bot, "_ng_ui", None)
        if ng_ui is None:
            await safe_answer(message, "پنل مالک در دسترس نیست.")
            return
        if not _owner_msg(message):
            await safe_answer(message, "دسترسی ندارید.")
            return
        await ng_ui.show_owner(message)

    @bot.command("admin")
    async def admin_panel(message):
        if not _is_owner(message):
            await safe_answer(message, "⛔ دسترسی ندارید.")
            return
        players = await db.fetchval("SELECT COUNT(*) FROM players WHERE is_active=1")
        countries = await db.fetchval("SELECT COUNT(*) FROM countries")
        tickets = await db.fetchval("SELECT COUNT(*) FROM ww_support_tickets WHERE platform=$1 AND status='open'", (settings["platform"],))
        await safe_answer(
            message,
            "🛠 پنل مدیریت WORLD WAR\n\n"
            f"بازیکنان فعال: {players}\nکشورها: {countries}\nدرخواست‌های باز این پیام‌رسان: {tickets}\n\n"
            "/admin-tickets — درخواست‌های پشتیبانی\n"
            "/admin-reply ID TEXT — پاسخ به درخواست\n"
            "/admin-close-ticket ID — بستن درخواست"
        )

    @bot.command("ticket")
    async def ticket_create(message):
        pid = await get_pid(message)
        body = (getattr(message, "text", "") or "").split(maxsplit=1)
        if len(body) < 2:
            await safe_answer(message, "نمونه: /ticket مشکل ورود | توضیح کامل مشکل")
            return
        raw = body[1]
        if "|" in raw:
            subject, detail = raw.split("|", 1)
        else:
            subject, detail = "درخواست پشتیبانی", raw
        try:
            await safe_answer(message, await support.create(pid, settings["platform"], _external_id(message), subject, detail))
        except TicketError as exc:
            await safe_answer(message, f"❌ {exc}")

    @bot.command("mytickets")
    async def my_tickets(message):
        pid = await get_pid(message)
        rows = await support.list_user(pid)
        if not rows:
            await safe_answer(message, "درخواستی ثبت نکرده‌ای.")
            return
        lines = ["🎫 درخواست‌های من", ""]
        for row in rows:
            lines.append(f"#{row['id']} | {row['subject']} | {row['status']}")
        lines.append("")
        lines.append("مشاهده: /ticket-view ID")
        await safe_answer(message, "\n".join(lines)[:3500])

    @bot.command("ticket-view")
    async def ticket_view(message):
        pid = await get_pid(message)
        parts = (getattr(message, "text", "") or "").split()
        try:
            if _is_owner(message):
                row, msgs = await support.get(int(parts[1]), platform=settings["platform"])
            else:
                row, msgs = await support.get(int(parts[1]), pid=pid, platform=settings["platform"])
            lines = [f"🎫 درخواست #{row['id']} — {row['subject']} ({row['status']})", ""]
            for item in msgs:
                lines.append(f"[{item['sender_role']}] {item['body']}")
            await safe_answer(message, "\n".join(lines)[:3500])
        except (TicketError, ValueError, IndexError) as exc:
            await safe_answer(message, f"❌ {exc}")

    @bot.command("ticket-reply")
    async def ticket_reply(message):
        pid = await get_pid(message)
        parts = (getattr(message, "text", "") or "").split(maxsplit=2)
        try:
            if len(parts) < 3:
                raise TicketError("نمونه: /ticket-reply ID متن پاسخ")
            await safe_answer(message, await support.reply(int(parts[1]), pid, settings["platform"], parts[2], "player"))
        except (TicketError, ValueError) as exc:
            await safe_answer(message, f"❌ {exc}")

    @bot.command("ticket-close")
    async def ticket_close(message):
        pid = await get_pid(message)
        parts = (getattr(message, "text", "") or "").split()
        try:
            await safe_answer(message, await support.close(int(parts[1]), pid, settings["platform"]))
        except (TicketError, ValueError, IndexError) as exc:
            await safe_answer(message, f"❌ {exc}")

    @bot.command("admin-tickets")
    async def admin_tickets(message):
        if not _is_owner(message):
            await safe_answer(message, "⛔ دسترسی ندارید.")
            return
        rows = await support.list_open(settings["platform"])
        if not rows:
            await safe_answer(message, "درخواست پشتیبانی بازی وجود ندارد.")
            return
        lines = ["🎫 درخواست‌های باز", ""]
        for row in rows:
            lines.append(f"#{row['id']} | player={row['player_id']} | {row['subject']}")
        lines.append("")
        lines.append("برای مشاهده: /ticket-view ID")
        await safe_answer(message, "\n".join(lines)[:3500])

    @bot.command("admin-reply")
    async def admin_reply(message):
        if not _is_owner(message):
            await safe_answer(message, "⛔ دسترسی ندارید.")
            return
        pid = await get_pid(message)
        parts = (getattr(message, "text", "") or "").split(maxsplit=2)
        try:
            if len(parts) < 3:
                raise TicketError("نمونه: /admin-reply ID متن پاسخ")
            await safe_answer(message, await support.reply(int(parts[1]), pid, settings["platform"], parts[2], "admin"))
        except (TicketError, ValueError) as exc:
            await safe_answer(message, f"❌ {exc}")

    @bot.command("admin-close-ticket")
    async def admin_close_ticket(message):
        if not _is_owner(message):
            await safe_answer(message, "⛔ دسترسی ندارید.")
            return
        pid = await get_pid(message)
        parts = (getattr(message, "text", "") or "").split()
        try:
            await safe_answer(message, await support.close(int(parts[1]), pid, settings["platform"], admin=True))
        except (TicketError, ValueError, IndexError) as exc:
            await safe_answer(message, f"❌ {exc}")

    @bot.command("aid-money")
    async def aid_money(message):
        pid = await get_pid(message)
        country = await _player_country(db, pid)
        parts = (getattr(message, "text", "") or "").split()
        try:
            await safe_answer(message, await aid.money(pid, country, parts[1], float(parts[2])))
        except (AidError, ValueError, IndexError, TypeError) as exc:
            await safe_answer(message, f"❌ {exc}")

    @bot.command("aid-resource")
    async def aid_resource(message):
        pid = await get_pid(message)
        country = await _player_country(db, pid)
        parts = (getattr(message, "text", "") or "").split()
        try:
            await safe_answer(message, await aid.resource(pid, country, parts[1], parts[2], float(parts[3])))
        except (AidError, ValueError, IndexError, TypeError) as exc:
            await safe_answer(message, f"❌ {exc}")

    @bot.command("peace")
    async def peace_menu(message):
        pid = await get_pid(message)
        country = await _player_country(db, pid)
        if not country:
            await safe_answer(message, "ابتدا کشور انتخاب کن.")
            return
        pending = await peace.pending_for(country)
        treaties = await peace.list_treaties(country)
        lines = ["🕊 دیپلماسی و پیمان‌های صلح", ""]
        lines.append("پیشنهادهای دریافتی:")
        if pending:
            for item in pending[:10]:
                lines.append(f"• #{item['id']} از {item['from_country']} — {item['terms']}")
        else:
            lines.append("• پیشنهادی وجود ندارد.")
        lines.extend(["", "پیمان‌های فعال:"])
        if treaties:
            for item in treaties[:10]:
                other = item["country_b"] if item["country_a"] == country else item["country_a"]
                lines.append(f"• {other} — {item['terms']}")
        else:
            lines.append("• پیمان فعالی وجود ندارد.")
        lines.extend(["", "پیشنهاد: /peace-propose CODE TERMS", "پذیرش: /peace-accept ID", "رد: /peace-reject ID", "پایان پیمان: /peace-break CODE"])
        await safe_answer(message, "\n".join(lines)[:3500])

    @bot.command("peace-propose")
    async def peace_propose(message):
        pid = await get_pid(message)
        country = await _player_country(db, pid)
        parts = (getattr(message, "text", "") or "").split(maxsplit=2)
        if not country:
            await safe_answer(message, "ابتدا کشور انتخاب کن.")
            return
        if len(parts) < 2:
            await safe_answer(message, "نمونه: /peace-propose DE پیمان صلح و همکاری")
            return
        try:
            terms = parts[2] if len(parts) > 2 else "پیمان صلح و همکاری"
            await safe_answer(message, await peace.propose(pid, country, parts[1], terms))
        except PeaceError as exc:
            await safe_answer(message, f"❌ {exc}")

    @bot.command("peace-accept")
    async def peace_accept(message):
        pid = await get_pid(message)
        country = await _player_country(db, pid)
        parts = (getattr(message, "text", "") or "").split()
        try:
            await safe_answer(message, await peace.accept(pid, country, int(parts[1])))
        except (PeaceError, ValueError, IndexError, TypeError) as exc:
            await safe_answer(message, f"❌ {exc}")

    @bot.command("peace-reject")
    async def peace_reject(message):
        pid = await get_pid(message)
        country = await _player_country(db, pid)
        parts = (getattr(message, "text", "") or "").split()
        try:
            await safe_answer(message, await peace.reject(pid, country, int(parts[1])))
        except (PeaceError, ValueError, IndexError, TypeError) as exc:
            await safe_answer(message, f"❌ {exc}")

    @bot.command("peace-break")
    async def peace_break(message):
        pid = await get_pid(message)
        country = await _player_country(db, pid)
        parts = (getattr(message, "text", "") or "").split()
        try:
            await safe_answer(message, await peace.break_treaty(pid, country, parts[1]))
        except (PeaceError, ValueError, IndexError, TypeError) as exc:
            await safe_answer(message, f"❌ {exc}")

    @bot.command("report")
    async def report(message):
        pid = await get_pid(message)
        code = await _player_country(db, pid)
        if not code:
            await safe_answer(message, "ابتدا کشور انتخاب کن.")
            return
        await safe_answer(message, await news_service.initial_country_report(code))

    @bot.command("news")
    async def news(message):
        rows = await db.fetch(
            "SELECT game_date,headline,body FROM news_items ORDER BY id DESC LIMIT 10"
        )
        if not rows:
            await safe_answer(message, "📰 هنوز خبری ثبت نشده است.")
            return
        lines = ["📰 آخرین اخبار جهان", ""]
        for row in rows:
            lines.append(f"• {row.get('headline') or 'خبر'}")
            if row.get("body"):
                lines.append(str(row["body"])[:500])
            lines.append("")
        await safe_answer(message, "\n".join(lines)[:3500])

    @bot.command("shop")
    async def shop(message):
        parts=(getattr(message,"text","") or "").split(maxsplit=1)
        if len(parts)==1:
            lines=["🛍 فروشگاه (خیالی و بازی)",""]
            for key,label in CATEGORY_FA.items():
                lines.append(f"• {label} — /shop {key}")
            lines.extend(["","برای افزودن کالا: /buy ITEM_CODE QUANTITY","سبد: /cart | تسویه: /checkout | انبار: /inventory"])
            await safe_answer(message, "\n".join(lines))
            return
        category=parts[1].strip().lower()
        if category in LIMITED_CATEGORIES:
            await safe_answer(message, "🔒 قابلیت محدود است. این دسته در نسخه فعلی بازی قابل استفاده نیست.")
            return
        items=await market.list_category(category)
        if items is None:
            await safe_answer(message, "🔒 قابلیت محدود است.")
            return
        if not items:
            await safe_answer(message, "دسته‌بندی پیدا نشد. برای دیدن دسته‌ها /shop را بزن.")
            return
        lines=[f"🛍 {CATEGORY_FA.get(category,category)}",""]
        for item in items:
            lines.append(f"• {item['name_fa']} — کد: {item['item_code']} — قیمت: {item['unit_price']:,}")
            lines.append(f"  {item['description_fa']}")
        await safe_answer(message, "\n".join(lines)[:3500])

    @bot.command("buy")
    async def buy(message):
        pid=await get_pid(message)
        parts=(getattr(message,"text","") or "").split()
        if len(parts)<3:
            await safe_answer(message, "نمونه: /buy bld_power 1")
            return
        try:
            await safe_answer(message, await market.cart_add(pid,parts[1],float(parts[2])))
        except (ValueError,MarketError) as exc:
            await safe_answer(message, f"❌ {exc}")

    @bot.command("cart")
    async def cart(message):
        pid=await get_pid(message)
        body,_,_=await market.cart_view(pid)
        await safe_answer(message, body)

    @bot.command("checkout")
    async def checkout(message):
        pid=await get_pid(message)
        code=await _player_country(db,pid)
        if not code:
            await safe_answer(message, "ابتدا کشور انتخاب کن.")
            return
        try:
            await safe_answer(message, await market.checkout(pid,code))
        except MarketError as exc:
            await safe_answer(message, f"❌ {exc}")

    @bot.command("inventory")
    async def inventory(message):
        pid=await get_pid(message)
        code=await _player_country(db,pid)
        if not code:
            await safe_answer(message, "ابتدا کشور انتخاب کن.")
            return
        await safe_answer(message, await market.inventory_text(code))

    @bot.command("trade")
    async def trade_menu(message):
        pid = await get_pid(message)
        code = await _player_country(db, pid)
        if not code:
            await safe_answer(message, "ابتدا کشور انتخاب کن.")
            return
        offers = await trade.list_for(code)
        if not offers:
            await safe_answer(message, 
                "🤝 بازار تجارت کشورها\n\n"
                "هنوز پیشنهادی برای کشور شما ثبت نشده است.\n"
                "منابع قابل معامله: res_oil، res_gas، res_water، res_power، res_uranium (صلح‌آمیز)، res_minerals\n"
                "ثبت پیشنهاد: تجارت پیشنهاد CODE RESOURCE QUANTITY PRICE"
            )
            return
        lines = ["🤝 پیشنهادهای تجارت", ""]
        for offer in offers[:15]:
            lines.append(
                f"#{offer['id']} | {offer['from_country']} → {offer['to_country']} | "
                f"{offer['resource_code']} × {offer['quantity']} | {offer['total_price']:,.0f} | {offer['status']}"
            )
        lines.append("")
        lines.append("پذیرش: پذیرش تجارت ID | رد: رد تجارت ID")
        await safe_answer(message, "\n".join(lines)[:3500])

    @bot.command("status")
    async def status(message):
        count = await db.fetchval("SELECT COUNT(*) FROM players WHERE is_active=1")
        await safe_answer(message, 
            f"🟢 وضعیت ربات: فعال\n🌐 پیام‌رسان: {settings['platform']}\n"
            f"👥 بازیکنان ثبت‌شده: {count}\n🗄 دیتابیس: متصل"
        )

    @bot.message()
    async def text_router(message):
        text = (getattr(message, "text", None) or "").strip()
        if not text or text.startswith("/"):
            return
        # Full NG UI (bot/ng_ui.py) owns gameplay texts when game is loaded.
        if world.get("game") is not None:
            return
        low = text.lower()
        if low in ("منو", "بازگشت", "⬅️ بازگشت به منو"):
            await menu(message)
        elif low in ("📂 بخش‌های بیشتر",):
            await safe_answer(message, "📂 بخش‌های بیشتر\\n\\nاز گزینه‌های زیر استفاده کن.", reply_markup=more_menu_keyboard())
        elif low in ("🏛 کشور من", "وضعیت کشور", "کشور من"):
            await show_country(message)
        elif low in ("💰 وضعیت اقتصاد", "💰 اقتصاد", "مدیریت کشور", "اقتصاد"):
            await show_economy(message)
        elif low in ("🗺 انتخاب کشور", "انتخاب کشور", "کشورها"):
            await show_countries(message)
        elif low in ("🛒 فروشگاه اقتصادی (بازی)", "🛒 فروشگاه جنگ", "🛒 فروشگاه", "فروشگاه", "فروشگاه ویژه"):
            await shop(message)
        elif low in ("📦 انبار منابع (بازی)", "📦 انبار تجهیزات", "📦 انبار", "انبار", "انبار من"):
            await inventory(message)
        elif low in ("🌐 بازار آزاد", "🛢 نفت و انرژی"):
            await shop(message)
        elif low in ("🚢 تجارت جهانی", "تجارت"):
            await trade_menu(message)
        elif low in ("🤝 روابط خارجی", "🤝 اتحاد نظامی", "🤝 اتحادها", "اتحادها", "اتحاد من"):
            await show_alliances(message)
        elif low in ("🕊 پیمان صلح", "صلح", "دیپلماسی"):
            await peace_menu(message)
        elif low in ("📊 گزارش‌ها", "📜 گزارش", "گزارش کشور", "گزارش اولیه"):
            await report(message)
        elif low in ("🎫 پشتیبانی", "پشتیبانی", "تیکت"):
            await safe_answer(message, "🎫 پشتیبانی\\nثبت درخواست: /ticket SUBJECT | MESSAGE\\nدرخواست‌های من: /mytickets\\nمشاهده: /ticket-view ID\\nپاسخ: /ticket-reply ID TEXT")
        elif low in ("⚙️ تنظیمات", "تنظیمات"):
            await settings_command(message)
        elif low in ("📖 راهنمای بازی", "راهنما"):
            await help_command(message)
        elif low in ("👤 پروفایل", "پروفایل"):
            await profile(message)
        elif low in ("🛡 پنل مدیریت",):
            await admin_panel(message)
        elif low in ("ℹ️ درباره ربات", "ℹ️ درباره بازی"):
            await safe_answer(message, "🌍 World War 3\\nیک بازی داستانی و سرگرمی برای مدیریت کشور، اقتصاد و دیپلماسی. تمام رویدادهای بازی ساختگی‌اند.")
        elif low in ("🏛 کنترل کشور", "✅ عضویت npt", "🚪 خروج npt", "⚔️ بخش نظامی"):
            await safe_answer(message, "⛔ این گزینه در نسخهٔ فعلی به‌دلیل محدودیت قابل اجرا نیست.", reply_markup=country_menu_keyboard())
        elif low in ("🔙 بازگشت",):
            await show_country(message)
        elif low in ("🏠 خانه",):
            await menu(message)
        elif low in ("🏭 کارگاه صنعتی", "🏭 صنعت و کارگاه", "📜 صدور بیانیه", "📜 قوانین و بیانیه‌ها", "🌍 نقشه جهان", "🎁 دعوت دوستان", "بخش محدود بازی"):
            await safe_answer(message, "⛔ این قابلیت در نسخه فعلی به‌دلیل محدودیت قابل اجرا نیست. دکمه آن برای حفظ ساختار منو باقی مانده است.")
        elif low in ("اخبار",):
            await news(message)
        elif low.startswith("کمک مالی "):
            pid = await get_pid(message)
            country = await _player_country(db, pid)
            parts = text.split()
            try:
                await safe_answer(message, await aid.money(pid, country, parts[2], float(parts[3])))
            except (AidError, ValueError, IndexError, TypeError) as exc:
                await safe_answer(message, f"❌ {exc}")
        elif low.startswith("کمک منابع "):
            pid = await get_pid(message)
            country = await _player_country(db, pid)
            parts = text.split()
            try:
                await safe_answer(message, await aid.resource(pid, country, parts[2], parts[3], float(parts[4])))
            except (AidError, ValueError, IndexError, TypeError) as exc:
                await safe_answer(message, f"❌ {exc}")
        elif low in ("پشتیبانی", "تیکت"):
            await safe_answer(message, "🎫 پشتیبانی\nثبت درخواست: /ticket SUBJECT | MESSAGE\nدرخواست‌های من: /mytickets\nمشاهده: /ticket-view ID\nپاسخ: /ticket-reply ID TEXT")
        elif low.startswith("پیشنهاد صلح "):
            pid = await get_pid(message)
            country = await _player_country(db, pid)
            parts = text.split(maxsplit=2)
            try:
                await safe_answer(message, await peace.propose(pid, country, parts[2].split()[0], " ".join(parts[2].split()[1:]) or "پیمان صلح و همکاری"))
            except (PeaceError, IndexError, TypeError) as exc:
                await safe_answer(message, f"❌ {exc}")
        elif low in ("اتحاد من", "اتحاد"):
            await show_my_alliance(message)
        elif low.startswith("اتحاد ایجاد "):
            pid = await get_pid(message)
            country = await _player_country(db, pid)
            try:
                await safe_answer(message, await alliances.create(pid, country, text.split(maxsplit=2)[2]))
            except (AllianceError, IndexError, TypeError) as exc:
                await safe_answer(message, f"❌ {exc}")
        elif low.startswith("پیوستن اتحاد "):
            pid = await get_pid(message)
            country = await _player_country(db, pid)
            try:
                await safe_answer(message, await alliances.join(pid, country, int(text.split()[-1])))
            except (AllianceError, ValueError, TypeError) as exc:
                await safe_answer(message, f"❌ {exc}")
        elif low == "خروج از اتحاد":
            pid = await get_pid(message)
            country = await _player_country(db, pid)
            try:
                await safe_answer(message, await alliances.leave(pid, country))
            except AllianceError as exc:
                await safe_answer(message, f"❌ {exc}")
        elif low.startswith("کشورها صفحه "):
            try:
                await show_countries(message, max(0, int(text.split()[-1]) - 1))
            except ValueError:
                await show_countries(message, 0)
        elif low.startswith("claim "):
            parts = text.split()
            pid = await get_pid(message)
            await safe_answer(message, await _claim(pool, db, pid, parts[1]))
        elif low.startswith("مالیات "):
            pid = await get_pid(message)
            code = await _player_country(db, pid)
            if not code:
                await safe_answer(message, "ابتدا کشور انتخاب کن.")
                return
            try:
                rate = float(text.split(maxsplit=1)[1].replace("%", "")) / (100 if "%" in text else 1)
                await safe_answer(message, await management.set_tax_rate(code, rate, pid))
            except ValueError:
                await safe_answer(message, "نمونه: مالیات 0.15")
        elif low.startswith("مخارج "):
            pid = await get_pid(message)
            code = await _player_country(db, pid)
            if not code:
                await safe_answer(message, "ابتدا کشور انتخاب کن.")
                return
            try:
                rate = float(text.split(maxsplit=1)[1].replace("%", "")) / (100 if "%" in text else 1)
                await safe_answer(message, await management.set_spending_rate(code, rate, pid))
            except ValueError:
                await safe_answer(message, "نمونه: مخارج 0.12")
        elif low.startswith("سرمایه‌گذاری "):
            pid = await get_pid(message)
            code = await _player_country(db, pid)
            if not code:
                await safe_answer(message, "ابتدا کشور انتخاب کن.")
                return
            parts = text.split()
            if len(parts) < 3:
                await safe_answer(message, "نمونه: سرمایه‌گذاری industry 1000")
                return
            try:
                await safe_answer(message, await management.invest(code, parts[1], float(parts[2]), pid))
            except ValueError:
                await safe_answer(message, "مبلغ سرمایه‌گذاری نامعتبر است.")
        elif low.startswith("انتصاب "):
            pid = await get_pid(message)
            code = await _player_country(db, pid)
            if not code:
                await safe_answer(message, "ابتدا کشور انتخاب کن.")
                return
            parts = text.split(maxsplit=2)
            if len(parts) < 3:
                await safe_answer(message, "نمونه: انتصاب finance علی رضایی")
                return
            await safe_answer(message, await management.appoint_minister(code, parts[1], parts[2], pid))
        elif low.startswith("برکناری "):
            pid = await get_pid(message)
            code = await _player_country(db, pid)
            if not code:
                await safe_answer(message, "ابتدا کشور انتخاب کن.")
                return
            parts = text.split(maxsplit=1)
            await safe_answer(message, await management.dismiss_minister(code, parts[1], pid))
        elif low in ("فروشگاه","فروشگاه ویژه"):
            await shop(message)
        elif low == "سبد":
            await cart(message)
        elif low in ("تسویه حساب","تسویه"):
            await checkout(message)
        elif low in ("انبار","انبار من"):
            await inventory(message)
        elif low.startswith("خرید "):
            parts=text.split()
            if len(parts)>=3:
                pid=await get_pid(message)
                try:
                    await safe_answer(message, await market.cart_add(pid,parts[1],float(parts[2])))
                except (ValueError,MarketError) as exc:
                    await safe_answer(message, f"❌ {exc}")
            else:
                await safe_answer(message, "نمونه: خرید bld_power 1")
        elif low.startswith("تجارت پیشنهاد "):
            pid = await get_pid(message)
            own = await _player_country(db, pid)
            parts = text.split()
            if not own:
                await safe_answer(message, "ابتدا کشور انتخاب کن.")
                return
            if len(parts) != 6:
                await safe_answer(message, "نمونه: تجارت پیشنهاد DE res_oil 100 5000")
                return
            try:
                result = await trade.create_offer(own, parts[2].upper(), parts[3], float(parts[4]), float(parts[5]), pid)
                await safe_answer(message, result)
            except (ValueError, TradeError) as exc:
                await safe_answer(message, f"❌ {exc}")
        elif low.startswith("پذیرش تجارت "):
            pid = await get_pid(message)
            own = await _player_country(db, pid)
            if not own:
                await safe_answer(message, "ابتدا کشور انتخاب کن.")
                return
            try:
                offer_id = int(text.split()[-1])
                await safe_answer(message, await trade.accept(offer_id, own, pid))
            except (ValueError, TradeError, TypeError) as exc:
                await safe_answer(message, f"❌ {exc}")
        elif low.startswith("رد تجارت "):
            pid = await get_pid(message)
            own = await _player_country(db, pid)
            if not own:
                await safe_answer(message, "ابتدا کشور انتخاب کن.")
                return
            try:
                offer_id = int(text.split()[-1])
                await safe_answer(message, await trade.reject(offer_id, own))
            except (ValueError, TradeError, TypeError) as exc:
                await safe_answer(message, f"❌ {exc}")
        elif low in ("تیک اقتصادی", "بودجه"):
            pid = await get_pid(message)
            code = await _player_country(db, pid)
            if not code:
                await safe_answer(message, "ابتدا کشور انتخاب کن.")
                return
            result = await management.apply_budget_tick(code)
            produced = await market.produce_buildings(code)
            await safe_answer(message, 
                f"✅ دوره بودجه اجرا شد\nدرآمد: {result['income']:,.0f}\n"
                f"هزینه: {result['expense']:,.0f}\nخزانه: {result['treasury']:,.0f}\n"
                f"تولید زیرساخت‌ها: {produced} مورد"
            )
