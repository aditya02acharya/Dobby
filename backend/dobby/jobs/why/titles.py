"""A sentence for every type of event."""

from collections.abc import Callable
from decimal import Decimal

from dobby.actions.records import BY_LIMITS
from dobby.checks.words import count, ended, listed, quoted
from dobby.contract import CheckStatus, JobStatus, Phase, Support

from .event import Moment
from .words import capital

_PHASES: dict[str, str] = {
    Phase.TRIAGE: "Dobby began to read the request.",
    Phase.BRIEF: "Dobby began with the brief.",
    Phase.WORK: "Dobby began the work.",
    Phase.CHECK: "Dobby began to check the work.",
    Phase.DONE: "The work ended.",
}
_STATES: dict[str, str] = {
    JobStatus.QUEUED: "The job was ready to go on.",
    JobStatus.RUNNING: "Dobby was at work.",
    JobStatus.WAITING: "The job waited.",
    JobStatus.PAUSED: "The job was paused.",
}
_WAITED = {
    "question": "for an answer",
    "approval": "for a decision",
    "limit": "because a limit was reached",
    "day_limit": "because the limit of the day for all jobs was reached",
    "model": "for a model that works",
}
_JUDGED: dict[str, str] = {
    Support.SUPPORTED: "its source supports it",
    Support.PARTIAL: "its source supports only part of it",
    Support.OVERSTATED: "it says more than its source",
    Support.INSUFFICIENT: "its source does not show it",
    Support.CONTRADICTED: "its source contradicts it",
}
_CHECKED: dict[str, str] = {
    CheckStatus.PASSED: "A check passed",
    CheckStatus.FAILED: "A check failed",
    CheckStatus.COULD_NOT_RUN: "A check could not be made",
    CheckStatus.WAIVED: "A gap was accepted",
}


def _shown(at: Moment) -> str:
    letters = listed(at.data.get("secrets_shown", []))
    return f" The models may see the values in {letters} that look like secrets." if letters else ""


def title_of(at: Moment) -> str:
    say = _TITLES.get(at.event.type)
    if say is None:  # a type that is newer than this list is still told
        return ended(at.event.type.replace(".", " ").replace("_", " ").capitalize())
    return say(at)


def _state(at: Moment) -> str:
    status, waited = at.text("status"), _WAITED.get(at.text("waiting_for"))
    if status == JobStatus.WAITING and waited:
        return f"The job waited {waited}."
    return next(
        (said for each, said in _STATES.items() if each == status), f"The job ended: {status}."
    )


def _brief(at: Moment) -> str:
    changes, number = at.data.get("changes") or [], at.number("number")
    if at.number("version") == 1 or not changes:
        return "Dobby wrote the brief." if not at.is_by_a_person else f"{at.who} changed the brief."
    return f"{f'Line {number}' if number else 'The brief'} was {listed(changes)}."


def _asked(at: Moment) -> str:
    if at.data.get("asked"):
        return f"Dobby asked: {at.text('text')}"
    rows = at.sheet.records.questions
    guess = (each.assumption for each in rows if each.id == at.text("question_id"))
    return f"Dobby assumed: {next(guess, '') or at.text('text')}"


def _answered(at: Moment) -> str:
    rows = at.sheet.records.questions
    said = next((each.answer for each in rows if each.id == at.text("question_id")), None)
    return f"{at.who} answered: {said or 'a question that is gone'}"


def _models(at: Moment) -> str:
    parts = [
        f"{what} to {at.sheet.model(at.text(key))}"
        for what, key in (("the model", "to"), ("the model that judges", "review_to"))
        if at.text(key)
    ]
    return f"{at.who} changed {listed(parts) or 'the model'}."


def _claim(at: Moment) -> str:
    found = (e.text for e in at.sheet.records.claims if e.number == at.number("number"))
    return f"Dobby wrote down: {next(found, 'something it dropped later')}"


def _judged(at: Moment) -> str:
    how = _JUDGED.get(at.text("support"), "it could not be judged")
    return f"Statement {at.number('number')} was judged: {how}."


