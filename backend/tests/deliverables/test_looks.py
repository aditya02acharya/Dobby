"""Slides and documents in the look of a file that somebody gave, and nothing else from it."""

import asyncio
import base64
import io
import re
import time
from datetime import UTC, datetime
from typing import Any

import docx
import pptx
import pytest
from docx.oxml import parse_xml
from docx.oxml.ns import nsdecls, qn
from pptx.dml.color import RGBColor
from pptx.enum.dml import MSO_COLOR_TYPE
from pptx.enum.shapes import PP_PLACEHOLDER
from sqlalchemy import func, select

from dobby.contract import DeliverableKind, Look, MaterialIn, MaterialUse
from dobby.core.canonical import sha256
from dobby.core.errors import Invalid
from dobby.core.limited import LimitedProcess
from dobby.deliverables.exports.look import Pattern
from dobby.deliverables.exports.packages import read_package, settled, write_package
from dobby.deliverables.exports.shades import contrast
from dobby.deliverables.looks.child import read, words_in
from dobby.deliverables.looks.colours import Scheme
from dobby.deliverables.looks.parts import loose_ends
from dobby.deliverables.looks.pictures import plain_picture
from dobby.store.tables import DeliverableVersionRow, FileRow, JobRow, LookRow
from tests.support import documents, looks
from tests.support.buses import Desk
from tests.support.clock import FakeClock

EIGHT = "\n\n---\n\n".join(
    [
        "# Where the money goes\n\nDecember 2026",
        "## Only 104 of 120 buses run\n\n- 120 were delivered[^c1]\n- 104 are in service[^c2]\n\n"
        "Notes: Explain why the two figures differ.",
        "## Next steps",
        "## Costs by depot\n\n```chart\ntype: column\ntitle: Cost\nunit: million euros\n"
        "Depot, 2025, 2026\nQuayside, 4.5, 4.4\nEastgate, 3.1, 3.3\n```",
        "## Every depot\n\n| Depot | Buses |\n|---|---:|\n| Quayside | 45 |\n| Eastgate | 34 |",
        "## Two things to do\n\n1. Build the roof\n2. Buy the chargers",
        "## What the drivers say\n\n> Nobody can charge in the rain.",
        "## We ask for the second stage\n\nApprove it now.",
    ]
)
REPORT = "# Buses\n\n120 were delivered[^c1].\n\n## By depot\n\n- One\n- Two\n\n| A | B |\n|---|---|\n| 1 | 2 |\n"  # noqa: E501
NOON = datetime(2026, 12, 30, 12, tzinfo=UTC)
WORD, SLIDES = DeliverableKind.DOCUMENT, DeliverableKind.SLIDES
TEMPLATE = "application/vnd.openxmlformats-officedocument.presentationml.template.main+xml"
SHOW = TEMPLATE.replace("template.main", "slideshow.main")
MACROS = "application/vnd.ms-powerpoint.presentation.macroEnabled.main+xml"


def look_of(data: bytes) -> tuple[Look, bytes]:
    answer: dict[str, Any] = read(data)
    return Look.model_validate(answer["look"]), base64.b64decode(answer["base"])


async def give(desk: Desk, name: str, data: bytes, use: MaterialUse | None = None) -> FileRow:
    services = desk.services
    owner = (await services.people.everyone())[0]
    file = await services.files.intake(name, data, owner.id)
    async with services.database.session() as session:
        job = await session.get_one(JobRow, desk.job.id)
        wanted = [MaterialIn(file_id=file.id, use=use or MaterialUse.LOOK)]
        await services.materials.add(session, job, wanted, owner)
        return await session.get_one(FileRow, file.id)


async def built(desk: Desk, given: FileRow | None, text: str, kind: DeliverableKind) -> bytes:
    """What the recipient gets, written in the look of this file."""
    deliverables, job = desk.services.deliverables, desk.job.id
    made = await deliverables.create(job, kind, "Buses", "buses.md")
    if given:
        await deliverables.promise(job, made.id, look_file_id=given.id)
    await deliverables.write(job, made.id, text.encode())
    return await deliverables.finished(made.id, 1, "pptx" if kind == SLIDES else "docx")


# --- the base ---------------------------------------------------------------------------------


