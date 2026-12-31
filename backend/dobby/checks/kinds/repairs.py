"""Changed copies of what a person gave: whether the patch fits their file, and what was changed."""

from dobby.checks.context import CannotCheck, CheckContext
from dobby.checks.opening import suffix
from dobby.checks.records import Subject
from dobby.checks.registry import Checker, CheckResult, Stage, Watch, failed, passed
from dobby.checks.words import count, listed
from dobby.contract import CodeChanges, Proof
from dobby.core.errors import NotFound
from dobby.deliverables.changes import BY_WORDS
from dobby.sandbox.patches import AFTER, BEFORE, apply, patch
from dobby.tools.workcopy import put_content

_PATCH = "changes.patch"
NOT_RUN = "Cause found, repair not run."


def base_of(subject: Subject) -> str:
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
            bool(base_of(subject)) and suffix(deliverable.filename) not in BY_WORDS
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
        return bool(base_of(subject))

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
