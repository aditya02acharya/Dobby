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

_LARGEST = 512 * 1024 * 1024  # unpacked
_MOST_FILES = 20_000
_STAMP = re.compile(rb"(<dcterms:(?:created|modified)[^>]*>)[^<]*(</dcterms:)")
_EPOCH = (1980, 1, 1, 0, 0, 0)

type Package = dict[str, bytes]  # path to content, in the order of the file


def read_package(data: bytes) -> Package:
    """Raises `Invalid` for a damaged file and for one that unpacks to an absurd size."""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            entries = [entry for entry in archive.infolist() if not entry.is_dir()]
            if len(entries) > _MOST_FILES or sum(e.file_size for e in entries) > _LARGEST:
                raise Invalid("This file unpacks to more than Dobby can handle.")
            return {entry.filename: archive.read(entry) for entry in entries}
    except (zipfile.BadZipFile, ValueError, NotImplementedError, RuntimeError) as error:
        raise Invalid("This file is damaged and cannot be opened.") from error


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
        raise Invalid("This file is damaged and cannot be opened.") from error


def write_xml(root: Any) -> bytes:
    return etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)
