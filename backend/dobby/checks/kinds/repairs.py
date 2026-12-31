"""Changed copies of what a person gave: whether the patch fits their file, what was changed, and
whether what was broken works now."""

import asyncio
import json
from collections.abc import Sequence
from dataclasses import dataclass, replace
from pathlib import PurePosixPath

from dobby.checks.context import CannotCheck, CheckContext
from dobby.checks.nature import PROGRAMS
from dobby.checks.opening import suffix
from dobby.checks.records import JobRecords, Subject
from dobby.checks.registry import (
    Checker,
    CheckResult,
    Stage,
    Watch,
    could_not_run,
    failed,
    passed,
)
from dobby.checks.trying import log_of, original_of
from dobby.checks.words import count, listed
from dobby.contract import CheckStatus, CodeChanges, Proof
from dobby.core.errors import NotFound
from dobby.deliverables.changes import BY_WORDS
from dobby.sandbox.models import ExecResult
from dobby.sandbox.patches import AFTER, BEFORE, apply, patch
from dobby.sources.material_rows import Item
from dobby.sources.projects import open_project
from dobby.sources.said import in_force
from dobby.sources.traces import Trace
from dobby.store.tables import ReproductionRow
from dobby.tools.attempts import attempt, home_of, target_of, traces_about
from dobby.tools.failures import Failure, Target, failure_of, is_same
from dobby.tools.workcopy import put_content

_MOST_RUN = 5  # different ways in which the fault was shown, the latest ones
_LONGEST_LOG = 8_000
_PATCH = "changes.patch"
NOT_RUN = "Cause found, repair not run."


def _base(subject: Subject) -> str:
    """The file id of what this is a changed copy of."""
    return (subject.deliverable.base_file_id if subject.deliverable else None) or ""


class PatchFits(Checker):
    key = "patch_fits"
    name = "The patch fits your file"
    description = "The patch was applied to the file you gave, and gave exactly this version."
    closes_when = "the patch turns your file into this version"
    stage = Stage.SANDBOX
    watches = frozenset({Watch.FILE, Watch.PROMISES})
    since = 2

    def applies(self, subject: Subject) -> bool:
        deliverable = subject.deliverable
        return deliverable is not None and (
            bool(_base(subject)) and suffix(deliverable.filename) not in BY_WORDS
        )

    async def run(self, ctx: CheckContext) -> CheckResult:
        version = ctx.version_of(ctx.deliverable)
        changes, blobs = ctx.bench.changes, ctx.bench.blobs
        await _compare(ctx)
        original = await changes.original(ctx.deliverable)
        try:
            sha = await changes.patch(ctx.records.job.id, ctx.deliverable.id, version.number)
        except NotFound:
            original = None
        if original is None:
            raise CannotCheck(
                "There is no patch, because the two versions could not be compared.",
                resolution="your file and this version can be compared",
                plain="Your file and this version could not be compared.",
            )
        async with ctx.workspace() as space:
            for side, content in ((BEFORE, original.sha256), (AFTER, version.sha256)):
                path = side if original.is_project else f"{side}/{original.name}"
                await put_content(
                    space.sandbox, blobs, space.id, path, content, is_project=original.is_project
                )
            await space.sandbox.put(space.id, _PATCH, blobs.path(sha))
            why = ""
            if blobs.path(sha).stat().st_size:
                top = await changes.top(original, version.sha256)
                home = f"{BEFORE}/{top}" if top else BEFORE
                why = await apply(space.sandbox, space.id, home, _PATCH)
            if why:
                return failed(f"git does not apply it: {why}")
            if await patch(space.sandbox, space.id, ""):
                return failed("Applied to your file, it does not give this version.")
        return passed(f"git applies it to {original.name} as you gave it.")


async def _compare(ctx: CheckContext) -> None:
    number = ctx.version_of(ctx.deliverable).number
    await ctx.bench.changes.make(ctx.deliverable.id, number)


