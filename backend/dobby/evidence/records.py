"""Reading claims and their passages back from the database."""

import re
from collections import defaultdict
from collections.abc import Mapping, Sequence, Set
from dataclasses import dataclass
from types import MappingProxyType

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.contract import Claim, Evidence, Located, Support
from dobby.store.tables import ClaimRow, DeliverableRow, DeliverableVersionRow, EvidenceRow

_HEADING_MARK = re.compile(r"^#{1,6}\s+", re.MULTILINE)
_BREAK = re.compile(r"(?<=[.!?])[\"”’)]*\s+|\s*\n\s*")  # after a sentence or a line


@dataclass(frozen=True)
class ClaimRecord:
    row: ClaimRow
    evidence: list[EvidenceRow]


async def load_claims(session: AsyncSession, job_id: str) -> list[ClaimRecord]:
    """By number, each with its passages in the order they were given."""
    claims = (
        await session.scalars(
            select(ClaimRow).where(ClaimRow.job_id == job_id).order_by(ClaimRow.number)
        )
    ).all()
    passages = await session.scalars(
        select(EvidenceRow)
        .join(ClaimRow, ClaimRow.id == EvidenceRow.claim_id)
        .where(ClaimRow.job_id == job_id)
        .order_by(EvidenceRow.id)
    )
    by_claim: dict[str, list[EvidenceRow]] = defaultdict(list)
    for passage in passages:
        by_claim[passage.claim_id].append(passage)
    return [ClaimRecord(claim, by_claim[claim.id]) for claim in claims]


def as_contract(
    records: Sequence[ClaimRecord], barred: Mapping[str, str] = MappingProxyType({})
) -> list[Claim]:
    """`barred` are the sources that support nothing any more, with the reason. What was quoted
    from them counts as not found."""
    numbers = {record.row.id: record.row.number for record in records}
    return [
        Claim(
            id=record.row.id,
            number=record.row.number,
            text=record.row.text,
            kind=record.row.kind,
            working=record.row.working,
            inputs=[numbers[each] for each in record.row.input_ids if each in numbers],
            guesses=record.row.guesses,
            warnings=record.row.warnings,
            deliverable_ids=record.row.deliverable_ids,
            evidence=[_as_shown(row, barred.get(row.source_id, "")) for row in record.evidence],
        )
        for record in records
    ]


def _as_shown(row: EvidenceRow, barred: str) -> Evidence:
    """With what stands around the passage as a reader wants it: whole sentences, and headings
    without their marks. The row keeps the source as it is, for the checks that look there."""
    before, after = _HEADING_MARK.sub("", row.before), _HEADING_MARK.sub("", row.after)
    if (row.start or 0) > len(row.before):  # it begins somewhere in a sentence
        before = before[next((m.end() for m in _BREAK.finditer(before) if before[m.end() :]), 0) :]
    if end := max((m.end() for m in _BREAK.finditer(after) if after[: m.end()].strip()), default=0):
        after = after[:end].rstrip()
    shown = Evidence.model_validate(row).model_copy(update={"before": before, "after": after})
    if not barred:
        return shown
    gone = {"located": Located.NOT_FOUND, "warnings": [f"{barred}."], "support": Support.NOT_JUDGED}
    return shown.model_copy(update=gone)


def claims_behind(records: Sequence[ClaimRecord], numbers: Set[int]) -> set[int]:
    """Numbers of the claims that the given ones follow from, directly or not."""
    by_id = {record.row.id: record.row for record in records}
    waiting = [row for row in by_id.values() if row.number in numbers]
    reached: set[int] = set()
    while waiting:
        for claim_id in waiting.pop().input_ids:
            if (row := by_id.get(claim_id)) and row.number not in reached:
                reached.add(row.number)
                waiting.append(row)
    return reached


async def current_texts(session: AsyncSession, job_id: str) -> dict[str, str]:
    """Where the words of each deliverable's current version are stored: id to blob name."""
    rows = await session.execute(
        select(DeliverableRow.id, DeliverableVersionRow.text_sha256)
        .join(
            DeliverableVersionRow,
            (DeliverableVersionRow.deliverable_id == DeliverableRow.id)
            & (DeliverableVersionRow.number == DeliverableRow.current_version),
        )
        .where(DeliverableRow.job_id == job_id, DeliverableVersionRow.text_sha256.is_not(None))
        .order_by(DeliverableRow.created_at, DeliverableRow.id)
    )
    return {deliverable_id: sha for deliverable_id, sha in rows if sha}
