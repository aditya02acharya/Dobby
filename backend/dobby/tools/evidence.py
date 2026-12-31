"""Recording what a statement rests on, values that are used twice, and disagreements."""

import re
from collections.abc import Sequence
from typing import Annotated

from pydantic import BeforeValidator, Field
from sqlalchemy import select

from dobby.contract import Claim, ClaimKind, ConflictPosition, Located, Verb
from dobby.core.errors import NotFound
from dobby.deliverables.facts import Facts
from dobby.evidence.claims import Evidences, QuoteIn
from dobby.evidence.conflicts import Conflicts
from dobby.evidence.figures import figures
from dobby.sources.material_rows import items_of, named
from dobby.sources.programs import results_over
from dobby.sources.quotable import why_not_quoted
from dobby.store.session import Database
from dobby.store.tables import ClauseRow, QuestionRow, SourceRow

from .base import ToolContext, ToolFailed, ToolResult
from .builtin import EVERY_AGENT, Arguments, BuiltIn

_REFERENCE = re.compile(r"\[?\^?(?P<kind>c|p|line(?=\s))?\s*(?P<number>\d{1,6})\]?")
_FOUND = {
    Located.EXACT: "found word for word",
    Located.NORMALISED: "found, with other spacing or punctuation",
    Located.NEAR: "NOT found word for word; something similar is there",
    Located.NOT_FOUND: "NOT found in the source",
}


def _as_text(values: object) -> object:
    return [str(each) for each in values] if isinstance(values, list) else values


class CiteArguments(Arguments):
    statement: str = Field(min_length=3, description="As you will write it.")
    kind: ClaimKind = Field(
        default=ClaimKind.FINDING,
        description="calculation, interpretation: you derived it. unknown: it stays open.",
    )
    quotes: list[QuoteIn] = Field(
        default=[], max_length=8, description="For a finding or an estimate."
    )
    # Models write 12 as well as "c12". One type in the schema is easier for small ones.
    follows_from: Annotated[list[str], BeforeValidator(_as_text)] = Field(
        default=[],
        description="Claims as c12, guesses as line 5 or p2, files run_code read as A.",
    )
    working: str = Field(default="", description="The calculation, with figures.")


class Cite(BuiltIn):
    name = "cite"
    schema = CiteArguments
    verb = Verb.DRAFT
    roles = EVERY_AGENT

    def __init__(self, database: Database, evidences: Evidences) -> None:
        self._database = database
        self._evidences = evidences

    async def __call__(self, ctx: ToolContext, args: CiteArguments) -> ToolResult:
        claims, guesses, others = _apart(args.follows_from)
        await self._require_guesses(ctx.job_id, guesses)
        guesses += [await self._file(ctx.job_id, each, args.statement) for each in others]
        claim = await self._evidences.claim(
            ctx.job_id,
            args.statement,
            args.kind,
            args.quotes,
            args.working,
            inputs=claims,
            guesses=guesses,
            strand_id=ctx.strand_id,
        )
        return ToolResult(_report(claim), {"claim": claim.number, "claim_id": claim.id})

    async def _require_guesses(self, job_id: str, named: Sequence[str]) -> None:
        async with self._database.session() as session:
            points = await session.scalars(
                select(QuestionRow.number).where(QuestionRow.job_id == job_id)
            )
            lines = await session.scalars(
                select(ClauseRow.number).where(ClauseRow.job_id == job_id, ClauseRow.active)
            )
            known = {f"p{number}" for number in points} | {f"line {number}" for number in lines}
        if missing := [name for name in named if name not in known]:
            raise NotFound(
                f"There is no {missing[0]}. Name a line of the brief as “line 5” and an open "
                "point as “p2”."
            )

    async def _file(self, job_id: str, wanted: str, statement: str) -> str:
        """The letter of a file whose figures a program worked out, once one really did."""
        async with self._database.session() as session:
            found = named(await items_of(session, job_id), wanted)
            if found is None:
                raise ToolFailed(
                    f"“{wanted}” names nothing. Name claims as c12, guesses as “line 5” or “p2”, "
                    "and a file by its letter."
                )
            item, _ = found
            if why := why_not_quoted(item.row):
                raise ToolFailed(f"{why}, so no statement can rest on it.")
            results = await results_over(session, job_id, item)
        if not results and item.file.media_type.startswith("image/"):
            raise ToolFailed(
                f"{item.name} is a picture, and what you see in it has no words to cite. Write the "
                "statement without a marker, and say in the text that you read it in the picture."
            )
        if not results:
            raise ToolFailed(
                f"No program has read {item.name}. Quote its words, or work this out with "
                "run_code and call cite again."
            )
        stated, printed = figures(statement), figures("\n".join(results))
        if stated and not any(a.agrees(b) or a.rounds(b) for a in stated for b in printed):
            raise ToolFailed(
                f"No program that read {item.name} printed {stated[0].text}. Print it with "
                "run_code, then call cite again."
            )
        return item.letter


