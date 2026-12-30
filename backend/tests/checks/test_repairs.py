"""What proves that a changed copy fits, and that what was broken works now."""

import os
import subprocess
from collections.abc import Sequence
from pathlib import Path

import pytest

from dobby.contract import CheckStatus, DeliverableKind, JobStatus, MaterialUse
from dobby.core.errors import Conflict
from dobby.deliverables.changes import Changes
from dobby.services import Services
from dobby.store.tables import CheckRow, DeliverableVersionRow, JobFileRow, ReproductionRow
from tests.support import documents
from tests.support.faults import (
    COMMAND,
    TEST,
    TEST_COMMAND,
    django_project,
    line_of_the_fault,
    long_program,
    repaired,
    trace,
)
from tests.support.rows import MOMENT, job_file

from .reviewer import ScriptedReviewer
from .world import World

PASSED, FAILED = CheckStatus.PASSED, CheckStatus.FAILED
COULD_NOT_RUN = CheckStatus.COULD_NOT_RUN
SOFTWARE = DeliverableKind.SOFTWARE


async def given(
    lab: World, letter: str, name: str, data: bytes | str, use: MaterialUse = MaterialUse.CHANGE
) -> str:
    file = await lab.services.files.intake(name, data if isinstance(data, bytes) else data.encode())
    row = job_file(lab.job_id, file.id, name, letter)
    row.use = use
    await lab.add(row)
    return file.id


async def copied(
    lab: World,
    file_id: str,
    name: str,
    data: bytes | str,
    kind: DeliverableKind = SOFTWARE,
    *,
    repairs: bool = True,
) -> str:
    """The changed copy of what was given."""
    deliverables = lab.services.deliverables
    async with lab.services.database.session() as session:
        row = await deliverables.add(
            session, lab.job_id, kind, "Copy", name, base_file_id=file_id, repairs=repairs
        )
    await deliverables.write(lab.job_id, row.id, data if isinstance(data, bytes) else data.encode())
    return row.id


def apply_as_a_person(folder: Path, patch: bytes) -> None:
    (folder / "changes.patch").write_bytes(patch)
    subprocess.run(["git", "apply", "changes.patch"], cwd=folder, check=True)


async def seen(
    lab: World, file_id: str, command: str, files: Sequence[dict[str, str]] = (), **values: object
) -> None:
    """What `reproduce` writes down."""
    row = ReproductionRow(
        job_id=lab.job_id, file_id=file_id, command=command, files=list(files),
        failed=bool(values.pop("failed", True)), created_at=MOMENT,
    )  # fmt: skip
    for key, value in values.items():
        setattr(row, key, value)
    await lab.add(row)


@pytest.mark.parametrize("ends", ["lf", "crlf", "no last line break"])
async def test_a_program_that_failed_as_reported_and_passes_now(
    lab: World, tmp_path: Path, ends: str
) -> None:
    program = long_program()
    line = line_of_the_fault(program)

    def written(text: str) -> bytes:
        text = text.rstrip("\n") if ends == "no last line break" else text
        return text.replace("\n", "\r\n" if ends == "crlf" else "\n").encode()

    await lab.job("Repair rates.py. It stops with an error.", ["The error is gone"])
    file = await given(lab, "A", "rates.py", written(program))
    await given(lab, "B", "error.txt", trace(program), MaterialUse.FACTS)
    copy = await copied(lab, file, "rates.py", written(repaired(program)))
    await seen(lab, file, COMMAND)

    found = await lab.run()

    said = f"It failed before with KeyError in line {line} and passes now."
    assert (found["fails_then_passes"].status, found["fails_then_passes"].summary) == (PASSED, said)
    assert found["fails_then_passes"].shows == said
    before, after = found["fails_then_passes"].proofs
    assert "KeyError: 'Z4 '" in before.content
    assert "730" in after.content
    assert found["patch_fits"].status == PASSED
    assert found["files_changed"].summary == "rates.py changed. 1 line added and 1 taken out."
    # What was no fault of the repair does not stand in its way.
    for key in ("starts_up", "tests_pass", "untested_parts_named"):
        assert found[key].status == PASSED, found[key].summary
    assert "nothing_broken" not in found

    (tmp_path / "rates.py").write_bytes(written(program))
    changes = lab.services.changes
    patch = await lab.services.blobs.get(await changes.patch(lab.job_id, copy, 1))
    apply_as_a_person(tmp_path, patch)
    assert (tmp_path / "rates.py").read_bytes() == written(repaired(program))


