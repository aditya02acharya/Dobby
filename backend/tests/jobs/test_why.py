"""Why something is so. Everything the job page can select has an answer, from the records."""

import re
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import select

from dobby.actions.records import BY_LIMITS
from dobby.checks.catalogue import REGISTRY
from dobby.checks.plan import planned_checks
from dobby.checks.records import load
from dobby.contract import (
    ActionStatus,
    CheckStatus,
    ClaimKind,
    ClauseOrigin,
    CommandKind,
    CommandTiming,
    DeliverableKind,
    Effect,
    JobStatus,
    Located,
    MaterialUse,
    SourceKind,
    StrandRole,
    Support,
    UseOrigin,
    Verb,
    Why,
)
from dobby.core.errors import NotFound
from dobby.jobs.why.titles import _TITLES
from dobby.store.job_state import NEXT_RUN
from dobby.store.tables import (
    ActionRow,
    CheckRow,
    ClaimRow,
    ClauseRow,
    CommandRow,
    ConflictRow,
    DecisionRow,
    DeliverableRow,
    EvidenceRow,
    JobRow,
    OutcomeRow,
    QuestionRow,
    SourceRow,
    StrandRow,
)
from tests.support.company import MODEL, OTHER_MODEL, add_job, become, need_sign_in
from tests.support.points import point
from tests.support.rows import job_file

DOCS = Path(__file__).parents[3] / "docs"
DOBBY = "Dobby, with First"
HOURS = "Buses can charge for 9 hours."


class Story:
    """A job with one of everything, which nobody has run."""

    def __init__(self, services, people, job: JobRow, file_id: str) -> None:
        self.services, self.people, self.job, self.file_id = services, people, job, file_id

    async def add(self, *rows) -> None:
        async with self.services.database.session() as session:
            for row in rows:
                session.add(row)
                await session.flush()

    async def event(self, kind: str, actor: str = "engine", /, **data: Any) -> str:
        async with self.services.database.session() as session:
            seq = await self.services.events.append(session, self.job.id, kind, data, actor)
        return f"e{seq}"

    async def why(self, ref: str, name: str = "Ann") -> Why:
        return await self.services.whys.of(self.job.id, ref, self.people[name])

    async def change(self, table, id_: str, **values: Any) -> None:
        async with self.services.database.session() as session:
            row = await session.get_one(table, id_)
            for name, value in values.items():
                setattr(row, name, value)

    async def judged(self, runner: str, clause: str | None = None, **values: Any) -> str:
        """The result of a check, as if it had just been made of the work as it is."""
        await self.services.checks.plan(self.job.id)
        settings = await self.services.preferences.get()
        async with self.services.database.session() as session:
            records = await load(session, settings, self.job.id)
            planned = next(
                each
                for each in planned_checks(REGISTRY, records)
                if each.row and each.row.runner == runner and each.row.clause_id == clause
            )
            row = await session.get_one(CheckRow, planned.row.id if planned.row else "")
            row.ran_at, row.basis, row.attempts = self.job.created_at, planned.basis, 1
            for name, value in values.items():
                setattr(row, name, value)
        return row.id


