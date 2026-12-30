"""Recording what the agent claims, with the passages it says support each claim."""

import asyncio
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.contract import Claim, ClaimKind, Located, Support
from dobby.core.clock import Clock
from dobby.core.errors import Invalid, NotFound
from dobby.gateway.client import ModelClient
from dobby.prompts.registry import Prompts
from dobby.sources.quotable import not_quotable
from dobby.store.blobs import Blobs
from dobby.store.events import EventLog
from dobby.store.session import Database
from dobby.store.tables import ClaimRow, EvidenceRow, JobRow, SourceRow

from .conflicts import Conflicts
from .guards import claim_warnings, figure_warnings
from .locate import SearchableText
from .marks import CitationReport, markers, report
from .normalise import normalise
from .passages import OpenedSource, find_evidence
from .records import ClaimRecord, as_contract, claims_behind, current_texts, load_claims
from .review import ReviewResult, SupportReview
from .working import working_warnings


# A comment and not a docstring, because models would be sent that with every call.
# A passage the agent says supports its claim.
class QuoteIn(BaseModel):
    source: int = Field(description="Its number: 7 for [source 7].")
    quote: str = Field(description="The words of the source, copied exactly.", min_length=1)


@dataclass(frozen=True)
class _Draft:
    """What the agent said, once it is known to make sense."""

    text: str
    kind: ClaimKind
    working: str
    inputs: list[ClaimRecord]
    guesses: list[str]
    evidence: list[EvidenceRow]


class Evidences:
    def __init__(
        self,
        database: Database,
        events: EventLog,
        blobs: Blobs,
        clock: Clock,
        prompts: Prompts,
        models: ModelClient,
        conflicts: Conflicts,
    ) -> None:
        self._database = database
        self._events = events
        self._blobs = blobs
        self._clock = clock
        self._review = SupportReview(database, events, blobs, clock, prompts, models, conflicts)

    async def claim(
        self,
        job_id: str,
        text: str,
        kind: ClaimKind,
        quotes: Sequence[QuoteIn] = (),
        working: str = "",
        *,
        inputs: Sequence[int] = (),
        guesses: Sequence[str] = (),
        strand_id: str | None = None,
    ) -> Claim:
        """Record a claim. The same claim made twice is one claim with the passages of both.

        `inputs` are the numbers of the claims that a calculation or an interpretation follows
        from, and `guesses` the assumptions it rests on, as in `Guess.ref`: "line 5" or "p2". The
        result says where each quote was found and what differs (`Evidence.located`,
        `Evidence.warnings`, `Claim.warnings`); show both to the agent.
        """
        text = " ".join(text.split())
        _require_basis(text, kind, quotes, working, [*inputs, *guesses])
        async with self._database.session() as session:
            rows = await session.scalars(
                select(SourceRow).where(SourceRow.job_id == job_id).order_by(SourceRow.number)
            )
            sources = {row.number: row for row in rows}
            barred = await not_quotable(session, job_id)
            known = {record.row.number: record for record in await load_claims(session, job_id)}
        _require_known(quotes, sources, inputs, known)
        _require_quotable(quotes, sources, barred)
        # Nor may a quote that is not found be pointed to there.
        sources = {number: row for number, row in sources.items() if row.id not in barred}
        evidence = await self._find(quotes, sources)
        behind = [known[number] for number in inputs]
        draft = _Draft(text, kind, working.strip(), behind, list(guesses), evidence)
        async with self._database.session() as session:
            return await self._store(session, job_id, draft, strand_id)

    async def of_job(self, job_id: str) -> list[Claim]:
        """Every claim with its passages, by number."""
        async with self._database.session() as session:
            barred = await not_quotable(session, job_id)
            return as_contract(await load_claims(session, job_id), barred)

    async def citations(self, job_id: str) -> dict[str, CitationReport]:
        """For the current version of each deliverable, by its id. For checks."""
        async with self._database.session() as session:
            records = await load_claims(session, job_id)
            stored = await current_texts(session, job_id)
        texts = {each: await self._blobs.get_text(sha) for each, sha in stored.items()}
        known = {record.row.number for record in records}
        used = {number for text in texts.values() for number in markers(text)}
        unused = sorted(known - used - claims_behind(records, used))
        return {
            each: await asyncio.to_thread(report, text, known, unused)
            for each, text in texts.items()
        }

    async def review(self, job_id: str, model_ref: str) -> ReviewResult:
        """Have every new or changed claim judged against its passages, then challenged."""
        return await self._review.run(job_id, model_ref)

    async def _find(
        self, quotes: Sequence[QuoteIn], sources: dict[int, SourceRow]
    ) -> list[EvidenceRow]:
        """Matching runs in a thread, because a long source takes a moment."""
        texts: dict[int, OpenedSource] = {}

        async def opened(number: int) -> OpenedSource:
            if number not in texts:
                row = sources[number]
                texts[number] = OpenedSource(
                    row, SearchableText(await self._blobs.get_text(row.text_sha256))
                )
            return texts[number]

        found = []
        for quote in quotes:
            named = await opened(quote.source)
            row = await asyncio.to_thread(find_evidence, "", quote.quote, named, ())
            if row.located is Located.NOT_FOUND:
                others = [await opened(number) for number in sources if number != quote.source]
                row = await asyncio.to_thread(find_evidence, "", quote.quote, named, others)
            found.append(row)
        return found

    async def _store(
        self, session: AsyncSession, job_id: str, draft: _Draft, strand_id: str | None
    ) -> Claim:
        # Agents of one job claim side by side. The job row is locked so that each number is used
        # once and the same claim made twice at the same moment is still one claim.
        locked = await session.scalar(
            select(JobRow.id).where(JobRow.id == job_id).with_for_update(key_share=True)
        )
        if locked is None:
            raise NotFound("There is no such job.")
        records = await load_claims(session, job_id)
        same = _same_words(draft.text)
        record = next((each for each in records if _same_words(each.row.text) == same), None)
        if record is None:
            number = await session.scalar(
                select(func.coalesce(func.max(ClaimRow.number), 0) + 1).where(
                    ClaimRow.job_id == job_id
                )
            )
            row = ClaimRow(
                job_id=job_id,
                number=number or 1,
                text=draft.text,
                kind=draft.kind,
                strand_id=strand_id,
                created_at=self._clock.now(),
            )
            session.add(row)
            record = ClaimRecord(row, [])
            records.append(record)
            changed = True
        else:
            changed = False
        changed |= await _merge(session, record, draft)
        if changed:
            data = {"claim_id": record.row.id, "number": record.row.number, "kind": draft.kind}
            await self._events.append(session, job_id, "claim.added", data)
        await session.flush()
        return next(c for c in as_contract(records) if c.id == record.row.id)


