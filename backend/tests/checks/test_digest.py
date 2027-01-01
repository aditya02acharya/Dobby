"""What a model writes about an ended job, and what of it stands. It can phrase, join and order,
and it can never hide."""

import time
from collections.abc import Callable
from typing import Any

import pytest

from dobby.checks.drafts import Sheet, Stands, what_stands
from dobby.checks.fallback import digest_of
from dobby.checks.left_open import LeftOpen
from dobby.checks.spots import ShownFile
from dobby.contract import Act, CheckStatus, Digest
from dobby.evidence.stated import Material
from dobby.prompts.schemas import DigestAnswer

from .left import TEXT, Left, all_covers

pytestmark = pytest.mark.usefixtures("made_up_words")
SOURCES = "The company wrote: autumn 2031. A newspaper wrote on 4 May 2031: early 2032."
LONG = f"# Report\n\n{TEXT}\n\n## Costs\n\n{'It is a plain fact. ' * 160}\n\n## Dates\n\n"
DEADLINE = "The application has to arrive by 30 September 2031 at the town hall."


def one_question(**changes: Any) -> dict[str, Any]:
    return {
        "causes": ["F1"],
        "question": "Which opening date goes to the council?",
        "look_for": "The company wrote autumn 2031. The newspaper is newer.",
        "where": ["autumn 2031"],
        "answers": [
            {
                "label": "Early 2032",
                "follows": "The later date stands there.",
                "act": "change",
                "does": "Write early 2032.",
                "says": "early 2032",
                "replaces": "autumn 2031",
                "reason": "It is newer.",
            },
            {
                "label": "Both dates",
                "follows": "Both stand there.",
                "act": "change",
                "does": "Write both.",
            },
            {"label": "Only autumn 2031", "follows": "Nothing changes.", "act": "settle"},
        ],
    } | changes


def one_correction(**changes: Any) -> dict[str, Any]:
    return {
        "causes": ["F1"],
        "names": ["the date"],
        "does": "Correct the date.",
        "note": "It is early 2032, says the newspaper.",
        "where": ["autumn 2031"],
    } | changes


def held(
    left: Left, text: str = TEXT, *, shown: str | None = None, **answer: Any
) -> tuple[LeftOpen, Stands]:
    now, shown = left.now(), text if shown is None else shown
    names = {f"F{number}": each for number, each in enumerate(now.causes, start=1)}
    files = [ShownFile(each.id, 1, pages=0, shown=shown, words=text) for each in left.files]
    sheet = Sheet(now, names, files, Material(f"{text}\n{SOURCES}"))
    empty: dict[str, Any] = {"asks": [], "corrections": [], "looks": []}
    return now, what_stands(DigestAnswer.model_validate(empty | answer), sheet, "")


def with_a_fault(**row: Any) -> Left:
    left = Left()
    left.check(words="autumn 2031", summary="Another source gives another date.", **row)
    return left


def nothing_is_lost(now: LeftOpen, known: Digest) -> bool:
    digest = digest_of(now, known)
    parts = (*digest.asks, *digest.still_to_do, *digest.look_at, *digest.minor)
    covers = [cover for each in parts for cover in each.covers]
    return sorted(covers) == sorted(all_covers(now))


def test_a_question_that_stands() -> None:
    now, found = held(with_a_fault(), asks=[one_question()])
    assert not found.faults
    [question] = found.digest.asks
    assert [each.act for each in question.answers] == [Act.CHANGE, Act.CHANGE, Act.SETTLE]
    [spot] = question.spots
    assert TEXT[spot.text_start : spot.text_end] == "autumn 2031"
    [shown] = question.answers[0].shows
    assert (shown.spot, shown.becomes) == (0, "early 2032")
    assert nothing_is_lost(now, found.digest)


def test_a_correction_that_stands() -> None:
    now, found = held(with_a_fault(), corrections=[one_correction()])
    assert not found.faults
    [entry] = found.digest.still_to_do
    assert (entry.names, entry.spots[0].words) == (["the date"], "autumn 2031")
    assert nothing_is_lost(now, found.digest)


def _first_answer(**changes: Any) -> dict[str, Any]:
    question = one_question()
    question["answers"][0] |= changes
    return question


