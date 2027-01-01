"""Every route about jobs, desks and standing work, tried by everyone.

A route that is added without a row in the table below makes the last test fail.
"""

from typing import Any

import pytest
from fastapi.routing import APIRoute

from dobby.api import choices, desk, hooks, jobs, materials, rounds, standing, system, why
from dobby.contract import (
    Ask,
    ClauseOrigin,
    CommandKind,
    CommandTiming,
    Digest,
    JobStatus,
    KeptAnswer,
    StandingWrite,
    Trigger,
    TriggerKind,
)
from dobby.store.tables import (
    ChoiceRow,
    ClauseRow,
    CommandRow,
    JobGrantRow,
    OutcomeRow,
    RoundRow,
    StandingWorkRow,
)
from tests.support.choosing import SUPPLIERS
from tests.support.company import MODEL, add_job, become, model, need_sign_in, owner, people
from tests.support.points import point
from tests.support.rows import job_file

__all__ = ["model", "owner", "people"]

# Ann asked for the job. Pat was named as its approver and Vic as its viewer. Pia, an approver, and
# Max, a member, have nothing to do with it.
SEES, CHANGES, ANYONE, STARTS = (
    {"Olga", "Ann", "Pat", "Vic"},
    {"Olga", "Ann"},
    {"Olga", "Ann", "Pat", "Vic", "Pia", "Max"},
    {"Olga", "Ann", "Pat", "Pia", "Max"},
)
CLAUSE, REQUEST = {"text": "In French"}, {"request": "Compare."}
COUNTS = {"criterion": "delivery time", "importance": "much"}
WORK = {"title": "Fares", "request": "Look.", "trigger": {"kind": "webhook"}}

ROUTES: list[tuple[str, str, Any, set[str]]] = [
    ("GET", "/jobs", None, ANYONE),
    ("POST", "/jobs", REQUEST, STARTS),
    ("GET", "/jobs/{job_id}", None, SEES),
    ("GET", "/jobs/{job_id}/trace", None, SEES),
    ("GET", "/jobs/{job_id}/spend", None, SEES),
    ("GET", "/jobs/{job_id}/why/{ref}", None, SEES),
    ("POST", "/jobs/{job_id}/commands", {"kind": "steer", "text": "Be brief."}, CHANGES),
    ("PATCH", "/jobs/{job_id}/commands/{command_id}", {"covered": True}, CHANGES),
    ("GET", "/jobs/{ended_id}/rounds/{number}", None, SEES),
    ("POST", "/jobs/{job_id}/clauses", CLAUSE, CHANGES),
    ("PATCH", "/jobs/{job_id}/clauses/{clause_id}", CLAUSE, CHANGES),
    ("PATCH", "/jobs/{job_id}/choices/{choice_id}", COUNTS, CHANGES),
    ("GET", "/jobs/{job_id}/choices/{choice_id}/workbook", None, SEES),
    ("PATCH", "/jobs/{job_id}/limits", {"budget_usd": "2"}, CHANGES),
    ("PATCH", "/jobs/{job_id}/model", {"model": MODEL}, CHANGES),
    ("PATCH", "/jobs/{ended_id}/model", {"model": MODEL}, CHANGES),
    ("POST", "/jobs/{job_id}/materials", [], CHANGES),
    ("PATCH", "/jobs/{job_id}/materials/{letter}", {}, CHANGES),
    ("PUT", "/jobs/{ended_id}/people", {}, CHANGES),
    ("POST", "/jobs/{job_id}/questions/{question_id}/answer", {"answer": "2026"}, CHANGES),
    ("PUT", "/jobs/{ended_id}/verdict", {"correct": True}, CHANGES),
    ("POST", "/jobs/{ended_id}/asks/{ask_id}/answer", {"words": "In 2026."}, CHANGES),
    ("DELETE", "/jobs/{ended_id}/asks/{ask_id}/answer", None, CHANGES),
    ("POST", "/jobs/{ended_id}/changes", {}, CHANGES),
    ("DELETE", "/jobs/{job_id}", None, CHANGES),
    ("GET", "/desk", None, ANYONE),
    ("POST", "/desk/seen", None, ANYONE),
    ("GET", "/standing", None, ANYONE),
    ("POST", "/standing", WORK, STARTS),
    ("PUT", "/standing/{standing_id}", WORK, CHANGES),
    ("POST", "/standing/{standing_id}/run", None, CHANGES),
    ("DELETE", "/standing/{standing_id}/answers?question=Which+class%3F", None, CHANGES),
    ("DELETE", "/standing/{standing_id}", None, CHANGES),
    ("GET", "/system", None, ANYONE),
]


