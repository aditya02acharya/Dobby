"""Reading what people say during the work into the brief.

An instruction is in force as it was said from the next step on, whatever is read out of it here.
So this goes on beside the work, and nothing depends on how well a model reads: it can add a line,
and it can say which line the words change. Code looks the words up and keeps the line as it was.
"""

import asyncio
import logging
import re
from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy import Select, select
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.contract import (
    ClauseOrigin,
    CommandKind,
    CommandStatus,
    DeliverableKind,
    JobMode,
    Phase,
    SaidLater,
    SpendPurpose,
    Used,
)
from dobby.core.errors import DobbyError
from dobby.evidence.carried import carried_by
from dobby.evidence.guards import negation
from dobby.evidence.normalise import normalise
from dobby.gateway.errors import InvalidAnswer
from dobby.gateway.types import ModelCall
from dobby.jobs.accepted import accept_no_longer
from dobby.jobs.agreement import add_version, points_give_way
from dobby.prompts.schemas import Amendment, ReadLine, WantedDeliverable
from dobby.sources.said import PUT_TOGETHER
from dobby.store.tables import ClauseRow, CommandRow, DecisionRow, JobRow
from dobby.tools.pointed import pointed_at

from . import wording
from .first_brief import is_polite, said_in
from .kit import Hold
from .lease import LeaseLost

log = logging.getLogger(__name__)

_MOST_LINES = 6
_MOST_FILES = 6
_PATIENCE = 60.0  # seconds; then the checks go on without
_RESTRICTS = re.compile(r"\b(?:just|only|nur|bloß|lediglich)\b", re.IGNORECASE)
_BESIDES = re.compile(
    r"\b(?:else|others?|besides|beyond|except|more|sonst|ander\w*|außer\w*|weiter\w*|mehr)\b",
    re.IGNORECASE,
)
_LEAVES_OUT = re.compile(
    r"\b(?:(?:leaves?|left|stays?|keeps?) (?:\w+ ){0,4}?out|(?:drop|omit|remov|delet)\w*"
    r"|weg\w*|draußen)\b",
    re.IGNORECASE,
)
_TELLING = re.compile(r"[^\W\d_]{4,}")
_SENTENCES = re.compile(r"[.!?;:\n]")
_LONGEST_LINE = 2_000  # characters of an instruction that has to stand in the brief as it is


class Amender:
    """One for each run of a job. Its reading outlives a step of the lead."""

    def __init__(self, hold: Hold) -> None:
        self._hold = hold
        self._reading: asyncio.Task[None] | None = None
        self._gave_up = False  # not tried at every step while a model is away

    async def before_step(self) -> None:
        """A job without a brief waits, because the reading decides whether it now needs one."""
        job = await self._hold.read()
        if job.phase in (Phase.TRIAGE, Phase.BRIEF) or await self._next() is None:
            return
        if job.mode == JobMode.DIRECT:
            await self.read_waiting()
        elif not self._gave_up:
            self._start()

    async def before_checks(self) -> None:
        """What was said is a requirement by now, or it never becomes one."""
        if await self._next() is None:
            return
        reading = self._start()
        await asyncio.wait({reading}, timeout=_PATIENCE)
        if not reading.done():
            reading.cancel()
        [failed] = await asyncio.gather(reading, return_exceptions=True)
        if isinstance(failed, LeaseLost):
            raise failed
        if failed is not None:
            await self._leave_it()

    async def close(self) -> None:
        if self._reading is not None:
            self._reading.cancel()
            await asyncio.gather(self._reading, return_exceptions=True)

    async def read_waiting(self) -> None:
        """Every instruction that nobody has read for lines yet, the oldest first."""
        while (command := await self._next()) is not None:
            found = await self._ask(command) if command.strand_id is None else Amendment()
            async with self._hold.write() as (session, job):
                await _store(self._hold, session, job, command.id, found)
            if found.lines or found.substantial:
                await self._hold.kit.checks.plan(self._hold.job_id)

    # --- One reading ------------------------------------------------------------

    def _start(self) -> asyncio.Task[None]:
        if self._reading is None or self._reading.done():
            self._reading = asyncio.create_task(self._read_beside_the_work())
        return self._reading

    async def _read_beside_the_work(self) -> None:
        try:
            await self.read_waiting()
        except DobbyError as error:
            log.info("An instruction of %s was not read: %s", self._hold.job_id, error.message)
            self._gave_up = True
            raise
        except LeaseLost:
            raise
        except Exception:
            # Nobody may look at this task again, and a call at every step costs money.
            log.exception("An instruction of %s was not read", self._hold.job_id)
            self._gave_up = True
            raise

    async def _next(self) -> CommandRow | None:
        async with self._hold.kit.database.session() as session:
            return await session.scalar(_waiting(self._hold.job_id).limit(1))

    async def _leave_it(self) -> None:
        """In force as said, without a line. The last check holds the result to it all the same."""
        async with self._hold.write() as (session, _):
            for command in await session.scalars(_waiting(self._hold.job_id)):
                command.lines_read_at = self._hold.kit.clock.now()

    async def _ask(self, command: CommandRow) -> Amendment:
        if not command.text:
            return Amendment()  # it only points at something, or brings files
        hold, kit = self._hold, self._hold.kit
        async with kit.database.session() as session:
            job = await session.get_one(JobRow, hold.job_id)
            clauses = await _clauses(session, job.id)
        files = await kit.deliverables.of_job(job.id)
        await hold.model(job.model)
        prompt = kit.prompts.render(
            "amend",
            model=job.model,
            request=job.request,
            brief=wording.brief(None, clauses),
            files="\n".join(f"- {each.filename} ({each.kind}, “{each.title}”)" for each in files),
            about=pointed_at(command, clauses),
            instruction=command.text,
            short_answer="yes" if job.mode == JobMode.DIRECT else "",
        )
        call = ModelCall(
            model_ref=job.model,
            system=prompt.text,
            messages=prompt.messages(),
            prompts=(prompt,),
            purpose=SpendPurpose.TRIAGE,
            job_id=job.id,
        )
        try:
            return await kit.models.structured(call, Amendment)
        except InvalidAnswer as error:
            log.warning("Nothing was read from %s: %s", command.id, error.message)
            return Amendment()