async def test_a_repair_that_does_not_repair(lab: World) -> None:
    program = long_program(40)
    await lab.job(f"Repair it:\n{trace(program)}")
    file = await given(lab, "A", "pasted-code.py", program)
    await copied(lab, file, "pasted-code.py", f"# repaired\n{program}")
    await seen(lab, file, COMMAND.replace("rates.py", "pasted-code.py"))
    found = (await lab.run())["fails_then_passes"]
    assert found.status == FAILED
    assert "It still fails, with KeyError in pasted-code.py" in found.summary


async def test_without_a_trace_nothing_more_is_said_than_a_test_shows(lab: World) -> None:
    program = long_program(40)
    await lab.job("rates.py breaks when there is a space after a zone.")
    file = await given(lab, "A", "rates.py", program)
    await copied(lab, file, "rates.py", repaired(program))
    await seen(lab, file, TEST_COMMAND, [{"path": "test_zone.py", "text": TEST}])
    found = (await lab.run())["fails_then_passes"]
    assert (found.status, found.shows) == (
        PASSED,
        "A test fails on your version and passes on this one.",
    )


async def test_a_test_that_only_fails_for_want_of_something_new_proves_nothing(lab: World) -> None:
    """Whatever the record says of it: the run itself decides."""
    program = long_program(40)
    new = "from rates import clean\n\n\ndef test_it():\n    assert clean('Z4 ') == 'Z4'\n"
    await lab.job("Repair rates.py.")
    file = await given(lab, "A", "rates.py", program)
    await copied(lab, file, "rates.py", f"{program}\n\ndef clean(zone):\n    return zone.strip()\n")
    await seen(lab, file, "python -m pytest -q test_new.py", [{"path": "test_new.py", "text": new}])
    found = (await lab.run())["fails_then_passes"]
    assert found.status == COULD_NOT_RUN
    assert "did not show it" in found.summary


async def test_a_fault_that_nobody_has_seen_sends_the_agent_back(lab: World) -> None:
    program = long_program(40)
    await lab.job("Repair rates.py.")
    file = await given(lab, "A", "rates.py", program)
    await copied(lab, file, "rates.py", repaired(program))
    found = (await lab.run())["fails_then_passes"]
    assert (found.status, "Nobody saw the fault" in found.summary) == (FAILED, True)
    await seen(lab, file, COMMAND, failed=False, output="730")
    found = (await lab.run())["fails_then_passes"]
    assert (found.status, "never showed" in found.summary) == (COULD_NOT_RUN, True)


@pytest.mark.parametrize("tried", [True, False])
async def test_what_cannot_run_here_ends_with_the_cause_the_patch_and_the_command(
    lab: World, reviewer: ScriptedReviewer, tried: bool
) -> None:
    await lab.job("Fares of unknown zones crash. Repair it.", ["Unknown zones do not crash"])
    file = await given(lab, "A", "ferry.zip", django_project())
    better = "    return HttpResponse(str(RATES.get(zone, 0)))\n"
    copy = await copied(lab, file, "ferry.zip", django_project(better))
    if tried:
        output = (
            'Traceback (most recent call last):\n  File "ferry/views.py", line 1, in <module>\n'
            "    x\nModuleNotFoundError: No module named 'django'\n"
        )
        await seen(lab, file, "python -m pytest -q", failed=False, output=output)

    outcome = await lab.decide()

    said = "Cause found, repair not run. It needs Django, which is not here."
    assert (outcome.status, outcome.headline) == (JobStatus.PARTIAL, said)
    found = (await lab.now())["fails_then_passes"]
    assert (found.status, found.shows) == (COULD_NOT_RUN, said)
    assert "git apply changes.patch\npython -m pytest" in found.proofs[0].content
    assert (await lab.now())["patch_fits"].status == PASSED
    assert await lab.services.changes.patch(lab.job_id, copy, 1)


async def now_stands(lab: World, check_id: str, status: CheckStatus) -> None:
    async with lab.services.database.session() as session:
        (await session.get_one(CheckRow, check_id)).status = status


