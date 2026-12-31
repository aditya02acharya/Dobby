"""Telling the agent exactly what people changed since it last looked.

What an agent starts from shows how things stood then. This says what is different since, so that it
notices in the middle of its work. Each event is told once: the agent's `told_seq` moves on in the
same transaction that adds the message.
"""

from collections.abc import Sequence
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.contract import ActionStatus, CheckStatus, ClauseOrigin, CommandKind, TraceEvent
from dobby.deliverables.locks import released_locks
from dobby.learning.using import used_in
from dobby.sources.material_rows import Item, items_of
from dobby.sources.quotable import why_gone, why_not_quoted
from dobby.store.tables import (
    ActionRow,
    BriefRow,
    CheckRow,
    ChoiceRow,
    ClauseRow,
    CommandRow,
    DeliverableRow,
    JobRow,
    LockedPassageRow,
    MessageKind,
    QuestionRow,
    StrandRow,
)
from dobby.tools.files import file_line

from . import wording
from .kit import Hold
from .log import tell
from .rules import read_rules

_OWN = frozenset({"engine", "agent"})
_NO_NEW_WORK = frozenset(
    {
        "limits.changed", "check.finished", "brief.changed", "round.restored",
        "deliverable.passages", "kept.dropped",
    }
)  # fmt: skip


async def pass_on(hold: Hold, strand_id: str) -> bool:
    """Add what is new to the conversation. True when the work may have to change because of it."""
    async with hold.kit.database.session() as session:
        strand = await session.get_one(StrandRow, strand_id)
    events = await _since(hold, strand.told_seq)
    if not events:
        return False
    if any(event.type.startswith("material.") for event in events):
        await read_rules(hold)  # before the agent hears of them
    zone = (await hold.kit.preferences.get()).timezone
    limits = wording.limits(await hold.kit.policy.effective(hold.job_id), zone)
    async with hold.write() as (session, job):
        strand = await session.get_one(StrandRow, strand_id)
        news = _News(session, job, strand, limits)
        texts = await news.of(events)
        strand.told_seq = events[-1].seq
        if texts:
            text = "\n\n".join(texts)
            now = hold.kit.clock.now()
            await tell(session, strand, text, MessageKind.NEWS, step=job.step, at=now)
        if news.letters:  # the record says at which step the agent heard of them
            data = {"letters": sorted(news.letters), "step": job.step}
            await hold.kit.events.append(session, job.id, "material.told", data)
    return news.changes_work


async def _since(hold: Hold, seq: int) -> list[TraceEvent]:
    """All of them: a step with assistants can bring more events than one page holds, and what a
    person said may be the last."""
    events: list[TraceEvent] = []
    while page := await hold.kit.events.read(seq, job_id=hold.job_id):
        events += page
        seq = page[-1].seq
    return events


async def is_brief_newer(session: AsyncSession, strand: StrandRow) -> bool:
    """Whether the brief has changed since this agent was told about it."""
    return await latest_brief(session, strand.job_id) > strand.told_brief


async def latest_brief(session: AsyncSession, job_id: str) -> int:
    version = await session.scalar(
        select(func.max(BriefRow.version)).where(BriefRow.job_id == job_id)
    )
    return version or 0


