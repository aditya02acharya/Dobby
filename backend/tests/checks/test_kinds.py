"""What code finds in each kind of file, without a sandbox or a model's judgement."""

import io
import zipfile
from datetime import timedelta

import pptx
import pytest
from PIL import Image, ImageDraw
from pptx.util import Inches, Pt

from dobby.checks.pages import look_at, pages_of_text
from dobby.contract import (
    ActionStatus,
    CheckStatus,
    ClaimKind,
    DeliverableKind,
    JobStatus,
    NotifyWhen,
    SourceKind,
    Verb,
    VersionCreate,
)
from dobby.core.errors import LimitReached
from dobby.evidence.sceptic import Sceptic
from dobby.store.tables import (
    ConflictRow,
    FileRow,
    JobRow,
    LockedPassageRow,
    StandingWorkRow,
    ToolCallState,
)
from tests.support.documents import pdf
from tests.support.points import point
from tests.support.rows import MOMENT, job_file

from .reviewer import ScriptedReviewer
from .world import World, workbook

FAILED, PASSED = CheckStatus.FAILED, CheckStatus.PASSED
COULD_NOT_RUN = CheckStatus.COULD_NOT_RUN


# --- Spreadsheets -----------------------------------------------------------------------


COSTS = {
    "A1": "Item", "B1": "Units", "C1": "Price", "D1": "Cost",
    "A2": "Chairs", "B2": 4, "C2": 50, "D2": "=B2*C2",
    "A3": "Desks", "B3": 2, "C3": 300, "D3": "=B3*C3",
    "A4": "Lamps", "B4": 6, "C4": 20, "D4": "=B4*C4",
    "A5": "Total", "D5": "=SUM(D2:D4)",
}  # fmt: skip


async def _workbook(world: World, **changes: object) -> dict:
    await world.job(clauses=["Adds up the costs"])
    await world.deliver(
        workbook(COSTS | changes),
        kind=DeliverableKind.SPREADSHEET,
        filename="costs.xlsx",
    )
    return await world.run()


async def test_a_sound_workbook(world: World) -> None:
    checks = await _workbook(world)
    assert checks["formulas_not_typed_over"].status == PASSED
    assert checks["units_and_dates"].status == PASSED


async def test_a_number_typed_over_a_formula(world: World) -> None:
    check = (await _workbook(world, D3=600))["formulas_not_typed_over"]
    assert check.status == FAILED
    assert "Costs!D3 is a typed 600" in check.summary


async def test_an_assumption_buried_in_formulas(world: World) -> None:
    changes = {f"D{row}": f"=B{row}*C{row}*1.23" for row in (2, 3, 4)}
    check = (await _workbook(world, **changes))["formulas_not_typed_over"]
    assert check.status == FAILED
    assert "1.23" in check.summary


async def test_numbers_and_dates_as_text(world: World) -> None:
    checks = await _workbook(world, C3="300", E1="Due", E2="2026-05-01", E3="2026-06-01")
    check = checks["units_and_dates"]
    assert check.status == FAILED
    assert "Costs!C3 holds 300 as text" in check.proofs[0].content
    assert "2026-05-01" in check.proofs[0].content


# --- Slides -----------------------------------------------------------------------------


async def _slides(world: World, request: str = "Make a deck.", **box: float) -> dict:
    deck = pptx.Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[5])
    slide.shapes.title.text = "Two suppliers compared"
    frame = slide.shapes.add_textbox(
        Inches(box.get("left", 1)), Inches(box.get("top", 3)), Inches(6), Inches(1)
    ).text_frame
    run = frame.paragraphs[0].add_run()
    run.text = "The first supplier delivers sooner"
    run.font.size = Pt(box.get("size", 24))
    out = io.BytesIO()
    deck.save(out)
    await world.job(request, clauses=["Compares two suppliers"])
    await world.deliver(
        out.getvalue(),
        kind=DeliverableKind.SLIDES,
        filename="deck.pptx",
    )
    return await world.run()


async def test_a_sound_deck(world: World) -> None:
    checks = await _slides(world)
    for key in ("slides_laid_out", "slides_complete"):
        assert checks[key].status == PASSED, checks[key].summary
    contrast = checks["slides_legible"]
    assert contrast.status == COULD_NOT_RUN  # nobody could look at the slides
    assert "sandbox" in contrast.summary


async def test_text_beside_the_slide(world: World) -> None:
    check = (await _slides(world, left=9))["slides_laid_out"]
    assert check.status == FAILED


async def test_text_on_top_of_other_text(world: World) -> None:
    check = (await _slides(world, top=0.5))["slides_laid_out"]
    assert check.status == FAILED
    assert "overlap" in check.summary.lower() or "over" in check.summary.lower()