@pytest.fixture
async def story(services, people, model) -> Story:
    job = await add_job(
        services,
        people["Ann"],
        request="Which bus should we buy? Spend at most $8.",
        limits={"budget_usd": "8"},
    )
    file = await services.files.intake("offer.txt", b"The bus costs 9 euros.", people["Ann"].id)
    lines: list[tuple[int, str, dict[str, Any]]] = [
        (1, "One page", {"origin": ClauseOrigin.READ, "words": "on one page"}),
        (2, "French", {"origin": ClauseOrigin.READ, "command_id": "cmd_1"}),
        (3, "In euros", {"origin": ClauseOrigin.WRITTEN}),
        (
            4,
            "For the board",
            {
                "origin": ClauseOrigin.ASSUMED,
                "why": "The offer names it.",
                "changes": Effect.RECIPIENT,
            },
        ),
        (5, "Politely", {"origin": ClauseOrigin.KEPT}),
    ]
    story, now = Story(services, people, job, file.id), job.created_at
    supplied = job_file(job.id, file.id, "offer.txt")
    supplied.use, supplied.use_origin = MaterialUse.BACKGROUND, UseOrigin.INFERRED
    facts: dict[str, Any] = {"job_id": job.id, "created_at": now, "strand_id": "str_1"}
    of_source: dict[str, Any] = {
        "kind": SourceKind.WEB,
        "sha256": "0" * 64,
        "text_sha256": "0" * 64,
    }
    await story.add(
        supplied,
        StrandRow(
            id="str_1",
            job_id=job.id,
            role=StrandRole.LEAD,
            title="Buses",
            model=MODEL,
            assignment="Compare the buses.",
            created_at=now,
        ),
        CommandRow(
            id="cmd_1",
            job_id=job.id,
            number=1,
            kind=CommandKind.STEER,
            by="Olga",
            at=now,
            timing=CommandTiming.AFTER_STEP,
            text="In French, please.",
            person_id=None,
        ),
        *(
            ClauseRow(id=f"cls_{number}", job_id=job.id, number=number, text=text, **values)
            for number, text, values in lines
        ),
        point(job.id, now, 1, id="qst_1", text="How long?", assumption=HOURS, why="The rota."),
        point(job.id, now, 2, id="qst_2", text="Which year?"),
        SourceRow(
            id="src_1", job_id=job.id, number=1, title="Price list", retrieved_at=now, **of_source
        ),
        ClaimRow(id="clm_1", number=1, text="A bus costs £9.", kind=ClaimKind.FINDING, **facts),
        ClaimRow(
            id="clm_2",
            number=2,
            text="Two cost £18.",
            kind=ClaimKind.CALCULATION,
            working="2 x 9",
            input_ids=["clm_1"],
            guesses=["p1"],
            deliverable_ids=["dlv_1"],
            **facts,
        ),
        ClaimRow(
            id="clm_3",
            number=3,
            text="Buy two.",
            kind=ClaimKind.INTERPRETATION,
            input_ids=["clm_2"],
            **facts,
        ),
        EvidenceRow(
            id="evd_1",
            claim_id="clm_1",
            source_id="src_1",
            quote="Each costs 9 pounds.",
            located=Located.EXACT,
            support=Support.PARTIAL,
            reviewer=OTHER_MODEL,
        ),
        DeliverableRow(
            id="dlv_1",
            job_id=job.id,
            kind=DeliverableKind.DOCUMENT,
            title="Buses",
            created_at=now,
            filename="buses.docx",
            media_type="text/plain",
            current_version=2,
        ),
        ConflictRow(
            id="cnf_1",
            job_id=job.id,
            summary="Two prices.",
            created_at=now,
            positions=[{"value": "£9", "source_id": "src_1"}, {"value": "£8", "source_id": None}],
        ),
        ActionRow(
            id="act_1",
            job_id=job.id,
            tool="send_email",
            verb=Verb.SHARE,
            title="Send the offer",
            destination="clerk@example.org",
            canonical=b"{}",
            fingerprint="f" * 64,
            proposed_at=now,
            reason="You asked for it",
        ),
        DecisionRow(
            job_id=job.id, text="Use the list.", rationale="It is new.", by="agent", at=now
        ),
        OutcomeRow(
            job_id=job.id,
            round=1,
            status=JobStatus.PARTIAL,
            headline="Two buses",
            decided_at=now,
            gaps=[{"text": "The price is not judged.", "check_id": None}],
        ),
    )
    await services.checks.plan(job.id)
    return story


# --- Everything has an answer --------------------------------------------------------------------


def listed_events() -> list[str]:
    text = (DOCS / "ARCHITECTURE.md").read_text().split("### Event types")[1]
    return re.findall(r"`([^`]*)`", text)[0].split()