@pytest.mark.parametrize("main_type", ["", TEMPLATE, MACROS, SHOW])
def test_nothing_planted_in_a_deck_is_in_its_base(main_type: str) -> None:
    data = looks.deck(main_type=main_type)
    assert looks.found_in(data) == list(looks.PLANTED)  # each is really there at first

    look, base = look_of(data)

    assert looks.found_in(base) == []
    assert loose_ends(read_package(base)) == []
    assert not pptx.Presentation(io.BytesIO(base)).slides  # it opens as an ordinary presentation
    assert (look.way, look.heading.face, look.body.face) == ("fill", "Georgia", "Verdana")
    assert "#E4572E" in {each.value for each in look.colours}
    assert any(looks.EVERY_SLIDE in note for note in look.notes)


def test_nothing_planted_in_a_word_file_is_in_its_base() -> None:
    data = looks.letter()
    planted = set(looks.found_in(data))
    assert {"sentence", "name", "comment", "comment author", "author", "keyword"} <= planted

    look, base = look_of(data)

    assert looks.found_in(base) == []
    assert loose_ends(read_package(base)) == []
    header = docx.Document(io.BytesIO(base)).sections[0].header
    assert looks.LETTERHEAD in header.paragraphs[0].text
    assert look.heading.face == "Arial"


def test_what_word_fills_in_leaves_its_paragraph_behind() -> None:
    """Word calls a file damaged that has a cell without one."""
    made = docx.Document(io.BytesIO(looks.letter()))
    header = made.sections[0].header
    header._element.append(
        parse_xml(
            f"<w:tbl {nsdecls('w')}><w:tr><w:tc><w:sdt><w:sdtPr><w:dataBinding w:xpath='x'/>"
            f"</w:sdtPr><w:sdtContent><w:p><w:r><w:t>{looks.PLANTED['document title']}</w:t></w:r>"
            "</w:p></w:sdtContent></w:sdt></w:tc></w:tr></w:tbl>"
        )
    )
    header.paragraphs[0]._p.append(
        parse_xml(
            f"<w:r {nsdecls('w')}><w:pict><v:shape xmlns:v='urn:schemas-microsoft-com:vml'>"
            "<v:textpath string='DRAFT'/></v:shape></w:pict></w:r>"
        )
    )
    look, base = look_of(_saved(made))
    [cell] = docx.Document(io.BytesIO(base)).sections[0].header._element.iter(qn("w:tc"))
    assert [node.tag for node in cell if node.tag != qn("w:tcPr")] == [qn("w:p")]
    assert looks.found_in(base) == []
    assert "DRAFT" not in look.notes[0]  # that one was a draft, and this one may not be
    assert b"DRAFT" not in b"".join(read_package(base).values())


