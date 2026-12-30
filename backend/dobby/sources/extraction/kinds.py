"""What a file is, judged by its contents first. Names and declared types are often wrong."""

import io
import math
import zipfile
from dataclasses import dataclass
from enum import StrEnum


class Kind(StrEnum):
    PDF = "pdf"
    WORD = "word"
    WORKBOOK = "workbook"
    SLIDES = "slides"
    HTML = "html"
    MARKDOWN = "markdown"
    TABLE = "table"  # csv, tsv
    TEXT = "text"
    IMAGE = "image"
    OTHER_DOCUMENT = "other_document"  # .doc, .xls, .ppt, .rtf, .odt, .epub or with a password
    ARCHIVE = "archive"
    MEDIA = "media"  # sound and video
    BINARY = "binary"


@dataclass(frozen=True)
class Given:
    """A file as it reached us."""

    data: bytes
    name: str = ""
    media_type: str = ""
    charset: str = ""
    url: str = ""  # where it came from, which links in it are relative to
    until: float = math.inf  # when to stop with what has been read, in processor seconds

    @property
    def ending(self) -> str:
        _, dot, ending = self.name.rpartition(".")
        return ending.lower() if dot else ""


_IMAGES = (
    b"\x89PNG\r\n", b"\xff\xd8\xff", b"GIF87a", b"GIF89a", b"II*\x00", b"MM\x00*",
)  # fmt: skip
_BOXED_IMAGES = frozenset({b"heic", b"heix", b"mif1", b"msf1", b"avif", b"avis"})
_MEDIA = (b"OggS", b"fLaC", b"\x1aE\xdf\xa3", b"\xff\xfb")
_ARCHIVES = (b"\x1f\x8b", b"7z\xbc\xaf", b"Rar!", b"\xfd7zXZ", b"\x28\xb5\x2f\xfd")
_OFFICE_FOLDERS = {"word/": Kind.WORD, "xl/": Kind.WORKBOOK, "ppt/": Kind.SLIDES}
_OFFICE_ENDINGS = {"docx": Kind.WORD, "xlsx": Kind.WORKBOOK, "pptx": Kind.SLIDES}
_HTML_STARTS = (b"<!doctype html", b"<html", b"<head", b"<body")


def recognise(given: Given) -> Kind:
    data = given.data
    if b"%PDF-" in data[:1024]:
        return Kind.PDF
    if data.startswith(b"PK\x03\x04"):
        return _inside_zip(given)
    if data.startswith((b"{\\rtf", b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1")):
        return Kind.OTHER_DOCUMENT
    if _is_image(data):
        return Kind.IMAGE
    if _is_media(data):
        return Kind.MEDIA
    if data.startswith(_ARCHIVES) or (data.startswith(b"BZh") and data[4:10] == b"1AY&SY"):
        return Kind.ARCHIVE
    if _is_binary(data):
        return Kind.BINARY
    return _kind_of_text(given)


def _inside_zip(given: Given) -> Kind:
    try:
        with zipfile.ZipFile(io.BytesIO(given.data)) as archive:
            names = archive.namelist()
    except zipfile.BadZipFile, ValueError, NotImplementedError:
        return _OFFICE_ENDINGS.get(given.ending, Kind.ARCHIVE)  # its reader will find it damaged
    if "[Content_Types].xml" in names:
        for folder, kind in _OFFICE_FOLDERS.items():
            if any(name.startswith(folder) for name in names):
                return kind
    return Kind.OTHER_DOCUMENT if "mimetype" in names else Kind.ARCHIVE  # OpenDocument and EPUB


def _is_image(data: bytes) -> bool:
    if data[4:8] == b"ftyp":
        return data[8:12] in _BOXED_IMAGES
    if data.startswith(b"BM"):  # like many a word, so the zeros in the header count as well
        return data[6:10] == bytes(4)
    return data.startswith(_IMAGES) or (data.startswith(b"RIFF") and data[8:12] == b"WEBP")


def _is_media(data: bytes) -> bool:
    if data.startswith(b"ID3"):
        return b"" < data[3:4] < b"\x10"  # a version, and not a letter
    return data.startswith(_MEDIA) or data[4:8] == b"ftyp" or data[8:12] in {b"WAVE", b"AVI "}


def _is_binary(data: bytes) -> bool:
    start = data[:8192]
    if start.startswith((b"\xff\xfe", b"\xfe\xff")):  # UTF-16 text is full of zeros
        return False
    control = sum(byte < 32 and byte not in b"\t\n\r\f\x1b" for byte in start)
    return b"\x00" in start or control > len(start) * 0.05


def _kind_of_text(given: Given) -> Kind:
    if given.ending in {"html", "htm", "xhtml"} or "html" in given.media_type:
        return Kind.HTML
    if given.ending in {"md", "markdown"} or given.media_type == "text/markdown":
        return Kind.MARKDOWN
    if given.ending in {"csv", "tsv"} or given.media_type in {
        "text/csv",
        "application/csv",
        "text/tab-separated-values",
    }:
        return Kind.TABLE
    if given.data[:1024].lstrip(b"\xef\xbb\xbf \r\n\t").lower().startswith(_HTML_STARTS):
        return Kind.HTML
    return Kind.TEXT
