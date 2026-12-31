"""What a person is told about a file when it has arrived."""

import io
import json
import sqlite3
from email.message import EmailMessage
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

import docx
import openpyxl
import pptx
import pytest
from PIL import Image
from sqlalchemy import select

from dobby.contract import Receipt
from dobby.core.errors import Invalid
from dobby.sources.extraction.document import Extracted
from dobby.sources.extraction.hidden import with_secrets
from dobby.sources.extraction.kinds import Given
from dobby.sources.extraction.mail import read_mail
from dobby.store.tables import FileRow
from tests.support import documents
from tests.support.documents import zipped

from .test_odd_files import SLIDES, WORD, declared_as, saved


async def receipt(services, name: str, data: bytes):
    return (await services.files.intake(name, data)).receipt


# --- Text -------------------------------------------------------------------------


async def test_a_pasted_program_is_kept_byte_for_byte(services):
    lines = [f"\tif x[{number}]:\r\n" for number in range(2_998)]
    data = "".join(["class A:  \n", *lines, "\t\n", "   "]).encode()  # and no line break
    file = await services.files.intake("pasted-code.py", data)
    assert await services.blobs.get(file.sha256) == data
    assert (file.receipt.what, file.receipt.unit) == ("3,001 lines of Python", "line")
    assert file.receipt.total == 3_001
    assert not file.receipt.missing


async def test_what_was_not_read_of_a_long_text_is_said(services):
    said = await receipt(services, "server.log", b"2026-12-30 10:00 all is well\n" * 200_000)
    assert (said.what, said.total) == ("200,000 lines", 200_000)
    [missing] = said.missing
    assert missing.text.startswith("Dobby read only the first 172,414 lines itself")


async def test_only_the_beginning_of_a_huge_text_is_read(services, extractor_of_small_texts):
    data = "Größe\n".encode() * 1_000
    path = services.blobs.path(await services.blobs.put(data))
    read = extractor_of_small_texts(path, "sizes.txt")
    assert (read.receipt.what, read.receipt.total) == ("1,001 lines", 1_001)
    assert read.text.startswith("Größe\nGröße\n")
    assert "\ufffd" not in read.text
    assert "Dobby read only the first" in read.note


@pytest.fixture
def extractor_of_small_texts(monkeypatch):
    from dobby.sources.extraction import child, kinds

    monkeypatch.setattr(kinds, "_MOST_TEXT_BYTES", 1_002)  # in the middle of an "ö"
    return lambda path, name: child.read(kinds.Given.stored(path, name))


async def test_rows_are_counted_and_not_lines(services):
    data = b'id;note;amount\n1;"two\nlines";4,50\n\n2;"a;b";5\n'
    said = await receipt(services, "sales.csv", data)
    assert (said.what, said.unit, said.total) == ("2 rows, 3 columns", "row", 2)
    assert (await receipt(services, "names.csv", b"Ann,Lee\nBob,Ray")).what == "2 rows, 2 columns"
    odd = b"size,note\n" + b'3,5" pipe\n' * 100  # a quotation mark without a partner
    assert (await receipt(services, "pipes.csv", odd)).total >= 99


async def test_how_many_rows_of_a_large_table_were_read(services):
    data = b"id,region,amount\n" + b"1000000,north,12.50\n" * 300_000
    said = await receipt(services, "sales.csv", data)
    assert said.what == "300,000 rows, 3 columns"
    assert [each.text for each in said.missing] == [
        "Dobby read only the first 250,000 rows itself; programs use all of them."
    ]


# --- Office -----------------------------------------------------------------------


async def test_a_workbook_names_its_hidden_and_its_empty_sheets(services):
    book = openpyxl.Workbook()
    book.active.title = "May"
    book.active.append(["a", 1])
    book.create_sheet("June")
    secret = book.create_sheet("Rates")
    secret.sheet_state = "hidden"
    secret.append([2])
    said = await receipt(services, "plan.xlsx", saved(book))
    assert (said.what, said.total, said.missing) == ("3 sheets, 1 hidden, June empty", 2, [])


