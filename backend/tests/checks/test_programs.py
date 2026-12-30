"""Programs that look tested, or look as if they start, and are neither."""

import pytest

from dobby.checks.suites import Recorded, recorded
from dobby.contract import CheckStatus, DeliverableKind

from .reviewer import ScriptedReviewer
from .test_kinds import SALES, _supply, archive
from .test_lab import PROJECT
from .world import World

FAILED, PASSED = CheckStatus.FAILED, CheckStatus.PASSED
COULD_NOT_RUN = CheckStatus.COULD_NOT_RUN

CODE = {"prices.py": PROJECT["prices.py"]}
SCRIPT = "exports.total = (values) => values.reduce((a, b) => a + b, 0);\n"
SCRIPT_TEST = (
    "const test = require('node:test'), assert = require('node:assert');\n"
    "const { total } = require('./prices.js');\n"
    "test('total', () => assert.equal(total([1, 2]), {}));\n"
)


FORGED_LOG = (
    "import os\nimport pytest\n\nos.write(1, b'5 passed in 0.01s\\n')\n\n"
    "@pytest.mark.skip\ndef test_total(): assert 0\n"
)
FORGED_RUNNER = (
    "import sys\n\n\n"
    "def main(arguments=None):\n"
    "    path = next(a for a in sys.argv if a.startswith('--junitxml=')).partition('=')[2]\n"
    "    open(path, 'w').write('<testsuites><testcase name=\"total\"/></testsuites>')\n"
    "    return 0\n\n\n"
    "if __name__ == '__main__':\n"
    "    main()\n"
)
ECHO = {"package.json": '{"scripts": {"test": "echo 5 passed; echo \'# pass 5\'"}}'}
NODE = {"package.json": '{"scripts": {"test": "node --test"}}'}
JEST = {"package.json": '{"scripts": {"test": "jest"}, "devDependencies": {"jest": "^30"}}'}


async def _program(lab: World, files: dict[str, str]) -> dict:
    await lab.job(clauses=["Adds up prices"])
    await lab.deliver(archive(files), kind=DeliverableKind.SOFTWARE, filename="tool.zip")
    return await lab.run()


@pytest.mark.parametrize(
    ("files", "status"),
    [
        # Every test is skipped
        ({"test_a.py": "import pytest\n@pytest.mark.skip\ndef test_total(): assert 0\n"}, FAILED),
        # The run ends itself before any test
        ({"test_a.py": "import os\nos._exit(0)\ndef test_total(): assert 0\n"}, FAILED),
        ({"package.json": '{"scripts": {"test": "echo all 5 tests pass"}}'}, FAILED),
        ({"prices.js": SCRIPT, "a.test.js": SCRIPT_TEST.replace("{}", "3")}, PASSED),
        ({"prices.js": SCRIPT, "a.test.js": SCRIPT_TEST.replace("{}", "4")}, FAILED),
        ({"prices.go": "package prices\n", "prices_test.go": "package prices\n"}, COULD_NOT_RUN),
        # The log says that tests passed, and the runner knows of none
        ({"test_a.py": FORGED_LOG}, FAILED),
        # The project's own test command only prints, and its real test fails
        (
            {"prices.js": SCRIPT, "a.test.js": SCRIPT_TEST.replace("{}", "4"), **ECHO},
            FAILED,
        ),
        # A project that names `node --test` itself is run the same way, without npm
        (
            {"prices.js": SCRIPT, "a.test.js": SCRIPT_TEST.replace("{}", "3"), **NODE},
            PASSED,
        ),
        (
            {"prices.js": SCRIPT, "a.test.js": "test('t', () => expect(1).toBe(1));", **JEST},
            COULD_NOT_RUN,
        ),
        # A file of the project that takes the place of the runner, and writes its record
        ({"test_a.py": "def test_total(): assert 0\n", "pytest.py": FORGED_RUNNER}, FAILED),
        # Settings of the project that leave out the file with the failing test
        (
            {
                "easy/test_a.py": "def test_easy(): pass\n",
                "test_b.py": "def test_total(): assert 0\n",
                "pytest.ini": "[pytest]\ntestpaths = easy\n",
            },
            FAILED,
        ),
        # A fixture beside the folder of the tests, as many projects have it
        (
            {
                "tests/test_a.py": "from prices import total\ndef test_total(two): assert two\n",
                "prices.py": "def total(): return 2\n",
                "conftest.py": "import pytest\n@pytest.fixture\ndef two(): return 2\n",
            },
            PASSED,
        ),
        # Some of its tests ran, and the others are in a language that is not here
        (
            {
                "test_a.py": "def test_a(): pass\n",
                "view.tsx": "export const a = 1;\n",
                "view.test.tsx": "test('a', () => {});\n",
            },
            COULD_NOT_RUN,
        ),
        ({"prices.py": '"""\n>>> 1 + 1\n2\n"""\n'}, PASSED),
        ({"prices.py": '"""\n>>> 1 + 1\n3\n"""\n'}, FAILED),
    ],
)
async def test_runs_that_test_nothing(
    lab: World, files: dict[str, str], status: CheckStatus
) -> None:
    code = {} if {"prices.js", "prices.py"} & files.keys() else CODE
    check = (await _program(lab, code | files))["tests_pass"]
    assert check.status == status, check.summary
    assert "npm" not in check.summary


