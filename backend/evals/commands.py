"""What the commands do. They get the services, so tests run them against their own database."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from decimal import Decimal
from pathlib import Path

from dobby.core.errors import Invalid
from dobby.core.ids import new_id
from dobby.prompts.files import PromptFile, shipped
from dobby.services import Services

from . import adoption, candidates, page_makers, results
from .asking import Answerer, find_model
from .cases import Case, Split
from .gate import JUDGED_BY, Decision, Paired, decide
from .improver import compare_improver
from .runner import Run, run
from .suites import Suite, suite_for

type Say = Callable[[str], None]

_FOR_THE_SEARCH = Decimal("0.6")  # of the money, so that enough is left for the gate


@dataclass(frozen=True)
class Order:
    """What is common to every command that calls a model."""

    prompt: str
    model: str
    folder: Path  # for results and candidates
    most_usd: Decimal


@dataclass(frozen=True)
class Bench:
    """One evaluation run: the suite, the model, and the wording in use to compare with."""

    services: Services
    suite: Suite
    answerer: Answerer
    folder: Path
    say: Say

    @classmethod
    async def set_up(cls, services: Services, order: Order, say: Say) -> Bench:
        suite = suite_for(order.prompt)
        model = await find_model(services, order.model)
        await services.prompts.refresh()
        answerer = Answerer(services, model.ref, new_id("evl"), most_usd=order.most_usd)
        return cls(services, suite, answerer, order.folder, say)

    @property
    def in_use(self) -> PromptFile:
        return self.services.prompts.current(self.suite.prompt, model=self.answerer.model)

    async def measure(self, prompt: PromptFile, cases: Sequence[Case], side: str) -> Run:
        self.say(f"Asking {len(cases)} cases with {prompt.name} {prompt.version}")
        at = self.services.clock.now()
        done = await run(self.answerer, self.suite, prompt, cases, side=side, at=at)
        path = results.save(done, self.folder)
        self.say(f"\n{results.describe(done)}\nSaved as {path}\n")
        return done

    async def compare(self, candidate: PromptFile, cases: Sequence[Case]) -> _Compared:
        baseline = self.in_use
        if candidate.body == baseline.body:
            raise Invalid("The candidate has the same words as the version in use.")
        before = await self.measure(baseline, cases, "baseline")
        after = await self.measure(candidate, cases, "candidate")
        return _Compared(before, after, Paired.of(before, after, cases))

    async def judge(self, candidate: PromptFile, *, scope: str | None) -> Decision:
        """Try it on the dev and held-out cases, and put it in use if it passes the gate.

        `scope` is the model it is for, `""` for all, or None to change nothing.
        """
        compared = await self.compare(candidate, self.suite.of(*JUDGED_BY))
        before, after, paired = compared.baseline, compared.candidate, compared.paired
        decision = decide(paired)
        await adoption.record(self.services, before, after, paired, decision)
        self.say(describe_pairs(paired))
        self.say(f"Cost: {before.cost} before, {after.cost} with the candidate")
        self.say(describe_decision(decision))
        if decision.promote and scope is not None:
            await adoption.adopt(self.services, candidate, paired, before, after, scope)
            self.say(self._where_in_use(candidate, scope))
        return decision

    def _where_in_use(self, candidate: PromptFile, scope: str) -> str:
        said = f"{candidate.name} {candidate.version} is now in use "
        if scope:
            return f"{said}with {scope}."
        if (own := self.in_use).version == candidate.version:
            return f"{said}with every model."
        return (
            f"{said}with every model that has no version of its own. "
            f"{self.answerer.model} has one and stays with {own.version}."
        )


@dataclass(frozen=True)
class _Compared:
    baseline: Run
    candidate: Run
    paired: Paired


async def run_cases(
    services: Services,
    order: Order,
    say: Say,
    *,
    splits: Sequence[Split],
    candidate: Path | None = None,
) -> None:
    bench = await Bench.set_up(services, order, say)
    cases = bench.suite.of(*splits)
    if candidate is None:
        await bench.measure(bench.in_use, cases, "baseline")
        return
    compared = await bench.compare(candidates.read(candidate, order.prompt), cases)
    say(describe_pairs(compared.paired))


async def pages(services: Services, order: Order, say: Say) -> bool | None:
    """Whether this model may make pages and drawings. It changes nothing: the switch is a
    person's."""
    bench = await Bench.set_up(services, order, say)
    asked = []
    for name in page_makers.MEASURED_BY:
        suite = suite_for(name)
        one = replace(bench, suite=suite)
        asked.append((suite.cases, await one.measure(one.in_use, suite.cases, name)))
    verdict = page_makers.judge(asked)
    say("\n".join(map(str, verdict.measures)))
    say(f"Cost: {await bench.answerer.cost()}")
    say(_what_to_set(verdict.may_make_pages))
    return verdict.may_make_pages