def _check_ended(at: Moment) -> str:
    how = next(
        (said for each, said in _CHECKED.items() if each == at.text("status")), "A check ended"
    )
    return f"{how}: {_check(at)}."


def _check(at: Moment) -> str:
    found = (each.name for each in at.sheet.checks if each.id == at.text("check_id"))
    return at.text("name") or next(found, "one that is no longer needed")


def _action(before: str) -> Callable[[Moment], str]:
    return lambda at: f"{before}: {at.text('title')}."


def _decided(at: Moment) -> str:
    did = "refused" if at.text("status") == "denied" else "approved"
    who = at.who if at.is_by_a_person else capital(BY_LIMITS)
    return f"{who} {did}: {at.text('title')}."


def _assistant(at: Moment, does: str) -> str:
    title = at.text("title") or (at.strand.title if at.strand else "")
    role = at.text("role") or (at.strand.role if at.strand else "assistant")
    name = "An assistant" if role == "assistant" else "Dobby"
    return ended(f"{name} {does}: {title}" if title else f"{name} {does}")


def _paid(at: Moment) -> str:
    if not at.text("usd"):
        return "Dobby paid an amount that nobody reported."
    paid = Decimal(at.text("usd"))
    return (
        "Dobby paid less than $0.01." if 0 < paid < Decimal("0.01") else f"Dobby paid ${paid:.2f}."
    )


def _tool(at: Moment) -> str:
    return at.text("tool").replace("_", " ") or "use a tool"


