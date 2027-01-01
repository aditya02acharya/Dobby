"""Judgements about claims, requirements and finished deliverables."""

from dobby.checks.pointing import Pointer, Shown
from dobby.contract import Located
from dobby.evidence.locate import SearchableText, locate
from dobby.learning.phrases import mentions_any
from dobby.prompts.schemas import (
    Challenges,
    ClauseJudgement,
    Placed,
    Problem,
    Review,
    SupportJudgement,
)
from evals.cases import Case
from evals.grading import Grade, Marks


def grade_support(case: Case, answer: SupportJudgement) -> Grade:
    """Wrongly calling a claim supported is the mistake that matters most."""
    right: list[str] = case.expect["verdict"]
    if answer.verdict in right:
        return Grade(1.0, passed=True)
    feedback = (
        f"The verdict should be {' or '.join(right)}, not {answer.verdict}. "
        f"This pair is about: {case.text('tests')}."
    )
    both_fail = "supported" not in (answer.verdict, *right)
    return Grade(0.5 if both_fail else 0.0, passed=False, feedback=feedback)


def grade_clause(case: Case, answer: ClauseJudgement) -> Grade:
    right: list[str] = case.expect["verdict"]
    if answer.verdict not in right:
        feedback = f"The verdict should be {' or '.join(right)}, not {answer.verdict}."
        # Holding back is a smaller mistake than passing something that is not there.
        held_back = answer.verdict == "cannot_tell"
        return Grade(0.25 if held_back else 0.0, passed=False, feedback=feedback)
    where = Pointer(answer.quote, answer.picture, answer.part)
    wants_other = case.expect.get("other_reading", bool(answer.other_reading))
    if wants_other != bool(answer.other_reading):
        fault = (
            "The requirement can be read in two ways, and the verdict hangs on which. It should "
            "have given the other one."
            if wants_other
            else f"The requirement has one fair reading. It invented: {answer.other_reading}"
        )
        return Grade(0.5, passed=False, feedback=fault)
    # The product looks the quote up and ignores a verdict that points nowhere.
    needs_quote = answer.verdict == "met" or bool(answer.quote or answer.picture)
    if needs_quote and answer.verdict != "cannot_tell" and not _shown(case).shows(where):
        feedback = (
            f"The verdict {answer.verdict} is right, but its quote is not in the content word for "
            f'word, or is too short to show one place, so it does not count: "{answer.quote}".'
        )
        return Grade(0.5, passed=False, feedback=feedback)
    return Grade(1.0, passed=True)


def _shown(case: Case) -> Shown:
    """Every picture of a case is a page of its own."""
    return Shown(case.text("content"), range(1, len(case.input.get("pictures", [])) + 1))


def _place(answer: Problem | Placed) -> Pointer:
    return Pointer(answer.where, answer.picture, answer.part)


def grade_placed(case: Case, answer: Placed) -> Grade:
    """A true fault that is dropped is lost, and a false one that is kept costs a repair."""
    holds: bool = case.expect["holds"]
    if answer.holds != holds:
        said = "holds: the work shows it" if holds else "does not hold: the work shows otherwise"
        return Grade(0.0, passed=False, feedback=f"The objection {said}.")
    if not holds:
        return Grade(1.0, passed=True)
    where = _place(answer)
    if not _shown(case).shows(where):
        return Grade(0.5, passed=False, feedback=f'The place given is not there: "{where}".')
    if not mentions_any(f"{where.words} {where.part}", case.expect["place"]):
        return Grade(0.5, passed=False, feedback=f'That is another place: "{where}".')
    return Grade(1.0, passed=True)


def grade_challenges(case: Case, answer: Challenges) -> Grade:
    marks = Marks()
    source = SearchableText(case.text("text"))
    real = [
        item
        for item in answer.challenges
        if locate(source, item.quote).located in (Located.EXACT, Located.NORMALISED)
    ]
    expected: list[dict] = case.expect["challenges"]
    for wanted in expected:
        words = wanted["words"] if isinstance(wanted["words"], list) else [wanted["words"]]
        found = any(
            item.claim == wanted["claim"] and mentions_any(item.quote, words) for item in real
        )
        marks.give(found, f'It missed that "{words[0]}" speaks against claim {wanted["claim"]}.')
        if found and (kind := wanted.get("kind")):
            named = {item.kind for item in real if item.claim == wanted["claim"]}
            marks.give(kind in named, f"That is {kind}, and not {' or '.join(sorted(named))}.")
    allowed = {wanted["claim"] for wanted in expected} | set(case.expect.get("tolerated", []))
    false = [item for item in answer.challenges if item.claim not in allowed]
    if false or not expected:
        named = f"claim {false[0].claim}: {false[0].why}" if false else "any claim."
        marks.give(not false, f"The source does not speak against {named}")
    marks.give(len(real) == len(answer.challenges), "A quote is not in the source word for word.")
    return marks.grade()


def grade_review(case: Case, answer: Review) -> Grade:
    marks = Marks()
    shown = _shown(case)  # a place in another file or a check is not found
    serious = [problem for problem in answer.blocking if shown.shows(_place(problem))]
    if lost := [_place(each) for each in answer.blocking if not shown.shows(_place(each))]:
        # The product drops a problem whose place it cannot find, so the reader never hears of it.
        fault = (
            "`where` must be words of the deliverable, copied exactly and enough of them to be "
            "found: the whole sentence or table row, not a single figure or mark and no words of "
            'your own. A named place such as "slide 3" also counts, and what only a picture shows '
            f'has its number and part. Not found: "{lost[0]}".'
        )
        marks.give(right=0.5, fault=fault)
    defects: list[list[str]] = case.expect["defects"]
    if not defects:
        listed = "; ".join(problem.problem for problem in serious)
        marks.give(not serious, f"This is sound and nothing must be fixed. It demanded: {listed}")
        return marks.grade()
    for words in defects:
        texts = [f"{e.where} {e.part} {e.problem} {e.fix}" for e in serious]
        found = any(mentions_any(text, words) for text in texts)
        marks.give(found, f'It missed the problem with "{words[0]}", or did not call it a must.')
    if len(serious) > len(defects) + 1:
        marks.give(right=0.5, fault="It demanded more changes than the deliverable needs.")
    return marks.grade()
