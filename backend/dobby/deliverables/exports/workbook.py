"""Prepares a workbook for its reader: markers become numbers, with a sheet that explains them.

The file is changed in place. A library that loads and saves workbooks would drop whatever it does
not know, such as charts, filters and conditional formats.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from lxml import etree  # ty: ignore[missing-module-member] (it is compiled)

from .label import Label
from .markup import readable
from .notes import SourceNotes
from .numbered import number_across, number_in_order, numbered
from .packages import Package, read_package, read_xml, write_package, write_xml

MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_RELS = "http://schemas.openxmlformats.org/package/2006/relationships"
_TYPES = "http://schemas.openxmlformats.org/package/2006/content-types"
_SHEET_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"
WORKBOOK, WORKBOOK_RELS = "xl/workbook.xml", "xl/_rels/workbook.xml.rels"
_WITH_R = {"r": REL}  # as Excel writes it, and some readers look for no other
_PAGES = ("odd", "even", "first")
_LONGEST_LINK = 2_000  # Excel calls a file with a longer one damaged
SOURCES_SHEET = "Sources"


@dataclass(frozen=True)
class _Styles:
    plain: int = 0
    head: int = 0
    link: int = 0


@dataclass(frozen=True)
class _Cell:
    text: str
    url: str = ""


type _Rows = Sequence[Sequence[_Cell]]


def finished_workbook(data: bytes, text: str, notes: SourceNotes, label: Label | None) -> bytes:
    """`text` is the workbook's text, sheet by sheet, from which the notes get their order."""
    number_in_order(text, notes)
    files = read_package(data)
    for path in [path for path in files if _holds_words(path)]:
        files[path] = _numbered_part(files[path], notes)
    if not notes.used and label is None:
        return data
    styles = _add_styles(files)
    if notes.used:
        rows = [
            [_Cell("Note"), _Cell("Statement"), _Cell("Source"), _Cell("Link")],
            *(
                [
                    _Cell(f"[{note.number}]"),
                    _Cell(readable(notes.claims[note.claim_number].row.text))
                    if note.claim_number in notes.claims
                    else _Cell(""),
                    _Cell(note.text),
                    _Cell(note.url, note.url if len(note.url) <= _LONGEST_LINK else ""),
                ]
                for note in notes.used
            ),
        ]
        _add_sheet(files, SOURCES_SHEET, rows, [8, 50, 90, 50], styles, first=False)
    if label:
        lines = [[_Cell(line)] for line in label.lines]  # as wide as a printed page
        _add_sheet(files, label.short, lines, [85], styles, first=True)
    return write_package(files)


def _holds_words(path: str) -> bool:
    return path == "xl/sharedStrings.xml" or (
        path.startswith(
            ("xl/worksheets/sheet", "xl/comments", "xl/drawings/", "xl/charts/", "xl/tables/")
        )
        and path.endswith(".xml")
    )


def _numbered_part(content: bytes, notes: SourceNotes) -> bytes:
    if b"[^c" not in content:
        return content
    root = read_xml(content)
    changed = False
    # One text of a cell, comment or box may be cut into pieces that look different.
    for holder in root.iter(f"{{{MAIN}}}si", f"{{{MAIN}}}is", f"{{{MAIN}}}text", "{*}p"):
        changed |= number_across(list(holder.iter("{*}t")), notes)
    printed = [f"{{{MAIN}}}{page}{end}" for page in _PAGES for end in ("Header", "Footer")]
    for single in root.iter(f"{{{MAIN}}}f", "{*}v", *printed):
        changed |= number_across([single], notes)
    for column in root.iter(f"{{{MAIN}}}tableColumn"):
        # Excel calls a file damaged when this differs from the words in the heading cell.
        name = column.get("name", "")
        column.set("name", numbered(name, notes))
        changed |= column.get("name") != name
    return write_xml(root) if changed else content


# --- Adding a sheet ------------------------------------------------------------------------


def _add_sheet(
    files: Package,
    name: str,
    rows: _Rows,
    widths: Sequence[int],
    styles: _Styles,
    *,
    first: bool,
) -> None:
    book = read_xml(files[WORKBOOK])
    sheets = book.find(f"{{{MAIN}}}sheets")
    taken = {sheet.get("name").casefold() for sheet in sheets}
    while name.casefold() in taken:
        name = f"{name} (Dobby)"[:31] if "Dobby" not in name else f"{len(taken)} {name}"[:31]
    path = _free_path(files)
    relation = _relate(files, path)
    sheet = etree.Element(f"{{{MAIN}}}sheet", nsmap=_WITH_R)
    sheet.set("name", name)
    sheet.set("sheetId", str(1 + max(int(each.get("sheetId")) for each in sheets)))
    sheet.set(f"{{{REL}}}id", relation)
    if first:
        sheets.insert(0, sheet)
        _shift_places(book)
        _deselect(files)
    else:
        sheets.append(sheet)
    files[WORKBOOK] = write_xml(book)
    files[path] = _sheet(files, path, rows, widths, styles, selected=first)
    types = read_xml(files["[Content_Types].xml"])
    etree.SubElement(types, f"{{{_TYPES}}}Override", PartName=f"/{path}", ContentType=_SHEET_TYPE)
    files["[Content_Types].xml"] = write_xml(types)


def _free_path(files: Package) -> str:
    number = 1
    while f"xl/worksheets/sheet{number}.xml" in files:
        number += 1
    return f"xl/worksheets/sheet{number}.xml"