async def test_what_one_missing_package_leaves_open_is_accepted_once(
    lab: World, reviewer: ScriptedReviewer
) -> None:
    await lab.job("Fares of unknown zones crash. Repair it.", ["Unknown zones do not crash"])
    file = await given(lab, "A", "ferry.zip", django_project())
    better = "    return HttpResponse(str(RATES.get(zone, 0)))\n"
    await copied(lab, file, "ferry.zip", django_project(better))
    outcome = await lab.decide()
    found = await lab.now()
    [gap] = [each for each in outcome.gaps if "Django" in each.text]
    assert gap.check_id == found["fails_then_passes"].id
    names = {check.id: key for key, check in found.items()}
    assert {names[id_] for id_ in gap.also} == {"starts_up", "tests_pass", "nothing_broken"}
    assert gap.text.startswith("Django is not here, so 4 checks of Copy could not be made: “")
    assert "python -m pytest" in gap.resolution

    reason = "I run it on my own computer."
    # Meanwhile one of them has run, and found a fault. Nobody accepts that as a missing package.
    [first, *_] = gap.also
    await now_stands(lab, first, FAILED)
    with pytest.raises(Conflict, match="has changed meanwhile"):
        await lab.checks.waive(lab.job_id, gap.check_id, reason, lab.owner, also=gap.also)
    await now_stands(lab, first, CheckStatus.RUNNING)
    [others] = [each for each in (await lab.gate.preview(lab.job_id)).gaps if each.also]
    assert first not in others.also  # it is being made, so it lacks nothing yet
    await now_stands(lab, first, COULD_NOT_RUN)

    await lab.checks.waive(lab.job_id, gap.check_id, reason, lab.owner, also=gap.also)
    now = await lab.gate.preview(lab.job_id)
    assert not [each for each in now.gaps if "Django" in each.text]
    assert sum(reason in each for each in now.disclosures) == 1


async def test_the_tests_of_a_project_are_held_against_their_own_result_before(lab: World) -> None:
    """One of them has never worked. Another one worked, and has to go on working."""
    files = {
        "shop/prices.py": "def total(values):\n    return sum(values)\n",
        "shop/test_prices.py": (
            "from prices import total\n\n\ndef test_total():\n    assert total([1, 2]) == 3\n\n\n"
            "def test_never_worked():\n    assert total(['a']) == 'a'\n"
        ),
    }
    await lab.job("Say in rates what a total is.")
    file = await given(lab, "A", "shop.zip", documents.zipped(files))
    good = {**files, "shop/prices.py": '"""Prices."""\n\n' + files["shop/prices.py"]}
    copy = await copied(lab, file, "shop.zip", documents.zipped(good), repairs=False)
    found = await lab.run()
    assert "fails_then_passes" not in found
    for key in ("tests_pass", "nothing_broken"):
        assert found[key].status == PASSED, found[key].summary
        assert "test_never_worked failed on your version too" in found[key].summary
    broken = {**files, "shop/prices.py": "def total(values):\n    return 0\n"}
    await lab.services.deliverables.write(lab.job_id, copy, documents.zipped(broken))
    found = await lab.run()
    assert {found["tests_pass"].status, found["nothing_broken"].status} == {FAILED}


async def test_a_program_that_never_compiled_here_is_no_fault_of_the_change(lab: World) -> None:
    old = "def total(values):\n    print 'total'\n"
    await lab.job("Add a comment.")
    file = await given(lab, "A", "old.py", old)
    copy = await copied(lab, file, "old.py", f"# sums\n{old}", repairs=False)
    assert (await lab.run())["starts_up"].status != FAILED
    await lab.services.deliverables.write(lab.job_id, copy, b"def f(:\n")
    file = await given(lab, "B", "new.py", "x = 1\n")
    await copied(lab, file, "new.py", "def f(:\n", repairs=False)
    assert (await lab.run())["starts_up"].status == FAILED


async def test_a_patch_is_not_started_as_a_program(lab: World) -> None:
    await lab.job("Send me the patch too.")
    await lab.deliver("--- a/x\n+++ b/x\n", kind=SOFTWARE, filename="fix.patch")
    found = await lab.run()
    assert not {"starts_up", "tests_pass", "nothing_broken"} & found.keys()


async def test_what_runs_by_itself_is_named_with_the_result(lab: World) -> None:
    files = {"shop/app.py": "x = 1\n", "shop/setup.py": "from setuptools import setup\nsetup()\n"}
    await lab.job("Repair the installation.")
    file = await given(lab, "A", "shop.zip", documents.zipped(files))
    changed = {**files, "shop/setup.py": "import os\n" + files["shop/setup.py"]}
    await copied(lab, file, "shop.zip", documents.zipped(changed), repairs=False)
    outcome = await lab.decide()
    [told] = [each for each in outcome.disclosures if "setup.py" in each]
    assert "Look at shop/setup.py first: that runs by itself" in told