@pytest.mark.parametrize(
    ("header", "kept"),
    [
        ("Vertrag Nr. 77/2026 – Lieferant: Nordwind GmbH", ""),
        ("Nordwind GmbH\tVertrag Nr. 77/2026", "Nordwind GmbH\t"),
        ("Rental agreement between Zanzibar Ltd and Harbour Ltd", ""),
        ("Stadtwerke Velmora GmbH | Nordwind Lift AG", ""),
        (
            "Nordwind Lift AG | Stadtwerke Velmora GmbH, info@velmora.example",
            "Stadtwerke Velmora GmbH, info@velmora.example",
        ),
        (
            "Nordwind GmbH, Hafenstr. 3, 20457 Hamburg | Tel. 040 1234-0",
            "Nordwind GmbH, Hafenstr. 3, 20457 Hamburg | Tel. 040 1234-0",
        ),
        ("ACME · 3 May 2026 · info@acme.example", "ACME  info@acme.example"),
        ("Acme, Inc., 12 Main St, Austin, TX 78701", "Acme, Inc., 12 Main St, Austin, TX 78701"),
        ("Moving to electric buses", ""),
        ("Stand: 01.02.2026", ""),
        ("20457 Hamburg", ""),
        ("Nordwind GmbH | 2026 Budget", "Nordwind GmbH"),
        ("Mobile strategy 2027 | The new VAT rules | Bank consolidation 2026", ""),
        ("Acquisition of Nordwind GmbH", ""),
        ("Payment via bank | Avenue for growth", ""),
        ("Lot at 12 Harbour Street | Mietobjekt Bahnhofstraße 5", ""),
        ("Nordwind GmbH | Objekt: Lindenweg 7, 22087 Hamburg", "Nordwind GmbH"),
        ("Standard Freight Ltd, VAT No. GB123456789", "Standard Freight Ltd, VAT No. GB123456789"),
        ("Due Diligence Nordwind GmbH", ""),
        ("Jahresabschluss Nordwind GmbH | info@nordwind.example", "info@nordwind.example"),
        ("Audit & Rat GmbH, www.audit-rat.example", "Audit & Rat GmbH, www.audit-rat.example"),
        ("Acme Ltd, info@acme.example | anna@nordwind.example", "Acme Ltd, info@acme.example"),
        ("Acme Ltd | anna@nordwind.example", "Acme Ltd"),
        ("Lieferant: Nordwind GmbH, Hafenstr. 3, 20457 Hamburg, www.nordwind.example", ""),
        (
            "Nordwind Lift AG, Hafenstr. 3, 20457 Hamburg | Acme GmbH, www.acme.example",
            "Acme GmbH, www.acme.example",
        ),
        ("Acme GmbH | Zanzibar | www.acme.example", "Acme GmbH  www.acme.example"),
        ("Müller GmbH, info@mail.mueller.co.uk", "Müller GmbH, info@mail.mueller.co.uk"),
        ("Müller GmbH & Co. KG, Hafenstr. 3", "Müller GmbH & Co. KG, Hafenstr. 3"),
        ("Acme GmbH | Anna Berg, Nordwind GmbH, anna@nordwind.example", ""),
        ("Offer to Nordwind GmbH | Attn: anna@nordwind.example", ""),
        ("Acme Client Service AG | www.acme.example", "Acme Client Service AG | www.acme.example"),
        ("Client Nordwind GmbH | Acme GmbH, www.acme.example", "Acme GmbH, www.acme.example"),
        ("Cafe Huber | cafe.huber@gmail.com", "Cafe Huber | cafe.huber@gmail.com"),
        ("Acme GmbH, www.acme.example | anna.berg@gmail.com", "Acme GmbH, www.acme.example"),
    ],
)  # fmt: skip
def test_a_header_keeps_the_letterhead_and_not_the_words_of_one_document(
    header: str, kept: str
) -> None:
    made = docx.Document(io.BytesIO(looks.letter()))
    head = made.sections[0].header.paragraphs[0]
    for run in head.runs:
        for node in run._r.findall(qn("w:t")):
            run._r.remove(node)
    for piece in re.split(r"(?<= )", header):  # Word splits words over many runs
        head.add_run(piece)
    foot = made.sections[0].footer.paragraphs[0]
    foot.add_run(" – Seite ")
    foot._p.append(
        parse_xml(
            f"<w:fldSimple {nsdecls('w')} w:instr='PAGE'><w:r><w:t>7</w:t></w:r></w:fldSimple>"
        )
    )
    data = _saved(made)
    _, base = look_of(data)
    section = docx.Document(io.BytesIO(base)).sections[0]
    assert " ".join(section.header.paragraphs[0].text.split()) == " ".join(kept.split())
    assert section.header.paragraphs[0]._p.findall(f".//{qn('w:drawing')}")
    said = [node.text or "" for node in section.footer._element.iter(qn("w:t"))]
    assert "".join(said) == f"{looks.FOOTER} – Seite 7", "the number of the page stays"


def test_a_header_of_endless_blanks_is_read_at_once() -> None:
    made = docx.Document(io.BytesIO(looks.letter()))
    made.sections[0].header.paragraphs[0].add_run(" " * 300_000 + "Vertrag")
    started = time.process_time()
    _, base = look_of(_saved(made))
    assert time.process_time() - started < 10
    assert "Vertrag" not in docx.Document(io.BytesIO(base)).sections[0].header.paragraphs[0].text


@pytest.mark.parametrize(
    ("company", "kept"),
    [
        ("Stadtwerke Velmora", f"{looks.LETTERHEAD} | Stadtwerke Velmora"),
        # A full name is no "Home" or "Private", so what does not fit it is another party's.
        ("Stadtwerke Velmora GmbH", "Stadtwerke Velmora"),
    ],
)
def test_a_company_that_the_file_names_as_its_own_stays_in_the_header(
    company: str, kept: str
) -> None:
    made = docx.Document(io.BytesIO(looks.letter()))
    made.sections[0].header.paragraphs[0].add_run(" | Stadtwerke Velmora | Haushaltsplan")
    files = read_package(_saved(made))
    named = f"<Company>{company}</Company>"
    space = "http://schemas.openxmlformats.org/officeDocument/2006/extended-properties"
    files["docProps/app.xml"] = f'<Properties xmlns="{space}">{named}</Properties>'.encode()
    _, base = look_of(write_package(files))
    text = docx.Document(io.BytesIO(base)).sections[0].header.paragraphs[0].text
    assert " ".join(text.split()) == kept


