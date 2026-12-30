"""Running a project's tests so that the project cannot fake the result.

What a run prints proves nothing: any program can print "5 passed", and a `test` script in
`package.json` can be one line that does. So the tests are started by runners of our own choosing
and never by a command the project names. Each runner writes its own record to a file whose name
is made up for this run, and the count comes from that record together with the exit status.

One thing stays out of reach: code that the runner itself loads, such as a `conftest.py`, runs
inside it and could rewrite the record. The reviewer reads the test files for that reason.
"""

import json
import secrets
from collections.abc import Sequence
from dataclasses import dataclass
from shlex import quote

from lxml import etree  # ty: ignore[missing-module-member] (it is compiled)

from .opening import suffix
from .project import Project

_NODE_RUNS = (".js", ".mjs", ".cjs", ".ts", ".mts", ".cts")
_SCRIPTS = (*_NODE_RUNS, ".tsx", ".jsx")
# Our pytest is loaded before the project's folder is searched, or a `pytest.py` in it would run
# instead. The folder comes first afterwards, where `python -m pytest` puts it as well.
_START = "import os, sys, pytest; sys.path.insert(0, os.getcwd()); sys.exit(pytest.main())"
_PYTEST = f"python -P -c {quote(_START)}"
# Runners that are not installed where tests run. `node --test` cannot stand in for them: their
# tests use words that only they define.
_OTHER_RUNNERS = ("jest", "vitest", "mocha", "ava", "jasmine", "playwright", "cypress")


@dataclass(frozen=True)
class Suite:
    command: str
    report: str  # the file in the workspace that the runner writes
    files: tuple[str, ...]  # named one by one, so that no setting of the project leaves one out


@dataclass(frozen=True)
class Recorded:
    passed: frozenset[str] = frozenset()  # by name
    failed: frozenset[str] = frozenset()
    skipped: int = 0


def suites(project: Project) -> list[Suite]:
    """One run for each language the project has tests in."""
    found = []
    if python := [path for path in project.test_files if path.endswith(".py")]:
        found.append(_pytest(python))
    scripts = [path for path in project.test_files if suffix(path) in _NODE_RUNS]
    if scripts:
        report = _report()
        found.append(
            Suite(
                "node --test --test-reporter=spec --test-reporter-destination=stdout "
                f"--test-reporter=junit --test-reporter-destination={report} " + _quoted(scripts),
                report,
                tuple(scripts),
            )
        )
    documented = project.documented
    if documented and not found:
        found.append(_pytest(documented, "--doctest-modules "))
    return found


def other_runner(project: Project) -> str:
    """The test runner the project asks for, when it is one that is not installed here."""
    scripted = any(suffix(path) in _SCRIPTS for path in project.test_files)
    if not scripted or "package.json" not in project.files:
        return ""
    try:
        package = json.loads(project.files["package.json"])
        script = str(package.get("scripts", {}).get("test", ""))
        needed = {**package.get("dependencies", {}), **package.get("devDependencies", {})}
    except ValueError, AttributeError, TypeError:
        return ""
    return next((name for name in _OTHER_RUNNERS if name in script.split() or name in needed), "")


def recorded(report: bytes) -> Recorded:
    """Which tests ran and passed or not, and how many did not run, as the runner wrote it down."""
    parser = etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=False)
    try:
        cases = list(etree.fromstring(report, parser).iter("testcase"))
    except etree.XMLSyntaxError:
        return Recorded()
    passed, failed, skipped = set[str](), set[str](), 0
    for case in cases:
        name = "::".join(filter(None, (case.get("classname"), case.get("name"))))
        if case.find("skipped") is not None:
            skipped += 1
        elif case.find("failure") is not None or case.find("error") is not None:
            failed.add(name)
        else:
            passed.add(name)
    # One that went well and broke while it was cleared away is there twice.
    return Recorded(frozenset(passed - failed), frozenset(failed), skipped)


def _pytest(paths: Sequence[str], options: str = "") -> Suite:
    report = _report()
    command = f"{_PYTEST} -q -p no:cacheprovider --rootdir=. --junitxml={report} {options}"
    return Suite(command + _quoted(paths), report, tuple(paths))


def _quoted(paths: Sequence[str]) -> str:
    return " ".join(quote(f"./{path}") for path in paths)


def _report() -> str:
    return f".test-record-{secrets.token_hex(16)}.xml"