@pytest.fixture
async def ids(services, people, model) -> dict[str, str]:
    ann, now = people["Ann"], services.clock.now()
    job = await add_job(services, ann)
    ended = await add_job(services, ann, status=JobStatus.COMPLETE)
    grants = [
        JobGrantRow(job_id=row.id, person_id=people[name].id, can_approve=name == "Pat")
        for row in (job, ended)
        for name in ("Pat", "Vic")
    ]
    file = await services.files.intake("offer.txt", b"Forty euros.", ann.id)
    clause = ClauseRow(job_id=job.id, number=1, text="Brief", origin=ClauseOrigin.READ)
    question = point(job.id, now)
    covers = ["matter:agreed"]
    asked = Ask(id="ask_1", text="Which year?", only_they_have_it=True, covers=covers)
    outcome = OutcomeRow(
        job_id=ended.id,
        round=ended.round,
        status=JobStatus.COMPLETE,
        headline="Done.",
        decided_at=now,
        digest=Digest(asks=[asked]).model_dump(mode="json"),
        digest_basis="as it was decided",
    )
    first = RoundRow(
        job_id=ended.id, number=1, by=ann.name, opened_at=now, closed_at=now, model=MODEL
    )
    command = CommandRow(
        job_id=job.id,
        number=1,
        kind=CommandKind.STEER,
        timing=CommandTiming.AFTER_STEP,
        text="In French.",
        by=ann.name,
        at=now,
    )
    choice = ChoiceRow(
        job_id=job.id,
        number=1,
        matter=SUPPLIERS.model_dump(mode="json"),
        claim_number=1,
        changed_at=now,
    )
    async with services.database.session() as session:
        session.add_all([first, command, choice])
        session.add_all([*grants, clause, question, outcome, job_file(job.id, file.id)])
    write = StandingWrite(title="Fares", request="Look.", trigger=Trigger(kind=TriggerKind.WEBHOOK))
    work = await services.standing.add(write, ann)
    kept = KeptAnswer(question="Which class?", answer="Business", by=ann.name, at=now)
    async with services.database.session() as session:
        row = await session.get_one(StandingWorkRow, work.id)
        row.answers = [kept.model_dump(mode="json")]
    await need_sign_in(services, people["Olga"])
    return {
        "job_id": job.id,
        "letter": "A",
        "ended_id": ended.id,
        "clause_id": clause.id,
        "choice_id": choice.id,
        "command_id": command.id,
        "number": "1",
        "ref": "l1",
        "question_id": question.id,
        "ask_id": asked.id,
        "standing_id": work.id,
    }


@pytest.mark.parametrize("name", sorted(ANYONE))
async def test_each_person_gets_through_exactly_the_right_doors(
    services, client, people, ids, name
):
    """Deleting is last for each thing, so one person can try every route."""
    await become(services, client, people[name])
    for method, path, body, allowed in ROUTES:
        answer = await client.request(method, path.format(**ids), json=body)
        if name in allowed:
            assert answer.status_code < 300, (method, path, answer.text)
        else:
            assert answer.status_code in {403, 404}, (method, path, answer.text)


@pytest.mark.parametrize(("method", "path", "body"), [route[:3] for route in ROUTES])
async def test_nobody_gets_in_without_signing_in(client, ids, method, path, body):
    answer = await client.request(method, path.format(**ids), json=body)
    assert answer.status_code == 401


async def test_a_stranger_does_not_learn_that_a_job_exists(services, client, people, ids):
    await become(services, client, people["Max"])
    real = await client.get(f"/jobs/{ids['job_id']}")
    made_up = await client.get("/jobs/job_made_up")
    assert (real.status_code, real.json()) == (made_up.status_code, made_up.json())


async def test_who_may_not_answer_is_told_who_may(services, client, people, ids):
    async def names(reader: str) -> list[str]:
        await become(services, client, people[reader])
        return (await client.get(f"/jobs/{ids['job_id']}")).json()["may_answer"]

    assert await names("Ann") == await names("Olga") == []
    assert await names("Vic") == ["Ann", "Owner"]


async def test_a_job_that_does_not_repeat_keeps_no_answer_for_later(services, client, people, ids):
    await become(services, client, people["Ann"])
    path = f"/jobs/{ids['job_id']}/questions/{ids['question_id']}/answer"
    refused = await client.post(path, json={"answer": "2026", "for_later_runs": True})
    assert refused.status_code == 422
    assert "no later runs" in refused.json()["error"]["message"]


def test_no_route_is_missing_here():
    paths = [(method, path.partition("?")[0]) for method, path, *_ in ROUTES]
    tried = {(method, path.replace("{ended_id}", "{job_id}")) for method, path in paths}
    offered = {
        (method, route.path)
        for module in (jobs, choices, materials, rounds, desk, standing, hooks, system, why)
        for route in module.router.routes
        if isinstance(route, APIRoute)
        for method in route.methods or ()
    }
    assert offered - tried == {("POST", "/hooks/{token}")}  # its secret path is the permission
