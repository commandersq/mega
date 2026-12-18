"""Peyk-compatible Soroush Plus adapter with working inline callbacks.

Soroush Plus supports native InlineKeyboardMarkup and callback_query updates.
Dkgap's shared handlers use text buttons, so this adapter maps each button's
callback_data back to a synthetic text message and routes it through those
same handlers. This avoids the unreliable reply-keyboard-only path.
"""
import asyncio
import inspect
import logging

from pysoroush.bot.async_bot import AsyncBot
from pysoroush.bot.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardMarkup,
)

logger = logging.getLogger(__name__)


def _plain_markup(markup):
    if markup is None:
        return None
    if isinstance(markup, dict):
        return markup
    for name in ("to_dict", "model_dump", "dict"):
        method = getattr(markup, name, None)
        if callable(method):
            try:
                value = method()
                if isinstance(value, dict):
                    return value
            except Exception:
                pass
    value = getattr(markup, "keyboard", None)
    if value is not None:
        return {"keyboard": value}
    return None


def _button_label(button):
    if isinstance(button, str):
        return button
    if isinstance(button, dict):
        return button.get("text")
    return getattr(button, "text", None)


def _to_splus_markup(markup):
    """Render Dkgap's reply-keyboard builder as native Soroush inline buttons."""
    data = _plain_markup(markup)
    if not data:
        return None
    rows = data.get("inline_keyboard") or data.get("keyboard") or data.get("rows") or []
    converted = []
    for row in rows:
        buttons = []
        for button in row:
            label = _button_label(button)
            if label:
                label = str(label)
                buttons.append(InlineKeyboardButton(text=label, callback_data=label))
        if buttons:
            converted.append(buttons)
    if not converted:
        return None
    return InlineKeyboardMarkup(inline_keyboard=converted)


class SplusMessage:
    """Message facade matching the attributes consumed by Dkgap handlers."""

    def __init__(self, client, message, dispatch_id=None):
        self._client = client
        self._message = message
        self.message_id = dispatch_id or getattr(message, "message_id", None)
        self.reply_to_message_id = getattr(message, "message_id", None)
        self.chat = getattr(message, "chat", None)
        self.chat_id = getattr(self.chat, "id", None)
        self.from_user = getattr(message, "from_user", None)
        self.text = getattr(message, "text", None)
        self.bot = None

    async def answer(self, text, **kwargs):
        if self.chat_id is None:
            raise ValueError("Soroush Plus message has no chat ID")
        allowed = {"parse_mode", "entities", "disable_web_page_preview"}
        payload = {key: value for key, value in kwargs.items() if key in allowed}
        markup = _to_splus_markup(kwargs.get("reply_markup"))
        if markup is not None:
            payload["reply_markup"] = markup
        reply_id = self.reply_to_message_id
        if isinstance(reply_id, int):
            payload["reply_to_message_id"] = reply_id
        return await self._client.send_message(self.chat_id, str(text), **payload)

    async def delete(self):
        if self.chat_id is None or not isinstance(self.reply_to_message_id, int):
            return False
        return await self._client.delete_message(self.chat_id, self.reply_to_message_id)


class SplusBot:
    """Async Soroush Plus client exposing Dkgap's small Peyk-compatible API."""

    platform = "splus"

    def __init__(self, token):
        self.client = AsyncBot(token, debug=False)
        self._commands = {}
        self._messages = []
        self._bot_user = None

    async def me(self):
        self._bot_user = await self.client.get_me()
        return self._bot_user

    def command(self, name, filter_obj=None):
        command_name = str(name).lstrip("/").split("@", 1)[0].lower()

        def decorator(handler):
            self._commands[command_name] = handler
            return handler
        return decorator

    def message(self, filter_obj=None):
        def decorator(handler):
            self._messages.append(handler)
            return handler
        return decorator

    async def send_message(self, chat_id, text, **kwargs):
        allowed = {
            "parse_mode", "entities", "disable_web_page_preview",
            "reply_to_message_id", "allow_sending_without_reply",
        }
        payload = {key: value for key, value in kwargs.items() if key in allowed}
        markup = _to_splus_markup(kwargs.get("reply_markup"))
        if markup is not None:
            payload["reply_markup"] = markup
        return await self.client.send_message(chat_id, str(text), **payload)

    async def _run_handler(self, handler, message, kind):
        try:
            result = handler(message)
            if inspect.isawaitable(result):
                await result
        except Exception:
            logger.exception("Soroush Plus %s handler failed", kind)

    async def _dispatch_message(self, raw_message, dispatch_id=None):
        message = SplusMessage(self.client, raw_message, dispatch_id=dispatch_id)
        text = message.text
        if not isinstance(text, str):
            return
        if text.startswith("/"):
            command = text.split(None, 1)[0][1:].split("@", 1)[0].lower()
            handler = self._commands.get(command)
            if handler is not None:
                await self._run_handler(handler, message, "command")
        for handler in tuple(self._messages):
            await self._run_handler(handler, message, "message")

    async def _dispatch_callback(self, callback):
        data = getattr(callback, "data", None)
        raw_message = getattr(callback, "message", None)
        sender = getattr(callback, "from_user", None)
        if not isinstance(data, str) or raw_message is None:
            return
        try:
            await self.client.answer_callback_query(
                getattr(callback, "id"), text="در حال انجام..."
            )
        except Exception:
            logger.debug("Could not acknowledge Soroush Plus callback", exc_info=True)

        # A unique dispatch ID prevents manager.claim_message from suppressing
        # repeated button taps on the same menu message.
        callback_id = str(getattr(callback, "id", "callback"))
        message = SplusMessage(self.client, raw_message, dispatch_id=callback_id)
        message.from_user = sender or message.from_user
        message.text = data
        for handler in tuple(self._messages):
            await self._run_handler(handler, message, "callback")

    async def run_async(self, close_bots=False):
        offset = None
        try:
            try:
                await self.client.delete_webhook(drop_pending_updates=False)
            except Exception:
                logger.warning("Soroush Plus webhook cleanup failed; polling continues")
            while True:
                updates = await self.client.get_updates(
                    offset=offset,
                    limit=100,
                    timeout=30,
                    allowed_updates=["message", "callback_query"],
                )
                for update in updates or []:
                    update_id = getattr(update, "update_id", None)
                    if update_id is not None:
                        offset = int(update_id) + 1
                    raw_message = getattr(update, "message", None)
                    if raw_message is None:
                        raw_message = getattr(update, "edited_message", None)
                    if raw_message is not None:
                        await self._dispatch_message(raw_message, dispatch_id=update_id)
                    callback = getattr(update, "callback_query", None)
                    if callback is not None:
                        await self._dispatch_callback(callback)
        except asyncio.CancelledError:
            raise

    async def close(self):
        await self.client.close()