class _News:
    def __init__(self, session: AsyncSession, job: JobRow, strand: StrandRow, limits: str) -> None:
        self._session = session
        self._job = job
        self._strand = strand
        self._limits = limits  # in words
        self.changes_work = False
        self._asks_for_nothing = set[str]()  # subjects
        self.letters = set[str]()  # of the material that the agent now hears of

    async def of(self, events: Sequence[TraceEvent]) -> list[str]:
        told: dict[str, str] = {}  # by subject, so that two events about one thing are one message
        rewritten = False
        for event in events:
            # An action is also closed by our own code, for example when nobody decided in time.
            if event.actor in _OWN and event.type != "action.voided":
                continue
            subject, text = await self._one(event)
            if event.type == "brief.changed" and event.data.get("changes") != ["confirmed"]:
                rewritten = True  # a yes to an assumed line asks for nothing
            if text:
                told[subject] = text
                self.changes_work |= (
                    event.type not in _NO_NEW_WORK and subject not in self._asks_for_nothing
                )
        self.changes_work |= rewritten and "brief" in told
        return list(told.values())

    async def _one(self, event: TraceEvent) -> tuple[str, str]:
        data = event.data
        match event.type:
            case "command.applied" | "command.withdrawn":
                return data["command_id"], await self._said(event)
            case "limits.changed" | "kept.dropped" | "round.restored":
                return event.type, await self._for_all_of_it(event)
            case "strand.returned":
                return f"returned {data}", await self._returned(data)
            case "question.answered":
                return data["question_id"], await self._answer(data["question_id"])
            case "choice.changed":
                return data["id"], await self._choice(data["id"], event.actor)
            case "brief.changed":
                return "brief", await self._brief()
            case "action.decided" | "action.finished" | "action.voided":
                return data["action_id"], await self._action(data["action_id"])
            case "material.added" | "material.changed":
                return await self._material(event)
            case "deliverable.version" | "deliverable.passages":
                return f"{event.type} {data['deliverable_id']}", await self._edited(event)
            case "check.finished" if data.get("status") == CheckStatus.WAIVED:
                return data["check_id"], await self._waived(data["check_id"], event.actor)
        return event.type, ""

    async def _said(self, event: TraceEvent) -> str:
        if event.type == "command.withdrawn":
            return await self._withdrawn(event.data)
        return await self._instruction(event.data["command_id"])

    async def _instruction(self, command_id: str) -> str:
        command = await self._session.get(CommandRow, command_id)
        if command is None or command.kind not in (CommandKind.STEER, CommandKind.REVISE):
            return ""
        if command.strand_id not in (None, self._strand.id):
            return ""  # its reports tell it, or `strand.returned`
        if not (command.text or command.places or command.materials_added):
            return ""  # they only went back to an earlier round
        if command.withdrawn_at is not None:
            return ""  # before anybody heard of it
        text = wording.instruction(command, await self._clauses())
        if command.kind == CommandKind.REVISE:
            return (
                "The person read the result and wants it revised. Keep what the instruction does "
                f"not concern, and submit again when it is done.\n{text}"
            )
        return f"New instruction. It replaces anything older that it contradicts.\n{text}"

    async def _withdrawn(self, data: dict[str, Any]) -> str:
        """Nothing when the agent never heard of it, or when it holds again and is told anew."""
        command = await self._session.get(CommandRow, data["command_id"])
        if command is None or command.applied_at is None:
            return ""
        if not data["withdrawn"]:
            return await self._instruction(command.id)
        said = wording.instruction(command, await self._clauses())
        return f"This instruction was taken back. Undo what only it asked for.\n{said}"

    async def _returned(self, data: dict[str, Any]) -> str:
        """An assistant ended before it had read what somebody said."""
        assistant = await self._session.get(StrandRow, data["strand_id"])
        command = await self._session.get(CommandRow, data["command_id"])
        if assistant is None or command is None:
            return ""
        said = wording.instruction(command, await self._clauses())
        return f"The assistant “{assistant.title}” ended before it read this. {said}"

    async def _answer(self, question_id: str) -> str:
        question = await self._session.get(QuestionRow, question_id)
        if question is None or question.answer is None:
            return ""
        if question.agreed:
            if question.clause_id:
                return ""  # its line of the brief says so
            self._asks_for_nothing.add(question_id)
            return (
                f"{question.answered_by} confirmed what you assumed about “{question.text}”: "
                f"{question.assumption} It is no assumption any more."
            )
        assumed = question.assumption and (
            f"\nYou had assumed: {question.assumption} Correct whatever rests on that if the "
            "answer differs."
        )
        return (
            f"{question.answered_by} answered your question “{question.text}”: "
            f"{question.answer}{assumed}"
        )

    async def _for_all_of_it(self, event: TraceEvent) -> str:
        if event.type == "limits.changed":
            return f"The person changed the limits. They are now:\n{self._limits}"
        if event.type == "round.restored":
            return (
                f"{event.actor} went back to what round {event.data['number']} ended with. The "
                "brief, the material, the fixed wording and the files are as they were then, and "
                "what was said or taken back since no longer counts. Read a file again before you "
                "change it."
            )
        left = [f"- {each.text}" for each in await used_in(self._session, self._job.id)]
        rest = ["Only this still counts of it:", *left] if left else ["Nothing of it counts now."]
        return "\n".join([f"{event.actor} left out something kept from earlier work.", *rest])

    async def _choice(self, choice_id: str, by: str) -> str:
        row = await self._session.get(ChoiceRow, choice_id)
        if row is None:
            return ""
        return (
            f"{by} has said on the page how much something counts for them.\n"
            f"{wording.choice(row)}\nBring the text in line with it."
        )

    async def _brief(self) -> str:
        """What is different between the version the agent knows and the lines as they are now."""
        known = await self._session.get(BriefRow, (self._job.id, self._strand.told_brief))
        self._strand.told_brief = await latest_brief(self._session, self._job.id)
        before = {line["id"]: line for line in known.clauses} if known else {}
        lines = [
            line
            for clause in await self._clauses()
            if (line := _difference(before.get(clause.id), clause))
        ]
        if not lines:
            return ""
        return "\n".join(
            ["The person changed the brief:", *lines, "Bring the work in line with it."]
        )

    async def _action(self, action_id: str) -> str:
        action = await self._session.get(ActionRow, action_id)
        if action is None:
            return ""
        what = f"“{action.title}” ({action.destination})"
        guidance = f" {action.guidance}" if action.guidance else ""
        match action.status:
            case ActionStatus.DENIED:
                return f"{action.decided_by} declined {what}.{guidance} It will not happen."
            case ActionStatus.CONFIRMED:
                return f"{what} is confirmed: {action.receipt}"
            case ActionStatus.FAILED:
                return f"{what} did not happen: {action.receipt}"
            case ActionStatus.UNKNOWN:
                return (
                    f"Nobody knows whether {what} happened: {action.receipt} Do not propose it "
                    "again. The person has been asked to look."
                )
            case ActionStatus.VOIDED | ActionStatus.EXPIRED:
                return f"{what} did not happen: {action.receipt}"
        return ""

    async def _material(self, event: TraceEvent) -> tuple[str, str]:
        if event.type == "material.changed":
            return event.data["letter"], await self._changed(event.data, event.actor)
        letters = event.data["letters"]
        return f"added {letters}", await self._added(letters, event.actor)

    async def _added(self, letters: Sequence[str], by: str) -> str:
        """Only what is still there: somebody may have taken it back at once."""
        items = await items_of(self._session, self._job.id, also_replaced=True)
        new = [item for item in items if item.letter in letters and not why_gone(item.row)]
        if not new:
            return ""
        self.letters |= {item.letter for item in new}
        lines = [f"{by} added:", *map(file_line, new)]
        lines += [
            f"{why_gone(old.row)}. What rests on {old.letter} does not count any more."
            for old in items
            if old.row.replaced_by in {item.letter for item in new}
        ]
        lines.append("Look at it before you go on, and correct what it changes.")
        return "\n".join([*lines, *_to_follow(new)])

    async def _changed(self, data: dict[str, Any], by: str) -> str:
        items = await items_of(self._session, self._job.id, also_replaced=True)
        letter = data["letter"]
        item = next((each for each in items if each.letter == letter), None)
        if item is None:
            self.letters.add(letter)
            return f"{by} took {letter} away. Nothing in the work may rest on it."
        if not {"use", "quotable", "removed"} & set(data["fields"]):
            return ""
        self.letters.add(letter)
        why = why_not_quoted(item.row)
        rest = f"{why}, so claims that rest on it are not supported any more." if why else ""
        lines = [f"{by} changed what this is for:", file_line(item), rest, *_to_follow([item])]
        return "\n".join(filter(None, lines))

    async def _edited(self, event: TraceEvent) -> str:
        deliverable = await self._session.get(DeliverableRow, event.data["deliverable_id"])
        if deliverable is None:
            return ""
        fixed = await self._passages(deliverable.id)
        if event.type == "deliverable.passages":
            lines = fixed or ["Nothing in it is fixed any more."]
            what = f"{event.actor} changed what stays as it is in {deliverable.filename}. Now:"
            return "\n".join([what, *lines])
        what = (
            f"{event.actor} edited {deliverable.filename}. Version {deliverable.current_version} "
            "is now the current one. Read it before you change it, and keep their wording."
        )
        return "\n".join([what, *fixed])

    async def _passages(self, deliverable_id: str) -> list[str]:
        rows = await self._session.scalars(
            select(LockedPassageRow)
            .where(
                LockedPassageRow.deliverable_id == deliverable_id,
                LockedPassageRow.id.not_in(await released_locks(self._session, self._job.id)),
            )
            .order_by(LockedPassageRow.created_at, LockedPassageRow.id)
        )
        return [wording.fixed(row.text, removed=row.removed) for row in rows]

    async def _waived(self, check_id: str, by: str) -> str:
        check = await self._session.get(CheckRow, check_id)
        return "" if check is None else f"{by} accepted this gap, so leave it: {check.name}."

    async def _clauses(self) -> Sequence[ClauseRow]:
        rows = await self._session.scalars(
            select(ClauseRow).where(ClauseRow.job_id == self._job.id).order_by(ClauseRow.number)
        )
        return rows.all()


def _to_follow(items: Sequence[Item]) -> list[str]:
    rules = wording.rules(items)
    return [f"Rules that the result is checked against:\n{rules}"] if rules else []


def _difference(before: dict | None, now: ClauseRow) -> str:
    if before is None:
        return f"- New line {now.number}: {now.text}" if now.active else ""
    if before["active"] != now.active:
        state = "applies again" if now.active else "no longer applies"
        return f"- Line {now.number} {state}: {now.text}"
    if before["text"] != now.text:
        return f"- Line {now.number} was “{before['text']}” and is now “{now.text}”"
    if before["required"] != now.required:
        return (
            f"- Line {now.number} is now {'required' if now.required else 'optional'}: {now.text}"
        )
    if before["origin"] == ClauseOrigin.ASSUMED != now.origin:
        return f"- Line {now.number}, which was assumed, is confirmed: {now.text}"
    return ""
