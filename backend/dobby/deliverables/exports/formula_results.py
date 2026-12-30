"""Stores the results of formulas in a workbook that has only the formulas."""

from collections.abc import Mapping
from typing import Any

from lxml import etree  # ty: ignore[missing-module-member] (it is compiled)

from .packages import Package, read_package, read_xml, write_package, write_xml
from .workbook import MAIN, REL, WORKBOOK, WORKBOOK_RELS


def with_results(data: bytes, results: Mapping[str, str | float | bool | None]) -> bytes:
    """Store the calculated value beside each formula that has none, by cell: `Costs!B4`.

    Programs that write workbooks leave them out. Office calculates them on opening, but previews,
    phones and other programs show an empty cell instead.
    """
    files = read_package(data)
    for name, path in _sheet_paths(files).items():
        root = read_xml(files[path])
        changed = False
        for cell in root.iter(f"{{{MAIN}}}c"):
            if cell.find(f"{{{MAIN}}}f") is None:
                continue
            value = results.get(f"{name}!{cell.get('r')}")
            kept = cell.find(f"{{{MAIN}}}v")
            if value is None or (kept is not None and kept.text):
                continue
            kept = kept if kept is not None else etree.SubElement(cell, f"{{{MAIN}}}v")
            _store(cell, kept, value)
            changed = True
        if changed:
            files[path] = write_xml(root)
    return write_package(files)


def without_results(data: bytes) -> bool:
    """Whether a formula has no stored result."""
    files = read_package(data)
    return any(
        cell.find(f"{{{MAIN}}}f") is not None and not cell.findtext(f"{{{MAIN}}}v")
        for path in _sheet_paths(files).values()
        for cell in read_xml(files[path]).iter(f"{{{MAIN}}}c")
    )


def _store(cell: Any, holder: Any, value: str | float | bool) -> None:
    match value:
        case bool():
            cell.set("t", "b")
            holder.text = str(int(value))
        case str():
            cell.set("t", "e" if value.startswith("#") else "str")
            holder.text = value
        case _:
            cell.attrib.pop("t", None)
            holder.text = repr(value)


def _sheet_paths(files: Package) -> dict[str, str]:
    if WORKBOOK not in files or WORKBOOK_RELS not in files:
        return {}  # some programs name them otherwise
    targets = {
        relation.get("Id"): relation.get("Target") for relation in read_xml(files[WORKBOOK_RELS])
    }
    paths = {}
    for sheet in read_xml(files[WORKBOOK]).iter(f"{{{MAIN}}}sheet"):
        target = targets.get(sheet.get(f"{{{REL}}}id"), "")
        path = target.removeprefix("/") if target.startswith("/") else f"xl/{target}"
        if path in files:
            paths[sheet.get("name")] = path
    return paths
