"""Jobs: starting, reading and steering them.

Every route names the authority it needs. Routes that change a job leave that check to the
service, which makes it in the same transaction as the change.
"""

from typing import Annotated

from fastapi import APIRouter, Header, Query

from dobby.contract import (
    AskAnswer,
    Brief,
    ClauseEdit,
    Command,
    CommandCreate,
    CommandEdit,
    EffectiveLimits,
    JobCard,
    JobCreate,
    JobDetail,
    JobPeople,
    JobStatus,
    Limits,
    ModelChange,
    Person,
    Question,
    QuestionAnswer,
    RoundCreate,
    SpendEntry,
    TraceEvent,
    Verdict,
    VerdictCreate,
)
from dobby.organisation.access import require_job
from dobby.services import Services

from .dependencies import CurrentPerson, Member, ServicesDep

router = APIRouter(prefix="/jobs", tags=["jobs"])


async def _require_visible(services: Services, person: Person, job_id: str) -> None:
    async with services.database.session() as session:
        await require_job(session, person, job_id)


@router.get("")
async def list_jobs(
    services: ServicesDep,
    person: CurrentPerson,
    status: Annotated[list[JobStatus] | None, Query()] = None,
    q: Annotated[str, Query(max_length=200)] = "",
    standing: str | None = None,
    before: str | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> list[JobCard]:
    """Newest first. For the next page, give the id of the last job as `before`."""
    return await services.jobs.find(
        person, statuses=status or (), text=q, standing_id=standing, before=before, limit=limit
    )


@router.post("", status_code=201)
async def create_job(
    wanted: JobCreate,
    services: ServicesDep,
    person: Member,
    idempotency_key: Annotated[str | None, Header(max_length=200)] = None,
) -> JobDetail:
    """The same `Idempotency-Key` returns the same job, so sending twice starts one."""
    job = await services.jobs.create(wanted, person, key=idempotency_key)
    return await services.jobs.detail(job.id, person)


@router.get("/{job_id}")
async def read_job(job_id: str, services: ServicesDep, person: CurrentPerson) -> JobDetail:
    await _require_visible(services, person, job_id)
    return await services.jobs.detail(job_id, person)


@router.delete("/{job_id}", status_code=204)
async def delete_job(job_id: str, services: ServicesDep, person: Member) -> None:
    await services.jobs.delete(job_id, person)


@router.get("/{job_id}/trace")
async def read_trace(
    job_id: str,
    services: ServicesDep,
    person: CurrentPerson,
    after: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=1000)] = 500,
) -> list[TraceEvent]:
    """Everything that happened, in order. For the next page, give the last `seq` as `after`."""
    await _require_visible(services, person, job_id)
    return await services.events.read(after, job_id=job_id, limit=limit)


@router.get("/{job_id}/spend")
async def read_spend(job_id: str, services: ServicesDep, person: CurrentPerson) -> list[SpendEntry]:
    await _require_visible(services, person, job_id)
    return await services.budget.entries(job_id)


@router.post("/{job_id}/commands", status_code=201)
async def send_command(
    job_id: str, wanted: CommandCreate, services: ServicesDep, person: Member
) -> Command:
    return await services.commands.send(job_id, wanted, person)


@router.patch("/{job_id}/commands/{command_id}")
async def change_command(
    job_id: str, command_id: str, wanted: CommandEdit, services: ServicesDep, person: Member
) -> Command:
    """Take an instruction back, or say that the brief covers it. Once a job has ended, this counts
    from its next round on."""
    return await services.commands.change(job_id, command_id, wanted, person)


@router.post("/{job_id}/asks/{ask_id}/answer")
async def answer_ask(
    job_id: str, ask_id: str, wanted: AskAnswer, services: ServicesDep, person: Member
) -> JobDetail:
    """A question about a job that has ended. No round starts with it."""
    await services.answers.answer(job_id, ask_id, wanted, person)
    return await services.jobs.detail(job_id, person)


@router.delete("/{job_id}/asks/{ask_id}/answer")
async def take_back_answer(
    job_id: str, ask_id: str, services: ServicesDep, person: Member
) -> JobDetail:
    """Until the next round has started."""
    await services.answers.undo(job_id, ask_id, person)
    return await services.jobs.detail(job_id, person)


@router.post("/{job_id}/changes", status_code=201)
async def start_changes(
    job_id: str, wanted: RoundCreate, services: ServicesDep, person: Member
) -> Command:
    """One round for everything that was decided and all that is still to do. While that round is
    under way, the same request returns what opened it."""
    return await services.answers.start(job_id, wanted, person)


@router.post("/{job_id}/clauses", status_code=201)
async def add_clause(job_id: str, edit: ClauseEdit, services: ServicesDep, person: Member) -> Brief:
    return await services.briefs.add(job_id, edit, person)


@router.patch("/{job_id}/clauses/{clause_id}")
async def edit_clause(
    job_id: str, clause_id: str, edit: ClauseEdit, services: ServicesDep, person: Member
) -> Brief:
    return await services.briefs.edit(job_id, clause_id, edit, person)


@router.patch("/{job_id}/limits")
async def change_limits(
    job_id: str, change: Limits, services: ServicesDep, person: Member
) -> EffectiveLimits:
    """Only the fields given change. An empty value goes back to the default."""
    return await services.terms.change_limits(job_id, change, person)


@router.put("/{job_id}/people")
async def share_job(
    job_id: str, wanted: JobPeople, services: ServicesDep, person: Member
) -> JobDetail:
    """Replaces everyone who was named. Somebody who is left out loses sight of the job."""
    await services.jobs.share(job_id, wanted.viewers, wanted.approvers, person)
    return await services.jobs.detail(job_id, person)


@router.patch("/{job_id}/model")
async def change_model(
    job_id: str, change: ModelChange, services: ServicesDep, person: Member
) -> JobDetail:
    """At any time: from the next step on, or for the next round of a job that has ended. What the
    change means is among the job's decisions afterwards."""
    await services.terms.change_model(job_id, change.model, change.review_model, person)
    return await services.jobs.detail(job_id, person)


@router.post("/{job_id}/questions/{question_id}/answer")
async def answer_question(
    job_id: str, question_id: str, wanted: QuestionAnswer, services: ServicesDep, person: Member
) -> Question:
    return await services.briefs.answer(
        job_id,
        question_id,
        wanted.answer,
        person,
        wanted.materials,
        for_later_runs=wanted.for_later_runs,
    )


@router.put("/{job_id}/verdict")
async def give_verdict(
    job_id: str, wanted: VerdictCreate, services: ServicesDep, person: Member
) -> Verdict:
    return await services.verdicts.give(job_id, wanted, person)
