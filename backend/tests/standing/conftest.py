"""Standing work with its clock, its pages and its runs in the hands of the test."""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

import pytest
from sqlalchemy import func, select

from dobby.contract import (
    DeliverableKind,
    EndedBy,
    JobStatus,
    Person,
    StandingWork,
    StandingWrite,
    Trigger,
    TriggerKind,
)
from dobby.services import Services
from dobby.sources.fetched import Fetched, FetchOutcome
from dobby.store.job_state import move
from dobby.store.tables import FactRow, JobRow, OutcomeRow, QuestionRow, TriggerDeliveryRow
from tests.support.company import model, owner, people
from tests.support.points import point

__all__ = ["model", "owner", "people"]

QUESTION = "Which class do you fly?"


@dataclass
class Office:
    """Sets up standing work as Ann, and plays the engine that finishes its jobs."""

    services: Services
    ann: Person

    async def add(self, trigger: Trigger, **changes: Any) -> StandingWork:
        values: dict[str, Any] = {
            "title": "Fares",
            "request": "Look up the fares.",
            "trigger": trigger,
        }
        write = StandingWrite(**values | changes)
        return await self.services.standing.add(write, self.ann)

    async def read(self, standing_id: str) -> StandingWork:
        found = await self.services.standing.visible(self.ann)
        return next(work for work in found if work.id == standing_id)

    async def jobs(self, standing_id: str) -> list[JobRow]:
        """Its runs, the first one first."""
        query = select(JobRow).where(JobRow.standing_id == standing_id).order_by(JobRow.id)
        async with self.services.database.session() as session:
            return list(await session.scalars(query))

    async def finish(
        self,
        standing_id: str,
        text: str = "",
        *,
        status: JobStatus = JobStatus.COMPLETE,
        headline: str = "Here are the fares.",
        facts: dict[str, str] | None = None,
        ended_by: EndedBy = EndedBy.HANDED_IN,
    ) -> str:
        """The latest run ends with this report."""
        job_id = (await self.jobs(standing_id))[-1].id
        now = self.services.clock.now()
        async with self.services.database.session() as session:
            job = await session.get_one(JobRow, job_id)
            job.headline = headline
            await move(session, self.services.events, job, JobStatus.RUNNING, at=now)
            await move(session, self.services.events, job, status, at=now)
            session.add(
                OutcomeRow(
                    job_id=job_id,
                    round=job.round,
                    status=status,
                    headline=headline,
                    ended_by=ended_by,
                    decided_at=now,
                )
            )
            session.add_all(
                FactRow(job_id=job_id, key=key, value=value, changed_at=now)
                for key, value in (facts or {}).items()
            )
        if text:
            deliverables = self.services.deliverables
            made = await deliverables.create(job_id, DeliverableKind.DOCUMENT, "Report")
            await deliverables.write(job_id, made.id, text.encode())
        return job_id

    async def wait(self, standing_id: str, waiting_for: str = "question") -> JobRow:
        """The latest run has come to where only a person can help."""
        job_id, now = (await self.jobs(standing_id))[-1].id, self.services.clock.now()
        async with self.services.database.session() as session:
            job = await session.get_one(JobRow, job_id)
            await move(session, self.services.events, job, JobStatus.RUNNING, at=now)
            to = JobStatus.WAITING
            await move(session, self.services.events, job, to, at=now, waiting_for=waiting_for)
            if waiting_for == "question":
                last = select(func.max(QuestionRow.number)).where(QuestionRow.job_id == job_id)
                number = (await session.scalar(last) or 0) + 1
                session.add(point(job_id, now, number, text=QUESTION))
        return job

    async def news(self, standing_id: str) -> list[int]:
        """Which of its runs had something to say, the first being 1."""
        delivery = TriggerDeliveryRow
        query = select(delivery.job_id).where(delivery.standing_id == standing_id, delivery.told)
        async with self.services.database.session() as session:
            told = set(await session.scalars(query))
        runs = await self.jobs(standing_id)
        return [number for number, job in enumerate(runs, start=1) if job.id in told]

    async def paused(self, person: Person | None = None) -> list[str]:
        """What the desk of this person says about work that Dobby stopped."""
        attention = (await self.services.desks.read(person or self.ann)).attention
        return [f"{item.text} {item.detail}" for item in attention if item.kind == "standing"]

    async def tick(self, seconds: float = 0) -> int:
        """Let time pass, and let the worker look once."""
        self.services.clock.advance(seconds)  # ty: ignore[missing-attribute]
        return await self.services.scheduler.run_due()


@pytest.fixture
def office(services: Services, people: dict[str, Person], model: str) -> Office:
    return Office(services, people["Ann"])


@dataclass
class Page:
    """The page that is watched. An empty text means that it cannot be reached."""

    text: str = "The ticket costs 41 euros."
    looks: list[str] = field(default_factory=list)


@pytest.fixture
def page(services: Services, monkeypatch: pytest.MonkeyPatch) -> Page:
    page = Page()

    async def get(url: str, **_: object) -> Fetched:
        page.looks.append(url)
        if not page.text:
            problem = "The site did not answer."
            return Fetched(FetchOutcome.UNREACHABLE, url, url, message=problem)
        body = f"<html><body><main><p>{page.text}</p></main></body></html>"
        return Fetched(
            FetchOutcome.OK, url, url, media_type="text/html", charset="utf-8", data=body.encode()
        )

    monkeypatch.setattr(services.fetcher, "get", get)
    return page


def every_day_at_ten() -> Trigger:
    return Trigger(kind=TriggerKind.CRON, cron="0 10 * * *")


def once(at: datetime) -> Trigger:
    return Trigger(kind=TriggerKind.ONCE, at=at)


def webhook() -> Trigger:
    return Trigger(kind=TriggerKind.WEBHOOK)


def watching(url: str = "https://example.com/fares", minutes: int = 60) -> Trigger:
    return Trigger(kind=TriggerKind.PAGE_CHANGE, url=url, every_minutes=minutes)