async def test_templates_and_macros_are_named_for_what_they_are(services):
    empty = saved(pptx.Presentation())
    template = declared_as(empty, SLIDES, SLIDES.replace(b"presentation.main", b"template.main"))
    file = await services.files.intake("brand.potx", template)
    assert file.receipt.what == "PowerPoint template, 11 layouts"
    assert not file.receipt.missing
    assert (file.readable, file.has_look) == (False, True)
    assert file.media_type.endswith("presentationml.template")

    macros = b"application/vnd.ms-powerpoint.presentation.macroEnabled.main+xml"
    old = b"application/vnd.openxmlformats-officedocument." + SLIDES
    deck = await services.files.intake("q3.pptm", declared_as(documents.slides(), old, macros))
    assert deck.receipt.what == "2 slides, 11 layouts, with macros"
    assert deck.has_look

    show = declared_as(
        documents.slides(), SLIDES, SLIDES.replace(b"presentation.main", b"slideshow.main")
    )
    for name in ("q3.ppsx", "q3.ppsm", "brand.potm"):
        file = await services.files.intake(name, show)
        assert (file.receipt.what, file.has_look) == ("2 slides, 11 layouts", True), name
    assert (await services.files.intake("letter.dotm", documents.word())).has_look

    letter = declared_as(documents.word(), WORD, WORD.replace(b"document.main", b"template.main"))
    said = await receipt(services, "letter.dotx", letter)
    assert said.what.startswith("Word template, ")
    assert said.what.endswith("1 table, with tracked changes")


async def test_comments_in_a_document_are_not_lost_without_a_word(services):
    document = docx.Document()
    paragraph = document.add_paragraph("The price is 90 euros")
    document.add_comment(paragraph.runs, text="Is that right?", author="Bo", initials="B")
    said = await receipt(services, "offer.docx", saved(document))
    assert [each.text for each in said.missing] == ["1 comment in the margin was not read."]


# --- Other kinds -------------------------------------------------------------------


async def test_a_notebook_gives_cells_and_what_they_printed(services):
    picture = {"image/png": "iVBOR" * 1_000, "text/plain": "<Figure>"}
    outputs = [
        {"output_type": "stream", "text": ["mean 4.2\n"]},
        {"output_type": "display_data", "data": picture},
        {"output_type": "error", "traceback": ["\x1b[31mKeyError\x1b[0m: 'x'"]},
    ]
    book = {
        "metadata": {"language_info": {"name": "python"}},
        "cells": [
            {"cell_type": "markdown", "source": ["# Sales"]},
            {"cell_type": "code", "source": "df.plot()", "execution_count": 7, "outputs": outputs},
        ],
    }
    file = await services.files.intake("sales.ipynb", json.dumps(book).encode())
    assert file.receipt.what == "2 cells, Python, 1 picture"
    async with services.database.session() as session:
        row = await session.get_one(FileRow, file.id)
    text = await services.blobs.get_text(row.text_sha256)
    assert "## Cell 2, code, run 7\ndf.plot()\nPrinted:\nmean 4.2\n" in text
    assert "KeyError: 'x'" in text
    assert "iVBOR" not in text
    assert [part["label"] for part in row.outline] == ["cell 1, text", "cell 2, code, run 7"]


def message(subject: str, body: str) -> EmailMessage:
    mail = EmailMessage()
    mail["From"], mail["To"], mail["Subject"] = "Ann <ann@a.example>", "bo@a.example", subject
    mail["Date"] = "Tue, 03 Nov 2026 10:00:00 +0100"
    mail.set_content(body, cte="base64")
    return mail


