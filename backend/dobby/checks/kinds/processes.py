"""Work done in other systems: only what the ledger confirms happened."""

import json
import re

from dobby.checks.context import CheckContext
from dobby.checks.records import JobRecords, Subject
from dobby.checks.registry import Checker, CheckResult, Scope, Watch, failed, passed
from dobby.checks.words import count, listed, quoted
from dobby.contract import ActionStatus, DeliverableKind, Verb
from dobby.core.canonical import sha256
from dobby.organisation.access import Authority
from dobby.store.tables import ActionRow

from .every_file import text_proof

_OUTWARD = frozenset({Verb.SHARE, Verb.PUBLISH, Verb.CHANGE, Verb.SPEND})


def _latest(records: JobRecords) -> list[ActionRow]:
    """Without actions that a later one replaced."""
    replaced = {each.replaces_id for each in records.actions if each.replaces_id}
    return [each for each in records.actions if each.id not in replaced]


class ActionsAsApproved(Checker):
    key = "actions_as_approved"
    name = "What was done is what was approved"
    description = (
        "Recipient, record, content and terms of each action equal the approved ones, and each "
        "has a receipt."
    )
    closes_when = "every action is confirmed, with a receipt, exactly as approved"
    scope = Scope.JOB
    is_theirs = True
    watches = frozenset({Watch.ACTIONS, Watch.EVERY_FILE})

    def applies(self, subject: Subject) -> bool:
        records = subject.records
        promised = any(each.kind == DeliverableKind.PROCESS for each in records.deliverables)
        return promised or bool(records.actions)

    async def run(self, ctx: CheckContext) -> CheckResult:
        latest = _latest(ctx.records)
        problems = [f"“{each.title}”: {why}" for each in latest if (why := _wrong_with(each))]
        if problems:
            return failed(problems[0], text_proof("Actions", problems))
        done = [each for each in latest if each.status == ActionStatus.CONFIRMED]
        promised = [e for e in ctx.records.deliverables if e.kind == DeliverableKind.PROCESS]
        if promised and not done:
            return failed(
                "Nothing was carried out: no action is confirmed.",
                plain="Nothing was carried out.",
                to_do="Tell Dobby to go on, or accept that it was not done.",
                resolution="the process has been carried out and confirmed",
            )
        if not done:
            return passed("Nothing was done in another system.")
        lines = [f"{each.title} to {each.destination}: {each.receipt}" for each in done]
        return passed(
            f"{count(len(done), 'action')} confirmed exactly as approved.",
            text_proof("Receipts", lines),
        )


def _wrong_with(action: ActionRow) -> str:
    if sha256(action.canonical) != action.fingerprint:
        return "the stored content is not what was approved."
    approved = json.loads(action.canonical)
    for field in ("destination", "terms"):
        if field in approved and approved[field] != getattr(action, field):
            return f"the {field} is not the one that was approved."
    if action.status == ActionStatus.FAILED:
        return f"it was attempted and did not happen. {action.receipt}".strip()
    if action.status == ActionStatus.CONFIRMED and not action.receipt.strip():
        return "there is no receipt."
    return ""


_EFFECTS = (
    r"(?:sent|e-?mailed|published|posted|paid|booked|submitted|ordered|cancell?ed|deleted|updated"
    r"|scheduled|transferred)\b"
)
_I_DID = re.compile(
    rf"\b(?:I|we)(?:['’]ve|\s+have)?\s+(?:(?:now|already|just|successfully)\s+)?{_EFFECTS}",
    re.IGNORECASE,
)
_IT_WAS_DONE = re.compile(
    rf"\b(?:was|were|(?:has|have)\s+been)\s+(?:successfully\s+)?{_EFFECTS}", re.IGNORECASE
)


