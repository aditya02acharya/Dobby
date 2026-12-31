"""Whether a result has the look that somebody gave, and nothing else from that file."""

import io
import time
from dataclasses import replace
from typing import Any

import pptx
import pytest
from PIL import Image, ImageDraw
from pptx.dml.color import RGBColor
from pptx.util import Inches

from dobby.checks.context import CheckContext
from dobby.checks.kinds.left_over import NothingLeftOver, _left
from dobby.checks.kinds.looks import LookFollowed
from dobby.checks.kinds.slides import SlidesLegible
from dobby.checks.kinds.uncited import FactsAreCited
from dobby.contract import CheckStatus, DeliverableKind, MaterialUse, UseOrigin
from dobby.deliverables.exports.packages import read_package, write_package
from dobby.deliverables.looks.child import words_in
from dobby.store.tables import DeliverableRow, JobFileRow
from tests.engine.harness import with_few_checks
from tests.support import looks

from .test_material import give
from .world import World

PASSED, FAILED, COULD_NOT_RUN = CheckStatus.PASSED, CheckStatus.FAILED, CheckStatus.COULD_NOT_RUN
SLIDES, PAGE = DeliverableKind.SLIDES, DeliverableKind.INTERACTIVE
FOLLOWED, NOTHING_LEFT = "look_followed", "nothing_left_over"
TALK = "# Buses in service\n\nDecember 2026\n\n---\n\n## All buses run\n\n- One\n- Two\n"
CHOSEN = {"use": MaterialUse.LOOK, "quotable": False, "use_origin": UseOrigin.CHOSEN}


@pytest.fixture
def world(world: World) -> World:
    """With these checks alone: the others would take most of the time."""
    few = with_few_checks(world.services, LookFollowed(), NothingLeftOver(), SlidesLegible())
    return replace(world, services=few)


async def start(
    world: World, data: bytes, name: str = "client.pptx", request: str = "Make slides.", **row: Any
) -> str:
    await world.job(request)
    return await give(world, "A", name, data, **CHOSEN | row)


async def deliver(world: World, given: str, content: str | bytes, name: str = "talk.md") -> str:
    kind = PAGE if name.endswith(".html") else SLIDES
    kind = DeliverableKind.DOCUMENT if name.startswith("report") else kind
    made = await world.deliver(content, kind=kind, filename=name)
    await world.change(DeliverableRow, made, look_file_id=given)
    return made


async def exported(world: World, made: str) -> bytes:
    return await world.services.deliverables.finished(made, 1, "pptx")


async def test_slides_built_on_the_deck_have_its_look_and_nothing_else(world: World) -> None:
    given = await start(world, looks.deck())
    await deliver(world, given, TALK)
    found = await world.run()
    assert found[FOLLOWED].status == PASSED, found[FOLLOWED]
    assert "slide master" in found[FOLLOWED].summary
    assert found[FOLLOWED].shows == "It has the look of A."
    assert found[NOTHING_LEFT].status == PASSED, found[NOTHING_LEFT]


async def test_neither_is_asked_where_no_look_was_given(world: World) -> None:
    await world.job("Make slides.")
    await world.deliver(TALK, kind=SLIDES, filename="talk.md")
    assert {FOLLOWED, NOTHING_LEFT}.isdisjoint(await world.run())


async def test_what_the_look_says_on_every_slide_needs_no_source(world: World) -> None:
    world = replace(world, services=with_few_checks(world.services, FactsAreCited()))
    template = pptx.Presentation(io.BytesIO(looks.deck()))
    [line] = [
        each
        for each in template.slide_master.shapes
        if each.has_text_frame and not each.is_placeholder
    ]
    line.text_frame.text = "Zanzibar Lines has 1,200 people since 1982"
    out = io.BytesIO()
    template.save(out)
    given = await start(world, out.getvalue())
    made = await deliver(world, given, TALK)
    built = await exported(world, made)
    deck = await deliver(world, given, built, "built.pptx")
    assert "1982" in await world.services.deliverables.text(world.job_id, deck, 1)
    check = (await world.run())["facts_are_cited"]
    assert check.status == PASSED, check
    assert "1982" not in str(check.proofs)  # so no reviewer was asked about it


