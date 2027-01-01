"""Seeing a fault, repairing a copy, and handing it over, in a real sandbox."""

import asyncio
from collections.abc import AsyncGenerator, Awaitable, Callable
from dataclasses import replace

import pytest
from pydantic import SecretStr
from sqlalchemy import select

from dobby.contract import DeliverableKind, JobMode, MaterialUse, Used
from dobby.core.errors import Invalid
from dobby.core.ids import new_id
from dobby.engine.assembly import built_in_tools
from dobby.sandbox.errors import SandboxTooLarge, SandboxUnavailable
from dobby.services import Services, build_services
from dobby.store.tables import JobFileRow, JobRow, MaterialPartRow, ReproductionRow
from dobby.tools.base import ToolFailed
from dobby.tools.workcopy import WorkCopies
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
from tests.support.rows import job_file

type Give = Callable[..., Awaitable[str]]

PROGRAM = long_program(200)


@pytest.fixture
async def services(settings, clock, sandbox_server) -> AsyncGenerator[Services]:
    url, token = sandbox_server
    reachable = settings.model_copy(update={"sandbox_url": url, "sandbox_token": SecretStr(token)})
    services = build_services(reachable, clock)
    await services.prepare()
    yield services
    await services.close()


@pytest.fixture
def give(services: Services, job: JobRow) -> Give:
    async def add(letter: str, name: str, data: bytes | str, use=MaterialUse.CHANGE) -> str:
        file = await services.files.intake(name, data if isinstance(data, bytes) else data.encode())
        async with services.database.session() as session:
            item = job_file(job.id, file.id, name, letter)
            item.use = use
            session.add(item)
        return file.id

    return add


@pytest.fixture
def use(services: Services, context):
    tools = {tool.name: tool for tool in built_in_tools(services)}

    async def call(tool_name: str, /, **arguments):
        tool = tools[tool_name]
        ctx = replace(context(new_id("tcl")), to_change=True)
        return await tool(ctx, tool.schema.model_validate(arguments))

    return call


async def rows(services: Services, table) -> list:
    async with services.database.session() as session:
        return list(await session.scalars(select(table)))


# --- reproduce ------------------------------------------------------------------------------------


async def test_a_fault_is_seen_as_it_was_reported(services, job, give, use) -> None:
    await give("A", "rates.py", PROGRAM)
    await give("B", "error.txt", trace(PROGRAM), MaterialUse.FACTS)
    result = await use("reproduce", item="A", command=COMMAND)
    line = line_of_the_fault(PROGRAM)
    assert result.text.startswith(f"It failed as reported: KeyError in rates.py, line {line}.")
    [row] = await rows(services, ReproductionRow)
    assert (row.failed, row.exception, row.message) == (True, "KeyError", "'Z4 '")
    assert row.place == f"rates.py, line {line}"
    events = await services.events.read(0, job_id=job.id)
    [event] = [each for each in events if each.type == "reproduced"]
    assert event.data == {"reproduction_id": row.id, "failed": True}
    [part] = await rows(services, MaterialPartRow)
    assert (part.how, part.start, part.end) == ("program", 0, 0)


async def test_another_failure_is_not_the_reported_one(services, give, use) -> None:
    await give("A", "rates.py", PROGRAM)
    await give("B", "error.txt", trace(PROGRAM), MaterialUse.FACTS)
    broken = "from rates import rate\n\n\ndef test_it():\n    rate(['Z1'])\n"
    result = await use(
        "reproduce", item="a", command="python -m pytest -q test_it.py",
        files=[{"path": "test_it.py", "text": broken}],
    )  # fmt: skip
    assert "not as reported: TypeError" in result.text
    assert "The report says KeyError in rates.py" in result.text
    [row] = await rows(services, ReproductionRow)
    assert not row.failed


async def test_a_test_of_a_new_function_shows_nothing(services, give, use) -> None:
    await give("A", "rates.py", PROGRAM)
    new = "from rates import clean\n\n\ndef test_it():\n    assert clean('Z4 ') == 'Z4'\n"
    result = await use(
        "reproduce", item="A", command="python -m pytest -q test_it.py",
        files=[{"path": "test_it.py", "text": new}],
    )  # fmt: skip
    assert "does not show the fault: the test itself stops with ImportError" in result.text
    [row] = await rows(services, ReproductionRow)
    assert not row.failed


