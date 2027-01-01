"""Pages and sheets as they are handed over: tried, printed, and held against the material."""

import io
from typing import Any

import pypdf
import pytest
from pypdf.generic import DecodedStreamObject, NameObject
from sqlalchemy import select

from dobby.checks.kinds.pages import MEND_FIRST, FitsThePaper, PageAsItStands, ResultReviewed
from dobby.contract import Check, CheckStatus, DeliverableKind, JobMode, JobStatus, Outcome
from dobby.store.tables import CheckRow, ClaimRow

from .reviewer import WORKER, ScriptedReviewer
from .world import World

STANDS, PAPER, REVIEWED = PageAsItStands.key, FitsThePaper.key, ResultReviewed.key
REQUEST = "A page for the steps to the harbour.\nDogs are not allowed after 9 in the morning."


def page(body: str = "<p>Take the steps by the boathouse.</p>", head: str = "") -> str:
    return (
        '<!doctype html><html lang="en"><title>The steps</title><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width">'
        f"{head}<main><h1>To the harbour</h1>{body}</main></html>"
    )


def sheets(*bodies: str, size: str = "A4") -> str:
    each = "".join(f'<section class="sheet">{body}</section>' for body in bodies)
    return (
        '<!doctype html><html lang="en"><title>The steps</title><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width">'
        f"<style>@page {{ size: {size}; margin: 0 }} body {{ margin: 0 }}"
        ".sheet { padding: 5mm; break-after: page }"
        ".sheet:last-child { break-after: auto }</style>"
        f'<main class="dobby-paper">{each}</main></html>'
    )


async def checked(lab: World, html: str, request: str = REQUEST, **job: Any) -> dict[str, Check]:
    await lab.job(request, clauses=["It shows the steps"], **job)
    await lab.deliver(html, kind=DeliverableKind.ANSWER, filename="steps.html")
    return await lab.run()


async def in_zone(lab: World, zone: str) -> None:
    settings = await lab.services.preferences.get()
    await lab.services.preferences.put(settings.model_copy(update={"timezone": zone}), "Owner")


def about(check: Check) -> tuple[Any, ...]:
    return check.status, check.summary, check.proofs


# --- It works as it stands ----------------------------------------------------------------------


async def test_a_sound_page_passes_and_the_reviewer_sees_it(
    lab: World, reviewer: ScriptedReviewer
) -> None:
    checks = await checked(lab, page())
    for key in (STANDS, PAPER, REVIEWED):
        assert checks[key].status == CheckStatus.PASSED, about(checks[key])
    asked = next(filter(_asks, reviewer.requests))
    assert sum(each.images for each in asked.messages) >= 2
    text = "\n".join(each.text for each in asked.messages)
    assert "on a wide screen, as it opens" in text
    assert "on a phone, as it opens" in text
    assert "Dogs are not allowed after 9" in text
    assert (await lab.decide()).status == JobStatus.COMPLETE


def _asks(request: Any) -> bool:
    return "answers" in (request.wanted_schema or {}).get("properties", {})


async def test_what_the_tool_finds_keeps_the_job_from_being_complete(lab: World) -> None:
    checks = await checked(lab, page("<script>nothing.here()</script>"))
    assert checks[STANDS].status == CheckStatus.FAILED
    assert "nothing is not defined" in checks[STANDS].summary, about(checks[STANDS])
    assert (await lab.decide()).status == JobStatus.PARTIAL
    async with lab.services.database.session() as session:
        rows = await session.scalars(select(CheckRow).where(CheckRow.status == CheckStatus.FAILED))
        matters = {tuple(each.about) for each in rows}
    assert len(matters) == 1, "that the page fails is one matter, whichever check met it"


async def test_a_number_that_names_no_claim_is_a_fault(lab: World) -> None:
    await lab.job(REQUEST)
    source = await lab.source("The steps opened in 1902.")
    claim = await lab.claim("It opened in 1902.", source, "opened in 1902")
    kind, line = DeliverableKind.ANSWER, '<p data-c="c{}">It opened in 1902.</p>'
    steps = await lab.deliver(page(line.format(7)), kind=kind, filename="steps.html")
    wrong = (await lab.run())[STANDS]
    assert (wrong.status, "data-c names c7" in wrong.summary) == (CheckStatus.FAILED, True)
    await lab.deliver(page(line.format(claim.number)), kind=kind, filename="steps.html")
    assert (await lab.run())[STANDS].status == CheckStatus.PASSED
    async with lab.services.database.session() as session:
        row = await session.get_one(ClaimRow, claim.id)
        assert row.deliverable_ids == [steps], "the page is among what rests on the claim"