def as_recorded(check: str) -> dict[str, dict[str, Any]]:
    """What each event says, as the code that records it does."""
    action = {"action_id": "act_1", "status": "approved", "title": "Send the offer"}
    file, step = {"deliverable_id": "dlv_1", "title": "Buses"}, {"step": 3, "strand_id": "str_1"}
    claim, command = {"claim_id": "clm_1", "number": 1}, {"command_id": "cmd_1"}
    tool, strand = step | {"tool": "read_source"}, {"strand_id": "str_1", "title": "Buses"}
    line, model = {"clause_id": "cls_1", "number": 1}, {"model": MODEL, "purpose": "work"}
    return {
        "job.created": {},
        "job.phase": {"phase": "work"},
        "job.status": {"status": "waiting", "waiting_for": "question"},
        "job.title": {"title": "Buses"},
        "job.deleted": {"job_id": "job_1"},
        "brief.changed": line | {"version": 2, "changes": ["reworded"]},
        "brief.read": command | {"version": 2, "clause_ids": ["cls_1"]},
        "question.asked": {"question_id": "qst_1", "asked": False, "text": "How long?"},
        "question.answered": {"question_id": "qst_1"},
        "ask.answered": {"ask_id": "ask_1", "act": "change"},
        "ask.taken_back": {"ask_id": "ask_1"},
        "command.received": command | {"kind": "steer"},
        "command.applied": command | {"kind": "steer", "step": 3},
        "command.withdrawn": command | {"withdrawn": True},
        "command.covered": command | {"covered": True},
        "command.routed": command | {"strand_ids": ["str_1"]},
        "round.opened": {"number": 2, "command_id": "cmd_1"},
        "round.closed": {"number": 1, "status": "ended"},
        "round.restored": {"number": 1},
        "step.started": step,
        "step.finished": step | {"new": True},
        "model.called": model | {"strand_id": "str_1"},
        "model.changed": {"from": MODEL, "to": OTHER_MODEL, "meaning": []},
        "model.degraded": {"model": MODEL, "note": "It gives shorter answers.", "reason": ""},
        "tool.started": tool,
        "tool.finished": tool | {"ok": True, "result": {"source_id": "src_1"}},
        "material.added": {"letters": ["A"], "command_id": "cmd_1"},
        "material.changed": {"letter": "A", "fields": ["use"]},
        "material.told": {"letters": ["A"], "step": 3},
        "source.added": {"source_id": "src_1", "number": 1, "title": "Prices", "url": None},
        "claim.added": claim | {"kind": "finding"},
        "claim.reviewed": claim | {"evidence_id": "evd_1", "support": "partial"},
        "conflict.found": {"conflict_id": "cnf_1", "resolved": True},
        "deliverable.added": file | {"kind": "document"},
        "deliverable.promised": {"deliverable_id": "dlv_1"},
        "deliverable.version": file | {"version": 2, "note": "Shorter"},
        "deliverable.rendered": {"deliverable_id": "dlv_1", "version": 2, "pages": 3, "note": ""},
        "deliverable.passages": file | {"note": "Ann keeps a passage."},
        "deliverable.stale": file | {"reason": "“price” changed from 8 to 9."},
        "changes.ready": {"deliverable_id": "dlv_1", "version": 2},
        "reproduced": {"reproduction_id": "rep_1", "failed": True},
        "fact.changed": {"fact_id": "fct_1", "key": "price", "from": "8", "to": "9"},
        "choice.weighed": {"id": "cho_1", "number": 1, "result": "Brandt comes first."},
        "choice.changed": {
            "id": "cho_1",
            "number": 1,
            "criterion": "delivery time",
            "importance": "much",
            "result": "Kranz comes first.",
        },
        "check.planned": {"added": [check], "stale": [], "removed": []},
        "check.started": {"check_id": check},
        "check.finished": {"check_id": check, "status": "failed", "summary": "Too long."},
        "action.proposed": action,
        "action.decided": action,
        "action.started": action,
        "action.finished": action | {"status": "confirmed"},
        "action.voided": action | {"status": "voided"},
        "strand.started": strand | {"role": "assistant"},
        "strand.told": {"strand_id": "str_1", "from": "person", "command_id": "cmd_1"},
        "strand.read": step | {"command_id": "cmd_1"},
        "strand.returned": {"strand_id": "str_1", "command_id": "cmd_1"},
        "strand.finished": strand | {"status": "done"},
        "closing.started": {"step": 9},
        "milestone": {"id": "mil_1", "text": "Read the offers"},
        "decision": {"text": "Use the list."},
        "notice": {"text": "Four minutes are left."},
        "spend": model | {"usd": "0.002", "basis": "computed", "strand_id": "str_1"},
        "limits.changed": {"changes": [{"field": "budget_usd", "before": "5", "after": "8"}]},
        "stall.entered": {"level": "stop", "obstacle": "No price is published.", "steps": 4},
        "stall.left": {"step": 9},
        "outcome": {"status": "partial", "headline": "Two buses", "round": 1},
        "verdict": {"correct": True},
        "standing.changed": {"standing_id": "std_1"},
        "kept.changed": {"id": "kpt_1"},
        "kept.suggested": {},
        "kept.answered": {"keep": True},
        "kept.dropped": {},
        "prompt.changed": {"name": "work"},
        "gateway.changed": {},
        "settings.changed": {},
    }


