"""Code: whether it runs, does its job, and still does what it did before."""

import re
from dataclasses import replace
from pathlib import PurePosixPath

from dobby.checks.context import CheckContext
from dobby.checks.opening import suffix
from dobby.checks.project import Project
from dobby.checks.records import JobRecords, Subject
from dobby.checks.registry import Checker, CheckResult, Stage, Watch, could_not_run, failed, passed
from dobby.checks.suites import other_runner, suites
from dobby.checks.trying import TestRun, endings, original_of, tests_of
from dobby.checks.words import count, listed
from dobby.contract import DeliverableKind
from dobby.sources.material_rows import Item
from dobby.store.tables import DeliverableRow

from .every_file import text_proof

SOFTWARE = frozenset({DeliverableKind.SOFTWARE})
PATCHES = frozenset({".patch", ".diff"})
_RULES_WITH_A_BASE = 2


def _of_tests(run: TestRun, before: TestRun | None, note: str = "") -> CheckResult:
    """`before` is the run on the version it was made from. A test that failed there as well is no
    fault of the change."""
    if run.needs:
        return could_not_run(
            f"The tests need {run.needs}, which is not installed where they run.",
            *run.logs,
            resolution=f"the tests have run somewhere that has {run.needs}",
            lacks=[run.needs],
        )
    said = f"{count(len(run.passed), 'test')} passed{note}"
    said += f", and {run.skipped} skipped or expected to fail" if run.skipped else ""
    if run.problem:
        as_before = before is not None and run.failed and run.failed <= before.failed
        if not as_before:
            return failed(f"Tests fail: {run.problem}", *run.logs)
        names = listed(sorted(name.rpartition("::")[2] for name in run.failed), most=3)
        if not run.passed:
            return could_not_run(
                f"None of its tests passes here, and on your version none did either: {names}.",
                *run.logs,
                resolution="its tests have run where they passed before",
                plain="Its tests fail here, and they fail on your version too.",
            )
        return passed(f"{said}. {names} failed on your version too.", *run.logs)
    if run.unrecorded:
        return failed(
            "The test run ended well, and its runner recorded no test that passed.",
            *run.logs,
            resolution="there are tests that run and pass, and none that is only skipped",
            plain="None of its tests was really run, so nothing shows that it does its job.",
        )
    if run.left:
        return could_not_run(
            f"{said}. Those in {listed(endings(run.left))} files cannot run here.",
            *run.logs,
            resolution="those tests have run where their language is installed",
            plain="Some of its tests cannot run here.",
        )
    return passed(f"{said}.", *run.logs)


def _other_runner(project: Project) -> CheckResult | None:
    runner = other_runner(project)
    if not runner:
        return None
    return could_not_run(
        f"Its tests are written for {runner}, which is not installed where they run.",
        resolution=f"its tests have run somewhere that has {runner}",
        lacks=[runner],
    )


class OfPrograms(Checker):
    kinds = SOFTWARE

    def applies(self, subject: Subject) -> bool:
        """A patch is tried where it belongs, on what it was made for: see `repairs.py`."""
        deliverable = subject.deliverable
        return super().applies(subject) and (
            deliverable is None or suffix(deliverable.filename) not in PATCHES
        )


class TestsPass(OfPrograms):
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
            return without_code(ctx, project)
        original = await original_of(ctx)
        if not suites(project):
            if project.test_files:
                return could_not_run(
                    f"Its tests are {listed(endings(project.test_files))} files, and nothing here "
                    "runs those.",
                    resolution="its tests have run where that language is installed",
                    plain="Its tests cannot run here.",
                )
            if original is not None and not suites(original):
                return replace(
                    passed("You gave it without tests, and it still has none."),
                    not_tried=[
                        "It has no tests of its own, so nothing shows that all else still works."
                    ],
                )
            alone = "It has no tests, so nothing shows that it does its job."
            return failed(alone, plain=alone, to_do="Tell Dobby to write some, or try it yourself.")
        if stopped := _other_runner(project):
            return stopped
        run = await tests_of(ctx, project)
        before = await tests_of(ctx, original) if original is not None and run.problem else None
        return _of_tests(run, before)


def without_code(ctx: CheckContext, project: Project) -> CheckResult:
    if project.start_page:
        return passed("It is a page without programs beside it. A browser tries that.")
    if ctx.subject.has_words:
        return passed("It is a text, and has no code to test.")
    nothing = "There is no program in it."
    return failed(nothing, resolution="the program is in the file", plain=nothing)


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


class NothingBroken(OfPrograms):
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
        if repaired < deliverable.current_version:
            return True
        return bool(_earlier(records, deliverable))

    async def run(self, ctx: CheckContext) -> CheckResult:
        project = await ctx.project()
        if lost := await self._lost_tests(ctx, project):
            return failed(
                f"Tests that were there when a check failed are gone: {listed(sorted(lost))}.",
                resolution="those tests are back and pass, or a person agrees to drop them",
                plain="Tests that failed were taken out instead of put right.",
                to_do="Tell Dobby to bring them back, or accept it without.",
            )
        original = await original_of(ctx)
        earlier = [original] if original else await self._supplied(ctx)
        tests = {path: each.files[path] for each in earlier for path in each.test_files}
        if not tests:
            return passed("No earlier test was lost.")
        both = Project({**project.files, **tests})
        if stopped := _other_runner(both):
            return stopped
        run = await tests_of(ctx, both)
        before = await tests_of(ctx, original) if original and run.problem else None
        return _of_tests(run, before, ", with those you supplied among them")

    @staticmethod
    async def _supplied(ctx: CheckContext) -> list[Project]:
        return [
            Project.read(each.name, await ctx.bench.blobs.get(each.file.sha256))
            for each in _earlier(ctx.records, ctx.deliverable)
        ]

    @staticmethod
    async def _lost_tests(ctx: CheckContext, project: Project) -> set[str]:
        before = ctx.records.failed_versions.get(ctx.deliverable.id)
        if before is None or before >= ctx.deliverable.current_version:
            return set()
        data = await ctx.bench.deliverables.data(ctx.records.job.id, ctx.deliverable.id, before)
        return Project.read(ctx.deliverable.filename, data).test_names - project.test_names


def _earlier(records: JobRecords, deliverable: DeliverableRow) -> list[Item]:
    """The project whose tests have to go on passing: the one it was made from. Under the first
    rules nothing said which that was, so every project that was handed over counted."""
    projects = [each for each in records.material if each.is_archive]
    if records.job.rules_version < _RULES_WITH_A_BASE:
        return projects
    return [each for each in projects if each.file.id == deliverable.base_file_id]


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
        if original := await original_of(ctx):
            # Nobody asked for tests of what was there already, and the change has a check itself.
            apart = [path for path in apart if path not in original.files]
            if not apart:
                return passed("No file of code was added to yours without a test.")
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
                plain=f"{listed(silent)} was never tested, and the notes do not say so.",
            )
        if apart:
            return passed(f"Untested, and the notes say so: {listed(apart)}.")
        return passed("Some test uses every file of code.")
