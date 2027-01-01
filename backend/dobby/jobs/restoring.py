"""Going back to what an earlier round ended with, in one transaction and in a person's name.

What people wrote, what was agreed, the files and the results of the checks are put back. What only
found something out stays: sources, claims and the conversation. What happened outside cannot be
taken back; the outcome says so (`checks.disclosures`).
"""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import delete, inspect, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.contract import Clause, CommandKind, CommandStatus, StrandRole
from dobby.core.errors import Conflict
from dobby.deliverables.facts import link_claims, link_new_version
from dobby.deliverables.page_sources import claims_in
from dobby.store.blobs import Blobs
from dobby.store.events import EventLog
from dobby.store.tables import (
    BriefRow,
    CheckRow,
    ChoiceRow,
    ClauseRow,
    CommandRow,
    DeliverableRow,
    DeliverableVersionRow,
    FactRow,
    JobFileRow,
    JobRow,
    LockedPassageRow,
    QuestionRow,
    RoundRow,
    StrandRow,
)

from .snapshots import read_back

_INSTRUCTIONS = (CommandKind.STEER, CommandKind.REVISE)
_COPIED = (
    "size_bytes",
    "sha256",
    "text_sha256",
    "picture_names",
    "pictures",
    "pages",
    "pdf_sha256",
    "rendered_from",
    "render_note",
    "rendered_at",
    "patch_sha256",
    "changes_sha256",
    "changes_at",
)


@dataclass(frozen=True)
class _Back:
    """Who goes back, where to, and when."""

    session: AsyncSession
    events: EventLog
    job: JobRow
    to: RoundRow
    ended_at: datetime
    by: str
    command_id: str  # the instruction that says so
    at: datetime


async def restore(
    session: AsyncSession,
    events: EventLog,
    blobs: Blobs,
    job: JobRow,
    number: int,
    command: CommandRow,
    at: datetime,
) -> dict[str, int]:
    """Everything as round `number` ended. Returns the version of each file that belongs to it."""
    to = await session.get(RoundRow, (job.id, number))
    if to is None or to.closed_at is None:
        raise Conflict(f"What round {number} ended with was not kept, so nobody can go back to it.")
    back = _Back(session, events, job, to, to.closed_at, command.by, command.id, at)
    await _withdraw_later_words(back)
    await _put_back_earlier_words(back)
    await _put_back_lines(back)
    await _put_back_answers(back)
    await _put_back_material(back)
    await _put_back_facts(back)
    await _put_back_choices(back)
    await _put_back_locks(back)
    versions = await _put_back_files(back, blobs)
    await _put_back_checks(back)
    job.mode, job.rules_version = to.mode, to.rules_version
    await events.append(session, job.id, "round.restored", {"number": number}, command.by)
    await session.flush()
    return versions


async def _withdraw_later_words(back: _Back) -> None:
    later = await back.session.scalars(
        select(CommandRow).where(
            CommandRow.job_id == back.job.id,
            CommandRow.round > back.to.number,
            CommandRow.kind.in_(_INSTRUCTIONS),
            CommandRow.id != back.command_id,
            CommandRow.withdrawn_at.is_(None),
        )
    )
    for command in later:
        if command.status != CommandStatus.SUPERSEDED:
            command.status = CommandStatus.WITHDRAWN
            command.withdrawn_at, command.withdrawn_by = back.at, back.by


async def _put_back_earlier_words(back: _Back) -> None:
    """What was taken back since held at the end of that round, and so did the lines read from it.
    So it holds again, also when it was going back to a round before it that took it back."""
    earlier = await back.session.scalars(
        select(CommandRow).where(
            CommandRow.job_id == back.job.id,
            CommandRow.round <= back.to.number,
            CommandRow.kind.in_(_INSTRUCTIONS),
            CommandRow.applied_at.is_not(None),
            CommandRow.withdrawn_at > back.ended_at,
        )
    )
    for command in earlier:
        command.status = CommandStatus.APPLIED
        command.withdrawn_at = command.withdrawn_by = None


async def _put_back_lines(back: _Back) -> None:
    """A line that came later stays in the record, taken out."""
    before = {line["id"]: line for line in back.to.clauses}
    query = select(ClauseRow).where(ClauseRow.job_id == back.job.id).order_by(ClauseRow.number)
    clauses = (await back.session.scalars(query)).all()
    for clause in clauses:
        if clause.id in before:
            _set(clause, read_back(ClauseRow, before[clause.id]))
        else:
            clause.active = False
    versions = await back.session.scalars(
        select(BriefRow).where(BriefRow.job_id == back.job.id).order_by(BriefRow.version)
    )
    briefs = versions.all()
    if not briefs:
        return  # a short answer never had one
    version = briefs[-1].version + 1
    then = next((row for row in reversed(briefs) if row.created_at <= back.ended_at), briefs[0])
    back.session.add(
        BriefRow(
            job_id=back.job.id,
            version=version,
            purpose=then.purpose,
            audience=then.audience,
            success=then.success,
            clauses=[Clause.model_validate(each).model_dump(mode="json") for each in clauses],
            author=back.by,
            note=f"As it was at the end of round {back.to.number}.",
            created_at=back.at,
        )
    )
    # `round.restored` tells the agent, and it finds the lines as they are now in its brief.
    lead = (StrandRow.job_id == back.job.id) & (StrandRow.role == StrandRole.LEAD)
    await back.session.execute(update(StrandRow).where(lead).values(told_brief=version))


