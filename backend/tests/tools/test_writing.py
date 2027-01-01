"""What the lead hears after it wrote a file anew: what a person's wording left out, and what it
changed without having been asked to."""

from dataclasses import replace

import pytest

from dobby.contract import DeliverableKind, Used, VersionCreate

PARAGRAPHS = [f"Depot {n} holds {n + 10} buses. It is in town." for n in range(1, 31)]


@pytest.fixture
async def report(services, job):
    return await services.deliverables.create(job.id, DeliverableKind.DOCUMENT, "Report")


async def edited(services, job, report, text: str) -> None:
    """By a person, on the page."""
    current = next(iter(await services.deliverables.of_job(job.id))).current_version
    owner = (await services.people.everyone())[0]
    write = VersionCreate(text=text, base_version=current, lock_changes=False)
    await services.deliverables.edit(job.id, report.id, write, owner)


async def test_it_says_which_change_gave_way_to_a_persons_wording(
    services, job, use, report
) -> None:
    await use("write_deliverable", filename="report.md", text="It is at town. It opens in May.\n")
    await edited(services, job, report, "It is in town. It opens in May.\n")
    text = "It is at the edge of town. It opens in June.\n"
    said = (await use("write_deliverable", filename="report.md", text=text)).text
    stands = await services.deliverables.text(job.id, report.id)
    assert stands == "It is in town. It opens in June.\n"
    assert "theirs stand. Left out of yours: “It is at the edge of town.”." in said
    assert "June" not in said, "that one was taken"


async def test_a_person_changes_a_word_and_then_asks_for_others_in_the_same_sentence(
    services, job, use, report
) -> None:
    await use("write_deliverable", filename="report.md", text="It is at town. It opens in May.\n")
    await edited(services, job, report, "It is in town. It opens in May.\n")
    await use(
        "edit_deliverable", filename="report.md", passage="in town", replacement="in the old town"
    )
    assert await services.deliverables.text(job.id, report.id) == (
        "It is in the old town. It opens in May.\n"
    )


@pytest.fixture
def in_a_later_round(tools, context, services):
    async def write(text: str) -> str:
        tool = tools["write_deliverable"]
        ctx = replace(context("tcl_later"), round=2)
        arguments = tool.schema.model_validate({"filename": "report.md", "text": text})
        return (await tool(ctx, arguments)).text

    return write


async def test_in_a_later_round_it_hears_what_it_wrote_anew(use, report, in_a_later_round) -> None:
    await use("write_deliverable", filename="report.md", text="\n\n".join(PARAGRAPHS))
    changed = [f"At depot {n} there are {n + 10} buses." for n in range(1, 15)]
    said = await in_a_later_round("\n\n".join([*changed, *PARAGRAPHS[14:]]))
    assert "This changed 14 of 30 paragraphs, among them “At depot 1 there are 11 buses.”" in said
    assert "Put back what the instruction does not concern: read_file with version 1 has" in said


async def test_an_earlier_version_can_be_read_again(use, report) -> None:
    for text in ("It opens in May.", "It opens in June."):
        await use("write_deliverable", filename="report.md", text=text)
    before = (await use("read_file", name="report.md", version=1)).text
    assert "version 1, by agent" in before
    assert "May" in before
    assert "June" in (await use("read_file", name="report.md")).text


async def test_in_the_first_round_a_draft_is_simply_written_again(use, report) -> None:
    await use("write_deliverable", filename="report.md", text="One.")
    said = (await use("write_deliverable", filename="report.md", text="Two.")).text
    assert said == "Stored Report.md as version 2."


async def test_what_did_not_change_is_not_called_stored(use, report) -> None:
    await use("write_deliverable", filename="report.md", text="130 buses.")
    again = await use("write_deliverable", filename="report.md", text="130 buses.")
    assert "is the same as version" in again.text
    assert "Stored" not in again.text


async def test_the_words_of_a_page_stand_under_its_title_and_keep_no_other_promise(
    services, job, use
) -> None:
    deliverables = services.deliverables
    page = await deliverables.create(
        job.id, DeliverableKind.ANSWER, "Ferry or bridge", "ferry.html", used=Used.PAPER
    )
    await deliverables.write(job.id, page.id, b"<p>Ferry</p>")
    await deliverables.create(job.id, DeliverableKind.DOCUMENT, "The story")
    await use("write_deliverable", filename="ferry-words.md", text="Take the ferry.")
    _, story, words = await deliverables.of_job(job.id)
    assert story.current_version == 0
    assert (words.title, words.used, words.kind) == (page.title, page.used, page.kind)
