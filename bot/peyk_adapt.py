"""Adapt World War NG menu row formats to Peyk keyboards."""
from __future__ import annotations

from peyk.keyboard import (
    InlineKeyboardBuilder,
    ReplyButton,
    ReplyKeyboardBuilder,
)


def reply_markup_from_rows(rows: list[list[str]]):
    """Build a persistent reply keyboard from list of label rows."""
    builder = ReplyKeyboardBuilder(resize_keyboard=True, is_persistent=True)
    for row in rows:
        labels = [str(x) for x in row if x]
        if not labels:
            continue
        builder.row(*(ReplyButton(text=label) for label in labels), width=len(labels))
    return builder.as_markup()


def inline_markup_from_rows(rows: list):
    """
    Build inline keyboard from NG-style rows.

    Each cell may be:
      - (label, callback_data)
      - (label, callback_data, style)  # style ignored on Peyk if unsupported
      - dict with text/callback_data or url
    """
    builder = InlineKeyboardBuilder()
    for row in rows or []:
        buttons = []
        for item in row:
            if item is None:
                continue
            if isinstance(item, dict):
                text = str(item.get("text") or item.get("label") or "?")[:64]
                url = item.get("url")
                data = item.get("callback_data") or item.get("data")
                if url:
                    buttons.append(builder.button(text=text, url=str(url)))
                elif data is not None:
                    buttons.append(builder.button(text=text, callback_data=str(data)[:64]))
                continue
            if isinstance(item, (list, tuple)):
                if len(item) >= 2:
                    text = str(item[0])[:64]
                    payload = item[1]
                    if isinstance(payload, str) and payload.startswith("http"):
                        buttons.append(builder.button(text=text, url=payload))
                    else:
                        buttons.append(builder.button(text=text, callback_data=str(payload)[:64]))
                continue
            buttons.append(builder.button(text=str(item)[:64], callback_data="ng:noop"))
        if buttons:
            builder.row(*buttons, width=len(buttons))
    return builder.as_markup()
