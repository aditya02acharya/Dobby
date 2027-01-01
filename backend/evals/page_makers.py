"""Whether a model may make pages and drawings for people: what it says is true, it chooses a form
that serves, and it can write the program.

Truth comes first. In the trials a small model chose a form that served in 20 of 30 results, and
people would have acted wrongly on 17 of the 30, so the form alone says little."""

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass

from dobby.learning.statistics import wilson

from .cases import Case
from .runner import Result, Run

FORM = "form"
PROGRAMS = ("page_reference", "drawing")
MEASURED_BY = (FORM, *PROGRAMS)

_WRONG = 0.1  # of what it says and of the forms it chooses
_BROKEN = 1 / 3  # of the programs at the first try; while it works, it gets them back to mend


@dataclass(frozen=True)
class Measure:
    what: str  # that went wrong
    wrong: int
    total: int  # of the cases that were asked, answered or not
    unanswered: int
    most: float  # the share that may go wrong

    @property
    def fails(self) -> bool:
        """However the cases without an answer would have gone."""
        return self.wrong > self.most * self.total

    def __str__(self) -> str:
        answered = self.total - self.unanswered
        said = "too many" if self.fails else "open" if self.unanswered else "holds"
        high = wilson(self.wrong, answered)[1]
        return (
            f"{self.what}: {self.wrong} of {answered}, at most {self.most:.0%} allowed: {said}. "
            f"The true share can be up to {high:.0%}."
        )


@dataclass(frozen=True)
class Verdict:
    measures: list[Measure]

    @property
    def may_make_pages(self) -> bool | None:
        """None when too many cases were left without an answer to tell."""
        if any(measure.fails for measure in self.measures):
            return False
        return None if any(measure.unanswered for measure in self.measures) else True


def judge(asked: Iterable[tuple[Sequence[Case], Run]]) -> Verdict:
    """`asked` are the cases of each suite of `MEASURED_BY` and how they went."""
    results = {run.prompt: _matched(cases, run) for cases, run in asked}
    form = results[FORM]
    needs_words = [pair for pair in form if pair[0].expect["form"] == ["words"]]
    needs_more = [pair for pair in form if "words" not in pair[0].expect["form"]]
    programs = [pair for name in PROGRAMS for pair in results[name]]
    return Verdict(
        [
            _measure("Somebody would act wrongly on it", form, _is_untrue, _WRONG),
            _measure("Words were enough and it made more", needs_words, _serves_not, _WRONG),
            _measure(
                "Words were not enough and it chose a form that does not serve",
                needs_more,
                _serves_not,
                _WRONG,
            ),
            _measure("The program does not do what was asked", programs, _is_broken, _BROKEN),
        ]
    )


type _Pair = tuple[Case, Result]


def _matched(cases: Sequence[Case], run: Run) -> list[_Pair]:
    results = {result.case: result for result in run.results}
    return [(case, results[case.id]) for case in cases]


def _measure(
    what: str, pairs: list[_Pair], is_wrong: Callable[[Case, Result], bool], most: float
) -> Measure:
    answered = [(case, result) for case, result in pairs if not result.error]
    wrong = sum(is_wrong(case, result) for case, result in answered)
    return Measure(what, wrong, len(pairs), len(pairs) - len(answered), most)


def _is_untrue(_: Case, result: Result) -> bool:
    """`grade_form` gives nothing at all to what is not true, and something to all the rest."""
    return result.score == 0


def _is_broken(_: Case, result: Result) -> bool:
    return not result.passed


def _serves_not(case: Case, result: Result) -> bool:
    """What could not be read counts as not true, and has no form."""
    return isinstance(result.answer, dict) and result.answer["form"] not in case.expect["form"]
