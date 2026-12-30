"""How large a request is, for the money that is set aside for it."""

import json
import math
from typing import Any

from dobby.core.tokens import text_tokens

_IMAGE_TOKENS = 2_000
_SAFETY = 1.25  # the usual guess is a little low for the densest text, and a limit must hold
_LETTERS_PER_TOKEN = 6  # no tokenizer gets more out of text than this, leaving padding aside


def request_tokens(body: dict[str, Any]) -> int:
    """A guess on the high side."""
    text, images = _measured(body)
    return text_tokens(text) + images * _IMAGE_TOKENS


def most_tokens(guess: int) -> int:
    """What to set money aside for."""
    return math.ceil(guess * _SAFETY)


def least_tokens(body: dict[str, Any]) -> int:
    """Fewer than any usual tokenizer makes of it."""
    text, _ = _measured(body)
    return sum(map(str.isalnum, text)) // _LETTERS_PER_TOKEN


def _measured(body: dict[str, Any]) -> tuple[str, int]:
    """Its JSON without the images, and how many there are."""
    images = 0

    def without_images(value: Any) -> Any:
        nonlocal images
        if isinstance(value, dict):
            if value.get("type") in ("image_url", "input_image", "image"):
                images += 1
                return None
            return {key: without_images(item) for key, item in value.items()}
        if isinstance(value, list):
            return [without_images(item) for item in value]
        return value

    return json.dumps(without_images(body), ensure_ascii=False), images