def test_the_footer_says_whose_the_header_is() -> None:
    made = docx.Document(io.BytesIO(looks.letter()))
    made.sections[0].header.paragraphs[0].add_run(" | Acme GmbH")
    made.sections[0].footer.paragraphs[0].add_run(" | www.acme.example | 10115 Berlin Mitte")
    _, base = look_of(_saved(made))
    section = docx.Document(io.BytesIO(base)).sections[0]
    assert section.header.paragraphs[0].text.strip() == "Acme GmbH"
    footer = section.footer.paragraphs[0].text
    assert "www.acme.example | 10115 Berlin Mitte" in footer


@pytest.mark.parametrize(
    ("written", "kept"),
    [
        ("Acme GmbH | www.acme.example | anna@nordwind.example", "Acme GmbH | www.acme.example"),
        ("Angebot | Kunde: Nordwind GmbH", "Angebot"),
        ("Customers come first. Since 1982", "Customers come first. Since 1982"),
        ("Acme | Prepared for Nordwind", "Acme"),
        ("Acme | Offer to Nordwind GmbH", "Acme"),
        ("Müller GmbH & Co. KG", "Müller GmbH & Co. KG"),
    ],
)
def test_the_master_of_a_deck_does_not_name_another_party(written: str, kept: str) -> None:
    made = pptx.Presentation(io.BytesIO(looks.deck()))
    [line] = [s for s in made.slide_master.shapes if s.has_text_frame and not s.is_placeholder]
    line.text_frame.text = written
    look, base = look_of(_saved(made))
    master = pptx.Presentation(io.BytesIO(base)).slide_master
    [line] = [s for s in master.shapes if s.has_text_frame and not s.is_placeholder]
    assert line.text_frame.text.strip() == kept
    assert look.notes[0] == f"Every slide will say “{kept}”."


def _saved(made: Any) -> bytes:
    out = io.BytesIO()
    made.save(out)
    return out.getvalue()


@pytest.mark.parametrize("path", ["C:\\Users\\tessa\\logo.png", "/Users/tessa/logo.png"])
def test_the_path_that_a_picture_came_from_stays_behind(path: str) -> None:
    made = pptx.Presentation(io.BytesIO(looks.deck()))
    for node in made.slide_master._element.iter(f"{{{looks.P}}}cNvPr"):
        node.set("descr", path)
    _, base = look_of(_saved(made))
    assert not [each for each in read_package(base).values() if b"tessa" in each]


def test_a_file_with_a_password_says_so() -> None:
    with pytest.raises(Invalid, match="password"):
        read(b"\xd0\xcf\x11\xe0" + bytes(600))


def test_what_powerpoint_writes_for_a_lost_picture_is_no_loose_end() -> None:
    package = read_package(looks.deck())
    [path] = [each for each in package if each.endswith("slideMaster1.xml.rels")]
    broken = package | {path: package[path].replace(b"../theme/theme1.xml", b"../theme/none.xml")}
    assert loose_ends(broken) == ["ppt/theme/none.xml"]
    lost = package | {path: package[path].replace(b"../theme/theme1.xml", b"../NULL")}
    assert loose_ends(lost) == []


def test_the_label_that_a_company_puts_on_every_file_stays() -> None:
    _, base = look_of(looks.deck())
    custom = read_package(base)["docProps/custom.xml"].decode()
    assert "MSIP_Label_1_Name" in custom
    assert "Client" not in custom


def test_every_planted_word_is_known_as_belonging_to_the_example() -> None:
    """The check looks for these afterwards."""
    said = words_in(looks.deck())
    everything = "\n".join([*said.passages, *said.names])
    absent = {what for what, words in looks.PLANTED.items() if words not in everything}
    # No words for a reader: a picture, a program, an address, and what stands in the master. And
    # whose template it is: work built on it may well name them.
    assert absent == {
        "thumbnail", "macro", "outside picture", "text in the logo", "old footer", "tag", "company",
    }  # fmt: skip


