"""A job is judged by the rules it ended under, and what was proved reaches the outcome."""

from collections.abc import Sequence
from typing import ClassVar

import pytest

from dobby.checks import Checks, Gate
from dobby.checks.basis import basis
from dobby.checks.catalogue import REGISTRY
from dobby.checks.context import CheckContext
from dobby.checks.gap_words import FINDING, GAP_WORDS, GapWords
from dobby.checks.records import Subject, load
from dobby.checks.registry import Checker, CheckResult, Registry, Scope, Watch
from dobby.contract import (
    CheckStatus,
    DeliverableKind,
    JobStatus,
    MaterialUse,
    UseOrigin,
)
from dobby.store.tables import JobFileRow, MaterialPartRow, ReproductionRow
from dobby.store.tables.jobs import RULES_VERSION
from tests.support.rows import MOMENT, job_file

from .world import World


class Proves(Checker):
    """Passes, unless `fails` names it, with something to show for it."""

    name = "It does something"
    description = "It does."
    closes_when = "it does"
    fails: ClassVar[set[str]] = set()

    async def run(self, ctx: CheckContext) -> CheckResult:
        status = CheckStatus.FAILED if self.key in self.fails else CheckStatus.PASSED
        return CheckResult(status, "Looked.", shows=f"{self.key} held.", not_tried=[self.key])


class Everywhere(Proves):
    key = "everywhere"


class OnPages(Proves):
    key = "on_pages"
    kinds = frozenset({DeliverableKind.INTERACTIVE})


class OfTheJob(Proves):
    key = "of_the_job"
    scope = Scope.JOB


class New(Proves):
    key = "new"
    since = 2


class Retired(Proves):
    key = "retired"
    until = 1


@pytest.fixture(autouse=True)
def nothing_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    Proves.fails.clear()
    for check in (Everywhere, OnPages, OfTheJob, New, Retired):
        monkeypatch.setitem(GAP_WORDS, check.key, GapWords(FINDING, "it does something"))


def with_checks(world: World, checkers: Sequence[Checker]) -> World:
    services = world.services
    registry = Registry(tuple(checkers))
    gate = Gate(
        services.database,
        services.events,
        services.preferences,
        registry,
        services.clock,
        services.blobs,
    )
    bench = services.checks._bench
    checks = Checks(services.database, services.events, services.preferences, registry, gate, bench)
    object.__setattr__(services, "gate", gate)
    object.__setattr__(services, "checks", checks)
    return world


async def test_an_old_job_stays_complete_when_checks_are_added(world: World) -> None:
    with_checks(world, [Everywhere(), Retired()])
    Proves.fails.add("everywhere")
    job = await world.job(clauses=["Name both"], rules_version=1)
    await world.deliver("Both.")
    checks = await world.run()
    assert (await world.gate.decide(job)).status == JobStatus.PARTIAL

    with_checks(world, [Everywhere(), Retired(), New()])
    await world.checks.waive(job, checks["everywhere"].id, "Good enough", world.owner)
    assert (await world.row()).status == JobStatus.COMPLETE
    assert set(await world.now()) == {"everywhere", "retired"}


async def test_a_new_job_is_judged_by_the_new_rules(world: World) -> None:
    with_checks(world, [Everywhere(), Retired(), New()])
    await world.job()
    await world.deliver("Both.")
    assert set(await world.run()) == {"everywhere", "new"}


async def test_the_outcome_says_first_what_was_proved_about_this_kind(world: World) -> None:
    with_checks(world, [OfTheJob(), Everywhere(), OnPages()])
    job = await world.job(clauses=["Name both"])
    await world.deliver("<p>Hi", kind=DeliverableKind.INTERACTIVE, filename="page.html")
    checks = await world.run()
    assert checks["on_pages"].shows == "on_pages held."
    outcome = await world.gate.decide(job)
    assert outcome.shown == ["on_pages held.", "everywhere held.", "of_the_job held."]
    assert outcome.not_tried == ["on_pages", "everywhere", "of_the_job"]
    assert outcome.summary == "Delivered: page.html (version 1)."
    stored = (await world.services.jobs.detail(job)).outcome
    assert stored is not None
    assert (stored.shown, stored.not_tried) == (outcome.shown, outcome.not_tried)


