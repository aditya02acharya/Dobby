"""How many tokens something takes. Nobody can say exactly before the model has read it.

The one counter of the backend: the engine fills a context window by it, and the gateway sets
money aside by it. It guesses a little high for usual text.
"""

import json
import math
from typing import Any

# Tokens for each character, measured with four tokenizers on prose, code, tables and logs. Counted
# by kind, because a table of numbers takes twice the tokens of prose of the same length.
_LETTER, _DIGIT, _MARK, _SPACE = 0.27, 0.5, 0.9, 0.1
_OTHER = 1.4  # outside ASCII a character is often a token, or several in rarer scripts
_DIGITS = b"0123456789"
_LETTERS = b"abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"
_LEAST = min(_LETTER, _DIGIT, _MARK, _SPACE)
_PER_MESSAGE = 6
PICTURE_TOKENS = 2_000  # one picture as we send it; no usual provider counts more for that size
_PICTURES = ("image_url", "input_image", "image")


def text_tokens(text: str) -> int:
    plain = text.encode("ascii", "ignore")
    letters = len(plain) - len(plain.translate(None, _LETTERS))
    digits = len(plain) - len(plain.translate(None, _DIGITS))
    spaces = plain.count(b" ")
    marks = len(plain) - letters - digits - spaces
    counted = letters * _LETTER + digits * _DIGIT + marks * _MARK + spaces * _SPACE
    return math.ceil(counted + (len(text) - len(plain)) * _OTHER)


def message_tokens(message: dict[str, Any]) -> int:
    """Everything in it is counted: names, ids and opaque reasoning are sent as well."""
    content = message.get("content")
    if isinstance(content, list) and any(map(is_picture, content)):
        words = [part for part in content if not is_picture(part)]
        pictures = len(content) - len(words)
        return pictures * PICTURE_TOKENS + message_tokens(message | {"content": words})
    text = content if isinstance(content, str) else ""
    rest = {
        key: value
        for key, value in message.items()
        if value and key != "role" and not (key == "content" and isinstance(content, str))
    }
    return _PER_MESSAGE + text_tokens(text) + (json_tokens(rest) if rest else 0)


def is_picture(part: Any) -> bool:
    """Whether a part of a message, as any of the wires writes it, is a picture."""
    return isinstance(part, dict) and part.get("type") in _PICTURES


def json_tokens(value: Any) -> int:
    return text_tokens(json.dumps(value, ensure_ascii=False, default=str))


def shorten(text: str, tokens: int, note: str = "") -> str:
    """`text`, or its start and `note`, in at most `tokens` as far as there is room for the note."""
    if text_tokens(text) <= tokens:
        return text
    room = max(0, tokens - text_tokens(note) - 1)
    fits, too_long = 0, min(len(text), math.ceil(room / _LEAST)) + 1
    while too_long - fits > 1:  # the longest start that fits, since a table ends sooner than prose
        middle = (fits + too_long) // 2
        if text_tokens(text[:middle]) <= room:
            fits = middle
        else:
            too_long = middle
    return f"{text[:fits]}{note}"
