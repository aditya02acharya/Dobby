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
from dataclasses import dataclass
from shlex import quote

from lxml import etree  # ty: ignore[missing-module-member] (it is compiled)

from .opening import suffix
from .project import Project

_NODE_RUNS = (".js", ".mjs", ".cjs", ".ts", ".mts", ".cts")
_SCRIPTS = (*_NODE_RUNS, ".tsx", ".jsx")
_NOT_PASSED = ("failure", "error", "skipped")
# Runners that are not installed where tests run. `node --test` cannot stand in for them: their
# tests use words that only they define.
_OTHER_RUNNERS = ("jest", "vitest", "mocha", "ava", "jasmine", "playwright", "cypress")


@dataclass(frozen=True)
class Suite:
    command: str
    report: str  # the file in the workspace that the runner writes


def suites(project: Project) -> list[Suite]:
    """One run for each language the project has tests in."""
    found = []
    if any(path.endswith(".py") for path in project.test_files):
        found.append(_pytest(""))
    scripts = [path for path in project.test_files if suffix(path) in _NODE_RUNS]
    if scripts:
        report = _report()
        found.append(
            Suite(
                "node --test --test-reporter=spec --test-reporter-destination=stdout "
                f"--test-reporter=junit --test-reporter-destination={report} "
                + " ".join(quote(path) for path in scripts),
                report,
            )
        )
    documented = project.documented
    if documented and not found:
        found.append(_pytest(" --doctest-modules " + " ".join(quote(path) for path in documented)))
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


def passed_tests(report: bytes) -> int:
    """Tests that ran and passed, as the runner recorded them. Zero when it recorded nothing."""
    parser = etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=False)
    try:
        root = etree.fromstring(report, parser)
    except etree.XMLSyntaxError:
        return 0
    return sum(
        not any(case.find(tag) is not None for tag in _NOT_PASSED) for case in root.iter("testcase")
    )


def _pytest(what: str) -> Suite:
    report = _report()
    return Suite(f"python -m pytest -q -p no:cacheprovider{what} --junitxml={report}", report)


def _report() -> str:
    return f".test-record-{secrets.token_hex(16)}.xml"
