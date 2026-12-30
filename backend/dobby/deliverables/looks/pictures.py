"""Pictures of a look, without what cameras and programs write into them: places, names, dates."""

import re

_PNG = b"\x89PNG\r\n\x1a\n"
_PNG_WORDS = frozenset({b"tEXt", b"iTXt", b"zTXt", b"eXIf", b"tIME"})
_JPEG_WORDS = frozenset({0xE1, 0xED, 0xFE})  # Exif and XMP, Photoshop, a comment
_JPEG_DATA = 0xDA  # from here on it is the picture
_OTHERS = (b"GIF8", b"BM", b"II*\0", b"MM\0*", b"II\xbc", b"\xd7\xcd\xc6\x9a", b"\x01\x00\x00\x00")
_REACHES_OUT = re.compile(
    rb"<script|<foreignObject|@import|\bon\w+\s*="
    rb"|url\(\s*+[\"']?+(?!#|data:image/)|href\s*=\s*[\"'](?!#|data:image/)",
    re.IGNORECASE,
)


def plain_picture(data: bytes) -> bytes | None:
    """None for what is no picture, and for a drawing that fetches something from elsewhere."""
    if data.startswith(_PNG):
        return _without_chunks(data)
    if data.startswith(b"\xff\xd8"):
        return _without_segments(data)
    if data.startswith(_OTHERS):
        return data
    if b"<svg" in data[:2_000]:
        return None if _REACHES_OUT.search(data) else data
    return None


def _without_chunks(data: bytes) -> bytes:
    kept, position = [_PNG], len(_PNG)
    while position + 12 <= len(data):
        length = int.from_bytes(data[position : position + 4])
        end = position + 12 + length
        kind = data[position + 4 : position + 8]
        if kind not in _PNG_WORDS:
            kept.append(data[position:end])
        if kind == b"IEND":  # nothing after it is seen
            break
        position = end
    return b"".join(kept)


def _without_segments(data: bytes) -> bytes:
    kept, position = [data[:2]], 2
    while position + 4 <= len(data) and data[position] == 0xFF and data[position + 1] != _JPEG_DATA:
        end = position + 2 + int.from_bytes(data[position + 2 : position + 4])
        if data[position + 1] not in _JPEG_WORDS:
            kept.append(data[position:end])
        position = end
    return b"".join([*kept, data[position:]])