async def test_text_too_small_to_read(world: World) -> None:
    check = (await _slides(world, size=7))["slides_legible"]
    assert check.status == FAILED
    assert "7" in check.summary


async def test_speaker_notes_only_when_asked_for(world: World) -> None:
    assert "slide_notes" not in await _slides(world)
    checks = await _slides(world, "Make a deck with speaker notes.")
    assert checks["slide_notes"].status == FAILED


# --- Documents --------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "key", "words"),
    [
        ("# One\n\n### Three\n\nText that says something.\n", "headings_in_order", "jumps"),
        ("# One\n\n## Two\n\n## Three\n\nText here.\n", "headings_in_order", "nothing under"),
        ("# One\n\n| a | b |\n|---|---|\n| 1 |\n", "tables_are_whole", "1 cells"),
        ("See [the annex](#annex) for all details.\n", "links_lead_somewhere", "annex"),
        ("The price is [insert price] for each.\n", "nothing_unfinished", "[insert price]"),
        ("The price is TBD at this moment.\n", "nothing_unfinished", "TBD"),
    ],
)
async def test_defects_of_a_document(world: World, text: str, key: str, words: str) -> None:
    await world.job(clauses=["Says something"])
    await world.deliver(text)
    check = (await world.run())[key]
    assert check.status == FAILED
    assert words in check.summary


async def test_blanks_are_wanted_in_a_template(world: World) -> None:
    await world.job("Write a template for a contract.", clauses=["Has blanks"])
    await world.deliver("This contract is between [name of company] and us.\n")
    assert (await world.run())["nothing_unfinished"].status == PASSED


def test_pages_as_they_look() -> None:
    assert look_at(1, _page()).blank
    text = look_at(2, _page((100, 300, 700, 308), (100, 340, 700, 348)))
    assert not text.blank
    assert not text.cut_off
    assert look_at(3, _page((100, 300, 800, 308))).cut_off
    assert not look_at(4, _page((400, 0, 800, 1100))).cut_off  # a coloured half of a cover


def _page(*boxes: tuple[int, int, int, int]) -> bytes:
    image = Image.new("RGB", (800, 1100), "white")
    for box in boxes:
        ImageDraw.Draw(image).rectangle(box, fill="black")
    out = io.BytesIO()
    image.save(out, "PNG")
    return out.getvalue()


# --- Software ---------------------------------------------------------------------------


async def test_untested_files_are_named(world: World) -> None:
    files = {
        "prices.py": "def total(): return 1\n",
        "mail.py": "def send(): ...\n",
        "test_prices.py": "from prices import total\n\ndef test_total(): assert total() == 1\n",
    }
    await world.job(clauses=["Adds up prices"])
    await world.deliver(archive(files), kind=DeliverableKind.SOFTWARE, filename="tool.zip")
    check = (await world.run())["untested_parts_named"]
    assert check.status == FAILED
    assert "mail.py" in check.summary
    files["README.md"] = "mail.py is untested, because it needs a mail server."
    await world.deliver(archive(files), kind=DeliverableKind.SOFTWARE, filename="tool.zip")
    assert (await world.run())["untested_parts_named"].status == PASSED


def archive(files: dict[str, str]) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as package:
        for path, text in files.items():
            package.writestr(path, text)
    return out.getvalue()


# --- Processes --------------------------------------------------------------------------


async def _process(world: World, text: str = "The offer went to our partner.\n") -> None:
    await world.job(clauses=["The offer is sent"])
    await world.deliver(text, kind=DeliverableKind.PROCESS, filename="record.md")


async def test_an_action_as_approved(world: World) -> None:
    await _process(world)
    await world.action()
    checks = await world.run()
    assert checks["actions_as_approved"].status == PASSED
    assert "Accepted by the mail server as 42" in checks["actions_as_approved"].proofs[0].content


@pytest.mark.parametrize(
    ("changes", "words"),
    [
        ({"fingerprint": "of something else"}, "not what was approved"),
        ({"terms": "Pay 500 euros"}, "terms"),
        ({"receipt": ""}, "no receipt"),
        ({"status": ActionStatus.FAILED, "receipt": "Mailbox full"}, "did not happen"),
    ],
)
async def test_an_action_that_differs(world: World, changes: dict, words: str) -> None:
    await _process(world)
    await world.action(**changes)
    check = (await world.run())["actions_as_approved"]
    assert check.status == FAILED
    assert words in check.summary


async def test_a_process_that_did_nothing(world: World) -> None:
    await _process(world, "The offer has been sent to our partner.\n")
    checks = await world.run()
    assert checks["actions_as_approved"].status == FAILED
    assert checks["says_only_what_happened"].status == FAILED


