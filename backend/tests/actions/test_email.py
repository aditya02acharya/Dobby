import asyncio
from dataclasses import dataclass
from datetime import timedelta

import pytest
from pydantic import SecretStr

from dobby.actions.addresses import hosts_in, remarks
from dobby.actions.email import EmailExecutor
from dobby.actions.executors import EffectFailed, EffectUnknown, Executors
from dobby.actions.ledger import Actions
from dobby.actions.mail import Letter, Mailer, MailFile
from dobby.contract import ActionDecision, ActionStatus, Deliverable, DeliverableKind
from dobby.core.errors import Conflict, Invalid, Unavailable
from dobby.services import build_services
from dobby.store.tables import DeliverableRow, DeliverableVersionRow
from tests.support.rows import MOMENT, job_row
from tests.support.smtp import running_mail_server

from .conftest import change

LETTER = Letter(key="act_1", to=["bob@example.com"], subject="Offer", body="Dear Bob")


@dataclass(frozen=True)
class Exported:
    filename: str
    media_type: str
    sha256: str


class OneReport:
    """`Deliverables` with one report, whose rows are real."""

    def __init__(self, services):
        self.services = services
        self.data = b"%PDF the first version"
        self.stale = None

    async def of_job(self, job_id):
        async with self.services.database.session() as session:
            row = await session.get(DeliverableRow, "dlv_1")
            versions = await session.get(DeliverableVersionRow, ("dlv_1", 1))
            return [
                Deliverable.model_validate(row).model_copy(
                    update={
                        "formats": ["pdf", "md"],
                        "stale_reason": self.stale,
                        "versions": [versions],
                    }
                )
            ]

    async def render(self, deliverable_id, version):
        return 1

    async def export(self, deliverable_id, version, fmt):
        return Exported(
            f"report.{fmt}", "application/pdf", await self.services.blobs.put(self.data)
        )


@pytest.fixture
async def server():
    async with running_mail_server() as server:
        yield server


@pytest.fixture
def mail_settings(settings, server):
    return settings.model_copy(
        update={
            "smtp_host": "127.0.0.1",
            "smtp_port": server.port,
            "smtp_starttls": False,
            "smtp_from": "dobby@own.example",
            "own_domains": ["own.example"],
        }
    )


@pytest.fixture
async def report(services, job):
    async with services.database.session() as session:
        session.add(
            DeliverableRow(
                id="dlv_1",
                job_id=job,
                kind=DeliverableKind.DOCUMENT,
                title="Report",
                filename="report.md",
                media_type="text/markdown",
                current_version=1,
                created_at=MOMENT,
            )
        )
        await session.flush()
        session.add(version(1, MOMENT))
    return OneReport(services)


def version(number, at):
    return DeliverableVersionRow(
        deliverable_id="dlv_1",
        number=number,
        author="agent",
        size_bytes=1,
        sha256="0" * 64,
        created_at=at,
    )


@pytest.fixture
def executor(services, mail_settings, report):
    return EmailExecutor(
        Mailer(mail_settings),
        report,
        services.blobs,
        services.database,
        services.clock,
        mail_settings,
    )


@pytest.fixture
def actions(services, policy, executor):
    return Actions(
        services.database, services.events, services.clock, policy, Executors.of([executor])
    )


async def approve(actions, action, ann):
    decision = ActionDecision(approve=True, fingerprint=action.fingerprint)
    return await actions.decide(action.id, decision, ann)


