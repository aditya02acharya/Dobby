"""What proves that a changed copy fits, and that what was broken works now."""

import io
import os
import subprocess
from collections.abc import Sequence
from datetime import timedelta
from pathlib import Path

import docx
import openpyxl
import pptx
import pytest
from PIL import Image, ImageDraw
from pptx.dml.color import RGBColor
from pptx.util import Inches, Pt
from sqlalchemy import select

from dobby.checks.context import CheckContext
from dobby.checks.given import added_words
from dobby.contract import (
    CheckStatus,
    CommandKind,
    CommandTiming,
    DeliverableKind,
    JobStatus,
    MaterialUse,
)
from dobby.core.errors import Conflict
from dobby.deliverables.changes import Changes
from dobby.services import Services
from dobby.store.tables import (
    CheckRow,
    CommandRow,
    DeliverableVersionRow,
    JobFileRow,
    ReproductionRow,
)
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


async def test_what_was_proved_before_is_no_answer_to_a_new_report(lab: World) -> None:
    program = long_program(40)
    await lab.job(f"Repair it:\n{trace(program)}")
    file = await given(lab, "A", "rates.py", program)
    copy = await copied(lab, file, "rates.py", repaired(program))
    await seen(lab, file, COMMAND)
    assert (await lab.run())["fails_then_passes"].status == PASSED

    await given(lab, "B", "pasted-error.txt", trace(program), MaterialUse.FACTS)
    async with lab.services.database.session() as session:
        version = await session.get_one(DeliverableVersionRow, (copy, 1))
        report = await session.scalar(select(JobFileRow).where(JobFileRow.letter == "B"))
        assert report is not None
        report.added_at = later = version.created_at + timedelta(minutes=5)
    found = (await lab.run())["fails_then_passes"]
    assert found.status == FAILED
    assert found.summary.startswith("B, pasted-error.txt, says that it stopped with KeyError.")

    # The agent looked again: this version has what was reported in order.
    await seen(lab, file, TEST_COMMAND, [{"path": "test_zone.py", "text": TEST}])
    async with lab.services.database.session() as session:
        rows = await session.scalars(select(ReproductionRow))
        next(each for each in rows if each.files).created_at = later + timedelta(minutes=1)
    assert (await lab.run())["fails_then_passes"].status == PASSED


@pytest.mark.parametrize("pasted", [True, False])
async def test_the_same_error_again_is_not_answered_with_the_same_version(
    lab: World, pasted: bool
) -> None:
    """The file that was handed over at first, once more, or the trace among the words."""
    program = long_program(40)
    await lab.job("Repair it.")
    file = await given(lab, "A", "rates.py", program)
    await given(lab, "B", "pasted-error.txt", trace(program), MaterialUse.FACTS)
    copy = await copied(lab, file, "rates.py", repaired(program))
    async with lab.services.database.session() as session:
        made_at = (await session.get_one(DeliverableVersionRow, (copy, 1))).created_at
    again = CommandRow(
        job_id=lab.job_id, number=1, round=2, kind=CommandKind.REVISE, by="Owner",
        timing=CommandTiming.AFTER_STEP, text="Still the same.", at=made_at + timedelta(minutes=5),
    )  # fmt: skip
    if pasted:
        again.materials_added = ["B"]
    else:
        again.text = f"Still the same:\n{trace(program)}"
    await lab.add(again)
    await seen(lab, file, COMMAND)
    async with lab.services.database.session() as session:
        for each in await session.scalars(select(ReproductionRow)):
            each.created_at = again.at + timedelta(minutes=1)  # the agent looked, and it passes
    found = (await lab.run())["fails_then_passes"]
    assert (found.status, "the same error again" in found.summary) == (FAILED, True)

    again.text, again.materials_added = "Thank you.", []
    async with lab.services.database.session() as session:
        await session.merge(again)
    assert (await lab.run())["fails_then_passes"].status == PASSED