class FilesChanged(Checker):
    """It judges nothing. It says what somebody has to look at before they take the change over."""

    key = "files_changed"
    name = "What was changed"
    description = "This version was compared with the one you gave."
    closes_when = "this version was compared with yours"
    stage = Stage.SANDBOX
    watches = frozenset({Watch.FILE, Watch.PROMISES})
    disclosed = True
    since = 2

    def applies(self, subject: Subject) -> bool:
        return bool(_base(subject))

    async def run(self, ctx: CheckContext) -> CheckResult:
        await _compare(ctx)
        number = ctx.version_of(ctx.deliverable).number
        changes = await ctx.bench.changes.read(ctx.records.job.id, ctx.deliverable.id, number)
        if not changes.files:
            original = await ctx.bench.changes.original(ctx.deliverable)
            if original and original.sha256 == ctx.version_of(ctx.deliverable).sha256:
                return passed(f"Nothing. It is {changes.against} as you gave it.")
            return passed(
                f"No words. What differs from {changes.against} is something else, such as its "
                "layout or a picture."
            )
        [first, *more] = changes.files
        by_words = suffix(ctx.deliverable.filename) in BY_WORDS
        if ctx.deliverable.repairs and not (by_words or more or first.runs_by_itself):
            return passed(_summary(changes))  # a repair opens with these very lines
        return passed(_summary(changes), _table(changes))


def _summary(changes: CodeChanges) -> str:
    by_status = {
        status: [each.path for each in changes.files if each.status == status]
        for status in ("changed", "added", "removed")
    }
    added = sum(each.added for each in changes.files)
    removed = sum(each.removed for each in changes.files)
    # It stands after the title of the deliverable: "Fares repaired: rates.py changed."
    parts = [f"{listed(paths, most=4)} {status}" for status, paths in by_status.items() if paths]
    said = f"{'; '.join(parts)}."
    if added or removed:
        said += f" {count(added, 'line')} added and {removed} taken out."
    if alone := [each.path for each in changes.files if each.runs_by_itself]:
        said += (
            f" Look at {listed(alone)} first: that runs by itself when the project is installed or "
            "tested."
        )
    return said


def _table(changes: CodeChanges) -> Proof:
    rows = [
        f"| {each.path.replace('|', '\\|')} | {each.status} | {each.added} | {each.removed} |"
        for each in changes.files[:100]
    ]
    return Proof(
        label=f"Compared with {changes.against}",
        kind="table",
        content="\n".join(
            ["| File | What | Lines added | Taken out |", "|---|---|---|---|", *rows]
        ),
    )


@dataclass(frozen=True)
class _Tried:
    """One way of showing the fault, run on the version that was given and on this one."""

    row: ReproductionRow
    before: ExecResult
    failure: Failure | None  # on the version that was given
    after: ExecResult | None = None  # not run where the fault did not show
    remaining: Failure | None = None  # on this one
    as_reported: bool = False
    changed_tests: tuple[str, ...] = ()  # of the person, where this version has them otherwise
    own: ExecResult | None = None  # on this version with those tests as they were given
    own_remaining: Failure | None = None

    @property
    def showed(self) -> bool:
        return self.failure is not None and not self.failure.why_not

    @property
    def needs(self) -> str:
        return next((each.needs for each in (self.failure, self.remaining) if each), "")

    @property
    def proofs(self) -> list[Proof]:
        made = [log_of("On your version", self.row.command, self.before)]
        if self.after is not None:
            made.append(log_of("On this version", self.row.command, self.after))
        if self.own is not None:
            made.append(log_of("On this version, with your tests", self.row.command, self.own))
        return made


