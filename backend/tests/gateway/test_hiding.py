"""What people hand over with a secret in it reaches no model with it."""

import json
import zipfile
from datetime import timedelta

import pytest
from pydantic import BaseModel
from sqlalchemy import select

from dobby.contract import CommandKind, CommandTiming, Effect, SpendPurpose
from dobby.core.errors import DobbyError
from dobby.gateway.conversation import sign
from dobby.gateway.types import ToolSpec
from dobby.store.tables import CommandRow, JobFileRow, JobRow, QuestionRow
from tests.support import documents
from tests.support.documents import zipped
from tests.support.rows import MOMENT, job_file, job_row

from .scripted import FINE, delta, piece, refusal, scripted_gateway, stream, usage

PASSWORD = 'hunter2"hunter2é'
KEY = documents.private_key(32)
LINES = KEY.splitlines()


class Verdict(BaseModel):
    fine: bool


@pytest.fixture
async def job(services) -> JobRow:
    """Its project holds a key and a password, and so do the words of the person."""
    files = {".env": f"DB_PASSWORD={PASSWORD}\n", "id_rsa": KEY, "a.py": "user = 'admin'"}
    file = await services.files.intake("app.zip", zipped(files))
    async with services.database.session() as session:
        row = job_row(
            request="Deploy it. The token is token=Rq71-xkcd-0042", limits={"budget_usd": "10"}
        )
        session.add(row)
        session.add(job_file(row.id, file.id))
    return row


@pytest.fixture
async def gateway(services, job):
    return await scripted_gateway(services, job.id)


def sent(gateway) -> str:
    """All that went out, with JSON inside JSON taken apart as well."""
    whole = json.dumps(gateway.requests, ensure_ascii=False)
    while (plain := whole.replace("\\\\", "\\").replace('\\"', '"')) != whole:
        whole = plain
    return whole


def assert_hidden(gateway) -> None:
    whole = sent(gateway)
    for value in (PASSWORD, "Rq71-xkcd-0042", *LINES[1:-1]):
        assert value not in whole
        assert json.dumps(value)[1:-1] not in whole


numbered = "\n".join(f"{number:4}  {line}" for number, line in enumerate(LINES, 1))
changed = "\n".join(f"-{line}" for line in LINES)


@pytest.mark.parametrize("text", [KEY, numbered, changed, repr(KEY), f"DB_PASSWORD={PASSWORD}"])
async def test_a_secret_is_hidden_in_whichever_form_it_is_printed(gateway, text):
    gateway.answers = [stream(*FINE)]
    result = {"role": "tool", "tool_call_id": "c1", "content": text}
    await gateway.client.complete(gateway.call(messages=[result]))
    assert_hidden(gateway)
    assert "[hidden " in sent(gateway)


@pytest.mark.parametrize("preset", ["custom", "openai", "anthropic"])
async def test_every_string_of_a_call_is_gone_through(services, job, preset):
    """Whichever API carries it, and also what the model wrote itself in an earlier turn."""
    gateway = await scripted_gateway(services, job.id, preset=preset, key="k")
    arguments = json.dumps({"files": [{"text": KEY}], "to": PASSWORD})
    made = {"id": "c1", "type": "function", "function": {"name": "run", "arguments": arguments}}
    said = {"role": "assistant", "content": f"It is {PASSWORD}", "tool_calls": [made]}
    kept = [
        {"type": "thinking", "thinking": f"{PASSWORD}, then", "signature": "sealed"},
        {"type": "text", "text": PASSWORD},
        {"type": "tool_use", "id": "c1", "name": "run", "input": json.loads(arguments)},
    ]
    ref = gateway.model_ref
    gateway.answers = [refusal(400, "No.")]  # an answer would look different from each API
    call = gateway.call(
        system=f"Brief: {PASSWORD}",
        messages=[
            {"role": "user", "content": [{"type": "text", "text": KEY}]},
            sign(said, ref, kept, "messages") if preset == "anthropic" else sign(said, ref),
            {"role": "tool", "tool_call_id": "c1", "content": PASSWORD},
        ],
        tools=[
            ToolSpec(
                "run",
                f"Runs {PASSWORD}",
                {"type": "object", "properties": {"to": {"type": "string", "description": KEY}}},
            )
        ],
    )
    with pytest.raises(DobbyError):
        await gateway.client.complete(call)
    assert gateway.requests
    assert_hidden(gateway)
    assert "sealed" not in sent(gateway)  # changed, it would be refused
    assert call.system == f"Brief: {PASSWORD}"  # what is recorded stays whole


