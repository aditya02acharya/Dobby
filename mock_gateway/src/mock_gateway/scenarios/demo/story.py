"""What the demonstration is about: the electric buses of Velmora, as the fixture web tells it.

Everything here is copied from the fixture pages. The models find these pages by searching, quote
them, and are held to the quotes by the real checks, so a page that changes breaks a test.
"""

import re
from dataclasses import dataclass

# Other towns have buses too, and the script knows nothing about those.
_SUBJECT = re.compile(r"\b(velmora|demo|demonstration)\b", re.IGNORECASE)

_REQUEST = re.compile(r"<request>\n?(.*?)\n?</request>", re.DOTALL)

FIRST_SEARCH = "Velmora electric buses in passenger service"
SECOND_SEARCH = "Harrow Lane depot charging grid connection"


@dataclass(frozen=True)
class Page:
    ending: str  # how its address ends, on whichever host the fixture web is served
    search: str  # the search after which it is opened


PROGRAMME = Page("transport/electric-buses", FIRST_SEARCH)
AUDIT = Page("reports/2026/electric-buses", FIRST_SEARCH)
FLEET = Page("data/bus-fleet.csv", FIRST_SEARCH)
DEPOT = Page("news/harrow-lane-charging", SECOND_SEARCH)
COURIER = Page("2026/11/electric-bus-costs", SECOND_SEARCH)
PAGES = (PROGRAMME, AUDIT, FLEET, DEPOT, COURIER)


@dataclass(frozen=True)
class Finding:
    statement: str  # also the sentence of the briefing, word for word
    page: Page
    quotes: tuple[str, ...]


CITY_COUNT = Finding(
    "The city reports 120 electric buses in service at 30 September 2026.",
    PROGRAMME,
    ("At 30 September 2026 the city had 120 electric buses in service",),
)
AUDIT_COUNT = Finding(
    "On 30 September 2026 the city auditor counted 104 electric buses in passenger service.",
    AUDIT,
    ("On 30 September 2026 there were 104 electric buses in passenger service",),
)
DEFINITION = Finding(
    "The auditor counts a bus only if it carried fare-paying passengers on at least one day in "
    "September 2026.",
    AUDIT,
    (
        "We counted a bus as in passenger service if it carried fare-paying passengers on at "
        "least one day in September 2026.",
    ),
)
FORECAST = Finding(
    "The auditor forecasts a final cost of €217 million, which is €9 million above the approved "
    "budget of €208 million.",
    AUDIT,
    (
        "We forecast a final cost of €217 million, which is €9 million above the approved "
        "budget of €208 million.",
    ),
)
CHARGING = Finding(
    "Harrow Lane depot has a temporary supply that can charge 24 buses a night, and new electric "
    "buses are parked at the depot until they can be charged.",
    DEPOT,
    (
        "Until then Harrow Lane uses a temporary supply that can charge 24 buses a night.",
        "New electric buses continue to arrive on schedule and are parked at the depot until "
        "they can be charged.",
    ),
)
CONNECTION = Finding(
    "The permanent grid connection at Harrow Lane will be ready in March 2027.",
    DEPOT,
    ("The permanent grid connection at our Harrow Lane depot will now be ready in March 2027.",),
)
CAUSES = Finding(
    "Higher charger prices add €5 million, and the delayed grid connection at Harrow Lane depot "
    "adds €4 million.",
    COURIER,
    (
        "The auditor blames higher charger prices, which add €5 million, and the delayed grid "
        "connection at Harrow Lane depot, which adds €4 million.",
    ),
)
FIRST_FINDINGS = (CITY_COUNT, AUDIT_COUNT, DEFINITION, FORECAST, CHARGING, CONNECTION)

COUNTS = (120, 104)  # the city's and the auditor's, as quoted above
DIFFERENCE = "The two counts differ by 16 buses."
DIFFERENCE_WORKING = "120 buses in service (city) - 104 buses in passenger service (auditor) = 16"
BUDGET, FORECAST_COST = 208, 217  # million euros, as quoted above
QUARTER = "2026-Q3"  # the rows of the fleet dataset that describe 30 September 2026

