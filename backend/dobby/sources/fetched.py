"""What became of an attempt to read an address."""

from dataclasses import dataclass, field
from enum import StrEnum


class FetchOutcome(StrEnum):
    OK = "ok"
    REFUSED_BY_LIMITS = "refused_by_limits"  # supplied documents only, a domain rule or a date
    BAD_ADDRESS = "bad_address"  # not an http(s) URL that we can use
    PRIVATE_ADDRESS = "private_address"  # leads into a private network
    DISALLOWED_BY_SITE = "disallowed_by_site"  # robots.txt
    NOT_FOUND = "not_found"  # 404 or 410: the page is not there, which is an answer
    DENIED = "denied"  # sign-in, payment or a bot check
    RATE_LIMITED = "rate_limited"
    UNREACHABLE = "unreachable"  # no such name, no connection, bad certificate, server error
    TIMED_OUT = "timed_out"
    TOO_LARGE = "too_large"
    UNSUPPORTED = "unsupported"  # video, archives and other content without text
    NEEDS_A_PERSON = "needs_a_person"  # an address the agent made up after reading private material


@dataclass(frozen=True)
class Fetched:
    """`message` says what happened, for the model and for people. It is empty when `ok`."""

    outcome: FetchOutcome
    url: str  # as asked for
    final_url: str  # after redirects
    message: str = ""
    status_code: int | None = None
    media_type: str = ""
    charset: str = ""
    data: bytes = field(default=b"", repr=False)
    private: bool = False  # from a host inside the network, which strangers cannot read
    retry_after: float | None = None  # seconds, when the site said so

    @property
    def ok(self) -> bool:
        return self.outcome == FetchOutcome.OK

    @property
    def looked(self) -> bool:
        """Whether this says something about the page itself: it was read, or it is not there."""
        return self.outcome in {FetchOutcome.OK, FetchOutcome.NOT_FOUND}


class FetchStopped(Exception):
    """Ends an attempt with an outcome other than `ok`."""

    def __init__(
        self,
        outcome: FetchOutcome,
        message: str,
        *,
        status_code: int | None = None,
        retry_after: float | None = None,
    ) -> None:
        super().__init__(message)
        self.outcome = outcome
        self.message = message
        self.status_code = status_code
        self.retry_after = retry_after