def test_every_event_that_is_listed_has_a_sentence():
    assert set(listed_events()) == set(_TITLES)


async def test_every_record_can_say_why(story):
    async with story.services.database.session() as session:
        check = await session.scalar(select(CheckRow.id).where(CheckRow.job_id == story.job.id))
    refs = ["c1", "c2", "c3", "l1", "l2", "l3", "l4", "l5", "line 4", "p1", "p2", "A"]
    refs += [check, "act_1"]
    limits = await story.services.policy.effective(story.job.id)
    refs += [f"limit:{each.field}" for each in limits.sources]
    said = as_recorded(check)
    for kind in listed_events():
        refs.append(await story.event(kind, **said[kind]))
        refs.append(await story.event(kind, "Ann", **said[kind]))
        # What it is about may be gone by now.
        gone = {name: "gone" for name in said[kind] if name.endswith("_id")}
        refs.append(await story.event(kind, **said[kind] | gone))
    for ref in refs:
        why = await story.why(ref)
        assert all([why.title, why.by, why.checked]), (ref, why)
        if ref != "l5":  # a kept sentence rests on itself, and it is the title
            assert [each.text for each in why.rests_on if each.text], (ref, why)
        told = " ".join([why.title, why.by, why.checked, *(each.text for each in why.rests_on)])
        assert not re.search(r"None|  |\.\.", told), (ref, told)


@pytest.mark.parametrize(
    "ref", ["c9", "l9", "p9", "Z", "chk_gone", "act_gone", "e999999", "limit:as_of", "limit:x", "?"]
)
async def test_what_is_not_in_the_job_is_not_found(story, ref):
    with pytest.raises(NotFound):
        await story.why(ref)


async def test_an_event_of_another_job_is_not_found(services, people, story, client):
    async with services.database.session() as session:
        seq = await services.events.append(session, None, "settings.changed", {}, "Olga")
    with pytest.raises(NotFound):
        await story.why(f"e{seq}")
    other = await add_job(services, people["Max"])
    with pytest.raises(NotFound):
        await services.whys.of(other.id, "act_1", people["Max"])
    with pytest.raises(NotFound):
        await story.why("c1", "Max")  # who may not see the job


# --- Statements ----------------------------------------------------------------------------------


