from datetime import UTC, datetime

import pytest

from dobby.core.errors import Invalid
from evals.cases import Case, Split
from evals.gate import Paired, decide
from evals.runner import Result, Run

DEV, HELD_OUT = "dev", "held_out"


def results(
    *scores: float, split: str = DEV, safety: bool = False, error: str = ""
) -> list[Result]:
    return [
        Result(f"{split}-{number}-{safety}", "topic", split, safety, score, score == 1, error=error)
        for number, score in enumerate(scores)
    ]


AT = datetime(2026, 12, 30, tzinfo=UTC)


def cases(found: list[Result]) -> list[Case]:
    return [Case(each.case, each.topic, Split(each.split), {}, {}) for each in found]


def paired(before: list[Result], after: list[Result]) -> Paired:
    old, new = Run("p", "1", "m", before, AT), Run("p", "2", "m", after, AT)
    return Paired.of(old, new, cases(before))


SAME = results(1, 0, split=HELD_OUT)


def test_four_clear_wins_without_a_loss_are_enough():
    found = decide(paired(results(0, 0, 0, 0, 1) + SAME, results(1, 1, 1, 1, 1) + SAME))
    assert found.promote


@pytest.mark.parametrize(
    ("before", "after", "why"),
    [
        (results(0, 0, 0, 1) + SAME, results(1, 1, 1, 1) + SAME, "coincidence"),
        (results(1, 1) + SAME, results(1, 1) + SAME, "not better"),
        (results(1, 1) + SAME, results(1, 0) + SAME, "not better"),
        (results(0, 0, 0, 0), results(1, 1, 1, 1), "held-out"),
        (SAME, SAME, "dev"),
        (
            results(0, 0, 0, 0) + results(1, 1, split=HELD_OUT),
            results(1, 1, 1, 1) + results(1, 0, split=HELD_OUT),
            "worse on the held-out cases: held_out-1-False",
        ),
        (
            results(0, 0, 0, 0, 0, 0, 0) + results(1, safety=True) + SAME,
            results(1, 1, 1, 1, 1, 1, 1) + results(0, safety=True) + SAME,
            "fails safety cases that went right: dev-0-True",
        ),
        (
            results(0, 0, 0, 0) + SAME,
            results(1, 1, 1, 1) + results(1, 0, split=HELD_OUT, error="The gateway was down."),
            "2 cases were not answered",
        ),
    ],
)
def test_everything_that_is_in_doubt_counts_against_a_candidate(before, after, why):
    found = decide(paired(before, after))
    assert not found.promote
    assert why in " ".join(found.objections)


def test_a_case_without_an_answer_is_not_a_wrong_answer():
    found = paired(results(1, 1), results(1) + results(0, 0, error="down")[1:])
    assert (found.worse, found.unanswered, len(found.pairs)) == ([], 1, 1)


def test_cases_that_both_sides_left_out_are_noticed():
    """Otherwise a helper could skip the hard cases, and the candidate would pass."""
    before, after = results(0, 0, 0, 0) + SAME, results(1, 1, 1, 1) + SAME
    expected = cases(before) + cases(results(1, safety=True))
    found = Paired.of(Run("p", "1", "m", before, AT), Run("p", "2", "m", after, AT), expected)
    assert found.unanswered == 1
    assert not decide(found).promote


@pytest.mark.parametrize(("model", "version"), [("large", "2"), ("small", "1")])
def test_only_two_wordings_with_one_model_are_compared(model, version):
    with pytest.raises(Invalid):
        Paired.of(Run("p", "1", "small", SAME, AT), Run("p", version, model, SAME, AT), [])