async def test_without_a_trace_a_test_that_fails_is_enough(services, give, use) -> None:
    await give("A", "rates.py", PROGRAM)
    wrong = TEST.replace('"Z4 "', '"Z1"')
    result = await use(
        "reproduce", item="A", command=TEST_COMMAND, files=[{"path": "test_zone.py", "text": wrong}]
    )
    assert "The test fails on the version that was given" in result.text
    [row] = await rows(services, ReproductionRow)
    assert (row.failed, row.own_assertion) == (True, True)


async def test_a_command_that_was_only_called_wrongly_shows_nothing(services, give, use) -> None:
    """No repair changes how it ends. It counted once, and a right repair could not pass."""
    reads = "import sys\n\nif len(sys.argv) < 2:\n    sys.exit('Usage: rates.py FILE')\n"
    reads += "print(sum(map(int, open(sys.argv[1]))))\n"
    await give("A", "rates.py", reads)
    await give("B", "fares.txt", "1\n2\n", MaterialUse.FACTS)
    for command in ("python rates.py fares.txt", "python rates.py"):
        shown = await use("reproduce", item="A", command=command)
        assert not shown.data["failed"], shown.text
        assert "are in ../supplied/." in shown.text
    # It looks for the file by itself, so the command does not name it.
    await give("C", "sums.py", "print(open('fares.txt').read())\n")
    shown = await use("reproduce", item="C", command="python sums.py")
    assert not shown.data["failed"], shown.text
    assert "“fares.txt” is not where the command runs" in shown.text
    shown = await use("reproduce", item="A", command="python rates.py ../supplied/fares.txt")
    assert "It ran without a failure" in shown.text
    assert not any(row.failed for row in await rows(services, ReproductionRow))


async def test_what_was_expected_has_to_be_printed(give, use) -> None:
    await give("A", "rates.py", PROGRAM)
    said = (await use("reproduce", item="A", command=COMMAND, expect="ZeroDivisionError")).text
    assert "“ZeroDivisionError” is not in what it printed" in said
    assert (
        "It ran without a failure"
        in (await use("reproduce", item="A", command="echo Z1 | python rates.py")).text
    )


async def test_a_missing_package_is_named(services, give, use) -> None:
    await give("A", "ferry.zip", django_project())
    result = await use("reproduce", item="A", command="python -m pytest -q")
    assert "It could not run: it needs Django, which is not here." in result.text
    [row] = await rows(services, ReproductionRow)
    assert not row.failed


async def test_it_never_touches_the_copy_that_is_being_changed(give, use) -> None:
    await give("A", "rates.py", PROGRAM)
    await use("run_code", language="bash", code="echo 'print(1)' > work/rates.py")
    assert "KeyError" in (await use("reproduce", item="work/rates.py", command=COMMAND)).text
    ran = await use("run_code", language="bash", code="cat work/rates.py; ls work")
    assert "print(1)\nrates.py\n" in ran.text


async def test_their_own_files_and_places_outside_are_refused(give, use) -> None:
    await give("A", "rates.py", PROGRAM)
    for path in ("rates.py", "../x.py", "/etc/x"):
        with pytest.raises(ToolFailed):
            await use("reproduce", item="A", command="true", files=[{"path": path, "text": ""}])
    with pytest.raises(ToolFailed, match=r"That is: A \(rates\.py\)"):
        await use("reproduce", item="C", command="true")


async def test_it_is_only_there_when_something_is_to_be_changed(tools, context) -> None:
    ctx = context()
    assert not tools["reproduce"].available(ctx)
    assert tools["reproduce"].available(replace(ctx, to_change=True))


# --- the copies in work/ --------------------------------------------------------------------------


