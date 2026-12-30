"""Files whose look somebody wants, with much in them that has to stay behind."""

import copy
import io
import zipfile
from collections.abc import Mapping
from typing import Any

import docx
import pptx
from docx.oxml import parse_xml
from docx.oxml.ns import nsdecls
from docx.shared import Cm, RGBColor
from lxml import etree  # ty: ignore[missing-module-member] (it is compiled)
from PIL import Image, PngImagePlugin
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE
from pptx.opc.constants import RELATIONSHIP_TYPE as RT
from pptx.opc.package import Part
from pptx.opc.packuri import PackURI
from pptx.util import Inches

A = "http://schemas.openxmlformats.org/drawingml/2006/main"
P = "http://schemas.openxmlformats.org/presentationml/2006/main"
R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_OFFICE = "application/vnd.openxmlformats-officedocument"

COLOURS = {
    "dk1": "12263A", "lt1": "FFFFFF", "dk2": "0B3C49", "lt2": "E8F1F2", "accent1": "E4572E",
    "accent2": "17BEBB", "accent3": "FFC914", "accent4": "2E282A", "accent5": "76B041",
    "accent6": "0B3C49", "hlink": "0B3C49", "folHlink": "0B3C49",
}  # fmt: skip
HEADING, BODY = "Georgia", "Verdana"
EVERY_SLIDE = "Zanzibar Lines"  # on the master, so it belongs to the look

# One for each place where something can hide. None of them may be in what is built on the look.
PLANTED = {
    "title": "Quarterly review of the Zanzibar deal",
    "sentence": "We will close the depot at Harrow Lane in May",
    "name": "Tessa Marlowe",
    "table": "Severance for ninety drivers",
    "chart": "Savings nobody knows of",
    "notes": "Do not tell the works council before Friday",
    "comment": "Legal says we cannot write this",
    "comment author": "Vera Lindqvist",
    "author": "Ana Kovac",
    "last changed by": "Tom Bailey",
    "keyword": "Project HERON",
    "document title": "Closing plan for the board only",
    "company": "Marlowe and Partners",
    "own property": "Client number 88123",
    "thumbnail": "THUMBNAIL-OF-THE-FIRST-SLIDE",
    "macro": "MACRO-THAT-SENDS-MAIL",
    "custom XML": "deal-room-7741",
    "outside picture": "track.example/pixel.png",
    "text of a picture": "Q3 photo by Marlowe Studio",
    "text in the logo": "exported from secret-folder",
    "tag": "sent-to-investors",
    "hidden slide": "Offer to the buyer is eleven million",
    "old footer": "Draft 9 for Tessa",
}


def logo(colour: str = "#E4572E") -> bytes:
    said = PngImagePlugin.PngInfo()
    said.add_text("Comment", PLANTED["text in the logo"])
    out = io.BytesIO()
    Image.new("RGB", (300, 90), colour).save(out, "PNG", pnginfo=said)
    return out.getvalue()


def deck(*, only: str = "", dark: bool = False, main_type: str = "") -> bytes:
    """A company's slides. `only` keeps that one layout, with nothing on it to fill."""
    made = pptx.Presentation()
    made.slide_width, made.slide_height = Inches(13.333), Inches(7.5)
    _brand(made, dark=dark)
    _talk(made)
    _hide(made)
    if only:
        links = made.slides._sldIdLst
        for each in list(links):
            made.part.drop_rel(each.rId)
            links.remove(each)
        for layout in [each for each in made.slide_layouts if each.name != only]:
            made.slide_layouts.remove(layout)
    out = io.BytesIO()
    made.save(out)
    data = rewritten(out.getvalue(), {"docProps/app.xml": _app()})
    if not main_type:
        return data
    usual = f"{_OFFICE}.presentationml.presentation.main+xml".encode()
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        types = archive.read("[Content_Types].xml").replace(usual, main_type.encode())
    return rewritten(data, {"[Content_Types].xml": types})


def _brand(made: Any, *, dark: bool) -> None:
    master = made.slide_master
    part = master.part.part_related_by(RT.THEME)
    theme = etree.fromstring(part.blob)
    for slot, value in COLOURS.items():
        place = theme.find(f".//{{{A}}}clrScheme/{{{A}}}{slot}")
        place[:] = []
        etree.SubElement(place, f"{{{A}}}srgbClr").set("val", value)
    theme.find(f".//{{{A}}}majorFont/{{{A}}}latin").set("typeface", HEADING)
    theme.find(f".//{{{A}}}minorFont/{{{A}}}latin").set("typeface", BODY)
    part._blob = etree.tostring(theme)
    if dark:
        swapped = {"bg1": "dk1", "tx1": "lt1", "bg2": "dk2", "tx2": "lt2"}
        master._element.find(f".//{{{P}}}clrMap").attrib.update(swapped)
    wider = 13.333 / 10
    for holder in (master, *made.slide_layouts):
        for shape in holder.placeholders:
            if shape._element.find(f".//{{{A}}}off") is not None:
                shape.left, shape.width = int(shape.left * wider), int(shape.width * wider)
    for shape in master.placeholders:
        if shape._element.find(f".//{{{P}}}ph").get("type") == "ftr":
            shape.text_frame.text = PLANTED["old footer"]


