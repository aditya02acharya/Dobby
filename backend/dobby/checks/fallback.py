"""What an ended job asks of a person, written by code alone.

Every part of what is left open lands in exactly one place. A model may have written some of it
already; code writes the rest, and without a model all of it.
"""

from collections.abc import Collection, Iterable, Sequence

from dobby.contract import (
    Ask,
    CheckStatus,
    DeliverableKind,
    Digest,
    JobStatus,
    LookAt,
    Minor,
    Spot,
    StillToDo,
)
from dobby.core.canonical import fingerprint
from dobby.deliverables.formats import ending
from dobby.sources.said import is_put_together
from dobby.store.tables import ActionRow, AskAnswerRow, CommandRow, ConflictRow, QuestionRow

from .causes import Cause, Settles, State
from .decided import earlier, instruction_of, is_same_finding, promised, waits_for_a_round
from .disclosures import Told
from .gaps import gap, plain_finding
from .left_open import LeftOpen
from .matters import NOTHING_DELIVERED, Matter
from .plan import PlannedCheck
from .questions import about_cause, about_limit, about_matter, lines_of, spots_of
from .words import effect, ended, listed, quoted

type Part = Ask | StillToDo | LookAt | Minor

_PUT_RIGHT = "this is put right: "
_NAME = 40  # characters of a place that can stand for it by name
_WHOLE = 100_000  # characters; what somebody said is quoted in full
_PROSE = frozenset({".md", ".markdown", ".txt", ".docx", ".doc", ".odt", ".rtf", ".pdf"})


def digest_of(left: LeftOpen, known: Digest | None = None) -> Digest:
    """`known` has the parts that count as they are."""
    if left.status == JobStatus.CANCELLED:
        return Digest()
    digest = _Filling(known or Digest(came_of_it=came_of_it(left)))
    if left.is_out_of_time:
        digest.add(about_limit(left))
    for matter in left.matters:
        if matter.cover not in digest.covered:
            digest.add(_from_matter(left, matter))
    unread = [each for each in left.causes if each.settles == Settles.NOBODY]
    for cause in _by_what_to_do(left.causes):
        if cause not in unread and (rest := _uncovered(cause, digest.covered)):
            digest.add(_from_cause(left, rest, digest.covered))
    for cause in unread:
        if rest := _uncovered(cause, digest.covered):
            digest.add(_unread(left, rest, digest.covered, is_all=digest.has_nothing_to_do))
    for part in _to_tell(left, digest.covered):
        digest.add(part)
    return digest.made


def _by_what_to_do(causes: Iterable[Cause]) -> list[Cause]:
    """What Dobby puts right in the same words is one thing to do, wherever it was found."""
    found = dict[object, Cause]()
    for cause in causes:
        key = does_of(cause) if cause.state == State.FAILED else id(cause)
        checks = found[key].checks if key in found else ()
        found[key] = Cause(cause.state, (*checks, *cause.checks))
    return list(found.values())


def _to_tell(left: LeftOpen, covered: set[str]) -> list[Part]:
    told = [_told_part(each) for each in left.told if each.key not in covered]
    unsettled = [each for each in left.conflicts if f"conflict:{each.id}" not in covered]
    return [*told, *(_disagreement(left, each) for each in unsettled)]


def with_told(digest: Digest, told: Iterable[Told]) -> Digest:
    filling = _Filling(digest)
    for each in told:
        filling.add(_told_part(each))
    return filling.made


def _told_part(told: Told) -> LookAt | Minor:
    if told.weighs:
        return LookAt(head=told.text, covers=[told.key])
    return Minor(text=told.text, covers=[told.key])


class _Filling:
    def __init__(self, known: Digest) -> None:
        self.made = known.model_copy(deep=True)
        self.covered = covers_of(known)

    @property
    def has_nothing_to_do(self) -> bool:
        return not self.made.asks and not self.made.still_to_do

    def add(self, part: Part) -> None:
        match part:
            case Ask():
                self.made.asks.append(part)
            case StillToDo():
                self.made.still_to_do.append(part)
            case LookAt():
                self.made.look_at.append(part)
            case Minor():
                self.made.minor.append(part)
        self.covered |= set(part.covers)


def covers_of(digest: Digest) -> set[str]:
    parts = (*digest.asks, *digest.still_to_do, *digest.look_at, *digest.minor)
    return {cover for part in parts for cover in part.covers}


def _uncovered(cause: Cause, covered: set[str]) -> Cause | None:
    checks = [each for each in cause.checks if not (each.row and _cover(each) in covered)]
    return Cause(cause.state, tuple(checks)) if checks else None


