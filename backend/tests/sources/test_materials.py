"""Handing things over to a job, naming them, and saying what they are for."""

import asyncio
from string import ascii_uppercase

import pytest

from dobby.contract import (
    ClaimKind,
    JobStatus,
    MaterialChange,
    MaterialIn,
    MaterialUse,
    UseOrigin,
)
from dobby.core.errors import Conflict, Forbidden, Invalid, NotFound
from dobby.evidence.claims import QuoteIn
from dobby.organisation.access import require_file
from dobby.sources.material_rows import items_of, named, next_letter
from dobby.store.tables import JobGrantRow
from tests.support.company import add_job, model, owner, people, read_job

__all__ = ["model", "owner", "people"]


@pytest.fixture
async def job(services, people) -> str:
    return (await add_job(services, people["Ann"], status=JobStatus.RUNNING)).id


@pytest.fixture
def give(services, people, job):
    """Upload files as Ann and add them to her job, each with the same words about its use."""

    async def add(*names: str, **about):
        wanted = []
        for name in names:
            file = await services.files.intake(name, f"text of {name}".encode(), people["Ann"].id)
            wanted.append(MaterialIn(file_id=file.id, **about))
        return await services.materials.add_to_job(job, wanted, people["Ann"])

    return add


async def items(services, job, **options):
    async with services.database.session() as session:
        return await items_of(session, job, **options)


@pytest.mark.parametrize(
    ("used", "expected"),
    [([], "A"), (["A", "C"], "D"), (["Z"], "AA"), (["Z", "AZ"], "BA"), (["ZZ", "B"], "AAA")],
)
def test_the_next_letter_follows_the_highest(used, expected):
    assert next_letter(used) == expected


async def test_letters_do_not_shift_and_are_never_given_again(services, people, job, give):
    first, second = await give("contract.docx", "contract.docx")
    assert (first.letter, second.letter) == ("A", "B")
    assert (first.path, second.path) == ("contract.docx", "contract (2).docx")
    ann = people["Ann"]
    await services.materials.change(job, "A", MaterialChange(removed=True), ann)
    [third] = await give("contract.docx")
    assert (third.letter, third.path) == ("C", "contract (3).docx")
    assert [each.letter for each in await services.materials.of_job(job)] == ["B", "C"]
    with pytest.raises(NotFound, match="no material A"):
        await services.materials.change(job, "A", MaterialChange(quotable=False), ann)


async def test_after_z_the_order_holds(services, job, give):
    await give(*[f"{number}.txt" for number in range(28)])
    letters = [item.letter for item in await items(services, job)]
    assert letters[0] == "A"
    assert letters[-3:] == ["Z", "AA", "AB"]


async def test_a_project_and_the_folder_it_is_unpacked_to_have_one_name(give):
    given = await give("app", "app.zip")
    assert [each.path for each in given] == ["app", "app (2).zip"]


@pytest.mark.parametrize(
    ("about", "use", "origin", "quotable"),
    [
        ({}, MaterialUse.FACTS, UseOrigin.DEFAULT, True),
        ({"guess": "look"}, MaterialUse.LOOK, UseOrigin.GUESSED, False),
        ({"use": "background", "guess": "look"}, MaterialUse.BACKGROUND, UseOrigin.CHOSEN, False),
        ({"use": "look", "quotable": True}, MaterialUse.LOOK, UseOrigin.CHOSEN, True),
    ],
)
async def test_what_a_person_said_counts_before_a_guess(give, about, use, origin, quotable):
    [given] = await give("deck.pptx", **about)
    assert (given.use, given.use_origin, given.quotable) == (use, origin, quotable)


async def test_rules_bind_only_once_a_person_chose_them(services, people, job, give):
    await give("scheme.md", guess="follow")
    assert [item.use for item in await items(services, job)] == [MaterialUse.FACTS]
    follow = MaterialChange(use=MaterialUse.FOLLOW)
    changed = await services.materials.change(job, "a", follow, people["Ann"])
    assert changed.use_origin == UseOrigin.CHOSEN
    assert [item.use for item in await items(services, job)] == [MaterialUse.FOLLOW]


