"""Whether a result has the look that somebody gave, and nothing else from that file."""

import asyncio
import io
import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, replace
from itertools import groupby
from typing import Any

from dobby.checks.context import CheckContext
from dobby.checks.opening import suffix
from dobby.checks.records import Subject
from dobby.checks.registry import Checker, CheckResult, Watch, could_not_run, failed, passed
from dobby.checks.words import count, quoted
from dobby.contract import DeliverableKind, Look, MaterialUse
from dobby.core.office import DECKS, WORD_FILES
from dobby.deliverables.exports.look import CODE_FONT
from dobby.deliverables.exports.packages import Package, read_package, read_xml
from dobby.deliverables.exports.shades import parts_of
from dobby.deliverables.looks.names import full
from dobby.deliverables.looks.service import Given
from dobby.deliverables.looks.slides import read_slides
from dobby.deliverables.looks.word import read_word
from dobby.deliverables.looks.words import words_apart_from_look, words_of_look
from dobby.evidence.marks import without_markers
from dobby.sources.extraction.slides import open_slides

from .every_file import text_proof

_LOOSE_WORDS = 25  # in boxes of their own, on a slide whose layout has places for them
_SMALL_PRINT = 12.0  # points: sources and captions stand where there is room
_NEAR = 24  # between two colours that look the same, of the 441 between black and white
_IN_A_ROW = 5  # words that nobody writes twice by chance
_LONG_ROW, _LONG_WORDS, _LONG = 8, 2, 5  # of short words, as in "at the end of the", more
_NUMBER = re.compile(r"\d{1,3}(?:[.,’' \u00a0\u202f]\d{3})+(?:[.,]\d+)?(?!\d)|\d+(?:[.,]\d+)*")
# Chinese and Japanese have no spaces, so there each character counts as a word.
_WORD = re.compile(r"[\u3040-\u30ff\u3400-\u9fff]|[^\W\u3040-\u30ff\u3400-\u9fff]+(?:['’]\w+)?")


def _look_applies(subject: Subject, *, quotable: bool = True) -> bool:
    """Its file may have been replaced by another one. `Looks` knows by which."""
    promised = subject.deliverable.look_file_id if subject.deliverable else None
    if promised is None:
        return False
    own = [each for each in subject.records.material if each.file.id == promised]
    return any(
        item.use == MaterialUse.LOOK and (quotable or not item.row.quotable)
        for item in own or subject.records.material
    )


async def _given(ctx: CheckContext) -> Given | None:
    file_id = ctx.deliverable.look_file_id
    assert file_id is not None  # noqa: S101 (`applies` has seen to it)
    return await ctx.bench.looks.given(ctx.records.job.id, file_id)


def _format(ctx: CheckContext) -> str:
    """As what the recipient gets it: "pptx", "docm", or empty for what has no look."""
    ending = suffix(ctx.deliverable.filename)
    if ending == ".md":
        return "pptx" if ctx.deliverable.kind == DeliverableKind.SLIDES else "docx"
    return ending[1:] if ending in DECKS | WORD_FILES else ""


class LookFollowed(Checker):
    key = "look_followed"
    name = "It has the look you gave"
    description = (
        "The result has the masters or styles, colours, typefaces and logo of the file you gave, "
        "and its words stand where that file has places for them."
    )
    closes_when = "the result is built on the file whose look it should have"
    watches = frozenset({Watch.FILE, Watch.PROMISES, Watch.USES, Watch.SUPPLIED})
    since = 2

    def applies(self, subject: Subject) -> bool:
        return _look_applies(subject)

    async def run(self, ctx: CheckContext) -> CheckResult:
        given = await _given(ctx)
        if given is None:
            return passed("The file that it should look like is no longer there for its look.")
        letter = given.item.letter
        if given.pattern is None:
            return could_not_run(
                f"{given.problem} The result has Dobby's own look.",
                plain=f"The look of {given.item.name} could not be used, so it has Dobby's own.",
                to_do="Add the file again as PowerPoint or Word, or accept Dobby's look.",
                resolution=f"{letter} is handed over again as a PowerPoint or Word file that "
                "opens, or it is no longer there for its look",
            )
        made, look = _format(ctx), given.pattern.look
        if not made:
            words = f"Nobody checked whether this has the look of {letter}."
            result = passed(
                f"Whoever wrote this had the colours and typefaces of {letter}. Only slides and "
                "documents can be compared with it."
            )
            return replace(result, not_tried=(words,))
        if (f".{made}" in WORD_FILES) != given.pattern.is_word:
            return failed(
                f"{letter} is a {'Word document' if given.pattern.is_word else 'presentation'}, "
                "and the result is not, so it was not built on it.",
                plain=f"It does not have the look of {given.item.name}, which is another kind of "
                "file.",
            )
        data = await ctx.delivered(made)
        problems = await asyncio.to_thread(_differences, look, given.pattern.base, data)
        if problems:
            more = f" {count(len(problems) - 1, 'more difference')}." if len(problems) > 1 else ""
            return failed(
                f"{problems[0]}{more}",
                text_proof(f"Unlike {letter}", problems),
                plain=f"It does not look quite like {given.item.name}: {_lowered(problems[0])}",
            )
        return replace(passed(_agreement(look, letter)), shows=f"It has the look of {letter}.")


def _lowered(sentence: str) -> str:
    return sentence[0].lower() + sentence[1:]


def _agreement(look: Look, letter: str) -> str:
    if look.kind == "word":
        return f"It has the styles, header and footer of {letter}."
    if look.way == "borrow":
        return f"It has the colours and typefaces of {letter}, on slides that Dobby laid out."
    return (
        f"It has the slide master, colours and typefaces of {letter}, and every title and text "
        "stands in the place that the layout has for it."
    )