async def test_a_workspace_that_was_forgotten_comes_back_with_its_changes(
    services, job, give, use
) -> None:
    await give("A", "shop.zip", documents.zipped({"app.py": "a = 1\r\n", "gone.py": "x"}))
    await give("B", "rates.py", b"print(1)")
    change = (
        "printf 'a = 2\\r\\n' > work/shop/app.py; rm work/shop/gone.py; printf new >work/shop/n.py;"
        "printf 'print(2)' > work/rates.py; mkdir work/shop/.venv; echo x > work/shop/.venv/a"
    )
    assert (await use("run_code", language="bash", code=change)).data["exit_code"] == 0
    await services.sandbox.clear(job.id)

    ran = await use(
        "run_code", language="bash", code="cd work; cat shop/app.py | od -c; ls shop; cat rates.py"
    )

    assert "a       =       2  \\r  \\n" in ran.text
    assert "app.py\nn.py\nprint(2)" in ran.text
    supplied = await services.sandbox.get(job.id, "supplied/shop/app.py")
    assert supplied == b"a = 1\r\n"


async def test_a_change_that_was_undone_is_forgotten(services, give, use) -> None:
    file = await give("A", "rates.py", "print(1)\n")
    await use("run_code", language="bash", code="echo 'print(2)' > work/rates.py")
    [row] = await rows(services, JobFileRow)
    assert row.work_patch_sha256
    await use("run_code", language="bash", code="cp supplied/rates.py work/")
    [row] = await rows(services, JobFileRow)
    assert (row.file_id, row.work_patch_sha256) == (file, None)


async def test_a_copy_that_was_only_half_restored_is_made_again(
    services, job, give, use, monkeypatch
) -> None:
    """The sandbox goes away between the file as it was given and what was changed in it."""
    await give("A", "rates.py", "print(1)\n")
    await use("run_code", language="bash", code="echo 'print(2)' > work/rates.py")
    await services.sandbox.clear(job.id)
    run = services.sandbox.exec

    async def away(space, argv, **options):
        if argv[:2] == ["git", "apply"]:
            raise SandboxUnavailable("The sandbox is away.")
        return await run(space, argv, **options)

    monkeypatch.setattr(services.sandbox, "exec", away)
    with pytest.raises(SandboxUnavailable):
        await use("run_code", language="bash", code="cat work/rates.py")
    monkeypatch.undo()
    assert "print(2)" in (await use("run_code", language="bash", code="cat work/rates.py")).text


@pytest.fixture
def cannot_compare(services: Services, monkeypatch: pytest.MonkeyPatch) -> pytest.MonkeyPatch:
    """The sandbox runs programs and goes away when somebody looks what they changed."""
    run = services.sandbox.exec

    async def away(space, argv, **options):
        if "cp -a" in " ".join(argv):
            raise SandboxUnavailable("The sandbox is away.")
        return await run(space, argv, **options)

    monkeypatch.setattr(services.sandbox, "exec", away)
    return monkeypatch


CHANGES = "echo 'print(2)' > work/rates.py"


async def test_a_change_that_could_not_be_stored_is_stored_with_the_next_run(
    services, job, give, use, cannot_compare
) -> None:
    await give("A", "rates.py", "print(1)\n")
    await use("run_code", language="bash", code=CHANGES)
    cannot_compare.undo()
    await use("run_code", language="bash", code="echo nothing in work is touched")
    await services.sandbox.clear(job.id)
    assert "print(2)" in (await use("run_code", language="bash", code="cat work/rates.py")).text


async def test_a_change_that_could_not_be_stored_is_tried_again_at_the_end(
    services, job, give, use, cannot_compare
) -> None:
    await give("A", "rates.py", "print(1)\n")
    await use("run_code", language="bash", code=CHANGES)
    await services.work_copies.settle(job.id, epoch=job.epoch)  # still away, and nobody minds
    cannot_compare.undo()
    await services.work_copies.settle(job.id, epoch=job.epoch)
    await services.sandbox.clear(job.id)
    assert "print(2)" in (await use("run_code", language="bash", code="cat work/rates.py")).text


async def test_a_worker_that_begins_anew_stores_what_was_changed_before(
    services, job, give, use
) -> None:
    """The one before it was killed between a program and the storing of what that changed."""
    await give("A", "rates.py", "print(1)\n")
    await use("run_code", language="bash", code="ls work")
    await services.sandbox.exec(job.id, shell=CHANGES)
    copies = WorkCopies(services.database, services.blobs, services.sandbox)
    await copies.keep(job.id, [], epoch=job.epoch)
    await services.sandbox.clear(job.id)
    assert "print(2)" in (await use("run_code", language="bash", code="cat work/rates.py")).text


