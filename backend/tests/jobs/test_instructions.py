"""What an instruction still counts for, from the rows alone."""

from typing import Any

import pytest

from dobby.contract import ClauseOrigin, CommandKind, CommandStatus, CommandTiming, Standing
from dobby.jobs.instructions import for_last_check, in_view, lines_of, standing
from dobby.store.tables import ClauseRow, CommandRow
from tests.support.rows import MOMENT


def said(text: str, number: int = 1, **more: Any) -> CommandRow:
    values: dict[str, Any] = {"status": CommandStatus.APPLIED, "kind": CommandKind.STEER} | more
    return CommandRow(
        id=f"cmd_{number}",
        job_id="job",
        number=number,
        timing=CommandTiming.AFTER_STEP,
        text=text,
        by="Ann",
        at=MOMENT,
        **values,
    )


def line(words: str, command: CommandRow, number: int = 1, **more: Any) -> ClauseRow:
    values: dict[str, Any] = {"origin": ClauseOrigin.CONFIRMED, "text": words} | more
    return ClauseRow(job_id="job", number=number, words=words, command_id=command.id, **values)


def changed(number: int, command: CommandRow, words: str) -> ClauseRow:
    later = {"command_id": command.id, "words": words, "suggestion": ""}
    return ClauseRow(
        job_id="job", number=number, text="In English", origin=ClauseOrigin.READ, changed_by=[later]
    )


def test_an_instruction_is_in_force_until_a_person_ends_it():
    word = said("Also list the depots.")
    assert standing(word, []) == Standing.IN_FORCE
    assert standing(said("x", covered_by="Ann"), []) == Standing.COVERED
    gone = said("x", covered_by="Ann", withdrawn_at=MOMENT, status=CommandStatus.WITHDRAWN)
    assert standing(gone, []) == Standing.WITHDRAWN


@pytest.mark.parametrize(
    ("text", "words", "origin", "expected"),
    [
        ("Also list the depots.", ["list the depots"], ClauseOrigin.CONFIRMED, Standing.COVERED),
        ("Also list the depots.", ["list the depots"], ClauseOrigin.READ, Standing.IN_FORCE),
        (
            "List the depots. Write it in French.",
            ["List the depots"],
            ClauseOrigin.CONFIRMED,
            Standing.IN_FORCE,
        ),
        (
            "List the depots. Write it in French.",
            ["List the depots", "Write it in French"],
            ClauseOrigin.WRITTEN,
            Standing.COVERED,
        ),
        # One word more or less is a way of speaking, unless it is a figure or a "not".
        ("List the depots, 12.", ["List the depots"], ClauseOrigin.CONFIRMED, Standing.IN_FORCE),
        ("Never list the depots.", ["list the depots"], ClauseOrigin.CONFIRMED, Standing.IN_FORCE),
    ],
)
def test_lines_stand_in_for_words_only_when_a_person_agreed_to_all_of_them(
    text, words, origin, expected
):
    word = said(text)
    lines = [line(each, word, n, origin=origin) for n, each in enumerate(words, start=1)]
    assert standing(word, lines) == expected
    assert lines_of(word, lines) == list(range(1, len(lines) + 1))
    assert bool(in_view([word], lines)) == (expected == Standing.IN_FORCE)


def test_the_last_check_asks_about_this_round_and_about_what_no_line_says():
    of_now = said("Shorter.", 1, round=3)
    in_lines = said("Also list the depots. In French.", 2)
    in_no_line = said("Mention the river. And the bridge.", 3)
    gone = said("Drop it.", 4, withdrawn_at=MOMENT, status=CommandStatus.WITHDRAWN)
    unread = said("Wait.", 5, status=CommandStatus.RECEIVED, round=3)
    paused = said("", 6, kind=CommandKind.PAUSE, round=3)
    lines = [
        line("list the depots", in_lines, origin=ClauseOrigin.READ),
        changed(2, in_lines, "In French"),
        line("Mention the river", in_no_line, 3),
    ]
    commands = [of_now, in_lines, in_no_line, gone, unread, paused]
    [asked] = for_last_check(commands, lines, 3)
    assert [each.number for each in asked] == [1, 3]


def test_the_last_check_leaves_none_out_and_asks_about_ten_at_once():
    commands = [said(f"Point {n} matters.", n) for n in range(1, 61)]
    groups = for_last_check(commands, [], 2)
    assert [len(group) for group in groups] == [10] * 6
    assert [each.number for group in groups for each in group] == list(range(1, 61))
