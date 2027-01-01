"""Versions, the wording a person settles, and two sides writing at once."""

import asyncio

import pytest

from dobby.contract import (
    CommandCreate,
    CommandEdit,
    CommandKind,
    Deliverable,
    DeliverableKind,
    MaterialIn,
    Person,
    PersonWrite,
    Role,
    VersionCreate,
)
from dobby.core.errors import Conflict, Invalid, NotFound
from dobby.deliverables.locks import LockedPassageMissing
from dobby.store.tables import JobRow
from tests.support.buses import Desk
from tests.support.documents import pdf

DRAFT = """# Buses

The city has 120 buses[^c1]. Only 104 carry passengers[^c2].

The rest waits for chargers. The city should wait.
"""


async def _person(desk: Desk) -> Person:
    return (await desk.services.people.everyone())[0]


async def _edited(desk: Desk, text: str, base: int = 1, *, lock: bool = True) -> Deliverable:
    deliverable = (await desk.services.deliverables.of_job(desk.job.id))[0]
    wanted = VersionCreate(text=text, base_version=base, lock_changes=lock)
    return await desk.services.deliverables.edit(
        desk.job.id, deliverable.id, wanted, await _person(desk)
    )


async def test_versions_are_never_overwritten(desk: Desk) -> None:
    deliverables, job = desk.services.deliverables, desk.job.id
    report = await desk.deliver(DRAFT)
    await desk.deliver(DRAFT.replace("wait.", "act."))
    await desk.deliver(DRAFT.replace("wait.", "act."))  # the same again is not a new version

    [stored] = await deliverables.of_job(job)

    assert [version.number for version in stored.versions] == [1, 2]
    assert await deliverables.data(job, report, 1) == DRAFT.encode()
    with pytest.raises(NotFound):
        await deliverables.data(job, report, 3)


async def test_several_forms_of_one_thing_belong_to_one_file(desk: Desk) -> None:
    deliverables, job = desk.services.deliverables, desk.job.id
    first, second, third = [
        await desk.deliver(DRAFT, filename=name) for name in ("a.md", "b.md", "c.md")
    ]
    await deliverables.same(job, third, second)
    await deliverables.same(job, second, first)
    assert [each.same_as for each in await deliverables.of_job(job)] == [None, first, first]
    await deliverables.same(job, first, third)
    assert [each.same_as for each in await deliverables.of_job(job)] == [None, first, first]
    with pytest.raises(NotFound):
        await deliverables.same(job, first, "dlv_none")


async def test_a_change_leaves_the_other_forms_behind_until_they_are_made_again(
    desk: Desk,
) -> None:
    """Somebody who prints yesterday's PDF under today's picture would not notice."""
    deliverables, job = desk.services.deliverables, desk.job.id
    page, words, other = [
        await desk.deliver(DRAFT, filename=name) for name in ("a.html", "a-words.md", "b.md")
    ]
    printed = (await deliverables.create(job, DeliverableKind.DOCUMENT, "A", "a.pdf")).id
    await deliverables.write(job, printed, pdf("Buses"))
    for each in (words, printed):
        await deliverables.same(job, each, page)

    async def behind() -> list[str]:
        return [each.filename for each in await deliverables.of_job(job) if each.stale_reason]

    await deliverables.write(job, page, b"<p>130 buses</p>")
    assert await behind() == ["a-words.md", "a.pdf"]
    await deliverables.write(job, words, b"130 buses")
    assert await behind() == ["a.pdf"], "one that catches up leaves nobody behind"
    await deliverables.write(job, printed, pdf("Buses"))
    assert await behind() == [], "it was made again and came out the same"
    await deliverables.write(job, printed, pdf("130 buses"))
    await deliverables.write(job, other, b"Something else")
    assert await behind() == [], "a PDF is made from the others"
    await deliverables.write(job, words, b"131 buses")
    assert await behind() == ["a.html", "a.pdf"]