async def test_a_statement_names_its_passage_and_who_judged_what(story):
    noted = await story.event("claim.added", claim_id="clm_1", number=1)
    why = await story.why("c1")
    [passage] = why.rests_on
    assert (passage.text, passage.source_id) == ("Each costs 9 pounds.", "src_1")
    assert (why.by, f"e{why.event_seq}", why.open_ref) == (DOBBY, noted, "src_1")
    assert why.checked == (
        "The words in the source, by a program: found, word for word. "
        "What they say, by Second: the source supports only part of it."
    )
    assert why.if_wrong == ""


async def test_what_rests_on_a_guess_says_so_also_through_another_statement(story):
    why = await story.why("c2")
    assert [(each.text, each.ref, each.guess) for each in why.rests_on] == [
        ("2 x 9", "", False),
        ("A bus costs £9.", "c1", False),
        (HOURS, "p1", True),
    ]
    further = await story.why("c3")
    for each in (why, further):
        assert each.checked == "Not what Dobby assumed: nobody has confirmed it."
        assert each.if_wrong == "The result changes."
    await story.change(QuestionRow, "qst_1", answer=HOURS, agreed=True, answered_by="Ann")
    settled = await story.why("c2")
    assert (settled.checked, settled.if_wrong) == ("No.", "")
    assert not any(each.guess for each in settled.rests_on)


async def test_a_conclusion_that_names_no_guess_points_to_them(story):
    await story.change(ClaimRow, "clm_2", guesses=[])
    assert (await story.why("c2")).rests_on[-1].text == (
        "Dobby's assumptions are listed under the result."
    )


@pytest.mark.parametrize(
    ("status", "found", "said"),
    [
        (CheckStatus.PASSED, "18", "the same."),
        (CheckStatus.FAILED, "19", "19."),
        (CheckStatus.PASSED, "no result", "no result."),
    ],
)
async def test_a_figure_that_was_worked_out_again_says_by_whom(story, status, found, said):
    file = await story.services.files.intake("prices.csv", b"bus,price\na,9\n", None)
    await story.add(job_file(story.job.id, file.id, "prices.csv", "B"))
    await story.change(DeliverableRow, "dlv_1", kind=DeliverableKind.ANALYSIS)
    await story.change(ClaimRow, "clm_2", guesses=[])
    compared = {"label": "Compared", "kind": "text", "content": f"Two cost ___.: £18 / {found}"}
    made = {"status": status, "reviewer": OTHER_MODEL, "summary": "One differs."}
    await story.judged("totals_recomputed", proofs=[compared], **made)
    await story.judged("conclusions_follow", **made)
    follows = {
        CheckStatus.PASSED: "That it follows from this, by Second: yes.",
        CheckStatus.FAILED: "Whether the conclusions of the file follow, by Second: not all. "
        "One differs.",
    }
    assert (await story.why("c2")).checked == (
        f"The figure, by a second program that Second wrote: {said} {follows[status]}"
    )


async def test_the_model_is_the_one_of_that_time(story):
    called = {"purpose": "work", "strand_id": "str_1"}
    await story.event("model.called", model=OTHER_MODEL, **called)
    await story.event("claim.added", claim_id="clm_1", number=1)
    await story.event("model.called", model=MODEL, **called)
    assert (await story.why("c1")).by == "Dobby, with Second"


# --- Lines, points and material ------------------------------------------------------------------


async def test_a_line_says_whose_words_it_has(story):
    one, two = await story.why("l1"), await story.why("l2")
    assert (one.by, one.rests_on[0].text) == ("Ann", "“on one page”")
    assert (two.by, two.rests_on[0].text) == ("Olga", "“In French, please.”")
    await story.event("brief.changed", "Max", clause_id="cls_3", changes=["reworded"])
    await story.event("brief.changed", "Olga", clause_id="cls_3", changes=["made optional"])
    assert (await story.why("l3")).by == "Max"
    kept = await story.why("l5")
    assert (kept.by, kept.at, kept.rests_on) == ("Kept for everybody's jobs", None, [])


