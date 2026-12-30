import pytest

from dobby.core.errors import Unavailable
from dobby.jobs.workspaces import Workspaces
from tests.support.company import add_job


class SandboxDouble:
    def __init__(self) -> None:
        self.cleared: list[str] = []
        self.answers = True

    async def clear(self, job_id: str) -> None:
        if not self.answers:
            raise Unavailable("The sandbox could not be reached.")
        self.cleared.append(job_id)


async def test_the_workspace_of_a_deleted_job_is_cleared_once(services, people, model):
    sandbox = SandboxDouble()
    workspaces = Workspaces(services.database, services.clock, sandbox)
    gone, kept = await add_job(services, people["Ann"]), await add_job(services, people["Ann"])
    await services.jobs.delete(gone.id, people["Ann"])
    assert await workspaces.clear_deleted() == 0  # its worker may still be putting files there
    services.clock.advance(120)
    assert await workspaces.clear_deleted() == 1
    assert await workspaces.clear_deleted() == 0
    assert sandbox.cleared == [gone.id]
    assert kept.id not in sandbox.cleared


async def test_a_sandbox_that_does_not_answer_is_asked_again(services, people, model):
    sandbox = SandboxDouble()
    workspaces = Workspaces(services.database, services.clock, sandbox)
    row = await add_job(services, people["Ann"])
    await services.jobs.delete(row.id, people["Ann"])
    services.clock.advance(120)
    sandbox.answers = False
    with pytest.raises(Unavailable):
        await workspaces.clear_deleted()
    sandbox.answers = True
    await workspaces.clear_deleted()
    assert sandbox.cleared == [row.id]
