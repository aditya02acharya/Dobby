"""Makes pictures small enough to be sent to a model, and safe to send."""

import asyncio
import io

from PIL import Image, ImageOps, UnidentifiedImageError

from dobby.store.blobs import Blobs

from .base import Picture, ToolFailed

_LONGEST = 1_600  # pixels; models that see make larger pictures smaller themselves
_QUALITY = 85
_MOST_PIXELS = 80_000_000  # of the file; a small one can unpack to more than there is memory for
_FORMATS = ("PNG", "JPEG", "GIF", "WEBP", "BMP", "TIFF")  # Pillow would hand others to programs
_TALLEST = 2.5  # times its width; the letters of a longer page would be too small to read


async def as_picture(blobs: Blobs, data: bytes, words: str) -> Picture:
    """Stored as it will be sent. `words` say what it is, for models that do not see."""
    try:
        small, cut = await asyncio.to_thread(_small, data)
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError) as error:
        raise ToolFailed(f"{words} could not be opened as a picture.") from error
    if cut:
        words += ", its upper part"
    return Picture(await blobs.put(small), "image/jpeg", words)


def _small(data: bytes) -> tuple[bytes, bool]:
    """Without what a camera wrote into it, such as the place, since only the pixels are kept."""
    with Image.open(io.BytesIO(data), formats=_FORMATS) as opened:
        if opened.width * opened.height > _MOST_PIXELS:
            raise ValueError("It has too many pixels.")
        opened.draft("RGB", (_LONGEST, _LONGEST))
        # A large picture takes hundreds of megabytes, so it is copied only where it has to be.
        ImageOps.exif_transpose(opened, in_place=True)
        mode = "RGBA" if opened.has_transparency_data else "RGB"
        if opened.mode.startswith("I;16"):  # a scan in fine greys, which would all turn white
            image = opened.point(lambda grey: grey / 256).convert(mode)
        else:
            image = opened if opened.mode == mode else opened.convert(mode)
        longest = int(image.width * _TALLEST)
        cut = image.height > longest
        if cut:
            image = image.crop((0, 0, image.width, longest))
        image.thumbnail((_LONGEST, _LONGEST))
        if mode == "RGBA":  # what is transparent would turn black
            paper = Image.new("RGB", image.size, "white")
            paper.paste(image, mask=image.getchannel("A"))
            image = paper
        out = io.BytesIO()
        image.save(out, "JPEG", quality=_QUALITY)
        return out.getvalue(), cut