async def test_a_change_that_is_refused_holds_up_neither_the_others_nor_the_work(
    services, job, give, use, monkeypatch
) -> None:
    """Too large to be stored, say. It would be refused after every step."""
    await give("A", "large.py", "print(1)\n")
    await give("B", "rates.py", "print(1)\n")
    run, compared = services.sandbox.exec, list[str]()

    async def too_large(space, argv, **options):
        if "cp -a" in " ".join(argv):
            compared.append(argv[-1])
            if "large.py" in argv[-1]:
                raise SandboxTooLarge("Too large.")
        return await run(space, argv, **options)

    monkeypatch.setattr(services.sandbox, "exec", too_large)
    both = "echo 'print(2)' | tee work/large.py > work/rates.py"
    await use("run_code", language="bash", code=both)
    await services.work_copies.settle(job.id, epoch=job.epoch)
    before = len(compared)
    await services.work_copies.settle(job.id, epoch=job.epoch)
    assert len(compared) == before
    await services.sandbox.clear(job.id)
    assert "print(2)" in (await use("run_code", language="bash", code="cat work/rates.py")).text


async def test_a_change_of_a_round_that_was_left_behind_is_not_stored(
    services, job, give, use, cannot_compare
) -> None:
    await give("A", "rates.py", "print(1)\n")
    await use("run_code", language="bash", code=CHANGES)
    async with services.database.session() as session:
        await services.events.append(session, job.id, "round.restored", {"number": 1}, "Ann")
    cannot_compare.undo()
    await services.work_copies.settle(job.id, epoch=job.epoch)
    assert "print(1)" in (await use("run_code", language="bash", code="cat work/rates.py")).text


@pytest.mark.parametrize("ending", [SandboxUnavailable("Away."), asyncio.CancelledError()])
async def test_what_a_program_changed_before_it_was_broken_off_is_kept(
    services, job, give, use, monkeypatch, ending
) -> None:
    await give("A", "rates.py", "print(1)\n")
    await use("run_code", language="bash", code="ls work")
    run = services.sandbox.exec

    async def broken_off(space, argv, **options):
        result = await run(space, argv, **options)
        if options.get("stdin") == CHANGES:
            raise ending
        return result

    monkeypatch.setattr(services.sandbox, "exec", broken_off)
    with pytest.raises((ToolFailed, asyncio.CancelledError)):
        await use("run_code", language="bash", code=CHANGES)
    await services.work_copies.settle(job.id, epoch=job.epoch)
    await services.sandbox.clear(job.id)
    assert "print(2)" in (await use("run_code", language="bash", code="cat work/rates.py")).text


async def test_two_agents_that_begin_at_once_do_not_undo_each_other(services, job, give) -> None:
    await give("A", "rates.py", "print(1)\n")
    copies = services.work_copies
    put, first = services.sandbox.put, asyncio.Event()

    async def slow(space, path, data):
        if first.is_set():  # the second is late, and the first has begun its work by then
            await asyncio.sleep(1)
        first.set()
        return await put(space, path, data)

    async def begin() -> None:
        await copies.ensure(job.id)
        code = "echo changed >> work/rates.py"
        await services.sandbox.exec(job.id, ["bash", "-c", code])

    with pytest.MonkeyPatch.context() as patched:
        patched.setattr(services.sandbox, "put", slow)
        await asyncio.gather(begin(), begin())
    found = await services.sandbox.get(job.id, "work/rates.py")
    assert found == b"print(1)\nchanged\nchanged\n"


async def test_a_copy_is_found_among_a_great_many_files(services, job, give, use) -> None:
    await give("A", "rates.py", "print(1)\n")
    many = "import os\nos.chdir('work')\nopen('rates.py', 'w').write('print(2)')\n"
    many += "for n in range(1500):\n for c in 'az':\n  open(f'{c}{n:0200}', 'w').close()"
    assert (await use("run_code", code=many)).data["exit_code"] == 0
    assert "print(2)" in (await use("run_code", language="bash", code="cat work/rates.py")).text


