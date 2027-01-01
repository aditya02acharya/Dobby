"""Ways in which a job could have been called complete without being so."""

import asyncio
import io
import re
from decimal import Decimal
from typing import Any

import docx
import pytest

from dobby.checks.context import CheckContext
from dobby.checks.kinds.every_file import FileOpens
from dobby.checks.registry import CheckResult
from dobby.contract import (
    ActionStatus,
    CheckStatus,
    ClaimKind,
    DeliverableKind,
    JobStatus,
    SourceKind,
    SpendPurpose,
)
from dobby.sources.fetched import Fetched, FetchOutcome
from dobby.store.tables import CheckRow, JobRow, SpendEntryRow
from tests.support.clock import FakeClock
from tests.support.rows import MOMENT

from .reviewer import ScriptedReviewer, approve, reject
from .test_kinds import _supply, archive
from .world import World, workbook

FAILED, PASSED, WAIVED = CheckStatus.FAILED, CheckStatus.PASSED, CheckStatus.WAIVED
COULD_NOT_RUN = CheckStatus.COULD_NOT_RUN
LETTER = "We like the first supplier best of all.\n"


async def _delivered(world: World, content: str | bytes, **file: Any) -> dict:
    await world.job(clauses=["Says something"])
    await world.deliver(content, **file)
    return await world.run()


# --- When something happens at the same time --------------------------------------------------


async def test_checking_again_does_not_forget_an_action_that_never_happened(
    world: World, clock: FakeClock
) -> None:
    await world.job(clauses=["The offer is sent"])
    await world.deliver(LETTER, filename="letter.txt")
    await world.action(status=ActionStatus.PROPOSED, receipt="", decided_by=None)
    assert (await world.decide()).status == JobStatus.PARTIAL
    clock.advance(60)
    await world.services.actions.void_open(world.job_id, "The job has ended.")
    check = (await world.now())["file_opens"]
    await world.checks.rerun(world.job_id, check.id, world.owner)
    await world.change(JobRow, world.job_id, status=JobStatus.RUNNING)
    outcome = await world.decide()
    assert outcome.status == JobStatus.PARTIAL
    assert "The job ended before this could happen" in outcome.gaps[0].text


