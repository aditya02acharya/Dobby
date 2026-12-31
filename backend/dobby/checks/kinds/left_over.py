"""That nothing but the look was taken from the file that gave it."""

import asyncio
import re
from collections.abc import Sequence
from dataclasses import replace
from itertools import groupby

from dobby.checks.context import CheckContext
from dobby.checks.records import Subject
from dobby.checks.registry import Checker, CheckResult, Watch, could_not_run, failed, passed
from dobby.checks.words import count, quoted
from dobby.deliverables.exports.packages import read_package
from dobby.deliverables.looks.service import Given
from dobby.deliverables.looks.words import words_apart_from_look, words_of_look
from dobby.evidence.marks import without_markers

from .every_file import text_proof
from .looks import format_of, look_applies, look_given

_IN_A_ROW = 5  # words that nobody writes twice by chance
_LONG_ROW, _LONG_WORDS, _LONG = 8, 2, 5  # of short words, as in "at the end of the", more
_NUMBER = re.compile(r"\d{1,3}(?:[.,’' \u00a0\u202f]\d{3})+(?:[.,]\d+)?(?!\d)|\d+(?:[.,]\d+)*")
# Chinese and Japanese have no spaces, so there each character counts as a word.
_WORD = re.compile(r"[\u3040-\u30ff\u3400-\u9fff]|[^\W\u3040-\u30ff\u3400-\u9fff]+(?:['’]\w+)?")


class NothingLeftOver(Checker):
    key = "nothing_left_over"
    name = "Nothing is left from the example"
    description = (
        "No sentence or unusual figure from the file whose look was used is in the result, its "
        "notes or its properties, and nobody who wrote that file is named."
    )
    closes_when = "what comes from the example is gone"
    watches = frozenset(
        {Watch.FILE, Watch.PROMISES, Watch.USES, Watch.SUPPLIED, Watch.BRIEF, Watch.SOURCES}
    )
    since = 2

    def applies(self, subject: Subject) -> bool:
        return look_applies(subject, quotable=False)

    async def run(self, ctx: CheckContext) -> CheckResult:
        given = await look_given(ctx)
        if given is None:
            return passed("The file that it should look like is no longer there for its look.")
        letter = given.item.letter
        old = await ctx.bench.looks.words(given.item.file)
        if old is None:
            return could_not_run(
                f"{letter} could not be read, so nobody knows what must not be left of it.",
                resolution=f"{letter} is handed over again as a file that opens",
                to_do="Add the example again as a file that opens, or look for its words yourself.",
            )
        made = format_of(ctx)
        said = without_markers(await ctx.text())
        if made:
            result = read_package(await ctx.delivered(made))
            here = await asyncio.to_thread(words_apart_from_look, result)
            said = "\n".join([said, *here.passages, *here.names])
        known = await _known(ctx, given)
        found = await asyncio.to_thread(_left, old.passages, old.names, said, known)
        if found:
            more = f" {count(len(found) - 1, 'more passage')} like this." if found[1:] else ""
            return failed(
                f"This comes from {letter}, which is there only for its look: {quoted(found[0])}."
                f"{more}",
                text_proof(f"From {letter}", found),
                plain=f"This is left from {given.item.name}: {quoted(found[0], most=100)}",
            )
        words = f"No sentence or figure from {letter} is in the result, nor who wrote it."
        looked = count(len(old.passages) + len(old.names), "passage")
        return replace(passed(f"{looked} of {letter} looked for. {words}"), shows=words)


async def _known(ctx: CheckContext, given: Given) -> str:
    """What may be said although the example says it too: the person's own words, what other
    material says, and what stands on every slide or page."""
    records = ctx.records
    texts = [
        "Dobby",  # stands in the properties of whatever it writes
        records.job.request,
        *(clause.text for clause in records.active_clauses),
        *(said.text for said in records.instructions),
        *(question.answer or "" for question in records.questions),
    ]
    quotable = [each for each in records.sources if each.id not in records.barred]
    texts += [await ctx.source_text(each) for each in quotable if each.text_sha256]
    if given.pattern is not None:
        texts.append(words_of_look(read_package(given.pattern.base)))
    return "\n".join(texts)


def _left(passages: Sequence[str], names: Sequence[str], said: str, known: str) -> list[str]:
    here, elsewhere = f" {_plain(said)} ", f" {_plain(known)} "
    found = [
        name
        for name in names
        if " " in name  # "Marketing" or "Admin" is no name of a person
        if (it := f" {_plain(name)} ").strip() and it in here and it not in elsewhere
    ]
    rows, known_rows = set(_rows(_words(said))), set(_rows(_words(known)))
    numbers, known_numbers = _numbers(said), _numbers(known)
    for passage in dict.fromkeys(passages):
        if run := _longest_run(passage, rows, known_rows):
            found.append(run)
        else:
            found += [
                shown
                for digits, shown in _numbers(passage).items()
                if digits in numbers and digits not in known_numbers
            ]
    return list(dict.fromkeys(found))


def _words(text: str) -> list[str]:
    return [word.casefold() for word in _WORD.findall(text)]


def _plain(text: str) -> str:
    return " ".join(_words(text))


def _rows(words: Sequence[str]) -> list[str]:
    """Every few words that stand next to each other, by the place of the first."""
    return [" ".join(words[at : at + _IN_A_ROW]) for at in range(len(words) - _IN_A_ROW + 1)]


def _longest_run(passage: str, here: set[str], elsewhere: set[str]) -> str:
    """The most words of this passage in a row that stand here, and not all of them elsewhere."""
    words = list(_WORD.finditer(passage))
    rows = _rows([word.group().casefold() for word in words])
    best: list[re.Match[str]] = []
    for is_here, group in groupby(range(len(rows)), key=lambda at: rows[at] in here):
        places = list(group)
        run = words[places[0] : places[-1] + _IN_A_ROW]
        is_new = is_here and any(rows[at] not in elsewhere for at in places)
        if is_new and len(run) > len(best) and _is_telling(run):
            best = run
    return passage[best[0].start() : best[-1].end()] if best else ""


def _is_telling(run: Sequence[re.Match[str]]) -> bool:
    long = sum(word.end() - word.start() >= _LONG for word in run)
    return len(run) >= _LONG_ROW or long >= _LONG_WORDS


def _numbers(text: str) -> dict[str, str]:
    """Those that are no coincidence, by their digits. A year or a round number may well be."""
    found = {}
    for match in _NUMBER.finditer(text):
        digits = re.sub(r"\D", "", match.group())
        is_year = len(digits) == 4 and digits[:2] in ("19", "20")
        if len(digits) >= 4 and len(digits.rstrip("0")) >= 3 and not is_year:
            found[digits] = match.group().strip()
    return found