async def test_changing_the_use_settles_whether_it_may_be_quoted(services, people, job, give):
    await give("deck.pptx")

    async def change(**wanted):
        await services.materials.change(job, "A", MaterialChange(**wanted), people["Ann"])
        [now] = await services.materials.of_job(job)
        return now.quotable

    assert await change(use="look") is False
    assert await change(quotable=True) is True
    assert await change(use="look") is True, "nothing changed"
    assert await change(use="background") is False
    changes = [
        event.data["fields"]
        for event in await services.events.read(job_id=job)
        if event.type == "material.changed"
    ]
    assert changes == [["use", "quotable"], ["quotable"], ["use", "quotable"]]


async def test_one_that_replaces_another_takes_its_place(services, people, job, give):
    await give("old.txt", use="background", group="Offers")
    [new] = await give("new.txt", replaces="a")
    assert (new.letter, new.use, new.quotable) == ("B", MaterialUse.BACKGROUND, False)
    assert [item.letter for item in await items(services, job)] == ["B"]
    assert [each.replaced_by for each in await services.materials.of_job(job)] == ["B", None]
    await services.materials.change(job, "B", MaterialChange(removed=True), people["Ann"])
    assert [item.letter for item in await items(services, job)] == ["A"], "it counts again"
    with pytest.raises(Invalid, match="no Q in this job"):
        await give("newer.txt", replaces="Q")


async def test_whatever_took_its_place_keeps_it(services, people, job, give):
    await give("first.txt")
    await give("second.txt", replaces="A")
    await give("third.txt", replaces="B")
    with pytest.raises(Invalid, match="C is used instead of B already"):
        await give("fourth.txt", replaces="B")
    await services.materials.change(job, "B", MaterialChange(removed=True), people["Ann"])
    assert [item.letter for item in await items(services, job)] == ["C"]
    await services.materials.change(job, "C", MaterialChange(removed=True), people["Ann"])
    assert [item.letter for item in await items(services, job)] == ["A"]


async def test_a_guess_does_not_overrule_what_a_person_chose(services, people, job, give):
    await give("terms.txt", use="background")
    [new] = await give("terms-june.txt", replaces="A", guess="facts")
    assert (new.use, new.use_origin) == (MaterialUse.BACKGROUND, UseOrigin.CHOSEN)
    again = [MaterialIn(file_id=new.id, guess="facts", replaces="A")]
    [same] = await services.materials.add_to_job(job, again, people["Ann"])
    assert (same.letter, same.use, same.quotable) == ("B", MaterialUse.BACKGROUND, False)


async def test_names_that_look_the_same_are_not_given_twice(give):
    pairs = [
        ("re\u0301sume\u0301.txt", "résumé.txt"),
        ("NOTES.txt", "notes.txt"),
        ("a.txt ", "a.txt"),
    ]
    names = [each.path for pair in pairs for each in await give(*pair)]
    assert names[1::2] == ["résumé (2).txt", "notes (2).txt", "a (2).txt"]


async def test_many_at_once_each_get_a_letter_and_a_name(services, people, job, give):
    given = await asyncio.gather(*(give("same.txt", group=str(number)) for number in range(30)))
    letters = sorted((each.letter for [each] in given), key=lambda letter: (len(letter), letter))
    assert letters == [*ascii_uppercase, "AA", "AB", "AC", "AD"]
    assert len({each.path for [each] in given}) == 30


async def test_what_is_cited_stays(services, people, job, give):
    [given] = await give("offer.txt")
    source = (await services.sources.add_file(job, given.id)).source
    quote = QuoteIn(source=source.number, quote="text of offer.txt")
    await services.evidences.claim(job, "There is an offer.", ClaimKind.FINDING, [quote])
    with pytest.raises(Conflict, match="A is cited"):
        await services.materials.change(job, "A", MaterialChange(removed=True), people["Ann"])


