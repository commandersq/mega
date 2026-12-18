import asyncio
import logging
import time

from utils.bot_factory import create_bot

from config import (
    DATABASE_URL,
    ENCRYPTION_KEY,
    LOG_LEVEL,
    get_enabled_main_bots,
    validate_config,
)
from database import Database
from utils.security import TokenCipher
from core.manager import BotManager
from handlers.main import register_main_handlers
from utils.platform_support import is_platform_supported, unsupported_platform_message


async def _close_bot(bot, platform, logger):
    if bot is None:
        return
    try:
        await bot.close()
    except Exception:
        logger.exception("Could not close bot client on platform=%s", platform)


async def _run_main_bot(token, platform, manager, logger):
    """Run one mother bot with bounded restart backoff.

    A failed polling preparation or a transient API failure must not silently
    leave the platform online in the menu but offline in reality. A fresh Bot
    instance is created for every attempt because a closed Peyk client cannot
    safely be reused.
    """
    delay = 2.0

    while True:
        bot = None
        cycle_started = time.monotonic()
        try:
            bot = create_bot(token, platform)
            me = await asyncio.wait_for(bot.me(), timeout=25)
            register_main_handlers(bot, manager, platform)
            manager.main_bots[platform] = bot
            try:
                delivered_warnings = await manager.flush_pending_bot_warnings(platform)
                if delivered_warnings:
                    logger.info(
                        "Delivered %s queued moderation warning(s) on platform=%s",
                        delivered_warnings, platform
                    )
            except Exception:
                logger.exception("Could not flush queued moderation warnings for platform=%s", platform)

            logger.info(
                "Starting mother-bot polling: platform=%s username=@%s",
                platform,
                me.username or me.first_name or me.id,
            )
            await bot.run_async(close_bots=False)
            logger.warning(
                "Mother-bot polling ended; it will be restarted: platform=%s",
                platform,
            )
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception(
                "Mother-bot polling failed: platform=%s; retrying in %.1f seconds",
                platform,
                delay,
            )
        finally:
            if manager.main_bots.get(platform) is bot:
                manager.main_bots.pop(platform, None)
            await _close_bot(bot, platform, logger)

        if time.monotonic() - cycle_started >= 60:
            delay = 2.0
        await asyncio.sleep(delay)
        delay = min(delay * 2, 60.0)


async def main():
    validate_config()

    logging.basicConfig(
        level=getattr(logging, LOG_LEVEL, logging.INFO),
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )
    logger = logging.getLogger("dkgap")

    db = Database(DATABASE_URL)
    await db.initialize()

    manager = BotManager(db, TokenCipher(ENCRYPTION_KEY))
    main_bots = []
    tasks = []

    try:
        enabled_configs = get_enabled_main_bots()

        # Verify each token independently. One platform's failure must not
        # prevent the other configured platforms from starting.
        for platform, token, label in enabled_configs:
            if not is_platform_supported(platform):
                logger.error(
                    "Skipping main bot for %s: %s",
                    label,
                    unsupported_platform_message(platform),
                )
                continue

            candidate = None
            try:
                candidate = create_bot(token, platform)
                me = await asyncio.wait_for(candidate.me(), timeout=25)
                main_bots.append((platform, token, label, me))
                logger.info(
                    "Main bot connected: platform=%s username=@%s",
                    platform,
                    me.username or me.first_name or me.id,
                )
            except Exception:
                logger.exception(
                    "Could not connect main bot for %s; other platforms will continue.",
                    label,
                )
            finally:
                await _close_bot(candidate, platform, logger)

        if not main_bots:
            raise RuntimeError(
                "هیچ ربات مادری متصل نشد. توکن‌ها، سوییچ‌ها و پلتفرم‌های پشتیبانی‌شده را بررسی کنید."
            )

        await manager.restore_active()

        logger.info(
            "Dkgap started with %s main platform(s).",
            len(main_bots),
        )

        tasks = [
            asyncio.create_task(
                _run_main_bot(token, platform, manager, logger),
                name=f"dkgap-main-{platform}",
            )
            for platform, token, _, _ in main_bots
        ]
        await asyncio.gather(*tasks)

    finally:
        for task in tasks:
            if not task.done():
                task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        await manager.stop_all()
        await db.close()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\nDkgap stopped.")
