"""A model that recommends one of several options out of a table: a file with a line for each option
and "|" between the cells.

    Name | price in € | delivery in weeks | warranty in years
    Brandt | 48,000 | 8 | 5
    Kranz | 44,000 | 14 | not said

It works out nothing itself. It cites the lines, hands the values to `weigh_options` and writes down
what that says comes first, so a person who changes what counts gets another text in the next round.
How much a column counts is read from sentences such as "The price matters a lot".
"""

import re
from dataclasses import dataclass
from typing import Any

from ..model import Model
from ..reply import Reply
from ..request import ModelRequest
from ..scripting import answer, use
from ..settings import Settings

FILENAME = "recommendation.md"  # the brief promises it: Dobby keeps that name
_REQUEST = re.compile(r"<request>\n?(.*?)\n?</request>", re.DOTALL)
_CONTENT = re.compile(r"<content>\n?(.*?)\n?</content>", re.DOTALL)
_SOURCE = re.compile(r"\[source (\d+)\]")
_ROW = re.compile(r"(?m)^.*\|.*$")
_MARKER = re.compile(r"\[\^c(\d+)\]")
_FIRST = re.compile(r"(?:Choice \d+\. |”: )(.+?) comes first(, but it is close)?\.")
_WHY = re.compile(r"(It is ahead of .+?|All the others break a limit\.)(?=\s+(?:If|The)\b|\n|$)")
_NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")
_SENTENCE = re.compile(r"(?<=[.!?])\s+")
_MORE_IS_BETTER = re.compile(r"warranty|rooms|size|speed|years of", re.IGNORECASE)
_LEVELS = {"most": "most", "a lot": "much", "a bit": "little", "a little": "little"}
_CHOOSES = re.compile(r"\b(?:which|recommend|choose|welche)\b", re.IGNORECASE)


@dataclass(frozen=True)
class Table:
    source: int
    columns: list[tuple[str, str]]  # name and unit
    rows: list[tuple[str, list[str]]]  # the line as it stands in the file, and its cells


def respond(request: ModelRequest) -> Reply:
    if request.wants("mode", "deliverables"):
        return _read_request(request)
    if request.wants("lines", "substantial"):
        return answer(request, lines=[], limits=[], substantial=False)
    if request.wants("verdict", "narrower"):
        return answer(request, missing="", verdict="supported", narrower="")
    if request.wants("verdict", "quote"):
        lines = _first(_CONTENT, _told(request)).splitlines()
        quote = next((each for each in lines if each.startswith("We recommend")), "")
        return answer(request, verdict="met", seen="It names one of them.", quote=quote)
    if request.wanted_schema is not None or request.output:
        return answer(request)
    if request.free_to_call:
        return _work(request)
    return Reply(text="The table was weighed, and the text recommends what came first.")


def _read_request(request: ModelRequest) -> Reply:
    asked = _first(_REQUEST, request.last_user)
    question = next((each for each in _SENTENCE.split(asked) if _CHOOSES.search(each)), asked)
    return answer(
        request,
        mode="substantial",
        title=question.rstrip(".?"),
        purpose="Decide which one to take.",
        audience="Whoever asked.",
        success="One of them is recommended, with what speaks for it.",
        deliverables=[{"kind": "document", "title": "Recommendation", "covers": ["A"]}],
        clauses=[{"text": question, "words": question, "how_checked": "Read the first sentence."}],
        limits=[],
        uses=[],
        open_points=[],
        chooses=bool(_CHOOSES.search(asked)),
    )


def _work(request: ModelRequest) -> Reply:
    table = _table(request)
    if table is None:
        return use(request, "read_file", name="A")
    for line, cells in table.rows:
        if not _claim(request, line):
            quotes = [{"source": table.source, "quote": line}]
            said = f"{cells[0]}: {_in_words(table, cells)}."
            return use(request, "cite", statement=said, kind="finding", quotes=quotes)
    if not request.results("weigh_options"):
        return use(request, "weigh_options", **_set_out(request, table))
    text = _text(request, table)
    written = request.results("write_deliverable")
    if written and written[-1].arguments.get("text") == text:
        return use(request, "submit", headline=f"We recommend {_result(request)[0]}.")
    return use(request, "write_deliverable", filename=FILENAME, text=text)