async def test_what_was_taken_away_cannot_be_opened(services, people, job, give):
    [given] = await give("offer.txt")
    await services.materials.change(job, "A", MaterialChange(removed=True), people["Ann"])
    with pytest.raises(NotFound):
        await services.sources.add_file(job, given.id)


async def test_who_is_named_in_a_job_sees_its_material_and_changes_none(
    services, people, job, give
):
    [given] = await give("offer.txt")
    named = [
        JobGrantRow(job_id=job, person_id=people["Vic"].id),
        JobGrantRow(job_id=job, person_id=people["Pat"].id, can_approve=True),
    ]
    async with services.database.session() as session:
        session.add_all(named)
    own = await services.files.intake("own.txt", b"own", people["Pat"].id)
    for person in (people["Vic"], people["Pat"]):
        with pytest.raises(Forbidden):
            await services.materials.add_to_job(job, [MaterialIn(file_id=own.id)], person)
        with pytest.raises(Forbidden):
            await services.materials.change(job, "A", MaterialChange(removed=True), person)

    async def opened_by_vic():
        async with services.database.session() as session:
            return (await require_file(session, people["Vic"], given.id)).name

    assert await opened_by_vic() == "offer.txt"
    await services.materials.change(job, "A", MaterialChange(removed=True), people["Ann"])
    with pytest.raises(NotFound):
        await opened_by_vic()


async def test_only_own_files_and_only_while_the_job_runs(services, people, job):
    file = await services.files.intake("a.txt", b"a", people["Max"].id)
    wanted = [MaterialIn(file_id=file.id)]
    with pytest.raises(Invalid, match="someone else uploaded it"):
        await services.materials.add_to_job(job, wanted, people["Ann"])
    with pytest.raises(NotFound):
        await services.materials.add_to_job(job, wanted, people["Max"])
    ended = await add_job(services, people["Max"], status=JobStatus.COMPLETE)
    with pytest.raises(Conflict, match="Add it with a revision"):
        await services.materials.add_to_job(ended.id, wanted, people["Max"])
    with pytest.raises(Conflict, match="ended"):
        await services.materials.change(ended.id, "A", MaterialChange(), people["Max"])
    assert (await read_job(services, ended.id)).status == JobStatus.COMPLETE
    with pytest.raises((Forbidden, NotFound)):
        await services.materials.add_to_job(ended.id, wanted, people["Vic"])


async def test_a_job_takes_500_items(services, people, job, give, monkeypatch):
    monkeypatch.setattr("dobby.sources.materials._MOST", 2)
    await give("1.txt", "2.txt")
    with pytest.raises(Invalid, match="A job takes at most"):
        await give("3.txt")
    assert len(await services.materials.of_job(job)) == 2
    monkeypatch.undo()
    many = [MaterialIn(file_id=f"fil_{number}") for number in range(70_000)]
    with pytest.raises(Invalid, match="at most 500 files"):  # more than one query can name
        await services.materials.add_to_job(job, many, people["Ann"])


@pytest.mark.parametrize(
    ("wanted", "found"),
    [
        ("B", ("B", "")),
        ("b", ("B", "")),
        ("contract (2).docx", ("B", "")),
        ("supplied/Contract (2).docx", ("B", "")),
        ("./supplied/contract.docx", ("A", "")),
        ("C/src/app.py", ("C", "src/app.py")),
        ("supplied/shop/src/app.py", ("C", "src/app.py")),
        ("shop.zip/src/app.py", ("C", "src/app.py")),
        ("supplied/STRASSE/app.py", ("D", "app.py")),
        ("resume\u0301.txt", ("E", "")),
        ("a/data.csv", None),  # a folder that a program made
        ("shop/src/app.py", None),  # likewise, perhaps with changes
        ("supplied/a", None),
        ("notes.md", None),
    ],
)
async def test_an_item_is_found_by_whatever_it_is_called(services, job, give, wanted, found):
    await give("contract.docx", "contract.docx", "shop.zip", "Straße.zip", "resumé.txt")
    hit = named(await items(services, job), wanted)
    assert (hit and (hit[0].letter, hit[1])) == found
