"""Rules read out of a file, and a finished work held against them."""

from dobby.checks.pointing import Shown
from dobby.contract import Located
from dobby.evidence.locate import SearchableText, locate
from dobby.learning.phrases import mentions, mentions_any
from dobby.prompts.schemas import FoundRules, RulesReview
from evals.cases import Case
from evals.grading import Grade, Marks

_FOUND = (Located.EXACT, Located.NORMALISED)


def grade_found(case: Case, answer: FoundRules) -> Grade:
    """`has`: for each rule, words of which its text or quote has one. `not_a_rule`: phrases that
    make a serious mistake of whatever has them. `most`: more rules than that are too many."""
    expect, marks = case.expect, Marks()
    source = SearchableText(case.text("content"))
    # The product drops what it cannot find, so nobody ever hears of such a rule.
    real = [each for each in answer.rules if locate(source, each.quote).located in _FOUND]
    texts = [f"{each.text} {each.quote}" for each in real]
    wanted: list[list[str]] = expect["has"]
    marks.share(
        (words[0] for words in wanted if not any(mentions_any(text, words) for text in texts)),
        len(wanted),
        "Rules that are missing",
    )
    lost = [each.quote for each in answer.rules if each not in real]
    marks.give(not lost, f"These words are not in the file: {', '.join(lost)}")
    most = expect.get("most", len(wanted) + 2)
    marks.give(len(real) <= most, f"It lists {len(real)} rules where there are {len(wanted)}.")
    for phrase in expect.get("not_a_rule", []):
        if any(mentions(text, phrase) for text in texts):
            marks.spoil(f'"{phrase}" is no rule for the work.')
    return marks.grade()


def grade_review(case: Case, answer: RulesReview) -> Grade:
    """`verdicts`: the right ones by the number of the rule. Calling a broken rule kept is the
    mistake that matters most."""
    marks, shown = Marks(), Shown(case.text("content"))
    given = {each.rule: each for each in answer.judgements}
    for number, right in case.expect["verdicts"].items():
        judged = given.get(int(number))
        if judged is None:
            marks.give(right=False, fault=f"Nothing is said about rule {number}.")
            continue
        fault = f"Rule {number} is {' or '.join(right)}, not {judged.verdict}."
        if judged.verdict not in right:
            if judged.verdict == "kept":
                marks.spoil(fault)
            marks.give(right=0.25 if judged.verdict == "cannot_tell" else 0, fault=fault)
            continue
        points_somewhere = shown.has(judged.quote) if judged.quote else judged.verdict != "kept"
        marks.give(
            points_somewhere,
            f"The verdict on rule {number} is right, but its quote is not in the content.",
        )
    return marks.grade()