async def test_versions_stored_at_once_each_get_a_number(desk: Desk) -> None:
    report = await desk.deliver(DRAFT)

    await asyncio.gather(
        *(
            desk.services.deliverables.write(desk.job.id, report, f"{DRAFT}Line {n}.\n".encode())
            for n in range(4)
        )
    )

    [stored] = await desk.services.deliverables.of_job(desk.job.id)
    assert [version.number for version in stored.versions] == [1, 2, 3, 4, 5]


async def test_a_person_s_change_is_locked_and_the_rest_is_not(desk: Desk) -> None:
    await desk.deliver(DRAFT)

    edited = await _edited(desk, DRAFT.replace("should wait.", "should sue."))

    assert [lock.text for lock in edited.locked] == ["The city should sue."]
    assert edited.current_version == 2
    assert edited.versions[-1].author == (await _person(desk)).name


async def test_the_agent_cannot_drop_a_locked_passage(desk: Desk) -> None:
    await desk.deliver(DRAFT)
    settled = DRAFT.replace("should wait.", "should sue.")
    edited = await _edited(desk, settled)

    with pytest.raises(LockedPassageMissing, match=r"The city should sue\."):
        await desk.deliver(DRAFT)

    rewritten = settled.replace("The rest waits for chargers.", "Sixteen have no charger.")
    await desk.deliver(rewritten)
    [stored] = await desk.services.deliverables.of_job(desk.job.id)
    assert stored.current_version == 3
    assert stored.locked == edited.locked


async def test_the_agent_cannot_bring_back_what_a_person_deleted(desk: Desk) -> None:
    await desk.deliver(DRAFT)
    without = DRAFT.replace("The rest waits for chargers. ", "")
    await _edited(desk, without)

    with pytest.raises(LockedPassageMissing, match="deleted"):
        await desk.deliver(DRAFT + "One more line.\n")


async def test_a_released_passage_may_change(desk: Desk) -> None:
    report = await desk.deliver(DRAFT)
    edited = await _edited(desk, DRAFT.replace("should wait.", "should sue."))
    [lock] = edited.locked
    person = await _person(desk)

    after = await desk.services.deliverables.unlock(desk.job.id, report, lock.id, person)

    assert after.locked == []
    await desk.deliver(DRAFT)
    with pytest.raises(NotFound):
        await desk.services.deliverables.unlock(desk.job.id, report, lock.id, person)


async def test_an_instruction_can_release_a_passage_for_its_round(desk: Desk) -> None:
    await desk.deliver(DRAFT)
    [lock] = (await _edited(desk, DRAFT.replace("should wait.", "should sue."))).locked
    services, job_id, person = desk.services, desk.job.id, await _person(desk)
    make = services.deliverables
    wanted = CommandCreate(kind=CommandKind.STEER, text="Milder, please.", releases=[lock.id])
    said = await services.commands.send(job_id, wanted, person)

    [for_the_agent] = await make.for_the_agent(job_id)
    [for_people] = await make.of_job(job_id)
    assert (for_the_agent.locked, for_people.locked) == ([], [lock])

    await services.commands.change(job_id, said.id, CommandEdit(withdrawn=True), person)
    with pytest.raises(LockedPassageMissing):
        await desk.deliver(DRAFT)
    await services.commands.change(job_id, said.id, CommandEdit(withdrawn=False), person)
    await desk.deliver(DRAFT.replace("should wait.", "should ask."))
    [stored] = await make.of_job(job_id)
    assert stored.locked == [], "nobody decided on the words that are there now"


async def test_wording_of_the_agent_can_be_settled_as_it_stands(desk: Desk) -> None:
    report = await desk.deliver(DRAFT)
    person = await _person(desk)
    make = desk.services.deliverables

    after = await make.settle(desk.job.id, report, "The rest waits for chargers.", person)
    again = await make.settle(desk.job.id, report, "The rest waits for chargers.", person)

    assert [each.text for each in after.locked] == ["The rest waits for chargers."]
    assert again.locked == after.locked
    assert after.current_version == 1
    with pytest.raises(LockedPassageMissing, match="waits for chargers"):
        await desk.deliver(DRAFT.replace("The rest waits for chargers.", "The rest is parked."))
    await desk.deliver(DRAFT + "One more line.\n")