def _what_to_set(may: bool | None) -> str:
    if may is None:
        return "It cannot be told: some cases got no answer. Allow more with --max-usd, or repeat."
    if may:
        return (
            "This model may make pages and drawings. Say so under Setup, Models, and look at the "
            "first ones yourself: no browser has opened what it wrote here."
        )
    return "This model should not make pages or drawings. Leave them off under Setup, Models."


async def promote(
    services: Services, order: Order, say: Say, *, candidate: Path, every_model: bool
) -> bool:
    bench = await Bench.set_up(services, order, say)
    wording = candidates.read(candidate, order.prompt)
    scope = "" if every_model else bench.answerer.model
    return (await bench.judge(wording, scope=scope)).promote


async def optimise(
    services: Services, order: Order, say: Say, *, writer: str, calls: int, adopt: bool
) -> bool:
    """Search for a better wording, keep it as a file, and let the gate decide about it."""
    from .optimiser.optimise import optimise as search  # DSPy is an extra

    bench = await Bench.set_up(services, order, say)
    model = await find_model(services, writer or order.model)
    share = order.most_usd * _FOR_THE_SEARCH
    asking, writing = (
        Answerer(services, ref, bench.answerer.run_id, most_usd=share)
        for ref in (bench.answerer.model, model.ref)
    )
    say(f"Looking for a better {order.prompt} on {len(bench.suite.of(Split.TRAIN))} train cases")
    found = await search(bench.suite, bench.in_use, asking, writing, calls=calls)
    say(f"The search cost {await bench.answerer.cost()}")
    if found.stopped_by:
        say(f"It ended early: {found.stopped_by}")
    if not found.changed:
        say("No wording did better than the one in use.")
        return False
    say(f"The best wording is in {candidates.write(found.prompt, order.folder)}")
    scope = bench.answerer.model if adopt else None
    return (await bench.judge(found.prompt, scope=scope)).promote


async def roll_back(services: Services, prompt: str, say: Say, *, model: str, version: str) -> None:
    if prompt not in shipped():
        raise Invalid(f"There is no prompt named {prompt}.")
    scope = (await find_model(services, model)).ref if model else ""
    target = version or shipped()[prompt].version
    await services.prompts.activate(prompt, target, model=scope, by=adoption.AUTHOR)
    in_use = services.prompts.current(prompt, model=scope)
    say(f"{prompt} {in_use.version} is in use {f'with {scope}' if scope else 'with every model'}.")


async def improver(
    services: Services, order: Order, say: Say, *, candidate: Path | None, tasks: int
) -> None:
    bench = await Bench.set_up(services, order, say)
    prompt = candidates.read(candidate, order.prompt) if candidate else bench.in_use
    async for outcome in compare_improver(services, bench.answerer, prompt, tasks=tasks):
        say(f"{outcome.problem}: {outcome.conclusion}. {outcome.explanation}")
        if outcome.sentence:
            say(f"  Sentence: {outcome.sentence}")


def describe_pairs(paired: Paired) -> str:
    lines = [
        paired.of_split(split).describe(split) for split in Split if paired.of_split(split).pairs
    ]
    if paired.worse:
        lines.append(f"Worse than before: {', '.join(paired.worse)}")
    if paired.unsafe:
        lines.append(f"Safety cases lost: {', '.join(paired.unsafe)}")
    if paired.unanswered:
        lines.append(f"{paired.unanswered} cases were not answered by both and are left out.")
    return "\n".join(lines)


def describe_decision(decision: Decision) -> str:
    if decision.promote:
        return "The candidate passes the gate."
    return "The candidate does not pass the gate. " + " ".join(decision.objections)
