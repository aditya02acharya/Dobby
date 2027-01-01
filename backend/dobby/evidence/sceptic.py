"""Looks through everything the job read for passages that speak against its claims.

A reviewer that only sees the cited passage cannot notice that another source disagrees. This pass
costs more, so it is for claims that matter or that the first reviewer was not sure about.
"""

import asyncio
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from dobby.contract import ConflictPosition, SpendPurpose, Support
from dobby.core.errors import DobbyError
from dobby.gateway.client import ModelClient
from dobby.gateway.types import ModelCall
from dobby.prompts.registry import Prompts
from dobby.prompts.schemas import Challenge, Challenges
from dobby.store.tables import EvidenceRow, SourceRow

from .conflicts import Conflicts
from .locate import SearchableText, locate_words

_CLAIMS_AT_ONCE = 12
_MOST_SOURCES = 8  # besides the cited ones
_LONGEST_TEXT = 24_000  # characters of one source shown in one call
_WINDOW = 1_200  # around each place in a longer source that mentions a claim's subject
_TERM = re.compile(r"\w{5,}|\d[\d.,]*\d|\d+")


@dataclass(frozen=True)
class Suspect:
    """A claim worth challenging, in the words of the deliverable."""

    number: int
    words: str
    evidence: Sequence[EvidenceRow]  # passages the first reviewer accepted at least in part

    @property
    def source_ids(self) -> set[str]:
        return {each.source_id for each in self.evidence}


@dataclass
class Objections:
    weaker: dict[str, tuple[Support, str]] = field(default_factory=dict)  # by evidence id
    conflicts: int = 0
    errors: int = 0
    unasked: set[int] = field(default_factory=set)  # claims in a call that failed


class Sceptic:
    def __init__(self, prompts: Prompts, models: ModelClient, conflicts: Conflicts) -> None:
        self._prompts = prompts
        self._models = models
        self._conflicts = conflicts

    async def challenge(
        self,
        job_id: str,
        model_ref: str,
        suspects: Sequence[Suspect],
        sources: Mapping[str, tuple[SourceRow, str]],
    ) -> Objections:
        """`sources` are all the job has read, by id. Spending limits are the caller's to catch."""
        found = Objections()
        for source_id, group in await asyncio.to_thread(_pairings, suspects, sources):
            source, text = sources[source_id]
            try:
                challenges = await self._ask(job_id, model_ref, group, source, text)
            except DobbyError as error:
                if error.status in (403, 409):  # a limit or a permission: asking on is pointless
                    raise
                found.errors += 1
                found.unasked |= {suspect.number for suspect in group}
                continue
            await self._take_in(job_id, found, challenges, group, source, text, sources)
        return found

    async def _ask(
        self, job_id: str, model_ref: str, group: Sequence[Suspect], source: SourceRow, text: str
    ) -> list[Challenge]:
        terms = _terms(" ".join(suspect.words for suspect in group))
        prompt = self._prompts.render(
            "sceptic",
            model=model_ref,
            claims="\n".join(f"{suspect.number}. {suspect.words}" for suspect in group),
            source=describe(source),
            text=await asyncio.to_thread(_relevant_parts, text, terms),
        )
        call = ModelCall(
            model_ref=model_ref,
            system=prompt.text,
            messages=prompt.messages(),
            prompts=(prompt,),
            purpose=SpendPurpose.REVIEW,
            job_id=job_id,
        )
        return (await self._models.structured(call, Challenges)).challenges

    async def _take_in(
        self,
        job_id: str,
        found: Objections,
        challenges: Sequence[Challenge],
        group: Sequence[Suspect],
        source: SourceRow,
        text: str,
        sources: Mapping[str, tuple[SourceRow, str]],
    ) -> None:
        """Only what the source really says counts. An invented quote challenges nothing."""
        searchable = SearchableText(text)
        for challenge in challenges:
            suspect = next((each for each in group if each.number == challenge.claim), None)
            match = await asyncio.to_thread(locate_words, searchable, challenge.quote)
            if suspect is None or match is None:
                continue
            quote = " ".join(text[match.start : match.end].split())
            cited = [each for each in suspect.evidence if each.source_id == source.id]
            if cited:
                verdict = _VERDICTS[challenge.kind]
                note = f"{challenge.why} The same source says: “{quote}”"
                found.weaker |= {each.id: (verdict, note) for each in cited}
                continue
            await self._conflicts.record(
                job_id,
                _summary(suspect, source, challenge),
                _positions(suspect, source, quote, challenge, sources),
                by="engine",
                claim_numbers=[suspect.number],
            )
            found.conflicts += 1


