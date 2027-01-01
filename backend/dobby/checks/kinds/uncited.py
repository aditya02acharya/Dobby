"""Facts in a text that have no source."""

import asyncio
import re
from base64 import b64encode
from collections.abc import Sequence
from dataclasses import replace

from sqlalchemy import select

from dobby.checks.context import CheckContext
from dobby.checks.opening import suffix
from dobby.checks.records import Subject
from dobby.checks.registry import Checker, CheckResult, Stage, Watch, passed
from dobby.checks.reviewing import Ask, judge_requirement
from dobby.checks.seeing import MOST_PICTURES, Picture
from dobby.checks.vouching import without_vouching
from dobby.contract import CheckMethod, ClaimKind, DeliverableKind
from dobby.deliverables.exports.packages import read_package
from dobby.deliverables.formats import PICTURES
from dobby.deliverables.looks.words import words_of_look
from dobby.evidence.figures import Figure, figures, spelled_figures
from dobby.evidence.marks import statements, uncited, without_markers
from dobby.gateway.errors import ImagesUnsupported
from dobby.sources.said import said_by_people
from dobby.store.tables import ToolCallRow

from .arithmetic import figures_worked_out
from .citations import FACTUAL
from .documents import headings
from .every_file import text_proof
from .stating import stems
from .support import quote

_OUTLINE_NUMBER = re.compile(r"^\d+(?:\.\d+)*[.):]?\s+")


class FactsAreCited(Checker):
    key = "facts_are_cited"
    name = "Facts have a source"
    description = (
        "Statements of fact have a citation beside them, apart from what you said yourself, "
        "worked calculations and proposals."
    )
    closes_when = "each of those statements is cited, narrowed or taken out"
    method = CheckMethod.REVIEW
    stage = Stage.REVIEW
    kinds = FACTUAL
    watches = frozenset({Watch.FILE, Watch.CLAIMS})

    def applies(self, subject: Subject) -> bool:
        """Not to a picture: it has no sentences, and no place for a marker beside them. Nor to a
        page: it names its sources in its elements (`data-c`), which its words leave out."""
        file = subject.deliverable
        is_picture = file is not None and suffix(file.filename) in PICTURES
        return super().applies(subject) and not (is_picture or subject.is_page)

    async def run(self, ctx: CheckContext) -> CheckResult:
        text = without_vouching(await ctx.text())
        if DeliverableKind.SPREADSHEET in ctx.subject.kinds:
            files = [item.name for item in ctx.records.material]
            text = _notes_in_cells(text, files)
        open_claims = {c.number for c in await ctx.claims() if c.kind == ClaimKind.UNKNOWN}
        marked = statements(text)
        cited = [each for each in marked if each.claim_number not in open_claims]
        backed = {each.sentence for each in cited}
        # A marker that only says that something is not known gives the sentence no source.
        admitted = [each.sentence for each in marked if each.sentence not in backed]
        given = await _said_by_look(ctx)
        known = _said(ctx) + [(stems(each.sentence), figures(each.words)) for each in cited]
        worked_out = figures_worked_out(without_markers(text))
        candidates = [
            sentence
            for sentence in dict.fromkeys([*_unmarked(text), *admitted])
            if not _explained(sentence, known, worked_out)
            and " ".join(sentence.split()) not in given
        ]
        if not candidates:
            return passed("Every figure, date and name is cited, yours, or worked out in the text.")
        material = "\n".join(f"- {each}" for each in candidates)
        clause = (
            "Every listed sentence can stand without a source, because it states no outside "
            "fact. An outside fact is something "
            "about the world that a reader would want a source for. These are not outside facts: "
            "what the person said in their request, a proposal, plan or instruction, a "
            "calculation that is shown, a definition, what was done in this job, that something "
            "is not known or could not be found, or something everybody knows."
        )
        how_checked = (
            "Quote the first sentence that states an outside fact. If there is none, quote the "
            "one that comes closest to stating one.\n"
            "The person's request, to see what they said themselves: "
            f"{ctx.records.job.request[:2000]}"
        )

        def ask(clause: str) -> Ask:
            return lambda part: ctx.bench.prompts.render(
                "clause_review",
                model=ctx.reviewer.model,
                clause=clause,
                how_checked=how_checked,
                deliverable="sentences without a citation, taken out of the deliverable by code",
                content=part,
                facts="",
            )

        if pictures := await _looked_at(ctx):
            clause += (
                " Nor is what a picture or a scan of the person shows, which has no words that "
                "can be quoted."
            )
            attached = (
                " Such pictures are attached. A sentence that gives something else than they "
                "show, such as another figure, cannot stand."
            )
            try:
                result = await judge_requirement(
                    ctx, material, ask(clause + attached), pictures=pictures
                )
            except ImagesUnsupported:
                pictures = []
        if not pictures:
            result = await judge_requirement(ctx, material, ask(clause))
        listing = text_proof("Sentences without a citation", candidates)
        return replace(
            result,
            proofs=(*result.proofs, listing),
            resolution="" if result.status == "failed" else result.resolution,
            plain=quote(result, "Nothing shows where this comes from:"),
        )


