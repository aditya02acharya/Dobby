"""What a result asks, with the answers that were given, for whoever reads it.

A digest is stored as it was decided. Who answered, and what this reader may answer or leave, is
put to it on reading.
"""

from collections.abc import Collection, Mapping, Sequence

from sqlalchemy import ColumnElement, select
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.contract import FINAL_STATUSES, Ask, Digest, Given, StillToDo
from dobby.organisation.access import Authority
from dobby.store.tables import AskAnswerRow, JobRow, OutcomeRow


def with_answers(digest: Digest, rows: Sequence[AskAnswerRow]) -> Digest:
    """`rows` are those of its round. What an answer settled is not open any more, and stands
    first, in the order of the answers."""
    given = {row.ask_id: row for row in sorted(rows, key=lambda each: (each.at, each.id))}
    shown = {each.id for each in digest.asks}
    settled = [Ask.model_validate(row.asked) for id_, row in given.items() if id_ not in shown]
    asks = [
        each.model_copy(update={"given": _given(given[each.id])}) if each.id in given else each
        for each in (*settled, *digest.asks)
    ]
    return digest.model_copy(update={"asks": asks})


async def still_open(session: AsyncSession, *of: ColumnElement[bool]) -> dict[str, Digest]:
    """For jobs that have ended, by id: what their last result asks, without what was answered.
    `of` are conditions on `JobRow`."""
    query = (
        select(OutcomeRow.job_id, OutcomeRow.digest)
        .join(JobRow, (JobRow.id == OutcomeRow.job_id) & (JobRow.round == OutcomeRow.round))
        .where(JobRow.status.in_(FINAL_STATUSES), OutcomeRow.digest_basis != "", *of)
    )
    found = {id_: Digest.model_validate(stored) for id_, stored in await session.execute(query)}
    if not found:
        return found
    answered = (
        select(AskAnswerRow.job_id, AskAnswerRow.ask_id)
        .join(JobRow, (JobRow.id == AskAnswerRow.job_id) & (JobRow.round == AskAnswerRow.round))
        .where(AskAnswerRow.job_id.in_(found))
    )
    closed = {(job_id, ask_id) for job_id, ask_id in await session.execute(answered)}
    for job_id, digest in found.items():
        digest.asks = [each for each in digest.asks if (job_id, each.id) not in closed]
    return found


def _given(row: AskAnswerRow) -> Given:
    return Given(
        answer=row.answer,
        words=row.words,
        files=row.before.get("files", []),
        by=row.by,
        at=row.at,
        command_id=row.command_id,
    )


def for_reader(
    digest: Digest, needs: Mapping[str, Authority], who_may: Mapping[Authority, Collection[str]]
) -> Digest:
    """`needs`: what it takes to close each check that can be closed. `who_may`: the names of those
    who can, for each authority that the reader does not have."""

    def names(ask: Ask) -> list[str]:
        missing = [who_may[each] for each in _of(ask, needs) if each in who_may]
        first = missing[0] if missing else []
        return [name for name in first if all(name in each for each in missing)]

    def may_leave(entry: StillToDo) -> bool:
        is_closable = all(each in needs or each.startswith("conflict:") for each in entry.covers)
        found = _of(entry, needs) - {Authority.CHANGE}
        return is_closable and bool(set(entry.covers) & needs.keys()) and not found & who_may.keys()

    return digest.model_copy(
        update={
            "asks": [each.model_copy(update={"may_answer": names(each)}) for each in digest.asks],
            "still_to_do": [
                each.model_copy(update={"may_leave": may_leave(each)})
                for each in digest.still_to_do
            ],
        }
    )


def _of(part: Ask | StillToDo, needs: Mapping[str, Authority]) -> set[Authority]:
    return {Authority.CHANGE, *(needs[each] for each in part.covers if each in needs)}
