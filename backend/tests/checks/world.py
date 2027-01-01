"""A job with everything the checks look at, built through real tables and services."""

import io
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any

import openpyxl
from sqlalchemy import func, select

from dobby.checks import Checks, Gate
from dobby.contract import (
    ActionStatus,
    Check,
    CheckStatus,
    Claim,
    ClaimKind,
    ClauseOrigin,
    DeliverableKind,
    JobMode,
    JobStatus,
    Outcome,
    Person,
    Phase,
    SourceKind,
    StrandRole,
    Verb,
)
from dobby.core.canonical import canonical_json, sha256
from dobby.engine.handover import end_assistant
from dobby.evidence.claims import QuoteIn
from dobby.services import Services
from dobby.store.tables import (
    ActionRow,
    BriefRow,
    CheckRow,
    ClauseRow,
    FactRow,
    JobRow,
    MessageKind,
    MessageRow,
    SourceRow,
    StrandRow,
    StrandStatus,
    ToolCallRow,
    ToolCallState,
)
from tests.support.rows import MOMENT, job_row

from .reviewer import REVIEWER, WORKER


@dataclass
class World:
    services: Services
    gateway_id: str
    owner: Person
    job_id: str = ""
    _calls: int = 0

    @property
    def checks(self) -> Checks:
        return self.services.checks

    @property
    def gate(self) -> Gate:
        return self.services.gate

    async def job(
        self,
        request: str = "Compare the two suppliers.",
        clauses: Sequence[str] = (),
        **changes: Any,
    ) -> str:
        values: dict[str, Any] = {
            "request": request,
            "model": f"{self.gateway_id}/{WORKER}",
            "review_model": f"{self.gateway_id}/{REVIEWER}",
            "limits": {"budget_usd": "5"},
            "requested_by_id": self.owner.id,
            "status": JobStatus.RUNNING,
            "phase": Phase.CHECK,
            "mode": JobMode.SUBSTANTIAL,
        }
        async with self.services.database.session() as session:
            row = job_row(**values | changes)
            session.add(row)
            await session.flush()
            self.job_id = row.id
            session.add(BriefRow(job_id=row.id, version=1, author="engine", created_at=MOMENT))
            for number, text in enumerate(clauses, start=1):
                session.add(
                    ClauseRow(job_id=row.id, number=number, text=text, origin=ClauseOrigin.READ)
                )
        return self.job_id

    async def add(self, *rows: Any) -> None:
        async with self.services.database.session() as session:
            session.add_all(rows)

    async def deliver(
        self,
        content: str | bytes,
        *,
        kind: DeliverableKind = DeliverableKind.DOCUMENT,
        filename: str = "report.md",
    ) -> str:
        """Write the next version of the file, and return the deliverable's id."""
        data = content.encode() if isinstance(content, str) else content
        deliverables = self.services.deliverables
        known = {each.filename: each.id for each in await deliverables.of_job(self.job_id)}
        if filename not in known:
            title = filename.rpartition(".")[0].capitalize()
            new = await deliverables.create(self.job_id, kind, title, filename)
            known[filename] = new.id
        await deliverables.write(self.job_id, known[filename], data)
        return known[filename]

    async def source(self, text: str, title: str = "Offer", **changes: Any) -> SourceRow:
        values: dict[str, Any] = {
            "kind": SourceKind.WEB,
            "url": f"https://example.com/{title.lower().replace(' ', '-')}",
            "retrieved_at": MOMENT,
        }
        sha = await self.services.blobs.put(text.encode())
        async with self.services.database.session() as session:
            count = await session.scalar(
                select(func.count()).where(SourceRow.job_id == self.job_id)
            )
            row = SourceRow(
                job_id=self.job_id,
                number=(count or 0) + 1,
                title=title,
                sha256=sha,
                text_sha256=sha,
                size_chars=len(text),
                **values | changes,
            )
            session.add(row)
        return row

    async def claim(self, text: str, source: SourceRow, quote: str, **changes: Any) -> Claim:
        return await self.services.evidences.claim(
            self.job_id,
            text,
            changes.pop("kind", ClaimKind.FINDING),
            [QuoteIn(source=source.number, quote=quote)],
            **changes,
        )

    async def action(self, title: str = "Send the offer", **changes: Any) -> ActionRow:
        payload = changes.pop("payload", {"body": "Dear partner"})
        destination = changes.pop("destination", "partner@example.com")
        canonical = canonical_json(
            {"tool": "send_email", "payload": payload, "destination": destination, "terms": ""}
        )
        values: dict[str, Any] = {
            "verb": Verb.SHARE,
            "fingerprint": sha256(canonical),
            "status": ActionStatus.CONFIRMED,
            "receipt": "Accepted by the mail server as 42",
            "decided_by": "Owner",
            "proposed_at": MOMENT,
        }
        row = ActionRow(
            job_id=self.job_id,
            tool="send_email",
            title=title,
            destination=destination,
            canonical=canonical,
            **values | changes,
        )
        await self.add(row)
        return row

    async def fact(self, key: str, value: str, deliverable_ids: list[str], unit: str = "") -> None:
        row = FactRow(
            job_id=self.job_id,
            key=key,
            value=value,
            unit=unit,
            deliverable_ids=deliverable_ids,
            changed_at=MOMENT,
        )
        await self.add(row)

    async def tool_call(
        self,
        tool: str,
        arguments: dict[str, Any],
        data: dict[str, Any] | None = None,
        state: ToolCallState = ToolCallState.DONE,
        finished_at: datetime | None = None,
        result: str = "",
    ) -> None:
        """A tool that the agent has used."""
        strand = StrandRow(
            job_id=self.job_id, role=StrandRole.LEAD, title="Lead", model="m", created_at=MOMENT
        )
        await self.add(strand)
        message = MessageRow(
            job_id=self.job_id,
            strand_id=strand.id,
            position=1,
            role="assistant",
            kind=MessageKind.SAID,
            raw={},
            created_at=MOMENT,
        )
        await self.add(message)
        self._calls += 1
        call = ToolCallRow(
            job_id=self.job_id,
            number=self._calls,
            strand_id=strand.id,
            message_id=message.id,
            call_id="1",
            step=1,
            tool=tool,
            arguments=arguments,
            effect=True,
            state=state,
            data=data or {},
            result=result,
            finished_at=finished_at,
        )
        await self.add(call)

    async def assistant(
        self, title: str, *ends: tuple[StrandStatus, str, str], lines: Sequence[int] = ()
    ) -> None:
        """One of this round. How it ended each time, by whom, and what it reported."""
        now = self.services.clock.now()
        async with self.services.database.session() as session:
            job = await session.get_one(JobRow, self.job_id)
            strand = StrandRow(
                job_id=self.job_id,
                role=StrandRole.ASSISTANT,
                title=title,
                model="m",
                round=job.round,
                lines=list(lines),
                created_at=now,
            )
            session.add(strand)
            await session.flush()
            for status, actor, report in ends:
                await end_assistant(
                    session, self.services.events, strand, status, at=now, report=report,
                    actor=actor,
                )  # fmt: skip

    async def change(self, table: type[Any], row_id: Any, **values: Any) -> None:
        async with self.services.database.session() as session:
            row = await session.get_one(table, row_id)
            for name, value in values.items():
                setattr(row, name, value)

    async def row(self) -> JobRow:
        async with self.services.database.session() as session:
            return await session.get_one(JobRow, self.job_id)

    async def run(self) -> dict[str, Check]:
        """Results by the key of the check. Where a check has several rows, the worst counts."""
        return await self._by_key(await self.checks.run(self.job_id))

    async def now(self) -> dict[str, Check]:
        return await self._by_key(await self.checks.list(self.job_id))

    async def stale(self) -> list[tuple[str, Check]]:
        """The checks that something has overtaken, with their keys."""
        keys = await self._keys()
        checks = await self.checks.list(self.job_id)
        return [(keys[each.id], each) for each in checks if each.status == CheckStatus.STALE]

    async def _keys(self) -> dict[str, str]:
        async with self.services.database.session() as session:
            rows = await session.execute(
                select(CheckRow.id, CheckRow.runner).where(CheckRow.job_id == self.job_id)
            )
            return {row.id: row.runner for row in rows}

    async def _by_key(self, checks: Sequence[Check]) -> dict[str, Check]:
        keys = await self._keys()
        settled = {CheckStatus.PASSED, CheckStatus.WAIVED}
        found: dict[str, Check] = {}
        for check in checks:
            key = keys[check.id]
            if key not in found or found[key].status in settled:
                found[key] = check
        return found

    async def decide(self) -> Outcome:
        await self.checks.run(self.job_id)
        return await self.gate.decide(self.job_id)


def workbook(cells: dict[str, Any], formats: dict[str, str] | None = None) -> bytes:
    book = openpyxl.Workbook()
    sheet = book.worksheets[0]
    sheet.title = "Costs"
    for cell, value in cells.items():
        sheet[cell] = value
    for cell, number_format in (formats or {}).items():
        sheet[cell].number_format = number_format
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()