async def test_what_failed_or_was_overtaken_shows_nothing(world: World) -> None:
    with_checks(world, [Everywhere(), OnPages()])
    Proves.fails.add("on_pages")
    job = await world.job(clauses=["Name both"])
    await world.deliver("<p>Hi", kind=DeliverableKind.INTERACTIVE, filename="page.html")
    await world.run()
    outcome = await world.gate.preview(job)
    assert outcome.shown == ["everywhere held."]
    assert outcome.not_tried == ["on_pages", "everywhere"]
    await world.deliver("<p>Bye", filename="page.html")
    outcome = await world.gate.preview(job)
    assert (outcome.shown, outcome.not_tried) == ([], [])
    assert "0 of 2 checks passed" in outcome.summary


async def test_each_new_thing_to_watch_notices_its_change(world: World) -> None:
    job = await world.job()
    report = await world.deliver("Both.")
    services = world.services
    file = await services.files.intake("rules.md", b"Be brief.")
    await world.add(job_file(job, file.id, file.name))

    async def hashes() -> dict[Watch, str]:
        async with services.database.session() as session:
            records = await load(session, await services.preferences.get(), job)
        [deliverable] = records.deliverables
        subject = Subject(records, deliverable=deliverable)
        found = {}
        for watch in (*_NEW, Watch.SUPPLIED):
            checker = Everywhere()
            checker.watches = frozenset({watch})  # ty: ignore[invalid-attribute-access]
            found[watch] = basis(checker, subject)
        return found

    async def changed(*rows: object, **values: object) -> set[Watch]:
        before = await hashes()
        await world.add(*rows)
        if values:
            await world.change(JobFileRow, (job, file.id), **values)
        after = await hashes()
        return {watch for watch in after if before[watch] != after[watch]}

    assert await changed(quotable=False) == {Watch.USES}
    chosen = {"use": MaterialUse.FOLLOW, "use_origin": UseOrigin.CHOSEN}
    assert await changed(**chosen) == {Watch.USES, Watch.RULES}
    assert await changed(rules=[{"text": "Be brief.", "quote": "Be brief."}]) == {Watch.RULES}

    def part() -> MaterialPartRow:
        return MaterialPartRow(job_id=job, file_id=file.id, start=0, end=9, how="shown", at=MOMENT)

    assert await changed(part()) == {Watch.PARTS}
    assert await changed(part()) == set(), "seen again is not more"
    tried = ReproductionRow(
        job_id=job, file_id=file.id, command="x", failed=True, created_at=MOMENT
    )
    assert await changed(tried) == {Watch.REPRODUCTIONS}
    before = await hashes()
    await services.deliverables.promise(job, report, look_file_id=file.id)
    after = await hashes()
    assert {watch for watch in after if before[watch] != after[watch]} == {Watch.PROMISES}
    assert await changed(replaced_by="B") >= {Watch.SUPPLIED, Watch.USES}


_NEW = (Watch.USES, Watch.PARTS, Watch.PROMISES, Watch.REPRODUCTIONS, Watch.RULES)


@pytest.mark.parametrize(
    ("version", "kind", "checked"),
    [
        (RULES_VERSION, DeliverableKind.DOCUMENT, True),
        (RULES_VERSION, DeliverableKind.SOFTWARE, False),
        (2, DeliverableKind.DOCUMENT, False),
        (2, DeliverableKind.INTERACTIVE, True),
    ],
)
async def test_a_page_is_tried_whatever_it_is_and_old_jobs_keep_their_checks(
    world: World, version: int, kind: DeliverableKind, checked: bool
) -> None:
    job = await world.job(rules_version=version)
    await world.deliver("<title>Hi</title>", kind=kind, filename="page.html")
    async with world.services.database.session() as session:
        records = await load(session, await world.services.preferences.get(), job)
    subject = Subject(records, deliverable=records.deliverables[0])
    applies = {
        each.key
        for each in REGISTRY
        if each.scope == Scope.DELIVERABLE and each.is_asked_for(version) and each.applies(subject)
    }
    of_pages = {"runs_alone", "controls_respond", "answers_hold"}
    assert (of_pages <= applies) is checked
    assert ("opens_in_browser" in applies) is not checked
    if kind == DeliverableKind.DOCUMENT:
        assert "citations_located" in applies, "what it claims is checked all the same"
        assert ("facts_are_cited" in applies) is not checked


async def test_the_changed_copy_of_their_own_page_may_need_the_internet_as_it_did(
    world: World,
) -> None:
    job = await world.job()
    await world.deliver("<title>Hi</title>", filename="page.html")
    async with world.services.database.session() as session:
        records = await load(session, await world.services.preferences.get(), job)
    [page] = records.deliverables
    assert records.is_page(page)
    page.base_file_id = "theirs"
    assert not records.is_page(page)
