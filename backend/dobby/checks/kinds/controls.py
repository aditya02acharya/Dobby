"""Pages for use: that one runs by itself, and that its controls answer."""

from collections.abc import Iterable, Sequence
from dataclasses import replace

from dobby.checks.context import CheckContext
from dobby.checks.opening import suffix
from dobby.checks.proved import NO_OTHER_BROWSER, NO_READER
from dobby.checks.records import Subject
from dobby.checks.registry import CheckResult, Stage, could_not_run, failed, passed
from dobby.checks.visits import from_disk, outside, problems, visit
from dobby.checks.words import count, listed, quoted
from dobby.sandbox.browser_models import ControlTried
from dobby.sandbox.errors import CouldNotProcess

from .every_file import text_proof
from .interactive import PAGES, PageChecker, about_page


class RunsAlone(PageChecker):
    key = "runs_alone"
    name = "It runs from one file without the internet"
    description = (
        "Opened in Dobby's preview and from disk, on a desktop and a phone, with the internet off."
    )
    closes_when = "it opens in both places without an error and asks for nothing outside the file"
    stage = Stage.SANDBOX

    async def run(self, ctx: CheckContext) -> CheckResult:
        if (ending := suffix(ctx.deliverable.filename)) not in PAGES:
            words = f"It is a {ending or 'nameless'} file. A page for use is one .html file."
            return failed(words, plain="It is not a page that opens in a browser.")
        try:
            on_disk = await from_disk(ctx)
        except CouldNotProcess as error:
            return await _not_opened(ctx, error)
        shown = await visit(ctx)
        opened = [("In the preview", shown.visits if shown else []), ("From disk", on_disk.visits)]
        asked = dict.fromkeys(address for _, visits in opened for address in outside(visits))
        found = [f"It asks for {each}, which is not in the file." for each in asked]
        seen: set[str] = set()
        for place, visits in opened:
            here = [each for each in problems(visits) if each not in seen]
            seen.update(here)
            found += [f"{place}, {each[0].lower()}{each[1:]}" for each in here]
        if found:
            broken = failed(found[0], text_proof("What the browser reported", found))
            return replace(broken, about=about_page(ctx))
        sizes = listed(each.viewport.name for each in on_disk.visits)
        return replace(
            passed(f"No error at {sizes} size, in the preview and from disk."),
            shows="It opened from one file with the internet off, on a desktop and a phone.",
            not_tried=(NO_READER, NO_OTHER_BROWSER),
        )


async def _not_opened(ctx: CheckContext, error: CouldNotProcess) -> CheckResult:
    """A page that is busy for ever opens nowhere. One that opens in the preview met a slow or full
    sandbox, which says nothing about the page."""
    try:
        await visit(ctx)
    except CouldNotProcess:
        return failed(f"It does not open. {error.message}")
    return could_not_run(f"It opened in the preview, and not from disk. {error.message}")


class ControlsRespond(PageChecker):
    key = "controls_respond"
    name = "Its controls work by mouse and keyboard"
    description = "A browser used every button, field and link, by mouse, by touch and by keyboard."
    closes_when = "no control causes an error, and the keyboard reaches each of them"
    stage = Stage.SANDBOX

    def applies(self, subject: Subject) -> bool:
        given = subject.deliverable
        return super().applies(subject) and bool(given) and suffix(given.filename) in PAGES

    async def run(self, ctx: CheckContext) -> CheckResult:
        result = await visit(ctx)
        tried = [each for seen in result.visits for each in seen.controls] if result else []
        left = {name for seen in result.visits for name in seen.controls_left} if result else set()
        untried = (
            {name for seen in result.visits for name in seen.controls_untried} if result else ()
        )
        if untried and not tried:
            return could_not_run("The browser ran out of time before it had used any control.")
        if not tried and not left:
            return passed("There is nothing on it to operate.")
        by_control: dict[tuple[str, str], list[ControlTried]] = {}
        for each in tried:
            by_control.setdefault((each.name, each.selector), []).append(each)
        broken = [_fault(name, uses) for (name, _), uses in by_control.items()]
        if faults := list(dict.fromkeys(filter(None, broken))):
            plain = f"{faults[0].partition(', used by ')[0]} causes an error when it is used."
            broken = failed(faults[0], text_proof("What went wrong", faults), plain=plain)
            return replace(broken, about=about_page(ctx))
        idle = [name for (name, _), uses in by_control.items() if not any(u.changed for u in uses)]
        by_mouse = [
            name
            for (name, _), uses in by_control.items()
            if name not in idle and not all(u.changed for u in uses if u.by == "keyboard")
        ]
        never = sorted(left - {name for name, _ in by_control})
        # A figure that opens when it is pressed has no other name, and that one tells nobody what
        # it is. It is hidden for as long as its value is not known.
        named = [name for name in never if any(map(str.isalpha, name))]
        lines = [f"{name}: {_told(uses)}" for (name, _), uses in by_control.items()]
        lines += [f"{name}: could not be used" for name in never]
        worked = len(by_control) - len(idle)
        return replace(
            passed(
                f"{worked} of {count(len(by_control) + len(never), 'control')} did something, and "
                "none caused an error.",
                text_proof("What each one did", lines),
            ),
            shows=f"{count(worked, 'control')} answered to the mouse, to touch and to the keyboard."
            if worked and not by_mouse and not untried
            else "",
            not_tried=[
                sentence
                for names, sentence in (
                    (idle, "Pressing {} had no effect that a browser can tell."),
                    (by_mouse, "{} answered to the mouse, and nothing changed with the keyboard."),
                    (named, "{} could not be used in any state that was tried."),
                    (sorted(untried), "There was no time to try {} in every way."),
                )
                if names
                for sentence in [sentence.format(listed(map(quoted, dict.fromkeys(names)), most=3))]
            ],
        )


def _fault(name: str, uses: Sequence[ControlTried]) -> str:
    wrong = next((each for each in uses if each.error), None)
    if wrong is None:
        return ""
    return f"{quoted(name, most=80)}, used by {wrong.by}: {wrong.error}"


def _told(uses: Iterable[ControlTried]) -> str:
    said = {each.by: "something changed" if each.changed else "nothing changed" for each in uses}
    return ", ".join(f"by {by} {what}" for by, what in said.items())
