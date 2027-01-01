"""What a model wrote about an ended job, held against the records.

It may join, order and phrase, and say that something needs a choice. A part that does not stand
the test is left out here, and code writes it instead, so nothing can go missing.
"""

import re
import unicodedata
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date

from dobby.contract import Act, Ask, Digest, LookAt, ReadyAnswer, Shows, Spot, StillToDo
from dobby.evidence.figures import dates
from dobby.evidence.stated import Material
from dobby.evidence.working import is_worked_out
from dobby.prompts.schemas import AnswerDraft, AskDraft, CorrectionDraft, DigestAnswer, LookDraft

from .causes import Cause, State, claims_of, overlap
from .fallback import covers_of_cause, does_of, entry, with_earlier
from .gaps import plain_finding
from .left_open import LeftOpen
from .questions import ask, lines_of, passages_of, spots_of
from .spots import ShownFile

_LONG = 3_000  # characters
_BEGINNING = 600  # characters of a file that everybody reads
_MOST_LOOKS = 3
_MOST_ANSWERS = 4
_HEADING = re.compile(r"^#{1,6} .*$", re.MULTILINE)
_WITHOUT_SPACES = ("CJK", "HIRAGANA", "KATAKANA", "THAI", "LAO", "KHMER", "MYANMAR", "TIBETAN")


@dataclass(frozen=True)
class Sheet:
    """What the model was given. `causes` by the name that it knows them by."""

    left: LeftOpen
    causes: dict[str, Cause]
    files: Sequence[ShownFile]
    known: Material  # everything that a figure or a date may come from

    @property
    def is_long(self) -> bool:
        return is_long(self.files)


def is_long(files: Iterable[ShownFile]) -> bool:
    """What is shorter is seen whole."""
    return sum(len(each.text) for each in files) >= _LONG


@dataclass
class Stands:
    digest: Digest
    faults: list[str] = field(default_factory=list)  # in words that the model can act on


class _Fault(Exception):
    pass


def what_stands(answer: DigestAnswer, sheet: Sheet, came_of_it: str) -> Stands:
    """`came_of_it` is what code has to say about it. What holds whatever is decided comes first."""
    test = _Test(sheet)
    asks = test.all("Question", answer.asks, test.ask)
    entries = test.all("Correction", answer.corrections, test.entry)
    if missing := sheet.causes.keys() - test.used:
        test.faults.append(f"{', '.join(sorted(missing))} is in no question and no correction.")
    test.said += [spot for part in (*asks, *entries) for spot in part.spots]
    looks = test.all("Place", answer.looks[:_MOST_LOOKS] if sheet.is_long else [], test.look)
    holds = test.all("holds", [answer] if answer.holds and sheet.causes else [], test.holds)
    return Stands(
        Digest(
            asks=asks,
            still_to_do=entries,
            look_at=[each for each in looks if each is not None],
            came_of_it=holds[0] if holds else came_of_it,
        ),
        test.faults,
    )