async def test_the_reviewer_of_a_requirement_is_shown_what_changed(
    lab: World, reviewer: ScriptedReviewer
) -> None:
    program = long_program(40)
    await lab.job("Repair rates.py.", ["Nothing else changes"])
    file = await given(lab, "A", "rates.py", program)
    await copied(lab, file, "rates.py", repaired(program))
    await seen(lab, file, COMMAND)
    await lab.run()
    asked = "\n".join(reviewer.shown)
    assert "Lines that differ from rates.py" in asked
    assert "return RATES[zone.strip()]" in asked


async def test_of_a_document_the_asked_changes_are_listed(lab: World) -> None:
    await lab.job("Change the term to 14 days.")
    file = await given(lab, "A", "contract.docx", documents.word_saying("Pay in 30 days."))
    await copied(
        lab, file, "contract.docx", documents.word_saying("Pay in 14 days."),
        DeliverableKind.DOCUMENT, repairs=False,
    )  # fmt: skip
    found = await lab.run()
    assert found["files_changed"].summary.startswith("contract.docx changed. 1 line added")
    assert "patch_fits" not in found


async def test_a_patch_that_gives_something_else_is_found(lab: World) -> None:
    program = long_program(40)
    await lab.job("Repair rates.py.")
    file = await given(lab, "A", "rates.py", program)
    copy = await copied(lab, file, "rates.py", repaired(program), repairs=False)
    changes: Changes = lab.services.changes
    await changes.make(copy, 1)
    other = await changes.patch(lab.job_id, copy, 1)
    await lab.services.deliverables.write(lab.job_id, copy, f"# more\n{repaired(program)}".encode())
    await changes.make(copy, 2)
    async with lab.services.database.session() as session:
        (await session.get_one(DeliverableVersionRow, (copy, 2))).patch_sha256 = other
    found = (await lab.run())["patch_fits"]
    assert (found.status, "does not give this version" in found.summary) == (FAILED, True)


async def test_an_original_that_was_replaced_is_not_tried_on(lab: World) -> None:
    services: Services = lab.services
    program = long_program(40)
    await lab.job("Repair rates.py.")
    file = await given(lab, "A", "rates.py", program)
    await copied(lab, file, "rates.py", repaired(program))
    await seen(lab, file, COMMAND)
    async with services.database.session() as session:
        (await session.get_one(JobFileRow, (lab.job_id, file))).removed_at = MOMENT
    assert (await lab.run())["fails_then_passes"].status == COULD_NOT_RUN


@pytest.mark.parametrize("way", ["skipped", "taken out", "expects the fault", "repaired as well"])
async def test_a_repair_that_only_changes_the_test_is_none(lab: World, way: str) -> None:
    test = "from prices import total\n\n\ndef test_total():\n    assert total([1, 2]) == 3\n"
    other = "\n\ndef test_nothing():\n    assert total([]) == 0\n"
    faulty = "def total(values):\n    return sum(values[1:])\n"
    files = {"shop/prices.py": faulty, "shop/tests/test_prices.py": test + other}
    await lab.job("The test of total fails. Repair it.")
    file = await given(lab, "A", "shop.zip", documents.zipped(files))
    after = {
        "skipped": "import pytest\n\n"
        + (test + other).replace("def test_total", "@pytest.mark.skip\ndef test_total"),
        "taken out": "from prices import total\n" + other,
        "expects the fault": (test + other).replace("== 3", "== 2"),
        "repaired as well": test + other + "\n\ndef test_more():\n    assert total([4]) == 4\n",
    }[way]
    program = faulty.replace("[1:]", "") if way == "repaired as well" else faulty
    changed = {"shop/prices.py": program, "shop/tests/test_prices.py": after}
    await copied(lab, file, "shop.zip", documents.zipped(changed))
    await seen(lab, file, "python -m pytest -q")
    found = (await lab.run())["fails_then_passes"]
    if way == "repaired as well":
        assert found.status == PASSED
    else:
        assert (found.status, "test_prices.py" in found.summary) == (FAILED, True)


async def test_much_material_beside_a_program_does_not_stop_its_checks(lab: World) -> None:
    await lab.job("Add a comment.")
    file = await given(lab, "A", "old.py", "x = 1\n")
    await given(lab, "B", "rows.csv", os.urandom(1024**2) * 250, MaterialUse.FACTS)
    await given(lab, "C", "more.csv", os.urandom(1024**2) * 20, MaterialUse.FACTS)
    await copied(lab, file, "old.py", "# one\nx = 1\n", repairs=False)
    found = await lab.run()
    assert found["starts_up"].status == PASSED, found["starts_up"].summary
