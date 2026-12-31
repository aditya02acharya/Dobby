"""Reads a code back from the finished picture, as a phone would."""

from pathlib import Path

import zxingcpp
from PIL import Image


def check_code(path: str | Path, says: str) -> None:
    with Image.open(path) as picture:
        read = [code.text for code in zxingcpp.read_barcodes(picture.convert("RGB"))]
    if says not in read:
        found = f"reads as {', '.join(read)}" if read else "cannot be read"
        raise ValueError(
            f"The code in {path} {found}, and not as {says}. Give it more size, dark on light, "
            "with an empty edge and nothing over it."
        )
