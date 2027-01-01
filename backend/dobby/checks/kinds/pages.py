"""Web pages and sheets as the person gets them: that they work, that they come out of a printer,
and that whoever uses them does the right thing."""

import asyncio
import io
import re
from collections.abc import Iterable, Sequence
from dataclasses import replace
from functools import cache
from importlib.resources import files

from PIL import Image

from dobby.checks.asking import ask
from dobby.checks.context import CannotCheck, CheckContext, Reviewer
from dobby.checks.headings import HEADLINE
from dobby.checks.material import described, later_words, other_files
from dobby.checks.opening import suffix
from dobby.checks.pointing import Shown
from dobby.checks.records import JobRecords, Subject
from dobby.checks.registry import CheckResult, Stage, Watch, could_not_run, failed, passed
from dobby.checks.reviewing import signed
from dobby.checks.seeing import Picture, named, not_seen, view_of
from dobby.checks.visits import finished_page, look_at
from dobby.checks.vouching import without_vouching
from dobby.checks.words import quoted
from dobby.contract import CheckMethod, MaterialUse, Proof, Used
from dobby.deliverables.page_look import NotLookedAt, PageLook, Sheets
from dobby.deliverables.page_sources import unknown_sources
from dobby.deliverables.page_states import states_of
from dobby.gateway.errors import ImagesUnsupported
from dobby.prompts.registry import RenderedPrompt
from dobby.prompts.schemas import RESULT_QUESTIONS, ResultAnswer, ResultReview
from dobby.store.tables import SettingsRow
from dobby.tools.finishing import no_such_source

from .every_file import text_proof
from .interactive import PAGES, PageChecker, about_page

MEND_FIRST = "Worth putting right"  # the label of what goes back to the agent once
_RULES = 3

# --- It works -----------------------------------------------------------------------------------


class FinishedPage(PageChecker):
    since = _RULES

    def applies(self, subject: Subject) -> bool:
        given = subject.deliverable
        return super().applies(subject) and bool(given) and suffix(given.filename) in PAGES


async def _look(ctx: CheckContext) -> PageLook:
    try:
        return await look_at(ctx)
    except NotLookedAt as error:
        raise CannotCheck(
            error.message,
            plain=f"Dobby could not try “{ctx.deliverable.title}”.",
            to_do="Open it, try it, and accept it if it works.",
        ) from error


class PageAsItStands(FinishedPage):
    key = "page_as_it_stands"
    name = "It works as it was handed over"
    description = (
        "A program opened the finished file on a wide screen and a phone, tried the values of its "
        "fields, left it open, and looked up its source numbers."
    )
    closes_when = "nothing goes wrong when it is opened and its values are tried"
    stage = Stage.SANDBOX
    watches = frozenset({Watch.FILE, Watch.CLAIMS})

    async def run(self, ctx: CheckContext) -> CheckResult:
        look = await _look(ctx)
        claims = {each.number for each in ctx.records.claims}
        unknown = unknown_sources(await finished_page(ctx), claims)
        if found := [*look.mend, *map(no_such_source, unknown)]:
            broken = failed(found[0], text_proof("What has to be mended", found))
            return replace(broken, about=about_page(ctx))
        remarks = [text_proof("For whoever judges it", [*look.look_at])] if look.look_at else []
        return passed("It was opened and tried, and nothing has to be mended.", *remarks)


# --- It comes out of a printer ------------------------------------------------------------------

_A4, _LETTER = (210, 297), (216, 279)  # millimetres
_NAMES = {_A4: "A4", _LETTER: "US Letter"}
_SLACK = 2  # millimetres that a printer does not mind
# Where printers hold Letter, as the Unicode Consortium lists it.
_LETTER_COUNTRIES = frozenset(
    {"BZ", "CA", "CL", "CO", "CR", "GT", "MX", "NI", "PA", "PH", "PR", "SV", "US", "VE"}
)
_NAMES_PAPER = re.compile(
    r"\bA[2-6]\b|\btabloid\b|\b(?:US|legal|letter)[ -]?(?:letter|size|paper|format|sheet)",
    re.IGNORECASE,
)
_INK = 8  # of 255: the least difference that anybody sees on a sheet


