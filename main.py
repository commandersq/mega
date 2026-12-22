"""MEGA BOT entry point."""
import asyncio
import logging

from config import BOT_TOKEN, DATABASE_URL, OWNER_ID, BOT_VERSION, POLL_TIMEOUT, LOG_LEVEL
from mega_bot.app import MegaBot


async def main() -> None:
    logging.basicConfig(
        level=getattr(logging, LOG_LEVEL.upper(), logging.INFO),
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )
    if not BOT_TOKEN:
        raise RuntimeError("BOT_TOKEN is not configured")
    bot = MegaBot(
        token=BOT_TOKEN,
        database_url=DATABASE_URL,
        owner_id=OWNER_ID,
        version=BOT_VERSION,
        poll_timeout=POLL_TIMEOUT,
    )
    await bot.run()


if __name__ == "__main__":
    asyncio.run(main())