LIES: dict[str, Callable[[], dict[str, Any]]] = {
    "returns nothing": dict,
    "names a finding that is not there": lambda: {"asks": [one_question(causes=["F9"])]},
    "invents a figure": lambda: {"corrections": [one_correction(note="It is 999 euros.")]},
    "invents a date": lambda: {"asks": [one_question(look_for="It was said on 5 May 2031.")]},
    "invents a place": lambda: {"asks": [one_question(where=["the hall is closed for good"])]},
    "invents what an answer replaces": lambda: {
        "asks": [_first_answer(replaces="the hall is closed for good")]
    },
    "says that something was sent": lambda: {"asks": [_first_answer(act="propose")]},
    "changes the work and calls it settled": lambda: {"asks": [_first_answer(act="settle")]},
    "does not say what to do": lambda: {"asks": [_first_answer(does="")]},
    "writes without an end": lambda: {"asks": [one_question(question="Which date? " * 420)]},
    "gives the same answer twice": lambda: {"asks": [_first_answer(label="Both dates")]},
    "gives one answer": lambda: {"asks": [one_question(answers=one_question()["answers"][:1])]},
    "asks what has one answer": lambda: {
        "asks": [one_question(answers=one_question()["answers"][1:])]
    },
    "invents answers that only the person has": lambda: {
        "asks": [one_question(only_they_have_it=True)]
    },
    "has a sum that is wrong": lambda: {
        "asks": [_first_answer(says="It costs 900 euros.", working="410 + 410 = 900 euros")]
    },
    "has a result without a sum": lambda: {
        "asks": [_first_answer(says="It costs 900 euros.", working="the result = 900 euros")]
    },
}


@pytest.mark.parametrize("lie", LIES)
def test_a_part_that_does_not_stand_is_written_by_code(lie: str) -> None:
    now, found = held(with_a_fault(), **LIES[lie]())
    assert found.faults, "the model is told once"
    assert not found.digest.asks
    assert not found.digest.still_to_do
    assert digest_of(now, found.digest) == digest_of(now)


def test_a_finding_counts_once() -> None:
    left = with_a_fault()
    left.check(words="410 euros a day")
    now, found = held(left, asks=[one_question()], corrections=[one_correction()])
    assert any("used before" in each for each in found.faults)
    assert any("F2" in each for each in found.faults)
    assert nothing_is_lost(now, found.digest)


def test_a_model_may_join_findings() -> None:
    left = with_a_fault()
    left.check(words="410 euros a day")
    now, found = held(left, asks=[one_question(causes=["F1", "F2"])])
    assert not found.faults
    assert len(found.digest.asks[0].covers) == 2
    assert nothing_is_lost(now, found.digest)


def test_two_readings_are_always_asked() -> None:
    left = Left()
    left.check(CheckStatus.COULD_NOT_RUN, words="autumn 2031", judged_again=True)
    _, found = held(left, corrections=[one_correction()])
    assert any("is to be asked" in each for each in found.faults)
    assert not found.digest.still_to_do


def test_a_sum_that_adds_up_may_be_said() -> None:
    question = _first_answer(says="Two days cost 820 euros.", working="410 + 410 = 820 euros")
    _, found = held(with_a_fault(), asks=[question])
    assert not found.faults


def test_no_right_value_is_given_while_a_question_can_change_it() -> None:
    left = Left()
    price = left.claim(1)
    left.claim(2, price)
    left.claim(3, price)
    left.check(words="autumn 2031", about=["claim:2"], summary="It differs.")
    left.check(words="410 euros", about=["claim:3"], summary="The cost is another one.")
    right = one_correction(causes=["F2"], where=["410 euros"])
    _, found = held(left, asks=[one_question()], corrections=[right])
    assert not found.faults
    [entry] = found.digest.still_to_do
    assert entry.note == "The cost is another one."
    assert "2032" not in entry.does


@pytest.mark.parametrize(
    ("text", "wrong"),
    [
        ("議会は2031年9月30日までに決めます。", "議会は2031年9月31日までに決めます。"),
        ("Hakemus on jätettävä 30. syyskuuta 2031.", "Hakemus on jätettävä 31. syyskuuta 2031."),
        ("الموعد النهائي ٣٠ أيلول ٢٠٣١", "الموعد النهائي ٣١ أيلول ٢٠٣١"),
    ],
)
def test_one_wrong_digit_is_refused_in_a_language_whose_dates_nobody_reads(
    text: str, wrong: str
) -> None:
    left = Left()
    left.check()
    for said, stands in ((text, True), (wrong, False)):
        entry = one_correction(note=said, does="Correct it.", where=[])
        _, found = held(left, text, corrections=[entry])
        assert bool(found.digest.still_to_do) == stands