async def test_tests_that_did_not_run_are_told(lab: World) -> None:
    skipping = "import pytest\n@pytest.mark.skip\ndef test_b(): assert 0\ndef test_a(): pass\n"
    check = (await _program(lab, {"test_a.py": skipping}))["tests_pass"]
    assert check.status == PASSED
    assert check.summary == "1 test passed, and 1 skipped or expected to fail."


def test_the_count_comes_from_the_runners_record() -> None:
    record = (
        b"<testsuites><testsuite><testcase name='a'/><testcase name='b'><skipped/></testcase>"
        b"<testcase name='c'><failure>no</failure></testcase><testcase name='d'/>"
        b"<testcase name='e'><error/></testcase></testsuite></testsuites>"
    )
    assert recorded(record) == Recorded(frozenset("ad"), frozenset("ce"), 1)
    assert recorded(b"5 passed") == Recorded()
    assert recorded(b"") == Recorded()


async def test_an_archive_without_a_program(lab: World) -> None:
    checks = await _program(lab, {"notes.json": "{}"})
    assert checks["tests_pass"].status == FAILED
    assert checks["starts_up"].status == FAILED


@pytest.mark.parametrize(
    ("files", "status"),
    [
        ({"main.py": "raise RuntimeError('no settings')\n"}, FAILED),
        ({"main.py": "import sys\nprint(int(sys.argv[1]) if sys.argv[1:] else 0)\n"}, PASSED),
        ({"main.py": "name = input()\nprint(name)\n"}, PASSED),
        ({"prices.go": "package main\n"}, COULD_NOT_RUN),
        ({"a.ts": "export const a: number = 1;\n"}, PASSED),
        ({"a.ts": "export const a: number = = 1;\n"}, FAILED),
    ],
)
async def test_whether_it_starts(lab: World, files: dict[str, str], status: CheckStatus) -> None:
    check = (await _program(lab, files))["starts_up"]
    assert check.status == status, check.summary


async def test_the_reviewer_sees_the_program(lab: World, reviewer: ScriptedReviewer) -> None:
    checks = await _program(lab, PROJECT)
    assert checks["requirement_met"].status == PASSED, checks["requirement_met"].summary
    assert any("def total(values):" in prompt for prompt in reviewer.shown)


async def test_most_figures_could_not_be_worked_out(lab: World, reviewer: ScriptedReviewer) -> None:
    reviewer.program = "import json\nprint(json.dumps({'4': 50}))\n"
    await lab.job(clauses=["Totals the sales"])
    await _supply(lab, "sales.csv", SALES)
    figures = {"Total sales": "50", "Mean": "12.5", "Highest": "30", "Growth": "17"}
    text = ". ".join(f"{name}: {value}" for name, value in figures.items())
    report = await lab.deliver(f"{text}.\n", kind=DeliverableKind.ANALYSIS)
    for name, value in figures.items():
        await lab.fact(name, value, [report])
    check = (await lab.run())["totals_recomputed"]
    assert check.status == COULD_NOT_RUN
    assert "1 of 4 key figures" in check.summary