async def _merge(session: AsyncSession, record: ClaimRecord, draft: _Draft) -> bool:
    """Add what is new to the claim and work out its warnings again."""
    row, passages = record.row, record.evidence
    before = (row.kind, row.working, tuple(row.input_ids), tuple(row.guesses), len(passages))
    known = {(each.source_id, each.start, each.end, each.quote) for each in passages}
    for found in draft.evidence:
        if (found.source_id, found.start, found.end, found.quote) not in known:
            known.add((found.source_id, found.start, found.end, found.quote))
            found.claim_id = row.id
            session.add(found)
            passages.append(found)
    if any(each.located is not Located.NOT_FOUND for each in draft.evidence):
        # The agent has put its quote right, so the failed attempt is no longer a gap.
        for failed in [each for each in passages if each.located is Located.NOT_FOUND]:
            passages.remove(failed)
            if failed in session.new:
                session.expunge(failed)
            else:
                await session.delete(failed)
    row.kind = draft.kind
    row.working = draft.working or row.working
    row.input_ids = list(
        dict.fromkeys([*row.input_ids, *(each.row.id for each in draft.inputs if each.row != row)])
    )
    row.guesses = list(dict.fromkeys([*row.guesses, *draft.guesses]))
    _warn(record, draft.inputs)
    after = (row.kind, row.working, tuple(row.input_ids), tuple(row.guesses), len(passages))
    if before != after:
        for passage in passages:  # judged against another set of passages or another kind
            passage.support, passage.support_note, passage.judged_words = Support.NOT_JUDGED, "", ""
    return before != after


def _warn(record: ClaimRecord, inputs: Sequence[ClaimRecord]) -> None:
    row = record.row
    located = [each for each in record.evidence if each.located is not Located.NOT_FOUND]
    passages = [each.quote for each in located]
    if row.kind is ClaimKind.CALCULATION:
        basis = [*passages, *(text for each in inputs for text in _texts(each))]
        row.warnings = working_warnings(row.working, "\n".join(basis))
        return
    context = "\n".join(f"{each.before}\n{each.after}" for each in located)
    row.warnings = figure_warnings(row.text, passages, context) if passages else []
    settled = row.kind is ClaimKind.FINDING
    for each in located:
        # An earlier call may have warned about certainty before the claim became an estimate.
        possible = claim_warnings(row.text, each.quote, settled=True)
        kept = [warning for warning in each.warnings if warning not in possible]
        each.warnings = kept + claim_warnings(row.text, each.quote, settled=settled)


def _texts(record: ClaimRecord) -> list[str]:
    return [record.row.text, *(each.quote for each in record.evidence)]


def _same_words(text: str) -> str:
    return normalise(text).text.strip(" .")


def _require_basis(
    text: str,
    kind: ClaimKind,
    quotes: Sequence[QuoteIn],
    working: str,
    inputs: Sequence[int | str],
) -> None:
    if not text:
        raise Invalid("The statement is empty. Give it as you will write it.")
    if kind is ClaimKind.FINDING and not quotes:
        raise Invalid(
            "A finding needs a source number and the words of that source. If you worked it out, "
            "record it as a calculation or an interpretation and name the claims it follows from."
        )
    if kind is ClaimKind.CALCULATION and not (working.strip() and (inputs or quotes)):
        raise Invalid(
            "A calculation needs its working, such as “104 / 120 = 86.7 %”, and the claims or "
            "quotes its figures come from."
        )
    if kind in (ClaimKind.INTERPRETATION, ClaimKind.ESTIMATE) and not (
        quotes or inputs or working.strip()
    ):
        raise Invalid(f"Say what this {kind} follows from: quotes, claim numbers or working.")


def _require_quotable(
    quotes: Sequence[QuoteIn], sources: Mapping[int, SourceRow], barred: Mapping[str, str]
) -> None:
    for quote in quotes:
        if why := barred.get(sources[quote.source].id):
            raise Invalid(
                f"{why}, so it cannot support a statement. Find the fact elsewhere, or leave it "
                "out."
            )


def _require_known(
    quotes: Sequence[QuoteIn],
    sources: dict[int, SourceRow],
    inputs: Sequence[int],
    claims: dict[int, ClaimRecord],
) -> None:
    for quote in quotes:
        if quote.source not in sources:
            listed = ", ".join(str(number) for number in sources) or "none yet"
            raise NotFound(f"There is no source {quote.source}. Opened sources: {listed}.")
    for number in inputs:
        if number not in claims:
            listed = ", ".join(str(known) for known in claims) or "none yet"
            raise NotFound(f"There is no claim {number}. Recorded claims: {listed}.")