@pytest.mark.parametrize("words", ["Words that nobody wrote.", "he rest waits for charg", "**"])
async def test_only_whole_words_of_the_current_version_can_be_settled(
    desk: Desk, words: str
) -> None:
    report = await desk.deliver(DRAFT)

    with pytest.raises(Invalid, match="not in the current version"):
        await desk.services.deliverables.settle(desk.job.id, report, words, await _person(desk))


async def test_an_edit_can_leave_its_changes_open(desk: Desk) -> None:
    await desk.deliver(DRAFT)

    edited = await _edited(desk, DRAFT.replace("should wait.", "should sue."), lock=False)

    assert edited.locked == []


async def test_what_the_agent_wrote_meanwhile_is_merged_and_the_person_wins(desk: Desk) -> None:
    report = await desk.deliver(DRAFT)
    await desk.deliver(
        DRAFT.replace("The rest waits for chargers.", "Sixteen have no charger.").replace(
            "should wait.", "should buy."
        )
    )

    edited = await _edited(desk, DRAFT.replace("should wait.", "should sue."), base=1)

    text = await desk.services.deliverables.text(desk.job.id, report)
    assert edited.current_version == 3
    assert "Sixteen have no charger. The city should sue." in text
    assert "should buy" not in text
    assert "version 2" in edited.versions[-1].note
    assert [lock.text for lock in edited.locked] == ["The city should sue."]


async def test_the_agent_working_from_an_old_version_keeps_the_person_s_edit(desk: Desk) -> None:
    report = await desk.deliver(DRAFT)
    await _edited(desk, DRAFT.replace("should wait.", "should sue."), lock=False)

    late = DRAFT.replace("The rest waits for chargers.", "Sixteen have no charger.")
    await desk.services.deliverables.write(desk.job.id, report, late.encode(), base_version=1)

    text = await desk.services.deliverables.text(desk.job.id, report)
    assert "Sixteen have no charger. The city should sue." in text


async def test_two_people_changing_the_same_sentence_is_a_conflict(desk: Desk) -> None:
    report = await desk.deliver(DRAFT)
    await _edited(desk, DRAFT.replace("should wait.", "should sue."))
    other = (await _person(desk)).model_copy(update={"name": "Ann"})

    with pytest.raises(Conflict, match="same sentences"):
        await desk.services.deliverables.edit(
            desk.job.id,
            report,
            VersionCreate(text=DRAFT.replace("should wait.", "should pay."), base_version=1),
            other,
        )


async def test_an_edit_of_a_version_that_does_not_exist_is_refused(desk: Desk) -> None:
    await desk.deliver(DRAFT)

    with pytest.raises(Invalid, match="no version 9"):
        await _edited(desk, "All new.", base=9)


async def test_the_difference_between_versions(desk: Desk) -> None:
    report = await desk.deliver(DRAFT)
    await desk.deliver(DRAFT.replace("should wait.", "should act now."))

    diff = await desk.services.deliverables.diff(desk.job.id, report, 1, 2)

    changed = [
        (part.before.strip(), part.after.strip()) for part in diff.parts if part.kind != "same"
    ]
    assert "".join(part.before for part in diff.parts) == DRAFT
    assert "".join(part.after for part in diff.parts) == DRAFT.replace("wait.", "act now.")
    assert changed == [("wait", "act now")]


async def test_a_changed_question_of_a_page_is_a_difference(desk: Desk) -> None:
    """Its scripts write the questions, so the text of the page has none of them."""
    page = (
        '<p>Queues</p><script type="application/json" id="content">{"dobby": 1, "items": [{"id": '
        '"q1", "kind": "choice", "ask": "What helps?", "options": ["Wait", "A second till"], '
        '"answer": ["A second till"]}]}</script>'
    )
    lesson = await desk.deliver(page, "queue.html")
    await desk.deliver(page.replace('["Wait", ', '["Wait", "Shout", '), "queue.html")

    diff = await desk.services.deliverables.diff(desk.job.id, lesson, 1, 2)

    assert [part.after.strip() for part in diff.parts if part.kind != "same"] == ["Shout"]
    assert not diff.note.startswith("The words are the same")


