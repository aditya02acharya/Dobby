"""Pictures that a document shows, made ready for a file format that knows only some kinds."""

import io
from dataclasses import dataclass

from docx.shared import Emu
from PIL import Image, UnidentifiedImageError

_ACCEPTED = {"PNG", "JPEG", "GIF"}
_USUAL_DPI = 150  # when the file does not say; screenshots and plots look right at this size
_EMU_PER_INCH = 914_400


@dataclass(frozen=True)
class Measured:
    data: bytes
    width: int  # EMU, at its natural size
    height: int

    def fit(self, widest: int, tallest: int) -> tuple[Emu, Emu]:
        """As large as it naturally is, or smaller if it would not fit. Never enlarged."""
        scale = min(1, widest / self.width, tallest / self.height)
        return Emu(int(self.width * scale)), Emu(int(self.height * scale))


def measure(data: bytes) -> Measured | None:
    """None when it is not a picture that can be shown, such as SVG."""
    try:
        with Image.open(io.BytesIO(data)) as image:
            dpi = float(image.info.get("dpi", (0, 0))[0])
            dpi = dpi if 50 <= dpi <= 1200 else _USUAL_DPI
            width, height = (int(side / dpi * _EMU_PER_INCH) for side in image.size)
            if image.format not in _ACCEPTED:
                converted = io.BytesIO()
                image.convert("RGBA").save(converted, "PNG")
                data = converted.getvalue()
    except UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError:
        return None
    return Measured(data, width, height)
