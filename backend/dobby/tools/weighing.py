"""Weighing options for somebody who has to choose. The model sets out, code computes."""

from collections.abc import Sequence
from typing import Annotated, Literal

from pydantic import Field

from dobby.choices.drafting import Cell, Draft
from dobby.choices.matter import YES_OR_NO, Criterion, Value
from dobby.choices.setting_out import Choices
from dobby.contract import Choice, ChoiceCriterion, ChoiceOption, Importance, Verb

from .base import ToolContext, ToolResult
from .builtin import Arguments, BuiltIn


class CriterionIn(Arguments):
    name: str = Field(
        min_length=2, max_length=60, description="As within a sentence: delivery time."
    )
    better: Literal["high", "low"]
    unit: str = Field(default="", max_length=20, description="Such as €, weeks, or yes or no.")
    importance: Literal["none", "little", "some", "much", "most"] = Field(
        default="some", description="Each step counts twice as much. none: only a limit."
    )
    words: str = Field(
        default="",
        max_length=400,
        description="The person's words that say how much it counts, copied exactly. Empty: you "
        "assume it.",
    )
    limit: float | None = Field(
        default=None, description="The worst value they accept. For yes or no: 1."
    )
    limit_words: str = Field(
        default="", max_length=400, description="Their words that set the limit, copied exactly."
    )


class ValueIn(Arguments):
    option: str
    criterion: str
    value: float = Field(description="For yes or no: 1 or 0.")
    to: float | None = Field(default=None, description="Upper end, if it is a range.")
    claim: int | None = Field(default=None, description="12 for c12, which says this.")
    reason: str = Field(
        default="", max_length=300, description="Without a claim: what makes you judge it so."
    )


class WeighOptionsArguments(Arguments):
    question: str = Field(min_length=5, max_length=200, description="Which roofer should we take?")
    options: list[Annotated[str, Field(min_length=1, max_length=80)]] = Field(
        min_length=2, max_length=12, description="Each name as you write it in the text."
    )
    criteria: list[CriterionIn] = Field(
        min_length=1, max_length=10, description="What they said matters, and what differs."
    )
    values: list[ValueIn] = Field(
        max_length=120, description="Only what is known. What you leave out is shown as unknown."
    )
    people: bool = Field(default=False, description="True when the options are persons.")
    choice: int = Field(
        default=0,
        ge=0,
        description="Number of the choice this replaces. 0: a new one.",
    )
    instead: str = Field(
        default="", description="Another option that you recommend, though it does not come first."
    )
    because: str = Field(default="", max_length=400, description="Why. Only with instead.")


class WeighOptions(BuiltIn):
    name = "weigh_options"
    schema = WeighOptionsArguments
    verb = Verb.DRAFT

    def __init__(self, choices: Choices) -> None:
        self._choices = choices

    def available(self, ctx: ToolContext) -> bool:
        return super().available(ctx) and ctx.to_choose

    async def __call__(self, ctx: ToolContext, args: WeighOptionsArguments) -> ToolResult:
        choice, marker = await self._choices.set_out(
            ctx.job_id, draft_of(args), number=args.choice, strand_id=ctx.strand_id
        )
        data = {"choice_id": choice.id, "number": choice.number, "claim": marker}
        return ToolResult(_report(choice, marker), data)


def draft_of(args: WeighOptionsArguments) -> Draft:
    return Draft(
        question=" ".join(args.question.split()),
        options=[" ".join(each.split()) for each in args.options],
        criteria=[_criterion(each) for each in args.criteria],
        values=[_value(each) for each in args.values],
        of_people=args.people,
        instead=args.instead,
        because=args.because,
    )


def _criterion(given: CriterionIn) -> Criterion:
    unit = " ".join(given.unit.split())
    return Criterion(
        name=" ".join(given.name.split()),
        unit=YES_OR_NO if unit.casefold().replace("/", " or ") == YES_OR_NO else unit,
        better=given.better,
        limit=given.limit,
        limit_said=given.limit_words.strip(),
        importance=Importance(given.importance),
        said=given.words.strip(),
    )


def _value(given: ValueIn) -> Cell:
    ends = sorted([given.value, given.value if given.to is None else given.to])
    value = Value(low=ends[0], high=ends[1], claim=given.claim, reason=given.reason.strip())
    return Cell(given.option, given.criterion, value)


def _report(choice: Choice, marker: int) -> str:
    said = [f"Choice {choice.number}. {choice.result}", choice.because, choice.would_change]
    lines = [" ".join(filter(None, said)), "", *table(choice), ""]
    if choice.of_people:
        lines.append("Set out what is known about each of them. Recommend nobody and rank nobody.")
        return "\n".join(lines)
    lines.append(
        f"Recommend in one sentence that names only the option you recommend, and put [^c{marker}] "
        "after it."
    )
    nearest = next((each.name for each in choice.options[1:] if not each.out), "")
    if choice.close and choice.winner and nearest:
        lines.append(f"In the same paragraph, say that it is close and name {nearest}.")
    if judged := _judged(choice):
        lines.append(f"Say in the text that these are your judgement: {', '.join(judged)}.")
    assumed = [each.name for each in choice.criteria if _is_assumed(each)]
    if assumed:
        lines.append(
            f"You assume how much this counts: {', '.join(assumed)}. The person sees that and can "
            "change it; do not record it with open_point."
        )
    return "\n".join(lines)


def table(choice: Choice) -> list[str]:
    """For the text, in the order in which they come out."""
    heads = ["", *(each.name for each in choice.criteria)]
    rows = [[each.name, *_cells(each)] for each in choice.options]
    return [_row(heads), _row(["---"] * len(heads)), *map(_row, rows)]


def _cells(option: ChoiceOption) -> list[str]:
    return [
        f"{each.text or 'not known'}{f' [^c{each.claim}]' if each.claim else ''}"
        for each in option.values
    ]


def _row(cells: Sequence[str]) -> str:
    return f"| {' | '.join(cell.replace('|', '/') for cell in cells)} |"


def _judged(choice: Choice) -> list[str]:
    return [
        f"{criterion.name} of {option.name}"
        for option in choice.options
        for criterion, value in zip(choice.criteria, option.values, strict=True)
        if value.reason
    ]


def _is_assumed(criterion: ChoiceCriterion) -> bool:
    return criterion.importance != Importance.NONE and not (criterion.said or criterion.set_by)
