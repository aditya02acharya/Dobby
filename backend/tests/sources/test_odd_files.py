"""Files that are valid though unusual, or made to do harm."""

import io
import time
import zipfile
from collections.abc import Callable
from typing import Any

import docx
import openpyxl
import pptx
import pytest
from docx.oxml import parse_xml
from docx.oxml.ns import nsdecls
from openpyxl.worksheet.formula import ArrayFormula
from pptx.opc.package import Part
from pptx.opc.packuri import PackURI
from pptx.oxml import parse_xml as parse_slide_xml

from dobby.sources.extraction.extractor import Extractor
from dobby.sources.extraction.kinds import Given
from dobby.sources.extraction.pdf import read_pdf
from tests.support import documents


@pytest.fixture
def extractor(clock) -> Extractor:
    return Extractor(clock, seconds=20)


def saved(document: Any) -> bytes:
    file = io.BytesIO()
    document.save(file)
    return file.getvalue()


def rewritten(file: bytes, change: Callable[[str, bytes], bytes]) -> bytes:
    """An Office file with some of the files inside it changed."""
    changed = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(file)) as old, zipfile.ZipFile(changed, "w") as new:
        for name in old.namelist():
            new.writestr(name, change(name, old.read(name)))
    return changed.getvalue()


def declared_as(file: bytes, old: bytes, new: bytes) -> bytes:
    """What Word and PowerPoint do when the same document is saved as a template, for example."""
    return rewritten(file, lambda name, data: data.replace(old, new) if "Types" in name else data)


# --- What kind it is --------------------------------------------------------------


@pytest.mark.parametrize(
    ("name", "data"),
    [("cars.csv", b"BMW;Audi\n1;2"), ("a.txt", b"ID3 tags explained"), ("b.txt", b"BZh is odd")],
)
async def test_words_that_look_like_the_start_of_a_picture_or_song(extractor, name, data):
    assert (await extractor.extract(data, name=name)).text == data.decode()


async def test_formats_we_do_not_read_are_not_passed_off_as_text_or_archives(extractor):
    open_document = io.BytesIO()
    with zipfile.ZipFile(open_document, "w") as archive:
        archive.writestr("mimetype", "application/vnd.oasis.opendocument.text")
        archive.writestr("content.xml", "<x/>")
    for data in (rb"{\rtf1\ansi Hello}", open_document.getvalue()):
        read = await extractor.extract(data)
        assert not read.readable
        assert "Save it as PDF" in read.note


WORD = b"officedocument.wordprocessingml.document.main+xml"
SLIDES = b"presentationml.presentation.main+xml"


@pytest.mark.parametrize(
    ("file", "words"),
    [
        (declared_as(documents.word(), WORD, WORD.replace(b"document.m", b"template.m")), "Offer"),
        (
            declared_as(
                documents.word(),
                b"vnd.openxmlformats-" + WORD,
                b"vnd.ms-word.document.macroEnabled.main+xml",
            ),
            "Offer",
        ),
        (
            declared_as(
                documents.slides(), SLIDES, SLIDES.replace(b"presentation.m", b"slideshow.m")
            ),
            "Costs rise",
        ),
    ],
    ids=["template", "with macros", "slide show"],
)
async def test_templates_macro_files_and_slide_shows_are_read_like_the_others(
    extractor, file, words
):
    read = await extractor.extract(file)
    assert read.readable, read.note
    assert words in read.text


# --- Nothing may be missing without a word ----------------------------------------------