async def test_slides_that_an_agent_built_without_the_deck_fail(world: World) -> None:
    given = await start(world, looks.deck())
    plain = pptx.Presentation()
    slide = plain.slides.add_slide(plain.slide_layouts[1])
    slide.shapes.title.text = "Buses"
    out = io.BytesIO()
    plain.save(out)
    await deliver(world, given, out.getvalue(), "talk.pptx")
    result = (await world.run())[FOLLOWED]
    assert result.status == FAILED
    assert "colour" in result.summary
    assert any("Georgia" in line for line in str(result.proofs).split("\\n"))


@pytest.mark.parametrize(
    ("spoil", "said"),
    [
        (lambda slide: _box(slide, "word " * 40), "boxes of its own"),
        (lambda slide: _box(slide, "Look here", colour="00FF00"), "#00FF00"),
        (lambda slide: _box(slide, "Look here", face="Comic Sans MS"), "Comic Sans MS"),
    ],
)
async def test_what_does_not_fit_the_look_is_named(world: World, spoil: Any, said: str) -> None:
    given = await start(world, looks.deck())
    made = await deliver(world, given, TALK)
    deck = pptx.Presentation(io.BytesIO(await exported(world, made)))
    slide = deck.slides.add_slide(deck.slide_layouts[1])
    spoil(slide)
    out = io.BytesIO()
    deck.save(out)
    await deliver(world, given, out.getvalue(), "built.pptx")
    result = (await world.run())[FOLLOWED]
    assert result.status == FAILED
    assert said in result.summary
    assert "Slide 3" in result.summary


def _box(slide: Any, text: str, colour: str = "", face: str = "") -> None:
    run = slide.shapes.add_textbox(0, 0, Inches(4), Inches(1)).text_frame.paragraphs[0].add_run()
    run.text = text
    if colour:
        run.font.color.rgb = RGBColor.from_string(colour)
    if face:
        run.font.name = face


async def test_colours_and_letters_that_only_the_layouts_name_belong_to_the_look(
    world: World,
) -> None:
    """LibreOffice and Google leave the theme as it was, and Dobby copies the footer."""
    package = read_package(looks.deck())
    own = (
        b'<a:lstStyle><a:lvl1pPr><a:defRPr sz="1200"><a:solidFill><a:srgbClr val="009BDD"/>'
        b'</a:solidFill><a:latin typeface="Futura"/></a:defRPr></a:lvl1pPr></a:lstStyle>'
    )
    layouts = {
        path: content.replace(b"<a:lstStyle/>", own)
        for path, content in package.items()
        if path.startswith("ppt/slideLayouts/slide")
    }
    given = await start(world, write_package(package | layouts))
    made = await deliver(world, given, TALK)
    built = await exported(world, made)
    slides = [content for path, content in read_package(built).items() if "slides/slide" in path]
    assert any(b"009BDD" in each and b"Futura" in each for each in slides)
    assert (await world.run())[FOLLOWED].status == PASSED


async def test_a_missing_logo_is_noticed(world: World) -> None:
    given = await start(world, looks.deck())
    made = await deliver(world, given, TALK)
    package = read_package(await exported(world, made))
    [logo] = [path for path in package if "/media/" in path]
    spoiled = write_package(package | {logo: looks.logo("#000000")})
    await deliver(world, given, spoiled, "built.pptx")
    result = (await world.run())[FOLLOWED]
    assert (result.status, "logo" in result.summary) == (FAILED, True), result


async def test_a_word_file_built_on_another_one(world: World) -> None:
    given = await start(world, looks.letter(), "letter.docx", "Write a report.")
    await deliver(world, given, "# Buses\n\nAll of them run.\n", "report.md")
    found = await world.run()
    assert found[FOLLOWED].status == PASSED, found[FOLLOWED]
    assert found[NOTHING_LEFT].status == PASSED, found[NOTHING_LEFT]


