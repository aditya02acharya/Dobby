"""Slide decks: every slide, as the room will see it."""

import asyncio
import io
import re
from collections.abc import Hashable, Sequence
from dataclasses import dataclass
from itertools import combinations

from PIL import Image

from dobby.checks.context import CannotCheck, CheckContext
from dobby.checks.deck import Box, BoxKind, Slide, read_deck
from dobby.checks.given import added, given_data, passed_as_given
from dobby.checks.opening import suffix
from dobby.checks.records import Subject
from dobby.checks.registry import Checker, CheckResult, Stage, Watch, failed, passed
from dobby.checks.words import count, every, quoted
from dobby.contract import DeliverableKind, Proof
from dobby.core.office import DECKS
from dobby.deliverables.exports.shades import light, ratio
from dobby.deliverables.looks.service import Given

from .every_file import text_proof

_SMALLEST = 12.0  # points; below this, people at the back cannot read it
_SMALLEST_NOTE = 9.0  # sources and footers
_OVERLAP = 0.08  # share of the smaller box
_LEAST_CONTRAST = 3.0  # WCAG 2 for large text
_NOTES = re.compile(
    r"\b(?:speaker|presenter|talking)[ -](?:notes?|points?)\b|\bnotes?\b[^.]{0,40}\bslides?\b"
    r"|\bslides?\b[^.]{0,40}\bnotes?\b",
    re.IGNORECASE,
)


async def _deck(ctx: CheckContext) -> list[Slide]:
    ending = suffix(ctx.deliverable.filename)
    if ending not in DECKS | {".md"}:
        raise CannotCheck(
            "This check reads PowerPoint files, and the deck is another kind of file.",
            resolution="the deck is delivered as an editable PowerPoint file",
        )
    data = await ctx.delivered("pptx" if ending == ".md" else ending[1:])

    async def read() -> list[Slide]:
        return await asyncio.to_thread(read_deck, data)

    return await ctx.round.once(("deck", ctx.deliverable.id), read)


async def _given_deck(ctx: CheckContext) -> list[Slide]:
    """Of a changed copy, what it was made from. Empty for a deck that is Dobby's own."""

    async def read() -> list[Slide]:
        data = await given_data(ctx)
        return await asyncio.to_thread(read_deck, data) if data else []

    return await ctx.round.once(("given deck", ctx.deliverable.id), read)


@dataclass(frozen=True)
class _Problem:
    slide: int
    words: str
    key: Hashable  # the same for the same fault, also when the words on the slide changed

    def __str__(self) -> str:
        return f"Slide {self.slide}: {self.words}"


def _result(
    problems: Sequence[_Problem], before: Sequence[Hashable], good: str, ctx: CheckContext
) -> CheckResult:
    """`before`: the keys of what was so in the deck that this is a changed copy of."""
    new, old = added(problems, before, key=lambda each: each.key)
    if not new:
        return passed_as_given(good, [str(each) for each in old])
    lines = [str(each) for each in new]
    pages = [
        Proof(
            label=f"Slide {number}",
            kind="page",
            deliverable_id=ctx.deliverable.id,
            version=ctx.deliverable.current_version,
            page=number,
        )
        for number in sorted({each.slide for each in new})[:10]
    ]
    more = f" {count(len(lines) - 1, 'more problem')} like this." if len(lines) > 1 else ""
    return failed(f"{lines[0]}{more}", text_proof("Slides", lines), *pages)


class SlidesLaidOut(Checker):
    key = "slides_laid_out"
    name = "Nothing overlaps or falls off a slide"
    description = "On every slide, text, pictures and charts are inside it and clear of each other."
    closes_when = "nothing overlaps and everything is inside its slide"
    kinds = frozenset({DeliverableKind.SLIDES})

    async def run(self, ctx: CheckContext) -> CheckResult:
        slides = await _deck(ctx)
        before = [each.key for slide in await _given_deck(ctx) for each in _misplaced(slide)]
        return _result(
            [each for slide in slides for each in _misplaced(slide)],
            before,
            f"{count(len(slides), 'slide')} looked at, one by one.",
            ctx,
        )


def _misplaced(slide: Slide) -> list[_Problem]:
    return [*_off_slide(slide), *_overlaps(slide)]


