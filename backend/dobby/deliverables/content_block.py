"""What an interactive page says about itself: its questions, their answers and the sources.

The page carries one block of data, and marks up each question the same way (see the prompt
`interactive_page`). So a check can answer every question in the page itself, and a person can read
them all as a list.
"""

import hashlib
import json
import re
from collections.abc import Iterator
from typing import Annotated, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, ValidationError, model_validator

from dobby.core.errors import Invalid

from .libraries import BLOCKS

_OPENS = re.compile(r"<(script|style)\b([^>]{0,2000})>", re.IGNORECASE)
_ENDS = {tag: re.compile(rf"</{tag}\s*>", re.IGNORECASE) for tag in ("script", "style")}
_ID = re.compile(r"(?<![\w-])id\s*=\s*[\"']?content[\"'\s>]", re.IGNORECASE)
_JSON = re.compile(r"\btype\s*=\s*[\"']?application/json", re.IGNORECASE)
_INLINE = re.compile(
    r"\bdata:((?:image|font|audio|video)/[\w.+-]{1,60});base64,[\w+/=]{200,}", re.IGNORECASE
)
_ROWS = re.compile(r"(?:\[[^\[\]]*+\],){200,}+")  # as `dobby_page` writes what it worked out
_MOST = 200  # questions, cards and notes of one page
_THOUSANDS = re.compile(r"\d{1,3}(?:[, ]\d{3})+(?:\.\d+)?")
_NUMBER = re.compile(
    r"[^\d.,+-]{0,3}(?P<sign>[+-]?)(?P<digits>\d[\d ,.]*|[.,]\d+)"
    r"(?:\s*[x×·*]\s*10\s*\^?\s*(?P<times>[+-]?\d{1,3})|e(?P<e>[+-]?\d{1,3}))?(?P<rest>.?)",
    re.IGNORECASE,
)

# "answer": [2.01] is as clear as "answer": ["2.01"].
type _Words = Annotated[str, Field(max_length=4_000, coerce_numbers_to_str=True)]


def _in_a_list(answer: object) -> object:
    """One answer means the same without a list around it, and an empty one is none."""
    if answer == "":
        return []
    return [answer] if isinstance(answer, str | int | float) else answer


class ContentItem(BaseModel):
    id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,64}$")
    kind: Literal["choice", "number", "text", "card", "note"]
    ask: _Words = ""
    options: list[_Words] = Field(default=[], max_length=20)
    answer: Annotated[list[_Words], BeforeValidator(_in_a_list)] = Field(default=[], max_length=20)
    tolerance: float = Field(default=0, ge=0)
    unit: str = Field(default="", max_length=40)
    explain: _Words = ""
    claims: list[_Words] = Field(default=[], max_length=20)
    text: _Words = ""

    @model_validator(mode="after")
    def _can_be_answered(self) -> ContentItem:
        problem = ""
        if self.kind != "note" and not (
            self.ask.strip() and self.answer and all(each.strip() for each in self.answer)
        ):
            problem = "needs `ask` and `answer`"
        elif self.kind == "choice" and len(set(self.options)) < max(2, len(self.options)):
            problem = "needs two or more different `options`"
        elif self.kind == "choice" and not set(self.answer) <= set(self.options):
            problem = "has an `answer` that is not one of its `options`, word for word"
        elif len(set(self.answer)) < len(self.answer):
            problem = "has the same `answer` twice"
        elif self.kind == "number" and [number_in(each) for each in self.answer].count(None):
            problem = "needs a plain number as `answer`, such as 12.5, with the unit in `unit`"
        elif self.kind == "note" and not self.text.strip():
            problem = "needs `text`"
        if problem:
            raise ValueError(f"{self.id} is a {self.kind} and {problem}.")
        return self

    @property
    def is_question(self) -> bool:
        return self.kind in ("choice", "number", "text")