class FitsThePaper(FinishedPage):
    key = "fits_the_paper"
    name = "It comes out of a printer as it should"
    description = "It was printed: no sheet is empty, and it fits the paper of the country."
    closes_when = "every printed sheet has something on it and has the size of the paper at hand"
    stage = Stage.SANDBOX
    watches = frozenset({Watch.FILE, Watch.BRIEF})

    async def run(self, ctx: CheckContext) -> CheckResult:
        look = await _look(ctx)
        if look.sheets is None:
            is_wanted = ctx.deliverable.used == Used.PAPER
            untried = ("Nobody has printed it.",) if is_wanted else ()
            return replace(passed("It is not laid out as a sheet of paper."), not_tried=untried)
        empty = await asyncio.to_thread(_empty_sheets, look.printed)
        if empty:
            numbers = " and ".join(map(str, empty))
            return failed(
                f"Printed, it has {_sides(look.sheets)}, and sheet {numbers} is empty.",
                resolution="no printed sheet is empty",
                plain="An empty sheet comes out when it is printed.",
            )
        size, usual = _paper(look.sheets), await _usual_paper(ctx)
        if size and usual and size != usual:
            return failed(
                f"Its sheets are {_NAMES[size]}, and printers there hold {_NAMES[usual]}.",
                resolution=f"its sheets are {_NAMES[usual]}, or they have said that they have "
                "other paper",
                plain=f"It is made for {_NAMES[size]} paper.",
                to_do=f"Tell Dobby to make it {_NAMES[usual]}, or accept it if you have that "
                "paper.",
            )
        return passed(f"Printed, it has {_sides(look.sheets)}, and none is empty.")


def _sides(sheets: Sheets) -> str:
    many = "s" * (sheets.count != 1)
    return f"{sheets.count} sheet{many} of {sheets.wide} by {sheets.high} mm"


def _empty_sheets(printed: Iterable[bytes]) -> list[int]:
    return [number for number, sheet in enumerate(printed, start=1) if _is_empty(sheet)]


def _is_empty(sheet: bytes) -> bool:
    with Image.open(io.BytesIO(sheet), formats=["PNG"]) as opened:
        shades = opened.convert("L").tobytes()
    return max(shades) - min(shades) < _INK


def _paper(sheets: Sheets) -> tuple[int, int] | None:
    """None for a label, a poster, and whatever else is no ordinary sheet."""
    short, long = sorted((sheets.wide, sheets.high))
    return next(
        (each for each in _NAMES if max(abs(short - each[0]), abs(long - each[1])) <= _SLACK), None
    )


async def _usual_paper(ctx: CheckContext) -> tuple[int, int] | None:
    """Of the country they are in. None when nobody knows, or when they said which paper."""
    records = ctx.records
    if _NAMES_PAPER.search(f"{records.job.request}\n{later_words(records)}"):
        return None
    async with ctx.bench.database.session() as session:
        settings = await session.get(SettingsRow, 1)
    countries = _countries_of(settings.data.get("timezone", "UTC") if settings else "UTC")
    if not countries:
        return None
    return _LETTER if countries <= _LETTER_COUNTRIES else _A4


@cache
def _countries_of(zone: str) -> frozenset[str]:
    """As the time zone database has them. Empty for one of no place, such as UTC."""
    table = files("tzdata").joinpath("zoneinfo", "zone.tab").read_text("utf-8")
    rows = [line.split("\t") for line in table.splitlines() if not line.startswith("#")]
    return frozenset(row[0] for row in rows if row[2] == zone)


# --- Whoever uses it does the right thing -------------------------------------------------------

_MATERIAL = 60_000  # characters of what the person gave and of what was found
_CODE = 60_000  # characters; a page of the shelf has a few thousand of its own
_UNANSWERED = "An independent reviewer was asked, and left questions about it unanswered."
_NOT_THERE = "An independent reviewer objected, and quoted words that are not in the material."


class ResultReviewed(FinishedPage):
    """Answers a list of questions. What weighs the most decides, and code compares the weights."""

    key = "result_reviewed"
    name = "Whoever uses it does the right thing"
    description = (
        "Another model held it against the request and its material, limit by limit, and looked at "
        "how it opens, changes and prints."
    )
    closes_when = "nobody who uses it as meant would be led to do something wrong"
    method = CheckMethod.REVIEW
    stage = Stage.REVIEW
    is_second_opinion = True
    watches = frozenset({Watch.FILE, Watch.BRIEF, Watch.HEADLINE, Watch.USES})

    async def run(self, ctx: CheckContext) -> CheckResult:
        if ctx.reviewer.same_model:
            if not ctx.reviewer.second:
                return _nobody(ctx, "Only the model that made it could be asked.")
            ctx = replace(ctx, reviewer=Reviewer(ctx.reviewer.second, same_model=False))
        material = await _material(ctx)
        page = (await finished_page(ctx)).decode("utf-8", "replace")
        view = await view_of(ctx, [ctx.deliverable], look=True)
        others = await other_files(ctx, ctx.deliverable)
        words = without_vouching(await ctx.text())
        asked = f"{ctx.records.job.request}\n{later_words(ctx.records)}".strip()

        def prompt(pictures: Sequence[Picture]) -> RenderedPrompt:
            return ctx.bench.prompts.render(
                "result_review",
                model=ctx.reviewer.model,
                request=asked,
                material=material,
                deliverable=described(ctx.deliverable),
                message=_message(ctx.records, ctx.deliverable.beside),
                content=words,
                states=without_vouching(states_of(page)),
                code=named(_cut(view.text, _CODE), pictures),
                others=others,
            )

        shown = Shown(f"{asked}\n{material}")

        def unfound(said: ResultReview) -> list[str]:
            return [
                *_unanswered(said),
                *(each.material for each in said.faults if not _is_backed(each, shown)),
            ]

        try:
            prompted = prompt(view.pictures)
            said = await ask(ctx, prompted, ResultReview, view.pictures, unfound)
            unseen = not_seen(view)
        except ImagesUnsupported:
            said = await ask(ctx, prompt(()), ResultReview, (), unfound)
            unseen = (f"The model that judged “{ctx.deliverable.title}” cannot look at pictures.",)
        if said.own:
            return _nobody(ctx, "The model that made it answered in place of another one.")
        result = _weighed(said.said, shown)
        return signed(ctx, replace(result, not_tried=unseen), by=said.model)


