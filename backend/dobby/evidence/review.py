"""Has a second model judge whether each passage supports the claim made from it.

The reviewer gets the claim in the words of the deliverable, the passage in its context and what
the source is. It never sees the writer's reasoning, because reviewers believe confident stories.
What it cannot judge stays marked as an error and never counts as support.
"""

import asyncio
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, field

from sqlalchemy import select, update

from dobby.contract import ClaimKind, Located, SpendPurpose, Support
from dobby.core.clock import Clock
from dobby.core.errors import DobbyError, Forbidden, LimitReached, NotFound, Unavailable
from dobby.gateway.client import ModelClient
from dobby.gateway.served import is_same_model
from dobby.gateway.structured import StructuredAnswer
from dobby.gateway.types import ModelCall
from dobby.prompts.registry import Prompts
from dobby.prompts.schemas import SupportJudgement
from dobby.sources.quotable import not_quotable
from dobby.store.blobs import Blobs
from dobby.store.events import EventLog
from dobby.store.session import Database
from dobby.store.tables import EvidenceRow, FactRow, JobRow, SourceRow

from .conflicts import Conflicts
from .marks import Statement, statements
from .passages import surroundings
from .records import ClaimRecord, claims_behind, current_texts, load_claims
from .sceptic import Sceptic, Suspect, describe
from .wording import as_written

_AT_ONCE = 4
_CONTEXT = 900  # characters of the source on each side of the passage
_FAILURES_IN_A_ROW = 3  # then the gateway is taken to be down
_OPENING = 1_500  # characters at the top of a deliverable, where its conclusions are
_ACCEPTED = (Support.SUPPORTED, Support.PARTIAL)


@dataclass(frozen=True)
class ReviewResult:
    judged: int = 0  # passages judged now; unchanged ones are not judged again
    errors: int = 0  # the reviewer failed; these stay `Support.ERROR`
    left: int = 0  # not judged, for the reason in `stopped_by`
    conflicts: int = 0  # disagreements with other sources that the sceptic pass found
    stopped_by: str = ""


@dataclass(frozen=True)
class _Pair:
    """One passage to judge, with the claim as the deliverables put it."""

    claim: ClaimRecord
    evidence: EvidenceRow
    words: str


@dataclass(frozen=True)
class _Material:
    job_model: str
    claims: list[ClaimRecord]
    sources: dict[str, tuple[SourceRow, str]]  # by id, with the text
    written: dict[int, list[Statement]]  # by claim number
    prominent: set[int]  # claims that a fact, an opening or several files depend on


@dataclass
class _Progress:
    judged: list[_Pair] = field(default_factory=list)
    errors: int = 0
    failures_in_a_row: int = 0
    stopped_by: str = ""