class _Test:
    def __init__(self, sheet: Sheet) -> None:
        self.sheet = sheet
        self.used: set[str] = set()  # names of causes
        self.covered: set[str] = set()
        self.faults: list[str] = []
        self.said: list[Spot] = []  # places that something is said about already
        self.undecided: list[tuple[list[Spot], set[int]]] = []  # where a question is open

    def all[Draft, Part](
        self, what: str, drafts: Iterable[Draft], make: Callable[[Draft], Part]
    ) -> list[Part]:
        parts = []
        for number, draft in enumerate(drafts, start=1):
            try:
                parts.append(make(draft))
            except _Fault as fault:
                self.faults.append(f"{what} {number}: {fault}")
        return parts

    # --- Questions ------------------------------------------------------------------------------

    def ask(self, draft: AskDraft) -> Ask:
        names, cause = self._cause(draft.causes)
        question = self._said("question", draft.question, 80)
        look_for = self._said("look_for", draft.look_for, 180, may_be_empty=True)
        spots = self._spots(draft.where) or spots_of(cause)
        answers = [self._answer(each, spots) for each in draft.answers]
        for each in answers[1:]:
            each.reason = ""  # only the first is the choice of Dobby
        self._require_a_choice(draft, cause, answers, look_for)
        self.used |= names
        self.undecided.append((spots, claims_of(cause)))
        made = ask(
            self.sheet.left,
            self._covers(cause),
            question,
            look_for=look_for,
            answers=answers,
            only_they_have_it=draft.only_they_have_it,
            spots=spots,
            passages=passages_of(self.sheet.left, cause),
            clause_ids=lines_of(cause),
        )
        return with_earlier(self.sheet.left, made)

    def _require_a_choice(
        self, draft: AskDraft, cause: Cause, answers: Sequence[ReadyAnswer], look_for: str
    ) -> None:
        if draft.only_they_have_it:
            if answers:
                raise _Fault("where only the person has what is missing, there are no answers.")
            return
        if not 2 <= len(answers) <= _MOST_ANSWERS:
            raise _Fault("a question has two to four answers, or only_they_have_it.")
        if len({each.label.casefold() for each in answers}) < len(answers):
            raise _Fault("two answers have the same label.")
        changing = [each for each in answers if each.act != Act.SETTLE]
        if cause.state == State.FAILED and len(changing) < 2:  # otherwise Dobby puts it right
            raise _Fault("there is one way to put it right, so it is a correction.")
        if len(changing) == len(answers) and not look_for:
            raise _Fault("no answer leaves the work as it is, and look_for does not say why.")

    def _answer(self, draft: AnswerDraft, spots: list[Spot]) -> ReadyAnswer:
        """Adds the places that it would change to `spots`."""
        act, known = Act(draft.act), self._worked_out(draft.working)
        if act == Act.SETTLE and (draft.does or draft.replaces):
            raise _Fault(f"“{draft.label}” changes something, so it does not settle anything.")
        if act == Act.CHANGE and not draft.does:
            raise _Fault(f"“{draft.label}” does not say what has to be done.")
        if act == Act.PROPOSE and not self.sheet.left.records.abandoned_actions:
            raise _Fault(f"“{draft.label}” would send something that nobody has prepared.")
        shows = []
        if draft.replaces and act == Act.CHANGE:
            spot = self._spot(draft.replaces)
            if spot not in spots:
                spots.append(spot)
            shows = [Shows(spot=spots.index(spot), becomes=draft.says)]
        return ReadyAnswer(
            label=self._said("label", draft.label, 30, known),
            follows=self._said("follows", draft.follows, 80, known),
            act=act,
            does=self._said("does", draft.does, 300, known, may_be_empty=True),
            says=self._said("says", draft.says, 110, known, may_be_empty=True),
            shows=shows,
            reason=self._said("reason", draft.reason, 70, known, may_be_empty=True),
        )

    # --- What Dobby puts right ------------------------------------------------------------------

    def entry(self, draft: CorrectionDraft) -> StillToDo:
        names, cause = self._cause(draft.causes)
        if any(not self.sheet.causes[each].may_move for each in names):
            raise _Fault("this finding is to be asked.")
        called = [self._said("names", each, 40) for each in draft.names]
        if not called:
            raise _Fault("names is empty.")
        spots = [*self._spots(draft.where), *spots_of(cause)]
        does, note = self._said("does", draft.does, 300), self._said("note", draft.note, 200)
        if self._hangs_on_a_question(cause, spots):
            does, note = does_of(cause), plain_finding(cause.checks[0])
        self.used |= names
        return entry(
            self.sheet.left,
            self._covers(cause),
            called,
            does,
            note=note,
            spots=list({each.model_dump_json(): each for each in spots}.values()),
            clause_ids=lines_of(cause),
        )

    def _hangs_on_a_question(self, cause: Cause, spots: Sequence[Spot]) -> bool:
        """Then no right value can be said yet."""
        mine = claims_of(cause)
        return any(
            mine & claims or any(overlap(each, other) for each in spots for other in places)
            for places, claims in self.undecided
        )

    # --- Good work ------------------------------------------------------------------------------

    def look(self, draft: LookDraft) -> LookAt | None:
        """None for a place that says nothing new. That is no fault to repeat the question for."""
        known = self._worked_out(draft.working)
        spot = self._spot(draft.where)
        made = LookAt(
            head=self._said("head", draft.head, 50, known),
            short=self._said("short", draft.short, 110, known, may_be_empty=True),
            note=self._said("note", draft.note, 200, known, may_be_empty=True),
            act_by=_day(draft.by, f"{draft.where}\n{draft.working}"),
            spot=spot,
        )
        if self._is_at_the_beginning(draft.where) or any(overlap(spot, o) for o in self.said):
            return None
        self.said.append(spot)
        return made

    def _is_at_the_beginning(self, words: str) -> bool:
        for file in self.sheet.files:
            if place := file.find(words)[1]:
                headings = [each.start() for each in _HEADING.finditer(file.text)]
                second = headings[1] if len(headings) > 1 else 0
                return place[0] < max(_BEGINNING, second)
        return False

    def holds(self, answer: DigestAnswer) -> str:
        sentence, spot = self._said("holds", answer.holds, 90), self._spot(answer.rests_on)
        behind = {
            claim.number
            for claim in self.sheet.left.records.claims
            if f"[^c{claim.number}]" in answer.rests_on
        }
        for cause in self.sheet.left.causes:  # also those that code words
            if behind & claims_of(cause) or any(overlap(spot, each) for each in spots_of(cause)):
                raise _Fault("it rests on something that a finding is about.")
        return sentence

    # --- For all of them ------------------------------------------------------------------------

    def _cause(self, names: Sequence[str]) -> tuple[set[str], Cause]:
        """All that one part is about, as one. Each counts once."""
        wanted = {name.strip().upper() for name in names}
        if not wanted or wanted - self.sheet.causes.keys():
            raise _Fault(f"there is no finding named {', '.join(names) or 'so'}.")
        if again := wanted & self.used:
            raise _Fault(f"{', '.join(sorted(again))} was used before.")
        found = [self.sheet.causes[each] for each in sorted(wanted)]
        heaviest = next((each.state for each in found if each.state != State.FAILED), State.FAILED)
        return wanted, Cause(heaviest, tuple(check for each in found for check in each.checks))

    def _covers(self, cause: Cause) -> list[str]:
        covers = covers_of_cause(self.sheet.left, cause, self.covered)
        self.covered |= set(covers)
        return covers

    def _spots(self, where: Sequence[str]) -> list[Spot]:
        return [self._spot(each) for each in where if each.strip()]

    def _spot(self, words: str) -> Spot:
        for file in self.sheet.files:
            if words.strip() and (spot := file.find(words)[0]):
                return spot
        raise _Fault(f"these words are not in the work: “{words[:200]}”")

    def _worked_out(self, working: str) -> str:
        """The result of a sum counts as known once code has done the sum."""
        if working and not is_worked_out(working, self.sheet.known.figures):
            raise _Fault(f"this does not add up, or starts from other figures: {working[:200]}")
        return working

    def _said(
        self, name: str, text: str, most: int, worked_out: str = "", *, may_be_empty: bool = False
    ) -> str:
        text = " ".join(text.split())
        if not text and not may_be_empty:
            raise _Fault(f"{name} is empty.")
        if len(text) > (most // 2 if _is_without_spaces(text) else most):
            raise _Fault(f"{name} is too long: “{text[:60]}”")
        if not self.sheet.known.states(text, worked_out):
            raise _Fault(f"a figure or date in {name} is in nothing you were given: “{text}”")
        return text


def _day(said: str, there: str) -> date | None:
    """The day that they name, if code reads the same one in the place itself."""
    wanted = [reading for each in dates(said) for reading in each.readings if all(reading)]
    read = {reading for each in dates(there) for reading in each.readings}
    if len(wanted) != 1 or wanted[0] not in read:
        return None
    try:
        return date(*wanted[0])
    except ValueError:
        return None


def _is_without_spaces(text: str) -> bool:
    letters = [unicodedata.name(each, "") for each in text if each.isalpha()]
    dense = sum(each.startswith(_WITHOUT_SPACES) for each in letters)
    return dense > len(letters) / 2
