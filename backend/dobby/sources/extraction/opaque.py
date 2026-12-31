"""Files without text to read: what they are, and what a person can do about it."""

import re

from PIL import Image, UnidentifiedImageError

from dobby.contract import Receipt

from .document import Extracted
from .kinds import Given, Kind

_HEIC = frozenset({b"heic", b"heix", b"hevc", b"mif1", b"msf1"})
_TURNED = range(5, 9)  # values of the note by which a camera says that it was held upright
_SOUND = frozenset({"mp3", "m4a", "wav", "ogg", "oga", "opus", "flac", "aac", "wma", "amr", "aiff"})
_FILM = frozenset({"mp4", "m4v", "mov", "avi", "mkv", "webm", "mpg", "mpeg", "wmv", "flv", "3gp"})
# Programs in the sandbox can work with these.
_FOR_PROGRAMS = frozenset(
    [
        "parquet",
        "npy",
        "npz",
        "duckdb",
        "feather",
        "arrow",
        "ttf",
        "otf",
        "woff",
        "woff2",
        "pyc",
        "whl",
    ]
)
_INSTEAD = {
    "doc": "Save it as .docx or PDF",
    "dot": "Save it as .docx or PDF",
    "rtf": "Save it as .docx or PDF",
    "odt": "Save it as .docx or PDF",
    "xls": "Save it as .xlsx",
    "ods": "Save it as .xlsx",
    "ppt": "Save it as .pptx or PDF",
    "odp": "Save it as .pptx or PDF",
    "msg": "Save it as .eml",
    "epub": "Save it as PDF",
    "pages": "Export it as .docx or PDF",
    "numbers": "Export it as .xlsx",
    "key": "Export it as .pptx or PDF",
    "dwg": "Export it as PDF",
    "dxf": "Export it as PDF",
    "psd": "Export it as PDF",
}
_NOUNS = {"dwg": "drawings", "dxf": "drawings", "psd": "pictures", "msg": "messages"}


def read_opaque(given: Given, kind: Kind) -> Extracted:
    match kind:
        case Kind.IMAGE:
            return _picture(given)
        case Kind.MEDIA | Kind.BINARY if given.ending in _SOUND or given.data[8:12] == b"WAVE":
            return Extracted.unreadable(
                "Dobby cannot listen to sound yet. Add a transcript.",
                act="transcript",
                what="Sound",
            )
        case Kind.MEDIA | Kind.BINARY if kind == Kind.MEDIA or given.ending in _FILM:
            return Extracted.unreadable(
                "Dobby cannot watch a video. Add a transcript.", act="transcript", what="Video"
            )
        case Kind.LOCKED:
            return Extracted.unreadable("It has a password. Add a copy without one.", act="unlock")
        case Kind.ARCHIVE:
            return Extracted.unreadable(
                "Dobby takes projects as a zip and does not open other archives. Pack it as a zip "
                "and add that instead."
            )
    ending = given.ending if re.fullmatch(r"\w{1,12}", given.ending) else ""
    if ending in _FOR_PROGRAMS:
        remark = "It has no text to read. Programs can use it."
        return Extracted(readable=False, remark=remark)
    if kind == Kind.OTHER_DOCUMENT and ending not in _INSTEAD:
        return Extracted.unreadable(
            "Nothing here opens this kind of document. Save it as PDF, .docx, .xlsx or .pptx and "
            "add that instead."
        )
    files = f".{ending} {_NOUNS.get(ending, 'files')}" if ending else "files of this kind"
    instead = f"{_INSTEAD[ending]} and" if ending in _INSTEAD else "If it can be exported as PDF,"
    return Extracted.unreadable(f"Nothing here opens {files}. {instead} add that instead.")


def _picture(given: Given) -> Extracted:
    if given.data[4:8] == b"ftyp" and given.data[8:12] in _HEIC:
        return Extracted.unreadable(
            "Nothing here opens HEIC photos. Save it as JPEG and add that instead.",
            what="Photo in Apple's HEIC format",
        )
    with given.open() as file:
        try:
            with Image.open(file) as picture:
                width, height = picture.size
                if picture.getexif().get(0x0112) in _TURNED:
                    width, height = height, width
                _require_whole(picture)
        except UnidentifiedImageError:
            return Extracted.unreadable("This picture is damaged and could not be opened.")
        except OSError, SyntaxError:
            return Extracted.unreadable(
                "Part of this picture is missing, as after a transfer that broke off. Add it again."
            )
    return Extracted(
        readable=False,
        receipt=Receipt(what=f"Picture, {width:,} × {height:,}"),
        remark="This is a picture. It has no text to quote.",
    )


def _require_whole(picture: Image.Image) -> None:
    """Its first bytes tell the size, and no model can be shown what ends in the middle."""
    if picture.format == "JPEG":
        picture.draft("RGB", (1_600, 1_600))  # a smaller one is made from the same bytes
        picture.load()
    else:
        picture.verify()
