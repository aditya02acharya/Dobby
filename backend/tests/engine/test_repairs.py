"""Jobs that change what a person gave, from the request to the outcome, with every check and the
real sandbox. The work is done by `mock/code`, which goes the way that every repair has to go."""

import io
import re
import subprocess
import zipfile
from pathlib import Path

import docx
import httpx2
import pptx
import pytest

from dobby.contract import (
    CodeChanges,
    CommandKind,
    Deliverable,
    DeliverableKind,
    FileOrigin,
    JobStatus,
    MaterialIn,
    MaterialUse,
    Outcome,
)
from dobby.sandbox.errors import SandboxUnavailable
from dobby.store.tables import JobFileRow, ReproductionRow
from tests.support.faults import django_project, line_of_the_fault, long_program, repaired, trace

from .harness import MODEL, Engine
from .script import Script, submits, use
from .test_whole_jobs import substantial

pytestmark = pytest.mark.real_sandbox
CHANGE = MaterialUse.CHANGE


async def handed(
    engine: Engine, name: str, data: str | bytes, use: MaterialUse | None = None
) -> MaterialIn:
    raw = data if isinstance(data, bytes) else data.encode()
    file = await engine.services.files.intake(name, raw, engine.owner.id)
    return MaterialIn(file_id=file.id, use=use)


async def add_job(engine: Engine, request: str, *files: MaterialIn, **changes) -> str:
    changes.setdefault("model", f"{engine.gateway_id}/mock/code")
    job_id = await engine.add_job(request, **changes)
    await engine.services.materials.add_to_job(job_id, files, engine.owner)
    return job_id


async def about(engine: Engine, job_id: str, outcome: Outcome) -> str:
    checks = await engine.services.checks.list(job_id)
    return "\n".join([str(outcome), *(f"{c.name}: {c.status.value}: {c.summary}" for c in checks)])


async def result(engine: Engine, job_id: str) -> tuple[Deliverable, bytes, CodeChanges]:
    """The one deliverable, its bytes, and what a person sees of the changes."""
    [made] = await engine.services.deliverables.of_job(job_id)
    number = made.current_version
    data = await engine.services.deliverables.data(job_id, made.id, number)
    return made, data, await engine.services.changes.read(job_id, made.id, number)


async def test_a_long_program_comes_back_repaired_with_its_proof(
    engine: Engine, tmp_path: Path
) -> None:
    program = long_program()
    job_id = await add_job(
        engine,
        "This stops with an error since the zones have a space after them. Repair it.",
        await handed(engine, "rates.py", program),
        await handed(engine, "error.txt", trace(program)),
    )
    engine.start()
    outcome = await engine.until_done(job_id)
    assert outcome.status == JobStatus.COMPLETE, await about(engine, job_id, outcome)
    line = line_of_the_fault(program)
    assert f"It failed before with KeyError in line {line} and passes now." in outcome.shown
    assert not any("rates.py changed" in each for each in outcome.disclosures)  # the page shows it
    [seen] = await engine.rows(ReproductionRow, job_id)
    assert (seen.failed, seen.place) == (True, f"rates.py, line {line}")

    made, data, changes = await result(engine, job_id)
    assert (made.filename, made.base, data) == ("rates.py", "A", repaired(program).encode())
    assert [(each.path, each.added, each.removed) for each in changes.files] == [("rates.py", 1, 1)]
    sha = await engine.services.changes.patch(job_id, made.id, made.current_version)
    (tmp_path / "rates.py").write_text(program)
    (tmp_path / "p").write_bytes(await engine.services.blobs.get(sha))
    subprocess.run(["git", "apply", "p"], cwd=tmp_path, check=True)  # noqa: ASYNC221
    assert (tmp_path / "rates.py").read_bytes() == data


async def test_a_second_report_is_repaired_and_goes_with_its_round(engine: Engine) -> None:
    table = 'PLACES = {"Z1": "Hull"}\n\n\ndef place(zone):\n    return PLACES[zone]\n\n\n'
    program = long_program(40).replace("def main():", f"{table}def main():")
    place = program[: program.index("    return PLACES")].count("\n") + 1
    again = (
        f'Traceback (most recent call last):\n  File "/srv/rates.py", line {place}, in place\n'
        "    return PLACES[zone]\nKeyError: 'Z1 '\n"
    )
    job_id = await add_job(
        engine,
        "This stops with an error. Repair it.",
        await handed(engine, "rates.py", program),
        await handed(engine, "error.txt", trace(program)),
    )
    engine.start()
    first = await engine.until_done(job_id)
    assert first.status == JobStatus.COMPLETE, await about(engine, job_id, first)
    _, before, _ = await result(engine, job_id)

    engine.clock.advance(60)
    news = await handed(engine, "error 2.txt", again)
    await engine.tell(job_id, CommandKind.REVISE, "Now it stops with this.", materials=[news])
    second = await engine.until_done(job_id)
    assert second.status == JobStatus.COMPLETE, await about(engine, job_id, second)
    assert f"It failed before with KeyError in line {place} and passes now." in second.shown
    _, both, _ = await result(engine, job_id)
    assert both.decode() == before.decode().replace("PLACES[zone]", "PLACES[zone.strip()]")

    # What was seen in the round that is left behind says nothing about the one that stands again.
    engine.clock.advance(60)
    await engine.tell(job_id, CommandKind.REVISE, from_round=1)
    third = await engine.until_done(job_id)
    told = (third.status, third.headline, third.shown)
    assert told == (first.status, first.headline, first.shown), await about(engine, job_id, third)
    _, stands, _ = await result(engine, job_id)
    assert stands == before


