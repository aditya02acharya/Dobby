"""Hidden values stay out of what is made and proposed."""

import pytest

from dobby.checks.kinds.processes import ActionsAsApproved
from dobby.checks.kinds.reviews import RequestAnswered
from dobby.checks.kinds.secrets import SecretsStayedHidden
from dobby.contract import ActionStatus, CheckStatus, DeliverableKind
from dobby.store.tables import DeliverableRow, JobFileRow
from tests.support import documents
from tests.support.documents import zipped
from tests.support.rows import job_file

KEY = "secrets_stayed_hidden"
VALUE = "hunter2hunter2"
ENV = f"DB_PASSWORD={VALUE}\n"


@pytest.fixture
async def job(world) -> str:
    """With a project that has a password in it."""
    file = await world.services.files.intake(
        "shop.zip", zipped({"shop/.env": ENV, "shop/app.py": "x = 1"}), world.owner.id
    )
    job_id = await world.job("Repair the shop.")
    await world.add(job_file(job_id, file.id, "shop.zip"))
    return file.id


async def test_a_job_without_secrets_is_not_asked(world):
    await world.job("The password is admin.")
    await world.deliver("# Report\n\nAll about admin.")
    assert KEY not in await world.run()


async def test_a_value_in_a_result_is_named_without_being_shown(world, job):
    await world.deliver("# Report\n\nNothing to see.")
    check = (await world.run())[KEY]
    assert check.status == CheckStatus.PASSED
    assert check.summary.startswith("1 value from your material looked for, exactly as written")
    assert check.shows == "No password or key from your material is in the result."

    await world.deliver(f"# Report\n\nSign in with {VALUE}.")
    check = (await world.run())[KEY]
    assert check.status == CheckStatus.FAILED
    assert check.summary == "report.md holds something that was hidden from the models."
    assert check.proofs[0].content == "report.md: a password from A"
    assert VALUE not in check.model_dump_json()


async def test_the_words_of_a_document_are_searched(world, job):
    data = documents.word_saying(f"Sign in with {VALUE}")
    assert VALUE.encode() not in data
    await world.deliver(data, filename="how-to.docx")
    assert (await world.run())[KEY].status == CheckStatus.FAILED


async def test_a_changed_copy_may_keep_a_secret_where_it_was(world, job):
    kept = {"shop-fixed/.env": ENV, "shop-fixed/app.py": "x = 2"}
    kind = DeliverableKind.SOFTWARE
    made = await world.deliver(zipped(kept), kind=kind, filename="shop-fixed.zip")
    assert (await world.run())[KEY].status == CheckStatus.FAILED  # nobody said it is a copy
    await world.change(DeliverableRow, made, base_file_id=job)
    assert (await world.run())[KEY].status == CheckStatus.PASSED
    leaking = kept | {"shop-fixed/README.md": f"The password is {VALUE}"}
    await world.deliver(zipped(leaking), kind=kind, filename="shop-fixed.zip")
    check = (await world.run())[KEY]
    assert check.proofs[0].content == "shop-fixed/README.md in shop-fixed.zip: a password from A"


async def test_what_is_to_be_sent_is_searched_until_it_is_refused(world, job):
    action = await world.action(status=ActionStatus.PROPOSED, payload={"body": f"It is {VALUE}"})
    assert (await world.run())[KEY].status == CheckStatus.FAILED
    await world.change(type(action), action.id, status=ActionStatus.DENIED)
    assert (await world.run())[KEY].status == CheckStatus.PASSED


async def test_it_looks_before_somebody_is_asked_to_send(world, job):
    """What judges the effect waits for it."""
    await world.deliver(f"# Report\n\nSign in with {VALUE}.")
    await world.action(status=ActionStatus.PROPOSED)
    checks = await world.checks.run(world.job_id, before_sending=True)
    found = {each.name: each.status for each in checks}
    assert found[SecretsStayedHidden.name] == CheckStatus.FAILED
    assert found[RequestAnswered.name] == found[ActionsAsApproved.name] == CheckStatus.NOT_RUN


async def test_a_value_that_a_person_shows_is_no_secret_any_more(world, job):
    await world.deliver(f"Sign in with {VALUE}.")
    assert (await world.run())[KEY].status == CheckStatus.FAILED
    await world.change(JobFileRow, (world.job_id, job), show_secrets=True)
    assert KEY not in await world.run()


async def test_a_password_in_the_request_counts_too(world):
    await world.job("Sign in with password=Wolf-Hall-77 and report.")
    await world.deliver("I used Wolf-Hall-77.")
    check = (await world.run())[KEY]
    assert check.proofs[0].content == "report.md: a password from the request"


async def test_a_mark_in_place_of_the_value_repairs_nothing(world, job):
    """A model sees only the mark, and a program with it does not run."""
    kept = {"shop/.env": "DB_PASSWORD=[hidden 1]\n", "shop/app.py": "x = 2"}
    kind = DeliverableKind.SOFTWARE
    made = await world.deliver(zipped(kept), kind=kind, filename="shop.zip")
    await world.change(DeliverableRow, made, base_file_id=job)
    check = (await world.run())[KEY]
    assert check.status == CheckStatus.FAILED
    assert check.summary == (
        "shop/.env in shop.zip has a mark such as “[hidden 1]” where a hidden value belongs."
    )