_VERDICTS = {
    "contradicts": Support.CONTRADICTED,
    "qualifies": Support.OVERSTATED,
    "other_question": Support.OVERSTATED,  # the statement does not say which of the two it answers
}
_VERBS = {
    "contradicts": "contradicts this statement",
    "qualifies": "limits this statement",
    "other_question": "answers another question than this statement",
}


def describe(source: SourceRow) -> str:
    """A source as a reviewer sees it: who says it and when, which decides what it can support."""
    published = source.published_at.date().isoformat() if source.published_at else ""
    parts = (source.title, source.author, source.publisher, source.version, published)
    return ", ".join(part for part in parts if part)


def _summary(suspect: Suspect, source: SourceRow, challenge: Challenge) -> str:
    return f"“{source.title}” {_VERBS[challenge.kind]}: {suspect.words}"


def _positions(
    suspect: Suspect,
    source: SourceRow,
    quote: str,
    challenge: Challenge,
    sources: Mapping[str, tuple[SourceRow, str]],
) -> list[ConflictPosition]:
    ours = [
        ConflictPosition(
            value=" ".join(each.quote.split()),
            source_id=each.source_id,
            note=describe(sources[each.source_id][0]),
        )
        for each in suspect.evidence
    ]
    note = f"{challenge.says}: {challenge.why}" if challenge.says else challenge.why
    theirs = ConflictPosition(value=quote, source_id=source.id, note=note)
    return [*ours, theirs]


def _pairings(
    suspects: Sequence[Suspect], sources: Mapping[str, tuple[SourceRow, str]]
) -> list[tuple[str, list[Suspect]]]:
    """Which claims to hold against which source: the cited ones, then those closest in subject."""
    # A short claim shares few words with a source that disagrees. Its passages share more.
    wanted = {
        suspect.number: _terms(
            " ".join([suspect.words, *(each.quote for each in suspect.evidence)])
        )
        for suspect in suspects
    }
    subjects = {source_id: _terms(text) for source_id, (_, text) in sources.items()}
    scores = {
        source_id: {number: len(terms & subject) for number, terms in wanted.items()}
        for source_id, subject in subjects.items()
    }
    cited = {source_id for suspect in suspects for source_id in suspect.source_ids}
    others = sorted(
        (source_id for source_id in sources if source_id not in cited),
        key=lambda source_id: -max(scores[source_id].values(), default=0),
    )
    pairings = []
    for source_id in [*(each for each in sources if each in cited), *others[:_MOST_SOURCES]]:
        related = [
            suspect
            for suspect in suspects
            if source_id in suspect.source_ids or scores[source_id][suspect.number] >= 2
        ]
        pairings += [
            (source_id, related[start : start + _CLAIMS_AT_ONCE])
            for start in range(0, len(related), _CLAIMS_AT_ONCE)
        ]
    return pairings


def _terms(text: str) -> set[str]:
    return {match.group().casefold().strip(".,") for match in _TERM.finditer(text)}


def _relevant_parts(text: str, terms: set[str]) -> str:
    """The whole source when it is short, otherwise the parts that share the most words."""
    if len(text) <= _LONGEST_TEXT:
        return text
    windows = [(start, text[start : start + _WINDOW]) for start in range(0, len(text), _WINDOW)]
    ranked = sorted(windows, key=lambda window: -len(_terms(window[1]) & terms))
    chosen = sorted(ranked[: _LONGEST_TEXT // _WINDOW])
    parts, previous = [], -_WINDOW
    for start, window in chosen:
        parts.append(window if start == previous + _WINDOW else f"\n[…]\n{window}")
        previous = start
    return "".join(parts)