async def test_a_mail_is_read_and_its_attachments_become_files(services):
    [owner] = await services.people.everyone()
    mail = message("Réunion à neuf heures", "Voilà le plan.\n")
    mail.add_attachment(b"id,sum\n1,2\n", maintype="text", subtype="csv", filename="plan.csv")
    bad = zipped({"../x": ""})
    mail.add_attachment(bad, maintype="application", subtype="zip", filename="x.zip")
    inner = message("Fwd", "See this")
    inner.add_attachment(b"deep", maintype="text", subtype="plain", filename="deep.txt")
    mail.add_attachment(inner)
    file = await services.files.intake("mail.eml", mail.as_bytes(), owner.id)
    assert file.receipt.what == "Mail message, 3 attachments"
    assert [each.name for each in file.with_it] == ["plan.csv", "Fwd.eml", "deep.txt"]
    assert file.with_it[0].receipt.what == "1 row, 2 columns"
    [missing] = file.receipt.missing
    assert missing.text.startswith("x.zip was left out. This zip was not taken")
    async with services.database.session() as session:
        row = await session.get_one(FileRow, file.id)
        parts = [await session.get_one(FileRow, each.id) for each in file.with_it]
    assert {part.uploaded_by_id for part in parts} == {owner.id}
    text = await services.blobs.get_text(row.text_sha256)
    assert "Subject: Réunion à neuf heures\nAttached: plan.csv, x.zip, Fwd.eml\n\nVoilà" in text


@pytest.mark.parametrize(
    ("sender", "known_as"),
    [
        ('"Müller, Eva" <eva@home.example>, Bo <bo@home.example>', "Müller, Eva, Bo"),
        ("info@school.example", "info@school.example"),  # nothing else says who it was
        ("Undisclosed:;", "Undisclosed:;"),
    ],
)
async def test_whoever_wrote_a_mail_is_named_without_their_address(sender: str, known_as: str):
    """The name stands in the notes of a result, which goes to people the sender does not know."""
    mail = f"From: {sender}\nSubject: Trip\n\nThe price is 412 euros.\n".encode()
    assert read_mail(Given(mail)).author == known_as


async def test_a_database_tells_its_tables(services, tmp_path):
    path = tmp_path / "shop.db"
    database = sqlite3.connect(path)
    database.execute("PRAGMA journal_mode = WAL")  # needs a second file, which nobody hands over
    database.execute('CREATE TABLE "order ""x""" (id INTEGER PRIMARY KEY, amount REAL NOT NULL)')
    database.executemany('INSERT INTO "order ""x""" VALUES (?, 1.5)', [(n,) for n in range(1_200)])
    database.commit()
    database.close()
    before = path.read_bytes()
    file = await services.files.intake("shop.db", before)
    assert file.receipt.what == "SQLite database, 1 table, 1,200 rows"
    assert (file.receipt.unit, file.receipt.total) == ("table", 1)
    async with services.database.session() as session:
        row = await session.get_one(FileRow, file.id)
    text = await services.blobs.get_text(row.text_sha256)
    assert text == '## Table order "x", 1,200 rows\n- id: INTEGER, key\n- amount: REAL, required'
    peek = await services.files.peek(row)
    assert peek.sheets[0].rows[:2] == [["id", "amount"], ["0", "1.5"]]
    assert await services.blobs.get(file.sha256) == before
    broken = await services.files.intake("cut.db", before[:3_000])
    assert not broken.readable


@pytest.mark.parametrize(
    ("name", "data", "what", "missing"),
    [
        ("a.heic", b"\0\0\0\x18ftypheic" + bytes(20), "Photo in Apple's HEIC format", "HEIC"),
        ("plan.dwg", b"AC1032" + bytes(50), "", "opens .dwg drawings. Export it as PDF"),
        ("talk.m4a", b"\0\0\0\x18ftypM4A " + bytes(20), "Sound", "cannot listen"),
        ("talk.mp4", b"\0\0\0\x18ftypisom" + bytes(20), "Video", "cannot watch"),
        ("x.tar.gz", b"\x1f\x8b" + bytes(20), "", "Pack it as a zip"),
        ("letter.msg", b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + bytes(600), "", "Save it as .eml"),
    ],
)  # fmt: skip
async def test_what_cannot_be_used_is_named_honestly(services, name, data, what, missing):
    said = await receipt(services, name, data)
    assert said.what == what
    assert missing in said.missing[0].text