def _relate(files: Package, path: str) -> str:
    relations = read_xml(files[WORKBOOK_RELS])
    used = {relation.get("Id") for relation in relations}
    name = next(name for n in range(1, len(used) + 2) if (name := f"rIdDobby{n}") not in used)
    etree.SubElement(
        relations,
        f"{{{_RELS}}}Relationship",
        Id=name,
        Type=f"{REL}/worksheet",
        Target=path.removeprefix("xl/"),
    )
    files[WORKBOOK_RELS] = write_xml(relations)
    return name


def _shift_places(book: Any) -> None:
    """Names such as print areas refer to their sheet by its place."""
    for name in book.iter(f"{{{MAIN}}}definedName"):
        if place := name.get("localSheetId"):
            name.set("localSheetId", str(int(place) + 1))
    for view in book.iter(f"{{{MAIN}}}workbookView"):
        view.set("activeTab", "0")
        view.set("firstSheet", "0")


def _deselect(files: Package) -> None:
    """Two selected sheets are a group, and an edit in one would silently change the other."""
    for path in [path for path in files if path.startswith("xl/worksheets/sheet")]:
        if b"tabSelected" not in files[path]:
            continue
        root = read_xml(files[path])
        for view in root.iter(f"{{{MAIN}}}sheetView"):
            view.attrib.pop("tabSelected", None)
        files[path] = write_xml(root)


def _sheet(
    files: Package,
    path: str,
    rows: _Rows,
    widths: Sequence[int],
    styles: _Styles,
    *,
    selected: bool,
) -> bytes:
    root = etree.Element(f"{{{MAIN}}}worksheet", nsmap={None: MAIN, "r": REL})
    views = etree.SubElement(root, f"{{{MAIN}}}sheetViews")
    view = etree.SubElement(views, f"{{{MAIN}}}sheetView", showGridLines="0", workbookViewId="0")
    if selected:
        view.set("tabSelected", "1")
    columns = etree.SubElement(root, f"{{{MAIN}}}cols")
    for number, width in enumerate(widths, start=1):
        etree.SubElement(
            columns,
            f"{{{MAIN}}}col",
            min=str(number),
            max=str(number),
            width=str(width),
            customWidth="1",
        )
    body = etree.SubElement(root, f"{{{MAIN}}}sheetData")
    links: list[tuple[str, str]] = []
    for number, cells in enumerate(rows, start=1):
        row = etree.SubElement(body, f"{{{MAIN}}}row", r=str(number))
        for column, cell in enumerate(cells):
            place = f"{'ABCDEFGH'[column]}{number}"
            style = styles.head if number == 1 else styles.link if cell.url else styles.plain
            made = etree.SubElement(row, f"{{{MAIN}}}c", r=place, t="inlineStr", s=str(style))
            holder = etree.SubElement(made, f"{{{MAIN}}}is")
            words = etree.SubElement(holder, f"{{{MAIN}}}t")
            words.text = cell.text
            words.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
            if cell.url:
                links.append((place, cell.url))
    if links:
        _write_links(files, path, root, links)
    return write_xml(root)


def _write_links(files: Package, path: str, root: Any, links: Sequence[tuple[str, str]]) -> None:
    holder = etree.SubElement(root, f"{{{MAIN}}}hyperlinks")
    relations = etree.Element(f"{{{_RELS}}}Relationships", nsmap={None: _RELS})
    for number, (place, url) in enumerate(links, start=1):
        etree.SubElement(
            relations,
            f"{{{_RELS}}}Relationship",
            Id=f"rId{number}",
            Type=f"{REL}/hyperlink",
            Target=url,
            TargetMode="External",
        )
        link = etree.SubElement(holder, f"{{{MAIN}}}hyperlink", ref=place, nsmap=_WITH_R)
        link.set(f"{{{REL}}}id", f"rId{number}")
    folder, _, name = path.rpartition("/")
    files[f"{folder}/_rels/{name}.rels"] = write_xml(relations)


def _add_styles(files: Package) -> _Styles:
    """Wrapped text, a bold heading and links, added after the styles the workbook has."""
    if "xl/styles.xml" not in files:
        return _Styles()
    root = read_xml(files["xl/styles.xml"])
    fonts, formats = root.find(f"{{{MAIN}}}fonts"), root.find(f"{{{MAIN}}}cellXfs")
    if fonts is None or formats is None:
        return _Styles()
    font = {name: _font(fonts, name) for name in ("plain", "head", "link")}
    made = [_format(formats, number) for number in font.values()]
    for holder in (fonts, formats):
        holder.set("count", str(len(holder)))
    files["xl/styles.xml"] = write_xml(root)
    return _Styles(*made)


def _font(fonts: Any, name: str) -> int:
    font = etree.SubElement(fonts, f"{{{MAIN}}}font")
    if name == "head":
        etree.SubElement(font, f"{{{MAIN}}}b")
    if name == "link":
        etree.SubElement(font, f"{{{MAIN}}}u")
    etree.SubElement(font, f"{{{MAIN}}}sz", val="11")
    if name == "link":
        etree.SubElement(font, f"{{{MAIN}}}color", rgb="FF0B5C8C")
    etree.SubElement(font, f"{{{MAIN}}}name", val="Calibri")
    return len(fonts) - 1


def _format(formats: Any, font: int) -> int:
    made = etree.SubElement(
        formats,
        f"{{{MAIN}}}xf",
        numFmtId="0",
        fontId=str(font),
        fillId="0",
        borderId="0",
        xfId="0",
        applyFont="1",
        applyAlignment="1",
    )
    etree.SubElement(made, f"{{{MAIN}}}alignment", vertical="top", wrapText="1")
    return len(formats) - 1
