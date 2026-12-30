"""Changing the limits or the model of a job that has started."""

from typing import Any

from dobby.actions.ledger import Actions
from dobby.actions.policy import Policy
from dobby.checks import Checks
from dobby.contract import EffectiveLimits, JobStatus, Limits, Person
from dobby.core.clock import Clock
from dobby.core.errors import Conflict, Invalid
from dobby.organisation.access import Authority, require_job
from dobby.organisation.preferences import Preferences
from dobby.store.events import EventLog
from dobby.store.session import Database
from dobby.store.tables import DecisionRow, JobRow

from .limits import require_allowed, with_change
from .models import ModelChoices
from .state import is_final, move

# What a person sets on purpose for one job. Their later word replaces what the request said.
AMOUNTS = ("budget_usd", "deadline_at", "working_minutes")


class Terms:
    def __init__(
        self,
        database: Database,
        events: EventLog,
        clock: Clock,
        preferences: Preferences,
        policy: Policy,
        actions: Actions,
        checks: Checks,
        models: ModelChoices,
    ) -> None:
        self._database = database
        self._events = events
        self._clock = clock
        self._preferences = preferences
        self._policy = policy
        self._actions = actions
        self._checks = checks
        self._models = models

    async def change_limits(self, job_id: str, change: Limits, person: Person) -> EffectiveLimits:
        """Change the limits that `change` states. One set to null or empty follows the defaults."""
        settings = await self._preferences.get()
        now = self._clock.now()
        require_allowed(change, settings.organisation, now)
        async with self._database.session() as session:
            job = await require_job(session, person, job_id, Authority.CHANGE, lock=True)
            if is_final(job):
                raise Conflict("This job has ended. Send a revision, then change its limits.")
            if change.allowed_models and job.model not in change.allowed_models:
                raise Invalid(
                    f"This job works with {job.model}, which these limits would not permit. Choose "
                    "another model for it first, or add this one to the list."
                )
            before = job.limits
            job.limits = with_change(before, change)
            job.updated_at = now
            replaced = _replace_those_of_the_brief(job, change)
            if replaced:
                text = "The limits set here replace those in the brief."
                why = f"{person.name} changed: {', '.join(replaced)}."
                session.add(
                    DecisionRow(job_id=job_id, text=text, rationale=why, by=person.name, at=now)
                )
            if (changed := _changed(before, job.limits)) or replaced:
                data = {"changes": changed, "replaced": replaced}
                await self._events.append(session, job_id, "limits.changed", data, person.name)
                if job.waiting_for == "limit":
                    to = JobStatus.QUEUED
                    await move(session, self._events, job, to, at=now, actor=person.name)
        if changed or replaced:
            await self._actions.reconsider(job_id)  # an approval may no longer be permitted
            await self._checks.plan(job_id)
        return await self._policy.effective(job_id)

    async def change_model(
        self, job_id: str, model: str | None, review_model: str | None, person: Person
    ) -> list[str]:
        """Use another model from the next step on. None leaves that one as it is.

        Returns what the change means for cost, privacy and quality. A person who names a model
        has decided, so this also settles a job that waits to be allowed to switch.
        """
        settings = await self._preferences.get()
        limits = await self._limits(job_id, person)
        for ref in filter(None, (model, review_model)):
            await self._models.require_usable(ref, settings, limits)
        async with self._database.session() as session:
            job = await require_job(session, person, job_id, Authority.CHANGE)
            before = job.model
        meaning = await self._models.differences(before, model) if model and model != before else []
        now = self._clock.now()
        async with self._database.session() as session:
            job = await require_job(session, person, job_id, Authority.CHANGE, lock=True)
            if is_final(job):
                raise Conflict("This job has ended. Send a revision, then change its model.")
            data: dict[str, Any] = {}
            if model and model != job.model:
                data |= {"from": job.model, "to": model, "meaning": meaning}
                text = f"Use {model} instead of {job.model}."
                session.add(
                    DecisionRow(
                        job_id=job_id,
                        text=text,
                        rationale=" ".join(meaning),
                        by=person.name,
                        at=now,
                    )
                )
                job.model = model
            if review_model and review_model != job.review_model:
                data |= {"review_from": job.review_model, "review_to": review_model}
                job.review_model = review_model
            job.updated_at = now
            if data:
                await self._events.append(session, job_id, "model.changed", data, person.name)
            if job.waiting_for == "model":
                await move(session, self._events, job, JobStatus.QUEUED, at=now, actor=person.name)
        return meaning

    async def _limits(self, job_id: str, person: Person) -> EffectiveLimits:
        async with self._database.session() as session:
            await require_job(session, person, job_id, Authority.CHANGE)
        return await self._policy.effective(job_id)


def _replace_those_of_the_brief(job: JobRow, change: Limits) -> list[str]:
    """Drop what the request said about an amount that the person states anew, and name it.

    The strictest layer wins, so “spend at most $1” in the request would otherwise hold a job
    back whatever its person allows later. What it says about permissions, sites or models stays:
    those combine, and replacing them as a whole could permit what the person never mentioned.
    """
    stated = {name for name in AMOUNTS if getattr(change, name) is not None}
    replaced = sorted({line["field"] for line in job.brief_limits} & stated)
    if replaced:
        job.brief_limits = [line for line in job.brief_limits if line["field"] not in stated]
    return replaced


def _changed(before: dict[str, Any], after: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        {"field": field, "before": before.get(field), "after": after.get(field)}
        for field in sorted(before.keys() | after.keys())
        if before.get(field) != after.get(field)
    ]