async def test_what_was_approved_is_what_arrives(actions, server, job, ann):
    action = await actions.propose(
        job,
        "email",
        {
            "to": ["bob@Example.COM", "ann@own.example"],
            "cc": ["bob@example.com", "eve@example.org"],
            "bcc": ["archive@own.example"],
            "subject": "Übersicht – offer",
            "body": "Dear Bob,\n.a line that starts with a dot\nGrüße",
            "attachments": [{"filename": "report.md"}],
        },
    )
    assert action.verb == "share"
    assert action.destination_note == "outside your organisation: example.com, example.org"
    assert action.preview == (
        "From: dobby@own.example\n"
        "To: bob@example.com, ann@own.example\n"
        "Cc: eve@example.org\n"
        "Hidden copy to: archive@own.example\n"
        "Subject: Übersicht – offer\n"
        "Attached: report.pdf (version 1 of “Report”, 22 bytes)\n"
        "\n"
        "Dear Bob,\n.a line that starts with a dot\nGrüße"
    )
    await approve(actions, action, ann)
    result = await actions.run(action.id)
    assert result.status == ActionStatus.CONFIRMED
    assert "queued as 1A2B" in result.receipt
    assert f"<{action.id}@own.example>" in result.receipt

    [(sender, recipients)] = server.envelopes
    assert sender == "dobby@own.example"
    assert recipients == [
        "bob@example.com",
        "ann@own.example",
        "eve@example.org",
        "archive@own.example",
    ]
    [message] = server.messages
    assert message["Subject"] == "Übersicht – offer"
    assert message["Message-ID"] == f"<{action.id}@own.example>"
    assert "archive@" not in server.raw[0].decode()
    text = message.get_body().get_content()
    assert text.splitlines() == ["Dear Bob,", ".a line that starts with a dot", "Grüße"]
    [attachment] = message.iter_attachments()
    assert (attachment.get_filename(), attachment.get_content()) == (
        "report.pdf",
        b"%PDF the first version",
    )


async def test_the_approved_attachment_goes_out_even_if_an_export_would_differ_now(
    actions, server, report, job, ann
):
    action = await actions.propose(job, "email", an_email(attachments=[{"filename": "report.md"}]))
    await approve(actions, action, ann)
    report.data = b"%PDF something else"
    await actions.run(action.id)
    [attachment] = server.messages[0].iter_attachments()
    assert attachment.get_content() == b"%PDF the first version"


async def test_the_same_version_laid_out_anew_is_the_same_letter(actions, report, server, job, ann):
    """An upgrade can change the bytes of a file that nobody has changed."""
    letter = an_email(attachments=[{"filename": "report.md"}])
    action = await actions.propose(job, "email", letter)
    await approve(actions, action, ann)
    assert (await actions.run(action.id)).status == ActionStatus.CONFIRMED
    report.data = b"%PDF the first version, as a newer Dobby writes it"
    assert (await actions.propose(job, "email", letter, once_more=False)).id == action.id
    other = an_email(attachments=[{"filename": "report.md", "format": "md"}])
    assert (await actions.propose(job, "email", other, once_more=False)).id != action.id
    moved = an_email(to=["Bob@example.com"], attachments=letter["attachments"])
    assert (await actions.propose(job, "email", moved, once_more=False)).id == action.id


async def test_a_new_version_of_an_attachment_ends_the_approval(
    services, actions, server, job, ann
):
    action = await actions.propose(job, "email", an_email(attachments=[{"filename": "report.md"}]))
    await approve(actions, action, ann)
    async with services.database.session() as session:
        session.add(version(2, MOMENT + timedelta(days=365)))
        (await session.get_one(DeliverableRow, "dlv_1")).current_version = 2
    result = await actions.run(action.id)
    assert result.status == ActionStatus.VOIDED
    assert "Report changed after this was proposed" in result.receipt
    assert server.raw == []


async def test_a_version_stored_while_the_email_was_being_prepared_counts_as_newer(
    services, actions, report, server, job, ann
):
    export = report.export

    async def slow_export(deliverable_id, number, fmt):
        async with services.database.session() as session:
            session.add(version(2, services.clock.now() - timedelta(seconds=1)))
            (await session.get_one(DeliverableRow, "dlv_1")).current_version = 2
        return await export(deliverable_id, number, fmt)

    report.export = slow_export
    action = await actions.propose(job, "email", an_email(attachments=[{"filename": "report.md"}]))
    await approve(actions, action, ann)
    assert (await actions.run(action.id)).status == ActionStatus.VOIDED
    assert server.raw == []


