"""What an agent writes down of steps that leave its view, and what an opening shows of it."""

from datetime import UTC, datetime

import pytest

from dobby.engine.findings import checked, read_findings
from dobby.engine.stand_of_work import findings
from dobby.store.tables import NoteKind, NoteRow


@pytest.mark.parametrize(
    ("said", "stays", "refs"),
    [
        ("104 buses, sources 2 and 4.", "104 buses, sources 2 and 4.", ["source 2", "source 4"]),
        (
            "104 buses [sources 2, 4 and 9]",
            "104 buses source 2 and source 4",
            ["source 2", "source 4"],
        ),
        ("104 buses, source 2 & r41", "104 buses, source 2 & r41", ["source 2", "r41"]),
        ("Source 2 and 4,500 pens", "Source 2 and 4,500 pens", ["source 2"]),
        ("104 buses [source 9]", "", []),
        ("104 buses", "", []),
    ],
)
def test_a_fact_keeps_the_references_that_exist(said: str, stays: str, refs: list[str]) -> None:
    [found] = read_findings(f"FOUND: {said}")
    known = {"source 2", "source 4", "r41"}
    kept = checked(found, known)
    assert (kept.text if kept else "", kept.refs if kept else []) == (stays, refs)


def note(kind: NoteKind, text: str, through: int, round_number: int = 1) -> NoteRow:
    return NoteRow(
        job_id="job_1", strand_id="str_1", kind=kind, text=text, through_position=through,
        round=round_number, refs=[], created_at=datetime(2026, 12, 31, tzinfo=UTC),
    )  # fmt: skip


def test_what_was_open_does_not_come_back_when_it_wrote_down_more() -> None:
    rows = [
        note(NoteKind.OPEN, "The price", 10),
        note(NoteKind.NEXT, "Open the offer", 10),
        note(NoteKind.FOUND, "The price is 4 [r41]", 20),
    ]
    assert findings(rows, 1) == ["- Found: The price is 4 [r41]"]
    assert findings(rows[:2], 1) == ["- Open: The price", "- Next: Open the offer"]


def test_what_was_found_holds_in_the_next_round_and_what_was_planned_does_not() -> None:
    rows = [
        note(NoteKind.FOUND, "The price is 4 [r41]", 10),
        note(NoteKind.FAILED, "The archive is behind a sign-in", 10),
        note(NoteKind.NEXT, "Write the table", 10),
        note(NoteKind.OPEN, "The date", 30, round_number=2),
    ]
    assert findings(rows, 2) == [
        "- Found in round 1: The price is 4 [r41]",
        "- Did not work in round 1: The archive is behind a sign-in",
        "- Open: The date",
    ]