async def test_without_a_sandbox_nothing_is_said_against_the_page(world: World) -> None:
    checks = await checked(world, page())
    for key in (STANDS, PAPER):
        assert checks[key].status == CheckStatus.COULD_NOT_RUN


# --- Paper --------------------------------------------------------------------------------------


async def test_an_empty_sheet_is_found(lab: World) -> None:
    checks = await checked(lab, sheets("<h1>Steps</h1>", "&nbsp;"))
    assert checks[PAPER].status == CheckStatus.FAILED, about(checks[PAPER])
    assert "it has 2 sheets of 210 by 297 mm, and sheet 2 is empty" in checks[PAPER].summary


@pytest.mark.parametrize(
    ("zone", "size", "request_text", "status"),
    [
        ("America/Chicago", "A4", REQUEST, CheckStatus.FAILED),
        ("America/Chicago", "letter", REQUEST, CheckStatus.PASSED),
        ("Europe/Vienna", "letter", REQUEST, CheckStatus.FAILED),
        ("Europe/Vienna", "letter", f"{REQUEST} On US letter, please.", CheckStatus.PASSED),
        ("UTC", "letter", REQUEST, CheckStatus.PASSED),
        ("America/Chicago", "100mm 60mm", REQUEST, CheckStatus.PASSED),
    ],
)
async def test_a_sheet_has_the_paper_of_the_country(
    lab: World, zone: str, size: str, request_text: str, status: CheckStatus
) -> None:
    await in_zone(lab, zone)
    checks = await checked(lab, sheets("<h1>Steps</h1>", size=size), request_text)
    assert checks[PAPER].status == status, about(checks[PAPER])


# --- The result against its material ------------------------------------------------------------

DOGS = {
    "question": 3,
    "where": "The time for dogs",
    "material": "Dogs are not allowed after 9 in the morning.",
    "why": "Somebody would take the dog at ten and pay a fine.",
    "weight": "stop",
}


async def test_only_what_weighs_the_most_closes_the_gate(
    lab: World, reviewer: ScriptedReviewer
) -> None:
    small = DOGS | {"weight": "mend", "why": "It is said only at the end."}
    reviewer.faults = lambda _: [small, DOGS]
    review = (await checked(lab, page()))[REVIEWED]
    assert review.status == CheckStatus.FAILED
    assert "take the dog at ten" in review.summary
    assert len(review.proofs) == 2
    assert (await lab.decide()).status == JobStatus.PARTIAL


@pytest.mark.parametrize("weight", ["mend", "note"])
async def test_something_small_is_named_and_stops_nothing(
    lab: World, reviewer: ScriptedReviewer, weight: str
) -> None:
    reviewer.faults = lambda _: [DOGS | {"weight": weight}]
    review = (await checked(lab, page()))[REVIEWED]
    assert review.status == CheckStatus.PASSED
    goes_back = any(each.label == MEND_FIRST for each in review.proofs)
    assert goes_back is (weight == "mend")
    assert "take the dog at ten" in review.proofs[0].content
    assert (await lab.decide()).status == JobStatus.COMPLETE


async def test_an_objection_that_quotes_what_is_not_there_stops_nothing(
    lab: World, reviewer: ScriptedReviewer
) -> None:
    reviewer.faults = lambda _: [DOGS | {"material": "Cats pay double on Sundays."}]
    review = (await checked(lab, page()))[REVIEWED]
    assert review.status == CheckStatus.COULD_NOT_RUN
    assert (await lab.decide()).status == JobStatus.COMPLETE


async def test_a_stop_without_a_sentence_of_the_material_counts(
    lab: World, reviewer: ScriptedReviewer
) -> None:
    reviewer.faults = lambda _: [DOGS | {"material": ""}]
    assert (await checked(lab, page()))[REVIEWED].status == CheckStatus.FAILED


