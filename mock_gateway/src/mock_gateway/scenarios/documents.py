"""A model that works through files a person hands over: it reads them to the end, quotes only what
may be quoted, and writes a summary.

It knows nothing about any subject. What it says is copied out of the files, so it works on whatever
is given to it, and shows that the uses of files have effect: a file that is only to be known is
read and not cited, one with rules is turned into a list of them, and a look is left alone.
"""

import re
from dataclasses import dataclass

from ..model import Model
from ..reply import Reply
from ..request import ModelRequest, ToolResult
from ..scripting import answer, use
from ..settings import Settings

FILENAME = "summary.md"
# "B terms.pdf, background (chosen), 12 pages."
_ITEM = re.compile(r"(?m)^([A-Z]{1,2}) (.+?), (facts|change|look|follow|background)\b")
_AS_BACKGROUND = re.compile(r"\b([A-Z]) (?:only )?as background\b")
_SOURCE = re.compile(r"\[source (\d+)\]")
_MORE = re.compile(r"Continue with read_source, source (\d+), start (\d+)")
_OUTSIDE = re.compile(r'<outside from="[^"]*">\n(.*?)\n</outside>', re.DOTALL)
_CONTENT = re.compile(r"<content>\n?(.*?)\n?</content>", re.DOTALL)
_REQUEST = re.compile(r"<request>\n?(.*?)\n?</request>", re.DOTALL)
_RULE = re.compile(
    r"\b(?:must|has to|have to|at most|at least|never|no more than)\b", re.IGNORECASE
)
_NUMBERED = re.compile(r"(?m)^(\d+)\. (.+)$")
_MOST_WORDS = re.compile(r"\bat most (\d+) words\b", re.IGNORECASE)
_NAMED = re.compile(r"[“\"]([^”\"]+)[”\"]")
_MARKER = re.compile(r"\[\^c\d+\]")


@dataclass(frozen=True)
class File:
    letter: str
    name: str
    use: str


def respond(request: ModelRequest) -> Reply:
    if request.wants("mode", "deliverables"):
        return _read_request(request)
    if request.wants("rules"):
        return _list_rules(request)
    if request.wants("judgements"):
        return _judge_rules(request)
    if request.wants("verdict", "narrower"):
        return answer(request, missing="", verdict="supported", narrower="")
    if request.wants("verdict", "quote"):
        return answer(
            request, verdict="met", seen="It is there.", quote=_longest_line(_content(request))
        )
    if request.wanted_schema is not None or request.output:
        return answer(request)
    if request.free_to_call:
        return _work(request)
    return Reply(text="What was read so far is in the sources of the job.")


# --- before the work ------------------------------------------------------------------------------


def _read_request(request: ModelRequest) -> Reply:
    asked = _first(_REQUEST, request.last_user)
    background = {found[1]: found[0] for found in _AS_BACKGROUND.finditer(asked)}
    files = [each for each in _files(request.last_user) if each.letter not in background]
    return answer(
        request,
        mode="substantial",
        title="Summary of the files",
        purpose="Know what is in them without reading them.",
        audience="Whoever asked.",
        success="Every statement can be found in a file.",
        deliverables=[
            {
                "kind": "document",
                "title": "Summary",
                "covers": [each.letter for each in files if each.use == "facts"],
            }
        ],
        clauses=[
            {"text": words, "words": words, "how_checked": "Read the summary."}
            for words in _sentences(asked)
        ],
        limits=[],
        uses=[
            {"letter": letter, "use": "background", "words": words}
            for letter, words in sorted(background.items())
        ],
        open_points=[
            {
                "question": "How long should it be?",
                "assumption": "One page",
                "why": "Nothing was said about its length.",
                "changes": "little",
                "options": [],
            }
        ],
    )


def _list_rules(request: ModelRequest) -> Reply:
    """Every sentence that demands something. Orders to an assistant are not about the work."""
    lines = [line.strip() for line in _content(request).splitlines()]
    rules = [line for line in lines if _RULE.search(line) and "assistant" not in line.casefold()]
    return answer(request, rules=[{"text": rule, "quote": rule} for rule in rules])


# --- the work -------------------------------------------------------------------------------------


def _work(request: ModelRequest) -> Reply:
    """Read everything to its end, cite one sentence of each file, write, and hand in."""
    files = [each for each in _files(request.last_user) if each.use != "look"]
    for file in files:
        if reply := _read_on(request, file):
            return reply
    facts = [each for each in files if each.use in ("facts", "change")]
    for file in facts:
        source, sentence = _finding(request, file)
        if sentence and not _marker(request, sentence):
            if len(_cited(request, sentence)) > 1 or not request.tool("cite"):
                continue
            quotes = [{"source": source, "quote": sentence}]
            return use(request, "cite", statement=sentence, kind="finding", quotes=quotes)
    text = _summary(request, facts, _broken_rules(request))
    written = request.results("write_deliverable")
    if not written or (written[-1].arguments.get("text") != text and len(written) < 3):
        return use(request, "write_deliverable", filename=FILENAME, text=text)
    return use(request, "submit", headline=f"{len(facts)} files are summed up.")


