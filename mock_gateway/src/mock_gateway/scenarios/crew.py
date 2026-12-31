"""A model that shares its reading out: a lead with one assistant for each part of the request.

"Compare the fleet, the depots and the costs of Velmora" gives three assistants. Each searches the
fixture web for its part, slowly enough for a person to say something meanwhile, and reads what was
said: "Use the audit report instead" makes it search again with these words, and "For the depots,
use the audit report instead" only the one that reads about them. When the work is brought to an
end, the lead writes down what it is shown.
"""

import re

from ..model import Model
from ..reply import Reply
from ..request import ModelRequest
from ..scripting import answer, use
from ..settings import Settings

FILENAME = "comparison.md"
_SECONDS = 4.0  # for one step of an assistant
_NOTES = 2
_REQUEST = re.compile(r"<request>\n?(.*?)\n?</request>", re.DOTALL)
_ASSIGNMENT = re.compile(r"Find out about (.+?), with a source\.")
_WORD = re.compile(r"While you worked, a person said this to [^\n]+\.\n[^\n:]+: ([^\n]+)")
_WORD_OF_LEAD = re.compile(r"The agent that leads this job says: ([^\n]+)")
_FOR = re.compile(r"For ([^,]+), ")  # "For the depots, use the audit report instead"
_ADDRESS = re.compile(r"https?://\S+")
_SOURCE = re.compile(r"\[source (\d+)\]")
_OUTSIDE = re.compile(r'<outside from="source [^"]*">\n(.*?)\n</outside>', re.DOTALL)
_REPORT = re.compile(r'<outside from="the assistant [^"]*">\n(.*?)\n</outside>', re.DOTALL)
_CLAIM = re.compile(r"[^\n]*?[^\n\-• ][^\n]*?\[\^c\d+\]")
_MARKER = re.compile(r"\[\^c\d+\]")
_CONTENT = re.compile(r"<content>\n?(.*?)\n?</content>", re.DOTALL)


def respond(request: ModelRequest) -> Reply:
    if request.wants("mode", "deliverables"):
        return _read_request(request)
    if request.wants("verdict", "narrower"):
        return answer(request, missing="", verdict="supported", narrower="")
    if request.wants("verdict", "quote"):
        lines = _first(_CONTENT, _told(request)).splitlines()
        quote = max((line.strip() for line in lines), key=len, default="")
        return answer(request, verdict="met", seen="It is there.", quote=quote)
    if request.wanted_schema is not None or request.output:
        return answer(request)
    if request.offers("write_deliverable"):
        return _lead(request)
    if request.offers("submit"):
        return _assistant(request).delivered(seconds=_SECONDS)
    return Reply(text="What was read so far is in the sources of the job.")


def _read_request(request: ModelRequest) -> Reply:
    asked = _first(_REQUEST, _told(request))
    return answer(
        request,
        mode="substantial",
        title="Comparison",
        purpose="See the parts side by side.",
        audience="Whoever asked.",
        success="Every statement has a source.",
        deliverables=[{"kind": "document", "title": "Comparison"}],
        clauses=[{"text": asked, "words": asked, "how_checked": "Read the comparison."}],
        limits=[],
    )


def _parts(request: ModelRequest) -> list[str]:
    """ "Compare the fleet, the depots and the costs of Velmora" has three."""
    asked = _first(_REQUEST, _told(request)).splitlines()[0].rstrip(" .?!")
    words = re.sub(r"^\W*compare\s+", "", asked, flags=re.IGNORECASE)
    parts = [part.strip() for part in re.split(r",|\band\b", words) if len(part.strip()) > 2]
    return parts[:4] or [asked]