def test_words_of_somebody_elses_picture_do_not_come_along() -> None:
    data = looks.deck()
    media = [content for path, content in read_package(data).items() if "/media/" in path]
    assert any(looks.PLANTED["text in the logo"].encode() in each for each in media)
    _, base = look_of(data)
    [mark] = [content for path, content in read_package(base).items() if "/media/" in path]
    assert mark.startswith(b"\x89PNG")


@pytest.mark.parametrize(
    ("change", "seen"), [("tint", "898989"), ("lumMod", "000000"), ("shade", "000000")]
)
def test_a_colour_is_worked_out_as_powerpoint_shows_it(change: str, seen: str) -> None:
    """Its own empty presentation has this grey for the date and the number of a slide."""
    node = parse_xml(
        f'<a:srgbClr xmlns:a="{looks.A}" val="000000"><a:{change} val="75000"/></a:srgbClr>'
    )
    assert Scheme({}).colour(node) == seen


async def test_a_partial_result_says_so_where_it_can_be_read(desk: Desk) -> None:
    given = await give(desk, "client.pptx", looks.deck())
    deliverables, job = desk.services.deliverables, desk.job.id
    made = await deliverables.create(job, SLIDES, "Buses", "buses.md")
    await deliverables.promise(job, made.id, look_file_id=given.id)
    await deliverables.write(job, made.id, EIGHT.encode())
    file = await deliverables.export(made.id, 1, "pptx")  # the job is still running
    deck = pptx.Presentation(io.BytesIO(await desk.services.blobs.get(file.sha256)))
    for slide in deck.slides:
        [footer] = [each for each in slide.placeholders if "Footer" in each.name]
        [run] = footer.text_frame.paragraphs[0].runs
        assert contrast(str(run.font.color.rgb), "FFFFFF") > 4.5


# --- slides -----------------------------------------------------------------------------------


async def test_eight_slides_stand_in_the_places_of_the_given_deck(desk: Desk) -> None:
    given = await give(desk, "client.pptx", looks.deck())
    data = await built(desk, given, EIGHT, SLIDES)

    assert looks.found_in(data) == []
    assert loose_ends(read_package(data)) == []
    deck = pptx.Presentation(io.BytesIO(data))
    assert len(deck.slides) == 8
    base = pptx.Presentation(io.BytesIO((await desk.services.looks.base(given.id) or ("", b""))[1]))
    assert [each.name for each in deck.slide_layouts] == [each.name for each in base.slide_layouts]
    for path, content in read_package(data).items():
        if "/theme/" in path and path.endswith("theme1.xml"):
            assert looks.HEADING.encode() in content
    for slide in deck.slides:
        assert slide.shapes.title is not None
        assert slide.shapes.title.text_frame.text
    bodies = {
        number: [each.text_frame.text for each in slide.placeholders if each.has_text_frame]
        for number, slide in enumerate(deck.slides, start=1)
    }
    assert any("104 are in service" in text for text in bodies[2])
    assert any("Buy the chargers" in text for text in bodies[6])
    assert "Explain why" in deck.slides[1].notes_slide.notes_text_frame.text


async def test_a_text_does_not_go_into_the_title_when_both_have_one_number(desk: Desk) -> None:
    """LibreOffice writes no number for either, and leaves out the styles of tables."""
    package = read_package(looks.deck())
    numbers = re.compile(rb'(<p:ph(?: type="\w+")?(?: sz="\w+")?) idx="1"')
    plain = {
        path: numbers.sub(rb"\1", content)
        for path, content in package.items()
        if path.startswith("ppt/slideLayouts/slide")
    }
    assert any(plain[path] != package[path] for path in plain)
    path = "ppt/_rels/presentation.xml.rels"
    plain[path] = re.sub(rb"<Relationship [^>]*tableStyles[^>]*/>", b"", package[path])
    assert plain[path] != package[path]
    given = await give(desk, "client.pptx", write_package(package | plain))
    data = await built(desk, given, EIGHT, SLIDES)
    second = pptx.Presentation(io.BytesIO(data)).slides[1]
    title, text = (each for each in second.placeholders if each.placeholder_format.idx < 10)
    assert title.text_frame.text == "Only 104 of 120 buses run"
    assert "120 were delivered" in text.text_frame.text
    assert "ppt/tableStyles.xml" in read_package(data)  # else there is a grid on every table