class FailsThenPasses(Checker):
    """The runs that showed the fault, once more on clean copies of both versions. What a program
    of the job printed proves nothing, because it ran in a folder that the job can change."""

    key = "fails_then_passes"
    name = "It failed before and passes now"
    description = (
        "What showed the fault was run again on clean copies of your version and of this one."
    )
    closes_when = "what showed the fault on your version runs without it on this one"
    stage = Stage.SANDBOX
    watches = frozenset(
        {Watch.FILE, Watch.PROMISES, Watch.REPRODUCTIONS, Watch.SUPPLIED, Watch.BRIEF}
    )
    since = 2

    def applies(self, subject: Subject) -> bool:
        deliverable, base = subject.deliverable, _base(subject)
        if deliverable is None or not base:
            return False
        is_program = suffix(deliverable.filename) in PROGRAMS | {".zip"}
        shown = any(each.failed for each in _reproductions(subject.records, base))
        return shown or (deliverable.repairs and is_program)

    async def run(self, ctx: CheckContext) -> CheckResult:
        records, base = ctx.records, _base(ctx.subject)
        item = next((each for each in records.material if each.file.id == base), None)
        if item is None:
            raise CannotCheck(
                "The version that was repaired is no longer part of the material.",
                resolution="this is a repair of what is in the material now",
                plain="The file that was repaired was taken away since.",
                to_do="Add the file again, or accept it as it is.",
            )
        ctx.version_of(ctx.deliverable)  # there is one
        every = _reproductions(records, base)
        if showing := _different([each for each in every if each.failed]):
            tried = [await self._try(ctx, item, each) for each in showing]
            result = _verdict(tried, item)
            is_proved = result.status == CheckStatus.PASSED
            if is_proved and (again := await _reported_since(ctx, item, showing)):
                return failed(
                    f"{again.name}, says that it stopped with {again.trace.exception}. That came "
                    "after this version was made, and nothing was changed or tried since.",
                    resolution="what it shows was seen on your version and does not show on a new "
                    "one",
                    plain=f"{again.name.partition(', ')[2]} shows an error that came after this "
                    "version, and nothing was changed since.",
                    to_do="Tell Dobby to repair that one too.",
                )
            if is_proved and await _told_again(ctx, item, tried):
                return failed(
                    "The person showed the same error again after this version, and nothing was "
                    "changed since. Here it does not show on this version.",
                    *result.proofs,
                    resolution="a new version was made for it, or you agree that this one is right",
                    plain="You showed the same error again, and nothing was changed since. Here it "
                    "does not show on this version.",
                    to_do="Look whether this version is the one that ran. If it is, tell Dobby how "
                    "you ran it.",
                )
            return result
        if needs := _needed(every, item):
            return _not_run(needs, every, await _usual_command(ctx, item))
        if every:
            return replace(
                could_not_run(
                    "The fault never showed on your version here, so nothing proves the repair.",
                    resolution="what goes wrong has been seen on your version, and not on this one",
                    plain="The fault did not show here, so nothing proves the repair.",
                    to_do="Try it where it failed, and accept it if it works.",
                ),
                shows="The fault did not show here, so nothing proves the repair.",
            )
        return failed(
            "Nobody saw the fault before repairing it, so nothing shows that it is gone.",
            resolution="the fault has been seen on your version and does not show on this one",
            plain="Nobody made the fault happen before repairing it, so nothing shows it is gone.",
            to_do="Try it where it failed, and accept it if it works.",
        )

    @staticmethod
    async def _try(ctx: CheckContext, item: Item, row: ReproductionRow) -> _Tried:
        bench, items = ctx.bench, ctx.records.material
        folder, paths = await home_of(bench.blobs, item)
        target = target_of(item, items, paths, row.files)
        reported = await _reported(ctx, target)
        space = f"{ctx.check_id}-{row.id}"

        async def on(sha256: str, tests: Sequence[dict[str, str]] = ()) -> ExecResult:
            return await attempt(
                bench.sandbox, bench.blobs, space, items, folder, row.command,
                [*tests, *row.files], instead={item.file.id: sha256},
            )  # fmt: skip

        before = await on(item.file.sha256)
        failure = failure_of(before, target, reported)
        tried = _Tried(row, before, failure)
        if not tried.showed or failure is None:
            return tried
        changed = ctx.version_of(ctx.deliverable).sha256
        after = await on(changed)
        tried = replace(
            tried,
            after=after,
            remaining=failure_of(after, target, reported),
            as_reported=any(is_same(failure, each, target) for each in reported),
        )
        if tried.remaining or not (tests := await _changed_tests(ctx)):
            return tried
        own = await on(changed, tests)
        return replace(
            tried,
            changed_tests=tuple(test["path"] for test in tests),
            own=own,
            own_remaining=failure_of(own, target, reported),
        )