async def test_an_error_shown_for_the_first_time_while_it_works_is_not_the_same_again(
    lab: World,
) -> None:
    """Nobody had seen this version. That it does not show there is the proof that was wanted."""
    program = long_program(40)
    await lab.job("rates.py breaks for some zones. Repair it.")
    file = await given(lab, "A", "rates.py", program)
    copy = await copied(lab, file, "rates.py", repaired(program))
    async with lab.services.database.session() as session:
        made_at = (await session.get_one(DeliverableVersionRow, (copy, 1))).created_at
    await lab.add(
        CommandRow(
            job_id=lab.job_id, number=1, round=1, kind=CommandKind.STEER, by="Owner",
            timing=CommandTiming.AFTER_STEP, text=f"This is the error:\n{trace(program)}",
            at=made_at + timedelta(minutes=5),
        )
    )  # fmt: skip
    await seen(lab, file, COMMAND)
    assert (await lab.run())["fails_then_passes"].status == PASSED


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
    # The change was not tried either, so nothing may say so.
    said = "It has no tests of its own, so nothing shows that all else still works."
    assert (await lab.now())["tests_pass"].not_tried == [said]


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
        added = [{"path": "test_reported.py", "text": TEST}]
        await seen(lab, file, "python -m pytest -q", added, failed=False, output=output)

    outcome = await lab.decide()

    missing = "Django is not installed here, so nobody has seen it work."
    assert (outcome.status, outcome.headline) == (JobStatus.PARTIAL, missing)
    said = "Cause found, repair not run. It needs Django, which is not here."
    found = (await lab.now())["fails_then_passes"]
    assert (found.status, found.shows) == (COULD_NOT_RUN, said)
    commands, *tests = found.proofs
    assert "git apply changes.patch\n" in commands.content
    # Shown as it is, line by line: somebody copies it.
    assert [(each.kind, each.content) for each in tests] == ([("log", TEST)] if tried else [])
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
    assert gap.finding.startswith("Django is not here, so 4 checks of Copy could not be made: “")
    assert gap.text == "Django is not installed here, so nobody has seen it work."
    assert "with the command under Why" in gap.to_do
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


async def test_why_it_broke_is_said_above_the_program(
    lab: World, reviewer: ScriptedReviewer
) -> None:
    """The person asked for the cause, and a program is no place for it."""
    program = long_program(40)
    await lab.job("Find out why rates.py stops, and repair it.", ["It says why it stopped"])
    file = await given(lab, "A", "rates.py", program)
    await copied(lab, file, "rates.py", repaired(program))
    await seen(lab, file, COMMAND)
    said = {"headline": "Zones with a space work now", "report": "The cause: a space was kept."}
    await lab.tool_call("submit", {}, said, finished_at=lab.services.clock.now())
    await lab.run()
    asked = [each for each in reviewer.shown if "Requirement: It says why" in each]
    assert asked
    assert all("The cause: a space was kept." in each for each in asked)
    outcome = await lab.decide()
    assert outcome.headline == said["headline"]
    assert outcome.said == said["report"], "the cause, and not that the agent said something"

    # A sentence that may not stand over the work is told as what it is, since it was judged too.
    said = {"headline": "It dropped 14 zones with a space", "report": ""}
    await lab.tool_call("submit", {}, said, finished_at=lab.services.clock.now())
    outcome = await lab.decide()
    assert outcome.headline == "Complete"
    assert outcome.said.startswith("It dropped 14 zones with a space.")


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


async def test_a_change_that_no_word_shows_is_not_called_none(lab: World) -> None:
    """A picture, a colour or the words of the master: the file is not as it was given."""
    await lab.job("Make the letters larger.")
    document = docx.Document(io.BytesIO(data := documents.word_saying("Pay in 30 days.")))
    document.paragraphs[0].runs[0].font.size = Pt(16)
    document.save(larger := io.BytesIO())
    file = await given(lab, "A", "contract.docx", data)
    kind = DeliverableKind.DOCUMENT
    copy = await copied(lab, file, "contract.docx", larger.getvalue(), kind, repairs=False)
    said = (await lab.run())["files_changed"].summary
    assert said.startswith("No words. What differs from contract.docx is something else")
    await lab.services.deliverables.write(lab.job_id, copy, data)
    said = (await lab.run())["files_changed"].summary
    assert said == "Nothing. It is contract.docx as you gave it."


def test_a_fault_is_not_new_because_the_changed_word_stands_in_it() -> None:
    before = [
        "“Deadlines” jumps from level 1 to level 3.",
        "There is nothing under “Annex”.",
        "'My costs'!B4 holds 5,00 as text, so formulas leave it out.",
    ]
    renamed = [each.replace("Deadlines", "Terms").replace("5,00", "6,00") for each in before]
    new, old = added_words(renamed, before)
    assert (new, sorted(old)) == ([], sorted(renamed))
    another = "There is nothing under “Prices”."
    assert added_words([another, *before], before)[0] == [another], "it names the new one"
    elsewhere = "'My costs'!B5 holds 5,00 as text, so formulas leave it out."
    assert added_words([elsewhere], before)[0] == [elsewhere]


