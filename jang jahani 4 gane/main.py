"""WORLD WAR — four-platform Peyk entrypoint."""
from __future__ import annotations

import asyncio
import logging
import os
import sys

import asyncpg
from peyk import Bot

from runtime_config import load_runtime_configs
from world_runtime import bootstrap_world, register_world_handlers
from bot.rubika import install_rubika_transport, install_rubika_skip_pending

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO").upper(),
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    stream=sys.stdout,
)
log = logging.getLogger("worldwar")


async def async_main():
    settings_by_platform = load_runtime_configs()
    first = next(iter(settings_by_platform.values()))
    pool = await asyncpg.create_pool(
        dsn=first["database_url"],
        min_size=1,
        max_size=int(os.getenv("DATABASE_POOL_MAX_SIZE", "8")),
        command_timeout=30,
    )
    bots = []
    try:
        world = await bootstrap_world(pool)
        world["ticker"].start()
        for platform, settings in settings_by_platform.items():
            bot = Bot(settings["token"], platform=platform)
            if platform == "rubika":
                if not install_rubika_transport(bot):
                    log.error("Rubika transport unavailable; continuing without changing other platforms.")
                if not install_rubika_skip_pending(bot):
                    log.error("Rubika startup queue skip unavailable; stale updates may be delivered.")
            register_world_handlers(bot, pool, world, settings)
            bots.append((platform, bot))
            log.info("WORLD WAR bot configured | platform=%s", platform)
        if len(bots) != 4:
            raise RuntimeError("WORLD WAR requires all four platform tokens.")
        await asyncio.gather(*(bot.run_async() for _, bot in bots))
    finally:
        if "world" in locals():
            try:
                await world["ticker"].stop()
            except Exception:
                log.exception("world ticker shutdown failed")
        await pool.close()


def main():
    try:
        asyncio.run(async_main())
    except KeyboardInterrupt:
        log.info("Shutdown requested.")


if __name__ == "__main__":
    main()