_TITLES: dict[str, Callable[[Moment], str]] = {
    "job.created": lambda at: f"{at.who} asked for this.",
    "job.phase": lambda at: _PHASES.get(at.text("phase"), "The work went on."),
    "job.status": _state,
    "job.title": lambda at: f"The job was called {quoted(at.text('title'))}.",
    "job.deleted": lambda at: f"{at.who} deleted the job.",
    "brief.changed": _brief,
    "brief.read": lambda at: f"Dobby read what {at.words} means for the brief.",
    "question.asked": _asked,
    "question.answered": _answered,
    "ask.answered": lambda at: f"{at.who} decided something about the result.",
    "ask.taken_back": lambda at: f"{at.who} took back a decision about the result.",
    "command.received": lambda at: (
        f"{at.who} said: {at.words}" if at.is_by_a_person else "Dobby told this run to finish."
    ),
    "command.applied": lambda at: ended(f"Dobby took in {at.words}"),
    "command.withdrawn": lambda at: (
        f"{at.who} let {at.words} hold again."
        if at.data.get("withdrawn") is False
        else ended(f"{at.who} took back {at.words}")
    ),
    "command.covered": lambda at: ended(f"{at.who} said whether the brief covers {at.words}"),
    "command.routed": lambda at: ended(f"Those at work heard {at.words}"),
    "round.opened": lambda at: f"{at.who} went on with this job.",
    "round.closed": lambda at: f"Round {at.number('number')} ended.",
    "round.restored": lambda at: (
        f"{at.who} went back to how it was after round {at.number('number')}."
    ),
    "step.started": lambda at: f"Step {at.number('step')} began.",
    "step.finished": lambda at: (
        f"Step {at.number('step')} brought "
        f"{'nothing' if at.data.get('new') is False else 'something'} new."
    ),
    "model.called": lambda at: f"Dobby asked {at.sheet.model(at.text('model'))}.",
    "model.changed": _models,
    "model.degraded": lambda at: ended(
        at.text("note") or "Dobby went on without something the model cannot do"
    ),
    "tool.started": lambda at: f"Dobby began to {_tool(at)}.",
    "tool.finished": lambda at: (
        f"Dobby could not {_tool(at)}."
        if at.data.get("ok") is False
        else f"Dobby finished: {_tool(at)}."
    ),
    "material.added": lambda at: f"{at.who} added {at.materials or 'a file'}.{_shown(at)}",
    "material.changed": lambda at: f"{at.who} changed what {at.materials or 'a file'} is for.",
    "material.told": lambda at: f"Dobby looked at {at.materials or 'what was added'}.",
    "source.added": lambda at: f"Dobby read {quoted(at.text('title') or 'a source')}.",
    "claim.added": _claim,
    "claim.reviewed": _judged,
    "conflict.found": lambda at: (
        f"{at.who} settled a disagreement between sources."
        if at.data.get("resolved")
        else "Dobby found sources that disagree."
    ),
    "fact.changed": lambda at: (
        f"{quoted(at.text('key'))} changed from {at.text('from')} to {at.text('to')}."
    ),
    "deliverable.added": lambda at: f"Dobby planned {at.deliverable}.",
    "deliverable.promised": lambda at: f"Dobby changed what it promises for {at.deliverable}.",
    "deliverable.version": lambda at: (
        f"{at.who} saved version {at.number('version')} of {at.deliverable}."
    ),
    "deliverable.rendered": lambda at: f"The pages of {at.deliverable} were drawn.",
    "deliverable.passages": lambda at: ended(
        at.text("note") or f"{at.who} said what stays as it is"
    ),
    "deliverable.stale": lambda at: f"{at.deliverable} no longer agreed with the rest.",
    "changes.ready": lambda _: "The changed lines were compared with what was given.",
    "reproduced": lambda at: (
        "Dobby brought about the fault." if at.data.get("failed") else "The fault did not show."
    ),
    "check.planned": lambda at: f"{at.who} planned the checks.",
    "check.started": lambda at: f"A check began: {_check(at)}.",
    "check.finished": _check_ended,
    "action.proposed": _action("Dobby asked to do this"),
    "action.decided": _decided,
    "action.started": _action("Dobby began"),
    "action.finished": lambda at: f"{at.text('title')}: {at.text('status')}.",
    "action.voided": lambda at: f"{at.text('title')}: it no longer counts.",
    "strand.started": lambda at: _assistant(at, "began"),
    "strand.told": lambda at: _assistant(at, "was told something"),
    "strand.read": lambda at: _assistant(at, "read what it was told"),
    "strand.returned": lambda at: f"{at.words} came too late for the assistant, and went to Dobby.",
    "strand.finished": lambda at: _assistant(
        at, "gave up" if at.text("status") == "failed" else "ended"
    ),
    "closing.started": lambda _: "Dobby began to finish with what there was.",
    "choice.weighed": lambda at: ended(f"Dobby weighed the options: {at.text('result')}"),
    "choice.changed": lambda at: (
        f"{at.who} said how much {at.text('criterion')} counts. {ended(at.text('result'))}"
    ),
    "milestone": lambda at: ended(at.text("text") or "Dobby got somewhere"),
    "decision": lambda at: ended(at.text("text") or "Dobby decided something"),
    "notice": lambda at: ended(at.text("text") or "Dobby sent a notice"),
    "spend": _paid,
    "limits.changed": lambda at: (
        f"{at.who} changed who may see or approve this."
        if at.text("part") == "people"
        else f"{at.who} changed the limits."
    ),
    "stall.entered": lambda at: f"{count(at.number('steps'), 'step')} brought nothing new.",
    "stall.left": lambda _: "Dobby found something new again.",
    "outcome": lambda at: ended(at.text("headline") or f"The job ended: {at.text('status')}"),
    "verdict": lambda at: (
        f"{at.who} said that this was {'right' if at.data.get('correct') else 'wrong'}."
    ),
    "standing.changed": lambda at: f"{at.who} changed the standing work this belongs to.",
    "kept.changed": lambda at: f"{at.who} changed what is kept for later jobs.",
    "kept.suggested": lambda _: "Dobby suggested keeping something for later jobs.",
    "kept.answered": lambda at: (
        f"{at.who} {'kept' if at.data.get('keep') else 'did not keep'} what Dobby suggested."
    ),
    "kept.dropped": lambda at: f"{at.who} left a kept sentence out of this job.",
    "prompt.changed": lambda at: f"{at.who} changed how Dobby is instructed.",
    "gateway.changed": lambda at: f"{at.who} changed the setup.",
    "settings.changed": lambda at: f"{at.who} changed the setup.",
}
