"""A deliberately high guess at how many tokens something takes, for any tokenizer."""

import json
import math
from typing import Any

_ASCII_PER_TOKEN = 3.6  # English prose averages four or more; code and JSON fewer
_PER_MESSAGE = 6


def text_tokens(text: str) -> int:
    ascii_characters = sum(map(str.isascii, text)) if not text.isascii() else len(text)
    # Outside ASCII a character is often a token of its own, or several in rarer scripts.
    return math.ceil(ascii_characters / _ASCII_PER_TOKEN + (len(text) - ascii_characters) * 1.2)


def message_tokens(message: dict[str, Any]) -> int:
    """Everything in it is counted: names, ids and opaque reasoning are sent as well."""
    content = message.get("content")
    text = content if isinstance(content, str) else ""
    rest = {
        key: value
        for key, value in message.items()
        if value and key != "role" and not (key == "content" and isinstance(content, str))
    }
    return _PER_MESSAGE + text_tokens(text) + (json_tokens(rest) if rest else 0)


def json_tokens(value: Any) -> int:
    return text_tokens(json.dumps(value, ensure_ascii=False, default=str))


def characters_for(tokens: int) -> int:
    """How much ASCII text fits. Other scripts need `shorten`, which counts again."""
    return max(0, int(tokens * _ASCII_PER_TOKEN))


def shorten(text: str, tokens: int, note: str = "") -> str:
    """`text`, or its start and `note`, in at most `tokens` as far as there is room for the note."""
    if text_tokens(text) <= tokens:
        return text
    room = max(0, tokens - text_tokens(note) - 1)
    kept = text[: characters_for(room)]
    while kept and text_tokens(kept) > room:
        kept = kept[: int(len(kept) * 0.7)]
    return f"{kept}{note}"