async def test_private_words_that_left_without_approval(world: World) -> None:
    secret = "The margin on this product is forty percent before any discount is given"
    await _process(world)
    await world.source(f"Internal. {secret}.", "Margins", private=True, kind=SourceKind.FILE)
    action = await world.action(payload={"body": f"Hello. {secret}!"}, decided_by=None)
    check = (await world.run())["private_stays_inside"]
    assert check.status == FAILED
    assert "Margins" in check.summary
    await world.change(type(action), action.id, decided_by="Owner")
    assert (await world.run())["private_stays_inside"].status == PASSED


async def test_reading_is_not_an_outward_action(world: World) -> None:
    await _process(world)
    await world.action(verb=Verb.INSPECT)
    assert "private_stays_inside" not in await world.run()


# --- Monitoring -------------------------------------------------------------------------


async def test_monitoring_without_an_end(world: World) -> None:
    await world.job(clauses=["Watches the price"])
    await world.deliver(
        "Every day it looks at the price and sends an e-mail to Ana, only when it changed.\n",
        kind=DeliverableKind.MONITORING,
        filename="watch.md",
    )
    check = (await world.run())["monitoring_is_set"]
    assert check.status == FAILED
    assert "when it ends" in check.summary


async def test_monitoring_as_the_scheduler_has_it(world: World) -> None:
    row = StandingWorkRow(
        title="Price", request="Watch the price", trigger={"kind": "cron", "cron": "0 8 * * *"},
        limits={}, notify=NotifyWhen.ON_CHANGE, recipients=[world.owner.id],
        ends_at=MOMENT + timedelta(days=30), created_at=MOMENT,
    )  # fmt: skip
    await world.add(row)
    await world.job(clauses=["Watches the price"], standing_id=row.id)
    await world.deliver(
        "The price is being watched.\n", kind=DeliverableKind.MONITORING, filename="watch.md"
    )
    check = (await world.run())["monitoring_is_set"]
    assert check.status == PASSED, check.summary
    assert "who is told: Owner" in check.proofs[0].content


async def test_the_last_run_of_monitoring_without_an_end_date(world: World) -> None:
    """The scheduler has switched it off by then, and nobody was named to be told."""
    row = StandingWorkRow(
        title="Price", request="Watch the price", trigger={"kind": "cron", "cron": "0 8 * * *"},
        limits={}, notify=NotifyWhen.ALWAYS, recipients=[], created_by_id=world.owner.id,
        created_at=MOMENT,
    )  # fmt: skip
    row.active = False
    await world.add(row)
    await world.job(clauses=["Gives the price"], standing_id=row.id)
    await world.deliver("It was 4 euros.\n", kind=DeliverableKind.MONITORING, filename="watch.md")
    check = (await world.run())["monitoring_is_set"]
    assert check.status == PASSED, check.summary
    [trigger, told, repeats, end] = check.proofs[0].content.splitlines()
    assert "the schedule “0 8 * * *” in the time zone UTC" in trigger
    assert told == "who is told: Owner"
    assert "one notice for each run" in repeats
    assert "when somebody stops it" in end

    await world.change(StandingWorkRow, row.id, active=True)
    assert await world.stale() == []


# --- Experiments ------------------------------------------------------------------------


async def test_an_experiment_must_tell_of_failures(world: World) -> None:
    await world.job(clauses=["Compares two methods"])
    await world.deliver(
        "We assumed fair coins. Conditions: 100 throws, seed 1. Compared with a baseline, the "
        "observed share was higher. One explanation is chance.\n",
        kind=DeliverableKind.EXPERIMENT,
    )
    check = (await world.run())["conditions_recorded"]
    assert check.status == FAILED
    assert check.summary == "The report does not record trials that failed."


# --- Analysis ---------------------------------------------------------------------------


async def _supply(world: World, name: str, data: bytes, letter: str = "A") -> FileRow:
    sha = await world.services.blobs.put(data)
    row = FileRow(
        name=name, media_type="text/csv", size_bytes=len(data), sha256=sha, uploaded_at=MOMENT
    )
    await world.add(row)
    await world.add(job_file(world.job_id, row.id, row.name, letter))
    return row


SALES = b"month,sales\nJan,10\nJan,10\nFeb,\nMar,30\n"


async def test_gaps_in_the_data_are_mentioned(world: World) -> None:
    await world.job(clauses=["Totals the sales"])
    await _supply(world, "sales.csv", SALES)
    await world.deliver("Sales grew over the period.\n", kind=DeliverableKind.ANALYSIS)
    check = (await world.run())["records_accounted_for"]
    assert check.status == FAILED
    assert "1 repeated row" in check.summary
    assert "1 empty cell" in check.summary
    await world.deliver(
        "Sales grew. One duplicate row and one missing month were left as they are.\n",
        kind=DeliverableKind.ANALYSIS,
    )
    assert (await world.run())["records_accounted_for"].status == PASSED