class SupportReview:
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
        self._prompts = prompts
        self._models = models
        self._sceptic = Sceptic(prompts, models, conflicts)

    async def run(self, job_id: str, model_ref: str) -> ReviewResult:
        material = await self._material(job_id)
        pairs = _pairs(material)
        due = [pair for pair in pairs if _is_due(pair)]
        await self._withdraw([pair.evidence for pair in due])
        progress = _Progress()
        slots = asyncio.Semaphore(_AT_ONCE)

        async def judge(pair: _Pair) -> None:
            async with slots:
                if not progress.stopped_by:
                    await self._judge(job_id, model_ref, pair, material, progress)

        async with asyncio.TaskGroup() as group:
            for pair in due:
                group.create_task(judge(pair))
        conflicts = 0
        if not progress.stopped_by:
            conflicts = await self._challenge(job_id, model_ref, pairs, material, progress)
        return ReviewResult(
            judged=len(progress.judged),
            errors=progress.errors,
            left=len(due) - len(progress.judged) - progress.errors,
            conflicts=conflicts,
            stopped_by=progress.stopped_by,
        )

    async def _withdraw(self, passages: Sequence[EvidenceRow]) -> None:
        """A verdict on words that have changed since is no verdict, also when we are stopped."""
        async with self._database.session() as session:
            await session.execute(
                update(EvidenceRow)
                .where(EvidenceRow.id.in_([each.id for each in passages]))
                .values(support=Support.NOT_JUDGED, support_note="")
            )
        for each in passages:
            each.support = Support.NOT_JUDGED

    async def _material(self, job_id: str) -> _Material:
        async with self._database.session() as session:
            job = await session.get(JobRow, job_id)
            if job is None:
                raise NotFound("There is no such job.")
            claims = await load_claims(session, job_id)
            barred = await not_quotable(session, job_id)
            sources = (
                await session.scalars(
                    select(SourceRow).where(SourceRow.job_id == job_id).order_by(SourceRow.number)
                )
            ).all()
            shared = set(
                await session.scalars(select(FactRow.claim_id).where(FactRow.job_id == job_id))
            )
            stored = await current_texts(session, job_id)
        written: dict[int, list[Statement]] = defaultdict(list)
        used_in: dict[int, set[str]] = defaultdict(set)
        prominent = {claim.row.number for claim in claims if claim.row.id in shared}
        for deliverable_id, sha in stored.items():
            text = await self._blobs.get_text(sha)
            for statement in await asyncio.to_thread(statements, text):
                written[statement.claim_number].append(statement)
                used_in[statement.claim_number].add(deliverable_id)
                if statement.start < _OPENING:
                    prominent.add(statement.claim_number)
        prominent |= {number for number, files in used_in.items() if len(files) > 1}
        texts = {  # what may not be quoted neither supports a claim nor speaks against one
            row.id: (row, await self._blobs.get_text(row.text_sha256))
            for row in sources
            if row.id not in barred
        }
        return _Material(job.model, claims, texts, written, prominent)

    async def _judge(
        self, job_id: str, model_ref: str, pair: _Pair, material: _Material, progress: _Progress
    ) -> None:
        verdict, note, reviewer = Support.ERROR, "", model_ref
        try:
            asked = await self._ask(job_id, model_ref, pair, material)
            verdict, note = Support(asked.value.verdict), _note(asked.value)
            reviewer = asked.turn.model or model_ref
            progress.failures_in_a_row = 0
        except (LimitReached, Forbidden) as error:  # the same for every other passage
            progress.stopped_by = error.message
            return
        except DobbyError as error:
            note = f"The reviewer could not judge this: {error.message}"
            progress.failures_in_a_row += 1
            if isinstance(error, Unavailable) and progress.failures_in_a_row >= _FAILURES_IN_A_ROW:
                progress.stopped_by = error.message
        if verdict is Support.ERROR:
            progress.errors += 1
        else:
            progress.judged.append(pair)
        same = is_same_model(material.job_model, reviewer)
        await self._save(job_id, pair, verdict, note, reviewer=model_ref, same_model=same)

    async def _ask(
        self, job_id: str, model_ref: str, pair: _Pair, material: _Material
    ) -> StructuredAnswer[SupportJudgement]:
        evidence, claim = pair.evidence, pair.claim.row
        source, text = material.sources[evidence.source_id]
        start, end = evidence.start or 0, evidence.end or 0
        before, after = surroundings(text, start, end, _CONTEXT)
        prompt = self._prompts.render(
            "support_review",
            model=model_ref,
            claim=pair.words,
            kind=claim.kind,
            # Only a calculation's working is evidence. Anyone else's is the writer's story.
            working=claim.working if claim.kind is ClaimKind.CALCULATION else "",
            source=describe(source),
            passage=evidence.quote,
            context=f"{before}{evidence.quote}{after}",
            others=_others(pair, material.claims),
        )
        call = ModelCall(
            model_ref=model_ref,
            system=prompt.text,
            messages=prompt.messages(),
            prompts=(prompt,),
            purpose=SpendPurpose.REVIEW,
            job_id=job_id,
        )
        return await self._models.structured_answer(call, SupportJudgement)

    async def _challenge(
        self,
        job_id: str,
        model_ref: str,
        pairs: Sequence[_Pair],
        material: _Material,
        progress: _Progress,
    ) -> int:
        """The sceptic can only make a verdict worse, never better."""
        suspects = _suspects(pairs, material)
        if not suspects:
            return 0
        try:
            found = await self._sceptic.challenge(job_id, model_ref, suspects, material.sources)
        except (LimitReached, Forbidden) as error:
            progress.stopped_by = f"The search for contrary evidence stopped: {error.message}"
            return 0
        progress.errors += found.errors
        for pair in pairs:
            if weaker := found.weaker.get(pair.evidence.id):
                same = is_same_model(material.job_model, model_ref)
                await self._save(job_id, pair, *weaker, reviewer=model_ref, same_model=same)
        challenged = [
            each.id
            for suspect in suspects
            if suspect.number not in found.unasked
            for each in suspect.evidence
        ]
        async with self._database.session() as session:
            await session.execute(
                update(EvidenceRow).where(EvidenceRow.id.in_(challenged)).values(challenged=True)
            )
        return found.conflicts

    async def _save(
        self,
        job_id: str,
        pair: _Pair,
        verdict: Support,
        note: str,
        *,
        reviewer: str,
        same_model: bool,
    ) -> None:
        async with self._database.session() as session:
            row = await session.get(EvidenceRow, pair.evidence.id, with_for_update=True)
            if row is None:  # the agent put the quote right meanwhile
                return
            row.support, row.support_note = verdict, note
            row.reviewer, row.same_model_review = reviewer, same_model
            row.judged_words, row.judged_at = pair.words, self._clock.now()
            row.challenged = False
            data = {
                "claim_id": row.claim_id,
                "number": pair.claim.row.number,
                "evidence_id": row.id,
                "support": verdict,
            }
            await self._events.append(session, job_id, "claim.reviewed", data)
        pair.evidence.support = verdict