def test_the_typeface_is_that_of_the_layout_when_the_theme_has_another() -> None:
    package = read_package(looks.deck())
    layouts = {
        path: content.replace(
            b"<a:lstStyle/>",
            b'<a:lstStyle><a:lvl1pPr><a:defRPr><a:latin typeface="Futura"/></a:defRPr></a:lvl1pPr>'
            b"</a:lstStyle>",
        )
        for path, content in package.items()
        if path.startswith("ppt/slideLayouts/slide")
    }
    look, _ = look_of(write_package(package | layouts))
    assert (look.heading.face, look.body.face) == ("Futura", "Futura")


def test_names_and_colours_that_are_none_do_no_harm() -> None:
    """An agent reads the names at every step, and charts are painted with the colours."""
    package = read_package(looks.deck())
    [theme] = [path for path in package if path.startswith("ppt/theme/theme")][:1]
    spoiled = {
        theme: package[theme].replace(b'"E4572E"', b'"ZZZZZZ"').replace(b"Georgia", b"G" * 9_000)
    }
    for path, content in package.items():
        if path.startswith("ppt/slideLayouts/slide"):
            spoiled[path] = content.replace(b'<p:cSld name="', b'<p:cSld name="' + b"x" * 9_000)
    look, _ = look_of(write_package(package | spoiled))
    assert "accent1" not in {each.name for each in look.colours}
    assert max(len(look.heading.face), *(len(each.name) for each in look.layouts)) == 80


async def test_a_table_does_not_take_the_colour_of_a_text_that_has_its_own_ground(
    desk: Desk,
) -> None:
    """White slides are not implied by a white box for the text: the table stands beside it."""
    package = read_package(looks.deck(dark=True))
    white, black = (
        f'<a:solidFill><a:srgbClr val="{c}"/></a:solidFill>' for c in ("FFFFFF", "111111")
    )
    boxed = re.compile(
        rb'(<p:ph(?: sz="half")? idx="1"/></p:nvPr></p:nvSpPr>)<p:spPr/>(.*?)<a:lstStyle/>',
        re.DOTALL,
    )
    own = f"<a:lstStyle><a:lvl1pPr><a:defRPr>{black}</a:defRPr></a:lvl1pPr></a:lstStyle>"
    layouts = {
        path: boxed.sub(rb"\1<p:spPr>" + white.encode() + rb"</p:spPr>\2" + own.encode(), content)
        for path, content in package.items()
        if path.startswith("ppt/slideLayouts/slide")
    }
    assert any(layouts[path] != package[path] for path in layouts)
    given = await give(desk, "client.pptx", write_package(package | layouts))
    slides = pptx.Presentation(io.BytesIO(await built(desk, given, EIGHT, SLIDES))).slides
    [table] = [shape for shape in slides[4].shapes if shape.has_table]
    assert "111111" not in table._element.xml


def test_a_picture_brings_nothing_that_nobody_sees_and_fetches_nothing() -> None:
    logo = looks.logo()
    assert plain_picture(logo + b"written by Tessa") == plain_picture(logo)
    for fill in ("url(//x.example/a)", "url('ftp://x.example')", "url( /a.svg )"):
        assert plain_picture(f'<svg fill="{fill}"/>'.encode()) is None
    for fill in ("url(#a)", "url( '#a' )"):
        assert plain_picture(f'<svg fill="{fill}"/>'.encode())


async def test_without_a_look_the_files_are_what_they_always_were(desk: Desk) -> None:
    """Apart from dates. A change to Dobby's own look changes this on purpose, one to the looks
    that people give must not."""
    found = []
    for kind, text in ((SLIDES, EIGHT), (WORD, REPORT)):
        files = read_package(settled(await built(desk, None, text, kind), NOON))
        found.append(sha256(b"".join(path.encode() + files[path] for path in sorted(files)))[:16])
    assert found == ["f9ce7fb827118aef", "6348f48b465522f8"]


async def test_a_chart_has_the_colours_of_the_look(desk: Desk) -> None:
    given = await give(desk, "client.pptx", looks.deck())
    own = read_package(await built(desk, None, EIGHT, SLIDES))
    data = read_package(await built(desk, given, EIGHT, SLIDES))

    def colours(package: dict[str, bytes]) -> set[str]:
        [chart] = [
            content
            for path, content in package.items()
            if path.startswith("ppt/charts/chart") and path.endswith(".xml")
        ]
        return {colour for colour in looks.COLOURS.values() if colour.encode() in chart}

    assert colours(own) <= {"FFFFFF"}
    assert looks.COLOURS["accent1"] in colours(data)


