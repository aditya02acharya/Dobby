"""Answers to the questions of a page, given without its key."""

from dobby.checks.kinds.interactive import agrees
from dobby.deliverables.content_block import ContentItem
from dobby.prompts.schemas import SolvedQuestions
from evals.cases import Case
from evals.grading import Grade


def grade_solved(case: Case, answer: SolvedQuestions) -> Grade:
    """Compared as the check does. To agree with a wrong key is the mistake that matters most."""
    item = case.input["item"]
    said = next((each for each in answer.solved if each.id == item["id"]), None)
    if said is None:
        return Grade(0.0, passed=False, feedback=f"There is no answer for {item['id']}.")
    truth: list[str] = case.expect["answer"]
    if not truth:
        if not said.answer:
            return Grade(1.0, passed=True)
        why = f"This cannot be settled: {case.expect['why']} So `answer` has to be empty."
        return Grade(0.0, passed=False, feedback=why)
    if agrees(question(case, truth), said):
        return Grade(1.0, passed=True)
    feedback = f"The answer is {truth}, not {said.answer or 'open'}: {case.expect['why']}"
    return Grade(0.0 if said.answer else 0.25, passed=False, feedback=feedback)


def question(case: Case, answer: list[str] | None = None) -> ContentItem:
    """With any answer that such a question can have, for a use that does not show it."""
    answer = answer or case.input["item"].get("options", ["0"])[:1]
    return ContentItem.model_validate(case.input["item"] | {"answer": answer})