@pytest.mark.parametrize("silence", ["nothing", "one question", "a weight"])
async def test_what_the_reviewer_left_unanswered_is_no_praise(
    lab: World, reviewer: ScriptedReviewer, silence: str
) -> None:
    if silence == "a weight":
        reviewer.faults = lambda _: [DOGS | {"weight": ""}]
    else:
        reviewer.questions = () if silence == "nothing" else range(1, 9)
    review = (await checked(lab, page()))[REVIEWED]
    assert review.status == CheckStatus.COULD_NOT_RUN, about(review)
    assert "left questions about it unanswered" in review.summary
    assert (await lab.decide()).status == JobStatus.COMPLETE


async def test_a_stop_counts_although_other_questions_were_left_out(
    lab: World, reviewer: ScriptedReviewer
) -> None:
    reviewer.faults, reviewer.questions = lambda _: [DOGS], (3,)
    assert (await checked(lab, page()))[REVIEWED].status == CheckStatus.FAILED


def said_of_the_judging(outcome: Outcome) -> list[str]:
    lines = [*outcome.disclosures, *outcome.not_tried, *outcome.usual]
    return [each for each in lines if "second model" in each or "Only the model" in each]


async def test_without_a_second_model_one_line_says_so(
    lab: World, reviewer: ScriptedReviewer
) -> None:
    own = {"review_model": f"{lab.gateway_id}/{WORKER}"}
    review = (await checked(lab, page(), **own))[REVIEWED]
    assert review.status == CheckStatus.COULD_NOT_RUN
    assert not any(map(_asks, reviewer.requests)), "its maker's answer would prove nothing"
    outcome = await lab.decide()
    assert outcome.status == JobStatus.COMPLETE
    assert len(said_of_the_judging(outcome)) == 1, outcome


async def test_it_is_one_line_when_no_program_speaks_for_the_page_either(world: World) -> None:
    await checked(world, page(), review_model=f"{world.gateway_id}/{WORKER}")
    outcome = await world.decide()
    assert len(said_of_the_judging(outcome)) == 1, outcome


async def test_words_and_files_of_other_programs_are_not_tried_as_pages(lab: World) -> None:
    await lab.job(REQUEST)
    await lab.deliver("# Steps\n\nTake the steps by the boathouse.")
    assert not {STANDS, PAPER, REVIEWED} & (await lab.run()).keys()


# --- What goes with it --------------------------------------------------------------------------


@pytest.mark.parametrize("empty", [False, True])
async def test_a_drawing_as_a_pdf_has_content_and_an_empty_sheet_has_none(
    world: World, empty: bool
) -> None:
    await world.job("Draw an owl for the door.", mode=JobMode.DIRECT)
    drawn = b"" if empty else b"0.5 0.3 0.2 rg 100 300 200 200 re f"
    writer, data = pypdf.PdfWriter(), io.BytesIO()
    (code := DecodedStreamObject()).set_data(drawn)
    sheet = writer.add_blank_page(595, 842)
    sheet[NameObject("/Contents")] = writer._add_object(code)
    writer.write(data)
    await world.deliver(data.getvalue(), kind=DeliverableKind.ANSWER, filename="owl.pdf")
    found = (await world.run())["file_opens"]
    assert found.status == (CheckStatus.FAILED if empty else CheckStatus.PASSED), found.summary


async def test_the_code_of_a_drawing_has_no_links_but_those_to_press(world: World) -> None:
    """Every SVG names its format with an address, and the person was told to open that one."""
    drawing = '<svg xmlns="http://www.w3.org/2000/svg">{}<circle r="9"/></svg>'
    await world.job("Draw an owl for the door.", mode=JobMode.DIRECT)
    for inside, status in (("", CheckStatus.PASSED), ("<a href='nest.html'/>", CheckStatus.FAILED)):
        await world.deliver(drawing.format(inside), kind=DeliverableKind.ANSWER, filename="owl.svg")
        found = (await world.run())["links_lead_somewhere"]
        assert found.status == status, found.summary


async def test_a_hidden_figure_is_not_told_as_a_thing_nobody_could_use(lab: World) -> None:
    """Its name is the nought that stands there until a value is known."""
    hidden = "<button hidden>0</button><button hidden>Show more</button>"
    press = "<button onclick=\"this.after('!')\">Go</button>"
    checks = await checked(lab, page(press + hidden))
    told = " ".join((await lab.decide()).not_tried)
    assert "“Show more” could not be used" in told, about(checks["controls_respond"])
    assert "“0”" not in told
    assert "questions" not in told, "nothing hints that it asks any"
