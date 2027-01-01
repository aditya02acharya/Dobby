"""Checks that run something, in the real sandbox."""

import pytest

from dobby.checks.kinds.analysis import _same
from dobby.checks.kinds.designs import _targets_not_found
from dobby.contract import CheckStatus, DeliverableKind, JobStatus
from dobby.evidence.figures import figures
from dobby.sandbox.browser_models import BrowseResult, StepResult, Viewport, Visit
from tests.support import documents

from .reviewer import ScriptedReviewer
from .test_kinds import COSTS, SALES, _supply, archive
from .world import World, workbook

FAILED, PASSED, COULD_NOT_RUN = (
    CheckStatus.FAILED,
    CheckStatus.PASSED,
    CheckStatus.COULD_NOT_RUN,
)


async def test_without_a_sandbox_nothing_passes_by_default(world: World) -> None:
    await world.job(clauses=["Adds up the costs"])
    await world.deliver(workbook(COSTS), kind=DeliverableKind.SPREADSHEET, filename="costs.xlsx")
    checks = await world.run()
    for key in ("no_formula_errors", "inputs_drive_results", "totals_reconcile"):
        assert checks[key].status == COULD_NOT_RUN
        assert "sandbox" in checks[key].summary.lower()
    outcome = await world.decide()
    assert outcome.status == JobStatus.PARTIAL


# --- Spreadsheets -----------------------------------------------------------------------


async def _workbook(lab: World, **changes: object) -> dict:
    await lab.job(clauses=["Adds up the costs"])
    await lab.deliver(
        workbook(COSTS | changes),
        kind=DeliverableKind.SPREADSHEET,
        filename="costs.xlsx",
    )
    return await lab.run()


async def test_a_sound_workbook(lab: World) -> None:
    checks = await _workbook(lab)
    for key in ("no_formula_errors", "inputs_drive_results", "totals_reconcile"):
        assert checks[key].status == PASSED, checks[key].summary
    assert "4 formulas" in checks["no_formula_errors"].summary
    assert "1 total" in checks["totals_reconcile"].summary


async def test_a_formula_that_ends_in_an_error(lab: World) -> None:
    check = (await _workbook(lab, D3="=B3/0"))["no_formula_errors"]
    assert check.status == FAILED
    assert "#DIV/0!" in check.summary


async def test_a_total_that_leaves_a_row_out(lab: World) -> None:
    check = (await _workbook(lab, D5="=SUM(D2:D3)"))["totals_reconcile"]
    assert check.status == FAILED
    assert "800" in check.summary
    assert "920" in check.summary


async def test_a_total_that_was_typed_in(lab: World) -> None:
    typed = {"D2": 200, "D3": 600, "D4": 120, "D5": 920}
    check = (await _workbook(lab, **typed))["inputs_drive_results"]
    assert check.status == FAILED
    assert "the results were typed in" in check.summary


async def test_an_input_that_drives_nothing(lab: World) -> None:
    formulas = {f"D{row}": f"=B{row}*C{row}*0" for row in (2, 3, 4)}
    check = (await _workbook(lab, **formulas))["inputs_drive_results"]
    assert check.status == FAILED
    assert "moves no formula" in check.summary


async def test_a_grant_at_its_maximum_still_drives_the_result(lab: World) -> None:
    """20 % of 41,900 is over the maximum of 8,000: only a lower share changes what is paid."""
    capped = {"B2": 0.2, "D2": "=MIN(41900*B2,8000)", "B3": 9000, "D3": "=MIN(6000*C3,B3)", "C3": 1}
    check = (await _workbook(lab, **capped))["inputs_drive_results"]
    assert check.status == PASSED, check.summary


# --- Documents -------------------------------------------------------------------------------


async def test_a_report_is_complete_after_its_pages_were_seen(lab: World) -> None:
    await lab.job("Recommend a supplier.", clauses=["Names one supplier"])
    await lab.deliver("# Offer\n\nWe recommend the first supplier because it is cheaper.\n")
    outcome = await lab.decide()
    assert outcome.status == JobStatus.COMPLETE, outcome.gaps
    check = (await lab.now())["pages_reopened"]
    assert check.proofs[0].page == 1
    assert "1 page rendered" in check.summary


# --- Slides ----------------------------------------------------------------------------------

DECK = """# Which supplier should we choose?

The first supplier delivers three weeks sooner.

Notes: Say hello and give the answer at once.

---

# The first supplier delivers sooner

```chart
type: column
title: Weeks to deliver
unit: weeks
Supplier, Weeks
First, 4
Second, 7
```

Notes: Point at the difference.

---

# What happens next

- Sign the first offer
- Tell the second supplier

Notes: Ask for a decision.
"""