class Content(BaseModel):
    model_config = ConfigDict(serialize_by_alias=True, validate_by_name=True)

    dobby: Literal[1] = Field(default=1, exclude=True)
    title: str = Field(default="", max_length=500)
    audience: str = Field(default="", alias="for", max_length=500)
    items: list[ContentItem] = Field(max_length=_MOST)

    @model_validator(mode="after")
    def _ids_differ(self) -> Content:
        ids = [each.id for each in self.items]
        twice = sorted({each for each in ids if ids.count(each) > 1})
        if twice:
            raise ValueError(f"{', '.join(twice)}: each item needs an id of its own.")
        return self

    @property
    def questions(self) -> list[ContentItem]:
        return [each for each in self.items if each.is_question]

    @property
    def words(self) -> str:
        """All of it to be read, a line for each thing."""
        lines = []
        for each in self.items:
            answer = [f"Answer: {' or '.join(each.answer)}"] if each.answer else []
            lines += [each.text, each.ask, *each.options, *answer, each.explain, ""]
        return "\n".join(lines).strip()


def content_of(page: str) -> Content | None:
    """None when the page has no block. `Invalid` says what is wrong with one that has."""
    blocks = [
        body
        for tag, attributes, body, _, _ in _blocks(page)
        if tag == "script" and _JSON.search(attributes) and _ID.search(attributes + ">")
    ]
    if not blocks:
        return None
    if len(blocks) > 1:
        raise Invalid("The page has more than one content block. It needs one, with everything.")
    try:
        return Content.model_validate(json.loads(blocks[0]))
    except ValueError as error:
        raise Invalid(f"The content block of the page cannot be read. {_why(error)}") from error


def own_code(page: str) -> str:
    """The page as somebody can read it: without the libraries in it, and with its pictures, fonts
    and long tables of figures only named. A block counts as a library only by its hash."""
    parts, at = [], 0
    for tag, attributes, body, start, end in _blocks(page):
        if name := BLOCKS.get(hashlib.sha256(_plain(body).encode()).hexdigest()):
            parts += [page[at:start], f"<{tag}{attributes}>/* {name}, unchanged */</{tag}>"]
            at = end
    code = _INLINE.sub(r"data:\1;base64,(not shown)", "".join([*parts, page[at:]]))
    return _ROWS.sub(lambda found: f'"({found[0].count("]")} rows, not shown)",', code)


def number_in(words: str) -> float | None:
    """A number as a person may write it: "1,250.5", "2,5", "3e8", "12 km" and "−3" are fine.
    None for what is no single number, such as "1/2"."""
    found = _NUMBER.match(words.strip().replace("−", "-").replace("\u00a0", " "))
    if not found or (found["rest"] and found["rest"] in "/:^*×·+-"):
        return None
    digits = found["digits"].strip(" ").rstrip(",.")
    if _THOUSANDS.fullmatch(digits):
        digits = digits.replace(",", "").replace(" ", "")
    elif "," in digits:  # as most of Europe writes it
        whole, _, part = digits.rpartition(",")
        digits = f"{re.sub(r'[. ]', '', whole)}.{part}"
    try:
        return float(f"{found['sign']}{digits}e{found['times'] or found['e'] or 0}")
    except ValueError:
        return None


def _blocks(page: str) -> Iterator[tuple[str, str, str, int, int]]:
    """Tag, attributes, content, start and end of each script and style, as a browser finds them:
    one that is not closed takes the rest of the page."""
    at = 0
    while opens := _OPENS.search(page, at):
        tag = opens[1].lower()
        ends = _ENDS[tag].search(page, opens.end())
        if ends is None:
            return
        yield tag, opens[2], page[opens.end() : ends.start()], opens.start(), ends.end()
        at = ends.end()


def _plain(body: str) -> str:
    return body.replace("\r\n", "\n").strip()


def _why(error: ValueError) -> str:
    if not isinstance(error, ValidationError):
        return f"It is not JSON: {error}."
    first = error.errors()[0]
    where = ".".join(str(part) for part in first["loc"])
    words = first["msg"].removeprefix("Value error, ")
    return f"{where}: {words}" if where else words
