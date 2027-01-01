"""Which findings are one cause, and who can settle it. Read off the state of the records."""

from typing import Any

import pytest

from dobby.checks.causes import Settles, State, are_one_cause
from dobby.checks.registry import Checker
from dobby.contract import CheckStatus

from .left import AboutAFile, AboutALine, AboutPermission, Left, SecondOpinion

DATE, PRICE = "autumn 2031", "410 euros a day"
FAILED, NOT_POSSIBLE = CheckStatus.FAILED, CheckStatus.COULD_NOT_RUN


def test_findings_about_one_sentence_are_one_cause() -> None:
    left = Left()
    for words in (DATE, "opens in autumn 2031", "in autumn 2031, as the company", DATE):
        left.check(words=words)
    left.check(words=PRICE)
    assert [len(each.checks) for each in left.now().causes] == [4, 1]


def test_an_unmet_line_belongs_to_the_words_that_break_it() -> None:
    left = Left()
    left.check(words=DATE)
    left.check(of=AboutALine(), words="opens in autumn 2031")
    [cause] = left.now().causes
    assert len(cause.checks) == 2


def test_what_follows_from_a_statement_is_one_with_it_and_siblings_are_not() -> None:
    left = Left()
    price = left.claim(1)
    left.claim(2, price)
    left.claim(3, price)
    for number in (2, 3):
        left.check(about=[f"claim:{number}"])
    assert len(left.now().causes) == 2
    left.check(about=["claim:1"])
    assert len(left.now().causes) == 1


def test_a_shared_fact_joins_and_the_same_file_does_not() -> None:
    left = Left("One", "Two")
    left.check(file=0, about=["fact:price"])
    left.check(file=1, about=["fact:price"])
    left.check(file=1)
    assert [len(each.checks) for each in left.now().causes] == [2, 1]


def test_what_only_has_to_be_made_is_one_however_much_it_is() -> None:
    left = Left("One", "Two", "Three")
    for number in range(31):
        left.check(CheckStatus.NOT_RUN, file=number % 3, ran_at=None)
    for number in range(4):
        left.check(CheckStatus.STALE, file=number % 3)
    [cause] = left.now().causes
    assert (cause.state, len(cause.checks), cause.settles) == (State.UNMADE, 35, Settles.DOBBY)


def test_a_file_that_was_never_written_is_one_cause_with_all_its_checks() -> None:
    """That it does not open says no more than that it is not there."""

    class Opens(AboutAFile):
        proves_useful = True

    left = Left()
    left.versions = {}
    left.check(of=Opens())
    left.check(NOT_POSSIBLE)
    assert [each.state for each in left.now().causes] == [State.UNWRITTEN]


@pytest.mark.parametrize(
    ("status", "checker", "row", "state", "settles"),
    [
        (FAILED, AboutAFile(), {}, State.FAILED, Settles.DOBBY),
        (FAILED, AboutAFile(), {"objection": "The table needs it."}, State.LEFT, Settles.PERSON),
        (FAILED, AboutAFile(), {"accepted_in": 1}, State.LEFT, Settles.PERSON),
        (FAILED, AboutPermission(), {}, State.THEIRS, Settles.PERSON),
        (NOT_POSSIBLE, AboutPermission(), {}, State.THEIRS, Settles.PERSON),
        (NOT_POSSIBLE, AboutAFile(), {"judged_again": True}, State.TWO_READINGS, Settles.PERSON),
        (NOT_POSSIBLE, AboutAFile(), {"lacks": ["numpy"]}, State.MISSING, Settles.PERSON),
        (NOT_POSSIBLE, AboutAFile(), {}, State.UNMADE, Settles.DOBBY),
        (NOT_POSSIBLE, AboutAFile(), {"own_fault": True}, State.UNMADE, Settles.DOBBY),
        (NOT_POSSIBLE, AboutALine(), {"own_fault": True}, State.UNJUDGED, Settles.PERSON),
        (NOT_POSSIBLE, SecondOpinion(), {"own_fault": True}, State.NO_SECOND_OPINION,
         Settles.NOBODY),
        (CheckStatus.NOT_RUN, AboutPermission(), {}, State.UNMADE, Settles.DOBBY),
        (CheckStatus.STALE, AboutAFile(), {}, State.UNMADE, Settles.DOBBY),
    ],
)  # fmt: skip
def test_the_record_says_who_settles_it(
    status: CheckStatus, checker: Checker, row: dict[str, Any], state: State, settles: Settles
) -> None:
    left = Left()
    left.check(status, of=checker, **row)
    [cause] = left.now().causes
    assert (cause.state, cause.settles) == (state, settles)


def test_a_finding_that_stood_before_the_round_is_for_the_person() -> None:
    left = Left()
    row = left.check()
    left.rows["found_before"] = {row.id: row.summary}
    assert left.now().causes[0].state == State.LEFT
    left.rows["found_before"] = {row.id: "Something else."}
    assert left.now().causes[0].state == State.FAILED


def test_the_report_on_all_the_work_is_no_reason_for_one_finding() -> None:
    left = Left()
    left.rows["report"] = "I compared both offers."
    left.check(objection="I compared both offers.")
    assert left.now().causes[0].state == State.FAILED


def test_an_old_finding_that_points_nowhere_is_a_fault_of_dobby() -> None:
    left = Left()
    left.check(
        NOT_POSSIBLE,
        of=SecondOpinion(),
        summary="The reviewer objected, but pointed to words that are not in the file: “x”",
    )
    assert left.now().causes[0].state == State.NO_SECOND_OPINION


def test_nobody_accepts_a_fault_under_the_words_that_a_package_is_missing() -> None:
    left = Left()
    missing = [left.check(NOT_POSSIBLE, lacks=["numpy"]).id for _ in range(2)]
    wrong = left.check()
    found = left.now().causes
    assert are_one_cause(found, missing)
    assert not are_one_cause(found, [missing[0], wrong.id])