def _lead(request: ModelRequest) -> Reply:
    if request.offers("delegate"):
        if not request.results("delegate"):
            assignments = [
                {"title": part[:60], "task": f"Find out about {part}, with a source."}
                for part in _parts(request)
            ]
            return use(request, "delegate", assignments=assignments)
        news = _last_news(request)
        still_at_work = "Still at work:" in news or "Your assistants go on" in news
        if still_at_work and request.offers("direct_assistants"):
            return use(request, "direct_assistants", do="wait")
    text = "\n".join(["# Comparison", *_found(request)])
    written = request.results("write_deliverable")
    if not written or (written[-1].arguments.get("text") != text and len(written) < 3):
        return use(request, "write_deliverable", filename=FILENAME, text=text)
    return use(request, "submit", headline="The parts are compared.")


def _last_news(request: ModelRequest) -> str:
    """What it heard last about its assistants, from a tool or from the engine."""
    about = [each.text for each in request.messages if each.role != "assistant"]
    return next((t for t in reversed(about) if "assistant" in t or "Still at work:" in t), "")


def _found(request: ModelRequest) -> list[str]:
    """The statements with a marker, in reports or in what it is shown at the end."""
    shown = "\n".join(each.text for each in request.messages if each.role in ("user", "tool"))
    reports = "\n".join(_REPORT.findall(shown))
    lines = _CLAIM.findall(reports) or _CLAIM.findall(shown)
    found = dict.fromkeys(line.strip().removeprefix("- ") for line in lines)
    return [f"\n{line}" for line in found] or ["\nNothing was found in the time there was."]


def _assistant(request: ModelRequest) -> Reply:
    told = _told(request)
    about = _first(_ASSIGNMENT, told)
    said = [*_WORD.findall(told), *_WORD_OF_LEAD.findall(told)]
    words = [
        each for each in said if not (to := _FOR.match(each)) or to[1].lower() in about.lower()
    ]
    query = words[-1] if words else about
    searched = [r for r in request.results("search_web") if r.arguments.get("query") == query]
    if not searched and request.offers("search_web"):
        return use(request, "search_web", query=query)
    address = _ADDRESS.search(searched[-1].text) if searched else None
    if address and not any(
        page.arguments.get("url") == address[0] for page in request.results("open_page")
    ):
        return use(request, "open_page", url=address[0])
    pages = [page for page in request.results("open_page") if _SOURCE.search(page.text)]
    if pages and (sentence := _finding(pages[-1].text)) and not _cited(request, sentence):
        source = int(_SOURCE.findall(pages[-1].text)[0])
        quotes = [{"source": source, "quote": sentence}]
        return use(request, "cite", statement=sentence, kind="finding", quotes=quotes)
    notes = request.results("take_note")
    if len(notes) < _NOTES and request.offers("take_note"):
        return use(request, "take_note", text=f"Read about {about}, note {len(notes) + 1}")
    cited = [
        f"{each.arguments.get('statement')}{marker[0]}"
        for each in request.results("cite")
        if (marker := _MARKER.search(each.text))
    ]
    return use(request, "submit", report="\n".join(cited) or f"Nothing was found about {about}.")


def _finding(page: str) -> str:
    """The first sentence with a figure in it."""
    text = _first(_OUTSIDE, page)
    sentences = [each.strip() for each in re.split(r"(?<=[.!?])\s+|\n+", text)]
    figures = (s for s in sentences if len(s.split()) > 4 and any(map(str.isdigit, s)))
    return next(figures, "")


def _cited(request: ModelRequest, sentence: str) -> bool:
    return any(each.arguments.get("statement") == sentence for each in request.results("cite"))


def _told(request: ModelRequest) -> str:
    return "\n".join(each.text for each in request.messages if each.role == "user")


def _first(pattern: re.Pattern[str], text: str) -> str:
    found = pattern.search(text)
    return found[1].strip() if found else ""


def models(_: Settings) -> list[Model]:
    return [
        Model(
            id="mock/crew",
            name="Mock: Crew",
            description="Shares its reading out to assistants, who hear what a person says.",
            respond=respond,
        )
    ]
