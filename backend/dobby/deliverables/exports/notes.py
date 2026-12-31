"""Turns citation markers into numbered notes that stand on their own.

A reader who only has the file must still be able to see what each statement rests on: the source
with its date, place and link, the words quoted, how a figure was calculated, and which statements
are the writer's own conclusions. Notes are numbered in the order the reader meets them.
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, tzinfo

from dobby.contract import ClaimKind, Located, SourceKind, Support
from dobby.evidence.records import ClaimRecord
from dobby.store.tables import EvidenceRow, SourceRow

from .markup import readable, safe_url

_LONGEST_QUOTE = 320
_LONGEST_ADDRESS = 60
_DOUBTS = {
    Support.PARTIAL: "The source supports this only in part.",
    Support.OVERSTATED: "The source says less than this.",
    Support.INSUFFICIENT: "The source does not show this.",
    Support.CONTRADICTED: "The source contradicts this.",
}


@dataclass(frozen=True)
class NotePart:
    text: str
    url: str = ""
    italic: bool = False


@dataclass(frozen=True)
class Note:
    number: int
    claim_number: int
    parts: list[NotePart]
    source_numbers: list[int]  # of the job's sources
    label: str = ""  # for the short line under a slide or chart: "Title, publisher, 2026"
    url: str = ""

    @property
    def text(self) -> str:
        return "".join(part.text for part in self.parts)

    @property
    def text_with_address(self) -> str:
        """For places where a link cannot be opened, such as speaker notes."""
        shown = not self.url or _address(self.url) in self.text
        return self.text if shown else f"{self.text} {self.url}"


@dataclass
class SourceNotes:
    """Hands out note numbers while a document is written, and holds the notes used so far."""

    claims: Mapping[int, ClaimRecord]
    sources: Mapping[str, SourceRow]
    files: Mapping[str, str] = field(default_factory=dict)  # names of the material, by letter
    zone: tzinfo = UTC  # the reader's: "read 3 May" is a day on their calendar
    used: list[Note] = field(default_factory=list)
    _numbers: dict[int, int] = field(default_factory=dict)
    _first_seen: dict[str, int] = field(default_factory=dict)  # source id to note number

    def number(self, claim_number: int) -> int:
        """The note of this claim. The same claim keeps the same number."""
        if claim_number not in self._numbers:
            number = len(self.used) + 1
            self._numbers[claim_number] = number
            self.used.append(self._note(number, claim_number))
        return self._numbers[claim_number]

    def note(self, claim_number: int) -> Note:
        return self.used[self.number(claim_number) - 1]

    def _note(self, number: int, claim_number: int) -> Note:
        claim = self.claims.get(claim_number)
        if claim is None:
            return Note(number, claim_number, [NotePart("No source was recorded for this.")], [])
        parts = [NotePart(lead)] if (lead := self._lead(claim)) else []
        passages = [*_located(claim), *(e for c in self._inputs(claim) for e in _located(c))]
        shown: list[SourceRow] = []
        for index, passage in enumerate(passages):
            source = self.sources[passage.source_id]
            if index or parts:
                parts.append(NotePart(" "))
            parts += self._passage(number, source, passage, again=source in shown)
            shown.append(source)
        doubts = list(
            dict.fromkeys(_DOUBTS[e.support] for e in claim.evidence if e.support in _DOUBTS)
        )
        if any(each.located is Located.NOT_FOUND for each in claim.evidence):
            doubts.append("A quotation for this was not found in its source.")
        if not parts and not doubts:
            doubts.append("No source was recorded for this.")
        for doubt in doubts:
            parts += [NotePart(" ")] if parts else []
            parts.append(NotePart(doubt, italic=True))
        return Note(
            number,
            claim_number,
            [replace(part, text=readable(part.text)) for part in parts],
            list(dict.fromkeys(source.number for source in shown)),
            label=readable(self._label(claim, shown)),
            url=next((url for source in shown if (url := safe_url(source.url or ""))), ""),
        )

    def _lead(self, claim: ClaimRecord) -> str:
        row = claim.row
        based_on = self._based_on(claim)
        match row.kind:
            case ClaimKind.CALCULATION:
                read = [self.files[each] for each in row.guesses if each in self.files]
                out_of = f" from {', '.join(read)}" if read else ""
                return f"Calculated{out_of}: {row.working.rstrip('.')}.{based_on}"
            case ClaimKind.INTERPRETATION:
                how = f" {row.working.rstrip('.')}." if row.working else ""
                return f"Our own conclusion.{how}{based_on}"
            case ClaimKind.ESTIMATE:
                how = f": {row.working.rstrip('.')}" if row.working else ""
                return f"Estimate{how}.{based_on}"
            case ClaimKind.UNKNOWN:
                how = f" What would settle it: {row.working.rstrip('.')}." if row.working else ""
                return f"Open question: no source settles this.{how}"
        return ""

    def _based_on(self, claim: ClaimRecord) -> str:
        """Refers to notes the reader has already met instead of repeating them."""
        numbers = [
            self._numbers[each.row.number]
            for each in self._behind(claim)
            if each.row.number in self._numbers
        ]
        if not numbers:
            return ""
        listed = " and ".join(filter(None, [", ".join(map(str, numbers[:-1])), str(numbers[-1])]))
        return f" From note{'s' if len(numbers) > 1 else ''} {listed}."

    def _inputs(self, claim: ClaimRecord) -> list[ClaimRecord]:
        """Claims this one follows from that have no note of their own so far."""
        return [each for each in self._behind(claim) if each.row.number not in self._numbers]

    def _behind(self, claim: ClaimRecord) -> list[ClaimRecord]:
        by_id = {each.row.id: each for each in self.claims.values()}
        return [by_id[each] for each in claim.row.input_ids if each in by_id]

    def _passage(
        self, number: int, source: SourceRow, passage: EvidenceRow, *, again: bool
    ) -> Iterable[NotePart]:
        """In full at the first mention, later by its title and the note that has the rest."""
        url = safe_url(source.url or "")
        yield NotePart(source.title, url=url, italic=True)
        first = self._first_seen.setdefault(source.id, number)
        # The first heading of a file is often its title.
        details = [passage.locator] if passage.locator not in ("", source.title) else []
        if first == number and not again:
            details = [*_particulars(source, self.zone), *details]
        elif first != number:
            details.append(f"see note {first}")
        yield NotePart("".join(f", {detail}" for detail in details))
        if url and first == number and not again:
            yield NotePart(", ")
            yield NotePart(_address(url), url=url)  # for those who read on paper
        yield NotePart(".")
        yield NotePart(f" “{_quote(passage.quote)}”")

    def _label(self, claim: ClaimRecord, shown: list[SourceRow]) -> str:
        names = list(dict.fromkeys(_short(source) for source in shown))
        prefix = {
            ClaimKind.CALCULATION: "own calculation",
            ClaimKind.INTERPRETATION: "own conclusion",
            ClaimKind.ESTIMATE: "estimate",
            ClaimKind.UNKNOWN: "not settled by any source",
        }.get(claim.row.kind)
        if prefix and names:
            return f"{prefix} from {'; '.join(names)}"
        return prefix or "; ".join(names) or "no source recorded"


def _located(claim: ClaimRecord) -> list[EvidenceRow]:
    return [each for each in claim.evidence if each.located is not Located.NOT_FOUND]


def _particulars(source: SourceRow, zone: tzinfo) -> Iterable[str]:
    if source.author:
        yield source.author
    if source.publisher and source.publisher.casefold() not in source.title.casefold():
        yield source.publisher
    if source.published_at:
        yield day(source.published_at)
    if source.version:
        yield source.version
    if source.kind is SourceKind.WEB:
        yield f"read {day(source.retrieved_at.astimezone(zone))}"
    elif source.kind is SourceKind.PERSON:
        yield f"told to us {day(source.retrieved_at.astimezone(zone))}"


def _short(source: SourceRow) -> str:
    year = f", {source.published_at.year}" if source.published_at else ""
    publisher = source.publisher
    if publisher and publisher.casefold() not in source.title.casefold():
        return f"{source.title}, {publisher}{year}"
    return f"{source.title}{year}"


def _address(url: str) -> str:
    plain = url.removeprefix("https://").removeprefix("http://").rstrip("/")
    return plain if len(plain) <= _LONGEST_ADDRESS else f"{plain[:_LONGEST_ADDRESS]}…"


def _quote(text: str) -> str:
    text = " ".join(text.split())
    if len(text) <= _LONGEST_QUOTE:
        return text
    return f"{text[:_LONGEST_QUOTE].rsplit(' ', 1)[0]} …"


def day(moment: datetime) -> str:
    return f"{moment.day} {moment:%B %Y}"