async def test_a_copy_that_cannot_be_read_is_not_taken_for_an_empty_one(
    services, job, give, use
) -> None:
    await give("A", "shop.zip", documents.zipped({"app.py": "a = 1\n", "key.txt": "k\n"}))
    code = "cd work/shop; echo 'a = 2' > app.py; mkdir node_modules; echo x >node_modules/x; "
    await use("run_code", language="bash", code=f"{code} chmod 0 node_modules")
    await use(
        "run_code",
        language="bash",
        code="echo 'a = 3' > work/shop/app.py; chmod 0 work/shop/key.txt",
    )
    await services.sandbox.clear(job.id)
    ran = await use("run_code", language="bash", code="cd work/shop; cat app.py key.txt")
    assert "a = 2\nk" in ran.text


async def test_what_is_taken_away_is_no_longer_in_work(services, job, give, use) -> None:
    file = await give("A", "rates.py", PROGRAM)
    await give("B", "other.py", "print(1)")
    await use("run_code", language="bash", code="ls work")
    async with services.database.session() as session:
        (await session.get_one(JobFileRow, (job.id, file))).replaced_by = "B"
    assert "\nother.py\n" in (await use("run_code", language="bash", code="echo; ls work")).text


async def test_without_anything_to_change_there_are_no_copies(services, job, give, use) -> None:
    await give("A", "rates.py", PROGRAM, MaterialUse.FACTS)
    assert "work" not in (await use("run_code", language="bash", code="ls -A")).text.split()


async def test_a_copy_can_be_read_before_any_program_has_run(give, use) -> None:
    await give("A", "page.html", "<h1 class=big>Fares</h1>")
    assert "<h1 class=big>" in (await use("read_file", name="work/page.html")).text


async def test_a_page_to_be_changed_is_read_with_its_tags(give, use) -> None:
    await give("A", "page.html", "<h1 class=big>Fares</h1><p>From 2 euros.</p>")
    await give("B", "other.html", "<h1 class=big>Fares</h1><p>From 2 euros.</p>", MaterialUse.FACTS)
    assert "<h1 class=big>" in (await use("read_file", name="A")).text
    assert "<h1" not in (await use("read_file", name="B")).text


async def test_a_copy_without_its_changes_is_not_handed_over(services, job, give, use) -> None:
    file = await give("A", "rates.py", "print(1)\n")
    other = (
        b"diff --git a/rates.py b/rates.py\n--- a/rates.py\n+++ b/rates.py\n@@ -1 +1 @@\n-x\n+y\n"
    )
    async with services.database.session() as session:
        row = await session.get_one(JobFileRow, (job.id, file))
        row.work_patch_sha256 = await services.blobs.put(other)
    with pytest.raises(ToolFailed, match="could not be restored"):
        await use("register_file", path="work/rates.py")
    assert await services.deliverables.of_job(job.id) == []


# --- handing over ---------------------------------------------------------------------------------


async def test_a_changed_copy_is_known_by_its_place(services, job, give, use) -> None:
    await give("A", "rates.py", PROGRAM)
    await use(
        "run_code",
        code=f"from pathlib import Path\nPath('work/rates.py').write_text({repaired(PROGRAM)!r})",
    )
    await services.sandbox.clear(job.id)
    result = await use("register_file", path="work/rates.py")
    assert result.data["filename"] == "rates.py"
    [stored] = await services.deliverables.of_job(job.id)
    assert (stored.base, stored.kind) == ("A", DeliverableKind.SOFTWARE)
    assert await services.deliverables.data(job.id, stored.id, 1) == repaired(PROGRAM).encode()


async def test_what_was_handed_over_is_what_comes_back(services, job, give, use) -> None:
    """The worker stopped after a program had changed the copy, and before that was stored."""
    await give("A", "rates.py", "print(1)\n")
    await use("run_code", language="bash", code="ls work")
    await services.sandbox.put(job.id, "work/rates.py", b"print(2)\n")
    await use("register_file", path="work/rates.py")
    await services.sandbox.clear(job.id)
    assert "print(2)" in (await use("run_code", language="bash", code="cat work/rates.py")).text


