"""Pages for use, and plans to try them out, read by code without a browser."""

import re
from collections.abc import Iterable, Sequence
from html.parser import HTMLParser

from dobby.core.errors import Invalid
from dobby.deliverables.content_block import Content, content_of
from dobby.learning.phrases import mentions_any, plain
from dobby.prompts.schemas import Interaction, Interactions
from evals.cases import Case
from evals.grading import Grade, Marks

_BLOCK = re.compile(r"<script[^>]*application/json[^>]*>.*?</script>", re.DOTALL | re.IGNORECASE)
_ELSEWHERE = re.compile(
    r"(?:\b(?:src|href)\s*=|\burl\(|\bfetch\(|\bfrom|\bimport\(?)\s*[\"'`]?\s*(?:https?:)?//",
    re.IGNORECASE,
)
_STORES = re.compile(r"\b(?:localStorage|sessionStorage|indexedDB)\b")
_TELLING = 25  # characters; a shorter explanation may stand elsewhere by chance
_MARKS = ("question", "check", "result")


def grade_page(case: Case, answer: str) -> Grade:
    """What the guide asks for and code can see: the browser checks see the rest."""
    expect, marks, begin = case.expect, Marks(), answer.find("<")
    page = answer[begin:] if begin >= 0 else ""
    if outside := _ELSEWHERE.search(page) or _STORES.search(page):
        marks.give(right=False, fault=f"One file needs nothing else, and this has {outside[0]}.")
    if forbidden := [each for each in expect.get("never", []) if each in page]:
        marks.spoil(f"{forbidden[0]} must not be in it.")
    marks.give("viewport" in page, "It has no viewport, so nobody can read it on a phone.")
    try:
        content = content_of(page)
    except Invalid as error:
        content, why = None, error.message
    else:
        why = "It has no block of questions with id=content."
    if content is None:
        marks.spoil(why)
        return marks.grade()
    _grade_content(expect, content, marks)
    code = _BLOCK.sub("", page)
    if words := expect.get("has"):
        marks.give(mentions_any(page, words), f"It should say {' or '.join(words)}.")
    if content.questions:
        lacks = [
            f"data-{each}" for each in _MARKS if not re.search(rf"data(?:-|set\.){each}", code)
        ]
        marks.share(lacks, len(_MARKS), "Its elements lack")
    copied = [e.id for e in content.items if len(e.explain) >= _TELLING and e.explain in code]
    marks.give(not copied, f"The explanation of {', '.join(copied)} stands outside the block too.")
    return marks.grade()


def _grade_content(expect: dict, content: Content, marks: Marks) -> None:
    asked, items = len(content.questions), len(content.items)
    least, most = expect.get("questions", 0), expect.get("items", 0)
    marks.give(asked >= least, f"It has {asked} questions in the block; {least} were asked for.")
    marks.give(items >= most, f"It has {items} items in the block; {most} were asked for.")
    kinds = {each.kind for each in content.items}
    absent = [kind for kind in expect.get("kinds", []) if kind not in kinds]
    marks.share(absent, len(expect.get("kinds", [])), "Kinds that are missing")
    answers = {plain(answer) for each in content.items for answer in each.answer}
    groups: list[list[str]] = expect.get("answers", [])
    wrong = [group[0] for group in groups if not answers & set(map(plain, group))]
    marks.share(wrong, len(groups), "No item has the answer")
    claims = {claim.strip("[]^") for each in content.items for claim in each.claims}
    marks.share(
        [claim for claim in expect.get("claims", []) if claim not in claims],
        len(expect.get("claims", [])),
        "No item names the claim",
    )


# --- plans to try a page out ------------------------------------------------------------------

_ACTS = frozenset({"click", "hover", "check", "fill", "select", "press"})
_ID = re.compile(r"#([A-Za-z][\w-]*)|\[id=[\"']?([\w-]+)")
_WORDS = re.compile(r"(?:text=|name=|has-text\(|label=|placeholder=)\s*[\"'/]?([^\"'/\])]+)")
_VOID = frozenset({"input", "br", "img", "meta", "link", "hr"})


class _Elements(HTMLParser):
    """The words and names of every element that has an id."""

    def __init__(self) -> None:
        super().__init__()
        self.words: dict[str, str] = {}
        self._open: list[tuple[str, str]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        named = {name: value or "" for name, value in attrs}
        around = " ".join(self.words.get(own, "") for name, own in self._open if name == "label")
        if own := named.get("id", ""):
            self.words[own] = f"{named.get('aria-label', '')} {around}"
        if tag == "label" and not own:
            own = f"label {len(self.words)}"
            self.words[own] = ""
        if tag not in _VOID:
            self._open.append((tag, own))

    def handle_endtag(self, tag: str) -> None:
        while self._open and self._open.pop()[0] != tag:
            pass

    def handle_data(self, data: str) -> None:
        for _, own in self._open:
            if own:
                self.words[own] += data


def grade_plan(case: Case, answer: Interactions) -> Grade:
    """`uses`: ids that have to be operated. `sees`: ids or words of which one has to be expected
    after that. `never`: words that no step may have."""
    expect, marks = case.expect, Marks()
    parsed = _Elements()
    parsed.feed(case.text("page"))
    acts = [step for step in answer.steps if step.do in _ACTS]
    lost = [step.target for step in acts if not _ids(step, parsed.words)]
    marks.give(not lost, f"The page has no element {', '.join(lost)}.")
    operated = {own for step in acts for own in _ids(step, parsed.words)}
    unused = [own for own in expect["uses"] if own not in operated]
    marks.share(unused, len(expect["uses"]), "It never uses")
    seen = _is_seen(answer.steps, expect["sees"], parsed.words)
    marks.give(seen, f"After an action it should expect {' or '.join(expect['sees'])}.")
    if answer.steps:
        shown = answer.steps[-1].do.startswith(("expect", "wait"))
        marks.give(shown, "It ends with an action, and nobody looks what came of it.")
    text = " ".join(f"{step.target} {step.value}" for step in answer.steps)
    if forbidden := [each for each in expect.get("never", []) if each in text]:
        marks.spoil(f"{forbidden[0]} must not be in a step.")
    return marks.grade()


def _ids(step: Interaction, elements: dict[str, str]) -> set[str]:
    """The elements of the page that a selector can mean."""
    named = {first or second for first, second in _ID.findall(step.target)}
    if named:
        return named & set(elements)
    words = [plain(each) for each in _WORDS.findall(step.target)]
    return {own for own, text in elements.items() if words and all(w in plain(text) for w in words)}


def _is_seen(steps: Sequence[Interaction], wanted: Iterable[str], elements: dict[str, str]) -> bool:
    """Something put in that shows up again counts too, whatever element it is in."""
    has_acted, given = False, set[str]()
    for step in steps:
        if step.do in _ACTS:
            has_acted = True
            given |= {step.value} if step.do == "fill" and step.value.strip() else set()
        elif has_acted and step.do.startswith(("expect", "wait")):
            text = f"{step.target} {step.value}"
            ids = _ids(step, elements)
            if any(own in ids if own in elements else own in text for own in wanted):
                return True
            if any(value in text for value in given):
                return True
    return False