async def test_an_office_file_with_a_password_is_no_old_one(services):
    data = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + "EncryptedPackage".encode("utf-16-le") + bytes(600)
    [missing] = (await receipt(services, "plan.xlsx", data)).missing
    assert (missing.text, missing.act) == ("It has a password. Add a copy without one.", "unlock")


async def test_a_picture_gives_its_size_as_it_is_seen(services):
    photo = io.BytesIO()
    turned = Image.Exif()
    turned[0x0112] = 6
    Image.new("RGB", (400, 300)).save(photo, "JPEG", exif=turned)
    file = await services.files.intake("photo.jpg", photo.getvalue())
    assert (file.receipt.what, file.receipt.missing) == ("Picture, 300 × 400", [])
    assert "no text to quote" in file.note


# --- Projects ----------------------------------------------------------------------


async def test_a_large_project_is_one_item_and_names_what_it_lacks(services):
    files = {f"shop/app/module_{number}.py": "import os\n" for number in range(4_998)}
    files |= {"shop/requirements.txt": "Django==5.2\n", "shop/node_modules/x.js": "x"}
    files |= {"shop/brief.docx": "a document"}  # read when somebody asks for it
    file = await services.files.intake("shop.zip", zipped(files))
    assert file.receipt.what == "5,000 files, Python, without node_modules"
    assert (file.receipt.unit, file.receipt.total) == ("file", 5_000)
    assert file.receipt.not_runnable == ["Django"]
    assert file.readable
    async with services.database.session() as session:
        row = await session.get_one(FileRow, file.id)
    peek = await services.files.peek(row)
    assert (peek.kind, len(peek.members), peek.more) == ("project", 500, 4_500)


async def test_a_zip_that_leads_elsewhere_is_not_kept(services):
    with pytest.raises(Invalid, match="leads out of its own folder"):
        await services.files.intake("a.zip", zipped({"../x": "a"}))
    async with services.database.session() as session:
        assert (await session.scalars(select(FileRow))).all() == []


# --- Secrets -------------------------------------------------------------------------


async def test_where_a_secret_stands_is_noted_and_never_the_secret(services):
    files = {
        "app/.env": "DEBUG=true\nDB_PASSWORD=hunter2hunter2\nTOKEN=Ab1$xyz9\n",
        "app/keys/id_rsa": documents.private_key(),
        "app/main.py": "password = 'admin'\n",
    }
    file = await services.files.intake("app.zip", zipped(files))
    assert [(each.member, each.line, each.kind, each.last) for each in file.receipt.secrets] == [
        ("app/.env", 2, "password", "ter2"),
        ("app/.env", 3, "token", ""),
        ("app/keys/id_rsa", 1, "private key", ""),
    ]
    async with services.database.session() as session:
        row = await session.get_one(FileRow, file.id)
    for value in ("hunter2hunter2", "Ab1$xyz9", documents.private_key().splitlines()[1]):
        assert value not in str(vars(row))


async def test_a_key_of_a_model_provider_is_told_apart(services):
    text = b"Hello\nmy key is sk-ant-api03-abcdefghijklm1234\n"
    [secret] = (await receipt(services, "notes.txt", text)).secrets
    assert (secret.kind, secret.line, secret.last) == ("provider key", 2, "1234")


# --- Its beginning --------------------------------------------------------------------


