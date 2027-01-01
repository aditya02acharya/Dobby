"""Where a value lies between the least and the most of its column, for a page that draws it."""

from .matter import YES_OR_NO, Matter, Value, are_years


class Scale:
    """Of one criterion, from the least to the most that is known of any option, with the limit.

    Yes or no, years, people and values that are all alike have none: a place would say nothing or
    mislead.
    """

    def __init__(self, matter: Matter, at: int) -> None:
        self._criterion = criterion = matter.criteria[at]
        values = [each.values[at] for each in matter.options]
        known = [end for each in values if each.is_known for end in each.ends]
        self._is_measured = (
            bool(known)
            and not matter.of_people
            and criterion.unit != YES_OR_NO
            and not are_years(values, criterion.unit)
        )
        if criterion.limit is not None:
            known.append(criterion.limit)
        self._least = min(known, default=0.0)
        self._span = max(known, default=0.0) - self._least

    @property
    def less_is_better(self) -> bool | None:
        return self._criterion.better == "low" if self._is_measured else None

    @property
    def limit_at(self) -> float | None:
        limit = self._criterion.limit
        return self._place(limit) if limit is not None and self._has_places else None

    def places(self, value: Value) -> list[float]:
        """One, or both ends of a range."""
        if not (value.is_known and self._has_places):
            return []
        return [self._place(end) for end in dict.fromkeys(value.ends)]

    @property
    def _has_places(self) -> bool:
        return self._is_measured and self._span > 0

    def _place(self, end: float) -> float:
        return round((end - self._least) / self._span, 4)