async def test_a_template_with_one_empty_layout_lends_only_its_colours(desk: Desk) -> None:
    given = await give(desk, "blank.pptx", looks.deck(only="Blank"))
    row = await desk.services.looks.of_file(given)
    assert row is not None
    assert row.look["way"] == "borrow"
    assert any("not taken over" in note for note in row.look["notes"])

    data = await built(desk, given, EIGHT, SLIDES)

    assert looks.found_in(data) == []
    look, _ = look_of(data)
    assert (look.heading.face, look.body.face) == (looks.HEADING, looks.BODY)
    assert {f"#{looks.COLOURS['accent1']}"} <= {each.value for each in look.colours}
    assert all(slide.shapes.title for slide in pptx.Presentation(io.BytesIO(data)).slides)


async def test_text_can_be_read_on_a_dark_background(desk: Desk) -> None:
    look, base = look_of(looks.deck(dark=True))
    assert Pattern(look, base).fills
    given = await give(desk, "dark.pptx", looks.deck(dark=True))
    data = await built(desk, given, EIGHT, SLIDES)
    table = next(
        shape
        for slide in pptx.Presentation(io.BytesIO(data)).slides
        for shape in slide.shapes
        if shape.has_table
    )
    written = [
        run.font.color.rgb
        for paragraph in table.table.cell(1, 0).text_frame.paragraphs
        for run in paragraph.runs
    ]
    assert [str(each) for each in written] == ["FFFFFF"]


async def test_text_that_the_layouts_leave_unreadable_gets_another_colour_of_the_look(
    desk: Desk,
) -> None:
    """Somebody painted the master dark and coloured the words by hand, slide by slide."""
    painted = pptx.Presentation(io.BytesIO(looks.deck()))
    ground = painted.slide_master.background.fill
    ground.solid()
    ground.fore_color.rgb = RGBColor(0x2B, 0x00, 0x40)
    given = _saved(painted)
    look, _ = look_of(given)
    assert any("can hardly be read" in note for note in look.notes)
    data = await built(desk, await give(desk, "dark.pptx", given), EIGHT, SLIDES)
    readable = {PP_PLACEHOLDER.SUBTITLE, PP_PLACEHOLDER.FOOTER}  # a grey of the layout, which stays
    runs = [
        run
        for slide in pptx.Presentation(io.BytesIO(data)).slides
        for shape in slide.placeholders
        if shape.placeholder_format.type not in readable
        for paragraph in shape.text_frame.paragraphs
        for run in paragraph.runs
        if run.text.strip() and run.font.color.type != MSO_COLOR_TYPE.SCHEME
    ]
    assert runs
    assert {str(run.font.color.rgb) for run in runs} == {looks.COLOURS["lt1"]}


def test_a_look_that_can_be_read_keeps_its_colours() -> None:
    assert not any("can hardly be read" in note for note in look_of(looks.deck())[0].notes)
    assert not any("can hardly be read" in note for note in look_of(looks.deck(dark=True))[0].notes)


# --- Word -------------------------------------------------------------------------------------


async def test_a_report_in_a_word_template_keeps_its_citations(desk: Desk) -> None:
    given = await give(desk, "letter.docx", looks.letter())
    data = await built(desk, given, REPORT, WORD)

    assert looks.found_in(data) == []
    assert loose_ends(read_package(data)) == []
    made = docx.Document(io.BytesIO(data))
    section = made.sections[0]
    assert looks.LETTERHEAD in section.header.paragraphs[0].text
    assert section.header.paragraphs[0]._p.findall(f".//{qn('w:drawing')}")
    assert looks.FOOTER in "".join(each.text for each in section.footer.paragraphs)
    [cited] = [each for each in made.paragraphs if each.text.startswith("120 were delivered")]
    assert cited._p.findall(f".//{qn('w:endnoteReference')}")
    [heading] = [each for each in made.paragraphs if each.text == "By depot"]
    assert heading.style is not None
    assert (heading.style.name, heading.style.font.name) == ("Heading 1", "Arial")