async def test_the_look_of_a_page_is_said_not_to_be_checked(world: World) -> None:
    given = await start(world, looks.deck())
    page = "<!doctype html><html lang=en><title>Buses</title><h1>Buses</h1></html>"
    await deliver(world, given, page, "buses.html")
    result = (await world.run())[FOLLOWED]
    assert result.status == PASSED
    assert result.not_tried == ["Nobody checked whether this has the look of A."]


async def test_a_look_that_cannot_be_read_is_no_pass(world: World) -> None:
    given = await start(world, b"no presentation at all")
    await deliver(world, given, TALK)
    found = await world.run()
    assert found[FOLLOWED].status == COULD_NOT_RUN
    assert "Dobby's own look" in found[FOLLOWED].summary
    assert found[NOTHING_LEFT].status == COULD_NOT_RUN


# --- nothing left over ----------------------------------------------------------------------------


@pytest.mark.parametrize("what", ["sentence", "author", "notes", "comment author", "own property"])
async def test_what_comes_from_the_example_fails(world: World, what: str) -> None:
    given = await start(world, looks.deck())
    words = looks.PLANTED[what]
    await deliver(world, given, f"{TALK}- As before: {words}, and more\n")
    result = (await world.run())[NOTHING_LEFT]
    assert result.status == FAILED
    assert "This comes from A" in result.summary


async def test_what_only_the_properties_say_fails_too(world: World) -> None:
    given = await start(world, looks.deck())
    made = await deliver(world, given, TALK)
    deck = pptx.Presentation(io.BytesIO(await exported(world, made)))
    deck.core_properties.author = looks.PLANTED["author"]
    out = io.BytesIO()
    deck.save(out)
    await deliver(world, given, out.getvalue(), "built.pptx")
    result = (await world.run())[NOTHING_LEFT]
    assert (result.status, looks.PLANTED["author"] in result.summary) == (FAILED, True), result


async def test_words_that_somebody_asked_for_are_no_leftover(world: World) -> None:
    words = looks.PLANTED["sentence"]
    given = await start(world, looks.deck(), request=f"Make slides. Say that “{words}”.")
    await deliver(world, given, f"{TALK}- {words}\n")
    assert (await world.run())[NOTHING_LEFT].status == PASSED


async def test_a_fact_that_another_file_has_as_well_is_no_leftover(world: World) -> None:
    given = await start(world, looks.deck())
    words = looks.PLANTED["sentence"]
    other = await give(world, "B", "facts.txt", f"{words}. It has 41 buses.")
    await world.services.sources.add_file(world.job_id, other)
    await deliver(world, given, f"{TALK}- {words}\n")
    assert (await world.run())[NOTHING_LEFT].status == PASSED


async def test_a_look_that_may_also_be_quoted_leaves_nothing_to_look_for(world: World) -> None:
    given = await start(world, looks.deck(), quotable=True)
    await deliver(world, given, f"{TALK}- {looks.PLANTED['sentence']}\n")
    found = await world.run()
    assert NOTHING_LEFT not in found
    assert found[FOLLOWED].status == PASSED


async def test_a_file_that_is_no_longer_there_for_its_look_asks_for_nothing(world: World) -> None:
    given = await start(world, looks.deck())
    await deliver(world, given, TALK)
    await world.run()
    row = (world.job_id, given)
    await world.change(JobFileRow, row, use=MaterialUse.FACTS, quotable=True)
    assert {FOLLOWED, NOTHING_LEFT}.isdisjoint(await world.run())