async def test_an_attachment_that_became_stale_ends_the_approval(
    services, actions, server, job, ann
):
    action = await actions.propose(job, "email", an_email(attachments=[{"filename": "report.md"}]))
    await approve(actions, action, ann)
    await change(services, DeliverableRow, "dlv_1", stale_reason="The total changed.")
    assert (await actions.run(action.id)).status == ActionStatus.VOIDED
    assert server.raw == []


async def test_an_attachment_whose_bytes_were_damaged_is_not_sent(
    services, actions, server, job, ann
):
    action = await actions.propose(job, "email", an_email(attachments=[{"filename": "report.md"}]))
    await approve(actions, action, ann)
    for path in services.settings.blob_dir.rglob("*"):
        if path.is_file():
            path.chmod(0o600)
            path.write_bytes(b"swapped")
    result = await actions.run(action.id)
    assert result.status == ActionStatus.FAILED
    assert server.raw == []


def an_email(**changes):
    return {"to": ["bob@example.com"], "subject": "Offer", "body": "Dear Bob"} | changes


@pytest.mark.parametrize(
    "request_",
    [
        an_email(to=["Bob <bob@example.com>"]),
        an_email(to=["bob@example.com\nBcc: eve@example.org"]),
        an_email(to=["bob@example.com, eve@example.org"]),
        an_email(to=["bob@example.com>\r\nRCPT TO:<eve@example.org"]),
        an_email(to=["bob@localhost"]),
        an_email(to=["bob..smith@example.com"]),
        an_email(to=[".bob@example.com"]),
        an_email(to=["b\u043eb@example.com"]),  # a Cyrillic o
        an_email(to=[]),
        an_email(to=[f"person{n}@example.com" for n in range(51)]),
        an_email(subject="Offer\r\nBcc: eve@example.org"),
        an_email(subject="Offer\u2028Bcc: eve@example.org"),
        an_email(body="It costs 40 euros [^c12]."),
        an_email(body="x" * 100_001),
        an_email(sender="boss@own.example"),
        an_email(attachments=[{"filename": "salaries.xlsx"}]),
        an_email(attachments=[{"filename": "report.md", "version": 7}]),
    ],
)
async def test_what_is_refused_before_anyone_is_asked(actions, job, request_):
    with pytest.raises(Invalid):
        await actions.propose(job, "email", request_)
    assert await actions.of_job(job) == []


async def test_characters_that_cannot_be_stored(actions, job):
    with pytest.raises(Invalid):
        await actions.propose(job, "email", an_email(body="half a \ud83d character"))
    action = await actions.propose(job, "email", an_email(body="a\x00b"), reason="c\x00d")
    assert "a[U+0000]b" in action.preview
    assert action.reason == "c[U+0000]d"


async def test_a_stale_deliverable_is_not_offered(actions, report, job):
    report.stale = "The total changed in costs.xlsx."
    with pytest.raises(Invalid, match="out of date"):
        await actions.propose(job, "email", an_email(attachments=[{"filename": "report.md"}]))


async def test_too_large_attachments(actions, report, job):
    report.data = b"x" * 20_000_001
    with pytest.raises(Invalid, match="20 MB"):
        await actions.propose(job, "email", an_email(attachments=[{"filename": "report.md"}]))


async def test_words_a_person_cannot_see_are_shown(actions, job):
    action = await actions.propose(job, "email", an_email(body="Pay 100\u202e\u200b euros"))
    assert "Pay 100[U+202E][U+200B] euros" in action.preview


async def test_a_look_alike_domain_is_pointed_out(actions, job):
    action = await actions.propose(job, "email", an_email(to=["ann@\u043ewn.example"]))
    assert action.destination == "ann@xn--wn-emc.example"
    assert "mixes Cyrillic and Latin letters" in action.destination_note


