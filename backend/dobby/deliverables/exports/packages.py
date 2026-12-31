"""Zip files, which is what Office files are as well.

The same content always gives the same bytes. A download that broke off can then be resumed, and a
browser that has the file already is told so.
"""

import io
import re
import zipfile
from datetime import datetime
from pathlib import PurePosixPath
from typing import Any

from lxml import etree  # ty: ignore[missing-module-member] (it is compiled)

from dobby.core.errors import Invalid
from dobby.sources.projects import unpacks_too_far

_LARGEST = 512 * 1024 * 1024  # unpacked
_MOST_FILES = 20_000
# What the XML of an Office file may take in memory once it is read. The libraries for documents and
# slides hold all of it, more than once. Of a workbook we read one part after the other, so there is
# room for more: about 1.1 million filled cells.
_LARGEST_TREES = 500 * 1024 * 1024
_LARGEST_WORKBOOK_TREES = 1000 * 1024 * 1024
# An element or a text takes some 120 bytes there, and an attribute with its value 200.
_ELEMENT, _ATTRIBUTE = 120, 200
# What is read as XML, whatever its name: the libraries go by the list of contents.
_XML = re.compile(rb"[\xef\xbb\xbf\xfe\xff\x00\s]*<")
# Office writes UTF-8 or UTF-16. In UTF-7, for example, the elements could not be counted.
_OTHER_ENCODING = re.compile(
    rb"""[\xef\xbb\xbf\s]*<\?xml[^>]*\bencoding\s*=\s*["']"""
    rb"(?!(?:utf-?(?:8|16)|(?:us-)?ascii|iso-8859|windows-125))",
    re.IGNORECASE,
)
_STAMP = re.compile(rb"(<dcterms:(?:created|modified)[^>]*>)[^<]*(</dcterms:)")
_EPOCH = (1980, 1, 1, 0, 0, 0)

_TOO_MUCH = (
    "This file unpacks to more than Dobby can handle. Split it, leave something out, or hand over "
    "a long table as CSV."
)
_DAMAGED = "This file is damaged and cannot be opened."

type Package = dict[str, bytes]  # path to content, in the order of the file


class TooMuchInside(Invalid):
    """Whoever opened it would run out of memory, and with the API that is everybody."""


def read_package(data: bytes) -> Package:
    """Raises `Invalid` for a damaged file and for one that unpacks to an absurd size."""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            entries = [entry for entry in archive.infolist() if not entry.is_dir()]
            size = sum(entry.file_size for entry in entries)
            if len(entries) > _MOST_FILES or size > _LARGEST or unpacks_too_far(size, len(data)):
                raise TooMuchInside(_TOO_MUCH)
            files = {entry.filename: archive.read(entry) for entry in entries}
    except (zipfile.BadZipFile, ValueError, NotImplementedError, RuntimeError) as error:
        raise Invalid(_DAMAGED) from error
    if "[Content_Types].xml" in files:
        held_whole = any(path.startswith(("word/", "ppt/")) for path in files)
        if _trees(files) > (_LARGEST_TREES if held_whole else _LARGEST_WORKBOOK_TREES):
            raise TooMuchInside(_TOO_MUCH)
    return files


def _trees(files: Package) -> int:
    size = 0
    for content in files.values():
        if _OTHER_ENCODING.match(content):
            raise Invalid(_DAMAGED)
        if _XML.match(content):
            nodes = content.count(b"<") + content.count(b"&")  # an entity may be a node as well
            size += nodes * _ELEMENT + content.count(b"=") * _ATTRIBUTE
    return size


def write_package(files: Package) -> bytes:
    written = io.BytesIO()
    with zipfile.ZipFile(written, "w", zipfile.ZIP_DEFLATED) as archive:
        for path, content in files.items():
            entry = zipfile.ZipInfo(path, _EPOCH)
            entry.compress_type = zipfile.ZIP_DEFLATED
            entry.external_attr = 0o644 << 16
            archive.writestr(entry, content)
    return written.getvalue()


def settled(data: bytes, moment: datetime) -> bytes:
    """An Office file without the times at which its parts were written."""
    stamp = moment.strftime("%Y-%m-%dT%H:%M:%SZ").encode()
    files = read_package(data)
    for path, content in files.items():
        if path == "docProps/core.xml":
            files[path] = _STAMP.sub(rb"\g<1>" + stamp + rb"\g<2>", content)
        elif PurePosixPath(path).suffix == ".xlsx":  # the data behind a chart
            files[path] = settled(content, moment)
    return write_package(files)


def read_xml(content: bytes) -> Any:
    """Without looking up anything outside the file."""
    parser = etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=True)
    try:
        return etree.fromstring(content, parser)
    except etree.XMLSyntaxError as error:
        raise Invalid(_DAMAGED) from error


def write_xml(root: Any) -> bytes:
    return etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)
