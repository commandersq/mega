"""Rubika-only outbound transport protection.

Peyk remains responsible for Rubika updates and payload serialization. This
module serializes outbound sendMessage calls and handles Rubika rate limits.
It is installed only on the Rubika bot instance.
"""
from __future__ import annotations

import asyncio
import logging
import time
from typing import Any, Callable

log = logging.getLogger(__name__)


def _api_status(exc: BaseException) -> str:
    """Extract the raw Rubika status without depending on Peyk internals."""
    raw: Any = getattr(exc, "raw", None)
    if isinstance(raw, dict):
        return str(raw.get("status") or raw.get("code") or "").upper()
    for attr in ("status", "error_code", "code"):
        value = getattr(exc, attr, None)
        if value:
            return str(value).upper()
    return ""


def install_rubika_transport(bot: Any, *, min_interval: float = 1.25) -> bool:
    """Wrap only this Rubika bot's send_message with a serialized rate limiter."""
    original: Callable[..., Any] | None = getattr(bot, "send_message", None)
    if not callable(original):
        log.error("Rubika transport not installed: send_message is unavailable")
        return False

    if getattr(bot, "_ww_rubika_transport_installed", False):
        return True

    lock = asyncio.Lock()
    next_send_at = 0.0

    async def limited_send_message(*args: Any, **kwargs: Any):
        nonlocal next_send_at
        async with lock:
            now = time.monotonic()
            wait_for = next_send_at - now
            if wait_for > 0:
                await asyncio.sleep(wait_for)

            for attempt in range(3):
                try:
                    result = await original(*args, **kwargs)
                    next_send_at = time.monotonic() + min_interval
                    return result
                except Exception as exc:
                    next_send_at = time.monotonic() + min_interval
                    status = _api_status(exc)
                    if status not in {"TOO_REQUESTS", "TOO_MANY_REQUESTS", "429"} or attempt >= 2:
                        raise

                    # A rate-limit response is a rejected request, so retrying
                    # after a pause does not duplicate a successfully sent message.
                    delay = 2.0 * (2 ** attempt)
                    log.warning(
                        "Rubika rate limit received; retrying send after %.1fs (attempt %s/3)",
                        delay,
                        attempt + 1,
                    )
                    await asyncio.sleep(delay)
                    next_send_at = time.monotonic() + min_interval

    try:
        setattr(bot, "send_message", limited_send_message)
        setattr(bot, "_ww_rubika_transport_installed", True)
    except Exception:
        log.exception("Rubika transport installation failed")
        return False

    log.info("Rubika-only outbound transport installed (min_interval=%.2fs)", min_interval)
    return True