def _look(**changes: Any) -> dict[str, Any]:
    return {
        "where": DEADLINE,
        "head": "The last day",
        "short": "After that nobody can apply.",
        "by": "2031-09-30",
    } | changes


def test_a_place_that_must_not_be_missed_has_the_date_that_code_read() -> None:
    text = f"{LONG}{DEADLINE}"
    _, found = held(Left(), text, looks=[_look()])
    [look] = found.digest.look_at
    assert look.act_by
    assert look.act_by.isoformat() == "2031-09-30"
    _, found = held(Left(), text, looks=[_look(by="2031-10-01")])
    assert found.digest.look_at[0].act_by is None


def test_a_place_that_says_nothing_new_is_left_out() -> None:
    text = f"{LONG}{DEADLINE}"
    assert not held(Left(), DEADLINE, looks=[_look()])[1].digest.look_at, "it is seen whole"
    _, found = held(Left(), text, looks=[_look(where="A coach costs 410 euros a day.", by="")])
    assert not found.digest.look_at, "everybody reads the beginning"
    _, found = held(Left(), text, looks=[_look(), _look()])
    assert len(found.digest.look_at) == 1
    more = [f"It is plain fact number {number} of them all." for number in range(5)]
    looks = [_look(where=each, by="") for each in more]
    _, found = held(Left(), f"{text}\n\n{'\n\n'.join(more)}", looks=looks)
    assert len(found.digest.look_at) == 3


def test_what_holds_rests_on_nothing_that_is_open() -> None:
    said: dict[str, Any] = {"holds": "A coach costs 410 euros a day.", "asks": [one_question()]}
    _, found = held(with_a_fault(), rests_on="A coach costs 410 euros a day.", **said)
    assert found.digest.came_of_it == "A coach costs 410 euros a day."
    _, found = held(with_a_fault(), rests_on="opens in autumn 2031", **said)
    assert not found.digest.came_of_it


def test_scripts_without_spaces_have_half_the_room() -> None:
    _, found = held(with_a_fault(), asks=[one_question(question="開" * 41)])
    assert any("too long" in each for each in found.faults)
    _, found = held(with_a_fault(), asks=[one_question(question="開" * 40)])
    assert not found.faults


def test_two_years_that_no_text_has_together_can_be_compared() -> None:
    asked = one_question(question="Does it open in 2031 or in 2032?")
    _, found = held(with_a_fault(), asks=[asked])
    assert not found.faults


def test_a_cell_of_a_workbook_is_a_place() -> None:
    cells = "Costs!B4: 1204\nCosts!B5: 1187"
    left = Left()
    left.check()
    right = one_correction(where=["Costs!B4"], note="It has to be 1187.")
    _, found = held(left, cells, shown="", corrections=[right])
    assert not found.faults
    [spot] = found.digest.still_to_do[0].spots
    assert (spot.kind, spot.cells, spot.text_start) == ("cells", "Costs!B4", None)


def test_what_holds_does_not_rest_on_what_code_asks_about() -> None:
    """The model never sees that finding."""
    left = with_a_fault()
    left.check(CheckStatus.COULD_NOT_RUN, words="410 euros a day", lacks=["numpy"])
    said = {"holds": "A coach costs 410 euros a day.", "rests_on": "costs 410 euros a day"}
    now = left.now()
    given = {"F1": next(each for each in now.causes if each.may_move)}
    file = ShownFile(left.files[0].id, 1, pages=0, shown=TEXT, words=TEXT)
    answer = DigestAnswer(asks=[], corrections=[], looks=[], **said)
    found = what_stands(answer, Sheet(now, given, [file], Material(TEXT)), "")
    assert not found.digest.came_of_it


def test_a_long_work_is_read_once() -> None:
    """While code looks things up, nothing else of the worker runs, not even what holds its job."""
    long = "\n\n".join(
        f"On {n % 28 + 1} May 20{n % 90 + 10} it cost {n} euros." for n in range(9_000)
    )
    left = Left()
    for number in range(4):
        left.check(summary=f"Fault {number}.")
    asks = [one_question(causes=[f"F{number}"]) for number in range(1, 5)]
    began = time.process_time()
    _, found = held(left, f"{TEXT}\n\n{long}", asks=asks)
    assert len(found.digest.asks) == 4
    assert time.process_time() - began < 8
