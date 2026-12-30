"""Says on a PDF that the work is not complete: a first page that explains it, and a line on each.

The PDF was made when its pages were drawn, before anyone knew how the work would end.
"""

import io
from collections.abc import Sequence

from pypdf import PageObject, PdfReader, PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from .label import Label

_MARGIN = 71  # points: the margin of our own documents
_LETTER = 0.5  # average width of a letter of Helvetica, in letter sizes


def stamped(data: bytes, label: Label) -> bytes:
    reader = PdfReader(io.BytesIO(data))
    writer = PdfWriter()
    writer.append(reader)
    writer.compress_identical_objects()
    box = writer.pages[0].mediabox
    width, height = float(box.width), float(box.height)
    for page in writer.pages:
        own = page.mediabox
        place = (float(own.left) + _MARGIN, float(own.top) - 26)
        _write(page, writer, [(*place, 9, f"{label.short}, not complete")])
    lines = [(_MARGIN, height - 110, 20, f"{label.short}, not complete")]
    y = height - 145
    texts = [label.explanation, *(f"•  {gap}" for gap in label.gaps if _can_be_written(gap))]
    if untold := len(label.gaps) - len(texts) + 1:
        texts.append(f"•  {untold} more, named in the other formats and on the page of the job")
    for index, text in enumerate(texts):
        wrapped = _wrapped(text, 11, width - 2 * _MARGIN)
        if y - 16 * (len(wrapped) + 1) < _MARGIN / 2:
            lines.append((_MARGIN, y, 11, f"and {len(texts) - index} more"))
            break
        for line in wrapped:
            lines.append((_MARGIN, y, 11, line))
            y -= 16
        y -= 6
    writer.insert_blank_page(width, height, 0)
    _write(writer.pages[0], writer, lines)  # not the page it returns, which is a copy
    written = io.BytesIO()
    writer.write(written)
    return written.getvalue()


def _write(
    page: PageObject, writer: PdfWriter, lines: Sequence[tuple[float, float, int, str]]
) -> None:
    font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
            NameObject("/Encoding"): NameObject("/WinAnsiEncoding"),
        }
    )
    commands = b"\n".join(
        b"BT 0.11 0.12 0.14 rg /DobbyLabel %d Tf %.1f %.1f Td (%s) Tj ET"
        % (size, x, y, _text(line))
        for x, y, size, line in lines
    )
    content = DecodedStreamObject()
    content.set_data(commands)
    stamp = PageObject.create_blank_page(writer, page.mediabox.right, page.mediabox.top)
    fonts = DictionaryObject({NameObject("/DobbyLabel"): font})
    stamp[NameObject("/Resources")] = DictionaryObject({NameObject("/Font"): fonts})
    stamp[NameObject("/Contents")] = content
    page.merge_page(stamp)


def _can_be_written(text: str) -> bool:
    """The font every reader has knows only the letters of western Europe."""
    try:
        text.encode("cp1252")
    except UnicodeEncodeError:
        return False
    return True


def _text(line: str) -> bytes:
    encoded = line.encode("cp1252", "replace")
    return encoded.replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")


def _wrapped(text: str, size: int, width: float) -> list[str]:
    room = int(width / (size * _LETTER))
    lines, line = [], ""
    for word in text.split(" "):
        if line and len(line) + 1 + len(word) > room:
            lines.append(line)
            line = "    " + word
        else:
            line = f"{line} {word}" if line else word
    return [*lines, line]
