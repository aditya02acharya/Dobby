"""Pages, layouts and media, seen in the setting they are made for."""

import asyncio
import io
import re
from collections.abc import Callable
from dataclasses import replace

from PIL import Image

from dobby.checks.context import CheckContext
from dobby.checks.opening import suffix
from dobby.checks.records import Subject
from dobby.checks.registry import (
    Checker,
    CheckResult,
    Stage,
    could_not_run,
    failed,
    passed,
)
from dobby.checks.visits import outside, problems, visit
from dobby.checks.vouching import without_vouching
from dobby.checks.words import count, listed, quoted
from dobby.contract import CheckMethod, DeliverableKind, SpendPurpose
from dobby.deliverables.content_block import own_code
from dobby.gateway.types import ModelCall
from dobby.prompts.schemas import Interactions
from dobby.sandbox.browser_models import BrowseRequest, BrowseResult, Step, StepResult

from .every_file import text_proof

_WEB = (".html", ".htm", ".zip")
_MEDIA = (".mp4", ".webm", ".mov", ".mp3", ".wav", ".ogg", ".m4a", ".gif")
_SERIOUS = frozenset({"serious", "critical"})
_INTERACTIVE = re.compile(
    r"<(?:button|input|select|textarea|details|dialog|form|canvas)\b|\bon(?:click|input|change|submit)\s*=|"
    r"addEventListener",
    re.IGNORECASE,
)
_ACTS = frozenset({"click", "check", "fill", "select", "press", "hover"})
_LONGEST_PAGE = 60_000
# What `visits.problems` says without the words of the browser.
_PLAIN_TROUBLE = ("the page is wider than the screen.", "the page is empty.")


class WebChecker(Checker):
    """For anything that opens in a browser."""

    stage = Stage.SANDBOX
    kinds = frozenset(
        {
            DeliverableKind.DESIGN,
            DeliverableKind.SOFTWARE,
            DeliverableKind.ANALYSIS,
            DeliverableKind.SLIDES,
        }
    )

    def applies(self, subject: Subject) -> bool:
        return super().applies(subject) and _ending(subject) in _WEB


def _ending(subject: Subject) -> str:
    return suffix(subject.deliverable.filename) if subject.deliverable else ""


class OpensInBrowser(WebChecker):
    key = "opens_in_browser"
    name = "It opens cleanly on a desktop and a phone"
    description = (
        "Opened in a browser at two sizes, without the internet: no script error, nothing missing "
        "or off-screen."
    )
    closes_when = (
        "the page opens at both sizes without errors, missing files, sideways scrolling or "
        "anything from the internet"
    )

    def applies(self, subject: Subject) -> bool:
        """A page for use has to do more than this: see `interactive.RunsAlone`."""
        given = subject.deliverable
        return super().applies(subject) and not (
            given and given.kind == DeliverableKind.INTERACTIVE
        )

    async def run(self, ctx: CheckContext) -> CheckResult:
        result = await visit(ctx)
        if result is None:
            return _no_page(ctx)
        asked = [
            f"It asks for {each}, which is not in the file." for each in outside(result.visits)
        ]
        if found := [*asked, *problems(result.visits)]:
            plain = found[0] if found[0].endswith(_PLAIN_TROUBLE) else ""
            if asked:
                plain = "The page needs something from the internet, which it cannot reach."
            return failed(found[0], text_proof("What the browser reported", found), plain=plain)
        return passed(f"No error at {listed(v.viewport.name for v in result.visits)} size.")


def _no_page(ctx: CheckContext) -> CheckResult:
    if ctx.deliverable.kind == DeliverableKind.DESIGN:
        return failed("There is no page to open in the archive.")
    return passed("It is not a web page.")