def _talk(made: Any) -> None:
    title, text, blank = (made.slide_layouts[number] for number in (0, 1, 6))
    first = made.slides.add_slide(title)
    first.shapes.title.text = PLANTED["title"]
    first.placeholders[1].text = PLANTED["name"]
    first.notes_slide.notes_text_frame.text = PLANTED["notes"]
    second = made.slides.add_slide(text)
    second.shapes.title.text = "Agenda"
    second.placeholders[1].text = PLANTED["sentence"]
    third = made.slides.add_slide(blank)
    grid = third.shapes.add_table(1, 1, 0, 0, Inches(3), Inches(1)).table
    grid.cell(0, 0).text = PLANTED["table"]
    data = CategoryChartData()
    data.categories = [PLANTED["chart"]]
    data.add_series("2025", (4,))
    third.shapes.add_chart(XL_CHART_TYPE.PIE, 0, 0, Inches(3), Inches(3), data)
    photo = third.shapes.add_picture(io.BytesIO(logo("#112233")), 0, 0)
    photo._element.nvPicPr.cNvPr.set("descr", PLANTED["text of a picture"])
    hidden = made.slides.add_slide(text)
    hidden.shapes.title.text = PLANTED["hidden slide"]
    hidden._element.set("show", "0")
    _on_the_master(made, photo)


def _on_the_master(made: Any, photo: Any) -> None:
    """A logo and a line of text, and on one layout a picture that is fetched from somewhere."""
    master, layout = made.slide_master, made.slide_layouts[1]
    _, used = master.part.get_or_add_image_part(io.BytesIO(logo()))
    mark = copy.deepcopy(photo._element)
    mark.nvPicPr.cNvPr.set("descr", "")
    mark.find(f".//{{{A}}}blip").set(f"{{{R}}}embed", used)
    master.shapes._spTree.append(mark)
    line = made.slides[0].shapes.add_textbox(0, 0, Inches(3), Inches(0.3))
    line.text_frame.text = EVERY_SLIDE
    master.shapes._spTree.append(line._element)
    address = f"https://{PLANTED['outside picture']}"
    fetched = copy.deepcopy(mark)
    blip = fetched.find(f".//{{{A}}}blip")
    del blip.attrib[f"{{{R}}}embed"]
    blip.set(f"{{{R}}}link", layout.part.relate_to(address, RT.IMAGE, is_external=True))
    layout.shapes._spTree.append(fetched)