async def test_a_project_that_cannot_run_here_ends_with_its_cause(engine: Engine) -> None:
    reported = (
        'Traceback (most recent call last):\n  File "/srv/ferry/ferry/views.py", line 7, in fare\n'
        "    return HttpResponse(str(RATES[zone]))\nKeyError: 'Z1 '\n"
    )
    job_id = await add_job(
        engine,
        f"Repair this error of our site:\n\n{reported}",
        await handed(engine, "ferry.zip", django_project()),
    )
    engine.start()
    outcome = await engine.until_done(job_id)
    missing = "Django is not installed here, so nobody has seen it work."
    assert (outcome.status, outcome.headline) == (JobStatus.PARTIAL, missing), await about(
        engine, job_id, outcome
    )
    assert outcome.digest.came_of_it == (
        "fare stopped at a space after the key. The repair was not run."
    )
    [question] = outcome.digest.asks
    assert "Django" in f"{question.text} {question.look_for}", "and why, in one question"
    assert len(question.covers) == 4
    made, _, changes = await result(engine, job_id)
    assert [each.path for each in changes.files] == ["ferry/ferry/views.py"]
    assert await engine.services.changes.patch(job_id, made.id, made.current_version)
    checks = await engine.services.checks.list(job_id)
    [proof] = [
        each for check in checks for each in check.proofs if each.label == "To run it yourself"
    ]
    assert "git apply changes.patch\n" in proof.content


async def test_a_workspace_that_is_deleted_in_the_middle_costs_nothing(
    engine: Engine, script: Script, sandbox_server: tuple[str, str]
) -> None:
    program = long_program(40)
    url, token = sandbox_server
    ids: list[str] = []

    def work(request):
        if not request.results("run_code"):
            code = (
                "from pathlib import Path\np = Path('work/rates.py')\n"
                "p.write_text(p.read_text().replace('RATES[zone]', 'RATES[zone.strip()]'))"
            )
            return use(request, "run_code", code=code)
        if not request.results("register_file"):
            headers = {"Authorization": f"Bearer {token}"}
            assert httpx2.delete(f"{url}/jobs/{ids[0]}", headers=headers).is_success
            return use(request, "register_file", path="work/rates.py")
        return submits(request)

    script.triage = substantial(deliverables=[{"kind": "software", "title": "It", "changes": "A"}])
    script.work = work
    given = await handed(engine, "rates.py", program, CHANGE)
    job_id = await add_job(
        engine, "Cope with spaces", given, model=f"{engine.gateway_id}/mock/engine"
    )
    ids.append(job_id)
    engine.start()
    outcome = await engine.until_done(job_id)
    _, data, _ = await result(engine, job_id)
    assert data == repaired(program).encode(), await about(engine, job_id, outcome)


@pytest.mark.parametrize("name", ["rates.py", "offer.docx"])
async def test_after_going_back_the_copy_starts_from_what_stands_again(
    engine: Engine, script: Script, name: str
) -> None:
    """Each round adds its number, and the second is taken back."""
    original = b"rounds = []\n" if name == "rates.py" else document()
    add = (
        "import sys\nfrom pathlib import Path\np = Path('work/{name}')\n"
        "if p.suffix == '.py':\n    p.write_text(p.read_text() + 'rounds += [{round}]\\n')\n"
        "else:\n    import docx\n    d = docx.Document(p)\n"
        "    d.add_paragraph('rounds += [{round}]')\n    d.save(p)\n"
    )

    def adding(number: int):
        def work(request):
            code = add.format(name=name, round=number)
            if not any(call.arguments.get("code") == code for call in request.results("run_code")):
                return use(request, "run_code", code=code)
            if len(request.results("register_file")) < number:
                return use(request, "register_file", path=f"work/{name}")
            return submits(request)

        return work

    async def round_ended(number: int) -> None:
        async def ended() -> bool:
            job = await engine.job(job_id)
            return job.round == number and job.status in (JobStatus.COMPLETE, JobStatus.PARTIAL)

        await engine.until(ended, f"round {number} to end")
        engine.clock.advance(60)

    kind = "software" if name == "rates.py" else "document"
    script.triage = substantial(deliverables=[{"kind": kind, "title": "It", "changes": "A"}])
    script.work = adding(1)
    given = await handed(engine, name, original, CHANGE)
    model = f"{engine.gateway_id}/mock/engine"
    job_id = await add_job(engine, "Add the number of each round", given, model=model)
    engine.start()
    await round_ended(1)
    script.work = adding(2)
    await engine.tell(job_id, CommandKind.REVISE, "Once more.")
    await round_ended(2)
    script.work = adding(3)
    await engine.tell(job_id, CommandKind.REVISE, "Once more.", from_round=1)
    await round_ended(3)

    made, data, _ = await result(engine, job_id)
    words = await engine.services.deliverables.text(job_id, made.id)
    found = [int(each) for each in re.findall(r"rounds \+= \[(\d)\]", words)]
    assert found == [1, 3], data


