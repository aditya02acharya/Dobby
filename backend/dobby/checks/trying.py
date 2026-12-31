"""Trying a project in a clean place: putting it there, and running its tests once for every check
that wants to know. A changed copy is held against the version it was made from."""

import asyncio
import io
import zipfile
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from dobby.contract import Proof
from dobby.core.canonical import sha256
from dobby.sandbox.errors import SandboxFileMissing
from dobby.sandbox.models import ExecResult
from dobby.sources.extraction.needed import package_of
from dobby.sources.projects import cleaned
from dobby.tools.failures import NO_MODULE
from dobby.tools.workspace import SUPPLIED

from .context import CannotCheck, CheckContext, Workspace
from .opening import suffix
from .project import Project
from .suites import Recorded, Suite, recorded, suites

HOME = "project"  # the folder of the workspace in which it is tried
_TEST_SECONDS = 300
# What one upload may hold is limited. Material beyond this goes there file by file.
_MOST_IN_ONE = 100 * 1024**2  # bytes, and with a project of the same size still below the limit
_MOST_FILES_IN_ONE = 5_000


@dataclass(frozen=True)
class TestRun:
    __test__ = False

    logs: tuple[Proof, ...] = ()
    passed: frozenset[str] = frozenset()  # tests by name, as their runner wrote them down
    failed: frozenset[str] = frozenset()
    skipped: int = 0
    needs: str = ""  # a package that is not installed where they ran
    problem: str = ""  # why a run did not end well, in the words of the runner
    unrecorded: bool = False  # it ended well, and no test passed
    left: tuple[str, ...] = ()  # files with tests that nothing here runs


async def put_project(space: Workspace, ctx: CheckContext, project: Project) -> None:
    """In one piece, with the supplied files beside it unless it brings its own."""
    files = dict(project.files)
    room, apart = _MOST_IN_ONE, dict[str, Path]()
    for item in ctx.records.material:
        if item.name in project.files:
            continue
        path = ctx.bench.blobs.path(item.file.sha256)
        places = [
            place for place in (item.name, f"{SUPPLIED}/{item.name}") if place not in project.files
        ]
        room -= len(places) * item.file.size_bytes
        if room < 0 or len(files) + len(places) > _MOST_FILES_IN_ONE:
            apart |= dict.fromkeys(places, path)
        else:
            files |= dict.fromkeys(places, await ctx.bench.blobs.get(item.file.sha256))
    archive = await asyncio.to_thread(_packed, files)
    await space.sandbox.put_archive(space.id, HOME, archive)
    for place, path in apart.items():
        await space.sandbox.put(space.id, f"{HOME}/{place}", path)


def _packed(files: Mapping[str, bytes]) -> bytes:
    """Not compressed, because it only goes to the next container."""
    written = io.BytesIO()
    with zipfile.ZipFile(written, "w", zipfile.ZIP_STORED) as archive:
        for path, content in files.items():
            archive.writestr(path, content)
    return written.getvalue()


async def run_in(space: Workspace, command: str, seconds: int) -> ExecResult:
    return await space.sandbox.exec(space.id, ["bash", "-c", command], cwd=HOME, timeout=seconds)


def log_of(label: str, command: str, run: ExecResult) -> Proof:
    said = "\n".join(part.strip() for part in (run.stdout, run.stderr) if part.strip())
    return Proof(
        label=label, kind="log", content=f"$ {command}\n{said[-8000:]}\n(exit {run.exit_code})"
    )


def missing_package(run: ExecResult, project: Project) -> str:
    """A package the sandbox does not have. That says nothing about the project."""
    found = NO_MODULE.search(run.stdout + run.stderr)
    name = (found[1] or found[2]).split(".")[0] if found else ""
    own = {PurePosixPath(path).parts[0].removesuffix(".py") for path in project.files}
    return "" if name in own else package_of(name)


async def original_of(ctx: CheckContext) -> Project | None:
    """What the person gave, when this is a changed copy of it. Kept for the round."""
    deliverable = ctx.deliverable
    original = await ctx.bench.changes.original(deliverable)
    if original is None:
        return None
    path = ctx.bench.blobs.path(original.sha256)

    def read() -> Project:
        if original.is_project:
            return Project.read(original.name, cleaned(path))
        # Under the name of the copy, so that both can be told apart by their content alone.
        return Project({deliverable.filename: path.read_bytes()})

    async def opened() -> Project:
        try:
            return await asyncio.to_thread(read)
        except (ValueError, zipfile.BadZipFile) as error:
            raise CannotCheck(f"The version you gave cannot be opened: {error}") from error

    return await ctx.round.once(("original", original.sha256, deliverable.filename), opened)


async def tests_of(ctx: CheckContext, project: Project) -> TestRun:
    """The same files are tested once in a round, whichever checks want to know."""
    content = sorted((path, sha256(data)) for path, data in project.files.items())
    return await ctx.round.once(("tests", *content), lambda: _run(ctx, project))


async def _run(ctx: CheckContext, project: Project) -> TestRun:
    logs: list[Proof] = []
    passed, failed, tried = set[str](), set[str](), set[str]()
    skipped, problem, unrecorded = 0, "", False
    async with ctx.workspace() as space:
        await put_project(space, ctx, project)
        for each in suites(project):
            run = await run_in(space, each.command, _TEST_SECONDS)
            logs.append(log_of("Test run", each.command, run))
            if not run.ok and (package := missing_package(run, project)):
                return TestRun(tuple(logs), needs=package)
            found = await _record_of(space, each)
            passed |= found.passed
            failed |= found.failed
            skipped += found.skipped
            if run.ok:
                tried |= set(each.files)
                unrecorded |= not found.passed
            else:
                problem = problem or _why(run)
    left = tuple(path for path in project.test_files if path not in tried and not problem)
    return TestRun(
        tuple(logs),
        frozenset(passed),
        frozenset(failed),
        skipped,
        problem=problem,
        unrecorded=unrecorded,
        left=left,
    )


def _why(run: ExecResult) -> str:
    if run.timed_out:
        return "they took longer than five minutes"
    if run.too_many_processes:
        return "they had too many processes at once for the sandbox"
    last = [line for line in (run.stdout + run.stderr).strip().splitlines() if line.strip()]
    return (last or ["no output"])[-1].strip()[:300]


async def _record_of(space: Workspace, suite: Suite) -> Recorded:
    """What the runner itself wrote down, and not what was printed."""
    try:
        return recorded(await space.sandbox.get(space.id, f"{HOME}/{suite.report}"))
    except SandboxFileMissing:
        return Recorded()


def endings(paths: Sequence[str]) -> list[str]:
    return sorted({suffix(path) for path in paths})