async def test_a_change_of_a_word_is_not_blamed_for_the_rest_of_a_document(lab: World) -> None:
    await lab.job("Change the term to 14 days.")
    before = "Dear {{recipient}}, pay in 30 days."
    file = await given(lab, "A", "letter.docx", documents.word_saying(before))
    copy = await copied(
        lab, file, "letter.docx", documents.word_saying(before.replace("30", "14")),
        DeliverableKind.DOCUMENT, repairs=False,
    )  # fmt: skip
    result = (await lab.run())["nothing_unfinished"]
    assert (result.status, result.summary) == (
        PASSED,
        "The change adds nothing of this kind. 1 place in your own file had it before and stayed "
        "as it was.",
    )
    assert "{{recipient}}" in result.proofs[0].content

    worse = documents.word_saying(before.replace("30 days", "{{term}}"))
    await lab.services.deliverables.write(lab.job_id, copy, worse)
    result = (await lab.run())["nothing_unfinished"]
    assert (result.status, result.summary) == (FAILED, "Still in the text: “{{term}}”.")


def _slides(*lines: tuple[str, int, str]) -> bytes:
    """One slide with a box for each line, in this size and colour."""
    deck = pptx.Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    for number, (text, size, colour) in enumerate(lines):
        box = slide.shapes.add_textbox(Inches(1), Inches(1 + number), Inches(6), Inches(0.8))
        run = box.text_frame.paragraphs[0].add_run()
        run.text, run.font.size = text, Pt(size)
        run.font.color.rgb = RGBColor.from_string(colour)
    out = io.BytesIO()
    deck.save(out)
    return out.getvalue()


@pytest.mark.parametrize(
    ("lines", "found"),
    [
        ([("Sales went down", 24, "F4F4F4"), ("North", 8, "000000")], ""),
        ([("Sales went down", 9, "F4F4F4"), ("North", 8, "000000")], "went down” is 9 points"),
        ([("Sales went down", 24, "F0F0F0"), ("North", 8, "000000")], "“Sales went down” hardly"),
    ],
)
async def test_a_change_of_a_slide_is_held_to_what_it_adds(
    lab: World,
    monkeypatch: pytest.MonkeyPatch,
    lines: list[tuple[str, int, str]],
    found: str,
) -> None:
    """The deck that was given has a pale title and tiny print, and nobody asked about them."""
    page = Image.new("RGB", (1000, 750), "white")
    pen = ImageDraw.Draw(page)
    pen.rectangle((120, 90, 600, 140), fill=f"#{lines[0][2]}")
    pen.rectangle((120, 190, 600, 230), fill="#000000")
    drawn = io.BytesIO()
    page.save(drawn, "PNG")

    async def pages(ctx: CheckContext) -> list[bytes]:
        return [drawn.getvalue()]

    monkeypatch.setattr(CheckContext, "pages", pages)
    await lab.job("Sales went down and not up.")
    before = _slides(("Sales went up", 24, "F4F4F4"), ("North", 8, "000000"))
    file = await given(lab, "A", "sales.pptx", before)
    await copied(lab, file, "sales.pptx", _slides(*lines), DeliverableKind.SLIDES, repairs=False)
    result = (await lab.run())["slides_legible"]
    assert result.status == (FAILED if found else PASSED), result
    assert (found or "2 places in your own file had it before") in result.summary


async def test_a_change_of_a_workbook_is_held_to_what_it_adds(lab: World) -> None:
    def book(name: str, *more: str) -> bytes:
        made = openpyxl.Workbook()
        sheet = made.active
        assert sheet is not None
        for row in (
            ["Name", "Paid"],
            [name, 3],
            ["Ben", 4],
            ["Cem", "12"],
            *([x, 5] for x in more),
        ):
            sheet.append(row)
        out = io.BytesIO()
        made.save(out)
        return out.getvalue()

    long = "A name that is much too long for this column"
    await lab.job("Ada is called Eve.")
    file = await given(lab, "A", "paid.xlsx", book("Ada", long))
    copy = await copied(
        lab, file, "paid.xlsx", book("Eve", long), DeliverableKind.SPREADSHEET, repairs=False
    )
    found = await lab.run()
    for key in ("units_and_dates", "text_not_cut_off"):
        assert found[key].status == PASSED, found[key]
        assert "in your own file had it before" in found[key].summary

    await lab.services.deliverables.write(lab.job_id, copy, book(long, long))
    assert (await lab.run())["text_not_cut_off"].status == FAILED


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