def _waiting(job_id: str) -> Select[CommandRow]:
    return (
        select(CommandRow)
        .where(
            CommandRow.job_id == job_id,
            CommandRow.kind.in_((CommandKind.STEER, CommandKind.REVISE)),
            CommandRow.status == CommandStatus.APPLIED,
            CommandRow.lines_read_at.is_(None),
            # What was decided stands beside the lines already, and a finding is not a wish.
            CommandRow.text != PUT_TOGETHER,
            ~CommandRow.text.startswith(f"{PUT_TOGETHER}\n\n"),
        )
        .order_by(CommandRow.number)
    )


async def _clauses(session: AsyncSession, job_id: str) -> Sequence[ClauseRow]:
    query = select(ClauseRow).where(ClauseRow.job_id == job_id).order_by(ClauseRow.number)
    return (await session.scalars(query)).all()


# --- What becomes of it --------------------------------------------------------------


@dataclass
class _Lines:
    """The brief while an instruction is written into it."""

    session: AsyncSession
    job: JobRow
    command: CommandRow
    rows: list[ClauseRow]
    touched: list[ClauseRow]

    def add(self, text: str, words: str, how_checked: str = "") -> None:
        same = next((each for each in self.rows if self._is_the_same(each, text, words)), None)
        if same is not None:
            if not same.active and same.command_id == self.command.id:
                same.active = True  # the instruction was taken back, and holds again
                self.touched.append(same)
            return
        clause = ClauseRow(
            job_id=self.job.id,
            number=max((each.number for each in self.rows), default=0) + 1,
            text=text,
            origin=ClauseOrigin.READ,
            how_checked=how_checked,
            words=words,
            command_id=self.command.id,
            round=self.command.round,
        )
        self.session.add(clause)
        self.rows.append(clause)
        self.touched.append(clause)

    def note(self, clause: ClauseRow, words: str, suggestion: str = "") -> None:
        """The line keeps its text. The person's words beside it count more."""
        later = SaidLater(command_id=self.command.id, words=words, suggestion=suggestion)
        known = [(each["command_id"], each["words"]) for each in clause.changed_by]
        if (later.command_id, later.words) not in known:
            clause.changed_by = [*clause.changed_by, later.model_dump(mode="json")]
            self.touched.append(clause)

    def _is_the_same(self, clause: ClauseRow, text: str, words: str) -> bool:
        if clause.command_id == self.command.id and _plain(clause.words) == _plain(words):
            return True
        return clause.active and _plain(clause.text) == _plain(text)


