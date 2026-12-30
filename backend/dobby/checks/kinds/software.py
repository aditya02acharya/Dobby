"""Code: whether it runs, does its job, and still does what it did before."""

import re
from collections.abc import Iterable, Sequence
from pathlib import PurePosixPath
from shlex import quote

from dobby.checks.context import CannotCheck, CheckContext, Workspace
from dobby.checks.opening import suffix
from dobby.checks.project import Project
from dobby.checks.records import Subject
from dobby.checks.registry import (
    Checker,
    CheckResult,
    Stage,
    Watch,
    could_not_run,
    failed,
    passed,
)
from dobby.checks.suites import Recorded, Suite, other_runner, recorded, suites
from dobby.checks.words import count, listed
from dobby.contract import DeliverableKind, Proof
from dobby.sandbox.errors import SandboxFileMissing
from dobby.sandbox.models import ExecResult
from dobby.tools.workspace import SUPPLIED

from .every_file import text_proof

SOFTWARE = frozenset({DeliverableKind.SOFTWARE})
_TEST_SECONDS = 300
_START_SECONDS = 20
_NOT_INSTALLED = re.compile(
    r"No module named '([\w.-]+)'|Cannot find (?:module|package) '([^'./][^']*)'"
)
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


async def _fill(space: Workspace, ctx: CheckContext, project: Project) -> None:
    """The project, with the supplied files beside it unless it brings its own."""
    for item in ctx.records.material:
        if item.name not in project.files:
            data = await ctx.bench.blobs.get(item.file.sha256)
            await space.put_beside(SUPPLIED, item.name, data)
    for path, data in project.files.items():
        await space.put(path, data)


def _shell(command: str) -> list[str]:
    return ["bash", "-c", command]


def _log(label: str, command: str, run: ExecResult) -> Proof:
    said = "\n".join(part.strip() for part in (run.stdout, run.stderr) if part.strip())
    return Proof(
        label=label, kind="log", content=f"$ {command}\n{said[-8000:]}\n(exit {run.exit_code})"
    )


def _missing_package(run: ExecResult, project: Project) -> str:
    """A package the sandbox does not have. That says nothing about the project."""
    found = _NOT_INSTALLED.search(run.stdout + run.stderr)
    name = (found[1] or found[2]).split(".")[0] if found else ""
    own = {PurePosixPath(path).parts[0].removesuffix(".py") for path in project.files}
    return "" if name in own else name


async def _run_tests(ctx: CheckContext, project: Project, note: str = "") -> CheckResult:
    if runner := other_runner(project):
        return could_not_run(
            f"Its tests are written for {runner}, which is not installed where they run.",
            resolution=f"its tests have run somewhere that has {runner}",
        )
    logs, made, skipped, tried = [], 0, 0, set()
    async with ctx.workspace() as space:
        await _fill(space, ctx, project)
        for each in suites(project):
            run = await space.sandbox.exec(space.id, _shell(each.command), timeout=_TEST_SECONDS)
            logs.append(_log("Test run", each.command, run))
            if run.ok:
                tried |= set(each.files)
                if (record := await _record_of(space, each)).passed:
                    made += record.passed
                    skipped += record.skipped
                    continue
                return failed(
                    "The test run ended well, and its runner recorded no test that passed.",
                    *logs,
                    resolution="there are tests that run and pass, and none that is only skipped",
                )
            if package := _missing_package(run, project):
                return could_not_run(
                    f"The tests need {package}, which is not installed where they run.",
                    *logs,
                    resolution=f"the tests have run somewhere that has {package}",
                )
            last = [line for line in (run.stdout + run.stderr).strip().splitlines() if line.strip()]
            why = (
                "they took longer than five minutes"
                if run.timed_out
                else (last or ["no output"])[-1]
            )
            return failed(f"Tests fail: {why.strip()[:300]}", *logs)
    said = f"{count(made, 'test')} passed{note}"
    said += f", and {skipped} skipped or expected to fail" if skipped else ""
    if left := [path for path in project.test_files if path not in tried]:
        return could_not_run(
            f"{said}. Those in {listed(_endings(left))} files cannot run here.",
            *logs,
            resolution="those tests have run where their language is installed",
        )
    return passed(f"{said}.", *logs)


