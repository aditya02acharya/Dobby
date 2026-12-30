"""How large a request is. Nobody can say exactly before the model has read it."""

import json
import math
from typing import Any

# Tokens for each character, measured with four tokenizers on prose, code, tables and logs. Counted
# by kind, because a table of numbers takes twice the tokens of prose of the same length.
_LETTER, _DIGIT, _MARK, _SPACE = 0.27, 0.5, 0.9, 0.1
_OTHER = 1.4  # outside ASCII a character is often a token, or several in rarer scripts
_DIGITS = b"0123456789"
_LETTERS = b"abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"
_IMAGE_TOKENS = 2_000
_SAFETY = 1.25  # the usual guess is a little low for the densest text, and a limit must hold
_LETTERS_PER_TOKEN = 6  # no tokenizer gets more out of text than this, leaving padding aside


def request_tokens(body: dict[str, Any]) -> int:
    """A guess on the high side."""
    text, images = _measured(body)
    return _text_tokens(text) + images * _IMAGE_TOKENS


def most_tokens(guess: int) -> int:
    """What to set money aside for."""
    return math.ceil(guess * _SAFETY)


def least_tokens(body: dict[str, Any]) -> int:
    """Fewer than any usual tokenizer makes of it."""
    text, _ = _measured(body)
    return sum(map(str.isalnum, text)) // _LETTERS_PER_TOKEN


def _text_tokens(text: str) -> int:
    plain = text.encode("ascii", "ignore")
    letters = len(plain) - len(plain.translate(None, _LETTERS))
    digits = len(plain) - len(plain.translate(None, _DIGITS))
    spaces = plain.count(b" ")
    marks = len(plain) - letters - digits - spaces
    counted = letters * _LETTER + digits * _DIGIT + marks * _MARK + spaces * _SPACE
    return math.ceil(counted + (len(text) - len(plain)) * _OTHER)


def _measured(body: dict[str, Any]) -> tuple[str, int]:
    """Its JSON without the images, and how many there are."""
    images = 0

    def without_images(value: Any) -> Any:
        nonlocal images
        if isinstance(value, dict):
            if value.get("type") in ("image_url", "input_image"):
                images += 1
                return None
            return {key: without_images(item) for key, item in value.items()}
        if isinstance(value, list):
            return [without_images(item) for item in value]
        return value

    return json.dumps(without_images(body), ensure_ascii=False), images
