import pytest
from sqlalchemy import select

from dobby.contract import Person, Role
from dobby.core.errors import Forbidden, NotFound
from dobby.organisation.access import Authority, require_job, visible_to
from dobby.store.tables import JobGrantRow, JobRow, PersonRow
from tests.support.rows import MOMENT, job_row

PEOPLE = {
    "owner": Role.OWNER,
    "requester": Role.MEMBER,
    "named_viewer": Role.VIEWER,
    "named_approver": Role.APPROVER,
    "named_approver_without_the_role": Role.MEMBER,
    "stranger": Role.APPROVER,
}


@pytest.fixture
async def job(database) -> str:
    async with database.session() as session:
        session.add_all(
            PersonRow(id=name, name=f"The {name}", role=role, created_at=MOMENT)
            for name, role in PEOPLE.items()
        )
        row = job_row(requested_by="requester", requested_by_id="requester")
        session.add(row)
        session.add_all(
            [
                JobGrantRow(job_id=row.id, person_id="named_viewer"),
                JobGrantRow(job_id=row.id, person_id="named_approver", can_approve=True),
                JobGrantRow(
                    job_id=row.id, person_id="named_approver_without_the_role", can_approve=True
                ),
            ]
        )
    return row.id


@pytest.mark.parametrize(
    ("name", "allowed"),
    [
        ("owner", {"view", "change", "approve"}),
        ("requester", {"view", "change"}),
        ("named_viewer", {"view"}),
        ("named_approver", {"view", "approve"}),
        ("named_approver_without_the_role", {"view"}),
        ("stranger", set()),
    ],
)
async def test_each_authority_is_separate(database, job, name, allowed):
    person = Person(id=name, name=name, role=PEOPLE[name], has_passcode=True, created_at=MOMENT)
    granted = set()
    async with database.session() as session:
        for authority in Authority:
            try:
                await require_job(session, person, job, authority)
                granted.add(authority.value)
            except NotFound:
                assert name == "stranger"
            except Forbidden:
                assert name != "stranger"  # who must not learn that the job exists
        listed = await session.scalar(select(JobRow.id).where(visible_to(person)))
    assert granted == allowed
    assert (listed is not None) == ("view" in allowed)
