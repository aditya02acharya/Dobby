"""Pictures for cases about looking: drawn from a few lines, so that anybody can read a case, or
kept in a folder beside the cases, where only the real thing will do."""

import base64
import io
from collections.abc import Mapping
from typing import Any

from PIL import Image, ImageDraw, ImageFont

from .cases import FOLDER


def data_url(wanted: Mapping[str, Any] | str) -> str:
    """As a PNG, which is what the product sends."""
    written = io.BytesIO()
    if isinstance(wanted, str):
        with Image.open(FOLDER / wanted) as kept:
            kept.save(written, "PNG")
    else:
        _drawn(wanted).save(written, "PNG")
    return f"data:image/png;base64,{base64.b64encode(written.getvalue()).decode()}"


def _drawn(wanted: Mapping[str, Any]) -> Image.Image:
    """`text` lists words, x, y, size and colour; `box` lists x, y, width, height and colour, which
    is drawn over the text. What lies beyond the edge is cut off."""
    image = Image.new("RGB", (wanted["width"], wanted["height"]), "white")
    draw = ImageDraw.Draw(image)
    for words, x, y, size, colour in wanted.get("text", []):
        draw.text((x, y), words, fill=colour, font=ImageFont.load_default(size))
    for x, y, width, height, colour in wanted.get("box", []):
        draw.rectangle((x, y, x + width, y + height), fill=colour)
    return image