CONFLICT = "The city and its auditor give different numbers of electric buses for the same day."
CONFLICT_EFFECT = "The briefing gives both and leads with the auditor's, which says what it counts."

TITLE = "Electric buses in Velmora (demonstration)"
OTHER_TITLE = "Not your request: this demonstration knows only electric buses in Velmora"
OTHER_REQUEST = (
    "This demonstration cannot do what you asked. A script plays the model, and all it knows is "
    "one rehearsed job about electric buses in Velmora, a town that does not exist. It plays that "
    "job now. For your own request, connect a real model under Setup."
)
RECEIVER_QUESTION = "Who should receive the briefing by email when it is ready?"
NO_RECEIVER = "Nobody: do not prepare an email"
BRIEFING, WORKBOOK, ANSWER = "bus-briefing.md", "fleet-workbook.xlsx", "answer.md"
UNFINISHED = "TODO: say where the extra cost comes from."
SCRIPTED = (
    "This is a demonstration. A script plays the model and always does the same rehearsed job "
    "about electric buses in Velmora, a town that does not exist."
)
CLERK = "clerk@velmora.example"
RECEIVER_ASSUMED = f"The committee clerk, {CLERK}. Nothing is sent before you approve it."


def is_rehearsed(request: str) -> bool:
    """Whether the request is about the one thing the script can do."""
    return _SUBJECT.search(request) is not None


def asked_in(prompt: str) -> str:
    """The person's own words, which Dobby hands over between marks."""
    found = _REQUEST.search(prompt)
    return (found[1] if found else prompt).strip()


@dataclass(frozen=True)
class Clause:
    """A line of the brief, and how the scripted reviewer recognises that the result meets it."""

    text: str
    question: str  # asked when no words of the request say it, with `text` as the guess
    how_checked: str
    stated_by: tuple[str, ...]  # words of a request that make this line "stated"
    shown_by: tuple[str, ...]  # words that one sentence or row of the result must all have
    seen: str
    missing: str


EVERY_FIGURE_CITED = Clause(
    "Every figure in the briefing carries a citation",
    "How should the briefing back up its figures?",
    "Look for a citation marker after each sentence with a figure.",
    ("source", "citation", "cite"),
    (),
    "",
    "A citation for each sentence with a figure.",
)
CLAUSES = (
    Clause(
        "Say how many electric buses carry passengers, and on which date",
        "What should the briefing say about the size of the fleet?",
        "Look for the number and its date in the briefing.",
        ("how many", "bus"),
        (str(COUNTS[1]), "passenger service", "2026"),
        "It gives the number of buses in passenger service and the day it was counted.",
        "The number of electric buses in passenger service, with its date.",
    ),
    Clause(
        "Give the forecast cost and compare it with the approved budget",
        "What should the briefing say about money?",
        "Look for both amounts and the difference between them.",
        ("cost", "budget"),
        (str(FORECAST_COST), str(BUDGET)),
        "It gives the forecast, the approved budget and the difference in one sentence.",
        "The forecast cost beside the approved budget.",
    ),
    Clause(
        "Explain why the published counts differ",
        "What should the briefing say about the published counts?",
        "Look for both counts and for what each of them counts.",
        ("differ",),
        ("counts a bus",),
        "It says what the auditor counts, which the city's number does not say.",
        "What each of the two counts includes.",
    ),
    EVERY_FIGURE_CITED,
    Clause(
        "A workbook shows the fleet by depot and the cost against the budget, with totals",
        "What should the workbook show?",
        "Open the workbook and look for the depots, the two amounts and the totals.",
        ("workbook", "spreadsheet", "excel"),
        ("Total",),
        "The workbook has a row of totals under the depots.",
        "A workbook with the depots and a row of totals.",
    ),
)