async def test_supplied_files_are_counted_by_code(world: World) -> None:
    await world.job(clauses=["Totals the sales"], rules_version=1)
    await _supply(world, "sales.csv", SALES)
    await _supply(world, "costs.csv", SALES, letter="B")
    await world.deliver("I read every file completely.\n")
    check = (await world.run())["supplied_files_read"]
    assert check.status == FAILED
    assert "0 of 2 files opened" in check.summary
    code = "import glob\nfor f in glob.glob('supplied/*.csv'): print(open(f).read())"
    await world.tool_call("run_code", {"code": code}, data={"exit_code": 1})
    check = (await world.run())["supplied_files_read"]
    assert check.status == FAILED, "a program that stopped on an error shows nothing"
    await world.tool_call("run_code", {"code": code}, data={"exit_code": 0})
    assert (await world.run())["supplied_files_read"].status == PASSED


# --- The job as a whole -----------------------------------------------------------------


async def test_a_figure_that_differs_between_files(world: World) -> None:
    await world.job(clauses=["Gives the budget"])
    report = await world.deliver("The budget is 512 euros in total.\n")
    letter = await world.deliver("The budget is 520 euros in total.\n", filename="letter.md")
    await world.fact("Budget", "512", [report, letter], unit="euros")
    check = (await world.run())["facts_agree"]
    assert check.status == FAILED
    assert check.summary == "Letter does not have “Budget” as 512 euros."


async def test_a_figure_that_only_stands_somewhere_else(world: World) -> None:
    await world.job(clauses=["Gives the budget"])
    letter = await world.deliver("The budget is 520 euros.\n\nEach bus costs 512 euros.\n")
    await world.fact("Budget", "512", [letter], unit="euros")
    check = (await world.run())["facts_agree"]
    assert check.status == FAILED
    assert check.summary == "Report gives “Budget” as 520 euros, not as 512 euros."


@pytest.mark.parametrize(
    ("limits", "words"),
    [
        ({"source_mode": "supplied_only"}, "only supplied documents"),
        ({"as_of": "2026-01-01T00:00:00Z"}, "after 1 January 2026"),
        ({"blocked_domains": ["example.com"]}, "blocked"),
        ({"allowed_domains": ["example.org"]}, "example.com"),
    ],
)
async def test_a_source_beyond_the_limits(world: World, limits: dict, words: str) -> None:
    await world.job(clauses=["Gives the price"], limits={"budget_usd": "5"} | limits)
    source = await world.source("The price is 140 euros.", published_at=MOMENT)
    await world.claim("It costs 140 euros.", source, "The price is 140 euros")
    await world.deliver("The price was looked up for you.\n")
    check = (await world.run())["sources_allowed"]
    assert check.status == FAILED
    assert words in check.summary


async def test_limits_that_change_later_count_too(world: World) -> None:
    await world.job(clauses=["Gives the price"])
    source = await world.source("The price is 140 euros.")
    await world.claim("It costs 140 euros.", source, "The price is 140 euros")
    await world.deliver("The price was looked up for you.\n")
    assert (await world.run())["sources_allowed"].status == PASSED
    await world.change(JobRow, world.job_id, limits={"source_mode": "supplied_only"})
    assert (await world.run())["sources_allowed"].status == FAILED


async def test_answers_of_a_connected_system_are_not_supplied_documents(world: World) -> None:
    await world.job(clauses=["Gives the price"])
    source = await world.source("The price is 140 euros.", kind=SourceKind.TOOL, url=None)
    await world.claim("It costs 140 euros.", source, "The price is 140 euros")
    await world.deliver("The price was looked up for you.\n")
    assert (await world.run())["sources_allowed"].status == PASSED
    await world.change(JobRow, world.job_id, limits={"source_mode": "supplied_only"})
    check = (await world.run())["sources_allowed"]
    assert check.status == FAILED
    assert "a connected system" in check.summary


async def test_an_uncited_fact(world: World, reviewer: ScriptedReviewer) -> None:
    fact = "Portugal had 10.6 million inhabitants in 2023."
    await world.job(clauses=["Describes the market"])
    await world.deliver(f"{fact}\n")
    reviewer.clause = lambda clause, content: (
        {"seen": "A population figure.", "quote": fact, "verdict": "not_met", "missing": "Cite it."}
        if clause.startswith("Every listed sentence can stand without a source")
        else {"seen": "Yes.", "quote": fact, "verdict": "met", "missing": ""}
    )
    check = (await world.run())["facts_are_cited"]
    assert check.status == FAILED
    assert fact in check.proofs[-1].content
    # What they asked for was not looked up by code, so it is not shown as a fact.
    [asked] = [each for each in reviewer.shown if "Every listed sentence can stand" in each]
    before = asked.partition("Compare the two suppliers.")[0]
    assert before.endswith("to see what they said themselves: ")


