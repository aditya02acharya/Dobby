"""What a search gives. "Found nothing" and "could not look" are different answers."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum


class SearchStatus(StrEnum):
    OK = "ok"
    EMPTY = "empty"  # a provider looked, and nothing fits
    FAILED = "failed"  # nobody could look


@dataclass(frozen=True)
class SearchHit:
    """A lead and not yet a source: it can be cited only after it has been opened."""

    url: str
    title: str
    snippet: str = ""
    published_at: datetime | None = None  # as the provider says; None: not stated


@dataclass(frozen=True)
class ProviderError:
    provider: str
    message: str


@dataclass(frozen=True)
class Dropped:
    """How many results the job's limits ruled out."""

    published_later: int = 0  # than `as_of`
    too_old: int = 0
    other_sites: int = 0

    @property
    def total(self) -> int:
        return self.published_later + self.too_old + self.other_sites


@dataclass(frozen=True)
class SearchResult:
    query: str
    status: SearchStatus
    hits: Sequence[SearchHit] = ()
    provider: str = ""  # the one that answered
    errors: Sequence[ProviderError] = ()  # also those of providers tried before it
    dropped: Dropped = Dropped()
    undated: int = 0  # hits without a date, counted only when a limit on dates applies

    @property
    def note(self) -> str:
        """What a reader of the hits must know, in sentences. "" when there is nothing."""
        sentences = []
        if self.status == SearchStatus.FAILED:
            sentences.append(
                "The search could not be carried out. This does not mean that nothing exists."
            )
        elif self.status == SearchStatus.EMPTY and not self.dropped.total:
            sentences.append("The search worked and found nothing.")
        reasons = [
            f"{count} {reason}"
            for count, reason in (
                (self.dropped.published_later, "published after the date this job is limited to"),
                (self.dropped.too_old, "older than this job accepts"),
                (self.dropped.other_sites, "on sites this job may not use"),
            )
            if count
        ]
        if reasons:
            sentences.append(f"Results left out: {', '.join(reasons)}.")
        if self.undated:
            sentences.append(
                f"{self.undated} of the results state no date, so whether they fit this job's "
                "limit on dates is not known."
            )
        sentences += [f"{error.provider}: {error.message}" for error in self.errors]
        return " ".join(sentences)
