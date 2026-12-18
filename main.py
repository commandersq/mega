"""WORLD WAR — Peyk multi-platform runtime entrypoint."""
from __future__ import annotations

import asyncio
import logging
import os
import sys
from datetime import timezone

import asyncpg
from peyk import Bot

from runtime_config import load_runtime_configs

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO").upper(),
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    stream=sys.stdout,
)
log = logging.getLogger("worldwar")

SCHEMA = """
CREATE TABLE IF NOT EXISTS ww_runtime_players (
    platform TEXT NOT NULL,
    player_id TEXT NOT NULL,
    username TEXT,
    display_name TEXT,
    first_seen_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    last_seen_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    starts_count BIGINT NOT NULL DEFAULT 0,
    PRIMARY KEY (platform, player_id)
);
"""

def _user_data(message):
    user = getattr(message, "from_user", None)
    sender_id = getattr(message, "sender_id", None)
    if sender_id is None and user is not None:
        sender_id = getattr(user, "id", None)
    if sender_id is None:
        raise ValueError("Peyk message has no sender id")
    username = getattr(user, "username", None) if user is not None else None
    first = getattr(user, "first_name", "") if user is not None else ""
    last = getattr(user, "last_name", "") if user is not None else ""
    display = " ".join(part for part in (first, last) if part).strip() or None
    return str(sender_id), username, display

async def _touch_player(pool, platform, message, *, count_start=False):
    player_id, username, display = _user_data(message)
    await pool.execute(
        """
        INSERT INTO ww_runtime_players
            (platform, player_id, username, display_name, starts_count)
        VALUES ($1, $2, $3, $4, $5)
        ON CONFLICT (platform, player_id) DO UPDATE SET
            username = EXCLUDED.username,
            display_name = EXCLUDED.display_name,
            last_seen_at = NOW(),
            starts_count = ww_runtime_players.starts_count + EXCLUDED.starts_count
        """,
        platform, player_id, username, display, 1 if count_start else 0,
    )
    return player_id

def register_handlers(bot, pool, settings):
    @bot.command("start")
    async def start(message):
        try:
            player_id = await _touch_player(pool, settings["platform"], message, count_start=True)
            total = await pool.fetchval(
                "SELECT COUNT(*) FROM ww_runtime_players WHERE platform=$1",
                settings["platform"],
            )
            await message.answer(
                f"🌍 به {settings['bot_name']} خوش آمدی!\n\n"
                "جهان بازی آماده است. این نسخهٔ اجرایی اولیه است و ثبت بازیکن در پایگاه‌داده انجام شد.\n\n"
                f"🆔 شناسه بازیکن: {player_id}\n"
                f"👥 بازیکنان ثبت‌شده در این پیام‌رسان: {total}\n\n"
                "برای دیدن فرمان‌ها: /help"
            )
        except Exception:
            log.exception("start handler failed | platform=%s", settings["platform"])
            await message.answer("❌ فعلاً در ثبت اطلاعات مشکلی پیش آمد. کمی بعد دوباره /start را بزن.")

    @bot.command("help")
    async def help_command(message):
        await message.answer(
            "📖 راهنمای WORLD WAR\n\n"
            "/start — ورود و ثبت بازیکن\n"
            "/menu — نمایش منوی اصلی\n"
            "/profile — اطلاعات حساب بازی\n"
            "/status — وضعیت سرور و آمار\n"
            "/help — همین راهنما"
        )

    @bot.command("menu")
    async def menu(message):
        await _touch_player(pool, settings["platform"], message)
        await message.answer(
            "🎮 منوی اصلی WORLD WAR\n\n"
            "🏛 کشور من — /profile\n"
            "🌍 جهان بازی — /status\n"
            "📖 راهنما — /help\n\n"
            "بخش‌های بازی در مرحله‌های بعدی به همین هسته متصل می‌شوند."
        )

    @bot.command("profile")
    async def profile(message):
        try:
            player_id = await _touch_player(pool, settings["platform"], message)
            row = await pool.fetchrow(
                """
                SELECT username, display_name, first_seen_at, last_seen_at, starts_count
                FROM ww_runtime_players WHERE platform=$1 AND player_id=$2
                """,
                settings["platform"], player_id,
            )
            name = row["display_name"] or (f"@{row['username']}" if row["username"] else "بازیکن")
            joined = row["first_seen_at"].astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
            await message.answer(
                f"👤 پروفایل بازیکن\n\nنام: {name}\nشناسه: {player_id}\n"
                f"تاریخ عضویت: {joined}\nتعداد ورود با /start: {row['starts_count']}"
            )
        except Exception:
            log.exception("profile handler failed | platform=%s", settings["platform"])
            await message.answer("❌ دریافت پروفایل انجام نشد.")

    @bot.command("status")
    async def status(message):
        try:
            total = await pool.fetchval(
                "SELECT COUNT(*) FROM ww_runtime_players WHERE platform=$1",
                settings["platform"],
            )
            db_time = await pool.fetchval("SELECT NOW()")
            await message.answer(
                "🟢 وضعیت ربات: فعال\n"
                f"🌐 پیام‌رسان: {settings['platform']}\n"
                f"👥 بازیکنان ثبت‌شده: {total}\n"
                "🗄 دیتابیس: متصل\n"
                f"🕒 زمان دیتابیس: {db_time:%Y-%m-%d %H:%M:%S UTC}"
            )
        except Exception:
            log.exception("status handler failed | platform=%s", settings["platform"])
            await message.answer("🟠 ربات فعال است، اما بررسی دیتابیس با خطا روبه‌رو شد.")

    @bot.message()
    async def menu_text(message):
        text = (getattr(message, "text", None) or "").strip()
        if not text or text.startswith("/"):
            return
        shortcuts = {
            "منو": "menu",
            "راهنما": "help",
            "پروفایل": "profile",
            "وضعیت": "status",
            "شروع": "start",
        }
        command = shortcuts.get(text.lower())
        if command == "menu":
            await menu(message)
        elif command == "help":
            await help_command(message)
        elif command == "profile":
            await profile(message)
        elif command == "status":
            await status(message)
        elif command == "start":
            await start(message)

async def async_main():
    settings_by_platform = load_runtime_configs()
    first = next(iter(settings_by_platform.values()))
    pool = await asyncpg.create_pool(
        dsn=first["database_url"],
        min_size=1,
        max_size=int(os.getenv("DATABASE_POOL_MAX_SIZE", "5")),
        command_timeout=30,
    )
    bots = []
    try:
        async with pool.acquire() as connection:
            await connection.execute(SCHEMA)
            await connection.fetchval("SELECT 1")

        for platform, settings in settings_by_platform.items():
            bot = Bot(settings["token"], platform=platform)
            register_handlers(bot, pool, settings)
            bots.append((platform, bot))
            log.info("WORLD WAR bot configured | platform=%s", platform)

        if len(bots) != 4:
            raise RuntimeError("WORLD WAR requires all four platform tokens.")

        await asyncio.gather(*(bot.run_async() for _, bot in bots))
    finally:
        await pool.close()

def main():
    try:
        asyncio.run(async_main())
    except KeyboardInterrupt:
        log.info("Shutdown requested.")

if __name__ == "__main__":
    main()
