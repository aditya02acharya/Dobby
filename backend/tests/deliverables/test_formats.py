"""Names that are safe to store, to send and to save anywhere."""

import pytest

from dobby.contract import DeliverableKind
from dobby.deliverables.formats import safe_filename


@pytest.mark.parametrize(
    ("wanted", "name"),
    [
        ("report.md", "report.md"),
        ("../../etc/passwd.txt", "passwd.txt"),
        ("Übersicht 2026.md", "Übersicht 2026.md"),
        ("a\r\nSet-Cookie: x.md", "a Set-Cookie x.md"),
        ("gpj\u202e.exe.md", "gpj .exe.md"),
    ],
)
def test_names(wanted: str, name: str) -> None:
    assert safe_filename(wanted) == name


@pytest.mark.parametrize("wanted", ["", "...", "con.txt", "/", "x" * 400 + ".md"])
def test_every_name_is_usable(wanted: str) -> None:
    name = safe_filename(wanted, DeliverableKind.DOCUMENT)

    assert name.strip(". ")
    assert not name.lower().startswith("con.")
    assert len(name.encode()) <= 255


def test_the_kind_gives_the_ending() -> None:
    assert safe_filename("Costs", DeliverableKind.SPREADSHEET) == "Costs.xlsx"
    assert safe_filename("Letter", DeliverableKind.DOCUMENT) == "Letter.md"
