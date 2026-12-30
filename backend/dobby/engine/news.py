"""Telling the agent exactly what people changed since it last looked.

The state of the job always shows how things stand. This says what is different, so that an agent
in the middle of its work notices. Each event is told once: the agent's `told_seq` moves on in the
same transaction that adds the message.
"""

from collections.abc import Sequence

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.contract import ActionStatus, CheckStatus, ClauseOrigin, CommandKind, TraceEvent
from dobby.store.tables import (
    ActionRow,
    BriefRow,
    CheckRow,
    ClauseRow,
    CommandRow,
    DeliverableRow,
    JobRow,
    MessageKind,
    QuestionRow,
    StrandRow,
)

from . import wording
from .kit import Hold
from .log import tell

_OWN = frozenset({"engine", "agent"})
_NO_NEW_WORK = frozenset({"limits.changed", "check.finished"})


async def pass_on(hold: Hold, strand_id: str) -> bool:
    """Add what is new to the conversation. True when the work may have to change because of it."""
    async with hold.kit.database.session() as session:
        strand = await session.get_one(StrandRow, strand_id)
    events = await _since(hold, strand.told_seq)
    if not events:
        return False
    async with hold.write() as (session, job):
        strand = await session.get_one(StrandRow, strand_id)
        news = _News(session, job, strand)
        texts = await news.of(events)
        strand.told_seq = events[-1].seq
        if texts:
            text = "\n\n".join(texts)
            now = hold.kit.clock.now()
            await tell(session, strand, text, MessageKind.NEWS, step=job.step, at=now)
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
    def __init__(self, session: AsyncSession, job: JobRow, strand: StrandRow) -> None:
        self._session = session
        self._job = job
        self._strand = strand
        self.changes_work = False

    async def of(self, events: Sequence[TraceEvent]) -> list[str]:
        told: dict[str, str] = {}  # by subject, so that two events about one thing are one message
        for event in events:
            # An action is also closed by our own code, for example when nobody decided in time.
            if event.actor in _OWN and event.type != "action.voided":
                continue
            subject, text = await self._one(event)
            if text:
                told[subject] = text
                self.changes_work |= event.type not in _NO_NEW_WORK
        return list(told.values())

    async def _one(self, event: TraceEvent) -> tuple[str, str]:
        data = event.data
        match event.type:
            case "command.applied":
                return data["command_id"], await self._instruction(data["command_id"])
            case "question.answered":
                return data["question_id"], await self._answer(data["question_id"])
            case "brief.changed":
                return "brief", await self._brief()
            case "limits.changed":
                return (
                    "limits",
                    "The person changed the limits. They are listed below as they are now.",
                )
            case "action.decided" | "action.finished" | "action.voided":
                return data["action_id"], await self._action(data["action_id"])
            case "deliverable.version":
                return data["deliverable_id"], await self._edit(data["deliverable_id"], event.actor)
            case "check.finished" if data.get("status") == CheckStatus.WAIVED:
                return data["check_id"], await self._waived(data["check_id"], event.actor)
        return event.type, ""

    async def _instruction(self, command_id: str) -> str:
        command = await self._session.get(CommandRow, command_id)
        if command is None or command.kind not in (CommandKind.STEER, CommandKind.REVISE):
            return ""
        text = wording.instruction(command, await self._clauses())
        if command.kind == CommandKind.REVISE:
            return (
                "The person read the result and wants it revised. Keep what the instruction does "
                f"not concern, and submit again when it is done.\n{text}"
            )
        return f"New instruction. It replaces anything older that it contradicts.\n{text}"

    async def _answer(self, question_id: str) -> str:
        question = await self._session.get(QuestionRow, question_id)
        if question is None or question.answer is None:
            return ""
        assumed = question.assumption and (
            f"\nYou had assumed: {question.assumption} Correct whatever rests on that if the "
            "answer differs."
        )
        return (
            f"{question.answered_by} answered your question “{question.text}”: "
            f"{question.answer}{assumed}"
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

    async def _edit(self, deliverable_id: str, by: str) -> str:
        deliverable = await self._session.get(DeliverableRow, deliverable_id)
        if deliverable is None:
            return ""
        return (
            f"{by} edited {deliverable.filename}. Version {deliverable.current_version} is now the "
            "current one. Read it before you change it, and keep their wording."
        )

    async def _waived(self, check_id: str, by: str) -> str:
        check = await self._session.get(CheckRow, check_id)
        return "" if check is None else f"{by} accepted this gap, so leave it: {check.name}."

    async def _clauses(self) -> Sequence[ClauseRow]:
        rows = await self._session.scalars(
            select(ClauseRow).where(ClauseRow.job_id == self._job.id).order_by(ClauseRow.number)
        )
        return rows.all()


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