# --- keeping what was read --------------------------------------------------------------------


async def test_a_look_is_read_once_for_each_content(desk: Desk) -> None:
    data = looks.deck()
    files = [await give(desk, name, data) for name in ("one.pptx", "two.pptx")]
    reading = desk.services.looks
    rows = await asyncio.gather(*(reading.of_file(each) for each in [*files, *files]))
    assert len({row.id for row in rows if row}) == 1
    async with desk.services.database.session() as session:
        assert await session.scalar(select(func.count()).select_from(LookRow)) == 1


async def test_a_reading_that_was_cut_off_is_tried_again_later(
    desk: Desk, clock: FakeClock, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The machine may just have been busy, and the same file handed over again is known."""
    file, reading = await give(desk, "client.pptx", looks.deck()), desk.services.looks

    async def cut_off(process: LimitedProcess, module: str, request: bytes) -> None:
        return None

    with monkeypatch.context() as busy:
        busy.setattr(LimitedProcess, "run", cut_off)
        row = await reading.of_file(file)
        assert row is not None
        assert "too much time" in row.problem
    again = await reading.of_file(file)  # not at every step of the work
    assert again is not None
    assert again.problem
    clock.advance(3_601)
    rows = await asyncio.gather(*(reading.of_file(file) for _ in range(3)))
    assert [(row.problem, row.base_name) for row in rows if row] == [("", "base.pptx")] * 3


async def test_a_file_that_does_not_open_says_so_and_the_work_goes_on(desk: Desk) -> None:
    broken = await give(desk, "broken.pptx", b"not a presentation")
    row = await desk.services.looks.of_file(broken)
    assert row is not None
    assert row.problem
    data = await built(desk, broken, EIGHT, SLIDES)
    assert pptx.Presentation(io.BytesIO(data)).slides


async def test_a_replaced_file_gives_its_place_to_the_new_one(desk: Desk) -> None:
    old = await give(desk, "client.pptx", looks.deck())
    deliverables, job = desk.services.deliverables, desk.job.id
    made = await deliverables.create(job, SLIDES, "Buses", "buses.md")
    await deliverables.promise(job, made.id, look_file_id=old.id)
    owner = (await desk.services.people.everyone())[0]
    file = await desk.services.files.intake("new.pptx", looks.deck(dark=True), owner.id)
    async with desk.services.database.session() as session:
        row = await session.get_one(JobRow, job)
        await desk.services.materials.add(
            session, row, [MaterialIn(file_id=file.id, use=MaterialUse.LOOK, replaces="A")], owner
        )
    given = await desk.services.looks.promised(job, made.id)
    assert given is not None
    assert given.item.file.id == file.id


async def test_pages_are_drawn_again_when_the_look_changes(desk: Desk) -> None:
    given = await give(desk, "client.pptx", looks.deck())
    deliverables, job = desk.services.deliverables, desk.job.id
    made = await deliverables.create(job, SLIDES, "Buses", "buses.md")
    await deliverables.promise(job, made.id, look_file_id=None)  # nothing is written yet
    await deliverables.write(job, made.id, EIGHT.encode())
    await _set_rendered(desk, made.id)
    await deliverables.promise(job, made.id, look_file_id=given.id)
    async with desk.services.database.session() as session:
        assert (await session.get_one(DeliverableVersionRow, (made.id, 1))).rendered_at is None
    await _set_rendered(desk, made.id)
    await deliverables.promise(job, made.id, look_file_id=given.id)  # nothing new
    async with desk.services.database.session() as session:
        assert (await session.get_one(DeliverableVersionRow, (made.id, 1))).rendered_at


async def _set_rendered(desk: Desk, deliverable_id: str) -> None:
    async with desk.services.database.session() as session:
        row = await session.get_one(DeliverableVersionRow, (deliverable_id, 1))
        row.rendered_at = desk.services.clock.now()


async def test_programs_get_the_empty_file_and_nothing_for_a_text(desk: Desk) -> None:
    deck = await give(desk, "client.pptx", looks.deck())
    text = await give(desk, "notes.txt", documents.private_key().encode(), MaterialUse.FACTS)
    base: Any = await desk.services.looks.base(deck.id)
    assert base[0].endswith(".pptx")
    assert looks.found_in(base[1]) == []
    assert await desk.services.looks.base(text.id) is None
    assert await desk.services.looks.base("fil_none") is None
