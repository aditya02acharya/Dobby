"""One question to a model as a round ends: what needs a decision, in words of the work.

Without money, time or an answer that can be used, code writes all of it.
"""

import asyncio
import logging
from dataclasses import replace

from dobby.contract import EndedBy, JobStatus, SpendPurpose, Spot
from dobby.core.clock import Clock
from dobby.core.errors import DobbyError
from dobby.evidence.stated import Material
from dobby.gateway.client import ModelClient
from dobby.gateway.types import ModelCall
from dobby.jobs.guesses import open_guesses
from dobby.organisation.preferences import Preferences
from dobby.prompts.registry import Prompts
from dobby.prompts.schemas import DigestAnswer
from dobby.store.blobs import Blobs

from .causes import Cause, State, claims_of, why_left
from .drafts import Sheet, Stands, is_long, what_stands
from .excerpt import excerpt
from .fallback import came_of_it, covers_of_cause, decided_before, digest_of
from .gaps import gap
from .gate import Gate, Made
from .left_open import LeftOpen
from .questions import spots_of
from .records import JobRecords
from .reviewing import choose_reviewer
from .spots import ShownFile, shown_file

log = logging.getLogger(__name__)

_WORDED_BY_CODE = frozenset(State) - {State.FAILED, State.LEFT, State.TWO_READINGS}
_MOST_WORK = 30_000  # characters of the work that are sent whole
_MOST_SOURCES = 20_000
_SECONDS = 180  # nobody waits longer for better words


class Digests:
    def __init__(
        self,
        gate: Gate,
        models: ModelClient,
        prompts: Prompts,
        preferences: Preferences,
        blobs: Blobs,
        clock: Clock,
    ) -> None:
        self._gate = gate
        self._models = models
        self._prompts = prompts
        self._preferences = preferences
        self._blobs = blobs
        self._clock = clock

    async def make(self, job_id: str, ended_by: EndedBy) -> Made | None:
        """For `Gate.decide`. None when code writes everything, or has to."""
        left = await self._gate.left_open(job_id, ended_by)
        if left.status in (JobStatus.CANCELLED, JobStatus.BLOCKED):
            return None
        asked = [each for each in left.causes if _is_to_be_worded(left, each)]
        if not asked and left.status != JobStatus.COMPLETE:
            return None
        try:
            async with asyncio.timeout(_SECONDS):
                found = await self._written(left, asked)
        except (DobbyError, TimeoutError) as error:
            log.warning("The digest of %s is written by code: %s", job_id, error)
            return None
        except Exception:
            # Better words are not worth a job that cannot end.
            log.exception("The digest of %s is written by code", job_id)
            return None
        return Made(digest_of(left, found.digest), left.basis) if found else None

    async def _written(self, left: LeftOpen, asked: list[Cause]) -> Stands | None:
        """None when there is nothing to say about it: what is short is seen whole."""
        files, titles = await self._files(left.records)
        if not asked and not is_long(files):
            return None
        causes = {f"F{number}": each for number, each in enumerate(asked, start=1)}
        inputs = _inputs(left, causes, files, titles)
        inputs["today"] = f"{self._clock.now():%A %d %B %Y}"
        known = Material("\n".join([*inputs.values(), *(each.text for each in files)]))
        return await self._ask(Sheet(left, causes, files, known), inputs)

    async def _ask(self, sheet: Sheet, inputs: dict[str, str]) -> Stands:
        """Once more with the list of what did not stand, and then never again."""
        records, settings = sheet.left.records, await self._preferences.get()
        model = choose_reviewer(records, settings).model
        prompt = self._prompts.render("digest", model=model, **inputs)
        call = ModelCall(
            model_ref=model,
            system=prompt.text,
            messages=prompt.messages(),
            prompts=(prompt,),
            purpose=SpendPurpose.REVIEW,
            job_id=records.job.id,
        )
        headline = came_of_it(sheet.left)
        answer = await self._models.structured(call, DigestAnswer)
        first = await asyncio.to_thread(what_stands, answer, sheet, headline)
        if not first.faults:
            return first
        again = [
            *call.messages,
            {"role": "assistant", "content": answer.model_dump_json()},
            {
                "role": "user",
                "content": "This does not stand yet:\n"
                + "\n".join(f"- {each}" for each in first.faults)
                + "\nGive the whole answer again with this put right.",
            },
        ]
        try:
            answer = await self._models.structured(replace(call, messages=again), DigestAnswer)
        except DobbyError:
            return first
        second = await asyncio.to_thread(what_stands, answer, sheet, headline)
        return second if len(second.faults) <= len(first.faults) else first

    async def _files(self, records: JobRecords) -> tuple[list[ShownFile], dict[str, str]]:
        """With their titles, by id."""
        files, titles = [], {}
        for row in records.deliverables:
            if version := records.version(row):
                data = await self._blobs.get(version.sha256)
                sha = version.text_sha256
                words = await self._blobs.get_text(sha) if sha else ""
                files.append(await asyncio.to_thread(shown_file, version, row, data, words))
                titles[row.id] = row.title
        return files, titles