async def _changed_tests(ctx: CheckContext) -> list[dict[str, str]]:
    """Tests of the person that this version lacks or has in other words. A test that is skipped
    or expects the fault passes as well."""
    original, project = await original_of(ctx), await ctx.project()
    if original is None or len(original.files) == 1:
        return []
    return [
        {"path": path, "text": original.text(path)}
        for path in original.test_files
        if project.files.get(path) != original.files[path]
    ]


async def _reported(ctx: CheckContext, target: Target) -> Sequence[Trace]:
    records = ctx.records
    written = [records.job.request, *(each.text for each in records.instructions)]
    return await traces_about(ctx.bench.blobs, written, records.material, target)


@dataclass(frozen=True)
class _Again:
    name: str  # of the material that says so
    trace: Trace


async def _reported_since(
    ctx: CheckContext, item: Item, showing: Sequence[ReproductionRow]
) -> _Again | None:
    """A trace that was handed over after this version, when the runs are all from before it. What
    they prove is not what the person asked for last."""
    records, made_at = ctx.records, ctx.version_of(ctx.deliverable).created_at
    _, paths = await home_of(ctx.bench.blobs, item)
    target = target_of(item, records.material, paths, [])
    tried_at = max(each.created_at for each in showing)
    for each in reversed(records.material):
        if each.row.added_at > max(made_at, tried_at) and (
            traces := await traces_about(ctx.bench.blobs, [], [each], target)
        ):
            return _Again(f"{each.letter}, {each.name}", traces[-1])
    return None


async def _told_again(ctx: CheckContext, item: Item, tried: Sequence[_Tried]) -> bool:
    """Whether an instruction that is younger than this version shows a fault that it was made for,
    and that was shown before or is said of the result of an earlier round. What runs here cannot
    settle that: the person runs it somewhere else."""
    records, made_at = ctx.records, ctx.version_of(ctx.deliverable).created_at
    later = [each for each in in_force(records.instructions) if each.at > made_at]
    if not later:
        return False
    letters = {letter for each in later for letter in each.materials_added}
    _, paths = await home_of(ctx.bench.blobs, item)
    target = target_of(item, records.material, paths, [])

    async def is_shown(written: Sequence[str], brought: Sequence[Item]) -> bool:
        shown = await traces_about(ctx.bench.blobs, written, brought, target)
        mended = [each.failure for each in tried if each.failure]
        return any(is_same(failure, trace, target) for failure in mended for trace in shown)

    brought = [each for each in records.material if each.letter in letters]
    if not await is_shown([each.text for each in later], brought):
        return False
    if made_at < records.opened_at:
        return True
    earlier = [each.text for each in in_force(records.instructions) if each.at <= made_at]
    there = [each for each in records.material if each.row.added_at <= made_at]
    return await is_shown([records.job.request, *earlier], there)


def _reproductions(records: JobRecords, file_id: str) -> list[ReproductionRow]:
    return [
        each
        for each in records.reproductions
        if each.file_id == file_id and not records.is_left_behind(each.created_at)
    ]


def _different(rows: Sequence[ReproductionRow]) -> list[ReproductionRow]:
    """The same command with the same tests shows the same thing."""
    by_content = {(each.command, json.dumps(each.files, sort_keys=True)): each for each in rows}
    return list(by_content.values())[-_MOST_RUN:]


