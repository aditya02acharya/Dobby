"""Experiments and simulations: whether somebody else would get the same."""

import re
from pathlib import PurePosixPath

from dobby.checks.context import CheckContext, Workspace
from dobby.checks.registry import Checker, CheckResult, Stage, Watch, failed, passed
from dobby.checks.words import count, listed
from dobby.contract import DeliverableKind, Proof
from dobby.evidence.figures import figures
from dobby.sandbox.models import ExecResult
from dobby.tools.workspace import DELIVERABLES, SUPPLIED

from .every_file import text_proof

EXPERIMENT = frozenset({DeliverableKind.EXPERIMENT})
_BLOCK = re.compile(r"^(`{3,}|~{3,})[ \t]*(\w*)[^\n]*\n(.*?)^\1", re.MULTILINE | re.DOTALL)
_HOW = re.compile(
    r"^#{1,6}[^\n]*\b(?:repeat|reproduc\w*|run (?:it|this)|how to run|replicat\w*)\b[^\n]*$",
    re.IGNORECASE | re.MULTILINE,
)
_CLOCK = re.compile(
    r"\b\d+(?:\.\d+)?\s*(?:ms|s|sec|seconds|minutes)\b|\b\d{1,2}:\d{2}(?::\d{2})?(?:\.\d+)?\b"
)
_SECONDS = 600


class SameResultAgain(Checker):
    key = "same_result_again"
    name = "Repeating it gives the same result"
    description = "The instructions in the report were followed twice, from its own files."
    closes_when = "following the report's own instructions twice gives the figures it reports"
    stage = Stage.SANDBOX
    kinds = EXPERIMENT
    watches = frozenset({Watch.EVERY_FILE, Watch.SUPPLIED})

    async def run(self, ctx: CheckContext) -> CheckResult:
        text = await ctx.text()
        program = _instructions(text)
        if program is None:
            return failed(
                "The report does not say how to repeat it.",
                resolution="the report has a section on repeating it, with the command to run",
            )
        language, code = program
        outputs = []
        logs = []
        async with ctx.workspace() as space:
            for attempt in ("First run", "Second run"):
                await space.sandbox.clear(space.id)
                await self._fill(ctx, space)
                run = await self._follow(space, language, code)
                logs.append(_log(attempt, run))
                if not run.ok:
                    why = "took longer than ten minutes" if run.timed_out else "ended in an error"
                    return failed(f"Following the report's instructions {why}.", *logs)
                made = [
                    (each.path, await space.sandbox.get(space.id, each.path))
                    for each in run.changed_files
                    if each.change != "deleted"
                    and PurePosixPath(each.path).suffix in {".csv", ".json", ".txt"}
                ]
                outputs.append((_CLOCK.sub("", run.stdout), made))
        if outputs[0] != outputs[1]:
            return failed("Two runs of the same instructions gave different results.", *logs)
        printed = figures(outputs[0][0])
        told = figures(_BLOCK.sub("", text))
        if not printed:
            return failed(
                "Following the instructions prints no figure to compare with the report.",
                *logs,
                resolution="the program prints the figures that the report gives",
            )
        same = [
            each for each in printed if any(one.agrees(each) or one.rounds(each) for one in told)
        ]
        if not same:
            return failed("Repeating it gives none of the figures in the report.", *logs)
        return passed(
            f"Two runs gave the same result. The report has {len(same)} of the "
            f"{count(len(printed), 'figure')} that it prints.",
            *logs,
        )

    @staticmethod
    async def _fill(ctx: CheckContext, space: Workspace) -> None:
        for item in ctx.records.material:
            data = await ctx.bench.blobs.get(item.file.sha256)
            await space.put_beside(SUPPLIED, item.name, data)
        for each in ctx.records.deliverables:
            if each.id != ctx.deliverable.id and ctx.records.version(each):
                await space.put_beside(DELIVERABLES, each.filename, await ctx.data(each))

    @staticmethod
    async def _follow(space: Workspace, language: str, code: str) -> ExecResult:
        if language in {"python", "py"}:
            await space.put("repeat_run.py", code.encode())
            return await space.sandbox.exec(space.id, ["python", "repeat_run.py"], timeout=_SECONDS)
        commands = re.sub(r"^\$ ", "", code, flags=re.MULTILINE)
        return await space.sandbox.exec(space.id, ["bash", "-ec", commands], timeout=_SECONDS)


def _instructions(text: str) -> tuple[str, str] | None:
    """The first program under a heading about repeating it."""
    heading = _HOW.search(text)
    block = _BLOCK.search(text, heading.end()) if heading else None
    return (block[2].lower(), block[3]) if block else None


def _log(label: str, run: ExecResult) -> Proof:
    said = "\n".join(part.strip() for part in (run.stdout, run.stderr) if part.strip())
    return Proof(label=label, kind="log", content=f"{said[-6000:]}\n(exit {run.exit_code})")


_RECORDED = {
    "its assumptions": r"\bassum(?:e[ds]?|ptions?|ing)\b",
    "the conditions it ran under": r"\b(?:conditions?|parameters?|set-?up|seeds?|settings"
    r"|configuration)\b",
    "what it was compared with": r"\b(?:baselines?|controls?|compar(?:ed|isons?|ing)|versus|vs)\b",
    "trials that failed": r"\b(?:fail(?:ed|ures?)|unsuccessful|null results?|no trial|discarded"
    r"|dead ends?|did not (?:work|converge|help|improve))\b",
    "how observation and explanation differ": r"\b(?:observ(?:ed|ations?)|explanations?"
    r"|interpretations?|hypothes[ei]s|we (?:think|believe|suspect))\b",
}


class ConditionsRecorded(Checker):
    key = "conditions_recorded"
    name = "Conditions and failed trials are recorded"
    description = (
        "Assumptions, conditions, comparisons, failed trials and explanations are all there."
    )
    closes_when = "the report records each of them, or says that there were none"
    kinds = EXPERIMENT

    async def run(self, ctx: CheckContext) -> CheckResult:
        text = await ctx.text()
        absent = [
            what
            for what, pattern in _RECORDED.items()
            if not re.search(pattern, text, re.IGNORECASE)
        ]
        if absent:
            return failed(
                f"The report does not record {listed(absent)}.", text_proof("Not found", absent)
            )
        return passed(f"All {count(len(_RECORDED), 'matter')} are recorded.")
