"""The words and files the demonstration produces, made from what was really found.

A sentence appears only when its source was opened, and it carries the marker that `cite`
returned. So a page that could not be read leaves a gap in the briefing, and no invented line.
"""

import re

from . import story
from .reading import Seen
from .story import Finding

_DEPOT_ROW = re.compile(rf"{story.QUARTER}\W+([A-Za-z][A-Za-z ]*?)\W+(\d+)\W+(\d+)\W+(\d+)")

CALCULATION = f"""city, auditor = {story.COUNTS[0]}, {story.COUNTS[1]}
print("difference:", city - auditor)
"""


def cited(seen: Seen, finding: Finding) -> str:
    """The sentence with its marker, or nothing when its source was never read."""
    marker = seen.marker(finding.statement)
    return f"{finding.statement}{marker}" if marker else ""


def briefing(seen: Seen) -> str:
    if not any(cited(seen, each) for each in story.FIRST_FINDINGS):
        return NOTHING_FOUND
    difference = seen.marker(story.DIFFERENCE)
    parts = [
        "# Electric buses in Velmora: what runs, and what it will cost",
        "## How many buses run",
        _paragraph(
            cited(seen, story.AUDIT_COUNT),
            cited(seen, story.CITY_COUNT),
            cited(seen, story.DEFINITION),
            f"{story.DIFFERENCE}{difference}" if difference else "",
        ),
        "## Why some buses stand still",
        _paragraph(cited(seen, story.CHARGING), cited(seen, story.CONNECTION)),
        "## What it will cost",
        _paragraph(cited(seen, story.FORECAST)),
        story.UNFINISHED,
        "## The workbook",
        "The workbook holds the fleet of each depot and the cost against the budget.",
    ]
    return "\n\n".join(_without_empty_sections(parts)) + "\n"


def repaired_line(seen: Seen) -> str:
    return cited(seen, story.CAUSES) or (
        "The sources that were opened do not say where the extra cost comes from."
    )


def direct_answer(seen: Seen) -> str:
    sentences = (story.AUDIT_COUNT, story.CITY_COUNT, story.DEFINITION)
    return _paragraph(*(cited(seen, each) for each in sentences)) or NOTHING_FOUND


NOTHING_FOUND = (
    "The pages of the demonstration could not be opened, so nothing was looked up and nothing "
    "can be stated. The demonstration reads an invented web that comes with it: it is searched "
    "only while a demonstration model is the usual model under Setup."
)


def depots(seen: Seen) -> list[tuple[str, int, int, int]]:
    """Depot, fleet, delivered and in passenger service, read from the opened fleet dataset."""
    rows = _DEPOT_ROW.findall(seen.text_of(story.FLEET))
    return [
        (name.strip(), int(fleet), int(delivered), int(running))
        for name, fleet, delivered, running in rows
    ]


def workbook_program(seen: Seen) -> str:
    """A program for the sandbox that writes the workbook, or nothing when there is no data."""
    rows = depots(seen)
    cost = [story.BUDGET, story.FORECAST_COST] if seen.marker(story.FORECAST.statement) else []
    if not rows and not cost:
        return ""
    return _WORKBOOK.replace("DEPOTS_READ", repr(rows)).replace("COST_READ", repr(cost))


# What is worked out is a formula, so that the reader can change a figure and see the effect.
_WORKBOOK = f'''from openpyxl import Workbook

depots = DEPOTS_READ
cost = COST_READ
book = Workbook()
book.remove(book.active)
if depots:
    sheet = book.create_sheet("Fleet")
    sheet.append(
        ["Depot", "Buses", "Electric delivered", "Electric in passenger service", "Not in service"]
    )
    for row, depot in enumerate(depots, 2):
        sheet.append([*depot, f"=C{{row}}-D{{row}}"])
    last = len(depots) + 1
    sheet.append(["Total", *(f"=SUM({{column}}2:{{column}}{{last}})" for column in "BCDE")])
if cost:
    sheet = book.create_sheet("Cost")
    sheet.append(["Item", "EUR million"])
    sheet.append(["Approved budget", cost[0]])
    sheet.append(["Forecast final cost", cost[1]])
    sheet.append(["Forecast above budget", "=B3-B2"])
for sheet in book:
    for column in sheet.columns:
        written = [str(cell.value) for cell in column if not str(cell.value).startswith("=")]
        sheet.column_dimensions[column[0].column_letter].width = max(map(len, written)) + 3
book.save("{story.WORKBOOK}")
print("sheets:", book.sheetnames)
'''


EMAIL_SUBJECT = "Briefing: electric buses in passenger service, and the forecast cost"
EMAIL_BODY = (
    "Good day,\n\n"
    "Attached is a short briefing for the transport committee on the electric bus programme: how "
    "many buses carry passengers, why the published counts differ, and the forecast cost. Each "
    "figure names its source.\n\n"
    "This message belongs to a demonstration of Dobby. Velmora does not exist.\n"
)
NO_EMAIL = "No email to the clerk was prepared, because no mail server is set up."


def _paragraph(*sentences: str) -> str:
    return " ".join(filter(None, sentences))


def _without_empty_sections(parts: list[str]) -> list[str]:
    """A heading whose paragraph has nothing to say goes with it."""
    kept: list[str] = []
    for part in parts:
        if not part and kept and kept[-1].startswith("## "):
            kept.pop()
        elif part:
            kept.append(part)
    return kept