async def test_a_deliverable_of_another_job_is_not_found(desk: Desk) -> None:
    report = await desk.deliver(DRAFT)
    async with desk.services.database.session() as session:
        other = JobRow(
            **{
                name: getattr(desk.job, name)
                for name in ("title", "request", "model", "limits", "requested_by")
            },
            created_at=desk.job.created_at,
            updated_at=desk.job.updated_at,
        )
        session.add(other)

    with pytest.raises(NotFound):
        await desk.services.deliverables.text(other.id, report)


async def test_a_pdf_with_markers_is_refused_with_a_way_out(desk: Desk) -> None:
    deliverables = desk.services.deliverables
    row = await deliverables.create(desk.job.id, DeliverableKind.DOCUMENT, "Buses", "report.pdf")

    with pytest.raises(Invalid, match="write_deliverable"):
        await deliverables.write(
            desk.job.id, row.id, pdf("Only 104 of the 120 buses carry passengers today[^c2]. " * 3)
        )


async def test_a_second_tab_does_not_overwrite_the_first(desk: Desk) -> None:
    """The same person, twice from version 1, as with two open tabs."""
    report = await desk.deliver(DRAFT)
    await _edited(desk, DRAFT.replace("Only 104", "Just 104"), lock=False)

    await _edited(desk, DRAFT.replace("should wait.", "should sue."), base=1)

    text = await desk.services.deliverables.text(desk.job.id, report)
    assert "Just 104 carry passengers[^c2]." in text
    assert "The city should sue." in text
    with pytest.raises(Conflict, match="same sentences"):
        await _edited(desk, DRAFT.replace("should wait.", "should pay."), base=1)


async def test_nobody_can_be_called_agent(desk: Desk) -> None:
    """Versions, events and conversations know Dobby by that name, and treat its work otherwise."""
    with pytest.raises(Invalid, match="Choose another name"):
        await desk.services.people.add(
            PersonWrite(name="Agent", role=Role.MEMBER), await _person(desk)
        )


@pytest.mark.parametrize("dodge", ["Total: 104", "Total: 10.5", "<!-- Total: 10 -->"])
async def test_settled_wording_has_to_stand_there_itself(desk: Desk, dodge: str) -> None:
    await desk.deliver("# Buses\n\nTotal: 12\n")
    await _edited(desk, "# Buses\n\nTotal: 10\n")

    with pytest.raises(LockedPassageMissing):
        await desk.deliver(f"# Buses\n\n{dodge}\n")


async def test_what_a_deliverable_promises_is_told_by_letter(desk: Desk) -> None:
    services, job, owner = desk.services, desk.job, await _person(desk)
    async with services.database.session() as session:
        row = await session.get_one(JobRow, job.id)
        files = [
            await services.files.intake(name, name.encode(), owner.id)
            for name in ("old.docx", "look.docx", "facts.txt")
        ]
        wanted = [MaterialIn(file_id=file.id) for file in files]
        await services.materials.add(session, row, wanted, owner)
        contract = await services.deliverables.add(
            session, job.id, DeliverableKind.DOCUMENT, "Contract", "contract.docx",
            base_file_id=files[0].id, repairs=True, covers_file_ids=[files[2].id],
        )  # fmt: skip
    await services.deliverables.promise(job.id, contract.id, look_file_id=files[1].id)
    [now] = await services.deliverables.of_job(job.id)
    assert (now.base, now.look, now.repairs, now.covers) == ("A", "B", True, ["C"])
    with pytest.raises(NotFound):
        await services.deliverables.promise("job_other", contract.id, look_file_id=files[1].id)