def _apart(follows_from: Sequence[str]) -> tuple[list[int], list[str], list[str]]:
    """Claims, guesses, and what can only be a file. Models write 12, "12" and "c12" for the same
    claim."""
    claims, guesses, others = [], [], []
    for each in follows_from:
        found = _REFERENCE.fullmatch(each.strip().lower())
        if found is None:
            others.append(each)
            continue
        number = int(found["number"])
        if found["kind"] in (None, "c"):
            claims.append(number)
        else:
            guesses.append(f"p{number}" if found["kind"] == "p" else f"line {number}")
    return claims, guesses, others


def _report(claim: Claim) -> str:
    lines = [f"Marker: [^c{claim.number}]"]
    for evidence in claim.evidence:
        warnings = f" Check: {' '.join(evidence.warnings)}" if evidence.warnings else ""
        lines.append(f"- “{_short(evidence.quote)}”: {_FOUND[evidence.located]}.{warnings}")
    lines += [f"- Check: {warning}" for warning in claim.warnings]
    missing = any(
        evidence.located in (Located.NEAR, Located.NOT_FOUND) for evidence in claim.evidence
    )
    if missing:
        lines.append("Find the exact words with read_source, then call cite again.")
    return "\n".join(lines)


def _short(text: str) -> str:
    return text if len(text) <= 90 else f"{text[:60]} … {text[-25:]}"


class RecordFactArguments(Arguments):
    name: str = Field(min_length=1, max_length=120, description="Such as total_cost_2026.")
    value: str = Field(min_length=1, max_length=400)
    unit: str = Field(default="", max_length=60)
    claim: int | None = Field(default=None, description="Number of the claim that supports it.")


class RecordFact(BuiltIn):
    name = "record_fact"
    schema = RecordFactArguments
    verb = Verb.DRAFT

    def __init__(self, facts: Facts) -> None:
        self._facts = facts

    async def __call__(self, ctx: ToolContext, args: RecordFactArguments) -> ToolResult:
        fact = await self._facts.record(
            ctx.job_id, args.name, args.value, unit=args.unit, claim_number=args.claim
        )
        used = ""
        if many := len(fact.deliverable_ids):
            files = "1 deliverable" if many == 1 else f"{many} deliverables"
            used = f" It is used in {files}. Correct what still says something else."
        value = f"{fact.value} {fact.unit}".strip()
        return ToolResult(f"{fact.key} is now {value}.{used}", {"fact_id": fact.id})


class Position(Arguments):
    value: str = Field(min_length=1, description="What this side says.")
    source: int | None = Field(default=None, description="Number of the source that says it.")
    note: str = Field(default="", description="Date, definition, scope or authority behind it.")


class RecordConflictArguments(Arguments):
    summary: str = Field(min_length=3, description="What they disagree about, in one sentence.")
    positions: list[Position] = Field(min_length=2, max_length=8)
    effect: str = Field(default="", description="How it affects the conclusion.")
    claims: list[int] = Field(default=[], description="Numbers of the claims concerned.")
    resolution: str = Field(default="", description="Which position you follow and why, if any.")


class RecordConflict(BuiltIn):
    name = "record_conflict"
    schema = RecordConflictArguments
    verb = Verb.DRAFT
    roles = EVERY_AGENT

    def __init__(self, database: Database, conflicts: Conflicts) -> None:
        self._database = database
        self._conflicts = conflicts

    async def __call__(self, ctx: ToolContext, args: RecordConflictArguments) -> ToolResult:
        numbers = {position.source for position in args.positions if position.source}
        ids = await self._source_ids(ctx.job_id, numbers)
        positions = [
            ConflictPosition(
                value=position.value,
                source_id=ids.get(position.source) if position.source else None,
                note=position.note,
            )
            for position in args.positions
        ]
        conflict = await self._conflicts.record(
            ctx.job_id,
            args.summary,
            positions,
            by="agent",
            claim_numbers=args.claims,
            effect=args.effect,
        )
        if args.resolution:
            await self._conflicts.resolve(ctx.job_id, conflict.id, args.resolution, "agent")
        return ToolResult(
            "Recorded. The deliverable must mention the disagreement.", {"conflict_id": conflict.id}
        )

    async def _source_ids(self, job_id: str, numbers: set[int]) -> dict[int, str]:
        async with self._database.session() as session:
            rows = await session.scalars(
                select(SourceRow).where(SourceRow.job_id == job_id, SourceRow.number.in_(numbers))
            )
            found = {row.number: row.id for row in rows}
        if missing := numbers - set(found):
            raise NotFound(f"There is no source {min(missing)}. Use the numbers of opened sources.")
        return found
