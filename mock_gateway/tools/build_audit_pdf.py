"""Rebuild the fixture web's PDF: `uv run python tools/build_audit_pdf.py`."""

from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import Flowable, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table

import mock_gateway.fixture_web as fixture_web

TARGET = Path(fixture_web.__file__).parent / "content" / "audit-report.pdf"
STYLES = getSampleStyleSheet()
FIXTURE = "Fixture: this report is fictional test material. Velmora does not exist."


def heading(text: str) -> Flowable:
    return Paragraph(text, STYLES["Heading2"])


def body(text: str) -> Flowable:
    return Paragraph(text, STYLES["BodyText"])


def table(rows: list[list[str]]) -> Flowable:
    grid = Table(rows, hAlign="LEFT")
    grid.setStyle(
        [
            ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
            ("BACKGROUND", (0, 0), (-1, 0), colors.whitesmoke),
            ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
        ]
    )
    return grid


def footer(canvas: Canvas, document: SimpleDocTemplate) -> None:
    canvas.setFont("Helvetica", 8)
    canvas.drawString(2 * cm, 1.2 * cm, f"{FIXTURE}  Page {canvas.getPageNumber()}")


STORY = [
    Paragraph("Audit of the electric bus programme", STYLES["Title"]),
    body("Office of the City Auditor, Velmora. Report 2026/11. Published 3 November 2026."),
    body(FIXTURE),
    heading("1. Scope and method"),
    body(
        "We examined the electric bus programme between July and October 2026. We compared depot "
        "charging logs with ticket records. We counted a bus as in passenger service if it carried "
        "fare-paying passengers on at least one day in September 2026."
    ),
    heading("2. Buses in passenger service"),
    body("Table 1. Electric buses in passenger service at 30 September 2026, by depot."),
    Spacer(1, 0.2 * cm),
    table(
        [
            ["Depot", "Whole fleet", "Electric, in passenger service"],
            ["Kestrel Road", "120", "72"],
            ["Harrow Lane", "110", "24"],
            ["Millgate", "80", "8"],
            ["Total", "310", "104"],
        ]
    ),
    PageBreak(),
    heading("3. Spending and forecast"),
    body(
        "The programme had spent EUR 81.4 million by 30 September 2026: EUR 63.9 million on "
        "buses, EUR 14.2 million on depots and chargers, and EUR 3.3 million on grid connections."
    ),
    body("Table 2. Approved budget and forecast final cost, EUR million."),
    Spacer(1, 0.2 * cm),
    table(
        [
            ["Item", "Approved", "Forecast", "Difference"],
            ["Buses", "167.7", "167.7", "0.0"],
            ["Depots and chargers", "31.0", "36.0", "+5.0"],
            ["Grid connections", "9.3", "13.3", "+4.0"],
            ["Total", "208.0", "217.0", "+9.0"],
        ]
    ),
    Spacer(1, 0.3 * cm),
    body(
        "The forecast assumes charger prices stay at the level of the September 2026 tender. "
        "It does not include any cost of keeping diesel buses in service for longer."
    ),
    PageBreak(),
    heading("4. Timetable"),
    body(
        "The 2031 target remains achievable if charging at Harrow Lane depot is complete by the "
        "end of March 2027. We found no allowance in the timetable for a further delay."
    ),
    heading("5. Recommendations"),
    body(
        "R1. Publish one definition of 'in service' and use it in every report. Due January 2027."
    ),
    body("R2. Bring a revised budget to the council. Due February 2027."),
    body("R3. Agree a fallback charging plan for Harrow Lane. Due March 2027."),
]

if __name__ == "__main__":
    SimpleDocTemplate(
        str(TARGET),
        pagesize=A4,
        title="Audit of the electric bus programme",
        author="Office of the City Auditor, Velmora (fixture)",
        invariant=1,
    ).build(STORY, onFirstPage=footer, onLaterPages=footer)
