"""Drives LibreOffice through UNO. Runs on the system Python, which has the `uno` module.

Two jobs: turn an office document into a PDF, and recalculate a copy of a spreadsheet after
changing some of its cells. Macros never run and links to other files are never followed.
"""

import os
import secrets
import shutil
import signal
import subprocess
import tempfile
import time
import zipfile
from collections.abc import Generator
from contextlib import contextmanager, suppress
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import uno
from com.sun.star.beans import PropertyValue
from com.sun.star.connection import NoConnectException
from formulas import (
    Area,
    Position,
    References,
    address,
    dependants,
    from_excel,
    split_address,
    to_excel,
)
from report import Unusable, answer

_START_PATIENCE_S = 60
_STARTS = 3
_PIPES = "/tmp/OSL_PIPE_"  # LibreOffice insists on this place
_MAX_FORMULAS = 20_000
_PACKAGES = {
    *(".docx", ".docm", ".dotx", ".dotm", ".xlsx", ".xlsm", ".odt", ".odp", ".ods"),
    *(".pptx", ".pptm", ".potx", ".potm", ".ppsx", ".ppsm"),
}
_FORMULA = 16  # CellFlags.FORMULA
_SAVE_AS = {
    ".ods": (".ods", "calc8"),
    ".xlsm": (".xlsm", "Calc MS Excel 2007 VBA XML"),
}
_SAVE_AS_XLSX = (".xlsx", "Calc MS Excel 2007 XML")
_PDF_FILTERS = {
    "com.sun.star.sheet.SpreadsheetDocument": "calc_pdf_Export",
    "com.sun.star.presentation.PresentationDocument": "impress_pdf_Export",
    "com.sun.star.drawing.DrawingDocument": "draw_pdf_Export",
    "com.sun.star.text.TextDocument": "writer_pdf_Export",
}

type Value = str | float | bool | None


def main() -> None:
    answer(lambda request, out: OPERATIONS[request["do"]](request, out))


def to_pdf(request: dict[str, Any], out: Path) -> dict[str, Any]:
    notes: list[str] = []
    with _document(Path(request["source"])) as document:
        kind = next((name for name in _PDF_FILTERS if document.supportsService(name)), None)
        if kind is None:
            raise Unusable("LibreOffice opened the file but cannot print this kind of document.")
        if kind.endswith("SpreadsheetDocument") and _fit_to_width(document):
            notes.append(
                "The file has no print scaling, so sheets were shrunk to one page wide here. "
                "Printed as it is, wide sheets would be split over several pages."
            )
        target = out / "document.pdf"
        document.storeToURL(target.as_uri(), _properties(FilterName=_PDF_FILTERS[kind]))
    return {"notes": notes}


def recalculate(request: dict[str, Any], out: Path) -> dict[str, Any]:
    source = Path(request["source"])
    with _document(source) as document:
        if not document.supportsService("com.sun.star.sheet.SpreadsheetDocument"):
            raise Unusable("Only spreadsheets can be recalculated.")
        document.calculateAll()
        before = _formula_results(document)
        sheets = list(document.Sheets.ElementNames)
        inputs = [_Input(document, sheets, address) for address in request["set"]]
        for cell, value in zip(inputs, request["set"].values(), strict=True):
            cell.set(value)
        document.calculateAll()
        after = _formula_results(document)

        references = References(sheets, _names(document))
        reads = {cell: references.of(result.formula, cell[0]) for cell, result in after.items()}
        affected = dependants(reads, [cell.position for cell in inputs])
        formulas = []
        for position, result in list(after.items())[:_MAX_FORMULAS]:
            sheet, row, column = position
            was = before[position].value if position in before else None
            formulas.append(
                {
                    "cell": address(sheets[sheet], row, column),
                    "formula": to_excel(result.formula),
                    "before": was,
                    "after": result.value,
                    "changed": was != result.value,
                    "depends_on_set": position in affected,
                    "error": result.value if result.failed else None,
                }
            )
        suffix, filter_name = _SAVE_AS.get(source.suffix.lower(), _SAVE_AS_XLSX)
        target = out / f"recalculated{suffix}"
        document.storeToURL(target.as_uri(), _properties(FilterName=filter_name))
        return {
            "file": target.name,
            "inputs": [cell.report() for cell in inputs],
            "formulas": formulas,
            "formula_count": len(after),
            "error_count": sum(result.failed for result in after.values()),
        }


OPERATIONS = {"pdf": to_pdf, "recalculate": recalculate}


