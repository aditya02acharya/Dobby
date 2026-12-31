"""What a file is, judged by its contents first. Names and declared types are often wrong."""

import io
import math
import re
import zipfile
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import BinaryIO

_MOST_TEXT_BYTES = 50 * 1024**2


class Kind(StrEnum):
    PDF = "pdf"
    WORD = "word"
    WORKBOOK = "workbook"
    SLIDES = "slides"
    HTML = "html"
    MARKDOWN = "markdown"
    TABLE = "table"  # csv, tsv
    NOTEBOOK = "notebook"
    MAIL = "mail"
    DATABASE = "database"  # SQLite
    PROJECT = "project"  # any zip that is not a document
    TEXT = "text"
    IMAGE = "image"
    OTHER_DOCUMENT = "other_document"  # .doc, .xls, .ppt, .msg, .rtf, .odt, .epub
    LOCKED = "locked"  # a document with a password
    ARCHIVE = "archive"  # of another kind than zip
    MEDIA = "media"  # sound and video
    BINARY = "binary"


@dataclass(frozen=True)
class Given:
    """A file as it reached us."""

    data: bytes  # all of it, or the beginning of what is at `path`
    name: str = ""
    media_type: str = ""
    charset: str = ""
    url: str = ""  # where it came from, which links in it are relative to
    until: float = math.inf  # when to stop with what has been read, in processor seconds
    path: Path | None = None  # of a file that is stored here
    size: int = 0  # of that file

    @classmethod
    def stored(cls, path: Path, name: str, until: float = math.inf) -> Given:
        with path.open("rb") as file:
            data = file.read(_MOST_TEXT_BYTES)
        return cls(data, name=name, until=until, path=path, size=path.stat().st_size)

    @property
    def is_beginning(self) -> bool:
        """Whether `data` stops before the file does. Readers of text then say so."""
        return self.size > len(self.data)

    def open(self) -> BinaryIO:
        """All of it."""
        return self.path.open("rb") if self.path else io.BytesIO(self.data)

    @property
    def ending(self) -> str:
        _, dot, ending = self.name.rpartition(".")
        return ending.lower() if dot else ""


_IMAGES = (
    b"\x89PNG\r\n", b"\xff\xd8\xff", b"GIF87a", b"GIF89a", b"II*\x00", b"MM\x00*",
)  # fmt: skip
_BOXED_IMAGES = frozenset({b"heic", b"heix", b"hevc", b"mif1", b"msf1", b"avif", b"avis"})
_MEDIA = (b"OggS", b"fLaC", b"\x1aE\xdf\xa3", b"\xff\xfb")
_ARCHIVES = (b"\x1f\x8b", b"7z\xbc\xaf", b"Rar!", b"\xfd7zXZ", b"\x28\xb5\x2f\xfd")
_OFFICE_FOLDERS = {"word/": Kind.WORD, "xl/": Kind.WORKBOOK, "ppt/": Kind.SLIDES}
_OFFICE_ENDINGS = {
    **dict.fromkeys(("docx", "docm", "dotx", "dotm"), Kind.WORD),
    **dict.fromkeys(("xlsx", "xlsm", "xltx", "xltm"), Kind.WORKBOOK),
    **dict.fromkeys(("pptx", "pptm", "potx", "potm", "ppsx", "ppsm"), Kind.SLIDES),
}
# Zips that are neither a document we read nor a project.
_PACKED = {
    **dict.fromkeys(("pages", "numbers", "key"), Kind.OTHER_DOCUMENT),
    **dict.fromkeys(("npz", "whl", "jar", "apk", "ipa"), Kind.BINARY),
}
_SQLITE = b"SQLite format 3\x00"
_OLE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"  # the container of Office files before 2007
_ENCRYPTED = "EncryptedPackage".encode("utf-16-le")
_MAIL_STARTS = re.compile(
    rb"(?:Return-Path|Received|Delivered-To|MIME-Version|Message-ID|X-[\w-]+): \S", re.IGNORECASE
)
_HTML_STARTS = (b"<!doctype html", b"<html", b"<head", b"<body")


def recognise(given: Given) -> Kind:
    data = given.data
    if b"%PDF-" in data[:1024]:
        return Kind.PDF
    if data.startswith((b"PK\x03\x04", b"PK\x05\x06")):  # the second is an empty one
        return _inside_zip(given)
    if data.startswith((b"{\\rtf", _OLE)):
        return Kind.LOCKED if _ENCRYPTED in data else Kind.OTHER_DOCUMENT
    if data.startswith(_SQLITE):
        return Kind.DATABASE
    if is_image(data):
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
        with given.open() as file, zipfile.ZipFile(file) as archive:
            names = archive.namelist()
    except zipfile.BadZipFile, ValueError, NotImplementedError:
        return _OFFICE_ENDINGS.get(given.ending, Kind.PROJECT)  # its reader will find it damaged
    if given.ending in _PACKED:
        return _PACKED[given.ending]
    if "[Content_Types].xml" in names:
        for folder, kind in _OFFICE_FOLDERS.items():
            if any(name.startswith(folder) for name in names):
                return kind
    return Kind.OTHER_DOCUMENT if "mimetype" in names else Kind.PROJECT  # OpenDocument and EPUB


def is_image(data: bytes) -> bool:
    """`data` is the file, or its first bytes."""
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
    if given.ending == "ipynb":
        return Kind.NOTEBOOK
    if (
        given.ending == "eml"
        or given.media_type == "message/rfc822"
        or _MAIL_STARTS.match(given.data)
    ):
        return Kind.MAIL
    if given.ending in {"csv", "tsv"} or given.media_type in {
        "text/csv",
        "application/csv",
        "text/tab-separated-values",
    }:
        return Kind.TABLE
    if given.data[:1024].lstrip(b"\xef\xbb\xbf \r\n\t").lower().startswith(_HTML_STARTS):
        return Kind.HTML
    return Kind.TEXT