async def test_a_calculation_needs_its_working(world: World) -> None:
    await world.job(clauses=["Gives the total"])
    source = await world.source("The price is 140 euros per unit.")
    first = await world.claim("A unit costs 140 euros.", source, "The price is 140 euros per unit")
    await world.services.evidences.claim(
        world.job_id,
        "Three units cost 420 euros.",
        ClaimKind.CALCULATION,
        working="3 × 140 = 420",
        inputs=[first.number],
    )
    await world.deliver("Three units cost 420 euros.[^c2]\n")
    checks = await world.run()
    assert checks["figures_match_sources"].status == PASSED, checks["figures_match_sources"].summary
    assert checks["citations_located"].status == PASSED


async def test_an_unsupported_statement_is_named_as_a_person_knows_it(
    world: World, reviewer: ScriptedReviewer
) -> None:
    await world.job(clauses=["Gives the price"])
    source = await world.source("The price is on request.")
    await world.claim("A unit costs 140 euros.", source, "The price is on request")
    await world.deliver("A unit costs 140 euros.[^c1]\n")
    reviewer.support = lambda _: {
        "verdict": "insufficient", "missing": "what a unit costs.", "narrower": "",
    }  # fmt: skip
    check = (await world.run())["citations_support"]
    assert check.status == FAILED
    assert check.summary == (
        "1 claim of 1 not supported. First: Statement 1, “A unit costs 140 euros.”: the passage is "
        "about something else. What a unit costs."
    )


async def test_what_a_repair_cut_is_told_in_the_words_a_reader_saw(world: World) -> None:
    await world.job(clauses=["Gives the price"])
    source = await world.source("The price is 140 euros per unit.")
    await world.claim("A unit costs 140 euros.", source, "The price is 140 euros per unit")
    first = "A unit costs **140 euros**.[^c1]\n\nWe also like it a lot.\n\n[TODO: compare it]\n"
    await world.deliver(first)
    await world.run()
    await world.deliver("One of them costs 140 euros.[^c1]\n")
    check = (await world.run())["cut_in_repair"]
    assert "**" not in check.proofs[0].content
    assert check.summary == (
        "Since version 1, which failed a check, 2 passages were cut or rewritten. The first of "
        "them: “A unit costs 140 euros.”"
    )


async def test_a_placeholder_that_was_filled_in_is_no_loss(world: World) -> None:
    await world.job(clauses=["Gives the price"])
    note = "TODO: say where the extra cost comes from.\n\n[Insert the name of the supplier]\n"
    await world.deliver(f"One of them costs 140 euros.\n\n{note}")
    await world.run()
    await world.deliver("One of them costs 140 euros.\n\nThe cost comes from the depot.\n")
    check = (await world.run())["cut_in_repair"]
    assert (check.status, check.proofs) == (PASSED, [])
    assert not any("TODO" in each for each in (await world.gate.preview(world.job_id)).disclosures)


PLACEHOLDERS = (
    "**TODO** say where the extra cost comes from",
    "- [ ] FIXME: compare the two offers here, please.",
    "<!-- TODO: say where the extra cost comes from -->",
    "Supplier: [insert the name of the supplier here]",
    "{{name of the supplier of the hall}}",
    "Lorem ipsum dolor sit amet, consectetur adipiscing elit. Sed do eiusmod tempor incididunt.",
    "The hall belongs to [insert name] since May of last year.",  # filled in
)
STATEMENTS = (
    "The rent is TBD, and the deposit of 500 euros is due in May.",
    "[TODO: check it] The deposit of the hall is due in May.",
    "The hall was let to [insert name] until March of this year.",
    "TODO: check it. The deposit of the hall is due in May.",
)


async def test_only_what_said_something_is_told_as_a_loss(world: World) -> None:
    await world.job(clauses=["Gives the price"])
    kept = "One of them costs 140 euros."
    await world.deliver("\n\n".join([kept, *PLACEHOLDERS, *STATEMENTS]))
    await world.run()
    await world.deliver(f"{kept}\n\nThe hall belongs to Kranz since May of last year.\n")
    [proof] = (await world.run())["cut_in_repair"].proofs
    assert len(proof.content.splitlines()) == len(STATEMENTS), proof.content