@pytest.mark.parametrize(
    ("host", "part"),
    [
        ("own.example", None),
        ("mail.own.example", None),
        ("0wn.example", "resembles your own own.example"),
        ("own.example.pay.net", "resembles your own own.example"),
        ("own.example-pay.net", "resembles your own own.example"),
        ("pay-own.example.net", "resembles your own own.example"),
        ("elsewhere.org", "outside your organisation"),
    ],
)
def test_what_is_said_about_a_destination(host, part):
    found = "; ".join(remarks(hosts_in(f"ann@{host}"), ["own.example"]))
    assert found == "" if part is None else part in found


@pytest.mark.parametrize(
    ("shown", "said"),
    [
        ("münchen.de", 'is displayed as "münchen.de"'),
        ("пример.com", 'is displayed as "пример.com", written in Cyrillic letters'),
        ("東京カレー.jp", "written in Chinese and Katakana letters"),
        ("bücher.рф", "written in Cyrillic letters"),
        ("\u0430pple.com", "mixes Cyrillic and Latin letters to look like another"),
    ],
)
def test_foreign_letters_are_only_called_a_trick_where_they_are_mixed(shown, said):
    [host] = hosts_in(f"ann@{shown}")
    [remark] = remarks([host], [])
    assert remark.startswith(host)
    assert remark.endswith(said)


@pytest.mark.parametrize("own", ["*.own.example", "https://own.example/", "Own.Example"])
def test_our_own_domain_however_the_administrator_wrote_it(own):
    assert remarks(["mail.own.example"], [own]) == []


def test_a_short_name_of_ours_inside_another_word():
    assert remarks(["banana.com.br"], ["a.com"]) == ["outside your organisation"]


async def test_without_a_mail_server_nobody_is_asked(services, policy, report, job):
    executor = EmailExecutor(
        Mailer(services.settings),
        report,
        services.blobs,
        services.database,
        services.clock,
        services.settings,
    )
    ledger = Actions(
        services.database, services.events, services.clock, policy, Executors.of([executor])
    )
    with pytest.raises(Unavailable, match="not set up"):
        await ledger.propose(job, "email", an_email())


async def test_a_different_sender_ends_the_approval(
    services, policy, actions, mail_settings, report, server, job, ann
):
    action = await actions.propose(job, "email", an_email())
    await approve(actions, action, ann)
    settings = mail_settings.model_copy(update={"smtp_from": "other@own.example"})
    executor = EmailExecutor(
        Mailer(settings), report, services.blobs, services.database, services.clock, settings
    )
    restarted = Actions(
        services.database, services.events, services.clock, policy, Executors.of([executor])
    )
    assert (await restarted.run(action.id)).status == ActionStatus.VOIDED
    assert server.raw == []


# --- What the mail server says ------------------------------------------------------------------


async def test_one_refused_recipient_stops_the_letter_for_all(mail_settings, server):
    server.refuse = {"eve@example.org"}
    letter = Letter(key="a", to=["bob@example.com", "eve@example.org"], subject="S", body="B")
    with pytest.raises(EffectFailed, match=r"eve@example\.org \(5\.1\.1 no such user\)"):
        await Mailer(mail_settings).send(letter, MOMENT)
    assert server.raw == []


async def test_a_refusal_after_the_text_is_a_certain_failure(mail_settings, server):
    server.after_data = "554 5.7.1 looks like spam"
    with pytest.raises(EffectFailed, match="looks like spam"):
        await Mailer(mail_settings).send(LETTER, MOMENT)


async def test_silence_after_the_text_leaves_it_open(mail_settings, server):
    server.after_data = ""
    with pytest.raises(EffectUnknown, match="may have been sent"):
        await Mailer(mail_settings).send(LETTER, MOMENT)


async def test_a_line_that_breaks_before_the_end_of_the_text_sends_nothing(mail_settings, server):
    server.hang_up_after = 1_000
    large = MailFile("a.bin", "application/octet-stream", b"x" * 20_000_000)
    letter = Letter(key="a", to=["bob@example.com"], subject="S", body="B", files=[large])
    with pytest.raises(EffectFailed, match="before it had the whole message"):
        await Mailer(mail_settings).send(letter, MOMENT)