async def test_a_deck_written_as_text(lab: World) -> None:
    """The checks look at the presentation that is made from it."""
    await lab.job("Make a deck with speaker notes.", clauses=["Names one supplier"])
    await lab.deliver(DECK, kind=DeliverableKind.SLIDES, filename="deck.md")
    checks = await lab.run()
    keys = ("slides_laid_out", "slides_legible", "slides_complete", "slide_notes", "pages_reopened")
    for key in keys:
        assert checks[key].status == PASSED, checks[key].summary
    assert "1 chart" in checks["slides_complete"].summary
    await lab.deliver(DECK.replace("Notes:", ""), kind=DeliverableKind.SLIDES, filename="deck.md")
    assert (await lab.run())["slide_notes"].status == FAILED


# --- Software ---------------------------------------------------------------------------

PROJECT = {
    "prices.py": "def total(values):\n    return sum(values)\n",
    "test_prices.py": (
        "from prices import total\n\ndef test_total():\n    assert total([1, 2]) == 3\n"
    ),
}


async def _project(lab: World, files: dict[str, str]) -> dict:
    await lab.deliver(archive(files), kind=DeliverableKind.SOFTWARE, filename="tool.zip")
    return await lab.run()


async def test_a_program_with_passing_tests(lab: World) -> None:
    await lab.job(clauses=["Adds up prices"])
    checks = await _project(lab, PROJECT)
    for key in ("tests_pass", "starts_up", "untested_parts_named"):
        assert checks[key].status == PASSED, checks[key].summary
    assert "1 passed" in checks["tests_pass"].proofs[0].content


async def test_failing_missing_and_removed_tests(lab: World) -> None:
    await lab.job(clauses=["Adds up prices"])
    broken = PROJECT | {"prices.py": "def total(values):\n    return 0\n"}
    checks = await _project(lab, broken)
    assert checks["tests_pass"].status == FAILED

    # Removing the test instead of putting the code right
    checks = await _project(lab, {"prices.py": broken["prices.py"]})
    assert checks["tests_pass"].status == FAILED
    assert "no tests" in checks["tests_pass"].summary
    assert checks["nothing_broken"].status == FAILED
    assert "test_total" in checks["nothing_broken"].summary

    checks = await _project(lab, PROJECT)
    assert checks["nothing_broken"].status == PASSED


async def test_a_file_that_does_not_compile(lab: World) -> None:
    await lab.job(clauses=["Adds up prices"])
    checks = await _project(lab, PROJECT | {"mail.py": "def send(:\n"})
    assert checks["starts_up"].status == FAILED


async def test_a_package_that_is_not_there(lab: World) -> None:
    await lab.job(clauses=["Adds up prices"])
    files = PROJECT | {"prices.py": "import surely_not_installed\n\ndef total(v): return sum(v)\n"}
    check = (await _project(lab, files))["tests_pass"]
    assert check.status == COULD_NOT_RUN
    assert "surely_not_installed" in check.summary


async def test_supplied_tests_against_the_new_version(lab: World) -> None:
    await lab.job(clauses=["Adds up prices"])
    given = await _supply(lab, "old.zip", archive(PROJECT))
    renamed = {
        "prices.py": "def add(values):\n    return sum(values)\n",
        "test_new.py": "from prices import add\n\ndef test_add():\n    assert add([1]) == 1\n",
    }
    # A project that is there for its facts asks nothing of a new program.
    checks = await _project(lab, renamed)
    assert checks["tests_pass"].status == PASSED
    assert "nothing_broken" not in checks

    [tool] = await lab.services.deliverables.of_job(lab.job_id)
    await lab.services.deliverables.promise(lab.job_id, tool.id, base_file_id=given.id)
    assert (await lab.run())["nothing_broken"].status == FAILED


async def test_under_the_first_rules_every_supplied_project_counts(lab: World) -> None:
    await lab.job(clauses=["Adds up prices"], rules_version=1)
    await _supply(lab, "old.zip", archive(PROJECT))
    renamed = {"prices.py": "def add(values):\n    return sum(values)\n"}
    assert (await _project(lab, renamed))["nothing_broken"].status == FAILED


# --- Analysis ---------------------------------------------------------------------------