def _stands(box: Box) -> Hashable:
    return box.name, *(round(side, 3) for side in (box.left, box.top, box.right, box.bottom))


def _off_slide(slide: Slide) -> list[_Problem]:
    return [
        _Problem(slide.number, f"{box.label} runs off the slide.", ("off", _stands(box)))
        for box in slide.boxes
        if box.left < -0.01 or box.top < -0.01 or box.right > 1.01 or box.bottom > 1.01
        if box.kind != BoxKind.PICTURE  # a picture may bleed over the edge on purpose
    ]


def _overlaps(slide: Slide) -> list[_Problem]:
    return [
        _Problem(
            slide.number, f"{one.label} overlaps {other.label}.", (_stands(one), _stands(other))
        )
        for one, other in combinations(slide.boxes, 2)
        if BoxKind.TEXT in {one.kind, other.kind} and _collide(one, other)
    ]


def _collide(one: Box, other: Box) -> bool:
    smaller, larger = sorted((one, other), key=lambda box: box.area)
    if smaller.area == 0:
        return False
    share = smaller.shared_area(larger) / smaller.area
    inside = share > 0.95 and larger.kind == BoxKind.PICTURE  # words set on a picture
    return share > _OVERLAP and not inside


class SlidesLegible(Checker):
    key = "slides_legible"
    name = "Slides are legible"
    description = "Text is large enough for a room and stands out from what is behind it."
    closes_when = f"text is at least {_SMALLEST:.0f} points and stands out from its background"
    stage = Stage.SANDBOX
    kinds = frozenset({DeliverableKind.SLIDES})
    watches = frozenset({Watch.FILE, Watch.PROMISES})

    async def run(self, ctx: CheckContext) -> CheckResult:
        slides = await _deck(ctx)
        given_slides = await _given_deck(ctx)
        good = "Text is large enough and stands out on every slide."
        small = [each for slide in slides for each in _too_small(slide)]
        were_small = [each.key for slide in given_slides for each in _too_small(slide)]
        if added(small, were_small, key=lambda each: each.key)[0]:
            return _result(small, were_small, "", ctx)  # known without drawing the pages
        images = await ctx.pages()
        if len(images) < len(slides):
            raise CannotCheck(
                f"Only {len(images)} of {count(len(slides), 'slide')} could be rendered, so the "
                "contrast could not be measured.",
                resolution="every slide has been rendered and looked at",
            )
        given = await self._look(ctx)
        faint, as_given = [], []
        for slide, image in zip(slides, images, strict=False):
            for box, words in await asyncio.to_thread(_faint, slide, image):
                is_theirs = given is not None and box.in_layout_colour
                problem = _Problem(slide.number, words, _colouring(slide, box))
                (as_given if is_theirs else faint).append(problem)
        if faint or given is None or not as_given:
            were_so = [_colouring(slide, box) for slide in given_slides for box in slide.boxes]
            return _result([*small, *faint], [*were_small, *were_so], good, ctx)
        first = as_given[0]
        letter = given.item.letter
        return passed(
            f"Text is large enough. On slide {first.slide}, {first.words} That is how {letter} has "
            "it.",
            text_proof(f"As in {letter}", [str(each) for each in as_given]),
        )

    @staticmethod
    async def _look(ctx: CheckContext) -> Given | None:
        """The template that the slides fill, if somebody gave one. Its colours are not ours."""
        file_id = ctx.deliverable.look_file_id
        given = await ctx.bench.looks.given(ctx.records.job.id, file_id) if file_id else None
        fills = given is not None and given.pattern is not None and given.pattern.fills
        return given if fills else None


def _colouring(slide: Slide, box: Box) -> Hashable:
    """What decides whether its words stand out, apart from the master of the deck."""
    return slide.ground, box.name, box.inks


def _too_small(slide: Slide) -> list[_Problem]:
    problems = []
    for box in slide.boxes:
        note = box.is_small_print or box.top > 0.85 or box.text.lower().startswith("source")
        least = _SMALLEST_NOTE if note else _SMALLEST
        if box.smallest_size is not None and box.smallest_size < least:
            words = f"{box.label} is {box.smallest_size:g} points, too small to read."
            problems.append(_Problem(slide.number, words, ("small", box.name, box.smallest_size)))
    return problems


