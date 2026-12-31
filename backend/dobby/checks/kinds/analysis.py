"""Data analysis: whether the records were understood and the totals are right."""

import asyncio
import json
import math
import re
from collections.abc import Sequence
from dataclasses import dataclass, replace
from decimal import Decimal

from dobby.checks.context import CannotCheck, CheckContext
from dobby.checks.plainly import as_shown, writes_comma
from dobby.checks.records import Subject
from dobby.checks.registry import (
    Checker,
    CheckResult,
    Stage,
    Watch,
    could_not_run,
    failed,
    passed,
)
from dobby.checks.tables import TableLook, TooManyRows, is_tabular, look_at_tables
from dobby.checks.vouching import without_vouching
from dobby.checks.words import count, listed, quoted
from dobby.contract import CheckMethod, ClaimKind, DeliverableKind, Proof, SpendPurpose
from dobby.evidence.figures import Figure, figures
from dobby.evidence.marks import without_markers
from dobby.gateway.types import ModelCall
from dobby.prompts.schemas import Recomputation

from .every_file import text_proof

_SAYS_DUPLICATES = re.compile(r"duplicat|repeated (?:row|record|entr)|de-?dup", re.IGNORECASE)
_SAYS_MISSING = re.compile(
    r"missing|blank|incomplete|empty|not (?:recorded|available|reported)|null|exclud|omitted",
    re.IGNORECASE,
)
_MOST_FIGURES = 12


def _supplied_tables(subject: Subject) -> bool:
    return any(is_tabular(file.name) for file in subject.records.files)


async def _tables(ctx: CheckContext) -> list[TableLook]:
    async def look() -> list[TableLook]:
        found = []
        for item in ctx.records.material:
            if is_tabular(item.name):
                data = await ctx.bench.blobs.get(item.file.sha256)
                try:
                    found += await asyncio.to_thread(look_at_tables, item.name, data)
                except TooManyRows as error:
                    raise CannotCheck(
                        f"{item.name} has too many rows to be counted here.",
                        resolution="its gaps and repeated records have been counted elsewhere",
                    ) from error
                except Exception as error:
                    raise CannotCheck(
                        f"{item.name} could not be read as a table ({type(error).__name__}).",
                        resolution="the supplied data can be read",
                    ) from error
        return found

    return await ctx.round.once("supplied tables", look)


class RecordsAccountedFor(Checker):
    key = "records_accounted_for"
    name = "Missing and repeated records are explained"
    description = (
        "The supplied data was counted for gaps and duplicates, and the text mentions them."
    )
    closes_when = "the analysis says how it treated missing and repeated records"
    kinds = frozenset({DeliverableKind.ANALYSIS})
    watches = frozenset({Watch.FILE, Watch.SUPPLIED})

    def applies(self, subject: Subject) -> bool:
        return super().applies(subject) and _supplied_tables(subject)

    async def run(self, ctx: CheckContext) -> CheckResult:
        tables, text = await _tables(ctx), await ctx.text()
        found = [_counted(table) for table in tables]
        proof = Proof(label="What the data has", kind="table", content="\n".join(found))
        silent = []
        repeats = {table.name: table.duplicates for table in tables if table.duplicates}
        gaps = {table.name: sum(table.missing.values()) for table in tables if table.missing}
        if repeats and not _SAYS_DUPLICATES.search(text):
            name, number = next(iter(repeats.items()))
            silent.append(f"{name} has {count(number, 'repeated row')}")
        if gaps and not _SAYS_MISSING.search(text):
            name, number = next(iter(gaps.items()))
            silent.append(f"{name} has {count(number, 'empty cell')}")
        if silent:
            return failed(f"{listed(silent)}, and the analysis does not mention it.", proof)
        rows = sum(table.rows for table in tables)
        if repeats or gaps:
            return passed(
                f"{count(rows, 'record')} counted. Gaps and repeats are mentioned.", proof
            )
        return passed(f"{count(rows, 'record')} counted: none is repeated or incomplete.", proof)


def _counted(table: TableLook) -> str:
    gaps = ", ".join(f"{column}: {number}" for column, number in table.missing.items())
    return f"{table.name}\t{table.rows} rows\t{table.duplicates} repeated\tempty cells: {gaps or 0}"


@dataclass(frozen=True)
class _Blank:
    """A figure of the analysis, hidden from whoever works it out again."""

    question: str
    stated: Figure


