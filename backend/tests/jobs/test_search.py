import pytest

from dobby.contract import DeliverableKind, JobStatus
from dobby.store.tables import DeliverableRow
from tests.support.company import add_job


@pytest.fixture
async def past(services, people, model) -> dict[str, str]:
    """Four jobs of Ann, the last one started last, and one of Max."""
    ann = people["Ann"]
    jobs = {
        "fares": await add_job(services, ann, title="Fares to Oslo", status=JobStatus.COMPLETE),
        "taps": await add_job(services, ann, title="Fix the tap", request="It drips 100% of time."),
        "offer": await add_job(services, ann, title="Compare", headline="Oslo is cheaper."),
        "file": await add_job(services, ann, title="Report"),
    }
    jobs["other"] = await add_job(services, people["Max"], title="Fares to Oslo")
    async with services.database.session() as session:
        session.add(
            DeliverableRow(
                job_id=jobs["file"].id,
                kind=DeliverableKind.DOCUMENT,
                title="Northern report",
                filename="oslo.docx",
                media_type="x",
                created_at=services.clock.now(),
            )
        )
    return {name: row.id for name, row in jobs.items()}


async def test_words_are_looked_for_in_titles_requests_results_and_files(services, people, past):
    async def found(text: str, name: str = "Ann") -> set[str]:
        ids = {card.id for card in await services.jobs.find(people[name], text=text)}
        return {key for key, job_id in past.items() if job_id in ids}

    assert await found("oslo") == {"fares", "offer", "file"}
    assert await found("oslo fares") == {"fares"}
    assert await found("100%") == {"taps"}
    assert await found("_") == set()  # taken literally, not as "any character"
    assert await found("oslo", "Max") == {"other"}
    assert await found("oslo", "Olga") == {"fares", "offer", "file", "other"}


async def test_filters_by_status(services, people, past):
    cards = await services.jobs.find(people["Ann"], statuses=[JobStatus.COMPLETE])
    assert [card.id for card in cards] == [past["fares"]]


async def test_pages_do_not_shift_when_a_job_starts_meanwhile(services, people, past):
    first = await services.jobs.find(people["Ann"], limit=2)
    await add_job(services, people["Ann"], title="New")
    second = await services.jobs.find(people["Ann"], limit=2, before=first[-1].id)
    assert [card.id for card in (*first, *second)] == [
        past[name] for name in ("file", "offer", "taps", "fares")
    ]
    assert await services.jobs.find(people["Ann"], before=second[-1].id) == []
