"""Rubika-only outbound transport protection.

Peyk remains responsible for Rubika updates and payload serialization. This
module serializes outbound sendMessage calls and applies a long, adaptive
cooldown when Rubika reports TOO_REQUESTS. It is installed only on Rubika.
"""
from __future__ import annotations

import asyncio
import logging
import time
from typing import Any, Callable

log = logging.getLogger(__name__)

RATE_LIMIT_STATUSES = {"TOO_REQUESTS", "TOO_MANY_REQUESTS", "429"}


def api_status(exc: BaseException) -> str:
    """Extract Rubika's real status, including Peyk's raw response envelope."""
    raw: Any = getattr(exc, "raw", None)
    if isinstance(raw, dict):
        value = raw.get("status") or raw.get("code") or raw.get("error")
        if value:
            return str(value).upper()
    for attr in ("status", "error_code", "code"):
        value = getattr(exc, attr, None)
        if value:
            return str(value).upper()
    return ""


def is_rate_limited(exc: BaseException) -> bool:
    return api_status(exc) in RATE_LIMIT_STATUSES


def install_rubika_transport(bot: Any, *, min_interval: float = 5.0) -> bool:
    """Wrap only this Rubika bot's send_message with a serialized adaptive queue."""
    original: Callable[..., Any] | None = getattr(bot, "send_message", None)
    if not callable(original):
        log.error("Rubika transport not installed: send_message is unavailable")
        return False

    if getattr(bot, "_ww_rubika_transport_installed", False):
        return True

    lock = asyncio.Lock()
    next_send_at = 0.0
    cooldown_until = 0.0

    async def limited_send_message(*args: Any, **kwargs: Any):
        nonlocal next_send_at, cooldown_until
        async with lock:
            now = time.monotonic()
            wait_for = max(next_send_at, cooldown_until) - now
            if wait_for > 0:
                log.info("Rubika outbound queue waiting %.1fs", wait_for)
                await asyncio.sleep(wait_for)

            for attempt in range(3):
                try:
                    result = await original(*args, **kwargs)
                    next_send_at = time.monotonic() + min_interval
                    cooldown_until = 0.0
                    return result
                except Exception as exc:
                    status = api_status(exc)
                    if status not in RATE_LIMIT_STATUSES:
                        next_send_at = time.monotonic() + min_interval
                        raise

                    # Rubika's TOO_REQUESTS response is authoritative even when
                    # Peyk labels the exception itself as UNKNOWN.
                    delay = (15.0, 30.0, 60.0)[attempt]
                    now = time.monotonic()
                    cooldown_until = now + delay
                    next_send_at = cooldown_until
                    log.warning(
                        "Rubika TOO_REQUESTS: cooling down %.1fs (retry %s/3)",
                        delay,
                        attempt + 1,
                    )
                    if attempt >= 2:
                        log.error("Rubika send abandoned after repeated rate limits; queue remains paused.")
                        raise
                    await asyncio.sleep(delay)

    try:
        setattr(bot, "send_message", limited_send_message)
        setattr(bot, "_ww_rubika_transport_installed", True)
    except Exception:
        log.exception("Rubika transport installation failed")
        return False

    log.info("Rubika-only adaptive outbound queue installed (min_interval=%.1fs)", min_interval)
    return True

def install_rubika_skip_pending(bot: Any, *, page_size: int = 100, max_pages: int = 1000) -> bool:
    """Drop all Rubika updates queued before this process starts.

    Rubika uses an opaque next_offset_id cursor. Drain pages during the first
    poll request, then return an empty batch with the newest cursor so the
    dispatcher starts from live updates only.
    """
    client = getattr(bot, "client", None)
    original = getattr(client, "get_updates", None)
    if not callable(original):
        log.error("Rubika startup queue skip unavailable: client.get_updates missing")
        return False
    if getattr(client, "_ww_rubika_skip_pending_installed", False):
        return True

    startup_pending = True

    async def get_updates_live_only(*, offset_id=None, limit=None):
        nonlocal startup_pending
        if startup_pending and offset_id is None:
            cursor = None
            dropped = 0
            for _ in range(max_pages):
                updates, next_cursor = await original(
                    offset_id=cursor,
                    limit=page_size,
                )
                dropped += len(updates or [])
                if not updates:
                    if next_cursor:
                        cursor = next_cursor
                    break
                if not next_cursor or next_cursor == cursor:
                    log.warning(
                        "Rubika startup queue drain stopped: cursor did not advance; dropped=%s",
                        dropped,
                    )
                    break
                cursor = next_cursor
            else:
                log.warning(
                    "Rubika startup queue drain reached page cap=%s; dropped=%s",
                    max_pages,
                    dropped,
                )
            startup_pending = False
            log.info(
                "Rubika startup queue cleared; ignored %s offline update(s)",
                dropped,
            )
            return [], cursor
        return await original(offset_id=offset_id, limit=limit)

    try:
        setattr(client, "get_updates", get_updates_live_only)
        setattr(client, "_ww_rubika_skip_pending_installed", True)
    except Exception:
        log.exception("Rubika startup queue skip installation failed")
        return False
    log.info("Rubika startup pending-update drain installed")
    return True