async def test_a_message_that_cannot_be_written_is_a_certain_failure(mail_settings, server):
    letter = Letter(key="a", to=["bob..smith@example.com"], subject="S", body="B")
    with pytest.raises(EffectFailed, match="could not be put together"):
        await Mailer(mail_settings).send(letter, MOMENT)
    assert server.envelopes == []


async def test_no_server_means_nothing_was_sent(mail_settings):
    closed = await asyncio.start_server(lambda *_: None, "127.0.0.1", 0)
    port = closed.sockets[0].getsockname()[1]
    closed.close()
    await closed.wait_closed()
    settings = mail_settings.model_copy(update={"smtp_port": port})
    with pytest.raises(EffectFailed):
        await Mailer(settings).send(LETTER, MOMENT)


async def test_a_server_without_encryption_is_refused_when_encryption_is_asked_for(mail_settings):
    settings = mail_settings.model_copy(
        update={
            "smtp_starttls": True,
            "smtp_username": "dobby",
            "smtp_password": SecretStr("hunter2-hunter2"),
        }
    )
    with pytest.raises(EffectFailed) as failed:
        await Mailer(settings).send(LETTER, MOMENT)
    assert "hunter2" not in failed.value.message


async def test_a_password_that_smtp_cannot_carry(mail_settings, server):
    server.offers = ("AUTH PLAIN",)
    settings = mail_settings.model_copy(
        update={"smtp_username": "dobby", "smtp_password": SecretStr("grün-7")}
    )
    with pytest.raises(EffectFailed, match="signing in") as failed:
        await Mailer(settings).send(LETTER, MOMENT)
    assert "\\xfc" not in failed.value.message
    assert server.raw == []


async def test_a_subject_is_checked_again_where_headers_are_written(mail_settings, server):
    letter = Letter(key="a", to=["bob@example.com"], subject="S\nBcc: eve@example.org", body="B")
    with pytest.raises(EffectFailed):
        await Mailer(mail_settings).send(letter, MOMENT)
    assert server.raw == []


async def test_long_lines_and_line_endings(mail_settings, server):
    body = "word " * 400 + "\n\n.\nEnd"
    await Mailer(mail_settings).send(
        Letter(key="a", to=["bob@example.com"], subject="é" * 200, body=body), MOMENT
    )
    assert all(len(line) <= 998 for line in server.raw[0].split(b"\r\n"))
    assert server.raw[0].count(b"\n") == server.raw[0].count(b"\r\n")
    [message] = server.messages
    assert message["Subject"] == "é" * 200
    assert message.get_body().get_content().splitlines() == body.splitlines()


async def test_two_decisions_cannot_send_two_letters(actions, server, job, ann):
    action = await actions.propose(job, "email", an_email())
    await approve(actions, action, ann)
    await asyncio.gather(*(actions.run(action.id) for _ in range(3)))
    with pytest.raises(Conflict):
        await actions.propose(job, "email", an_email(body="Changed"), replaces_id=action.id)
    assert len(server.raw) == 1


async def test_a_finished_deliverable_from_the_product_itself(mail_settings, server, clock):
    services = build_services(mail_settings, clock)
    await services.prepare()
    try:
        async with services.database.session() as session:
            row = job_row()
            session.add(row)
        report = await services.deliverables.create(row.id, DeliverableKind.DOCUMENT, "Report")
        await services.deliverables.write(row.id, report.id, b"# Report\n\nAll is well.\n")
        wanted = an_email(attachments=[{"filename": report.filename}])
        action = await services.actions.propose(row.id, "email", wanted)
        assert (await services.actions.propose(row.id, "email", wanted)).id == action.id
        [owner, *_] = await services.people.everyone()
        await approve(services.actions, action, owner)
        assert (await services.actions.run(action.id)).status == ActionStatus.CONFIRMED
    finally:
        await services.close()
    [attachment] = server.messages[0].iter_attachments()
    assert attachment.get_filename() in action.preview
    assert attachment.get_payload(decode=True)