async def test_a_statement_after_a_note_or_in_a_form_is_still_told(world: World) -> None:
    await world.job("Write a form for the lease.", clauses=["Gives the price"])
    said = (
        "TODO: check this. The rent of the hall is due in May.\n\n[Insert the name of the tenant]\n"
    )
    await world.deliver(said)
    await world.run()
    await world.deliver("One of them costs 140 euros.\n")
    assert "2 passages were" in (await world.run())["cut_in_repair"].summary


async def test_a_row_that_a_repair_cut_is_told_without_the_marks_of_a_table(world: World) -> None:
    await world.job(clauses=["Gives the grant"])
    table = "| | First | Second |\n|---|---|---|\n| Grant | none | 8,380 euros |\n"
    await world.deliver(f"{table}\n[TODO: compare the two offers here]\n")
    await world.run()
    await world.deliver("We found that nobody pays a grant for this.\n")
    check = (await world.run())["cut_in_repair"]
    assert "“Grant; none; 8,380 euros”" in check.proofs[0].content


async def test_a_row_in_which_only_a_number_changed_is_told(world: World) -> None:
    await world.job(clauses=["Gives the grant"])
    source = await world.source("The price is 140 euros per unit.")
    for text in ("A unit costs 140 euros.", "One costs 140 euros."):
        await world.claim(text, source, "The price is 140 euros per unit")
    table = "| | First | Second |\n|---|---|---|\n| Grant for the hall | none | {} euros |\n"
    same = "\nWe liked the blue hall best of all.[^c{}]\n"
    await world.deliver(table.format("8,380") + same.format(1) + "\n[TODO]\n")
    await world.run()
    await world.deliver(table.format("9,380") + same.format(2))
    check = (await world.run())["cut_in_repair"]
    assert "“Grant for the hall; none; 8,380 euros”" in check.summary
    assert "blue hall" not in check.proofs[0].content, "it only has another marker"


async def test_a_repair_of_one_cell_or_item_did_not_cut_the_others(world: World) -> None:
    await world.job(clauses=["Gives the costs"])
    kind = DeliverableKind.SPREADSHEET
    cells = {"A1": "[TODO] price of the electricity in both years", "A2": "The rent of the hall"}
    await world.deliver(workbook(cells), filename="costs.xlsx", kind=kind)
    items = "- We like the blue hall best of all.\n- Nobody asked the owner about it.\n[TODO]\n"
    await world.deliver(items)
    await world.run()
    await world.deliver(workbook({**cells, "A1": "Electricity"}), filename="costs.xlsx", kind=kind)
    await world.deliver("- We like the blue hall best of all.\n")
    checks = await world.checks.run(world.job_id)
    [workbook_said, list_said] = sorted(
        check.summary for check in checks if check.name == "What repairs removed"
    )
    assert "1 passage was" in workbook_said
    assert "The rent of the hall" not in workbook_said
    assert list_said.endswith("them: “Nobody asked the owner about it. [TODO]”")


async def test_a_figure_that_a_program_worked_out_over_a_file(
    world: World, reviewer: ScriptedReviewer
) -> None:
    await world.job(clauses=["Gives the largest amount"])
    await world.services.evidences.claim(
        world.job_id,
        "The largest amount is 7,498.50.",
        ClaimKind.CALCULATION,
        working="SELECT max(amount) FROM orders = 7498.5",
        guesses=["A"],
    )
    await world.deliver("The largest amount is 7,498.50.[^c1]\n")
    checks = await world.run()
    assert checks["citations_located"].status == PASSED, checks["citations_located"].summary
    assert checks["figures_match_sources"].status == PASSED


async def test_wording_that_a_person_settled(world: World) -> None:
    await world.job(clauses=["Compares the offers"])
    report = await world.deliver("We like the first supplier. It is cheap.\n")
    edit = VersionCreate(text="We prefer the first supplier. It is cheap.\n", base_version=1)
    await world.services.deliverables.edit(world.job_id, report, edit, world.owner)
    check = (await world.run())["locked_wording"]
    assert check.status == PASSED, check.summary
    lost = LockedPassageRow(
        deliverable_id=report,
        text="Pay within 30 days.",
        removed=False,
        reason="",
        by="Owner",
        created_at=MOMENT,
    )
    await world.add(lost)
    assert ("locked_wording", CheckStatus.STALE) in [
        (key, each.status) for key, each in await world.stale()
    ]
    check = (await world.run())["locked_wording"]
    assert check.status == FAILED
    assert "Pay within 30 days." in check.summary