def _set_out(request: ModelRequest, table: Table) -> dict[str, Any]:
    asked = _first(_REQUEST, _told(request))
    sentences = _SENTENCE.split(asked)
    criteria: list[dict[str, Any]] = []
    for name, unit in table.columns:
        better = "high" if _MORE_IS_BETTER.search(name) else "low"
        criterion: dict[str, Any] = {"name": name, "unit": unit, "better": better}
        for sentence in sentences:
            level = next((level for words, level in _LEVELS.items() if words in sentence), "")
            if level and name.casefold() in sentence.casefold():
                criterion |= {"importance": level, "words": sentence}
        criteria.append(criterion)
    values = [
        {
            "option": cells[0],
            "criterion": name,
            "value": float(found[0].replace(",", "")),
            "claim": _claim(request, line),
        }
        for line, cells in table.rows
        for (name, _), cell in zip(table.columns, cells[1:], strict=False)
        if (found := _NUMBER.search(cell))
    ]
    question = next((each for each in sentences if _CHOOSES.search(each)), asked)
    options = [cells[0] for _, cells in table.rows]
    return {"question": question, "options": options, "criteria": criteria, "values": values}


def _text(request: ModelRequest, table: Table) -> str:
    """The recommendation first, then every option with where its values are from."""
    winner, is_close, why = _result(request)
    others = [cells[0] for _, cells in table.rows if cells[0] != winner]
    marker = _MARKER.findall(request.results("weigh_options")[-1].text)[-1]
    said = f"We recommend {winner}.[^c{marker}] {why}".strip()
    if is_close:
        said += f" It is close, and {others[0]} would do as well."
    lines = [
        f"{cells[0]}: {_in_words(table, cells)}.[^c{_claim(request, line)}]"
        for line, cells in table.rows
    ]
    return "\n\n".join(["# Recommendation", said, *lines]) + "\n"


def _result(request: ModelRequest) -> tuple[str, bool, str]:
    """What comes first, whether it is close, and why. What a person changed since then is told
    in the conversation and in the state, so the last word counts."""
    told = [request.results("weigh_options")[-1].text]
    told += [each.text for each in request.messages if each.role == "user"]
    latest = next((each for each in reversed(told) if _FIRST.search(each)), "")
    found = list(_FIRST.finditer(latest))
    if not found:
        return "Nothing", False, ""
    why = _WHY.search(latest, found[-1].end())
    return found[-1][1], bool(found[-1][2]), why[1] if why else ""


def _table(request: ModelRequest) -> Table | None:
    for opened in request.results("read_file"):
        source, lines = _SOURCE.search(opened.text), _ROW.findall(opened.text)
        if source and lines:
            heads, *rows = [(line.strip(), _cells(line)) for line in lines]
            columns = [_column(each) for each in heads[1][1:]]
            return Table(int(source[1]), columns, rows)
    return None


def _cells(line: str) -> list[str]:
    return [each.strip() for each in line.strip().strip("|").split("|")]


def _column(head: str) -> tuple[str, str]:
    name, _, unit = head.partition(" in ")
    return name.strip(), unit.strip()


def _in_words(table: Table, cells: list[str]) -> str:
    pairs = zip(table.columns, cells[1:], strict=False)
    return ", ".join(
        f"{name} {cell} {unit}".strip() if _NUMBER.search(cell) else f"{name} {cell}"
        for (name, unit), cell in pairs
    )


def _claim(request: ModelRequest, line: str) -> int:
    for each in request.results("cite"):
        quotes = each.arguments.get("quotes") or [{}]
        if quotes[0].get("quote") == line and (found := _MARKER.search(each.text)):
            return int(found[1])
    return 0


def _told(request: ModelRequest) -> str:
    return "\n".join(each.text for each in request.messages if each.role == "user")


def _first(pattern: re.Pattern[str], text: str) -> str:
    found = pattern.search(text)
    return found[1].strip() if found else ""


def models(_: Settings) -> list[Model]:
    return [
        Model(
            id="mock/choice",
            name="Mock: Choice",
            description="Weighs the options in a table and recommends the one that comes first.",
            respond=respond,
        )
    ]