def _faint(slide: Slide, png: bytes) -> list[tuple[Box, str]]:
    with Image.open(io.BytesIO(png)) as image:
        page = image.convert("RGB")
        return [
            (
                box,
                f"{box.label} hardly stands out from its background "
                f"(contrast {contrast:.1f} to 1).",
            )
            for box in slide.boxes
            if box.kind == BoxKind.TEXT and (contrast := _contrast(page, box)) < _LEAST_CONTRAST
        ]


def _contrast(page: Image.Image, box: Box) -> float:
    """Between the commonest colour in the box and the one furthest from it that has any weight."""
    width, height = page.size
    area = (
        int(max(box.left, 0) * width),
        int(max(box.top, 0) * height),
        max(int(min(box.right, 1) * width), int(max(box.left, 0) * width) + 1),
        max(int(min(box.bottom, 1) * height), int(max(box.top, 0) * height) + 1),
    )
    crop = page.crop(area)
    colours = crop.getcolors(crop.width * crop.height) or []
    ground = _light(max(colours)[1])
    enough = crop.width * crop.height * 0.0005
    kept, strongest = 0, 1.0
    for number, colour in sorted(colours, key=lambda each: -ratio(_light(each[1]), ground)):
        strongest = ratio(_light(colour), ground)
        kept += number
        if kept >= enough:
            break
    return strongest


def _light(colour: object) -> float:
    if not isinstance(colour, tuple):
        raise TypeError("An RGB colour was expected.")
    return light((colour[0], colour[1], colour[2]))


class SlidesComplete(Checker):
    key = "slides_complete"
    name = "No slide is empty or a picture of text"
    description = "Every slide has content that can be edited, and charts name what they show."
    closes_when = "every slide has editable content and every chart is labelled"
    kinds = frozenset({DeliverableKind.SLIDES})

    async def run(self, ctx: CheckContext) -> CheckResult:
        slides = await _deck(ctx)
        charts = sum(len(slide.charts) for slide in slides)
        return _result(
            [each for slide in slides for each in _incomplete(slide)],
            [each.key for slide in await _given_deck(ctx) for each in _incomplete(slide)],
            f"{count(len(slides), 'slide')} editable, {count(charts, 'chart')} labelled.",
            ctx,
        )


def _incomplete(slide: Slide) -> list[_Problem]:
    problems = []
    if not slide.boxes:
        problems.append("it is empty.")
    elif slide.words == 0 and any(_fills(box) for box in slide.boxes):
        problems.append("it is one picture, so nothing on it can be edited.")
    return [_Problem(slide.number, each, each) for each in [*problems, *_unlabelled(slide)]]


def _fills(box: Box) -> bool:
    return box.kind == BoxKind.PICTURE and box.area > 0.8


def _unlabelled(slide: Slide) -> list[str]:
    problems = []
    for chart in slide.charts:
        name = f"the chart {quoted(chart.title)}" if chart.title else "a chart"
        if not chart.title and not any(box.is_title for box in slide.boxes):
            problems.append("a chart has no title.")
        if not chart.categories or not all(each.strip() for each in chart.categories):
            problems.append(f"{name} has categories without a name.")
        if not all(each.strip() for each in chart.series):
            problems.append(f"{name} has a series without a name.")
        if len(chart.series) > 1 and not chart.has_legend:
            problems.append(f"{name} has {len(chart.series)} series and no legend.")
    return problems


class SlideNotesPresent(Checker):
    key = "slide_notes"
    name = "Every slide has notes"
    description = "You asked for speaker notes, and each slide has them."
    closes_when = "every slide has speaker notes"
    kinds = frozenset({DeliverableKind.SLIDES})
    watches = frozenset({Watch.FILE})

    def applies(self, subject: Subject) -> bool:
        records = subject.records
        asked = [
            records.job.request,
            *(clause.text for clause in records.active_clauses),
            *(said.text for said in records.instructions),
        ]
        return super().applies(subject) and any(_NOTES.search(each) for each in asked)

    async def run(self, ctx: CheckContext) -> CheckResult:
        slides = await _deck(ctx)
        problems = [
            _Problem(slide.number, "it has no notes.", "") for slide in slides if not slide.notes
        ]
        have = every(len(slides), "slide", one="has", many="have")
        return _result(problems, [], f"{have} notes.", ctx)