def _verdict(tried: Sequence[_Tried], item: Item) -> CheckResult:
    proofs = [proof for each in tried for proof in each.proofs]
    if still := next((each.remaining for each in tried if each.remaining and not each.needs), None):
        return failed(
            f"It still fails, with {still.words()}: {still.message or 'see the log'}",
            *proofs,
            resolution="the same command runs without that failure",
            plain=f"The repaired version still fails with {still.words()}.",
        )
    if hidden := next((each for each in tried if each.own_remaining), None):
        return failed(
            f"It passes only because {listed(hidden.changed_tests)} changed. With your own tests "
            f"it still fails: {hidden.own_remaining.words() if hidden.own_remaining else ''}.",
            *proofs,
            resolution="it passes with your own tests, or you agree that those were wrong",
            plain="It passes only because your own tests were changed, and with yours it still "
            "fails.",
            to_do="Tell Dobby to keep your tests, or accept it if they were wrong.",
        )
    if needs := next((each.needs for each in tried if each.needs), ""):
        return _not_run([needs], [each.row for each in tried], "")
    if not all(each.showed for each in tried):
        return could_not_run(
            "What showed the fault on your version did not show it when it was run once more.",
            *proofs,
            resolution="the fault shows on your version every time",
            plain="The fault shows only sometimes, so nobody knows whether it is gone.",
            to_do="Try it where it failed, and accept it if it works.",
        )
    # What the person saw says more than a test that was written for it, and the last of it most.
    best = next((each for each in reversed(tried) if each.as_reported), None)
    if best is None or best.failure is None:
        said = "A test fails on your version and passes on this one."
    else:
        words = best.failure.words(with_file=item.is_archive)
        said = f"It failed before with {words} and passes now."
    return replace(passed(said, *proofs), shows=said)


def _needed(rows: Sequence[ReproductionRow], item: Item) -> list[str]:
    """What is not here, from the attempts, or from the project itself when nobody tried."""
    for row in reversed(rows):
        added = [str(file["path"]) for file in row.files]
        target = Target(paths=[], added=added, not_here=item.receipt.not_runnable)
        run = ExecResult(run_id="", exit_code=1, stdout=row.output, stderr="")
        if (found := failure_of(run, target, [])) and found.needs:
            return [found.needs]
    return [] if rows else item.receipt.not_runnable


def _not_run(lacks: Sequence[str], rows: Sequence[ReproductionRow], usual: str) -> CheckResult:
    needs = listed(lacks, most=3)
    command = rows[-1].command if rows else usual
    added = [str(file["path"]) for file in rows[-1].files] if rows else []
    lines = ["git apply changes.patch", command]
    if added:
        lines.insert(1, f"# add {listed(added)}: see the test below")
    tests = [
        Proof(label=str(file["path"]), kind="log", content=str(file["text"])[:_LONGEST_LOG])
        for file in (rows[-1].files if rows else [])
    ]
    are = "is" if len(lacks) == 1 else "are"
    return replace(
        could_not_run(
            f"It needs {needs}, which {are} not here, so the repair was not run.",
            Proof(label="To run it yourself", kind="log", content="\n".join(lines)),
            *tests,
            resolution=f"somebody has run “{command}” where {needs} {are} installed",
            lacks=lacks,
        ),
        shows=f"{NOT_RUN} It needs {needs}, which {are} not here.",
    )


async def _usual_command(ctx: CheckContext, item: Item) -> str:
    if not item.is_archive:
        return f"python {item.name}" if suffix(item.name) == ".py" else item.name
    project = await asyncio.to_thread(open_project, ctx.bench.blobs.path(item.file.sha256))
    names = [PurePosixPath(each.path).name for each in project.members]
    return "npm test" if "package.json" in names else "python -m pytest"