@pytest.mark.parametrize(
    ("passage", "said", "found"),
    [
        ("Costs were 48,210 euros", "It costs 48210 euros now", ["48,210"]),
        ("Founded in 2019 with 1,000 people", "In 2019 there were 1000", []),
        ("Our plan for the depot at Harrow Lane is good", "A plan for the depot at Harrow Lane",
         ["plan for the depot at Harrow Lane"]),
        ("In the first half of the year sales rose", "In the first half of the year it rained", []),
        ("Results of Q3 2026", "Q3 2026", []),
        ("2025, 2026", "2025, 2026", []),
        ("48 210 euros", "48,210 euros", ["48 210"]),
        ("来期の売上は三割増加", "来期の売上は三割増加する", ["来期の売上は三割増加"]),
        ("Thank you very much", "Thank you very much", []),
        ("Next steps", "Next steps", []),
    ],
)  # fmt: skip
def test_only_what_is_no_coincidence_counts(passage: str, said: str, found: list[str]) -> None:
    assert _left([passage], [], said, "") == found


def test_a_role_is_no_name_of_a_person() -> None:
    assert _left([], ["Marketing", "Ana Kovac"], "Marketing by Ana Kovac", "") == ["Ana Kovac"]


def test_the_company_of_a_template_may_be_named_in_what_is_built_on_it() -> None:
    old = words_in(looks.deck())
    assert _left(old.passages, old.names, f"The plan of {looks.PLANTED['company']}", "") == []


def test_a_long_passage_that_other_material_has_too_is_compared_quickly() -> None:
    long = " ".join(f"word{number}" for number in range(20_000))
    started = time.process_time()
    assert _left([long], [], long, long) == []
    assert time.process_time() - started < 5


# --- the rest of the checks -----------------------------------------------------------------------


async def test_a_file_that_refers_to_a_missing_part_does_not_open(world: World) -> None:
    given = await start(world, looks.deck())
    made = await deliver(world, given, TALK)
    package = read_package(await exported(world, made))
    logo = next(path for path in package if "/media/" in path)
    broken = write_package({path: data for path, data in package.items() if path != logo})
    await world.deliver(broken, kind=SLIDES, filename="built.pptx")
    result = (await world.run())["file_opens"]
    assert result.status == FAILED
    assert "refers to a part that is not in it" in result.summary


async def test_a_file_is_opened_again_when_its_look_was_replaced(world: World) -> None:
    """It is made anew from the look, so the bytes that somebody downloads are other ones."""
    given = await start(world, looks.deck())
    made = await deliver(world, given, TALK)
    await world.run()
    row = (world.job_id, given)
    await give(world, "B", "newer.pptx", looks.deck() + b" ", **CHOSEN)
    assert (await world.now())["file_opens"].status == PASSED
    await world.change(JobFileRow, row, replaced_by="B")
    now = await world.now()
    assert {now[key].status for key in ("file_opens", "slides_legible")} == {CheckStatus.STALE}
    assert made


@pytest.mark.parametrize(("own_box", "status"), [(False, PASSED), (True, FAILED)])
async def test_faint_text_is_told_where_the_brand_wants_it_and_fails_where_it_is_ours(
    world: World, monkeypatch: pytest.MonkeyPatch, own_box: bool, status: CheckStatus
) -> None:
    """Every word on these pages is a pale grey, whatever it is."""
    page = Image.new("RGB", (1334, 750), "white")
    pen = ImageDraw.Draw(page)
    for y in range(0, 750, 6):
        pen.line((0, y, 1334, y), fill="#C8C8C8", width=2)
    drawn = io.BytesIO()
    page.save(drawn, "PNG")

    async def pages(ctx: CheckContext) -> list[bytes]:
        return [drawn.getvalue()] * 2

    monkeypatch.setattr(CheckContext, "pages", pages)
    given = await start(world, looks.deck())
    made = await deliver(world, given, TALK)
    if own_box:
        deck = pptx.Presentation(io.BytesIO(await exported(world, made)))
        _box(deck.slides[1], "This box is ours")
        out = io.BytesIO()
        deck.save(out)
        await deliver(world, given, out.getvalue(), "built.pptx")
    result = (await world.run())["slides_legible"]
    assert result.status == status, result
    if status == PASSED:
        assert "hardly stands out" in result.summary
        assert "That is how A has it." in result.summary
