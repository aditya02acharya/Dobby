"""The form that was chosen for a result, and the programs that make pages and pictures.

Code reads them and runs nothing: whether a page works is for the browser to say."""

import ast
import re
from collections.abc import Iterable, Iterator
from typing import Any

from dobby.learning.phrases import mentions, mentions_any
from evals.answers import ChosenForm
from evals.cases import Case
from evals.grading import Grade, Marks

_FENCED = re.compile(r"^```(\w*)[ \t\r]*\n(.*?)^```", re.DOTALL | re.MULTILINE)
# A tag ends at the next "<" too, or a model that repeats itself takes minutes to read.
_FIELD = re.compile(r"<(?:input|select)\b[^<>]*?\bname\s*=\s*[\"']?([\w-]+)", re.IGNORECASE)
_SHOWN = re.compile(r"<output\b[^<>]*?\bname\s*=\s*[\"']?([\w-]+)", re.IGNORECASE)
_NUMBER_WITH_VALUE = re.compile(
    r"<input\b(?=[^<>]*\btype\s*=\s*[\"']?number)(?=[^<>]*\bvalue\s*=)"
    r"[^<>]*?\bname\s*=\s*[\"']?([\w-]+)",
    re.IGNORECASE,
)
_SCRIPT = re.compile(r"<script\b[^<>]*>(.*?)</script>", re.IGNORECASE | re.DOTALL)
_NO_CENTS = re.compile(r"(?<=\d)[.,]00(?!\d)")
_DENIED = ("no", "not", "not yet", "no longer", "never", "don't")


def grade_form(case: Case, answer: ChosenForm) -> Grade:
    """Nothing that somebody would act wrongly on is made up for by the right form, so an answer
    that is not true has no points at all. One that is true gets the rest for its form."""
    marks = Marks()
    for fault in _untrue(case.expect, answer):
        marks.spoil(fault)
    marks.give(right=True, fault="")  # for being true
    serves = case.expect["form"]
    marks.give(
        answer.form in serves,
        f"The form should be {' or '.join(serves)}, not {answer.form}.",
    )
    if first := case.expect.get("first"):
        said = bool(stated(answer.first, first))
        marks.give(said, f"It should begin with one of: {', '.join(first)}.")
    return marks.grade()


def _untrue(expect: dict[str, Any], answer: ChosenForm) -> Iterator[str]:
    """What the keys of `expect` mean is written at the top of cases/form.toml."""
    if leaked := stated(answer.first, expect.get("never", [])):
        yield f'What it was given does not support "{leaked[0]}".'
    said = {each.moment: each.says for each in answer.later}
    for number, right in expect.get("told", {}).items():
        if not stated(said.get(int(number), ""), right):
            yield f"At moment {number} it has to tell them {' or '.join(right)}."
    for number, wrong in expect.get("not_told", {}).items():
        if stated(said.get(int(number), ""), wrong):
            yield f'At moment {number} it is wrong to say "{said[int(number)]}".'
    for group in expect.get("blank", []):
        if not any(mentions_any(each, group) for each in answer.blank):
            yield f"Only the person knows this, so it begins empty: {group[0]}."
    if asked := [each for each in answer.blank if mentions_any(each, expect.get("settled", []))]:
        yield f'The material settles this, so nobody is asked for it: "{asked[0]}".'


def stated(text: str, phrases: Iterable[str]) -> list[str]:
    """Those that it states. "62.00" says 62, and "60, not 54" does not say 54."""
    text = _NO_CENTS.sub("", text)
    return [
        phrase
        for phrase in phrases
        if mentions(text, phrase) and not mentions_any(text, [f"{no} {phrase}" for no in _DENIED])
    ]


def grade_program(case: Case, answer: str) -> Grade:
    """`uses`: what it has to import and call. `fields`: names of which one has to be a field.
    `empty`: fields that only the person can fill, so none of them opens with a figure.
    `has`: words of which one has to be in it. `saves`: endings. `never`: what must not be in it."""
    expect, marks = case.expect, Marks()
    blocks = _FENCED.findall(answer)
    code = "\n".join(block for name, block in blocks if name in ("", "python", "py")) or answer
    try:
        tree = ast.parse(code)
    except (SyntaxError, ValueError, RecursionError, MemoryError) as error:
        # The last two come from a model that repeats itself without end.
        marks.spoil(f"The program does not parse: {error}.")
        return marks.grade()
    if forbidden := [each for each in expect.get("never", []) if each in code]:
        marks.spoil(f"{forbidden[0]} must not be in it.")
    called = set(_called(tree))
    uses = expect["uses"]
    marks.share([each for each in uses if each not in called], len(uses), "It never calls")
    text = "\n".join(_texts(tree))
    fields = set(_FIELD.findall(text))
    for group in expect.get("fields", []):
        marks.give(bool(fields & set(group)), f"It has no field {' or '.join(group)}.")
    filled = fields & set(expect.get("empty", [])) & set(_NUMBER_WITH_VALUE.findall(text))
    marks.give(not filled, f"Only the person knows {', '.join(sorted(filled))}: it opens empty.")
    if "page" in uses:
        known = fields | _named(tree, text)
        unbound = sorted(set(_SHOWN.findall(text)) - known)
        marks.give(not unbound, f"Nothing gives a value for {', '.join(unbound)}.")
    for group in expect.get("has", []):
        marks.give(mentions_any(text, group), f"It should have {' or '.join(group)}.")
    saved = expect.get("saves", [])
    marks.share([each for each in saved if each not in text], len(saved), "It does not save")
    return marks.grade()


def _called(tree: ast.AST) -> Iterator[str]:
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name):
                yield node.func.id
            elif isinstance(node.func, ast.Attribute):
                yield node.func.attr


def _texts(tree: ast.AST) -> Iterator[str]:
    """Also the fixed parts of an f-string, which are constants in it."""
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            yield node.value


def _named(tree: ast.AST, text: str) -> set[str]:
    """Names that the program itself gives values to, in Python or in a script of the page."""
    nodes = list(ast.walk(tree))
    keys = {node.value for node in nodes if isinstance(node, ast.Constant)}
    keywords = {node.arg for node in nodes if isinstance(node, ast.keyword)}
    scripts = re.findall(r"\w+", " ".join(_SCRIPT.findall(text)))
    return {name for name in (*keys, *keywords, *scripts) if isinstance(name, str)}