def _is_to_be_worded(left: LeftOpen, cause: Cause) -> bool:
    if cause.state in _WORDED_BY_CODE:
        return False
    return decided_before(left, covers_of_cause(left, cause)) is None


def _inputs(
    left: LeftOpen, causes: dict[str, Cause], files: list[ShownFile], titles: dict[str, str]
) -> dict[str, str]:
    records = left.records
    places = [each for cause in causes.values() for each in spots_of(cause)]
    room = _MOST_WORK // max(1, len(files))
    guesses = open_guesses(
        records.clauses, records.questions, records.claims, records.evidence, records.material
    )
    return {
        "request": records.job.request,
        "brief": "\n".join(f"{each.number}. {each.text}" for each in records.active_clauses),
        "work": "\n\n".join(
            f"=== {titles[file.id]}\n"
            + excerpt(
                file.text, [e.words or e.cells for e in places if e.deliverable_id == file.id], room
            )
            for file in files
        ),
        "causes": "\n".join(_finding(name, each) for name, each in causes.items()),
        "sources": _sources(records, list(causes.values())),
        "guesses": "\n".join(f"- {each.text}" for each in guesses),
    }


def _finding(name: str, cause: Cause) -> str:
    asked = "" if cause.may_move else " (to be asked)"
    lines = [f"{name}{asked}"]
    for check in cause.checks:
        found = gap([check])
        lines.append(f"- {found.finding} It is closed when {found.resolution}.")
        if check.subject.clause:
            lines.append(f"  The brief: {check.subject.clause.text}")
        if reason := why_left(check):
            lines.append(f"  Left as it is, because: {reason}")
    lines += [f"  In the work: {_name(each)}" for each in spots_of(cause) if _name(each)]
    return "\n".join(lines)


def _name(spot: Spot) -> str:
    return spot.words or spot.cells or spot.part


def _sources(records: JobRecords, causes: list[Cause]) -> str:
    """What stands behind the statements, those of the findings first."""
    about = {number for each in causes for number in claims_of(each)}
    lines = []
    for conflict in records.conflicts:
        said = "; ".join(f"{each['value']} {each.get('note') or ''}" for each in conflict.positions)
        lines.append(f"Sources differ. {conflict.summary} {said}")
    for claim in sorted(records.claims, key=lambda each: (each.number not in about, each.number)):
        lines.append(f"[c{claim.number}] {claim.text} {claim.working}".strip())
        for row in records.evidence.get(claim.id, ()):
            source = records.source(row.source_id)
            lines.append(f"  {source.title if source else 'A source'}: “{row.quote}”")
    kept, room = [], _MOST_SOURCES
    for line in lines:
        room -= len(line)
        if room < 0:
            break
        kept.append(line)
    return "\n".join(kept)
