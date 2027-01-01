"""mock/walkthrough: the model behind the web app's tests against a real stack.

`e2e-real/compose.yaml` mounts this file among the mock gateway's scenarios. It reads the fixture
web about Velmora's buses in the same order every time, so that a test knows what each page will
show: a direct answer with two notes, or a briefing with four claims, a disagreement between two
sources, two emails to approve and, when the person asks for it, a second version.
"""

import re

from mock_gateway.model import Model
from mock_gateway.reply import Reply
from mock_gateway.request import ModelRequest, ToolCall
from mock_gateway.scripting import answer, call, use
from mock_gateway.settings import Settings

WEB = "http://mock-gateway:9000/web"
CITY = f"{WEB}/city.velmora.example/transport/electric-buses"
AUDIT = f"{WEB}/audit.velmora.example/reports/2026/electric-buses"

EARLIER_ROUNDS = "Earlier rounds, by the numbers"  # how Dobby begins what it says of them

IN_SERVICE = "On 30 September 2026 there were 104 electric buses in passenger service"
COUNTED = "A bus counted if it carried fare-paying passengers on at least one day that month"
CITY_SAYS = "The city's own page gives 120 electric buses in service on the same day"
DIFFERENCE = "The two counts differ by 16 buses"

QUOTES = {
    IN_SERVICE: (AUDIT, f"{IN_SERVICE}, 34% of the fleet of 310"),
    COUNTED: (
        AUDIT,
        "We counted a bus as in passenger service if it carried fare-paying passengers on at "
        "least one day in September 2026",
    ),
    CITY_SAYS: (CITY, "At 30 September 2026 the city had 120 electric buses in service"),
}

BRIEFING = """# Electric buses in Velmora

For the transport committee, as of 30 September 2026.

## How many buses carry passengers

{in_service}, 34% of the fleet of 310.{c_in_service} {city_says}.{c_city_says}

## Why the two figures differ

{difference}.{c_difference} {counted}.{c_counted} The city's page does not say how it counts.

## What is not known

Neither source says when the remaining buses will carry passengers.
"""

HARROW_LANE = (
    "Neither source says when the remaining buses will carry passengers. The operator's news "
    "names Harrow Lane depot as the place where buses are parked, which this briefing has not "
    "checked."
)

COSTS = {
    "question": "Should the briefing cover the cost of the programme as well?",
    "assumption": "Leaves out what the programme costs",
    "why": "The request names only the buses. Costs would add a section and two more sources.",
    "changes": "result",
    "options": ["Yes, add costs", "No, only the buses"],
}

# What each line says, the words of the request that say it, and how somebody can check it. Nothing
# in the request names a day, so Dobby marks the last one as assumed by itself.
CLAUSES = [
    (
        "Says how many electric buses carry passengers today",
        "Say how many buses carry passengers today",
        "The figure and its source.",
    ),
    ("Stays under 400 words", "Keep it under 400 words", "Count the words."),
    ("Figures are those of 30 September 2026", "", "Each figure names its date."),
]


def walkthrough(request: ModelRequest) -> Reply:
    if request.wanted_schema is not None or request.output:
        return _structured(request)
    if "answer.md (" in request.told:  # a question is promised an answer, and nothing else is
        return _answer(request)
    if request.offers("write_deliverable"):
        return _briefing(request)
    return Reply(text="Nothing to add.")


def _structured(request: ModelRequest) -> Reply:
    if request.wants("mode", "title", "clauses"):
        return _triage(request)
    if request.wants("verdict", "missing", "narrower"):
        return answer(request, verdict="supported", missing="", narrower="")
    if request.wants("seen", "quote", "verdict"):
        shown = _first_sentence(request.last_user)
        return answer(request, seen=shown, quote=shown, verdict="met", missing="")
    return answer(request)  # no challenges, no problems, nothing learned


def _triage(request: ModelRequest) -> Reply:
    if "briefing" not in request.last_user.lower():
        return answer(
            request,
            mode="direct",
            title="Electric buses in passenger service",
            deliverables=[{"kind": "answer", "title": "Electric buses in passenger service"}],
        )
    return answer(
        request,
        mode="substantial",
        title="Briefing on Velmora's electric buses",
        purpose="To tell the transport committee how far the programme has come.",
        audience="The transport committee",
        success="The committee knows how many buses run, and why two figures are in use.",
        deliverables=[{"kind": "document", "title": "Briefing"}],
        clauses=[
            {"text": text, "words": words, "how_checked": how} for text, words, how in CLAUSES
        ],
        open_points=[COSTS],
    )


def _first_sentence(material: str) -> str:
    """Words of the deliverable under review that a check can find in it again."""
    content = material.partition("<content>")[2].partition("</content>")[0]
    lines = [line for line in content.splitlines() if line.strip() and not line.startswith("#")]
    return re.split(r"\[\^|\. ", lines[0])[0].strip() if lines else ""


def _answer(request: ModelRequest) -> Reply:
    """A direct question: one search, one page, two notes."""
    if step := _read(request, [AUDIT]) or _cite(request, [IN_SERVICE, COUNTED]):
        return step
    markers = _markers(request)
    text = (
        f"{IN_SERVICE} in Velmora, 34% of the fleet of 310.{markers[IN_SERVICE]} "
        f"{COUNTED}.{markers[COUNTED]}"
    )
    return Reply(text=text).delivered(seconds=4)


