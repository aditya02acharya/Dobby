"""A lead with three assistants, each reading its own page."""

from collections.abc import Sequence

from mock_gateway.request import ModelRequest

from tests.support.web import Site

from .harness import Engine
from .script import Reply, Script, submits, use, writes

TOPICS = ("Alder", "Birch", "Cedar")
FIGURES = {"Alder": 41, "Birch": 52, "Cedar": 63}
REPORT = "Bus report.md"
FINAL = "# Buses\n\nAlder has 41, Birch 52 and Cedar 63 electric buses.\n"


def pages(site: Site) -> None:
    """Pages of the own network are private. Each links to all, so the first one that is read does
    not make the addresses of the others look like something an agent put together."""
    links = " ".join(f'<a href="/{name.lower()}">{name}</a>' for name in FIGURES)
    for name, number in FIGURES.items():
        body = f"<title>{name} buses</title><p>{name} runs {number} electric buses in 2025.</p>"
        body += f"<p>See also: {links}</p>"
        site.html(f"/{name.lower()}", body)


def is_assistant(request: ModelRequest) -> bool:
    return "one assignment" in request.system


def topic_of(request: ModelRequest) -> str:
    """The one its assignment is about. The names of the others stand in it too, further down."""
    first = next(message.text for message in request.messages if message.role == "user")
    return first.split("how many electric buses ")[1].split(" ")[0]


def said_to(request: ModelRequest) -> str:
    """Everything but its own words and the results of its tools."""
    return "\n".join(message.text for message in request.messages if message.role == "user")


def asked_by(script: Script, topic: str) -> list[ModelRequest]:
    return [each for each in script.seen if is_assistant(each) and topic_of(each) == topic]


class Assistants:
    """Each opens its page, cites it, takes `notes` notes and reports."""

    def __init__(self, site: Site, notes: int = 2, seconds: float = 0.2) -> None:
        self.site, self.notes, self.seconds = site, notes, seconds

    def __call__(self, request: ModelRequest) -> Reply:
        name = topic_of(request)
        if not request.results("open_page"):
            reply = use(request, "open_page", url=f"{self.site.url}/{name.lower()}")
        elif not request.results("cite"):
            quote = f"{name} runs {FIGURES[name]} electric buses in 2025"
            page = request.results("open_page")[0].text
            assert "[source " in page, page
            source = int(page.split("[source ")[1].split("]")[0])
            quotes = [{"source": source, "quote": quote}]
            reply = use(request, "cite", statement=f"{quote}.", kind="finding", quotes=quotes)
        elif len(done := request.results("take_note")) < self.notes:
            reply = use(request, "take_note", text=f"{name} thought {len(done) + 1}")
        else:
            reply = use(request, "submit", report=self.report(request))
        return reply.delivered(seconds=self.seconds)

    def report(self, request: ModelRequest) -> str:
        name = topic_of(request)
        town = "Birch Town" if "Birch Town" in said_to(request) else name
        return f"{town} runs {FIGURES[name]} electric buses."


def assignments(names: Sequence[str] = TOPICS) -> list[dict]:
    task = "Find how many electric buses {} runs, with a source."
    return [{"title": f"{name} buses", "task": task.format(name)} for name in names]


def reported(request: ModelRequest) -> list[str]:
    """Whose reports the lead has, in results of tools or told by the engine."""
    text = "\n".join(message.text for message in request.messages if message.role != "assistant")
    return [name for name in TOPICS if f"runs {FIGURES[name]} electric buses." in text]


def patient_lead(request: ModelRequest) -> Reply:
    """Shares the reading out, waits until everybody has reported, then writes and submits."""
    if not request.results("delegate"):
        return use(request, "delegate", assignments=assignments())
    if len(reported(request)) < len(TOPICS):
        return use(request, "direct_assistants", do="wait")
    return write_up(request)


def write_up(request: ModelRequest) -> Reply:
    if not request.results("write_deliverable"):
        return writes(request, FINAL, REPORT)
    return submits(request)


async def until_asked(engine: Engine, script: Script, times: int, after: str = "cite") -> None:
    """`times` questions of assistants had a result of this tool in them."""

    async def reached() -> bool:
        return (
            sum(is_assistant(each) and bool(each.results(after)) for each in script.seen) >= times
        )

    await engine.until(reached, f"{times} questions after {after}")
