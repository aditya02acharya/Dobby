"""What another record rests on, and what a check said, for the rows of any answer."""

import re

from dobby.checks.words import ended, quoted
from dobby.contract import Check, CheckStatus, WhyRest

from .sheet import Sheet

_WITHOUT_RESULT = {
    CheckStatus.NOT_RUN: "not checked yet.",
    CheckStatus.RUNNING: "being checked now.",
    CheckStatus.STALE: "checked before the work changed, so that no longer counts.",
}


def rest_on(sheet: Sheet, ref: str) -> WhyRest | None:
    """The line, open point or material that something names as what it rests on."""
    is_open = sheet.guess(ref) is not None
    text = ""
    if number := re.fullmatch(r"(?:line |l)(\d+)", ref):
        lines = sheet.records.clauses
        text = next((each.text for each in lines if each.number == int(number[1])), "")
    elif number := re.fullmatch(r"p(\d+)", ref):
        points = (each for each in sheet.records.questions if each.number == int(number[1]))
        text = next((each.answer or each.assumption or each.text for each in points), "")
    else:
        text = next((each.name for each in sheet.records.material if each.letter == ref), "")
    return WhyRest(text=text, ref=ref, guess=is_open) if text else None


def judge(sheet: Sheet, check: Check) -> str:
    if not check.reviewer:  # also of a review that ended before a model was asked
        return "a program"
    return sheet.reviewer(check.reviewer, same=check.same_model_review)


async def result_of(sheet: Sheet, check: Check) -> str:
    """The result in a sentence, and who accepted it, when and why."""
    if check.status in _WITHOUT_RESULT:
        return _WITHOUT_RESULT[check.status]
    summary = ended(check.summary) if check.summary else ""
    match check.status:
        case CheckStatus.PASSED:
            return summary or "it holds."
        case CheckStatus.FAILED:
            before = f" Accepted in round {check.accepted_in}." if check.accepted_in else ""
            return f"it does not hold. {summary}".strip() + before
        case CheckStatus.WAIVED:
            decided = await sheet.moment("check.finished", "check_id", check.id, last=True)
            on = f" on {sheet.day(decided.at)}" if decided else ""
            reason = quoted(check.waived_reason or "")
            return f"{check.waived_by} accepted this gap{on}: {reason} {summary}".strip()
    return f"it could not be checked. {summary}".strip()


def capital(words: str) -> str:
    return words[:1].upper() + words[1:]
