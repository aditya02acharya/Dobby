"""Moving pictures that begin again without a jump."""

from collections.abc import Callable
from pathlib import Path

from PIL import Image, ImageChops, ImageStat

from .picture import Picture
from .rendering import Browser

_ACROSS, _DOWN, _GAP = 4, 2, 8
_MOST = 300_000_000  # pixels of a film: all of its pictures are in memory at once
_JUMP = 24  # How far apart, of 255, one spot of the first and the last picture may be.


def animate(
    draw: Callable[[float], Picture], seconds: float, path: Path | str, fps: int = 15
) -> None:
    """`draw(t)` gives the picture at t from 0 to 1. Saves a .gif or .webp that repeats.

    Everything has to be at t = 1 where it was at t = 0. Beside the film stands a sheet with eight
    moments of it, as a film cannot be looked at all at once.
    """
    path = Path(path)
    count = round(seconds * fps)
    first = draw(0)
    most = _MOST // (first.width * first.height)
    if not 0 < count <= most:
        raise ValueError(f"A film of this size has 1 to {most} pictures, and this one {count}.")
    with Browser(first.width, first.height) as browser:

        def shot(t: float) -> Image.Image:
            browser.show(draw(t).svg)
            return browser.picture()

        frames = [shot(number / count) for number in range(count)]
        end = shot(1)
    moments = path.with_name(f"{path.stem}-moments.png")
    _side_by_side(frames).save(moments)
    if _jumps(frames[0], end):
        print("MEND: the end is not where the start is, so it jumps. draw(1) has to be draw(0).")
    if path.suffix == ".gif":
        frames = [frame.quantize(200, dither=Image.Dither.FLOYDSTEINBERG) for frame in frames]
    frames[0].save(
        path, save_all=True, append_images=frames[1:], duration=1000 / fps, loop=0, quality=85
    )
    print("LOOK AT:", moments)


def _side_by_side(frames: list[Image.Image]) -> Image.Image:
    """Moments spread evenly over the film, in reading order."""
    width = min(frames[0].width, 400)
    height = round(width * frames[0].height / frames[0].width)
    sheet = Image.new("RGB", (_ACROSS * (width + _GAP), _DOWN * (height + _GAP)), "white")
    cells = _ACROSS * _DOWN
    for cell in range(cells):
        moment = frames[cell * len(frames) // cells].resize((width, height))
        sheet.paste(moment, (cell % _ACROSS * (width + _GAP), cell // _ACROSS * (height + _GAP)))
    return sheet


def _jumps(start: Image.Image, end: Image.Image) -> bool:
    """Looks at spots, not at the whole, so that a small thing that jumps is found as well."""
    spots = ImageStat.Stat(ImageChops.difference(start, end).reduce(8))
    return max(highest for _, highest in spots.extrema) > _JUMP