def document() -> bytes:
    made = docx.Document()
    made.add_heading("Contract", 1)
    made.add_paragraph("The seller delivers in March.")
    made.add_paragraph("Payment is due within 30 days.")
    return _saved(made)


def deck() -> bytes:
    made = pptx.Presentation()
    for title, words in (("Offer", "Two machines"), ("Terms", "Payment within 30 days")):
        slide = made.slides.add_slide(made.slide_layouts[1])
        slide.shapes.title.text = title
        slide.placeholders[1].text = words
    return _saved(made)


def _saved(made) -> bytes:
    written = io.BytesIO()
    made.save(written)
    return written.getvalue()


@pytest.mark.parametrize(("name", "original"), [("contract.docx", document), ("offer.pptx", deck)])
async def test_an_office_file_comes_back_as_it_was_but_for_what_was_asked(
    engine: Engine, name: str, original
) -> None:
    before = original()
    job_id = await add_job(
        engine, "Change “30 days” to “14 days”.", await handed(engine, name, before, CHANGE)
    )
    engine.start()
    outcome = await engine.until_done(job_id)
    made, data, changes = await result(engine, job_id)
    assert (made.filename, made.base) == (name, "A"), await about(engine, job_id, outcome)
    [file] = changes.files
    changed = [line.text for line in file.lines if line.kind != "same"]
    assert ["30 days" in changed[0], "14 days" in changed[1], len(changed)] == [True, True, 2]
    # Nothing was rebuilt: every other part of the package is the one that was given.
    first, second = (zipfile.ZipFile(io.BytesIO(each)) for each in (before, data))
    assert first.namelist().sort() == second.namelist().sort()
    different = {
        each for each in first.namelist()
        if each != "docProps/core.xml" and first.read(each) != second.read(each)
    }  # fmt: skip
    assert different == {{"contract.docx": "word/document.xml"}.get(name, "ppt/slides/slide2.xml")}
    assert any(f"{name} changed" in each for each in outcome.disclosures)


async def test_a_page_of_an_earlier_job_comes_back_as_one_changed_page(engine: Engine) -> None:
    page = (
        '<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Fares</title>'
        '<meta name="viewport" content="width=device-width"></head><body><main><h1>Fares</h1>\n'
        "<p>A ride costs 2 euros.</p>\n</main></body></html>\n"
    )
    services = engine.services
    earlier = await engine.add_job("Show the fares on a page", status=JobStatus.COMPLETE)
    first = await services.deliverables.create(
        earlier, DeliverableKind.INTERACTIVE, "Fares", "fares.html"
    )
    await services.deliverables.write(earlier, first.id, page.encode())
    made = await services.deliverables.export(first.id, 1, "html")
    origin = FileOrigin(how="result", job_id=earlier, deliverable_id=first.id, version=1)
    file = await services.files.take_over(
        made.filename, made.sha256, engine.owner.id, origin, private=False, untrusted=False
    )
    job_id = await add_job(
        engine, "Change “2 euros” to “3 euros”.", MaterialIn(file_id=file.id, use=CHANGE)
    )
    engine.start()
    outcome = await engine.until_done(job_id)
    made, data, changes = await result(engine, job_id)
    assert (made.filename, data.decode()) == ("fares.html", page.replace("2 euros", "3 euros"))
    assert [(each.path, each.added, each.removed) for each in changes.files] == [
        ("fares.html", 1, 1)
    ]
    assert outcome.status == JobStatus.COMPLETE, await about(engine, job_id, outcome)


async def test_a_change_is_stored_before_the_round_closes(
    engine: Engine, script: Script, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The sandbox goes away right after the only program that changed the copy, and is back when
    the step ends. It forgets the workspace after some days, and the next round comes later."""
    run, refused = engine.services.sandbox.exec, list[str]()

    async def away_once(space, argv, **options):
        if "cp -a" in " ".join(argv) and not refused:
            refused.append(space)
            raise SandboxUnavailable("The sandbox is away.")
        return await run(space, argv, **options)

    def work(request):
        if not request.results("run_code"):
            return use(request, "run_code", language="bash", code="echo 'print(2)' > work/a.py")
        return submits(request)

    monkeypatch.setattr(engine.services.sandbox, "exec", away_once)
    script.work = work
    file = await handed(engine, "a.py", "print(1)\n", CHANGE)
    job_id = await add_job(engine, "Change it.", file, model=f"{engine.gateway_id}/{MODEL}")
    engine.start()
    await engine.until_done(job_id)
    assert refused == [job_id]
    [row] = await engine.rows(JobFileRow, job_id)
    assert row.work_patch_sha256