async def test_the_letter_says_what_a_file_with_another_name_is_a_copy_of(
    services, job, give, use
) -> None:
    await give("A", "contract.docx", documents.word_saying("30 days"))
    await services.sandbox.put(job.id, "final.docx", documents.word_saying("14 days"))
    await use("register_file", path="final.docx", changes="A")
    [stored] = await services.deliverables.of_job(job.id)
    assert (stored.base, stored.filename) == ("A", "final.docx")
    with pytest.raises(ToolFailed, match="There is no Q"):
        await use("register_file", path="final.docx", changes="Q")


async def test_another_form_of_a_file_is_registered_as_one(services, job, use) -> None:
    for name in ("plan.png", "plan.svg"):
        await services.sandbox.put(job.id, name, b"<svg xmlns='http://www.w3.org/2000/svg'/>")
    with pytest.raises(ToolFailed, match="none yet"):
        await use("register_file", path="plan.svg", same_as="plan.png")
    assert await services.deliverables.of_job(job.id) == []
    await use("register_file", path="plan.png")
    await use("register_file", path="plan.svg", same_as="plan.png")
    picture, drawing = await services.deliverables.of_job(job.id)
    assert (picture.same_as, drawing.same_as) == (None, picture.id)


async def test_another_form_keeps_no_promise_of_its_own(services, job, use) -> None:
    """A PDF of the page took the place of the letter that was still to be written."""
    deliverables = services.deliverables
    await services.sandbox.put(job.id, "sheet.svg", b"<svg xmlns='http://www.w3.org/2000/svg'/>")
    await services.sandbox.put(job.id, "sheet.pdf", documents.pdf("Water the plants"))
    await use("register_file", path="sheet.svg")
    await deliverables.create(job.id, DeliverableKind.DOCUMENT, "A letter")
    await use("register_file", path="sheet.pdf", same_as="sheet.svg")
    made = await deliverables.of_job(job.id)
    assert [each.current_version for each in made] == [1, 0, 1]


@pytest.mark.parametrize("kind", [None, "design"])
async def test_a_picture_is_the_short_answer_that_was_asked_for(services, job, use, kind) -> None:
    """Otherwise the PDF beside it became the answer, and the promise of paper was lost."""
    async with services.database.session() as session:
        (await session.get_one(JobRow, job.id)).mode = JobMode.DIRECT
    deliverables = services.deliverables
    await deliverables.create(job.id, DeliverableKind.ANSWER, "Owl", "answer.md", used=Used.PAPER)
    for name in ("owl.svg", "owl.pdf"):
        await services.sandbox.put(job.id, name, b"<svg xmlns='http://www.w3.org/2000/svg'/>")
    await use("register_file", path="owl.svg", kind=kind)
    [owl] = await deliverables.of_job(job.id)
    assert (owl.filename, owl.kind, owl.used) == ("owl.svg", DeliverableKind.ANSWER, Used.PAPER)


async def test_a_file_says_where_it_is_used_and_what_to_know_beside_it(services, job, use) -> None:
    await services.deliverables.create(job.id, DeliverableKind.SPREADSHEET, "Hours")
    await services.sandbox.put(job.id, "hours.csv", b"day,hours\n1,8\n")
    line = "The 3rd is missing,\nbecause nobody wrote it down."
    await use("register_file", path="hours.csv", used="elsewhere", beside=line)
    [hours] = await services.deliverables.of_job(job.id)
    assert hours.used == Used.ELSEWHERE
    assert hours.beside == "The 3rd is missing, because nobody wrote it down."
    await services.sandbox.put(job.id, "hours.csv", b"day,hours\n1,8\n3,7\n")
    await use("register_file", path="hours.csv")
    [hours] = await services.deliverables.of_job(job.id)
    assert (hours.used, hours.beside) == (Used.ELSEWHERE, ""), "what it said is about version 1"


async def test_a_picture_can_be_the_answer_itself(services, job, use) -> None:
    await services.deliverables.create(job.id, DeliverableKind.ANSWER, "Owl", "answer.md")
    await services.sandbox.put(job.id, "owl.svg", b'<svg xmlns="http://www.w3.org/2000/svg"/>')
    await use("register_file", path="owl.svg", kind="answer")
    [owl] = await services.deliverables.of_job(job.id)
    assert (owl.kind, owl.filename) == (DeliverableKind.ANSWER, "owl.svg")