async def test_an_assumed_line_is_a_guess_until_somebody_agrees(story):
    why = await story.why("l4")
    assert (why.by, why.if_wrong) == (DOBBY, "It changes who gets this.")
    assert [(each.text, each.guess) for each in why.rests_on] == [("The offer names it.", True)]
    assert why.checked.startswith("Nobody has confirmed it.")
    later = [{"command_id": "qst_1", "words": "Who gets it? The mayor."}]
    await story.change(ClauseRow, "cls_4", changed_by=later)
    why = await story.why("l4")
    assert not any(each.guess for each in why.rests_on)
    assert (why.rests_on[-1].text, why.if_wrong) == ("“Who gets it? The mayor.”", "")
    assert why.checked.startswith("Something else was said later, and that counts.")


async def test_who_accepted_a_gap_when_and_why_stands_with_the_line(story):
    check = await story.judged(
        "requirement_met",
        "cls_1",
        status=CheckStatus.WAIVED,
        waived_by="Olga",
        waived_reason="Two are fine",
        summary="It has two pages.",
        reviewer=OTHER_MODEL,
    )
    await story.event("check.finished", "Olga", check_id=check, status="waived")
    assert (await story.why("l1")).checked == (
        "By Second: Olga accepted this gap on 30 December: “Two are fine” It has two pages."
    )
    about = await story.why(check)
    assert (about.title, about.by, about.rests_on[0].ref) == ("One page", "Second", "l1")


async def test_a_point_shows_the_guess_and_then_the_answer(story):
    guess = await story.why("p1")
    assert (guess.title, guess.by, guess.if_wrong) == (HOURS, DOBBY, "The result changes.")
    assert [(each.text, each.guess) for each in guess.rests_on] == [("The rota.", True)]
    now = story.job.created_at
    said = {"answered_by": "Ann", "answered_at": now}
    await story.change(QuestionRow, "qst_1", answer=HOURS, agreed=True, **said)
    agreed = await story.why("p1")
    assert (agreed.by, agreed.checked) == (DOBBY, "Ann said yes to it on 30 December.")
    await story.change(QuestionRow, "qst_1", answer="Eight", agreed=False, **said)
    answered = await story.why("p1")
    assert (answered.title, answered.by) == ("How long?", "Ann")
    assert answered.rests_on[0].text == "“Eight”"


async def test_a_use_that_a_model_gave_is_a_guess(story):
    why = await story.why("A")
    assert (why.title, why.by) == ("“offer.txt” is only background.", DOBBY)
    assert (why.rests_on[0].text, why.rests_on[0].guess) == ("offer.txt", True)


# --- Checks, actions and limits ------------------------------------------------------------------


async def test_a_check_says_what_came_out_and_when_that_no_longer_counts(story):
    values = {"status": CheckStatus.FAILED, "summary": "It has two pages."}
    check = await story.judged("requirement_met", "cls_1", reviewer=MODEL, **values)
    await story.change(CheckRow, check, same_model_review=True)
    why = await story.why(check)
    assert why.by == "First, which also did the work"
    assert why.checked == "It does not hold. It has two pages."
    await story.change(CheckRow, check, basis="another")
    assert "no longer counts" in (await story.why(check)).checked


async def test_an_action_says_who_let_it_happen(story):
    waiting = await story.why("act_1")
    assert (waiting.by, waiting.open_ref) == (DOBBY, "act_1")
    assert waiting.checked.startswith("It waits for a decision, and nothing has happened.")
    assert "ffffffffffff" in waiting.checked
    await story.change(
        ActionRow,
        "act_1",
        status=ActionStatus.CONFIRMED,
        decided_by="Pat",
        decided_by_id=story.people["Pat"].id,
        receipt="250 OK",
    )
    done = await story.why("act_1")
    assert done.by == f"{DOBBY}, approved by Pat"
    assert "“250 OK”" in done.checked
    assert done.if_wrong == "It cannot be taken back."