class AccessibleBasics(WebChecker):
    key = "accessible_basics"
    name = "Usable by everyone"
    description = "Automatic accessibility rules: names, contrast, labels, structure and language."
    closes_when = "no serious accessibility rule is broken"

    async def run(self, ctx: CheckContext) -> CheckResult:
        result = await visit(ctx)
        if result is None:
            return _no_page(ctx)
        if missing := next(
            (v.accessibility_error for v in result.visits if v.accessibility_error), ""
        ):
            return could_not_run(f"The accessibility rules did not run: {missing}")
        found = {each.rule: each for seen in result.visits for each in seen.accessibility}
        serious = [each for each in found.values() if each.impact in _SERIOUS]
        lines = [
            f"{e.help} ({e.count} places), for example {listed(e.examples, most=1)}"
            for e in found.values()
        ]
        if serious:
            return failed(
                f"{serious[0].help} ({count(serious[0].count, 'place')}).",
                text_proof("Rules broken", lines),
            )
        note = f" {count(len(found), 'smaller matter')} noted." if found else ""
        proofs = [text_proof("Smaller matters", lines)] if found else []
        return passed(f"No serious rule is broken. A person should still try it.{note}", *proofs)


class InteractionsWork(WebChecker):
    key = "interactions_work"
    name = "Using it works"
    description = (
        "A reviewer planned what a user would do. A browser did it and compared the result."
    )
    closes_when = "each planned step does what a user would expect"
    method = CheckMethod.REVIEW
    stage = Stage.REVIEW

    async def run(self, ctx: CheckContext) -> CheckResult:
        site = await ctx.project()
        if site.start_page is None:
            return _no_page(ctx)
        code = [path for path in site.files if suffix(path) in {".html", ".htm", ".js", ".mjs"}]
        # The plan is for the page that opens, so that one comes first and is cut last.
        code.sort(key=lambda path: (path != site.start_page, path))
        source = "\n\n".join(
            f"/* {path}{', the page that opens' if path == site.start_page else ''} */\n"
            f"{own_code(site.text(path))}"
            for path in code
        )
        if not _INTERACTIVE.search(source):
            return passed("There is nothing on the page to operate.")
        page = without_vouching(source)
        if len(page) > _LONGEST_PAGE:
            page = f"{page[:_LONGEST_PAGE]}\n/* Cut here: the source goes on for longer. */"
        steps = await self._plan(ctx, page, "")
        result = await visit(ctx, steps)
        if lost := _targets_not_found(result):
            steps = await self._plan(ctx, page, "\n".join(lost))
            result = await visit(ctx, steps)
        done = [each for seen in result.visits for each in seen.steps] if result else []
        proof = text_proof("Steps", _by_size(result, lambda each: _told(each, steps)))
        broken = _by_size(
            result,
            lambda each: _told(each, steps) if _is_finding(each) else "",
        )
        proven = [each for each in done if each.ok and each.do.startswith("expect")]
        used = any(each.ok and each.do in _ACTS for each in done)
        if broken:
            outcome = failed(broken[0], proof)
        elif any(map(_failed, done)) or not proven or not used:
            outcome = could_not_run(
                "Not every planned step could be carried out, so using it was not shown to work.",
                proof,
                resolution="the steps of a user have been carried out with the expected result",
                to_do="Try it yourself, and accept it if it works.",
            )
        else:
            outcome = passed(f"{count(len(proven), 'expected result')} came true.", proof)
        return replace(
            outcome, reviewer=ctx.reviewer.model, same_model_review=ctx.reviewer.same_model
        )

    @staticmethod
    async def _plan(ctx: CheckContext, page: str, earlier: str) -> tuple[Step, ...]:
        prompt = ctx.bench.prompts.render(
            "interactions",
            model=ctx.reviewer.model,
            request=ctx.records.job.request[:4000],
            page=page,
            earlier=earlier,
        )
        call = ModelCall(
            model_ref=ctx.reviewer.model,
            system=prompt.text,
            messages=prompt.messages(),
            prompts=(prompt,),
            purpose=SpendPurpose.REVIEW,
            job_id=ctx.records.job.id,
        )
        plan = await ctx.bench.models.structured(call, Interactions)
        return tuple(Step(do=s.do, target=s.target, value=s.value) for s in plan.steps[:12])


