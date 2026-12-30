"""A whole job with secrets in what a person hands over. No model ever sees one."""

import pytest

from dobby.checks.kinds.secrets import SecretsStayedHidden
from dobby.contract import CheckStatus, MaterialIn
from dobby.services import Services
from tests.support import documents

from .harness import Engine, with_few_checks
from .script import Script, submits, use, writes
from .test_material import add_job
from .test_whole_jobs import substantial

KEY = documents.private_key(32)
PASSWORD = "hunter2hunter2"
TOKEN = "Rq71-xkcd-0042"


@pytest.fixture
def product(services: Services) -> Services:
    return with_few_checks(services, SecretsStayedHidden())


async def test_no_call_of_a_job_carries_a_secret(engine: Engine, script: Script) -> None:
    """Triage, the work with its tools, and the reviews."""
    given = f"DB_PASSWORD={PASSWORD}\nUSER=admin\n{KEY}"
    file = await engine.services.files.intake("settings.env", given.encode(), engine.owner.id)

    def work(request):
        if not request.results("read_file"):
            return use(request, "read_file", name="settings.env")
        if not request.results("write_deliverable"):
            return writes(request, "The user is admin. The password is [hidden 2].")
        return submits(request)

    script.triage = substantial()
    script.work = work
    request = f"Say who the user is. For later: token={TOKEN}"
    job_id = await add_job(engine, request, MaterialIn(file_id=file.id))
    engine.start()
    await engine.until_done(job_id)

    sent = [f"{each.system}{each.messages}" for each in script.seen]
    assert any("USER=admin" in each for each in sent)
    assert any("DB_PASSWORD=[hidden 2]" in each for each in sent)
    for value in (PASSWORD, TOKEN, *KEY.splitlines()[1:-1]):
        assert not any(value in each for each in sent)
    checks = await engine.services.checks.list(job_id)
    [check] = [each for each in checks if each.name == "Hidden values stayed hidden"]
    assert check.status == CheckStatus.PASSED