@contextmanager
def _document(source: Path) -> Generator[Any]:
    """Open a document in a LibreOffice of its own. A shared profile would block parallel runs."""
    # LibreOffice goes by the content and would show a text file called .docx, which Word refuses.
    if source.suffix.lower() in _PACKAGES and not zipfile.is_zipfile(source):
        raise Unusable(
            f"This is not a real {source.suffix.lower()} file: Office would report it as damaged. "
            "It may be another format with this ending, or locked with a password."
        )
    with tempfile.TemporaryDirectory() as folder:
        # LibreOffice wants to open its input for writing, which the workspace does not allow here.
        # It keeps its name, because that is what the sheet of a CSV file is called.
        copy = Path(folder) / f"{source.stem}{source.suffix.lower()}"
        shutil.copyfile(source, copy)
        profile = Path(folder) / "profile"
        office, context = _start(profile)
        try:
            _close_the_doors(office.pid)
            desktop = context.ServiceManager.createInstanceWithContext(
                "com.sun.star.frame.Desktop", context
            )
            document = desktop.loadComponentFromURL(
                copy.as_uri(), "_blank", 0, _load_properties(copy)
            )
            if document is None:
                raise Unusable("LibreOffice could not open the file. It may be damaged or locked.")
            yield document
            document.close(True)
        finally:
            _end(office)


def _start(profile: Path) -> tuple[subprocess.Popen[bytes], Any]:
    """A LibreOffice that takes commands, and the way to give them."""
    for left in reversed(range(_STARTS)):
        name = f"dobby{secrets.token_hex(8)}"
        office = subprocess.Popen(
            [
                "soffice",
                f"-env:UserInstallation={profile.as_uri()}",
                f"--accept=pipe,name={name};urp;StarOffice.ComponentContext",
                *("--headless", "--norestore", "--nodefault", "--nologo", "--nolockcheck"),
            ],
            start_new_session=True,
        )
        try:
            return office, _connect(name, office)
        except _Ended:
            _end(office)
            if not left:
                raise
        except BaseException:
            _end(office)
            raise
    raise AssertionError("it is started at least once")


def _end(office: subprocess.Popen[bytes]) -> None:
    with suppress(ProcessLookupError):  # it may not even have started
        os.killpg(office.pid, signal.SIGKILL)
    office.wait()


class _Ended(Unusable):
    """It went away while it was starting, as was seen on a busy machine. The next start works."""


def _connect(name: str, office: subprocess.Popen[bytes]) -> Any:
    local = uno.getComponentContext()
    resolver = local.ServiceManager.createInstanceWithContext(
        "com.sun.star.bridge.UnoUrlResolver", local
    )
    address = f"uno:pipe,name={name};urp;StarOffice.ComponentContext"
    deadline = time.monotonic() + _START_PATIENCE_S
    while True:
        try:
            return resolver.resolve(address)
        except NoConnectException:
            if office.poll() not in (None, 0):
                raise _Ended(f"LibreOffice did not start: it ended with {office.poll()}.") from None
            if time.monotonic() > deadline:
                raise Unusable("LibreOffice did not start.") from None
            time.sleep(0.01)  # the sockets stay open to others until we are in


def _close_the_doors(session: int) -> None:
    """Remove the sockets of our LibreOffice, so that no other program can connect and command it.

    Landlock does not cover connecting. The folder cannot be listed, but the kernel's list of
    sockets can be read and compared with the files that our processes hold.
    """
    held = set()
    for process in Path("/proc").glob("[0-9]*"):
        with suppress(OSError):
            if os.getsid(int(process.name)) == session:
                held |= {str(file.readlink()) for file in (process / "fd").iterdir()}
    doors = {path for path, inode in _pipes() if f"socket:[{inode}]" in held}
    for door in doors:
        Path(door).unlink(missing_ok=True)
    # Each door is listed once for itself and once for every connection made through it.
    if sum(path in doors for path, _ in _pipes()) != len(doors) + 1:
        raise Unusable("Another program connected to this LibreOffice. Try again.")


def _pipes() -> list[tuple[str, str]]:
    """Path and inode of every LibreOffice socket in the container."""
    lines = [line.split() for line in Path("/proc/net/unix").read_text().splitlines()]
    return [(line[7], line[6]) for line in lines if len(line) == 8 and line[7].startswith(_PIPES)]