def _differences(look: Look, base: bytes, data: bytes) -> list[str]:
    """In words, the most telling first."""
    result = read_package(data)
    made, emptied = (read_word if look.kind == "word" else read_slides)(result)
    kept, wanted = read_package(emptied), read_package(base)
    problems = list(_unlike(look, made))
    if look.way == "fill":
        if not _pictures(wanted) <= _pictures(kept):
            problems.append("A logo or picture of the look is missing.")
        # In the result itself: what it says without a letterhead is left out of `kept`.
        if look.kind == "word" and not _says_all(words_of_look(wanted), words_of_look(result)):
            problems.append("The header or footer does not say what it says there.")
    if look.kind == "slides":
        problems += _on_slides(look, wanted, data)
    return problems


def _says_all(wanted: str, there: str) -> bool:
    return set(wanted.splitlines()) <= set(there.splitlines())


def _unlike(look: Look, made: Look) -> Iterator[str]:
    colours = {each.value for each in made.colours}
    absent = [each.value for each in look.colours if each.value not in colours]
    if absent and (look.way == "fill" or len(absent) > len(look.colours) / 2):
        yield f"It does not have the colour {absent[0]}."
    for wanted, there, what in (
        (look.heading, made.heading, "titles are"),
        (look.body, made.body, "text is"),
    ):
        if wanted.face != there.face:
            yield f"Its {what} in {there.face} and not in {wanted.face}."
    if look.kind == "slides" and abs(look.ratio - made.ratio) > 0.02:
        yield "Its slides have another shape."
    if look.way == "fill" and look.kind == "slides":
        names = {each.name for each in made.layouts}
        if gone := [each.name for each in look.layouts if each.name not in names]:
            yield f"It does not have the layout {quoted(gone[0])}."


def _pictures(files: Package) -> set[bytes]:
    return {content for path, content in files.items() if "/media/" in path}


def _on_slides(look: Look, base: Package, data: bytes) -> Iterator[str]:
    known = _Known.of(look, base)
    for number, slide in enumerate(open_slides(io.BytesIO(data)).presentation.slides, start=1):
        places = [each for each in slide.placeholders if each.has_text_frame]
        filled = [each for each in places if each.text_frame.text.strip()]
        loose = sum(_loose_words(shape) for shape in slide.shapes)
        if loose > _LOOSE_WORDS and len(filled) < min(2, len(slide.slide_layout.placeholders)):
            yield f"Slide {number} has its text in boxes of its own, not where the layout has it."
        roots = [slide._element]  # noqa: SLF001
        roots += [each.chart._chartSpace for each in slide.shapes if each.has_chart]  # noqa: SLF001
        for root in roots:
            for colour in known.foreign_colours(root):
                yield f"Slide {number} has the colour #{colour}, which the look does not have."
            for face in known.foreign_faces(root):
                yield f"Slide {number} is partly in {face}, which the look does not have."


def _loose_words(shape: Any) -> int:
    if shape.is_placeholder or not shape.has_text_frame:
        return 0
    return sum(
        len(run.text.split())
        for paragraph in shape.text_frame.paragraphs
        for run in paragraph.runs
        if run.font.size is None or run.font.size.pt > _SMALL_PRINT
    )


@dataclass(frozen=True)
class _Known:
    colours: Sequence[str]
    faces: frozenset[str]

    @classmethod
    def of(cls, look: Look, base: Package) -> _Known:
        """Also what its masters and layouts name themselves: many files leave the theme as the
        program made it."""
        colours = [each.value.removeprefix("#") for each in look.colours]
        colours += [each.background[1:] for each in look.layouts if each.background]
        faces = {look.heading.face, look.body.face, CODE_FONT}
        for path, content in base.items():
            if path.endswith(".xml") and path.startswith("ppt/"):
                root = read_xml(content)
                colours += sorted(_colours_in(root))
                faces |= _faces_in(root)
        return cls(list(dict.fromkeys([*colours, "000000", "FFFFFF"])), frozenset(faces))

    def foreign_colours(self, root: Any) -> list[str]:
        return sorted(each for each in _colours_in(root) if not self._has(each))

    def foreign_faces(self, root: Any) -> list[str]:
        return sorted(_faces_in(root) - self.faces)

    def _has(self, colour: str) -> bool:
        """Also a lighter or darker one: anything between two colours of the look of which one is
        its text or its background."""
        plain = [*self.colours[:4], "000000", "FFFFFF"]
        return any(_is_between(colour, one, other) for one in self.colours for other in plain)


def _colours_in(root: Any) -> set[str]:
    used = {node.get("val", "").upper() for node in root.iter(full("a:srgbClr"))}
    return {each for each in used if len(each) == 6}


def _faces_in(root: Any) -> set[str]:
    """Those named outright. "+mn-lt" is whatever the theme has."""
    used = {node.get("typeface", "") for node in root.iter(full("a:latin"))}
    return {each for each in used if each and not each.startswith("+")}


def _is_between(colour: str, one: str, other: str) -> bool:
    point, start, end = (parts_of(each) for each in (colour, one, other))
    way = [b - a for a, b in zip(start, end, strict=True)]
    length = sum(each**2 for each in way)
    along = sum((p - a) * w for p, a, w in zip(point, start, way, strict=True))
    share = min(1.0, max(0.0, along / length)) if length else 0.0
    nearest = [a + share * w for a, w in zip(start, way, strict=True)]
    return sum((p - n) ** 2 for p, n in zip(point, nearest, strict=True)) ** 0.5 <= _NEAR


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
        return _look_applies(subject, quotable=False)

    async def run(self, ctx: CheckContext) -> CheckResult:
        given = await _given(ctx)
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
        made = _format(ctx)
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
