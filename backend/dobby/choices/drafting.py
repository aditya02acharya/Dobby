"""What the agent sets out, and what has to be true of it before it is believed."""

from collections.abc import Sequence
from dataclasses import dataclass

from dobby.contract import Importance
from dobby.core.errors import Invalid

from .basis import Record, gives_limit
from .matter import YES_OR_NO, Criterion, Instead, Matter, Option, Value
from .refusals import refuse_protected, refuse_ranking_of_people, refuse_without_zero


@dataclass(frozen=True)
class Cell:
    """A value and where it belongs, by the names the agent uses."""

    option: str
    criterion: str
    value: Value


@dataclass(frozen=True)
class Draft:
    """What the agent said, before anything of it is believed."""

    question: str
    options: Sequence[str]
    criteria: Sequence[Criterion]
    values: Sequence[Cell]
    of_people: bool = False
    instead: str = ""
    because: str = ""


def checked(draft: Draft, record: Record, earlier: Matter | None) -> Matter:
    refuse_ranking_of_people(draft.question, of_people=draft.of_people)
    options, names = _unique(draft.options, "option"), [each.name for each in draft.criteria]
    _unique(names, "criterion")
    criteria = [_criterion_checked(each, draft, record) for each in draft.criteria]
    cells: dict[tuple[str, str], Value] = {}
    for cell in draft.values:
        option = _named(options, cell.option, "option")
        criterion = criteria[names.index(_named(names, cell.criterion, "criterion"))]
        if criterion.unit == YES_OR_NO and set(cell.value.ends) - {0, 1}:
            raise Invalid(f"“{criterion.name}” is a yes or a no: 1 or 0.")
        record.require_basis(option, criterion, cell.value, options)
        if (option, criterion.name) in cells:
            raise Invalid(f"“{criterion.name}” of {option} is given twice. Give it once.")
        cells[option, criterion.name] = cell.value
    if not draft.of_people:  # for whom no shares are worked out
        for criterion in criteria:
            given = [
                (value, record.behind(option, value))
                for (option, name), value in cells.items()
                if name == criterion.name
            ]
            refuse_without_zero(criterion, given)
    matter = Matter(
        question=draft.question,
        of_people=draft.of_people,
        criteria=tuple(criteria),
        options=tuple(
            Option(name=each, values=tuple(cells.get((each, name), Value()) for name in names))
            for each in options
        ),
        instead=_instead(draft, options),
    )
    if earlier is not None:
        matter = keep_what_people_set(matter, earlier, record)
    if not matter.of_people and all(c.importance == Importance.NONE for c in matter.criteria):
        raise Invalid("Nothing counts here. Give at least one criterion an importance.")
    return matter


def _criterion_checked(criterion: Criterion, draft: Draft, record: Record) -> Criterion:
    refuse_protected(criterion, of_people=draft.of_people)
    if criterion.said and record.when_said(criterion.said) is None:
        raise Invalid(
            f"Nobody said “{criterion.said}”. Copy the person's whole phrase exactly, or leave "
            "words empty: then it is your assumption, and the person sees that."
        )
    if criterion.limit is not None:
        _require_their_limit(criterion, criterion.limit, record)
    if criterion.importance == Importance.NONE and criterion.limit is None and not draft.of_people:
        raise Invalid(f"“{criterion.name}” does not count and has no limit. Leave it out.")
    return criterion


def _require_their_limit(criterion: Criterion, limit: float, record: Record) -> None:
    if record.when_said(criterion.limit_said) is None:
        raise Invalid(
            f"A limit for “{criterion.name}” is only the person's to set. Copy the words that set "
            "it into limit_words. If they set none, leave the limit out and say how much it counts."
        )
    if criterion.unit == YES_OR_NO:
        if (limit, criterion.better) != (1, "high"):
            raise Invalid(
                f"“{criterion.name}” is a must, so name it as what has to be there, with better: "
                "high and limit: 1."
            )
    elif not gives_limit(criterion.limit_said, limit):
        raise Invalid(
            f"“{criterion.limit_said}” does not give {limit:,g} as the limit for "
            f"“{criterion.name}”. Use their figure in their unit, or leave the limit out."
        )


def keep_what_people_set(matter: Matter, earlier: Matter, record: Record) -> Matter:
    for before in earlier.criteria:
        if not before.set_by:
            continue
        now = next((each for each in matter.criteria if same(each.name, before.name)), None)
        if now is None:
            raise Invalid(
                f"{before.set_by} has said how much “{before.name}” counts. Keep it, under that "
                "name."
            )
        said_at = record.when_said(now.said) if now.said else None
        if said_at is not None and before.set_at is not None and said_at > before.set_at:
            continue  # they have said something else since
        matter = matter.with_importance(
            now.name, before.importance, said="", set_by=before.set_by, set_at=before.set_at
        )
    return matter


def _instead(draft: Draft, options: Sequence[str]) -> Instead | None:
    if not draft.instead.strip():
        return None
    if draft.of_people:
        raise Invalid("Recommend nobody: a person decides about people.")
    if not draft.because.strip():
        raise Invalid("Say in because why you recommend another option than the first.")
    return Instead(option=_named(options, draft.instead, "option"), because=draft.because.strip())


def _unique(names: Sequence[str], what: str) -> list[str]:
    seen: list[str] = []
    for each in names:
        if not each or any(same(each, other) for other in seen):
            raise Invalid(f"Each {what} needs a name of its own. “{each}” is empty or twice there.")
        seen.append(each)
    return seen


def _named(names: Sequence[str], name: str, what: str) -> str:
    if found := next((each for each in names if same(each, name)), None):
        return found
    raise Invalid(f"There is no {what} “{name}”. There are: {', '.join(names)}.")


def same(one: str, other: str) -> bool:
    return " ".join(one.casefold().split()) == " ".join(other.casefold().split())