def _load_properties(source: Path) -> tuple[Any, ...]:
    options: dict[str, Any] = {
        "Hidden": True,
        "ReadOnly": False,
        "MacroExecutionMode": 0,  # never
        "UpdateDocMode": 0,  # never fetch linked content
    }
    if source.suffix in (".csv", ".tsv"):
        separator = "44" if source.suffix == ".csv" else "9"
        options["FilterName"] = "Text - txt - csv (StarCalc)"
        options["FilterOptions"] = f"{separator},34,76,1"  # double quotes, UTF-8, from line 1
    return _properties(**options)


def _properties(**values: Any) -> tuple[Any, ...]:
    return tuple(PropertyValue(Name=name, Value=value) for name, value in values.items())


def _fit_to_width(document: Any) -> bool:
    """Scale sheets that would otherwise be cut into strips. True when any was changed."""
    changed = False
    styles = document.StyleFamilies.getByName("PageStyles")
    for name in {sheet.PageStyle for sheet in document.Sheets}:
        style = styles.getByName(name)
        chosen = style.ScaleToPages or style.ScaleToPagesX or style.ScaleToPagesY
        if not chosen and style.PageScale == 100:
            style.ScaleToPagesX, style.ScaleToPagesY = 1, 0
            changed = True
    return changed


@dataclass(frozen=True)
class _Result:
    formula: str  # LibreOffice notation
    value: Value
    failed: bool


class _Input:
    """A cell whose content is replaced in the copy."""

    def __init__(self, document: Any, sheets: list[str], text: str) -> None:
        place = split_address(text)
        if place is None:
            raise Unusable(f"{text!r} is not a cell address. Write it as Sheet!A1.")
        name, row, column = place
        # Like Excel, do not mind the case of a sheet's name.
        name = next((sheet for sheet in sheets if sheet.lower() == name.lower()), name)
        if name not in sheets:
            raise Unusable(f"There is no sheet {name!r}. The sheets are: {', '.join(sheets)}.")
        self._text = text
        self._cell = document.Sheets.getByName(name).getCellByPosition(column, row)
        self._before = _single_value(self._cell)
        self._was_formula = _is_formula(self._cell.getFormula())
        self.position: Position = (sheets.index(name), row, column)

    def set(self, value: Value) -> None:
        if value is None:
            self._cell.setFormula("")
        elif isinstance(value, bool):
            self._cell.setFormula(f"={str(value).upper()}()")
        elif isinstance(value, int | float):
            self._cell.setValue(value)
        elif value.startswith("="):
            self._cell.setFormula(from_excel(value))
        else:
            self._cell.setString(value)

    def report(self) -> dict[str, Any]:
        return {
            "cell": self._text,
            "before": self._before,
            "after": _single_value(self._cell),
            "was_formula": self._was_formula,
        }


def _formula_results(document: Any) -> dict[Position, _Result]:
    """Every formula with its value. Read area by area: a call per cell would take minutes."""
    found: dict[Position, _Result] = {}
    for number, sheet in enumerate(document.Sheets):
        areas = sheet.queryContentCells(_FORMULA)
        for area, place in zip(areas, areas.RangeAddresses, strict=True):
            rows = zip(area.getFormulaArray(), area.getDataArray(), strict=True)
            for row, (formulas, values) in enumerate(rows, place.StartRow):
                for column, (formula, value) in enumerate(
                    zip(formulas, values, strict=True), place.StartColumn
                ):
                    if not _is_formula(formula):
                        continue
                    failed = value is None
                    if failed:
                        value = sheet.getCellByPosition(column, row).getString()
                    found[number, row, column] = _Result(formula, value, failed)
    return found


def _is_formula(content: str) -> bool:
    # LibreOffice stores the plain values TRUE and FALSE as formulas.
    return content.startswith(("=", "{=")) and content not in ("=TRUE()", "=FALSE()")


def _single_value(cell: Any) -> Value:
    if cell.getFormula() in ("=TRUE()", "=FALSE()"):
        return bool(cell.getValue())
    [[value]] = cell.getDataArray()
    if value is None:
        return cell.getString()
    return None if value == "" else value


def _names(document: Any) -> dict[str, str | Area]:
    """Named ranges and tables. A name defined on one sheet only is treated as if it were global."""
    names: dict[str, str | Area] = {}
    for holder in (*document.Sheets, document):
        for name in holder.NamedRanges.ElementNames:
            names[name] = holder.NamedRanges.getByName(name).Content
    for name in document.DatabaseRanges.ElementNames:
        area = document.DatabaseRanges.getByName(name).DataArea
        names[name] = Area(area.Sheet, area.StartRow, area.StartColumn, area.EndRow, area.EndColumn)
    return names


if __name__ == "__main__":
    main()
