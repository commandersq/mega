"""Minimal Bale API shim on top of Peyk keyboards/messages."""
from __future__ import annotations

from typing import Any, List, Optional

from bot.peyk_adapt import inline_markup_from_rows, reply_markup_from_rows


class MenuKeyboardButton:
    def __init__(self, text: str, **kwargs):
        self.text = str(text)


class MenuKeyboardMarkup:
    def __init__(self):
        self._rows: list[list[str]] = []

    def add(self, button: MenuKeyboardButton, row: int = 1):
        idx = max(0, int(row) - 1)
        while len(self._rows) <= idx:
            self._rows.append([])
        self._rows[idx].append(getattr(button, "text", str(button)))
        return self

    def row(self, *buttons):
        self._rows.append([getattr(b, "text", str(b)) for b in buttons])
        return self

    def as_peyk(self):
        rows = [r for r in self._rows if r]
        return reply_markup_from_rows(rows)

    # Some code paths pass markup directly to reply
    def __iter__(self):
        return iter(self._rows)


class InlineKeyboardButton:
    def __init__(self, text: str, callback_data: str | None = None, url: str | None = None, **kwargs):
        # Support positional callback as second arg (bale style)
        if callback_data is None and url is None and kwargs.get("cb"):
            callback_data = kwargs.get("cb")
        self.text = str(text)[:64]
        self.callback_data = str(callback_data)[:64] if callback_data is not None else None
        self.url = str(url) if url else None
        self.style = kwargs.get("style")


class InlineKeyboardMarkup:
    def __init__(self):
        self._rows: list[list[InlineKeyboardButton]] = []

    def add(self, button: InlineKeyboardButton, row: int | None = None):
        if row is None:
            if not self._rows:
                self._rows.append([])
            self._rows[-1].append(button)
        else:
            idx = max(0, int(row) - 1)
            while len(self._rows) <= idx:
                self._rows.append([])
            self._rows[idx].append(button)
        return self

    def row(self, *buttons):
        self._rows.append(list(buttons))
        return self

    def as_peyk(self):
        rows = []
        for row in self._rows:
            cells = []
            for b in row:
                if getattr(b, "url", None):
                    cells.append({"text": b.text, "url": b.url})
                else:
                    cells.append((b.text, b.callback_data or "ng:noop"))
            rows.append(cells)
        return inline_markup_from_rows(rows)


class InputFile:
    def __init__(self, path_or_bytes, **kwargs):
        self.data = path_or_bytes


def markup_to_peyk(markup):
    if markup is None:
        return None
    if hasattr(markup, "as_peyk"):
        return markup.as_peyk()
    # already peyk markup or unknown
    return markup
