"""Recording what a statement rests on, values that are used twice, and disagreements."""

import re
from collections.abc import Sequence
from typing import Annotated

from pydantic import BeforeValidator, Field
from sqlalchemy import select

from dobby.contract import Claim, ClaimKind, ConflictPosition, Located, Verb
from dobby.core.errors import NotFound
from dobby.deliverables import Facts
from dobby.evidence import Conflicts, Evidences, QuoteIn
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
    statement: str = Field(min_length=3, description="The statement as you will write it.")
    kind: ClaimKind = Field(
        default=ClaimKind.FINDING,
        description="finding, estimate: a source says or estimates it. calculation, "
        "interpretation: you derived it. unknown: it stays open.",
    )
    quotes: list[QuoteIn] = Field(
        default=[], max_length=8, description="Needed for a finding or an estimate."
    )
    # Models write 12 as well as "c12". One type in the schema is easier for small ones.
    follows_from: Annotated[list[str], BeforeValidator(_as_text)] = Field(
        default=[], description="What it rests on: claims as c12, guesses as line 5 or p2."
    )
    working: str = Field(default="", description="For a calculation: how it follows, with figures.")


class Cite(BuiltIn):
    name = "cite"
    schema = CiteArguments
    verb = Verb.DRAFT
    roles = EVERY_AGENT

    def __init__(self, database: Database, evidences: Evidences) -> None:
        self._database = database
        self._evidences = evidences

    async def __call__(self, ctx: ToolContext, args: CiteArguments) -> ToolResult:
        claims, guesses = _apart(args.follows_from)
        await self._require_guesses(ctx.job_id, guesses)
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


def _apart(follows_from: Sequence[str]) -> tuple[list[int], list[str]]:
    """Claims and guesses. Models write 12, "12" and "c12" for the same claim."""
    claims, guesses = [], []
    for each in follows_from:
        found = _REFERENCE.fullmatch(each.strip().lower())
        if found is None:
            raise ToolFailed(
                f"“{each}” names nothing. Name claims as c12 and guesses as “line 5” or “p2”."
            )
        number = int(found["number"])
        if found["kind"] in (None, "c"):
            claims.append(number)
        else:
            guesses.append(f"p{number}" if found["kind"] == "p" else f"line {number}")
    return claims, guesses


def _report(claim: Claim) -> str:
    lines = [f"Marker: [^c{claim.number}]"]
    for evidence in claim.evidence:
        warnings = f" Check: {'; '.join(evidence.warnings)}." if evidence.warnings else ""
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
        used = f" It is used in {len(fact.deliverable_ids)} deliverables." * bool(
            fact.deliverable_ids
        )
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