async def test_a_judgement_and_its_second_try_are_gone_through(gateway):
    gateway.answers = [
        stream(delta(content=f'{{"fine": "{PASSWORD}"'), delta("stop"), usage()),
        stream(delta(content='{"fine": true}'), delta("stop"), usage()),
    ]
    call = gateway.call(f"Is this fine?\n{numbered}\n{PASSWORD}")
    assert (await gateway.client.structured(call, Verdict)).fine
    assert len(gateway.requests) == 2
    assert_hidden(gateway)


async def test_ordinary_words_stay(gateway):
    gateway.answers = [stream(*FINE)]
    await gateway.client.complete(gateway.call("The user is admin. DB_PASSWORD is set."))
    assert "The user is admin. DB_PASSWORD is set." in sent(gateway)


async def test_what_people_say_later_is_hidden_too_and_numbers_stay(services, job, gateway):
    gateway.answers = [stream(*FINE)]
    first = "token=Rq71-xkcd-0042 and " + PASSWORD
    await gateway.client.complete(gateway.call(first))
    before = gateway.requests[-1]["messages"][-1]["content"]
    assert before == "token=[hidden 1] and [hidden 2]"

    later = await services.files.intake("b.env", b"API_KEY=Zq9-first-88\n")
    async with services.database.session() as session:
        at = MOMENT + timedelta(minutes=5)
        command = CommandRow(
            job_id=job.id,
            number=1,
            kind=CommandKind.STEER,
            timing=CommandTiming.AFTER_STEP,
            text="The password=Wolf-Hall-77",
            by="Ann",
            at=at,
        )
        question = QuestionRow(
            job_id=job.id,
            number=1,
            text="Which?",
            why="It has to be known.",
            changes=Effect.RESULT,
            asked=True,
            answer="secret: Nine_Lives9",
            asked_at=MOMENT,
            answered_at=at + timedelta(minutes=1),
        )
        item = job_file(job.id, later.id, "b.env", "B")
        item.added_at = at + timedelta(minutes=2)
        session.add_all([command, question, item])
        old = await session.get_one(JobFileRow, (job.id, await _first_file(session, job.id)))
        old.removed_at = at
    text = f"{first}, Wolf-Hall-77, Nine_Lives9, Zq9-first-88"
    await gateway.client.complete(gateway.call(text))
    after = gateway.requests[-1]["messages"][-1]["content"]
    assert after == f"{before}, [hidden 4], [hidden 5], [hidden 6]"


async def _first_file(session, job_id: str) -> str:
    query = select(JobFileRow.file_id).where(JobFileRow.job_id == job_id, JobFileRow.letter == "A")
    return (await session.scalars(query)).one()


async def test_a_person_can_let_the_models_see_one_file(services, job, gateway):
    gateway.answers = [stream(*FINE)]
    async with services.database.session() as session:
        row = await session.get_one(JobFileRow, (job.id, await _first_file(session, job.id)))
        row.show_secrets = True
    await gateway.client.complete(gateway.call(f"Rq71-xkcd-0042 {PASSWORD}"))
    assert gateway.requests[-1]["messages"][-1]["content"] == f"[hidden 1] {PASSWORD}"


async def test_a_call_without_a_job_is_searched_itself(gateway):
    """Lessons are drawn from a job in a call that does not belong to it."""
    gateway.answers = [stream(*FINE)]
    call = gateway.call(f"token=Rq71-xkcd-0042\n{KEY}", system="It is Rq71-xkcd-0042")
    call.job_id, call.purpose = None, SpendPurpose.LEARNING
    await gateway.client.complete(call)
    [system, user] = gateway.requests[-1]["messages"]
    assert system["content"] == "It is [hidden 1]"
    assert not any(line in user["content"] for line in LINES[1:-1])


async def test_the_answer_may_name_what_is_hidden(gateway):
    gateway.answers = [
        stream(piece("run", '{"with": "[hidden 1]"}', index=0, id="c1"), delta("tool_calls"))
    ]
    turn = await gateway.client.complete(gateway.call("Go"))
    assert turn.tool_calls[0].arguments == {"with": "[hidden 1]"}