async def test_a_word_document_loses_no_words_in_unusual_places(extractor):
    document = docx.Document()
    document.add_paragraph("Before")
    word = nsdecls("w")
    control = f"<w:sdt {word}><w:sdtContent>%s</w:sdtContent></w:sdt>"
    field = "<w:p><w:r><w:t>In a form field</w:t></w:r></w:p>"
    document.element.body.insert(1, parse_xml(control % field))
    price = document.add_paragraph("5")
    price.runs[0]._r.append(parse_xml(f"<w:noBreakHyphen {word}/>"))
    price.add_run("10 euros")
    table = document.add_table(3, 2)
    for number, text in enumerate(["Year", "Costs", "2026", "Bus", "", "Train"]):
        table.cell(number // 2, number % 2).text = text
    table.cell(1, 0).merge(table.cell(2, 0))
    # Some programs mark the first row as the continuation of one that does not exist.
    first = table.cell(0, 1)._tc.get_or_add_tcPr()
    first.append(parse_xml(f"<w:vMerge {word}/>"))
    read = await extractor.extract(saved(document))
    assert read.text == (
        "Before\n\nIn a form field\n\n5-10 euros\n\nYear | \n2026 | Bus\n2026 | Train"
    )


async def test_slides_keep_line_breaks_and_the_words_of_diagrams(extractor):
    deck = pptx.Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[1])
    slide.shapes.title.text = "Plan"
    slide.placeholders[1].text = "Buy\vbuses"
    drawing = "http://schemas.openxmlformats.org/drawingml/2006"
    data = (
        f'<d:dataModel xmlns:d="{drawing}/diagram" xmlns:a="{drawing}/main">'
        "<a:p><a:r><a:t>First step</a:t></a:r></a:p></d:dataModel>"
    )
    part = Part(PackURI("/ppt/diagrams/data1.xml"), "application/xml", slide.part.package)
    part._blob = data.encode()
    relation = slide.part.relate_to(part, "http://example.com/diagramData")
    frame = parse_slide_xml(
        '<p:graphicFrame xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
        f'xmlns:a="{drawing}/main"><p:nvGraphicFramePr><p:cNvPr id="9" name="Diagram"/>'
        '<p:cNvGraphicFramePr/><p:nvPr/></p:nvGraphicFramePr><p:xfrm><a:off x="0" y="0"/>'
        f'<a:ext cx="1" cy="1"/></p:xfrm><a:graphic><a:graphicData uri="{drawing}/diagram">'
        f'<d:relIds xmlns:d="{drawing}/diagram" r:dm="{relation}"/></a:graphicData></a:graphic>'
        "</p:graphicFrame>"
    )
    slide.shapes._spTree.append(frame)
    read = await extractor.extract(saved(deck))
    assert "Buy buses\nFirst step" in read.text


async def test_a_workbook_tells_of_cells_it_leaves_out(extractor):
    book = openpyxl.Workbook()
    sheet = book.active
    assert sheet is not None
    sheet["A1"] = ArrayFormula("A1:A2", "=B1:B2*2")
    sheet.cell(1, 250, "far to the right")
    sheet.cell(1_048_576, 1, "far below")  # quickly, though a million rows are missing
    read = await extractor.extract(saved(book))
    assert "1 | =B1:B2*2" in read.text
    assert "1048576 | far below" in read.text
    assert "never been calculated" in read.note
    assert "right of column GR were not read" in read.note


def test_a_file_too_long_for_its_time_is_read_as_far_as_possible():
    page = "\n".join(f"Line {i} of a page with a good many words on it" for i in range(50))
    data = documents.pdf(*[page] * 600)
    read = read_pdf(Given(data, until=time.process_time() + 0.5))
    assert read.readable
    assert read.note == f"Dobby read only the first {len(read.outline)} pages."
    assert 1 <= len(read.outline) < 600


async def test_a_page_with_a_broken_base_address_is_read(extractor):
    page = b"<base href='http://[x'><p>Hello</p><a href='/a'>there</a>"
    read = await extractor.extract(page, media_type="text/html", url="https://a.example/")
    assert read.text.startswith("Hello")
    assert read.links[0].url == "https://a.example/a"


# --- What a stranger may put in ------------------------------------------------------------


async def test_what_a_file_says_about_itself_is_short_and_can_be_stored(services, extractor):
    long = b"<title>" + b"word " * 100_000 + b"</title><p>Hello there</p>"
    assert len((await extractor.extract(long, media_type="text/html")).title) == 300
    odd = documents.pdf("Some words that can be read", title="Bus\x00 costs\n\u202eof 2026")
    file = await services.files.intake("odd.pdf", odd)  # the database refuses a zero character
    assert file.readable
    read = await extractor.extract(odd)
    assert read.title == "Bus costs of 2026"
    half = await extractor.extract(b"a \\ud800 b", charset="unicode_escape", name="a.txt")
    assert half.text == "a \ufffd b"


async def test_no_file_can_make_us_read_another(extractor, tmp_path):
    secret = tmp_path / "secret"
    secret.write_text("hunter2")
    entity = f'<!DOCTYPE x [<!ENTITY x SYSTEM "file://{secret}">]>'.encode()

    def attack(root: bytes) -> Callable[[str, bytes], bytes]:
        def change(_: str, data: bytes) -> bytes:
            if b"PLACE" not in data:
                return data
            return data.replace(root, entity + root, 1).replace(b"PLACE", b"&x;")

        return change

    document = docx.Document()
    document.add_paragraph("PLACE")
    document.add_paragraph("Hello")
    book = openpyxl.Workbook()
    assert book.active is not None
    book.active["A1"] = "PLACE"
    deck = pptx.Presentation()
    title = deck.slides.add_slide(deck.slide_layouts[5]).shapes.title
    assert title is not None
    title.text = "PLACE"
    for made, root in ((document, b"<w:document"), (book, b"<worksheet"), (deck, b"<p:sld")):
        attacked = rewritten(saved(made), attack(root))
        assert attacked != saved(made)
        assert "hunter2" not in (await extractor.extract(attacked)).model_dump_json()
