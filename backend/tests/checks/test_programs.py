"""Programs that look tested, or look as if they start, and are neither."""

import pytest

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
    ],
)
async def test_runs_that_test_nothing(
    lab: World, files: dict[str, str], status: CheckStatus
) -> None:
    code = {} if "prices.js" in files else CODE
    check = (await _program(lab, code | files))["tests_pass"]
    assert check.status == status, check.summary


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