async def test_the_beginning_of_a_file_is_shown_as_it_is(services):
    async def peek(name: str, data: bytes):
        file = await services.files.intake(name, data)
        async with services.database.session() as session:
            return await services.files.peek(await session.get_one(FileRow, file.id))

    code = await peek("a.py", b"\tx = 1\n" * 100)
    assert (code.kind, code.text.count("\tx = 1"), code.more) == ("code", 60, 41)
    book = await peek("costs.xlsx", documents.workbook())
    assert [sheet.name for sheet in book.sheets] == ["Costs", "Notes"]
    assert book.sheets[0].rows[1][0] == "Bus"
    assert book.sheets[0].formulas == {"B5": "=B2*2"}
    table = await peek("a.tsv", b"a\tb\n" * 9)
    assert (table.sheets[0].rows[0], table.sheets[0].truncated) == (["a", "b"], True)
    pages = await peek("a.pdf", documents.pdf("The first page of some more"))
    assert (pages.kind, pages.text) == ("pages", "The first page of some more")
    assert (await peek("x.bin", bytes(100))).kind == "nothing"


def test_a_project_too_large_to_be_searched_in_time_says_so(tmp_path):
    path = tmp_path / "zip"
    path.write_bytes(zipped({"a.env": "TOKEN=Ab1$xyz9", "b.txt": "b"}))
    given = Given.stored(path, "a.zip", until=0)
    read = with_secrets(Extracted(text="a", receipt=Receipt(total=2)), given)
    assert read.note == "Dobby looked for passwords and keys in 0 of its files."


async def test_what_a_mail_says_after_an_attachment_is_read(services):
    """As Apple Mail writes it, here with a second version of the text in HTML."""
    mail = MIMEMultipart()
    mail["From"] = "ann@a.example"
    for text, kind in (("See the plan.", "plain"), ("<p>Pay by Friday.</p>", "html")):
        mail.attach(MIMEText(text, kind))
        table = MIMEText("id\n1\n", "csv")
        table.add_header("Content-Disposition", "attachment", filename=f"{kind}.csv")
        mail.attach(table)
    versions = MIMEMultipart("alternative")
    versions.attach(MIMEText("Yours, Ann", "plain"))
    versions.attach(MIMEText("<p>Yours, <b>Ann</b></p>", "html"))
    mail.attach(versions)
    file = await services.files.intake("mail.eml", mail.as_bytes())
    async with services.database.session() as session:
        row = await session.get_one(FileRow, file.id)
    text = await services.blobs.get_text(row.text_sha256)
    assert text.endswith("\n\nSee the plan.\n\nPay by Friday.\n\nYours, Ann")
    assert [each.name for each in file.with_it] == ["plain.csv", "html.csv"]


async def test_a_log_that_begins_like_a_mail_is_a_log(services):
    file = await services.files.intake("pasted-log.txt", b"Received: 5 items\nERROR in line 3\n")
    assert file.readable
    assert file.receipt.what == "2 lines"


async def test_a_page_that_is_all_program_is_read_as_one(services):
    page = b"<!doctype html>\n<div id=root></div>\n<script>start()</script>\n"
    file = await services.files.intake("app.html", page)
    assert (file.readable, file.receipt.what) == (True, "3 lines of HTML")


async def test_a_notebook_with_an_odd_output_keeps_its_cells(services):
    cell = {"cell_type": "code", "source": "x = 1", "outputs": ["odd", {"text": ["fine"]}]}
    file = await services.files.intake("a.ipynb", json.dumps({"cells": [cell]}).encode())
    assert (file.readable, file.receipt.what) == (True, "1 cell")


async def test_a_page_that_works_by_its_script_is_read_as_the_program_it_is(services) -> None:
    """Dobby's own interactive pages come back this way, and must not arrive with a warning."""
    page = (
        b"<html><body><h1>Percent at the shop</h1><p>Six questions.</p>"
        b"<script>const answer = 6;</script></body></html>"
    )
    file = await services.files.intake("Percent at the shop.html", page)
    assert file.receipt.missing == []
    assert file.note == ""
    async with services.database.session() as session:
        row = await session.get_one(FileRow, file.id)
    assert "const answer = 6;" in await services.blobs.get_text(row.text_sha256)
