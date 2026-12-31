"""Code: whether it compiles and starts."""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from shlex import quote

from dobby.checks.context import CannotCheck, CheckContext
from dobby.checks.opening import suffix
from dobby.checks.project import Project
from dobby.checks.registry import CheckResult, Stage, Watch, could_not_run, failed, passed
from dobby.checks.trying import endings, log_of, missing_package, original_of, put_project, run_in
from dobby.checks.words import count, listed
from dobby.contract import Proof

from .software import SOFTWARE, OfPrograms, without_code

_COMPILE_SECONDS = 120
_START_SECONDS = 20
_BROKEN = "does not compile: "
_CRASH = re.compile(r"^Traceback \(most recent call last\):$", re.MULTILINE)
_STRIP_TYPES = (
    "require('node:module').stripTypeScriptTypes(require('fs').readFileSync("
    "process.argv[1], 'utf8'))"
)
_COMPILERS = {
    ".py": "python -m py_compile",
    ".js": "node --check",
    ".mjs": "node --check",
    ".cjs": "node --check",
    ".ts": f'node -e "{_STRIP_TYPES}"',
    ".sh": "bash -n",
}
_MOST_COMPILED = 200


class StartsUp(OfPrograms):
    key = "starts_up"
    name = "It starts"
    description = "Every file compiles, and the program starts in a clean place."
    closes_when = "every file compiles and the program starts"
    stage = Stage.SANDBOX
    kinds = SOFTWARE
    watches = frozenset({Watch.FILE, Watch.SUPPLIED})

    async def run(self, ctx: CheckContext) -> CheckResult:
        project = await ctx.project()
        if not project.code:
            return without_code(ctx, project)
        known = [path for path in project.code if suffix(path) in _COMPILERS]
        others = [path for path in project.code if path not in known]
        if not known:
            return could_not_run(
                f"Nothing here compiles {listed(endings(others))} files.",
                resolution="it has been built and started where that language is installed",
                plain=f"Programs in {listed(endings(others))} files cannot be started here.",
            )
        if len(known) > _MOST_COMPILED:
            raise CannotCheck(
                f"It has {len(known)} files of code, more than can be compiled here one by one.",
                resolution="it has been built and started somewhere else",
            )
        original = await original_of(ctx)
        found, broken = await _compiled(ctx, project, known)
        if broken and original is not None:
            _, already = await _compiled(ctx, original, sorted(broken & original.files.keys()))
            broken -= already
        if broken:
            names = listed(sorted(broken))
            plain = f"There is a mistake in {names} that keeps it from starting."
            return failed(f"{names} does not compile.", *found, plain=plain)
        compiled = f"{count(len(known), 'file')} of code compile"
        compiled += f", {listed(endings(others))} files were not tried" if others else ""
        if not project.entry:
            return passed(f"{compiled}. There is no single program to start.")
        start = await _start(ctx, project)
        if start.needs:
            return could_not_run(
                f"It needs {start.needs}, which is not installed where it was tried.",
                *start.logs,
                resolution=f"it has been started somewhere that has {start.needs}",
                lacks=[start.needs],
            )
        if not start.ends:
            return passed(f"{compiled}, and it starts.", *start.logs)
        if len(set(start.ends)) > 1 or start.ends[0].startswith("EOFError"):
            # It wants to be given something.
            words = f"{compiled}. Without input it ends in “{start.ends[-1]}”."
            return passed(words, *start.logs)
        if original is not None and (await _start(ctx, original)).ends == start.ends:
            return passed(
                f"{compiled}. Started alone it ends as your version did: {start.ends[0]}",
                *start.logs,
            )
        return failed(
            f"It stops at once: {start.ends[0]}",
            *start.logs,
            plain="The program stops with an error as soon as it is started.",
        )


async def _compiled(
    ctx: CheckContext, project: Project, paths: Sequence[str]
) -> tuple[list[Proof], set[str]]:
    """What was printed where something is wrong, and the files that do not compile."""
    logs, broken = [], set[str]()
    if not paths:
        return logs, broken
    async with ctx.workspace() as space:
        await put_project(space, ctx, project)
        for ending in endings(paths):
            command = _compile([path for path in paths if suffix(path) == ending], ending)
            run = await run_in(space, command, _COMPILE_SECONDS)
            if not run.ok:
                logs.append(log_of("Compiling", command, run))
                named = {
                    line.removeprefix(_BROKEN)
                    for line in run.stdout.splitlines()
                    if line.startswith(_BROKEN)
                }
                # Without a name it was stopped halfway, and nothing is known of any of them.
                broken |= named or set(paths)
    return logs, broken


@dataclass(frozen=True)
class _Started:
    logs: tuple[Proof, ...]
    ends: tuple[str, ...] = ()  # how it crashed, each time it did
    needs: str = ""


async def _start(ctx: CheckContext, project: Project) -> _Started:
    """Programs that take no options may stumble over `--help`, and then start without it."""
    logs, ends = [], []
    async with ctx.workspace() as space:
        await put_project(space, ctx, project)
        for options in (" --help", ""):
            command = f"python {quote(project.entry or '')}{options}"
            run = await run_in(space, command, _START_SECONDS)
            logs.append(log_of("Starting it", command, run))
            if not run.ok and (package := missing_package(run, project)):
                return _Started(tuple(logs), needs=package)
            if run.ok or run.timed_out or not _CRASH.search(run.stderr):
                return _Started(tuple(logs))
            ends.append(run.stderr.strip().splitlines()[-1][:300])
    return _Started(tuple(logs), tuple(ends))


def _compile(paths: Sequence[str], ending: str) -> str:
    """Every one of them, naming those that fail."""
    named = " ".join(quote(path) for path in paths)
    return (
        f'bad=0; for file in {named}; do {_COMPILERS[ending]} "$file" '
        f'|| {{ echo "{_BROKEN}$file"; bad=1; }}; done; exit $bad'
    )
