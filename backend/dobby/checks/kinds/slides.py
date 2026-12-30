"""Slide decks: every slide, as the room will see it."""

import asyncio
import io
import re
from itertools import combinations

from PIL import Image

from dobby.checks.context import CannotCheck, CheckContext
from dobby.checks.deck import Box, BoxKind, Slide, read_deck
from dobby.checks.opening import suffix
from dobby.checks.records import Subject
from dobby.checks.registry import Checker, CheckResult, Stage, Watch, failed, passed
from dobby.checks.words import count, quoted
from dobby.contract import DeliverableKind, Proof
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
    if suffix(ctx.deliverable.filename) not in {".md", ".pptx"}:
        raise CannotCheck(
            "This check reads PowerPoint files, and the deck is another kind of file.",
            resolution="the deck is delivered as an editable PowerPoint file",
        )
    data = await ctx.delivered("pptx")

    async def read() -> list[Slide]:
        return await asyncio.to_thread(read_deck, data)

    return await ctx.round.once(("deck", ctx.deliverable.id), read)


def _result(problems: list[tuple[int, str]], good: str, ctx: CheckContext) -> CheckResult:
    if not problems:
        return passed(good)
    lines = [f"Slide {number}: {problem}" for number, problem in problems]
    pages = [
        Proof(
            label=f"Slide {number}",
            kind="page",
            deliverable_id=ctx.deliverable.id,
            version=ctx.deliverable.current_version,
            page=number,
        )
        for number in sorted({number for number, _ in problems})[:10]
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
        problems = [
            (slide.number, problem)
            for slide in slides
            for problem in [*_off_slide(slide), *_overlaps(slide)]
        ]
        return _result(problems, f"{count(len(slides), 'slide')} looked at, one by one.", ctx)


def _off_slide(slide: Slide) -> list[str]:
    return [
        f"{box.label} runs off the slide."
        for box in slide.boxes
        if box.left < -0.01 or box.top < -0.01 or box.right > 1.01 or box.bottom > 1.01
        if box.kind != BoxKind.PICTURE  # a picture may bleed over the edge on purpose
    ]


def _overlaps(slide: Slide) -> list[str]:
    return [
        f"{one.label} overlaps {other.label}."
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
        problems = [(slide.number, each) for slide in slides for each in _too_small(slide)]
        if problems:  # known from the file, whether or not it can be rendered
            return _result(problems, "", ctx)
        images = await ctx.pages()
        if len(images) < len(slides):
            raise CannotCheck(
                f"Only {len(images)} of {count(len(slides), 'slide')} could be rendered, so the "
                "contrast could not be measured.",
                resolution="every slide has been rendered and looked at",
            )
        given = await self._look(ctx)
        as_given = []
        for slide, image in zip(slides, images, strict=False):
            for box, problem in await asyncio.to_thread(_faint, slide, image):
                is_theirs = given is not None and box.in_layout_colour
                (as_given if is_theirs else problems).append((slide.number, problem))
        if problems or given is None or not as_given:
            return _result(problems, "Text is large enough and stands out on every slide.", ctx)
        number, problem = as_given[0]
        letter = given.item.letter
        return passed(
            f"Text is large enough. On slide {number}, {problem} That is how {letter} has it.",
            text_proof(f"As in {letter}", [f"Slide {n}: {each}" for n, each in as_given]),
        )

    @staticmethod
    async def _look(ctx: CheckContext) -> Given | None:
        """The template that the slides fill, if somebody gave one. Its colours are not ours."""
        file_id = ctx.deliverable.look_file_id
        given = await ctx.bench.looks.given(ctx.records.job.id, file_id) if file_id else None
        fills = given is not None and given.pattern is not None and given.pattern.fills
        return given if fills else None


def _too_small(slide: Slide) -> list[str]:
    problems = []
    for box in slide.boxes:
        note = box.is_small_print or box.top > 0.85 or box.text.lower().startswith("source")
        least = _SMALLEST_NOTE if note else _SMALLEST
        if box.smallest_size is not None and box.smallest_size < least:
            problems.append(f"{box.label} is {box.smallest_size:g} points, too small to read.")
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
        problems = []
        for slide in slides:
            if not slide.boxes:
                problems.append((slide.number, "it is empty."))
            elif slide.words == 0 and any(_fills(box) for box in slide.boxes):
                problems.append(
                    (slide.number, "it is one picture, so nothing on it can be edited.")
                )
            problems += [(slide.number, each) for each in _unlabelled(slide)]
        charts = sum(len(slide.charts) for slide in slides)
        return _result(
            problems,
            f"{count(len(slides), 'slide')} editable, {count(charts, 'chart')} labelled.",
            ctx,
        )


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
        problems = [(slide.number, "it has no notes.") for slide in slides if not slide.notes]
        return _result(problems, f"All {count(len(slides), 'slide')} have notes.", ctx)
