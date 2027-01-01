"""A stored choice as people see it."""

from collections.abc import Sequence

from dobby.contract import Choice, ChoiceCriterion, ChoiceOption, ChoiceValue
from dobby.store.tables import ChoiceRow

from .matter import Matter, Option
from .placing import Scale
from .swaying import Swaying
from .weighing import Weighed, order
from .wording import because, limit_broken, recommended_instead, result, would_change


def matter_of(row: ChoiceRow) -> Matter:
    return Matter.model_validate(row.matter)


def as_contract(row: ChoiceRow, text_says: str = "") -> Choice:
    matter = matter_of(row)
    weighed = Weighed(matter)
    swaying = Swaying(weighed)
    ranked = not matter.of_people
    scales = [Scale(matter, at) for at in range(len(matter.criteria))]
    return Choice(
        id=row.id,
        number=row.number,
        question=matter.question,
        of_people=matter.of_people,
        criteria=[
            ChoiceCriterion(
                name=each.name,
                limit=limit,
                importance=each.importance,
                said=each.said,
                set_by=each.set_by,
                limit_at=scale.limit_at,
                less_is_better=scale.less_is_better,
            )
            for each, limit, scale in zip(
                matter.criteria, matter.limits_in_words(), scales, strict=True
            )
        ],
        options=[_option(weighed, each, scales) for each in order(weighed)],
        winner=weighed.winner.name if ranked and weighed.winner else None,
        close=ranked and swaying.is_close,
        result=result(weighed, swaying),
        because=because(weighed),
        would_change=would_change(weighed, swaying),
        instead=recommended_instead(weighed),
        text_says=text_says,
        question_id=row.question_id,
        changed_at=row.changed_at,
    )


def _option(weighed: Weighed, option: Option, scales: Sequence[Scale]) -> ChoiceOption:
    matter = weighed.matter
    pairs = list(zip(matter.criteria, option.values, strict=True))
    broken = weighed.breaks(option)
    ranked = not matter.of_people
    better = weighed.beaten_by(option) if ranked and not broken else None
    return ChoiceOption(
        name=option.name,
        values=[
            ChoiceValue(text=words, claim=value.claim, reason=value.reason, at=scale.places(value))
            for words, value, scale in zip(
                matter.in_words(option), option.values, scales, strict=True
            )
        ],
        out=limit_broken(*pairs[broken[0]]) if ranked and broken else "",
        beaten_by=better.name if better else "",
    )