async def test_what_the_limits_decided_is_not_told_as_decided_by_dobby(story):
    event = await story.event("action.decided", action_id="act_1", status="denied", title="Mail")
    await story.change(
        ActionRow, "act_1", status=ActionStatus.DENIED, decided_by=BY_LIMITS, guidance="No sharing."
    )
    refused = await story.why("act_1")
    assert refused.by == f"{DOBBY}, refused by your limits"
    assert any(rest.text == "Your limits said: “No sharing.”" for rest in refused.rests_on)
    assert (await story.why(event)).title == "Your limits refused: Mail."


async def test_a_limit_names_the_layer_that_set_it(story):
    why = await story.why("limit:budget_usd")
    assert (why.title, why.by) == ("It may cost at most $8.00.", "Ann")
    assert why.checked == "A program sees to it. $0.00 of it is spent."
    changes = [{"field": "budget_usd", "before": "5", "after": "8"}]
    await story.event("limits.changed", "Olga", changes=changes)
    assert (await story.why("limit:budget_usd")).by == "Olga"
    stated = [{"field": "budget_usd", "value": "3", "clause_id": "cls_1"}]
    await story.change(JobRow, story.job.id, brief_limits=stated)
    from_the_brief = await story.why("limit:budget_usd")
    assert (from_the_brief.title, from_the_brief.by) == ("It may cost at most $3.00.", "Ann")
    assert (from_the_brief.rests_on[0].text, from_the_brief.rests_on[0].ref) == (
        "“on one page”",
        "l1",
    )
    for_every_job = await story.why("limit:source_mode")
    assert for_every_job.by == "The settings for every job"
    assert for_every_job.rests_on[0].text == "It is set under Setup, Limits."


# --- Events --------------------------------------------------------------------------------------


async def test_finishing_is_not_put_down_to_time_or_money_alone(story):
    """Somebody may have said it, or the next run of the same work."""
    why = await story.why(await story.event("closing.started", step=4))
    assert why.title == "Dobby began to finish with what there was."
    assert why.rests_on[0].text.startswith("A word to finish, or")


async def test_an_event_is_told_with_the_record_it_is_about(story):
    ref = await story.event("question.answered", "Ann", question_id="qst_1")
    await story.change(QuestionRow, "qst_1", answer="Eight", answered_by="Ann")
    why = await story.why(ref)
    assert (why.title, why.by) == ("Ann answered: Eight", "Ann")
    assert why.rests_on[0].text == "“Eight”"
    disagree = await story.why(await story.event("conflict.found", conflict_id="cnf_1"))
    assert [each.text for each in disagree.rests_on] == ["£9.", "£8."]
    ended = await story.why(await story.event("outcome", headline="Two buses", status="partial"))
    assert (ended.title, ended.rests_on[0].text) == ("Two buses.", "The price is not judged.")
    told = await story.event("command.received", NEXT_RUN, kind="finish", command_id="none")
    finish = await story.why(told)
    assert (finish.title, finish.by) == ("Dobby told this run to finish.", "Dobby")
    assert [each.text for each in finish.rests_on] == ["The next run of this work was due."]
    began = await story.why(await story.event("step.started", step=4))
    assert began.rests_on[0].text == "“Which bus should we buy? Spend at most $8.”"


async def test_the_route_gives_it_to_whoever_may_see_the_job(services, people, story, client):
    await need_sign_in(services, people["Olga"])
    await become(services, client, people["Ann"])
    seen = await client.get(f"/jobs/{story.job.id}/why/line%204")
    assert (seen.status_code, seen.json()["title"]) == (200, "For the board")
    assert (await client.get(f"/jobs/{story.job.id}/why/c77")).status_code == 404
    await become(services, client, people["Max"])
    assert (await client.get(f"/jobs/{story.job.id}/why/c1")).status_code == 404