async def test_data_beside_an_answer_does_not_take_its_place(services, job, use) -> None:
    await services.deliverables.create(job.id, DeliverableKind.ANSWER, "The two vans")
    await services.sandbox.put(job.id, "vans.csv", b"van,cost\n1,8\n")
    await use("register_file", path="vans.csv")
    found = {each.kind: each.current_version for each in await services.deliverables.of_job(job.id)}
    assert found == {DeliverableKind.ANSWER: 0, DeliverableKind.SPREADSHEET: 1}


async def test_a_page_says_itself_what_to_know(services, job, use) -> None:
    await services.sandbox.put(job.id, "owed.html", b"<title>Owed</title>")
    result = await use("register_file", path="owed.html", beside="Without the last month.")
    assert "in its <aside>" in result.text
    [page] = await services.deliverables.of_job(job.id)
    assert (page.kind, page.used, page.beside) == (DeliverableKind.DOCUMENT, Used.HERE, "")


async def test_a_copy_keeps_its_line_ends(services, job, give, use) -> None:
    """A program that writes text changes them all, and then nobody sees what was changed."""
    mark = b"\xef\xbb\xbf"
    given = mark + b"a = 1\r\nb = 2\r\n"
    await give("A", "Umsatz M\u00e4rz (2).py", given)
    await give("B", "alt.zip", documents.zipped({"src/a.py": given, "src/b.sh": b"ls\n"}))
    await give("C", "ends.py", b"a = 1\r\n")
    code = """
from pathlib import Path
for path in (Path("work/Umsatz M\u00e4rz (2).py"), Path("work/alt/src/a.py")):
    path.write_text(path.read_text("utf-8-sig").replace("b = 2", "b = 3\\nc = 4"), "utf-8")
Path("work/ends.py").write_text(Path("work/ends.py").read_text())
"""
    assert "It ran" in (await use("run_code", code=code)).text
    for path in ("work/Umsatz M\u00e4rz (2).py", "work/alt", "work/ends.py"):
        await use("register_file", path=path)
    one, project, ends = await services.deliverables.of_job(job.id)
    wanted = mark + b"a = 1\r\nb = 3\r\nc = 4\r\n"
    assert (await services.deliverables.data(job.id, one.id, 1)) == wanted
    await services.changes.make(project.id, 1)
    [changed] = (await services.changes.read(job.id, project.id, 1)).files
    assert (changed.path, changed.added, changed.removed) == ("src/a.py", 2, 1)
    # Here it is all that was changed, so it was wanted.
    assert (await services.deliverables.data(job.id, ends.id, 1)) == b"a = 1\n"


@pytest.mark.parametrize("path", ["work/ferry", "work/ferry/ferry"])
async def test_a_project_is_handed_over_whole(services, job, give, use, path) -> None:
    """Also when the agent names the only folder in it, which would make every path another one."""
    await give("A", "ferry.zip", django_project())
    await use("run_code", language="bash", code="echo x > work/ferry/ferry/new.txt")
    await use("register_file", path=path)
    [stored] = await services.deliverables.of_job(job.id)
    assert (stored.base, stored.filename) == ("A", "ferry.zip")
    names = [each.path for each in await services.changes.files(job.id, stored.id, 1)]
    assert "ferry/new.txt" in names
    assert "ferry/ferry/views.py" in names


async def test_a_part_of_a_project_is_no_changed_copy(services, job, give, use) -> None:
    await give("A", "ferry.zip", django_project())
    await services.sandbox.put(job.id, "out/x.py", b"x")
    with pytest.raises(ToolFailed, match="register work/ferry"):
        await use("register_file", path="out", changes="A")
    await give("B", "one.py", "print(1)")
    with pytest.raises(Invalid, match="is one file"):
        await use("register_file", path="out", changes="B")
    await use("run_code", language="bash", code="ls work")
    await use("register_file", path="work/ferry/ferry/requirements.txt", title="Needed")
    assert "Needed" in {each.title for each in await services.deliverables.of_job(job.id)}
