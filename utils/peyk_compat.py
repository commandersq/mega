"""Runtime compatibility helpers for platform-specific Peyk behavior."""

import logging

logger = logging.getLogger(__name__)


def install_polling_compat():
    """Install a narrowly-scoped Splus polling preparation fallback.

    Peyk's generic polling preparation probes getWebhookInfo. That method is
    not part of the confirmed Splus Bot API surface. Splus does expose
    deleteWebhook and getUpdates, so try webhook cleanup directly. A cleanup
    failure is logged but must not prevent the poller from attempting
    getUpdates; the polling transport will report/retry any real API failure.
    """
    from peyk.dispatcher import polling

    current = polling.prepare_polling
    if getattr(current, "_dkgap_compat", False):
        return

    async def prepare_polling(bot, *, skip_updates):
        if bot.platform == "splus":
            try:
                result = await bot.client.delete_webhook(
                    drop_pending_updates=skip_updates
                )
                logger.info(
                    "splus webhook cleanup completed (result=%s, skip_updates=%s)",
                    result,
                    skip_updates,
                )
            except Exception:
                logger.warning(
                    "splus webhook cleanup failed; continuing to getUpdates polling",
                    exc_info=True,
                )
            return

        await current(bot, skip_updates=skip_updates)

    prepare_polling._dkgap_compat = True
    polling.prepare_polling = prepare_polling
