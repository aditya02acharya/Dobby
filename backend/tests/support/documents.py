"""Small files of each kind that people upload, made on the spot."""

import io
from datetime import UTC, date, datetime
from typing import Any

import docx
import openpyxl
import pptx
import pypdf
from docx.oxml import OxmlElement
from openpyxl.chart import BarChart, Reference
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE
from pptx.util import Inches
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject


def _saved(document: Any) -> bytes:
    file = io.BytesIO()
    document.save(file)
    return file.getvalue()


def pdf(*pages: str, password: str = "", title: str = "") -> bytes:
    """One page for each text; an empty one has no text at all, like a scan."""
    writer = pypdf.PdfWriter()
    for text in pages:
        page = writer.add_blank_page(595, 842)
        if text:
            _write_on(writer, page, text)
    if title:
        writer.add_metadata({"/Title": title, "/CreationDate": "D:20260105120000Z"})
    if password:
        writer.encrypt(password)
    file = io.BytesIO()
    writer.write(file)
    return file.getvalue()


def _write_on(writer: pypdf.PdfWriter, page: pypdf.PageObject, text: str) -> None:
    font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        }
    )
    fonts = DictionaryObject({NameObject("/F1"): font})
    page[NameObject("/Resources")] = DictionaryObject({NameObject("/Font"): fonts})
    lines = "".join(f"({line}) Tj T*\n" for line in text.splitlines())
    stream = DecodedStreamObject()
    stream.set_data(f"BT /F1 12 Tf 14 TL 50 780 Td\n{lines}ET".encode())
    page[NameObject("/Contents")] = writer._add_object(stream)


def word() -> bytes:
    document = docx.Document()
    document.core_properties.author = "Mira Sand"
    document.core_properties.modified = datetime(2026, 11, 5, tzinfo=UTC)
    document.add_heading("Offer", 0)
    document.add_paragraph("Published 3 November 2026")
    document.add_heading("Price", 1)
    paragraph = document.add_paragraph("The price is ")
    paragraph._p.append(_tracked("w:del", "w:delText", "80 euros"))
    paragraph._p.append(_tracked("w:ins", "w:t", "90 euros"))
    document.add_paragraph("Delivery is free", style="List Bullet")
    table = document.add_table(2, 3)
    table.cell(0, 0).merge(table.cell(0, 1)).text = "Item"
    table.cell(0, 2).text = "Euros"
    for column, value in enumerate(["Bus", "large", "90"]):
        table.cell(1, column).text = value
    return _saved(document)


def _tracked(change: str, kind: str, words: str) -> Any:
    outer, run, text = OxmlElement(change), OxmlElement("w:r"), OxmlElement(kind)
    text.text = words
    run.append(text)
    outer.append(run)
    return outer


def workbook() -> bytes:
    book = openpyxl.Workbook()
    costs = book.active
    assert costs is not None
    costs.title = "Costs"
    costs.append(["Item", "Euros", "On"])
    costs.append(["Bus", 0.1 + 0.2, date(2026, 1, 2)])
    costs["A5"] = "Total"
    costs["B5"] = "=B2*2"
    notes = book.create_sheet("Notes")
    notes.sheet_state = "hidden"
    notes["B3"] = "draft"
    chart = BarChart()
    chart.add_data(Reference(costs, min_col=2, min_row=1, max_row=2))
    book.create_chartsheet("Picture").add_chart(chart)
    return _saved(book)


def slides() -> bytes:
    deck = pptx.Presentation()
    first = deck.slides.add_slide(deck.slide_layouts[1])
    first.shapes.title.text = "Costs rise"
    first.placeholders[1].text = "Chargers\nGrid"
    first.notes_slide.notes_text_frame.text = "Pause here"
    data = CategoryChartData()
    data.categories = ["2025", "2026"]
    data.add_series("Euros", (1.5, None))
    size = (Inches(1), Inches(1), Inches(3), Inches(3))
    first.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, *size, data)
    deck.slides.add_slide(deck.slide_layouts[6])
    return _saved(deck)
