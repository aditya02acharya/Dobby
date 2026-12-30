"""Pictures for cases about looking, drawn from a few lines so that anybody can read a case."""

import base64
import io
from collections.abc import Mapping
from typing import Any

from PIL import Image, ImageDraw, ImageFont


def data_url(wanted: Mapping[str, Any]) -> str:
    """`text` lists words, x, y, size and colour; `box` lists x, y, width, height and colour, which
    is drawn over the text. What lies beyond the edge is cut off."""
    image = Image.new("RGB", (wanted["width"], wanted["height"]), "white")
    draw = ImageDraw.Draw(image)
    for words, x, y, size, colour in wanted.get("text", []):
        draw.text((x, y), words, fill=colour, font=ImageFont.load_default(size))
    for x, y, width, height, colour in wanted.get("box", []):
        draw.rectangle((x, y, x + width, y + height), fill=colour)
    written = io.BytesIO()
    image.save(written, "PNG")
    return f"data:image/png;base64,{base64.b64encode(written.getvalue()).decode()}"