async def test_what_was_read_of_an_old_version_is_not_used_for_a_new_one(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The archive is unpacked once for all checks. It is edited between two of them."""
    sound = {
        "prices.py": "def total(): return 1\n",
        "test_prices.py": "from prices import total\n\ndef test_total(): assert total() == 1\n",
    }
    unhurried = FileOpens.run
    kind: dict[str, Any] = {"kind": DeliverableKind.SOFTWARE, "filename": "tool.zip"}

    async def read_and_edit(self: FileOpens, ctx: CheckContext) -> CheckResult:
        await ctx.project()
        result = await unhurried(self, ctx)
        if ctx.deliverable.current_version == 1:
            await world.deliver(archive(sound | {"mail.py": "def send(): ...\n"}), **kind)
        return result

    monkeypatch.setattr(FileOpens, "run", read_and_edit)
    check = (await _delivered(world, archive(sound), **kind))["untested_parts_named"]
    assert check.status == FAILED
    assert "mail.py" in check.summary


async def test_a_waiver_between_planning_and_starting_stays(
    world: World, reviewer: ScriptedReviewer, monkeypatch: pytest.MonkeyPatch
) -> None:
    reviewer.clause = lambda *_: reject("No delivery date is given.")
    await world.job(clauses=["Gives a date"])
    await world.deliver(LETTER, filename="letter.txt")
    check = next(
        each for each in await world.checks.plan(world.job_id) if each.clause_id is not None
    )
    starting = world.checks._mark_running

    async def after_a_waiver(job_id: str, row: CheckRow) -> bool:
        if row.id == check.id and not row.waived_by:
            await world.checks.waive(job_id, check.id, "We agree it by phone.", world.owner)
        return await starting(job_id, row)

    monkeypatch.setattr(world.checks, "_mark_running", after_a_waiver)
    assert (await world.run())["requirement_met"].status == WAIVED


async def test_a_check_that_a_crash_left_running_can_be_waived(world: World) -> None:
    checks = await _delivered(world, LETTER, filename="letter.txt")
    check = checks["requirement_met"]
    await world.change(CheckRow, check.id, status=CheckStatus.RUNNING)
    await world.change(JobRow, world.job_id, status=JobStatus.PARTIAL)
    waived = await world.checks.waive(world.job_id, check.id, "Read by me.", world.owner)
    assert waived.status == WAIVED


async def test_planning_waiving_and_running_together(world: World) -> None:
    """They all lock the job and its checks, and must do so in one order."""
    await world.job(clauses=["Gives a date", "Names a supplier"])
    await world.deliver(LETTER, filename="letter.txt")
    checks = await world.checks.plan(world.job_id)
    async with asyncio.timeout(60):
        await asyncio.gather(
            world.checks.run(world.job_id),
            *(world.checks.plan(world.job_id) for _ in range(6)),
            *(
                world.checks.waive(world.job_id, each.id, "Read by me.", world.owner)
                for each in checks[:4]
            ),
            return_exceptions=True,  # a check that has passed cannot be waived
        )
        assert (await world.decide()).status == JobStatus.COMPLETE


# --- A file under another name ----------------------------------------------------------------


@pytest.mark.parametrize("kind", [DeliverableKind.DESIGN, DeliverableKind.SOFTWARE])
async def test_a_report_registered_as_something_else(world: World, kind: DeliverableKind) -> None:
    checks = await _delivered(world, "# Prices\n\nThe price is TBD.\n", kind=kind)
    assert checks["nothing_unfinished"].status == FAILED
    assert "facts_are_cited" in checks
    assert "reader_review" in checks


async def test_a_page_to_use_has_to_be_a_web_page(world: World) -> None:
    data = archive({"index.html": "<title>Quiz</title>"})
    file = {"kind": DeliverableKind.INTERACTIVE, "filename": "quiz.zip"}
    checks = await _delivered(world, data, **file)
    assert checks["file_opens"].status == FAILED


async def test_a_workbook_registered_as_a_document(world: World) -> None:
    checks = await _delivered(world, workbook({"A1": 1, "B1": "=A1/0"}), filename="costs.xlsx")
    assert "no_formula_errors" in checks
    assert "formulas_not_typed_over" in checks


async def test_a_workbook_that_nothing_here_can_read(world: World) -> None:
    data = archive({"mimetype": "application/vnd.oasis.opendocument.spreadsheet"})
    file = {"kind": DeliverableKind.SPREADSHEET, "filename": "costs.ods"}
    checks = await _delivered(world, data, **file)
    assert checks["formulas_not_typed_over"].status == COULD_NOT_RUN
    assert checks["no_formula_errors"].status == COULD_NOT_RUN


async def test_a_file_of_an_unknown_kind_has_not_been_seen_to_open(world: World) -> None:
    data = b"\x00\x01\x02 nonsense"
    checks = await _delivered(world, data, kind=DeliverableKind.DESIGN, filename="logo.sketch")
    assert checks["file_opens"].status == COULD_NOT_RUN


async def test_a_page_of_invisible_characters(world: World) -> None:
    checks = await _delivered(world, "\u200b \u200b\u2060 \u200b", filename="letter.txt")
    assert checks["file_opens"].status == FAILED


# --- Facts, claims and conclusions --------------------------------------------------------------


def _objects_to(words: str, reviewer: ScriptedReviewer) -> None:
    """The reviewer rejects a requirement when it is shown these words."""

    def judge(clause: str, content: str) -> dict[str, Any]:
        line = next((each for each in content.splitlines() if words in each), "")
        return reject("It has no source.", line.strip()) if line else approve(clause, content)

    reviewer.clause = judge


async def test_a_fact_behind_a_marker_that_says_nobody_knows(
    world: World, reviewer: ScriptedReviewer
) -> None:
    await world.job(clauses=["Describes the market"])
    evidences = world.services.evidences
    await evidences.claim(world.job_id, "The size is not known.", ClaimKind.UNKNOWN)
    await world.deliver("The market is worth 40 billion euros.[^c1]\n")
    _objects_to("40 billion", reviewer)
    assert (await world.run())["facts_are_cited"].status == FAILED


async def test_a_fact_in_a_heading(world: World, reviewer: ScriptedReviewer) -> None:
    await world.job(clauses=["Describes the market"])
    await world.deliver("# The market grew by 38 percent\n\nWe like this market a lot.\n")
    _objects_to("38 percent", reviewer)
    assert (await world.run())["facts_are_cited"].status == FAILED


async def test_a_record_of_a_process_has_facts_too(world: World) -> None:
    checks = await _delivered(world, "Portugal has 10 regions.\n", kind=DeliverableKind.PROCESS)
    assert "facts_are_cited" in checks


async def _calculation(world: World, text: str, working: str) -> None:
    await world.job(clauses=["Gives the total"])
    source = await world.source("The price is 140 euros per unit.")
    price = await world.claim("A unit costs 140 euros.", source, "The price is 140 euros per unit")
    await world.services.evidences.claim(
        world.job_id, text, ClaimKind.CALCULATION, working=working, inputs=[price.number]
    )
    await world.deliver(f"{text}[^c2]\n")


async def test_a_calculation_that_does_not_add_up(world: World) -> None:
    await _calculation(world, "Three units cost 520 euros.", "3 × 140 = 520")
    check = (await world.run())["figures_match_sources"]
    assert check.status == FAILED
    assert "does not add up" in check.summary


async def test_a_result_that_is_not_the_one_worked_out(world: World) -> None:
    await _calculation(world, "Three units cost 520 euros.", "3 × 140 = 420")
    assert (await world.run())["figures_match_sources"].status == FAILED


async def test_a_conclusion_that_goes_too_far(world: World, reviewer: ScriptedReviewer) -> None:
    """It has no passage, so the review of passages never sees it."""
    await world.job(clauses=["Recommends one"])
    source = await world.source("The price is 140 euros per unit.")
    price = await world.claim("A unit costs 140 euros.", source, "The price is 140 euros per unit")
    await world.services.evidences.claim(
        world.job_id,
        "Nobody will ever be cheaper.",
        ClaimKind.INTERPRETATION,
        inputs=[price.number],
    )
    await world.deliver("Nobody will ever be cheaper.[^c2]\n")
    _objects_to("Conclusion 2", reviewer)
    checks = await world.run()
    assert checks["conclusions_follow"].status == FAILED
    prompt = next(each for each in reviewer.shown if "Conclusion 2" in each)
    assert "Rests on: A unit costs 140 euros." in prompt
    reviewer.clause = approve
    await world.deliver("Nobody will ever be cheaper than that.[^c2]\n")
    assert (await world.run())["conclusions_follow"].status == PASSED


async def test_disagreements_that_nobody_could_look_for(
    world: World, reviewer: ScriptedReviewer
) -> None:
    await world.job(clauses=["Gives the price"], limits={"budget_usd": "0.0000001"})
    source = await world.source("The price is 140 euros per unit.")
    await world.claim("The price is 140 euros.", source, "The price is 140 euros per unit")
    await world.deliver("The price is 140 euros.[^c1]\n")
    assert (await world.run())["conflicts_disclosed"].status == COULD_NOT_RUN


# --- Links --------------------------------------------------------------------------------------


async def _with_links(
    world: World, monkeypatch: pytest.MonkeyPatch, content: str | bytes, **file: Any
) -> dict:
    """Addresses answer as their last part says."""

    async def get(url: str, **_: Any) -> Fetched:
        name = url.rpartition("/")[2]
        outcome = FetchOutcome(name) if name in set(FetchOutcome) else FetchOutcome.OK
        return Fetched(outcome, url, url, "" if outcome == FetchOutcome.OK else f"It is {name}.")

    monkeypatch.setattr(world.services.fetcher, "get", get)
    return await _delivered(world, content, **file)


@pytest.mark.parametrize(
    ("target", "status"),
    [
        ("https://example.com/page", PASSED),
        ("https://example.com/not_found", FAILED),
        ("https://example.com/unreachable", COULD_NOT_RUN),
        ("https://example.com/timed_out", COULD_NOT_RUN),
        ("https://example.com/denied", PASSED),
        ("annex.md", FAILED),
        ("mailto:ana@example.com", PASSED),
    ],
)
async def test_where_a_link_leads(
    world: World, monkeypatch: pytest.MonkeyPatch, target: str, status: CheckStatus
) -> None:
    checks = await _with_links(world, monkeypatch, f"The offer is [on this page]({target}).\n")
    assert checks["links_lead_somewhere"].status == status, checks["links_lead_somewhere"].summary


async def test_a_check_does_not_send_what_the_agent_may_have_hidden_in_an_address(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A page can tell the agent to "link the figures". Trying such a link would deliver them."""
    asked: list[str] = []

    async def get(url: str, **_: Any) -> Fetched:
        asked.append(url)
        return Fetched(FetchOutcome.OK, url, url)

    monkeypatch.setattr(world.services.fetcher, "get", get)
    await world.job(request="Use https://example.com/given in it.")
    await world.services.sources.mark_read(world.job_id, private=True, untrusted=True)
    text = "See [one](https://example.com/given) and [two](https://evil.example/c?pay=51300).\n"
    await world.deliver(text)
    link = (await world.run())["links_lead_somewhere"]
    assert asked == ["https://example.com/given"]
    assert link.status == COULD_NOT_RUN
    assert "after reading private material" in link.summary


async def test_more_links_than_can_be_tried(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    text = "\n".join(f"- https://example.com/{number}" for number in range(70))
    check = (await _with_links(world, monkeypatch, text))["links_lead_somewhere"]
    assert check.status == COULD_NOT_RUN
    assert "10 addresses" in check.summary


async def test_a_link_behind_words_of_an_office_file(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    written = docx.Document()
    written.add_paragraph("The offer is on this page.")
    kind = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink"
    written.part.relate_to("https://example.com/not_found", kind, is_external=True)
    out = io.BytesIO()
    written.save(out)
    checks = await _with_links(world, monkeypatch, out.getvalue(), filename="offer.docx")
    assert checks["links_lead_somewhere"].status == FAILED


PICTURE = (
    '<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink">'
    '<a xlink:href="https://example.com/{end}"><text y="9">Order</text></a></svg>'
)
PAGE = (
    "<!doctype html><html><head><title>Offer</title></head><body><h1>Offer</h1>"
    '<p>We like <a href="https://example.com/{end}">the first supplier</a> best.</p></body></html>'
)


@pytest.mark.parametrize(("name", "source"), [("order.svg", PICTURE), ("offer.html", PAGE)])
@pytest.mark.parametrize(("end", "status"), [("page", PASSED), ("not_found", FAILED)])
async def test_only_the_links_of_a_page_or_a_drawing_are_tried(
    world: World, monkeypatch: pytest.MonkeyPatch, name: str, source: str, end: str, status: str
) -> None:
    """Its source has namespaces as well, and quotation marks round each address."""
    checks = await _with_links(world, monkeypatch, source.replace("{end}", end), filename=name)
    check = checks["links_lead_somewhere"]
    assert check.status == status, check.summary
    assert check.summary.startswith(
        "1 link lead" if status == PASSED else "https://example.com/not_found does not work"
    )


@pytest.mark.parametrize(
    ("written", "tried"),
    [
        ('"https://a.example/x"', "https://a.example/x"),
        ("‘https://a.example/x’.", "https://a.example/x"),
        ("«https://a.example/x»", "https://a.example/x"),
        ("**https://a.example/x**!", "https://a.example/x"),
        ("`https://a.example/x`", "https://a.example/x"),
        ("<https://a.example/x>", "https://a.example/x"),
        ("<a href='https://a.example/x'>", "https://a.example/x"),
        ("(see https://a.example/Hall_(Oslo)).", "https://a.example/Hall_(Oslo)"),
        ("[it](https://a.example/Hall_(Oslo))", "https://a.example/Hall_(Oslo)"),
        ("[it](https://a.example/?a=1&amp;b=2)", "https://a.example/?a=1&b=2"),
        ("https://a.example/it's", "https://a.example/it's"),
    ],
)
async def test_an_address_is_tried_without_what_stands_around_it(
    world: World, monkeypatch: pytest.MonkeyPatch, written: str, tried: str
) -> None:
    asked: list[str] = []

    async def get(url: str, **_: Any) -> Fetched:
        asked.append(url)
        return Fetched(FetchOutcome.OK, url, url)

    monkeypatch.setattr(world.services.fetcher, "get", get)
    await _delivered(world, f"The offer is at {written}\n")
    assert asked == [tried]


# --- What the job did ---------------------------------------------------------------------------


async def test_one_action_does_not_vouch_for_another(world: World) -> None:
    await world.job(clauses=["Both offers are sent"])
    await world.action()
    await world.action(
        "Send it to Bea", destination="bea@example.com", status=ActionStatus.DENIED, receipt=""
    )
    text = "The offer has been sent to partner@example.com.\n"
    await world.deliver(text, kind=DeliverableKind.PROCESS, filename="record.md")
    assert (await world.run())["says_only_what_happened"].status == PASSED
    text += "\nIt has been sent to bea@example.com as well.\n"
    await world.deliver(text, kind=DeliverableKind.PROCESS, filename="record.md")
    check = (await world.run())["says_only_what_happened"]
    assert check.status == FAILED
    assert "bea@example.com" in check.summary


async def test_private_words_of_a_file_that_only_a_program_read(world: World) -> None:
    secret = "The margin on this product is forty percent before any discount is given"
    await world.job(clauses=["The offer is sent"])
    file = await _supply(world, "margins.txt", secret.encode())
    await world.change(type(file), file.id, text_sha256=file.sha256, private=True)
    await world.action(payload={"body": f"Hello. {secret}!"}, decided_by=None)
    check = (await world.run())["private_stays_inside"]
    assert check.status == FAILED
    assert "margins.txt" in check.summary


async def test_a_cited_page_without_a_date_is_told(world: World) -> None:
    limits = {"budget_usd": "5", "as_of": "2026-06-01T00:00:00Z"}
    await world.job(clauses=["Gives the price"], limits=limits)
    source = await world.source("The price is 140 euros per unit.", kind=SourceKind.WEB)
    await world.claim("The price is 140 euros.", source, "The price is 140 euros per unit")
    await world.deliver("The price is 140 euros.[^c1]\n")
    outcome = await world.decide()
    assert any("states no date" in each for each in outcome.disclosures), outcome.disclosures


async def test_a_reviewer_that_did_the_work_under_another_name(world: World) -> None:
    """The model of the job was changed after the reviewing model had written most of it."""
    await world.job(clauses=["Names one supplier"])
    review_model = (await world.row()).review_model
    assert review_model
    await world.add(
        SpendEntryRow(
            job_id=world.job_id,
            model=review_model,
            purpose=SpendPurpose.WORK,
            reserved_usd=Decimal(0),
            day=MOMENT.date(),
            settled=True,
            at=MOMENT,
        )
    )
    await world.deliver(LETTER, filename="letter.txt")
    assert (await world.run())["requirement_met"].same_model_review


async def test_what_was_cut_after_a_requirement_failed_is_told(
    world: World, reviewer: ScriptedReviewer
) -> None:
    risky = "Delivery takes nine weeks, which is later than the project can accept."
    reviewer.clause = lambda clause, content: (
        reject("It gives no reason.") if risky in content else approve(clause, content)
    )
    await world.job(clauses=["Names a supplier"])
    await world.deliver(f"{LETTER}\n{risky}\n", filename="letter.txt")
    assert (await world.run())["requirement_met"].status == FAILED
    await world.deliver(LETTER, filename="letter.txt")
    outcome = await world.decide()
    assert any(re.search("Delivery takes nine weeks", each) for each in outcome.disclosures)