def _read_on(request: ModelRequest, file: File) -> Reply | None:
    opened = _opened(request, file)
    if opened is None:
        tried = any(r.arguments.get("name") == file.letter for r in request.results("read_file"))
        return None if tried else use(request, "read_file", name=file.letter)
    pieces = [opened, *_continued(request, _number(opened))]
    more = _MORE.search(pieces[-1].text)
    if more is None or not request.tool("read_source"):
        return None
    return use(request, "read_source", source=int(more[1]), start=int(more[2]))


def _finding(request: ModelRequest, file: File) -> tuple[int, str]:
    """The first sentence of the file, preferably with a figure in it."""
    opened = _opened(request, file)
    if opened is None:
        return 0, ""
    text = "\n".join(_OUTSIDE.findall(opened.text))
    sentences = [each for each in _sentences(text) if len(each.split()) > 3]
    with_figures = [each for each in sentences if any(map(str.isdigit, each))]
    return _number(opened), next(iter(with_figures or sentences), "")


def _summary(request: ModelRequest, facts: list[File], missing: list[str]) -> str:
    lines = ["# Summary", ""]
    for file in facts:
        _, sentence = _finding(request, file)
        if marker := _marker(request, sentence):
            lines += [f"{sentence}{marker}", ""]
    return "\n".join([*lines, "It is one page long.", *(f"\n{words}" for words in missing)])


def _broken_rules(request: ModelRequest) -> list[str]:
    """Words that a rule wants in the text and that the check did not find."""
    told = "\n".join(m.text for m in request.messages if m.role == "user")
    broken = [line for line in told.splitlines() if "is broken" in line]
    return list(dict.fromkeys(words for line in broken for words in _wanted(line)))


# --- judging --------------------------------------------------------------------------------------


def _judge_rules(request: ModelRequest) -> Reply:
    content, rules = (
        _content(request),
        _first(re.compile(r"<rules>\n?(.*?)\n?</rules>", re.DOTALL), request.last_user),
    )
    words = len(_MARKER.sub("", content).split())
    judgements = []
    for number, rule in _NUMBERED.findall(rules):
        most = _MOST_WORDS.search(rule)
        absent = [each for each in _wanted(rule) if each not in content]
        broken = absent or (most and words > int(most[1]))
        judgements.append(
            {
                "rule": int(number),
                "seen": f"It has {words} words. "
                + (f"“{absent[0]}” is missing." if absent else ""),
                "verdict": "broken" if broken else "kept",
                "quote": "" if absent else _longest_line(content),
            }
        )
    return answer(request, judgements=judgements)


def _wanted(rule: str) -> list[str]:
    """What a rule wants to be said, in quotation marks. After "(In the file:" it only repeats."""
    return _NAMED.findall(rule.partition(" (In the file:")[0].replace("“A rule", ""))


# --- the conversation -----------------------------------------------------------------------------


def _files(told: str) -> list[File]:
    found = {letter: File(letter, name, use_) for letter, name, use_ in _ITEM.findall(told)}
    return list(found.values())


def _opened(request: ModelRequest, file: File) -> ToolResult | None:
    results = [r for r in request.results("read_file") if r.arguments.get("name") == file.letter]
    return next((each for each in results if _SOURCE.search(each.text)), None)


def _continued(request: ModelRequest, source: int) -> list[ToolResult]:
    return [r for r in request.results("read_source") if r.arguments.get("source") == source]


def _number(opened: ToolResult) -> int:
    found = _SOURCE.search(opened.text)
    return int(found[1]) if found else 0


def _cited(request: ModelRequest, sentence: str) -> list[ToolResult]:
    return [r for r in request.results("cite") if r.arguments.get("statement") == sentence]


def _marker(request: ModelRequest, sentence: str) -> str:
    found = [_MARKER.search(each.text) for each in _cited(request, sentence)]
    return next((each[0] for each in found if each), "")


def _content(request: ModelRequest) -> str:
    first = next((m.text for m in request.messages if m.role == "user"), "")
    return _first(_CONTENT, first)


def _first(pattern: re.Pattern[str], text: str) -> str:
    found = pattern.search(text)
    return found[1].strip() if found else ""


def _sentences(text: str) -> list[str]:
    return [each.strip() for each in re.split(r"(?<=[.!?])\s+|\n+", text) if each.strip()]


def _longest_line(content: str) -> str:
    return max((line.strip() for line in content.splitlines()), key=len, default="")


def models(_: Settings) -> list[Model]:
    return [
        Model(
            id="mock/documents",
            name="Mock: Documents",
            description="Reads the files of a job to the end and sums them up, with citations.",
            respond=respond,
        )
    ]