def _cover(check: PlannedCheck) -> str:
    return f"check:{check.row.id}" if check.row else ""


def covers_of_cause(left: LeftOpen, cause: Cause, taken: Collection[str] = ()) -> list[str]:
    """Its checks, and the disagreements that it is about, unless one of those is `taken`: two
    causes that different people settle can be about the same."""
    is_open = {each.id for each in left.conflicts if f"conflict:{each.id}" not in taken}
    checks = [_cover(each) for each in cause.checks if each.row]
    return [*checks, *(f"conflict:{each}" for each in cause.conflict_ids if each in is_open)]


# --- Matters ------------------------------------------------------------------------------------


def _from_matter(left: LeftOpen, matter: Matter) -> Part:
    covers = [matter.cover]
    if isinstance(matter.about, ActionRow):  # what is told about it stands in the same place
        covers += [each.key for each in left.told if each.key == f"told:{matter.cover}"]
    if matter.cover == NOTHING_DELIVERED:
        unwritten = [each for each in left.causes if each.state == State.UNWRITTEN]
        covers += [cover for cause in unwritten for cover in covers_of_cause(left, cause)]
        return entry(left, covers, ["the result"], "Make the result. Nothing was delivered.")
    if asked := promised(left.records, matter.cover):
        return asked
    if question := about_matter(left, matter, covers):
        if isinstance(matter.about, ActionRow):  # only they can also say that it is not wanted
            return with_earlier(left, question)
        return remembered(left, question)
    match matter.about:
        case ActionRow() as action:
            does = f"Propose this again, for approval: {ended(effect(action))}"
            return entry(left, covers, [action.title], does)
        case QuestionRow() as question:
            answer = quoted(question.answer or "", most=_WHOLE)
            does = (
                f"Go on with your answer to {quoted(question.text, most=_WHOLE)}: {ended(answer)}"
            )
            return entry(left, covers, ["your answer"], does)
        case CommandRow() as command if is_put_together(command):
            rows = [each for each in left.records.ask_answers if each.command_id == command.id]
            decided = " ".join(map(instruction_of, rows))
            return entry(left, covers, ["what was decided"], decided or "Go on as it was begun.")
    said = quoted(matter.about.text, most=_WHOLE) if matter.about else matter.gap.text
    return entry(left, covers, ["your instruction"], f"Do what you said: {ended(said)}")


# --- Checks -------------------------------------------------------------------------------------


def _from_cause(left: LeftOpen, cause: Cause, taken: Collection[str]) -> Part:
    covers = covers_of_cause(left, cause, taken)
    if cause.settles == Settles.PERSON:
        return remembered(left, about_cause(left, cause, covers, does_of(cause)))
    files = _files(cause.checks)
    match cause.state:
        case State.UNWRITTEN:
            return entry(left, covers, files, f"Write {_named(files)}.")
        case State.UNMADE:
            return entry(left, covers, files, _check(cause, files), unchecked=True)
    names, spots = _places(cause)
    return entry(
        left,
        covers,
        names,
        does_of(cause),
        note=_all_said(plain_finding(each) for each in cause.checks),
        spots=spots,
        clause_ids=lines_of(cause),
    )


def does_of(cause: Cause) -> str:
    """What has to be done, in the words of the checks."""
    return _all_said(map(_to_put_right, cause.checks))


def _to_put_right(check: PlannedCheck) -> str:
    wanted = check.row.resolution if check.row else ""
    if not wanted and check.subject.clause:
        return f"Make sure that this holds: {quoted(check.subject.clause.text)}"
    wanted = wanted or check.checker.closes_when
    if wanted.startswith(_PUT_RIGHT):
        order = wanted.removeprefix(_PUT_RIGHT)
        return ended(order[:1].upper() + order[1:])
    return ended(f"Make sure that {wanted}")


def _all_said(sentences: Iterable[str]) -> str:
    return " ".join(dict.fromkeys(filter(None, sentences)))


def _check(cause: Cause, files: Sequence[str]) -> str:
    was_made = any(each.status == CheckStatus.STALE for each in cause.checks)
    if was_made:
        return f"Check {_named(files)} again. Something has changed since."
    tried = any(each.row and each.row.ran_at for each in cause.checks)
    return f"Check {_named(files)}{' again' if tried else ''}."


def _files(checks: Iterable[PlannedCheck]) -> list[str]:
    titles = [each.title for check in checks for each in check.subject.deliverables]
    return list(dict.fromkeys(titles)) or ["the result"]


def _named(files: Sequence[str]) -> str:
    if list(files) == ["the result"]:
        return files[0]
    return listed((f"“{each}”" for each in files), most=len(files))


