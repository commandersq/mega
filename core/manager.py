import asyncio
import logging
import time

from utils.bot_factory import create_bot
from config import MAX_BOTS_PER_USER, MAX_ACTIVE_BOTS_PER_USER, PLATFORM_LABELS
from database import BotRecord
from sqlalchemy import select
from utils.platform_support import is_platform_supported, unsupported_platform_message

logger = logging.getLogger(__name__)


class BotManager:
    def __init__(self, db, cipher):
        self.db = db
        self.cipher = cipher
        self.running = {}
        self.main_bots = {}
        self.user_states = {}
        self._start_locks = {}
        self._registration_locks = {}
        self._recent_updates = {}

    def set_state(self, bot_key, user_id, state):
        self.user_states[(str(bot_key), str(user_id))] = state

    def get_state(self, bot_key, user_id):
        return self.user_states.get((str(bot_key), str(user_id)))

    def clear_state(self, bot_key, user_id):
        self.user_states.pop((str(bot_key), str(user_id)), None)

    def claim_message(self, bot_key, message, ttl=90):
        """Ignore duplicate deliveries of the same platform message/update."""
        message_id = getattr(message, "message_id", None)
        if message_id is None:
            message_id = getattr(message, "id", None)
        if message_id is None:
            return True

        sender = getattr(message, "from_user", None)
        sender_id = getattr(sender, "id", "") if sender else ""
        chat_id = getattr(message, "chat_id", None) or sender_id
        key = (str(bot_key), str(chat_id), str(message_id))
        now = time.monotonic()
        previous = self._recent_updates.get(key)
        if previous is not None and now - previous < ttl:
            logger.debug("Duplicate update ignored: bot=%s message=%s", bot_key, message_id)
            return False

        self._recent_updates[key] = now
        if len(self._recent_updates) > 5000:
            cutoff = now - ttl
            self._recent_updates = {
                item: seen for item, seen in self._recent_updates.items()
                if seen >= cutoff
            }
        return True

    async def validate_token(self, token, platform):
        token = token.strip()
        if platform not in PLATFORM_LABELS:
            return None, None, "پلتفرم انتخاب‌شده پشتیبانی نمی‌شود."
        if not is_platform_supported(platform):
            return None, None, unsupported_platform_message(platform)
        if len(token) < 15:
            return None, None, "توکن معتبر به نظر نمی‌رسد."

        candidate = None
        try:
            candidate = create_bot(token, platform)
            me = await asyncio.wait_for(candidate.me(), timeout=25)
            return candidate, me, "OK"
        except Exception as exc:
            logger.warning(
                "Token validation failed for platform=%s (%s)",
                platform,
                type(exc).__name__,
            )
            if candidate is not None:
                try:
                    await candidate.close()
                except Exception:
                    logger.debug("Could not close validation client", exc_info=True)
            label = PLATFORM_LABELS.get(platform, platform)
            return None, None, (
                f"توکن ربات {label} تأیید نشد یا API آن در دسترس نیست؛ "
                "توکن و پلتفرم را بررسی کنید."
            )

    async def register(self, owner_id, token, platform):
        lock_key = (str(owner_id), str(platform))
        lock = self._registration_locks.setdefault(lock_key, asyncio.Lock())
        async with lock:
            current = await self.db.list_bots(owner_id, platform=platform)
            if len(current) >= MAX_BOTS_PER_USER:
                return False, "⛔ اسلات‌های شما در این پلتفرم پر است.", None

            candidate, me, error = await self.validate_token(token, platform)
            if candidate is None:
                return False, error, None

            try:
                ok, msg, bot_id = await self.db.add_bot(
                    owner_id,
                    me,
                    self.cipher.encrypt(token.strip()),
                    self.cipher.fingerprint(token.strip()),
                    MAX_BOTS_PER_USER,
                    platform=platform,
                    active_limit=MAX_ACTIVE_BOTS_PER_USER,
                )
            finally:
                try:
                    await candidate.close()
                except Exception:
                    logger.debug("Could not close token validation client", exc_info=True)

            if not ok:
                return False, msg, None

            record = await self.db.get_bot(bot_id)
            if record and record.is_active:
                try:
                    await self.start_record(record)
                except Exception:
                    logger.exception("Could not start newly registered bot id=%s", bot_id)
                    await self.db.set_active(bot_id, owner_id, False)
                    return False, (
                        "توکن تأیید و ذخیره شد، اما اجرای ربات ناموفق بود. "
                        "از بخش «ربات‌های من» وضعیت را بررسی و دوباره راه‌اندازی کن."
                    ), bot_id

            label = PLATFORM_LABELS.get(platform, platform)
            return True, f"✅ ربات {label} @{me.username or me.first_name} ثبت شد. {msg}", bot_id

    async def get_owned_record(self, bot_id, owner_id):
        record = await self.db.get_bot(int(bot_id))
        if not record or str(record.owner_id) != str(owner_id):
            return None
        return record

    async def start_record(self, record):
        record = await self.db.get_bot(record.id)
        if record is None:
            raise RuntimeError("ربات در دیتابیس پیدا نشد.")
        if getattr(record, "is_admin_banned", False):
            raise RuntimeError("این ربات توسط مدیریت ربات‌ساز مسدود شده است.")
        lock = self._start_locks.setdefault(record.id, asyncio.Lock())
        async with lock:
            current = self.running.get(record.id)
            if current and not current[1].done():
                return True

            token = self.cipher.decrypt(record.encrypted_token)
            platform = getattr(record, "platform", "bale") or "bale"
            if not is_platform_supported(platform):
                raise RuntimeError(unsupported_platform_message(platform))

            bot = create_bot(token, platform)

            task = asyncio.create_task(
                self._run_managed_bot(bot, record),
                name=f"managed-bot-{platform}-{record.id}",
            )
            self.running[record.id] = (bot, task)
            task.add_done_callback(
                lambda done, bid=record.id, owner=record.owner_id:
                    self._task_done(bid, owner, done)
            )
            logger.info("Started managed bot id=%s platform=%s", record.id, platform)
            return True

    async def _run_managed_bot(self, bot, record):
        """Keep an active child bot alive across transient polling failures."""
        platform = getattr(record, "platform", "bale") or "bale"
        token = self.cipher.decrypt(record.encrypted_token)
        current_bot = bot
        delay = 2.0

        while True:
            cycle_started = time.monotonic()
            try:
                from handlers.child import register_child_handlers

                register_child_handlers(
                    current_bot,
                    record.id,
                    str(record.owner_id),
                    self,
                    platform=platform,
                )
                logger.info(
                    "Starting managed bot polling: id=%s platform=%s",
                    record.id,
                    platform,
                )
                await current_bot.run_async(close_bots=False)
                logger.warning(
                    "Managed bot polling ended; restarting: id=%s platform=%s",
                    record.id,
                    platform,
                )
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception(
                    "Managed bot polling failed: id=%s platform=%s; retrying in %.1f seconds",
                    record.id,
                    platform,
                    delay,
                )
            finally:
                try:
                    await current_bot.close()
                except Exception:
                    logger.debug(
                        "Could not close managed bot id=%s",
                        record.id,
                        exc_info=True,
                    )

            if time.monotonic() - cycle_started >= 60:
                delay = 2.0
            await asyncio.sleep(delay)
            delay = min(delay * 2, 60.0)

            current_bot = create_bot(token, platform)
            self.running[record.id] = (
                current_bot,
                asyncio.current_task(),
            )

    def _task_done(self, bot_id, owner_id, task):
        current = self.running.get(bot_id)
        if current and current[1] is task:
            self.running.pop(bot_id, None)

        if task.cancelled():
            return

        try:
            error = task.exception()
        except asyncio.CancelledError:
            error = None
        if error:
            logger.error("Managed bot %s stopped with an error: %r", bot_id, error)
        else:
            logger.warning("Managed bot %s polling ended unexpectedly", bot_id)

        try:
            asyncio.get_running_loop().create_task(
                self.db.set_active(bot_id, owner_id, False)
            )
        except RuntimeError:
            logger.debug("Event loop closed before bot status could be updated")

    async def stop(self, bot_id):
        item = self.running.pop(int(bot_id), None)
        if not item:
            return False
        _, task = item
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
        except Exception:
            logger.debug("Managed bot stopped after an exception", exc_info=True)
        return True

    async def pause(self, bot_id, owner_id):
        record = await self.get_owned_record(bot_id, owner_id)
        if not record:
            return False, "ربات موردنظر پیدا نشد یا متعلق به شما نیست."
        await self.db.set_active(record.id, owner_id, False)
        await self.stop(record.id)
        return True, "⏸ ربات با موفقیت متوقف شد."

    async def resume(self, bot_id, owner_id):
        record = await self.get_owned_record(bot_id, owner_id)
        if not record:
            return False, "ربات موردنظر پیدا نشد یا متعلق به شما نیست."
        if getattr(record, "is_admin_banned", False):
            return False, "⛔ این ربات توسط مدیریت ربات‌ساز مسدود شده و قابل راه‌اندازی نیست."
        try:
            _, active_count = await self.db.bot_counts(owner_id, record.platform)
            if not record.is_active and active_count >= MAX_ACTIVE_BOTS_PER_USER:
                return False, f"⛔ فقط {MAX_ACTIVE_BOTS_PER_USER} ربات می‌تواند هم‌زمان فعال باشد. ابتدا یکی را متوقف کن."
            await self.db.set_active(record.id, owner_id, True)
            await self.start_record(record)
            return True, "▶️ ربات با موفقیت راه‌اندازی شد."
        except Exception:
            logger.exception("Could not resume managed bot id=%s", bot_id)
            await self.db.set_active(record.id, owner_id, False)
            return False, "اجرای ربات ناموفق بود. توکن و وضعیت سرویس پلتفرم را بررسی کن."

    async def restart(self, bot_id, owner_id):
        record = await self.get_owned_record(bot_id, owner_id)
        if not record:
            return False, "ربات موردنظر پیدا نشد یا متعلق به شما نیست."
        if getattr(record, "is_admin_banned", False):
            return False, "⛔ این ربات توسط مدیریت ربات‌ساز مسدود شده و قابل راه‌اندازی نیست."
        _, active_count = await self.db.bot_counts(owner_id, record.platform)
        if not record.is_active and active_count >= MAX_ACTIVE_BOTS_PER_USER:
            return False, f"⛔ فقط {MAX_ACTIVE_BOTS_PER_USER} ربات می‌تواند هم‌زمان فعال باشد. ابتدا یکی را متوقف کن."
        await self.stop(record.id)
        try:
            await self.db.set_active(record.id, owner_id, True)
            await self.start_record(record)
            return True, "🔄 ربات با موفقیت راه‌اندازی مجدد شد."
        except Exception:
            logger.exception("Could not restart managed bot id=%s", bot_id)
            await self.db.set_active(record.id, owner_id, False)
            return False, "راه‌اندازی مجدد ناموفق بود. توکن و وضعیت سرویس پلتفرم را بررسی کن."

    async def moderate_bot(self, bot_id, banned=True):
        record = await self.db.set_admin_banned(int(bot_id), bool(banned))
        if record is None:
            return False, "ربات پیدا نشد."
        if banned:
            await self.stop(record.id)
            return True, f"ربات #{record.id} به‌صورت مدیریتی مسدود شد."
        if record.is_active:
            try:
                await self.start_record(record)
                return True, f"مسدودیت مدیریتی ربات #{record.id} برداشته شد و اجرای آن شروع شد."
            except Exception:
                logger.exception("Could not resume unbanned managed bot id=%s", record.id)
                return True, f"مسدودیت ربات #{record.id} برداشته شد؛ اما اجرای آن ناموفق بود."
        return True, f"مسدودیت مدیریتی ربات #{record.id} برداشته شد. مالک می‌تواند آن را روشن کند."

    async def flush_pending_bot_warnings(self, platform):
        sender = self.main_bots.get(platform)
        if sender is None:
            return 0
        delivered = 0
        pending = await self.db.pending_bot_warnings(platform)
        for warning, record in pending:
            notice = (
                f"⚠️ اخطار {warning.warning_number}/3 برای ربات شما\n"
                f"شناسه ربات: #{record.id}\n"
                f"دلیل: {warning.reason}\n"
            )
            if warning.warning_number >= 3:
                notice += "⛔ با ثبت اخطار سوم، ربات شما توسط مدیریت ربات‌ساز مسدود شده است."
            try:
                await sender.send_message(record.owner_id, notice)
                await self.db.mark_bot_warning_delivered(warning.id)
                delivered += 1
            except Exception:
                logger.warning(
                    "Could not deliver queued moderation warning: bot_id=%s warning_id=%s platform=%s",
                    record.id, warning.id, platform, exc_info=True
                )
        return delivered

    async def stop_all(self):
        for bot_id in list(self.running):
            await self.stop(bot_id)

    async def restore_active(self):
        async with self.db.sessions() as session:
            rows = await session.scalars(
                select(BotRecord).where(
                    BotRecord.is_active.is_(True),
                    BotRecord.is_admin_banned.is_(False),
                )
            )
            records = list(rows)

        logger.info("Restoring %s active managed bots", len(records))
        for record in records:
            try:
                await self.start_record(record)
            except Exception:
                logger.exception(
                    "Could not restore bot id=%s platform=%s",
                    record.id,
                    getattr(record, "platform", "bale"),
                )
                await self.db.set_active(record.id, record.owner_id, False)

    async def delete(self, bot_id, owner_id):
        record = await self.get_owned_record(bot_id, owner_id)
        if not record:
            return False
        await self.stop(record.id)
        return await self.db.delete_bot(record.id, owner_id)