@pytest.mark.parametrize(("stated", "status"), [("50", PASSED), ("55", FAILED)])
async def test_totals_are_worked_out_again(
    lab: World, reviewer: ScriptedReviewer, stated: str, status: CheckStatus
) -> None:
    reviewer.program = (
        "import csv, json\n"
        "rows = list(csv.DictReader(open('sales.csv')))\n"
        "print(json.dumps({'1': sum(float(r['sales'] or 0) for r in rows)}))\n"
    )
    await lab.job(clauses=["Totals the sales"])
    await _supply(lab, "sales.csv", SALES)
    report = await lab.deliver(f"Total sales were {stated}.\n", kind=DeliverableKind.ANALYSIS)
    await lab.fact("Total sales", stated, [report])
    check = (await lab.run())["totals_recomputed"]
    assert check.status == status, check.summary
    assert "recompute" in (await lab.row()).prompt_versions
    prompt = next(each for each in reviewer.shown if "Figures to work out" in each)
    assert f"Total sales were {stated}" not in prompt
    assert "Total sales" in prompt


@pytest.mark.parametrize("answer", ["float('nan')", "float('inf')", "10**400"])
async def test_a_recomputation_that_comes_to_no_number(
    lab: World, reviewer: ScriptedReviewer, answer: str
) -> None:
    reviewer.program = f"import json\nprint(json.dumps({{'1': {answer}}}))"
    await lab.job(clauses=["Totals the sales"])
    await _supply(lab, "sales.csv", SALES)
    report = await lab.deliver("Total sales were 50.\n", kind=DeliverableKind.ANALYSIS)
    await lab.fact("Total sales", "50", [report])
    check = (await lab.run())["totals_recomputed"]
    assert check.status == COULD_NOT_RUN
    assert "worked out 0 of 1" in check.summary


async def test_a_recomputation_that_crashes(lab: World, reviewer: ScriptedReviewer) -> None:
    reviewer.program = "raise ValueError('no such column')"
    await lab.job(clauses=["Totals the sales"])
    await _supply(lab, "sales.csv", SALES)
    report = await lab.deliver("Total sales were 50.\n", kind=DeliverableKind.ANALYSIS)
    await lab.fact("Total sales", "50", [report])
    check = (await lab.run())["totals_recomputed"]
    assert check.status == COULD_NOT_RUN
    assert "no such column" in check.summary


# --- Web pages --------------------------------------------------------------------------

PAGE = """<!doctype html><html lang="en"><head><title>Counter</title>
<meta name="viewport" content="width=device-width"></head><body><main><h1>Counter</h1>
<p id="count">0</p><button id="add">Add one</button></main><script>
let n = 0;
document.getElementById('add').addEventListener('click', () => {
  n += STEP; document.getElementById('count').textContent = String(n);
});</script></body></html>"""
STEPS = [
    {"do": "click", "target": "#add", "value": ""},
    {"do": "expect_text", "target": "#count", "value": "1"},
]


async def _page(lab: World, html: str) -> dict:
    await lab.job("Make a counter page.", clauses=["Counts"])
    await lab.deliver(html, kind=DeliverableKind.DESIGN, filename="index.html")
    return await lab.run()


async def test_a_page_that_works(lab: World, reviewer: ScriptedReviewer) -> None:
    reviewer.steps = STEPS
    checks = await _page(lab, PAGE.replace("STEP", "1"))
    for key in ("opens_in_browser", "accessible_basics", "interactions_work"):
        assert checks[key].status == PASSED, checks[key].summary


async def test_a_button_that_does_the_wrong_thing(lab: World, reviewer: ScriptedReviewer) -> None:
    reviewer.steps = STEPS
    checks = await _page(lab, PAGE.replace("STEP", "2"))
    assert checks["opens_in_browser"].status == PASSED
    assert checks["interactions_work"].status == FAILED


def _done(size: str, *steps: StepResult) -> Visit:
    return Visit(
        viewport=Viewport(name=size, width=1, height=1), title="", text="", steps=list(steps)
    )


def test_a_step_is_told_once_and_one_that_was_not_tried_did_not_fail() -> None:
    lost = StepResult(index=1, do="click", ok=False, error="There is no #ad.")
    after = StepResult(index=2, do="fill", ok=False, error="Not tried, because step 1 failed.")
    both = BrowseResult(result_id="r", visits=[_done("desktop", lost, after), _done("phone", lost)])
    assert _targets_not_found(both) == ["step 1, click: There is no #ad."]
    fine = lost.model_copy(update={"ok": True})
    one = BrowseResult(result_id="r", visits=[_done("desktop", fine), _done("phone", lost)])
    assert _targets_not_found(one) == ["On a phone: step 1, click: There is no #ad."]