async def _store(
    hold: Hold, session: AsyncSession, job: JobRow, command_id: str, found: Amendment
) -> None:
    """All of it or nothing, together with the note that it was read."""
    kit, now = hold.kit, hold.kit.clock.now()
    command = await session.get_one(CommandRow, command_id, populate_existing=True)
    if command.withdrawn_at is not None or command.lines_read_at is not None:
        return
    command.lines_read_at = now
    lines = _Lines(session, job, command, list(await _clauses(session, job.id)), [])
    grew = job.mode == JobMode.DIRECT and found.substantial
    if grew:
        job.mode = JobMode.SUBSTANTIAL
        await _promise(hold, session, job, found.deliverables)
    if job.mode == JobMode.SUBSTANTIAL:
        job.to_choose |= found.chooses
        _read(lines, found)
        if grew and not any(each.active and each.required for each in lines.rows):
            text = " ".join(command.text.split())[:_LONGEST_LINE]
            lines.add(text, text)
    for words in list(dict.fromkeys(found.limits))[:_MOST_LINES]:
        if said_in(words, command.text):
            text = f"“{words}” was not set as a limit. Change it under Limits."
            why = "What a job may use is changed there, and never read out of an instruction."
            session.add(DecisionRow(job_id=job.id, text=text, rationale=why, by="engine", at=now))
            await kit.events.append(session, job.id, "decision", {"text": text})
    for clause in lines.touched:
        if any(each["command_id"] == command.id for each in clause.changed_by):
            await points_give_way(session, clause, command.id)
    version = None
    if lines.touched or grew:
        await session.flush()
        await accept_no_longer(session, [each.id for each in lines.touched])
        numbers = [each.number for each in lines.touched]
        note = f"Read from what {command.by} said."
        # The agent has the instruction itself, word for word, so this is no news to it.
        data = {"numbers": numbers, "command_id": command.id}
        brief = await add_version(session, kit.events, job, "agent", now, note, data, known=True)
        version = brief.version
    data = {
        "command_id": command.id,
        "clause_ids": [each.id for each in lines.touched],
        "version": version,
    }
    await kit.events.append(session, job.id, "brief.read", data)


def _read(lines: _Lines, found: Amendment) -> None:
    said = lines.command.text
    by_number = {each.number: each for each in lines.rows if each.active}
    for wanted in found.lines[:_MOST_LINES]:
        words = " ".join(wanted.words.split())
        if is_polite(words) or not carried_by(words, words, said):
            continue  # not their words, or a "not" was left behind before them
        if wanted.line and (clause := by_number.get(wanted.line)):
            lines.note(clause, words, " ".join(wanted.text.split()))
        elif not wanted.line:
            lines.add(_faithful(wanted, words, said), words, wanted.how_checked)
    pointed_at = next((each for each in lines.rows if each.id == lines.command.clause_id), None)
    if pointed_at and pointed_at.active and pointed_at not in lines.touched:
        lines.note(pointed_at, said)  # the person said which line it is about


def _faithful(wanted: ReadLine, words: str, said: str) -> str:
    """The model's sentence, unless it lost or added something that can be checked."""
    text = " ".join(wanted.text.split())
    meant = with_its_not(text, words, said)
    keeps_all = text and carried_by(text, meant, meant) and carried_by(meant, text, text)
    return text if keeps_all else words


def with_its_not(text: str, words: str, said: str) -> str:
    """The `words` that `text` was read from, with the "not" that it adds, where it may."""
    adds = negation(text) and not negation(words) and _may_deny(text, words, said)
    return f"not {words}" if adds else words


def _may_deny(text: str, words: str, said: str) -> bool:
    """ "Nothing else" for "just the number", "has no prices" for "drop the prices", or a denial
    that it takes over from another sentence of what was said, with most of what only that sentence
    speaks of. "Do not send the number" is none of these."""
    if _RESTRICTS.search(words) and _BESIDES.search(text):
        return True
    if _LEAVES_OUT.search(words) and not _LEAVES_OUT.search(text):
        return True
    has, own = _telling(text), _telling(words)
    denied = [_telling(each) - own for each in _SENTENCES.split(said) if negation(each)]
    return any(2 * len(each & has) > len(each) for each in denied)


def _telling(text: str) -> set[str]:
    return {word for word in _TELLING.findall(text.casefold()) if not negation(word)}


async def _promise(
    hold: Hold, session: AsyncSession, job: JobRow, wanted: Sequence[WantedDeliverable]
) -> None:
    """The files of the larger work, beside the short answer that is there already."""
    named = {(each.kind, each.title): each.used for each in wanted}
    unnamed = {(DeliverableKind.ANSWER, job.title): Used.HERE}
    for (kind, title), used in list((named or unnamed).items())[:_MOST_FILES]:
        await hold.kit.deliverables.add(session, job.id, kind, title, used=used)


def _plain(text: str) -> str:
    return normalise(text).text.strip(" .")
