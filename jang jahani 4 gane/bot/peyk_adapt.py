"""Adapt World War NG menu row formats to Peyk keyboards."""
from __future__ import annotations

from peyk.keyboard import (
    InlineButton,
    InlineKeyboardBuilder,
    ReplyButton,
    ReplyKeyboardBuilder,
)


def reply_markup_from_rows(rows: list[list[str]]):
    """Build a persistent reply keyboard from list of label rows."""
    builder = ReplyKeyboardBuilder(resize_keyboard=True, is_persistent=True)
    for row in rows or []:
        labels = [str(x) for x in row if x]
        if not labels:
            continue
        builder.row(*(ReplyButton(text=label) for label in labels), width=len(labels))
    return builder.as_markup()


def inline_markup_from_rows(rows: list):
    """
    Build Peyk inline keyboard from NG-style rows.

    Each cell may be:
      - (label, callback_data)
      - (label, callback_data, style)
      - dict with text/callback_data or url
    """
    builder = InlineKeyboardBuilder()
    for row in rows or []:
        buttons = []
        for item in row:
            if item is None:
                continue
            text = None
            data = None
            url = None
            if isinstance(item, dict):
                text = str(item.get("text") or item.get("label") or "?")[:64]
                url = item.get("url")
                data = item.get("callback_data") or item.get("data")
            elif isinstance(item, (list, tuple)):
                if len(item) >= 2:
                    text = str(item[0])[:64]
                    payload = item[1]
                    if isinstance(payload, str) and (
                        payload.startswith("http://") or payload.startswith("https://")
                    ):
                        url = payload
                    else:
                        data = str(payload)[:64]
                elif len(item) == 1:
                    text = str(item[0])[:64]
                    data = "ng:noop"
            else:
                text = str(item)[:64]
                data = "ng:noop"
            if not text:
                continue
            if url:
                buttons.append(InlineButton(text=text, url=str(url)))
            else:
                buttons.append(InlineButton(text=text, callback_data=str(data or "ng:noop")[:64]))
        if buttons:
            # row() expects InlineButton instances, NOT builder.button() return values
            builder.row(*buttons, width=len(buttons))
    return builder.as_markup()