class TotalsRecomputed(Checker):
    key = "totals_recomputed"
    name = "Key figures were worked out again"
    description = (
        "A reviewer who was not shown the figures wrote its own program for them. "
        "The results were compared by code."
    )
    closes_when = "separate code arrives at the same key figures"
    method = CheckMethod.REVIEW
    stage = Stage.REVIEW
    kinds = frozenset({DeliverableKind.ANALYSIS})
    watches = frozenset({Watch.FILE, Watch.FACTS, Watch.CLAIMS, Watch.SUPPLIED})

    def applies(self, subject: Subject) -> bool:
        return super().applies(subject) and _supplied_tables(subject)

    async def run(self, ctx: CheckContext) -> CheckResult:
        blanks = await self._blanks(ctx)
        if not blanks:
            return could_not_run(
                "The analysis records no key figure, so there was nothing to work out again.",
                resolution="its key figures are recorded as facts or cited calculations",
                plain="The figures in it were not worked out a second time.",
            )
        answers, script = await self._work_out(ctx, blanks)
        compared = [(blank, answers.get(str(n))) for n, blank in enumerate(blanks, start=1)]
        differ = [(b, f) for b, f in compared if f is not None and not _same(b.stated, f)]
        wrong = [
            f"{quoted(blank.question)}: the analysis says {blank.stated.text}, "
            f"separate code gives {found:.12g}."
            for blank, found in differ
        ]
        done = [blank for blank, found in compared if found is not None]
        proofs = (
            text_proof(
                "Compared",
                [
                    f"{b.question}: {b.stated.text} / {'no result' if f is None else f'{f:.12g}'}"
                    for b, f in compared
                ],
            ),
            Proof(label="The separate program", kind="log", content=script),
        )
        if wrong:
            blank, found = differ[0]
            other = as_shown(found, "#,##0.##", comma=writes_comma(ctx.records))
            result = failed(
                wrong[0],
                *proofs,
                plain=f"The result says {blank.stated.text}, and worked out a second time from "
                f"your data it is {other}.",
            )
        elif 2 * len(done) < len(blanks):  # some may truly not be in the data
            result = could_not_run(
                f"The separate program worked out {len(done)} of "
                f"{count(len(blanks), 'key figure')}, which is too few to rely on.",
                *proofs,
                resolution="separate code arrives at most of the key figures",
            )
        else:
            left = len(blanks) - len(done)
            note = (
                f" {count(left, 'figure')} could not be worked out from the data." if left else ""
            )
            result = passed(f"{count(len(done), 'key figure')} came out the same.{note}", *proofs)
        return replace(
            result, reviewer=ctx.reviewer.model, same_model_review=ctx.reviewer.same_model
        )

    @staticmethod
    async def _blanks(ctx: CheckContext) -> list[_Blank]:
        found = [
            _Blank(f"{fact.key} ({fact.unit})" if fact.unit else fact.key, stated)
            for fact in ctx.records.facts
            if not fact.deliverable_ids or ctx.deliverable.id in fact.deliverable_ids
            for stated in _stated(fact.value)[:1]
        ]
        for claim in await ctx.claims():
            if claim.kind == ClaimKind.CALCULATION:
                stated = figures(claim.text)
                hidden = without_markers(claim.text)
                for each in stated:
                    hidden = hidden.replace(each.text, "___", 1)
                if len(stated) == 1:
                    found.append(_Blank(hidden, stated[0]))
        return found[:_MOST_FIGURES]

    @staticmethod
    async def _work_out(
        ctx: CheckContext, blanks: Sequence[_Blank]
    ) -> tuple[dict[str, float | None], str]:
        prompt = ctx.bench.prompts.render(
            "recompute",
            model=ctx.reviewer.model,
            figures=without_vouching(
                "\n".join(f"{n}. {blank.question}" for n, blank in enumerate(blanks, start=1))
            ),
            data=without_vouching("\n\n".join(map(_profile, await _tables(ctx)))),
            request=ctx.records.job.request[:4000],
        )
        call = ModelCall(
            model_ref=ctx.reviewer.model,
            system=prompt.text,
            messages=prompt.messages(),
            prompts=(prompt,),
            purpose=SpendPurpose.REVIEW,
            job_id=ctx.records.job.id,
        )
        script = (await ctx.bench.models.structured(call, Recomputation)).program
        async with ctx.workspace() as space:
            for item in ctx.records.material:
                if is_tabular(item.name):
                    await space.put(item.name, await ctx.bench.blobs.get(item.file.sha256))
            await space.put("recompute.py", script.encode())
            run = await space.sandbox.exec(space.id, ["python", "recompute.py"], timeout=180)
        try:
            answers = json.loads(run.stdout.strip().splitlines()[-1])
            return {
                str(key): _finite(value) if isinstance(value, int | float) else None
                for key, value in answers.items()
            }, script
        except (IndexError, ValueError, AttributeError) as error:
            reason = (run.stderr or run.stdout).strip().splitlines()[-1:] or ["it printed nothing"]
            raise CannotCheck(
                f"The separate program did not finish: {reason[0]}",
                resolution="separate code has worked out the key figures",
            ) from error


def _finite(value: float) -> float | None:
    """NaN and infinity are what a program prints for what it could not work out."""
    try:
        number = float(value)
    except OverflowError:  # a whole number of hundreds of digits
        return None
    return number if math.isfinite(number) else None


def _profile(table: TableLook) -> str:
    lines = [f"File {table.name}: {table.rows} rows", " | ".join(table.columns)]
    return "\n".join([*lines, *(" | ".join(cell[:60] for cell in row) for row in table.sample)])


def _same(stated: Figure, found: float) -> bool:
    """Equal as far as the analysis gives digits. A share may be written 0.12 or 12 %."""
    exact = abs(Decimal(str(found)))  # "fell by 5" is -5
    readings = [exact, exact * 100] if stated.unit == "%" else [exact]
    others = [Figure(str(each), frozenset({each}), frozenset({each})) for each in readings]
    return any(stated.agrees(other) or stated.rounds(other) for other in others)


def _stated(value: str) -> list[Figure]:
    """`figures` takes a lone 2024 for a year, and here it is a value."""
    if re.fullmatch(r"\d{4}", value.strip()):
        number = Decimal(value.strip())
        return [Figure(value.strip(), frozenset({number}), frozenset({number}))]
    return figures(value)