def _targets_not_found(result: BrowseResult | None) -> list[str]:
    """Actions that failed. Expectations that failed are findings instead."""

    def told(each: StepResult) -> str:
        is_lost = _failed(each) and not _is_expected(each)
        return f"step {each.index}, {each.do}: {each.error}" if is_lost else ""

    return _by_size(result, told)


def _is_finding(step: StepResult) -> bool:
    """An expectation that did not come true. One that ran out of time says nothing."""
    return _failed(step) and _is_expected(step) and not step.timed_out


def _is_expected(step: StepResult) -> bool:
    return step.do.startswith("expect")


def _failed(step: StepResult) -> bool:
    """After an action that failed the rest is not tried, which says nothing about the page."""
    return not step.ok and not step.error.startswith("Not tried")


def _by_size(result: BrowseResult | None, told: Callable[[StepResult], str]) -> list[str]:
    """What there is to tell of the steps, once where it was the same at every size."""
    if result is None:
        return []
    sizes: dict[tuple[int, str], list[str]] = {}
    for seen in result.visits:
        for each in seen.steps:
            if line := told(each):
                sizes.setdefault((each.index, line), []).append(seen.viewport.name)
    return [
        line if len(names) == len(result.visits) else f"On a {listed(names)}: {line}"
        for (_, line), names in sorted(sizes.items(), key=lambda item: item[0][0])
    ]


def _told(done: StepResult, steps: tuple[Step, ...]) -> str:
    step = next((s for n, s in enumerate(steps) if n == done.index), None)
    what = (
        f"{done.do.replace('_', ' ')} {step.target} {quoted(step.value) if step.value else ''}"
        if step
        else done.do
    )
    return f"{what.strip()}: {'works' if done.ok else done.error or 'did not happen'}"


class MediaPlays(Checker):
    key = "media_plays"
    name = "It plays"
    description = "The recording or animation loads in a browser and has a length."
    closes_when = "the file plays from start to end"
    stage = Stage.SANDBOX

    _PLAYER = """<!doctype html><title>player</title>
<{tag} id=m src="{src}" preload=auto muted></{tag}>
<p id=state>waiting</p><script>
const m=document.getElementById('m'),s=document.getElementById('state');
m.onloadedmetadata=()=>s.textContent=`plays ${{m.duration.toFixed(1)}} seconds`;
m.onerror=()=>s.textContent='error '+m.error.code;</script>"""

    def applies(self, subject: Subject) -> bool:
        return _ending(subject) in _MEDIA

    async def run(self, ctx: CheckContext) -> CheckResult:
        data, ending = await ctx.data(), suffix(ctx.deliverable.filename)
        if ending == ".gif":
            frames = await asyncio.to_thread(_frames, data)
            return passed(f"{count(frames, 'frame')}.") if frames else failed("It has no frames.")
        tag = "audio" if ending in {".mp3", ".wav", ".ogg", ".m4a"} else "video"
        name = f"media{ending}"
        async with ctx.workspace() as space:
            await space.put(name, data)
            await space.put("index.html", self._PLAYER.format(tag=tag, src=name).encode())
            steps = [
                Step(do="wait_for", target="text=/plays|error/"),
                Step(do="read_text", target="#state"),
            ]
            result = await space.sandbox.browse(
                space.id, BrowseRequest(path="index.html", steps=steps, accessibility=False)
            )
        said = result.visits[0].steps[-1].text if result.visits and result.visits[0].steps else ""
        if said.startswith("plays") and not said.startswith(("plays 0.0", "plays NaN")):
            return passed(f"It {said}.")
        # Chromium in the sandbox lacks some licensed formats, so an error proves nothing.
        return could_not_run(
            "The browser here could not play this format, so nobody has seen it play.",
            resolution="a person has played it, or it is delivered as WebM or OGG",
            to_do="Play it yourself, and accept it if it is right.",
        )


def _frames(data: bytes) -> int:
    with Image.open(io.BytesIO(data)) as image:
        return getattr(image, "n_frames", 1)
