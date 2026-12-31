"""The choices of a job as they stand, held against what its files recommend."""

import asyncio
import re
from collections.abc import Collection, Sequence

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.contract import Choice
from dobby.core.errors import NotFound
from dobby.evidence.records import current_texts
from dobby.store.blobs import Blobs
from dobby.store.session import Database
from dobby.store.tables import ChoiceRow, ClaimRow

from .agreement import disagreement, marked
from .view import as_contract, matter_of
from .workbook import choice_workbook


class ChoiceReader:
    def __init__(self, database: Database, blobs: Blobs) -> None:
        self._database = database
        self._blobs = blobs

    async def of_job(self, job_id: str) -> list[Choice]:
        async with self._database.session() as session:
            rows = await choice_rows(session, job_id)
            stored = await current_texts(session, job_id) if rows else {}
        texts = [await self._blobs.get_text(sha) for sha in stored.values()]
        return [as_contract(row, text_says(row, texts)) for row in rows]

    async def one(self, job_id: str, choice_id: str) -> Choice:
        for each in await self.of_job(job_id):
            if each.id == choice_id:
                return each
        raise NotFound("This job has no such choice. Reload the job.")

    async def workbook(self, job_id: str, choice_id: str) -> tuple[str, bytes]:
        """Its name and its content."""
        async with self._database.session() as session:
            row = await session.get(ChoiceRow, choice_id)
            if row is None or row.job_id != job_id:
                raise NotFound("This job has no such choice. Reload the job.")
            claims = await session.execute(
                select(ClaimRow.number, ClaimRow.text).where(ClaimRow.job_id == job_id)
            )
            sources = {each.number: each.text for each in claims}
        matter = matter_of(row)
        data = await asyncio.to_thread(choice_workbook, matter, sources, row.changed_at)
        name = re.sub(r"[^\w -]+", "", matter.question).strip()[:60] or "Choice"
        return f"{name}.xlsx", data


async def choice_rows(session: AsyncSession, job_id: str) -> Sequence[ChoiceRow]:
    query = select(ChoiceRow).where(ChoiceRow.job_id == job_id).order_by(ChoiceRow.number)
    return (await session.scalars(query)).all()


def text_says(row: ChoiceRow, texts: Collection[str]) -> str:
    """Where they recommend something else than what comes first."""
    found = [each for text in texts for each in marked(text, row.claim_number)]
    return disagreement(matter_of(row), found)