class SaysOnlyWhatHappened(Checker):
    key = "says_only_what_happened"
    name = "It reports only what happened"
    description = "Where the text says that something was sent, paid or changed, the ledger agrees."
    closes_when = "it claims no effect that is not confirmed"
    kinds = frozenset({DeliverableKind.PROCESS, DeliverableKind.ANSWER})
    watches = frozenset({Watch.FILE, Watch.ACTIONS})

    async def run(self, ctx: CheckContext) -> CheckResult:
        patterns = [_I_DID]
        if ctx.deliverable.kind == DeliverableKind.PROCESS:  # elsewhere it may be history
            patterns.append(_IT_WAS_DONE)
        lines = [
            line
            for line in (await ctx.text()).splitlines()
            if "[^c" not in line and any(pattern.search(line) for pattern in patterns)
        ]
        done = [each for each in ctx.records.actions if each.status == ActionStatus.CONFIRMED]
        reached = {each.destination for each in done}
        elsewhere = {each.destination for each in _latest(ctx.records)} - reached - {""}
        wrong = [line for line in lines if not done or any(each in line for each in elsewhere)]
        if wrong:
            return failed(
                f"It says {quoted(wrong[0])}, and no such action is confirmed.",
                text_proof("Lines", wrong),
                plain=f"It says {quoted(wrong[0], most=100)}, and nothing shows that this "
                "happened.",
            )
        return passed("It claims no effect that the ledger does not confirm.")


_RUN = 8  # words in a row that are not a coincidence


class PrivateStaysInside(Checker):
    key = "private_stays_inside"
    name = "Private material stayed inside"
    description = "Nothing copied from a private source left Dobby without a person approving it."
    closes_when = "a person has approved exactly what private material goes out"
    scope = Scope.JOB
    is_theirs = True
    watches = frozenset({Watch.ACTIONS, Watch.SOURCES, Watch.SUPPLIED})
    waive_needs = Authority.APPROVE

    def applies(self, subject: Subject) -> bool:
        return any(each.verb in _OUTWARD for each in subject.records.actions)

    async def run(self, ctx: CheckContext) -> CheckResult:
        left = [
            each
            for each in ctx.records.actions
            if each.verb in _OUTWARD
            and each.status
            in {ActionStatus.CONFIRMED, ActionStatus.EXECUTING, ActionStatus.UNKNOWN}
        ]
        outgoing = {each.id: _runs(_outgoing(each)) for each in left}
        copied: dict[str, list[str]] = {}
        for name, text in (await _private(ctx)).items():
            known = _runs(text)
            for action_id, words in outgoing.items():
                if known & words:
                    copied.setdefault(action_id, []).append(name)
        unapproved = [each for each in left if each.id in copied and not each.decided_by]
        if unapproved:
            first = unapproved[0]
            return failed(
                f"“{first.title}” carried words from {listed(copied[first.id])} to "
                f"{first.destination}, and nobody approved it."
            )
        if copied:
            people = {each.decided_by for each in left if each.id in copied and each.decided_by}
            return passed(
                f"{count(len(copied), 'action')} carried private wording, approved by "
                f"{listed(sorted(people))}."
            )
        return passed("No wording from a private source is in anything that went out.")


async def _private(ctx: CheckContext) -> dict[str, str]:
    """By title. A program can read a supplied file that never became a source."""
    records = ctx.records
    texts = {each.title: await ctx.source_text(each) for each in records.sources if each.private}
    sources = {each.file_id for each in records.sources}
    for file in records.files:
        if file.private and file.text_sha256 and file.id not in sources:
            texts[file.name] = await ctx.bench.blobs.get_text(file.text_sha256)
    return texts


def _outgoing(action: ActionRow) -> str:
    return f"{action.preview}\n{json.dumps(action.payload, ensure_ascii=False)}"


def _runs(text: str) -> set[int]:
    words = re.findall(r"\w+", text.casefold())
    return {hash(tuple(words[n : n + _RUN])) for n in range(len(words) - _RUN + 1)}