def _hide(made: Any) -> None:
    package, main, slide = made.part.package, made.part, made.slides[0].part
    schema = f"{_OFFICE}.presentationml"

    def add(holder: Any, path: str, kind: str, relation: str, content: str) -> None:
        holder.relate_to(Part(PackURI(path), kind, package, content.encode()), relation)

    add(
        package, "/docProps/custom.xml", f"{_OFFICE}.custom-properties+xml",
        f"{R}/custom-properties",
        '<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/'
        'custom-properties" xmlns:vt="http://schemas.openxmlformats.org/officeDocument/2006/'
        'docPropsVTypes"><property fmtid="{D5CDD505-2E9C-101B-9397-08002B2CF9AE}" pid="2" '
        f'name="Client"><vt:lpwstr>{PLANTED["own property"]}</vt:lpwstr></property>'
        '<property fmtid="{D5CDD505-2E9C-101B-9397-08002B2CF9AE}" pid="3" '
        'name="MSIP_Label_1_Name"><vt:lpwstr>Confidential</vt:lpwstr></property></Properties>',
    )  # fmt: skip
    add(
        main, "/ppt/commentAuthors.xml", f"{schema}.commentAuthors+xml", f"{R}/commentAuthors",
        f'<p:cmAuthorLst xmlns:p="{P}"><p:cmAuthor id="0" name="{PLANTED["comment author"]}" '
        'initials="VL" lastIdx="1" clrIdx="0"/></p:cmAuthorLst>',
    )  # fmt: skip
    add(
        slide, "/ppt/comments/comment1.xml", f"{schema}.comments+xml", f"{R}/comments",
        f'<p:cmLst xmlns:p="{P}"><p:cm authorId="0" idx="1"><p:pos x="1" y="1"/>'
        f'<p:text>{PLANTED["comment"]}</p:text></p:cm></p:cmLst>',
    )  # fmt: skip
    add(
        slide, "/ppt/tags/tag1.xml", f"{schema}.tags+xml", f"{R}/tags",
        f'<p:tagLst xmlns:p="{P}"><p:tag name="NOTE" val="{PLANTED["tag"]}"/></p:tagLst>',
    )  # fmt: skip
    add(
        main, "/customXml/item1.xml", "application/xml", f"{R}/customXml",
        f"<deal>{PLANTED['custom XML']}</deal>",
    )  # fmt: skip
    add(
        main, "/ppt/vbaProject.bin", "application/vnd.ms-office.vbaProject",
        "http://schemas.microsoft.com/office/2006/relationships/vbaProject", PLANTED["macro"],
    )  # fmt: skip
    package.relate_to(
        Part(PackURI("/docProps/thumb.jpeg"), "image/jpeg", package, PLANTED["thumbnail"].encode()),
        "http://schemas.openxmlformats.org/package/2006/relationships/metadata/thumbnail",
    )
    said = made.core_properties
    said.author, said.last_modified_by = PLANTED["author"], PLANTED["last changed by"]
    said.keywords, said.title = PLANTED["keyword"], PLANTED["document title"]


def _app() -> bytes:
    schema = "http://schemas.openxmlformats.org/officeDocument/2006/extended-properties"
    company = f"<Company>{PLANTED['company']}</Company>"
    return f'<Properties xmlns="{schema}">{company}</Properties>'.encode()


LETTERHEAD = "Zanzibar GmbH"
FOOTER = "Register of companies 1234"


def letter() -> bytes:
    """A company's Word file: a header with a logo, a footer, own styles, and an old report."""
    made = docx.Document()
    for name in ("Title", "Heading 1", "Heading 2"):
        style = made.styles[name]
        style.font.name, style.font.color.rgb = "Arial", RGBColor.from_string("C00000")
        fonts = style.element.rPr.rFonts
        for each in [each for each in fonts.attrib if "Theme" in each]:
            del fonts.attrib[each]
    made.styles["Normal"].font.name = "Georgia"
    section = made.sections[0]
    section.left_margin = Cm(4)
    head = section.header.paragraphs[0]
    head.add_run().add_picture(io.BytesIO(logo("#C00000")), height=Cm(0.8))
    head.add_run(f" {LETTERHEAD} ")
    # What Word fills in by itself, and a change that nobody has accepted yet.
    for xml in (
        f'<w:fldSimple {{}} w:instr=" AUTHOR "><w:r><w:t>{PLANTED["author"]}</w:t></w:r>'
        "</w:fldSimple>",
        f'<w:del {{}} w:id="7" w:author="{PLANTED["last changed by"]}"><w:r><w:delText>'
        f"{PLANTED['old footer']}</w:delText></w:r></w:del>",
    ):
        head._p.append(parse_xml(xml.format(nsdecls("w"))))
    section.footer.paragraphs[0].add_run(FOOTER)
    made.add_heading(PLANTED["title"], 1)
    made.add_paragraph(PLANTED["sentence"])
    said = made.add_paragraph("Signed by ")
    said.add_run(PLANTED["name"])
    made.add_table(1, 1).cell(0, 0).text = PLANTED["table"]
    made.add_comment(said.runs, text=PLANTED["comment"], author=PLANTED["comment author"])
    made.core_properties.author = PLANTED["author"]
    made.core_properties.keywords = PLANTED["keyword"]
    made.core_properties.title = PLANTED["document title"]
    out = io.BytesIO()
    made.save(out)
    return rewritten(out.getvalue(), {"docProps/app.xml": _app()})


def rewritten(data: bytes, parts: Mapping[str, bytes]) -> bytes:
    """The same file with these parts in place of its own."""
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(data)) as old, zipfile.ZipFile(out, "w") as new:
        for name in old.namelist():
            new.writestr(name, parts.get(name, old.read(name)))
    return out.getvalue()


def found_in(data: bytes) -> list[str]:
    """Which of the planted things are somewhere in an Office file, by their names."""
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        parts = [archive.read(name) for name in archive.namelist()]
        parts += [name.encode() for name in archive.namelist()]
    everything = b"\n".join(parts)
    return [what for what, words in PLANTED.items() if words.encode() in everything]