def _places(cause: Cause) -> tuple[list[str], list[Spot]]:
    """A name for each place that has a short one, and all places with those first. Without any,
    the names of the files."""
    named: dict[str, Spot] = {}
    spots = spots_of(cause)
    for spot in spots:
        name = " ".join((spot.part or spot.cells or spot.path or spot.words).split())
        if 0 < len(name) <= _NAME:
            named.setdefault(name, spot)
    rest = [each for each in spots if each not in named.values()]
    return list(named) or _files(cause.checks), [*named.values(), *rest]


def _unread(left: LeftOpen, cause: Cause, taken: Collection[str], *, is_all: bool) -> Part:
    """Nobody else could be had to read it. That keeps no job from being complete, and one that
    ended partial over it before has nothing else to go on with."""
    covers, files = covers_of_cause(left, cause, taken), _files(cause.checks)
    if is_all and left.status != JobStatus.COMPLETE:
        return entry(left, covers, files, f"Check {_named(files)} again.", unchecked=True)
    why = [each.row.plain for each in cause.checks if each.row and each.row.plain]
    return Minor(
        text=why[0]
        if why
        else f"Nobody else has judged {_named(files)}, although Dobby has tried.",
        findings=[gap([each]).finding for each in cause.checks],
        covers=covers,
    )


def entry(
    left: LeftOpen,
    covers: Sequence[str],
    names: Sequence[str],
    does: str,
    *,
    note: str = "",
    unchecked: bool = False,
    spots: Sequence[Spot] = (),
    clause_ids: Sequence[str] = (),
) -> StillToDo:
    return StillToDo(
        id=entry_id(covers, left.findings),
        names=list(names),
        does=does,
        note=note,
        unchecked=unchecked,
        spots=list(spots),
        clause_ids=list(clause_ids),
        covers=list(covers),
    )


def entry_id(covers: Sequence[str], findings: dict[str, str]) -> str:
    return f"todo_{fingerprint({each: findings.get(each) for each in covers})[:20]}"


def remembered(left: LeftOpen, question: Ask) -> Ask | StillToDo:
    """What they have decided about the same finding is not asked again: it is still to be done."""
    row = decided_before(left, question.covers)
    if row is None:
        return with_earlier(left, question)
    names = _files(_checks_of(left, question.covers))
    return entry(
        left,
        question.covers,
        names,
        instruction_of(row),
        spots=question.spots,
        clause_ids=question.clause_ids,
    )


def decided_before(left: LeftOpen, covers: Collection[str]) -> AskAnswerRow | None:
    """What they wanted changed about the same finding, and was not."""
    row = earlier(left, covers)
    is_open = row and is_same_finding(left, row) and waits_for_a_round(row)
    return row if is_open else None


def with_earlier(left: LeftOpen, question: Ask) -> Ask:
    """The finding is another one now, so they are told what they decided then."""
    row = earlier(left, question.covers)
    if row is None:
        return question
    asked = Ask.model_validate(row.asked)
    said = quoted(asked.answers[row.answer].label if row.answer is not None else row.words)
    before = f"{row.by} decided in round {row.round}: {ended(said)}"
    return question.model_copy(update={"look_for": f"{before} {question.look_for}".strip()})


def _checks_of(left: LeftOpen, covers: Sequence[str]) -> list[PlannedCheck]:
    return [each for cause in left.causes for each in cause.checks if _cover(each) in covers]


# --- What is told -------------------------------------------------------------------------------


def _disagreement(left: LeftOpen, conflict: ConflictRow) -> Minor:
    titles = {each.id: each.title for each in (*left.records.sources, *left.records.deliverables)}
    sides = []
    for each in conflict.positions:
        name = titles.get(each.get("source_id") or each.get("deliverable_id") or "", "")
        said = f"{name}: {each['value']}" if name else str(each["value"])
        sides.append(ended(f"{ended(said)} {each['note']}" if each.get("note") else said))
    return Minor(text=conflict.summary, findings=sides, covers=[f"conflict:{conflict.id}"])


def came_of_it(left: LeftOpen) -> str:
    """The agent's sentence, where the work cannot say it itself."""
    return "" if _says_it_itself(left) else left.headline


def _says_it_itself(left: LeftOpen) -> bool:
    """Prose that Dobby wrote begins with its answer. A changed copy, a program, a workbook, a
    picture, several files or the next run of the same work do not."""
    records = left.records
    if len(records.deliverables) != 1 or records.standing:
        return False
    [only] = records.deliverables
    is_text = ending(only.filename) in _PROSE
    return is_text and not only.base_file_id and only.kind != DeliverableKind.SOFTWARE