def _briefing(request: ModelRequest) -> Reply:
    # Told to finish with what it has, or in a later round, where it has nothing more to say.
    if not request.offers("search_web") or EARLIER_ROUNDS in request.told:
        return use(request, "submit", report="")
    if step := _read(request, [CITY, AUDIT]) or _cite(request, [IN_SERVICE, COUNTED, CITY_SAYS]):
        return step
    markers = _markers(request)
    numbers = _sources(request)
    if DIFFERENCE not in markers:
        return use(
            request,
            "cite",
            statement=DIFFERENCE,
            kind="calculation",
            follows_from=[f"c{_number(markers[each])}" for each in (CITY_SAYS, IN_SERVICE)],
            working="120 - 104 = 16",
        )
    if not request.results("record_conflict"):
        conflict = call(
            request,
            "record_conflict",
            summary="The city and the auditor give different numbers of electric buses in service.",
            positions=[
                {"value": "120 in service", "source": numbers[CITY], "note": "Does not define it."},
                {
                    "value": "104 in passenger service",
                    "source": numbers[AUDIT],
                    "note": "Counts only buses that carried passengers in September 2026.",
                },
            ],
            effect="The briefing gives both and says which one answers the committee's question.",
            claims=[_number(markers[IN_SERVICE]), _number(markers[CITY_SAYS])],
            resolution="The auditor's figure, because it says what it counts.",
        )
        progress = call(
            request,
            "record_progress",
            text="Both counts are found: 104 buses carry passengers, and the city counts 120.",
        )
        return Reply(calls=(conflict, progress))
    if not request.results("write_deliverable"):
        text = BRIEFING.format(
            in_service=IN_SERVICE,
            counted=COUNTED,
            city_says=CITY_SAYS,
            difference=DIFFERENCE,
            c_in_service=markers[IN_SERVICE],
            c_counted=markers[COUNTED],
            c_city_says=markers[CITY_SAYS],
            c_difference=markers[DIFFERENCE],
        )
        writing = use(request, "write_deliverable", filename="Briefing.md", text=text)
        return writing.delivered(seconds=8)
    if request.offers("propose_email") and not request.results("propose_email"):
        return Reply(calls=(_to_the_clerk(request), _to_the_newspaper(request)))
    if "Harrow Lane" in request.told and not request.results("edit_deliverable"):
        return use(
            request,
            "edit_deliverable",
            filename="Briefing.md",
            passage="Neither source says when the remaining buses will carry passengers.",
            replacement=HARROW_LANE,
            note="Names Harrow Lane depot, as asked.",
        )
    return use(request, "submit", report="")


def _read(request: ModelRequest, pages: list[str]) -> Reply | None:
    """Search once, then open these pages one at a time, so that their numbers never change."""
    if not request.results("search_web"):
        searching = use(request, "search_web", query="Velmora electric buses in passenger service")
        return searching.delivered(seconds=1)
    opened = _sources(request)
    for page in pages:
        if page not in opened:
            return use(request, "open_page", url=page).delivered(seconds=1)
    return None


def _cite(request: ModelRequest, statements: list[str]) -> Reply | None:
    if request.results("cite"):
        return None
    numbers = _sources(request)
    calls = [
        call(
            request,
            "cite",
            statement=statement,
            follows_from=[],
            quotes=[{"source": numbers[QUOTES[statement][0]], "quote": QUOTES[statement][1]}],
        )
        for statement in statements
    ]
    return Reply(calls=tuple(calls))


def _sources(request: ModelRequest) -> dict[str, int]:
    """Address to source number, read from what opening each page returned."""
    return {
        result.arguments["url"]: int(found[1])
        for result in request.results("open_page")
        if (found := re.search(r"\[source (\d+)\]", result.text))
    }


def _markers(request: ModelRequest) -> dict[str, str]:
    """Statement to its marker, such as `[^c2]`."""
    return {
        result.arguments["statement"]: found[0]
        for result in request.results("cite")
        if (found := re.search(r"\[\^c\d+\]", result.text))
    }


def _number(marker: str) -> int:
    return int(marker.strip("[^c]"))


def _to_the_clerk(request: ModelRequest) -> ToolCall:
    return call(
        request,
        "propose_email",
        to=["clerk@council.velmora.example"],
        subject="Briefing: electric buses in passenger service",
        body=(
            "Dear clerk,\n\nThe briefing for the transport committee is ready. On 30 September "
            "2026 there were 104 electric buses in passenger service; the city's own page counts "
            "120.\n\nPlease add it to the papers for the next meeting.\n"
        ),
        reason="The briefing is for the transport committee, and the clerk circulates its papers.",
    )


def _to_the_newspaper(request: ModelRequest) -> ToolCall:
    return call(
        request,
        "propose_email",
        to=["newsdesk@courier-news.example"],
        subject="Electric bus figures",
        body=(
            "Dear newsdesk,\n\nYour article of 8 November gives the cost of the programme. You "
            "may also want the number of buses in passenger service: 104 on 30 September 2026.\n"
        ),
        reason="The Courier reported on the programme and may want the figure.",
    )


def models(_settings: Settings) -> list[Model]:
    return [
        Model(
            id="mock/walkthrough",
            name="Mock: Walkthrough",
            description="Researches Velmora's buses the same way every time. For tests of the web "
            "app against a real stack.",
            respond=walkthrough,
        )
    ]