async def _record_of(space: Workspace, suite: Suite) -> Recorded:
    """What the runner itself wrote down, and not what was printed."""
    try:
        return recorded(await space.sandbox.get(space.id, suite.report))
    except SandboxFileMissing:
        return Recorded()


class TestsPass(Checker):
    key = "tests_pass"
    name = "Its tests pass"
    description = "The tests that come with it were run in a clean place."
    closes_when = "there are tests that show the main task working, and they pass"
    stage = Stage.SANDBOX
    kinds = SOFTWARE
    watches = frozenset({Watch.EVERY_FILE, Watch.SUPPLIED})  # tests may be a file of their own

    async def run(self, ctx: CheckContext) -> CheckResult:
        project = await _with_tests(ctx, await ctx.project())
        if not project.code:
            return _without_code(ctx, project)
        if not suites(project):
            if project.test_files:
                return could_not_run(
                    f"Its tests are {listed(_endings(project.test_files))} files, and nothing here "
                    "runs those.",
                    resolution="its tests have run where that language is installed",
                )
            return failed("It has no tests, so nothing shows that it does its job.")
        return await _run_tests(ctx, project)


def _without_code(ctx: CheckContext, project: Project) -> CheckResult:
    if project.start_page:
        return passed("It is a page without programs beside it. A browser tries that.")
    if ctx.subject.has_words:
        return passed("It is a text, and has no code to test.")
    return failed("There is no program in it.", resolution="the program is in the file")


def _endings(paths: Iterable[str]) -> list[str]:
    return sorted({suffix(path) for path in paths})


async def _with_tests(ctx: CheckContext, project: Project) -> Project:
    """Tests may be delivered beside the code instead of inside it."""
    if project.test_files:
        return project
    beside = {}
    for each in ctx.records.deliverables:
        if each.id != ctx.deliverable.id and ctx.records.version(each):
            other = Project({each.filename: await ctx.data(each)})
            beside |= {path: other.files[path] for path in other.test_files}
    return Project({**project.files, **beside})


class StartsUp(Checker):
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
            return _without_code(ctx, project)
        known = [path for path in project.code if suffix(path) in _COMPILERS]
        others = [path for path in project.code if path not in known]
        if not known:
            return could_not_run(
                f"Nothing here compiles {listed(_endings(others))} files.",
                resolution="it has been built and started where that language is installed",
            )
        if len(known) > _MOST_COMPILED:
            raise CannotCheck(
                f"It has {len(known)} files of code, more than can be compiled here one by one.",
                resolution="it has been built and started somewhere else",
            )
        async with ctx.workspace() as space:
            await _fill(space, ctx, project)
            for ending in _endings(known):
                command = _compile([path for path in known if suffix(path) == ending], ending)
                run = await space.sandbox.exec(space.id, _shell(command), timeout=120)
                if not run.ok:
                    return failed("A file does not compile.", _log("Compiling", command, run))
            compiled = f"{count(len(known), 'file')} of code compile"
            compiled += f", {listed(_endings(others))} files were not tried" if others else ""
            if not project.entry:
                return passed(f"{compiled}. There is no single program to start.")
            return await self._start(space, project, compiled)

    @staticmethod
    async def _start(space: Workspace, project: Project, compiled: str) -> CheckResult:
        """Programs that take no options may stumble over `--help`, and then start without it."""
        logs, ends = [], []
        for options in (" --help", ""):
            command = f"python {quote(project.entry or '')}{options}"
            run = await space.sandbox.exec(space.id, _shell(command), timeout=_START_SECONDS)
            logs.append(_log("Starting it", command, run))
            if package := _missing_package(run, project):
                return could_not_run(
                    f"It needs {package}, which is not installed where it was tried.",
                    *logs,
                    resolution=f"it has been started somewhere that has {package}",
                )
            if run.ok or run.timed_out or not _CRASH.search(run.stderr):
                return passed(f"{compiled}, and it starts.", *logs)
            ends.append(run.stderr.strip().splitlines()[-1][:300])
        if len(set(ends)) > 1 or ends[0].startswith("EOFError"):  # it wants to be given something
            return passed(f"{compiled}. Without input it ends in “{ends[-1]}”.", *logs)
        return failed(f"It stops at once: {ends[0]}", *logs)