async def _said_by_look(ctx: CheckContext) -> str:
    """What the template that they gave writes on every slide or page, such as "Since 1982"."""
    if ctx.deliverable.look_file_id is None:
        return ""
    look = await ctx.bench.looks.given(ctx.records.job.id, ctx.deliverable.look_file_id)
    if look is None or look.pattern is None:
        return ""
    base = await asyncio.to_thread(read_package, look.pattern.base)
    return " ".join(words_of_look(base).split())


async def _looked_at(ctx: CheckContext) -> list[Picture]:
    """The pictures of the person that a model saw during the work, the last ones when many."""
    looked = ToolCallRow.data["looked"]["sha256"].astext
    query = select(looked).where(ToolCallRow.job_id == ctx.records.job.id, looked.is_not(None))
    async with ctx.bench.database.session() as session:
        found = await session.scalars(query.order_by(ToolCallRow.number.desc()))
        last = list(dict.fromkeys(found))[:MOST_PICTURES]
    data = [await ctx.bench.blobs.get(sha) for sha in last]
    return [Picture(f"data:image/jpeg;base64,{b64encode(each).decode()}") for each in data]


def _unmarked(text: str) -> list[str]:
    """Sentences and headings with something to look up and no marker."""
    titles = [_OUTLINE_NUMBER.sub("", name) for _, name in headings(text) if "[^c" not in name]
    return [title for title in titles if figures(title)] + [each.text for each in uncited(text)]


_CELL = re.compile(r"^[^!\n]{1,40}![A-Z]{1,3}\d+: ", re.MULTILINE)


def _notes_in_cells(text: str, files: Sequence[str]) -> str:
    """Cells with a sentence in them. Whether numbers are right is for other checks. One that names
    a file of the person says where something is from, as in a column for the sources."""
    cells = (line.strip() for line in _CELL.sub("", text).split("\n"))
    return "\n\n".join(
        cell for cell in cells if len(cell.split()) >= 5 and not any(name in cell for name in files)
    )


type _Statement = tuple[set[str], list[Figure]]  # the words it uses, and the figures it gives


def _said(ctx: CheckContext) -> list[_Statement]:
    records = ctx.records
    own = said_by_people(
        records.job.request,
        records.instructions,
        records.questions,
        records.clauses,
        records.ask_answers,
    )
    return [(stems(part), [*figures(part), *spelled_figures(part)]) for part in own]


def _explained(sentence: str, known: list[_Statement], worked_out: list[Figure]) -> bool:
    """Whether every figure in it was given before, about the same thing, or is worked out."""
    about = stems(sentence)
    given = [each for words, numbers in known if words & about for each in numbers]
    found = figures(sentence)
    return bool(found) and all(
        any(each.agrees(other) for other in [*given, *worked_out]) for each in found
    )