async def test_a_quotation_that_the_source_does_not_contain(world: World) -> None:
    await world.job(clauses=["Quotes the offer"])
    offer = await world.source("The price is 140 euros per unit, delivered in the month of May.")
    await world.claim("The first supplier delivers in May.", offer, "delivered in the month of May")
    text = "The offer says “140 euros per unit, delivered in the month of {}”.[^c1]\n"
    await world.deliver(text.format("June"))
    check = (await world.run())["quotations_exact"]
    assert check.status == FAILED
    assert "June" in check.summary
    await world.deliver(text.format("May"))
    assert (await world.run())["quotations_exact"].status == PASSED


async def test_a_disagreement_that_the_text_hides(world: World) -> None:
    await world.job(clauses=["Gives the price"])
    offer = await world.source("The price is 140 euros per unit.")
    claim = await world.claim("The price is 140 euros.", offer, "The price is 140 euros per unit")
    conflict = ConflictRow(
        job_id=world.job_id,
        summary="Sources give the price as 140 or as 150 euros",
        claim_ids=[claim.id],
        positions=[
            {"value": "140 euros", "source_id": offer.id, "note": ""},
            {"value": "150 euros", "source_id": offer.id, "note": ""},
        ],
        created_at=MOMENT,
    )
    await world.add(conflict)
    await world.deliver("The price is 140 euros.[^c1]\n")
    check = (await world.run())["conflicts_disclosed"]
    assert check.status == FAILED
    assert "140 or as 150" in check.summary
    await world.deliver("The price is 140 euros.[^c1] An older list says 150 euros.\n")
    assert (await world.run())["conflicts_disclosed"].status == PASSED


async def test_what_the_outcome_admits(world: World) -> None:
    as_of = {"budget_usd": "5", "as_of": "2026-01-01T00:00:00Z"}
    await world.job(clauses=["Gives the price"], limits=as_of)
    await world.deliver("The price is not known.\n")
    await world.tool_call("search_web", {"query": "price"}, data={"dropped": 3})
    await world.add(point(world.job_id, MOMENT, text="Which currency?", assumption="Euros."))
    outcome = await world.decide()
    told = " ".join(outcome.disclosures)
    assert "3 search results published after 1 January 2026 were left out." in told
    assert [each.text for each in outcome.guesses] == ["Euros."]
    assert "Euros" not in told, "it is said once"
    assert "Not every" not in told


async def test_open_points_named_at_hand_in_are_passed_on_as_the_agents_words(world: World) -> None:
    await world.job(clauses=["Gives the price"])
    await world.deliver("The price is not known.\n")
    before = await world.decide()
    assert before.said == ""
    report = "The price is missing; a quote from the maker would settle it."
    await world.tool_call("submit", {"report": report}, {"report": report})
    after = await world.decide()
    assert after.said == report
    assert not any(report in each for each in after.disclosures)
    assert after.status == before.status  # what an agent says decides nothing
    # Handing in again after a repair without a word does not settle what was open.
    await world.tool_call("submit", {}, {"report": ""})
    assert (await world.decide()).said == report


async def test_open_points_of_an_earlier_round_are_not_told_again(world: World) -> None:
    await world.job(clauses=["Gives the price"])
    await world.deliver("The price is not known.\n")
    report = {"report": "The price is missing."}
    await world.tool_call("submit", report, report, finished_at=MOMENT)
    assert (await world.decide()).said == "The price is missing."
    await world.change(JobRow, world.job_id, round=2)
    assert (await world.decide()).said == ""


async def test_a_search_that_failed_is_not_one_that_found_nothing(world: World) -> None:
    await world.job(clauses=["Gives the price"])
    await world.deliver("No price was found anywhere.\n")
    failed, done = ToolCallState.FAILED, ToolCallState.DONE
    await world.tool_call("search_web", {"query": "price list 2026"}, {"status": "failed"}, failed)
    await world.tool_call("search_web", {"query": "tariff"}, {"status": "failed"}, failed)
    await world.tool_call("search_web", {"query": "tariff"}, {"status": "empty"}, done)
    await world.tool_call("open_page", {"url": "https://example.com/prices"}, state=failed)
    await world.tool_call("open_page", {"url": "https://example.com/list"}, state=failed)
    await world.tool_call("open_page", {"url": "https://example.com/list"}, state=done)

    told = (await world.decide()).disclosures

    searches = next(each for each in told if each.startswith("Not every search"))
    assert "1 failed (“price list 2026”)" in searches
    assert "may only mean that nobody could look" in searches
    pages = next(each for each in told if each.startswith("Not every page"))
    assert "1 stayed closed (“https://example.com/prices”)" in pages