async def test_what_was_not_tried_is_no_fault_of_the_page(
    lab: World, reviewer: ScriptedReviewer
) -> None:
    reviewer.steps = [STEPS[0] | {"target": "#no-such-button"}, STEPS[1]]
    check = (await _page(lab, PAGE.replace("STEP", "1")))["interactions_work"]
    assert check.status == COULD_NOT_RUN, check.summary


async def test_the_page_that_opens_is_read_first_and_a_cut_is_told(
    lab: World, reviewer: ScriptedReviewer
) -> None:
    reviewer.steps = STEPS
    await lab.job("Make a counter page.", clauses=["Counts"])
    site = {"index.html": PAGE.replace("STEP", "2"), "about.js": "// more\n" * 9_000}
    await lab.deliver(documents.zipped(site), kind=DeliverableKind.DESIGN, filename="site.zip")
    check = (await lab.run())["interactions_work"]
    assert check.status == FAILED
    assert check.proofs[0].content.count("expect_text") <= 1  # and not once for every size
    assert "interactions" in (await lab.row()).prompt_versions
    asked = next(each for each in reviewer.shown if "the page that opens" in each)
    assert "/* index.html, the page that opens */" in asked
    assert asked.index("/* index.html") < asked.index("/* about.js")
    assert "/* Cut here: the source goes on for longer. */" in asked


async def test_steps_that_prove_nothing(lab: World, reviewer: ScriptedReviewer) -> None:
    reviewer.steps = STEPS[:1]
    checks = await _page(lab, PAGE.replace("STEP", "1"))
    assert checks["interactions_work"].status == COULD_NOT_RUN


async def test_a_page_with_defects(lab: World) -> None:
    html = """<!doctype html><html lang="en"><head><title>Offer</title></head><body>
    <h1>Offer</h1><img src="missing.png"><div style="width:3000px">wide</div>
    <script>callNothing();</script></body></html>"""
    checks = await _page(lab, html)
    found = checks["opens_in_browser"]
    assert found.status == FAILED
    told = found.proofs[0].content
    assert "callNothing" in told
    assert "missing.png is missing" in told
    assert "wider than the screen" in told
    assert checks["accessible_basics"].status == FAILED


async def test_a_page_that_asks_for_the_internet(lab: World, reviewer: ScriptedReviewer) -> None:
    reviewer.steps = STEPS
    remote = '<script src="https://cdn.example/chart.js"></script></body>'
    checks = await _page(lab, PAGE.replace("STEP", "1").replace("</body>", remote))
    found = checks["opens_in_browser"]
    assert found.status == FAILED
    assert found.summary == "It asks for https://cdn.example/chart.js, which is not in the file."
    # Where a link leads is only asked for when somebody follows it.
    linked = '<a href="https://a.example/">More</a></body>'
    checks = await _page(lab, PAGE.replace("STEP", "1").replace("</body>", linked))
    assert checks["opens_in_browser"].status == PASSED, checks["opens_in_browser"].summary


# --- Experiments ------------------------------------------------------------------------

EXPERIMENT = """# Coins

We assumed fair coins. Conditions: 100 throws with seed 1. Compared with a baseline of 50 heads, we
observed {told} heads. One explanation is chance. No trial failed.

## How to repeat it

```python
import random
{seed}
print(sum(random.random() < 0.5 for _ in range(100)), "heads")
```
"""


async def _experiment(lab: World, text: str) -> CheckStatus:
    await lab.job(clauses=["Counts heads"])
    await lab.deliver(text, kind=DeliverableKind.EXPERIMENT)
    return (await lab.run())["same_result_again"].status


async def test_repeating_an_experiment(lab: World) -> None:
    import random

    random.seed(1)
    heads = sum(random.random() < 0.5 for _ in range(100))
    sound = EXPERIMENT.format(told=heads, seed="random.seed(1)")
    assert await _experiment(lab, sound) == PASSED
    assert await _experiment(lab, sound.split("## How")[0]) == FAILED
    wrong = EXPERIMENT.replace("100 throws", "some throws").replace("of 50 heads", "of half heads")
    assert await _experiment(lab, wrong.format(told=heads + 1, seed="random.seed(1)")) == FAILED
    unstable = EXPERIMENT.format(told=heads, seed="import time; random.seed(time.time_ns())")
    assert await _experiment(lab, unstable + "\n") == FAILED


@pytest.mark.parametrize("stated", ["-5.2 %", "It fell by 5.2 %."])
def test_a_program_gives_a_fall_as_a_negative_number(stated: str) -> None:
    [figure] = figures(stated)
    assert _same(figure, -5.2)
    assert not _same(figure, -2.5)