def _compile(paths: Sequence[str], ending: str) -> str:
    """One after the other, stopping at the first that fails."""
    named = " ".join(quote(path) for path in paths)
    return f'for file in {named}; do {_COMPILERS[ending]} "$file" || exit 1; done'


class NothingBroken(Checker):
    key = "nothing_broken"
    name = "What worked before still works"
    description = "Tests from the version you supplied, or that failed before, were not lost."
    closes_when = "every earlier test is still there and passes"
    stage = Stage.SANDBOX
    kinds = SOFTWARE
    watches = frozenset({Watch.FILE, Watch.SUPPLIED})

    def applies(self, subject: Subject) -> bool:
        records, deliverable = subject.records, subject.deliverable
        if deliverable is None or not super().applies(subject):
            return False
        repaired = records.failed_versions.get(deliverable.id, deliverable.current_version)
        supplied = any(suffix(each.name) == ".zip" for each in records.files)
        return supplied or repaired < deliverable.current_version

    async def run(self, ctx: CheckContext) -> CheckResult:
        project = await ctx.project()
        if lost := await self._lost_tests(ctx, project):
            return failed(
                f"Tests that were there when a check failed are gone: {listed(sorted(lost))}.",
                resolution="those tests are back and pass, or a person agrees to drop them",
            )
        earlier = [
            Project.read(each.name, await ctx.bench.blobs.get(each.sha256))
            for each in ctx.records.files
            if suffix(each.name) == ".zip"
        ]
        tests = {path: each.files[path] for each in earlier for path in each.test_files}
        if not tests:
            return passed("No earlier test was lost.")
        both = Project({**project.files, **tests})
        return await _run_tests(ctx, both, ", with those you supplied among them")

    @staticmethod
    async def _lost_tests(ctx: CheckContext, project: Project) -> set[str]:
        before = ctx.records.failed_versions.get(ctx.deliverable.id)
        if before is None or before >= ctx.deliverable.current_version:
            return set()
        data = await ctx.bench.deliverables.data(ctx.records.job.id, ctx.deliverable.id, before)
        return Project.read(ctx.deliverable.filename, data).test_names - project.test_names


class UntestedPartsNamed(Checker):
    key = "untested_parts_named"
    name = "Untested parts are named"
    description = "Code that no test touches is listed, and its notes say so."
    closes_when = "each of those files has a test, or the notes say that it is untested"
    kinds = SOFTWARE
    watches = frozenset({Watch.EVERY_FILE})

    async def run(self, ctx: CheckContext) -> CheckResult:
        project = await _with_tests(ctx, await ctx.project())
        tests = "\n".join(project.text(path) for path in project.test_files)
        apart = [
            path
            for path in project.code
            if path not in project.test_files
            and PurePosixPath(path).stem not in {"__init__", "conftest", "setup", "config"}
            and not re.search(rf"\b{re.escape(PurePosixPath(path).stem)}\b", tests)
            and not re.search(r"^\s*>>> ", project.text(path), re.MULTILINE)
        ]
        version = ctx.version_of(ctx.deliverable)
        others = [
            each
            for each in ctx.records.deliverables
            if each.id != ctx.deliverable.id and ctx.records.version(each)
        ]
        notes = "\n".join([project.reading, version.note, *[await ctx.text(e) for e in others]])
        silent = [
            path
            for path in apart
            if not (
                PurePosixPath(path).name in notes
                and re.search(r"untested|not (?:been )?tested|no tests?", notes, re.IGNORECASE)
            )
        ]
        if silent:
            return failed(
                f"No test touches {listed(silent)}, and the notes do not say so.",
                text_proof("Untested", silent),
            )
        if apart:
            return passed(f"Untested, and the notes say so: {listed(apart)}.")
        return passed("Some test uses every file of code.")