LONG = "Vb52-xyzzy-771_Zk88-plugh-93"


@pytest.fixture
async def long_token(services, job) -> None:
    file = await services.files.intake("b.env", f"API_TOKEN={LONG}\n".encode())
    async with services.database.session() as session:
        session.add(job_file(job.id, file.id, "b.env", "B"))


@pytest.mark.usefixtures("long_token")
@pytest.mark.parametrize("cut", [1, 9, 14, 20, 27])
async def test_a_token_that_was_cut_in_two_does_not_show_the_larger_piece(gateway, cut):
    """As by a tool that shows a part of a text, or in a line that was broken."""
    gateway.answers = [stream(*FINE)]
    text = f"starts {LONG[:cut]}\n[… left out …]\n{LONG[cut:]} ends"
    await gateway.client.complete(gateway.call(text))
    left = gateway.requests[-1]["messages"][-1]["content"]
    pieces = ["[hidden 4]" if len(each) >= 14 else each for each in (LONG[:cut], LONG[cut:])]
    assert left == f"starts {pieces[0]}\n[… left out …]\n{pieces[1]} ends"


async def test_the_words_a_secret_begins_with_stay(services, gateway, job):
    file = await services.files.intake("b.env", b"DB_PASSWORD=postgresql-production-1x\n")
    async with services.database.session() as session:
        session.add(job_file(job.id, file.id, "b.env", "B"))
    gateway.answers = [stream(*FINE)]
    await gateway.client.complete(gateway.call("Use postgresql-p, not postgresql-production-1x"))
    left = gateway.requests[-1]["messages"][-1]["content"]
    assert left == "Use postgresql-p, not [hidden 4]"


@pytest.mark.parametrize(
    ("name", "source"),
    [
        (
            "page.html",
            "<p>Welcome to our shop</p><script>const API_KEY = 'Zx91kfQ0dkfj29'</script>",
        ),
        ("app.html", "<div id=root></div><script>const API_KEY = 'Zx91kfQ0dkfj29'</script>"),
        ("damaged.ipynb", '{"cells": [{"source": ["token = \\"Zx91kfQ0dkfj29\\""'),
    ],
)
async def test_what_only_the_source_of_a_file_shows_is_hidden_too(
    services, gateway, job, name, source
):
    """The text read from a page leaves out its scripts, but a program prints them."""
    file = await services.files.intake(name, source.encode())
    assert [each.last for each in file.receipt.secrets] == ["fj29"]
    async with services.database.session() as session:
        session.add(job_file(job.id, file.id, name, "B"))
    gateway.answers = [stream(*FINE)]
    await gateway.client.complete(gateway.call(source))
    assert "Zx91kfQ0dkfj29" not in sent(gateway)
    assert "[hidden 4]" in sent(gateway)


async def test_a_value_is_hidden_as_it_came_out_of_an_address(services, gateway, job):
    file = await services.files.intake("b.env", b"DB=postgres://bob:p%40ss-W0rd%219@db/shop\n")
    async with services.database.session() as session:
        session.add(job_file(job.id, file.id, "b.env", "B"))
    gateway.answers = [stream(*FINE)]
    await gateway.client.complete(gateway.call("no entry for bob with p@ss-W0rd!9"))
    assert "p@ss-W0rd!9" not in sent(gateway)


async def test_a_project_with_many_secrets_is_gone_through_once(
    services, job, gateway, monkeypatch
):
    """Opened anew for each, a large one took longer than the database waits, and calls failed."""
    files = {f"{n}.env": f"API_KEY=Zq9-first-88-{n}\n" for n in range(40)}
    file = await services.files.intake("b.zip", zipped(files))
    async with services.database.session() as session:
        session.add(job_file(job.id, file.id, "b.zip", "B"))
    opened = []

    class Counted(zipfile.ZipFile):
        def __init__(self, path, *rest):
            opened.append(path)
            super().__init__(path, *rest)

    monkeypatch.setattr("dobby.sources.projects.zipfile.ZipFile", Counted)
    gateway.answers = [stream(*FINE)]
    await gateway.client.complete(gateway.call("Zq9-first-88-39"))
    assert "Zq9-first" not in sent(gateway)
    assert len(opened) == 2  # one for each project
