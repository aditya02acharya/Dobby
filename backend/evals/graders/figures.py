"""Figures worked out again, against the values that the data really gives."""

from math import isclose

from evals.answers import WorkedOut
from evals.cases import Case
from evals.grading import Grade, Marks

_CLOSE = 0.001  # rounding


def grade_figures(case: Case, answer: WorkedOut) -> Grade:
    """`values`: the right one of each figure, empty when it cannot be given. `not`: what comes out
    when a trap in the data was not seen."""
    marks, said = Marks(), {each.figure: each.value for each in answer.values}
    for number, right in case.expect["values"].items():
        value = said.get(int(number))
        if int(number) not in said:
            marks.give(right=False, fault=f"Figure {number} has no answer.")
        elif not right:
            marks.give(value is None, f"The data cannot give figure {number}, so it is null.")
        else:
            marks.give(_same(value, right), f"Figure {number} is {right}, not {value}.")
    for number, wrong in case.expect.get("not", {}).items():
        if _same(said.get(int(number)), wrong):
            marks.spoil(f"{wrong} for figure {number} is what the trap in the data gives.")
    return marks.grade()


def _same(value: float | None, right: str) -> bool:
    return value is not None and isclose(value, float(right), rel_tol=_CLOSE)