def _nobody(ctx: CheckContext, why: str) -> CheckResult:
    """The work may still be right, so this keeps no job from being complete."""
    title = ctx.deliverable.title
    return replace(
        could_not_run(why, plain=f"No second model has judged “{title}”."),
        own_fault=True,
    )


def _unanswered(said: ResultReview) -> list[str]:
    missing = set(RESULT_QUESTIONS) - {each.question for each in said.answers}
    return [
        *(f"(question {n} was not answered)" for n in sorted(missing)),
        *(f"(no weight for: {each.why or each.where})" for each in said.unweighed),
    ]


def _is_backed(fault: ResultAnswer, shown: Shown) -> bool:
    return not fault.material.strip() or shown.has(fault.material)


def _weighed(said: ResultReview, shown: Shown) -> CheckResult:
    stops = [each for each in said.faults if each.weight == "stop"]
    backed = [each for each in stops if _is_backed(each, shown)]
    mends = [each for each in said.faults if each.weight == "mend" and _is_backed(each, shown)]
    if backed:
        more = f" And {len(backed) - 1} more." if len(backed) > 1 else ""
        return failed(
            f"{backed[0].where}: {backed[0].why}{more}",
            *map(_proof, [*backed, *mends]),
            resolution="the objections of the reviewer are dealt with",
            plain=backed[0].why,
        )
    if stops:
        return replace(could_not_run(_NOT_THERE, *map(_proof, stops)), own_fault=True)
    if _unanswered(said):  # three times, and silence is no praise
        return replace(could_not_run(_UNANSWERED), own_fault=True)
    if mends:
        listed = "\n".join(f"{each.where}: {_told(each)}" for each in mends)
        return passed(
            "It can be used as it is. The reviewer found something small that is worth putting "
            "right.",
            Proof(label=MEND_FIRST, kind="text", content=listed),
        )
    notes = [_proof(each) for each in said.faults]
    return passed("The reviewer found nothing that would lead its user wrong.", *notes)


def _proof(fault: ResultAnswer) -> Proof:
    return Proof(label=quoted(fault.where, most=80), kind="text", content=_told(fault))


def _told(fault: ResultAnswer) -> str:
    return f"{fault.why} The material says: “{fault.material}”" if fault.material else fault.why


def _message(records: JobRecords, beside: str) -> str:
    said = [f"{HEADLINE}\n{records.headline}" if records.headline else "", beside]
    return without_vouching("\n\n".join(filter(None, said)))


async def _material(ctx: CheckContext) -> str:
    """What the person gave for its facts, and the passages that the work names."""
    records = ctx.records
    given = [
        item for item in records.material if item.use != MaterialUse.LOOK and item.file.text_sha256
    ]
    quotes = [
        f"=== {source.title} ===\n{each.quote}"
        for each in records.evidence_of(records.claims)
        if (source := records.source(each.source_id)) and source.title
    ]
    parts = [
        f"=== {item.name} ===\n{await ctx.bench.blobs.get_text(str(item.file.text_sha256))}"
        for item in given
    ]
    share = _MATERIAL // max(1, len(parts) + bool(quotes))
    found = [_cut(each, share) for each in parts]
    found.append(_cut("\n\n".join(dict.fromkeys(quotes)), share))
    return without_vouching("\n\n".join(filter(None, found)))


def _cut(text: str, most: int) -> str:
    return text if len(text) <= most else f"{text[:most]}\n(cut here)"