async def _put_back_answers(back: _Back) -> None:
    """A question that only came up later is closed, as if this decision had replaced it."""
    rows = await back.session.scalars(select(QuestionRow).where(QuestionRow.job_id == back.job.id))
    for question in rows:
        if (before := back.to.answers.get(question.id)) is not None:
            _set(question, read_back(QuestionRow, before))
        elif question.replaced_by is None:
            question.replaced_by = back.command_id


async def _put_back_material(back: _Back) -> None:
    """What was there then, for what it was there then. An item that came later is taken away. A
    secret that is hidden now stays hidden: going back shows a model nothing that it may not see."""
    rows = await back.session.scalars(select(JobFileRow).where(JobFileRow.job_id == back.job.id))
    for row in rows:
        shows_secrets = row.show_secrets
        if (before := back.to.materials.get(row.letter)) is not None:
            _set(row, read_back(JobFileRow, before))
            row.show_secrets = row.show_secrets and shows_secrets
        elif row.removed_at is None:
            row.removed_at = back.at
        # What programs changed in the copy of it since. `tools/workcopy.py` starts it again from
        # the version that stands now.
        row.work_patch_sha256 = None


async def _put_back_facts(back: _Back) -> None:
    """Shared values. One that only came up later stays, as sources and claims do."""
    facts = await back.session.scalars(select(FactRow).where(FactRow.job_id == back.job.id))
    for fact in facts:
        then = back.to.facts.get(fact.id, fact.value)
        if then == fact.value:
            continue
        others = [each for each in fact.previous_values if each not in (then, fact.value)]
        fact.previous_values = [*others, fact.value]
        fact.value, fact.changed_at = then, back.at


async def _put_back_choices(back: _Back) -> None:
    """One that was only weighed later goes, because no file that stands now recommends by it."""
    rows = await back.session.scalars(select(ChoiceRow).where(ChoiceRow.job_id == back.job.id))
    for row in rows:
        if (before := back.to.choices.get(row.id)) is None:
            await back.session.delete(row)
        elif before["matter"] != row.matter or before["claim_number"] != row.claim_number:
            _set(row, {name: before[name] for name in ("matter", "claim_number", "question_id")})
            row.changed_at = back.at


async def _put_back_locks(back: _Back) -> None:
    of_job = select(DeliverableRow.id).where(DeliverableRow.job_id == back.job.id)
    query = select(LockedPassageRow).where(LockedPassageRow.deliverable_id.in_(of_job))
    now = {lock.id for lock in await back.session.scalars(query)}
    before = {lock["id"]: lock for lock in back.to.locks}
    gone = delete(LockedPassageRow).where(LockedPassageRow.id.in_(now - before.keys()))
    await back.session.execute(gone)
    back.session.add_all(
        LockedPassageRow(**read_back(LockedPassageRow, lock))
        for lock_id, lock in before.items()
        if lock_id not in now
    )


async def _put_back_files(back: _Back, blobs: Blobs) -> dict[str, int]:
    """The bytes of then become the newest version. Nobody's wording is fixed by that."""
    versions = {}
    for deliverable_id, then in back.to.versions_after.items():
        row = await back.session.get_one(DeliverableRow, deliverable_id)
        versions[row.id] = await _put_back_file(back, blobs, row, then)
    return versions


async def _put_back_file(back: _Back, blobs: Blobs, row: DeliverableRow, then: int) -> int:
    query = select(DeliverableVersionRow).where(DeliverableVersionRow.deliverable_id == row.id)
    stored = {version.number: version for version in await back.session.scalars(query)}
    before, now = stored.get(then), stored.get(row.current_version)
    if before is None:  # it was promised and not written yet
        row.current_version = 0
        await link_claims(back.session, row, set())
        return 0
    text = await blobs.get_text(before.text_sha256) if before.text_sha256 else ""
    if now is not None and now.sha256 == before.sha256:
        await link_new_version(back.session, row, text)  # what it was behind has gone back as well
        return row.current_version
    version = DeliverableVersionRow(
        deliverable_id=row.id,
        number=max(stored) + 1,
        author=back.by,
        note=f"As it was at the end of round {back.to.number}",
        base_version=before.number,
        created_at=back.at,
        **{name: getattr(before, name) for name in _COPIED},
    )
    back.session.add(version)
    row.current_version = version.number
    await link_new_version(back.session, row, text)
    named = claims_in(row.filename, await blobs.get(before.sha256), text)
    await link_claims(back.session, row, named)
    data = {
        "deliverable_id": row.id,
        "title": row.title,
        "filename": row.filename,
        "version": version.number,
        "author": version.author,
        "note": version.note,
    }
    await back.events.append(back.session, back.job.id, "deliverable.version", data)
    return version.number


async def _put_back_checks(back: _Back) -> None:
    """A result still counts only while what it was based on is the same (`checks.basis`), so
    nothing is paid for twice and nothing is taken on trust."""
    query = select(CheckRow).where(CheckRow.job_id == back.job.id)
    now = {check.id: check for check in await back.session.scalars(query)}
    before = [read_back(CheckRow, check) for check in back.to.checks]
    subjects = {_subject(values) for values in before}
    ids = {values["id"] for values in before}
    for check in now.values():
        if check.id not in ids and _subject(vars(check)) in subjects:  # planned anew since
            await back.session.delete(check)
    for values in before:
        then = CheckRow(**values)
        if check := now.get(then.id):
            # All of it: what is younger than the snapshot would keep a later round's finding.
            _set(check, {each.key: getattr(then, each.key) for each in inspect(CheckRow).columns})
        else:
            back.session.add(then)


def _subject(values: Mapping[str, Any]) -> tuple[Any, ...]:
    return values["runner"], values["deliverable_id"], values["clause_id"]


def _set(row: object, values: Mapping[str, Any]) -> None:
    for name, value in values.items():
        setattr(row, name, value)
