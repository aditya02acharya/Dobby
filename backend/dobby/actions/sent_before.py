"""What a job has already done outside that a new action repeats, or comes close to.

It is worked out from the stored bytes each time, for the person who decides.
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime, tzinfo

from dobby.store.tables import ActionRow

from .addresses import is_email, places
from .figures import OPENS_A_PAGE
from .proposal import gets_it_again, has_same_effect, without_once_more

_NAMED = 3


@dataclass(frozen=True)
class SentBefore:
    """The actions that have happened, compared with one that is to happen."""

    row: ActionRow
    again: Sequence[ActionRow] = ()  # with the same content, to all or some of the same places
    near: Sequence[ActionRow] = ()  # to the same place, with other content
    others: Sequence[ActionRow] = ()

    @classmethod
    def of(cls, row: ActionRow, done: Sequence[ActionRow]) -> SentBefore:
        done = sorted(done, key=_done_at)
        if row.tool == OPENS_A_PAGE:  # reading a page twice harms nobody
            return cls(row, others=done)
        again = [other for other in done if gets_it_again(other, row.canonical)]
        near = [other for other in done if other not in again and _shared(row, other)]
        others = [other for other in done if other not in again and other not in near]
        return cls(row, again, near, others)

    def lines(self, now: datetime, zone: tzinfo) -> list[str]:
        """What a person has to know before they say yes to this one."""
        lines = []
        whole = [other for other in self.again if has_same_effect(other, self.row.canonical)]
        if whole:
            when = _moment(whole[0], now, zone)
            lines.append(f"Exactly this was already done on {when}. This would do it once more.")
        elif self.again:
            first = self.again[0]
            to = _named(gets_it_again(first, self.row.canonical).values())
            when = _moment(first, now, zone)
            lines.append(f"This job has already sent exactly this to {to} on {when}.")
        if self.near:
            last = self.near[-1]
            to, when = _named(_shared(self.row, last)), _moment(last, now, zone)
            sent = (
                f"something to {to} on {when}"
                if len(self.near) == 1
                else f"{len(self.near)} things to {to}, the last on {when}"
            )
            lines.append(f"This job has already sent {sent}: {last.title}.")
        return lines

    def elsewhere(self) -> list[str]:
        if not self.others:
            return []
        other = "other " if self.again or self.near else ""
        many = len(self.others)
        count = f"one {other}action" if many == 1 else f"{many} {other}actions"
        places = ", ".join(dict.fromkeys(each.destination for each in self.others[-_NAMED:]))
        return [f"This job has already carried out {count} outside, last to {places}."]


def day(at: datetime, now: datetime) -> str:
    return f"{at:%-d %B}" if at.year == now.year else f"{at:%-d %B %Y}"


def _moment(row: ActionRow, now: datetime, zone: tzinfo) -> str:
    at = _done_at(row).astimezone(zone)
    return f"{day(at, now.astimezone(zone))}, {at:%H:%M}"


def _done_at(row: ActionRow) -> datetime:
    return row.finished_at or row.proposed_at


def _shared(row: ActionRow, other: ActionRow) -> list[str]:
    """Where both go: the addresses that two emails share, or one place for one kind of thing."""
    reached, here = places(other.destination), places(row.destination)
    shared = [each for key, each in here.items() if key in reached]
    is_same_kind = without_once_more(row.title) == without_once_more(other.title)
    return shared if is_same_kind or is_email(row.destination) else []


def _named(where: Iterable[str]) -> str:
    named = list(where)
    more = len(named) - _NAMED
    return ", ".join(named[:_NAMED]) + (f" and {more} more" if more > 0 else "")