async def test_a_search_for_objections_that_the_budget_stopped(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    await world.job(clauses=["Gives the price"])
    offer = await world.source("The price is 140 euros per unit.")
    await world.claim("The price is 140 euros.", offer, "The price is 140 euros per unit")
    await world.source("An older list gives the price as 150 euros per unit.", "Older list")
    await world.deliver("The price is 140 euros.[^c1]\n")

    async def out_of_money(*_: object) -> None:
        raise LimitReached("The budget of this job is used up.")

    with monkeypatch.context() as patched:
        patched.setattr(Sceptic, "_ask", out_of_money)
        checks = await world.run()
        outcome = await world.gate.preview(world.job_id)
    for key in ("citations_support", "conflicts_disclosed"):
        assert checks[key].status == COULD_NOT_RUN, key
        assert "The budget of this job is used up." in checks[key].summary
    assert outcome.status != JobStatus.COMPLETE

    checks = await world.run()  # with money again, the search is made after all
    assert checks["citations_support"].status == PASSED
    assert checks["conflicts_disclosed"].status == PASSED


async def test_results_of_checks_name_the_file_when_there_are_several(
    world: World, reviewer: ScriptedReviewer
) -> None:
    await world.job(clauses=["Gives the price"])
    await world.deliver("The price is not known, and nobody we asked would name one.\n")
    await world.run()
    assert not any("report.md): " in each for each in reviewer.shown)
    await world.deliver("Nothing is open.\n", filename="notes.md")
    await world.run()
    facts = next(each for each in reversed(reviewer.shown) if "Requirement: Gives" in each)
    assert "The file opens (report.md): " in facts
    assert "The file opens (notes.md): " in facts


async def test_a_reviewer_is_told_how_long_the_text_is(
    world: World, reviewer: ScriptedReviewer
) -> None:
    """No model can count, and "at most ten words" is a requirement like any other."""
    await world.job(clauses=["Has at most ten words"])
    offer = await world.source("The price is 140 euros per unit.")
    await world.claim("The price is 140 euros.", offer, "The price is 140 euros per unit")
    await world.deliver(
        "# Price\n\nThe price is 140 euros.[^c1] See the [offer](https://example.com/offer).\n"
    )
    await world.run()
    facts = next(each for each in reversed(reviewer.shown) if "Requirement: Has" in each)
    assert "- Length of report.md: 9 words, 36 characters without spaces." in facts


async def test_a_reviewer_that_quotes_our_own_heading_is_told_what_is_wrong(
    world: World, reviewer: ScriptedReviewer
) -> None:
    """The line that names a file looks like content to a model, and is a natural thing to quote."""
    await world.job(clauses=["Has a file of notes"])
    await world.deliver("The price is not known, and nobody we asked would name one.\n")
    await world.deliver("Nobody has answered our letter so far.\n", filename="notes.md")

    def judge(clause: str, content: str) -> dict[str, object]:
        told = "Lines that start with ===" in reviewer.shown[-1]
        heading = next((each for each in content.splitlines() if each.startswith("===")), "")
        quote = "Nobody has answered our letter so far." if told or not heading else heading
        return {"seen": "The notes.", "quote": quote, "verdict": "met", "missing": ""}

    reviewer.clause = judge
    check = (await world.run())["requirement_met"]
    assert check.status == PASSED, check.summary
    assert "Nobody has answered" in check.proofs[0].content


@pytest.mark.parametrize(
    ("last_pages", "expected"),
    [
        (("The answer.\nNotes and sources\n1 Offer", "2 Letter"), 2),
        (("The answer.", "Notes and sources\n1 Offer"), 2),
        (("The answer.", "It ends here."), 3),
    ],
)
def test_pages_with_nothing_but_source_notes_are_told_apart(
    last_pages: tuple[str, str], expected: int
) -> None:
    """Whoever asks for two pages does not count the list of sources behind them."""
    texts = ["We advise to rent.", *last_pages]
    pages = [f"Briefing Page {number} of 3\n{text}" for number, text in enumerate(texts, 1)]
    assert pages_of_text(pdf(*pages)) == expected
    assert pages_of_text(pdf("Page 1 of 1\nNotes and sources\n1 Offer")) == 1


async def test_a_wrong_figure_is_told_without_the_notation_of_markers(world: World) -> None:
    await world.job(clauses=["Gives the price"])
    source = await world.source("Der Zuschuss beträgt 45 € je Kind.")
    await world.claim("Der Zuschuss beträgt 45 €.", source, "Der Zuschuss beträgt 45 € je Kind")
    await world.deliver("Die Fahrt kostet 367 €.[^c1]\n")
    check = (await world.run())["figures_match_sources"]
    assert check.status == FAILED
    assert check.summary.startswith("“Die Fahrt kostet 367 €.”, cited as statement 1: Number")