def _pairs(material: _Material) -> list[_Pair]:
    """Passages of the claims that the reader meets, and of the claims behind those."""
    used = set(material.written)
    needed = used | claims_behind(material.claims, used)
    return [
        _Pair(claim, evidence, as_written(claim, material.written.get(claim.row.number, [])))
        for claim in material.claims
        if claim.row.number in needed and claim.row.kind is not ClaimKind.UNKNOWN
        for evidence in claim.evidence
        if evidence.located is not Located.NOT_FOUND and evidence.source_id in material.sources
    ]


def _is_due(pair: _Pair) -> bool:
    """Unless these very words were judged before."""
    unsettled = pair.evidence.support in (Support.NOT_JUDGED, Support.ERROR)
    return unsettled or pair.evidence.judged_words != pair.words


def _others(pair: _Pair, claims: Sequence[ClaimRecord]) -> str:
    """What else the claim stands on: its other passages, and the claims it follows from."""
    parts = [
        each.quote
        for each in pair.claim.evidence
        if each.id != pair.evidence.id and each.located is not Located.NOT_FOUND
    ]
    behind = set(pair.claim.row.input_ids)
    parts += [
        f"Recorded claim it follows from: {each.row.text}"
        for each in claims
        if each.row.id in behind
    ]
    return "\n".join(f"- {' '.join(part.split())}" for part in parts)


def _note(answer: SupportJudgement) -> str:
    if answer.verdict == Support.SUPPORTED:
        return ""
    fix = f" The passage does support: “{answer.narrower}”" if answer.narrower else ""
    missing = answer.missing.strip()
    if fix and missing and missing[-1] not in ".!?":
        missing += "."
    return f"{missing[:1].upper()}{missing[1:]}{fix}".strip()


def _suspects(pairs: Sequence[_Pair], material: _Material) -> list[Suspect]:
    """Accepted claims that matter or are in doubt, and that nobody has challenged yet."""
    by_claim: dict[int, list[_Pair]] = defaultdict(list)
    for pair in pairs:
        if pair.evidence.support in _ACCEPTED and not pair.evidence.challenged:
            by_claim[pair.claim.row.number].append(pair)
    return [
        Suspect(number, pairs[0].words, [pair.evidence for pair in pairs])
        for number, pairs in sorted(by_claim.items())
        if number in material.prominent or any(_borderline(pair) for pair in pairs)
    ]


def _borderline(pair: _Pair) -> bool:
    return bool(
        pair.evidence.support is Support.PARTIAL
        or pair.evidence.located is Located.NEAR
        or pair.evidence.warnings
        or pair.claim.row.warnings
        or pair.claim.row.kind in (ClaimKind.INTERPRETATION, ClaimKind.ESTIMATE)
    )
