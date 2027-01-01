"""What a page made with `dobby_page` says at the ends of its fields and between them.

Every state was worked out beforehand and stands in the page as one table, without the values that
belong to each row. Put together, whoever judges the page can hold them against the material.
"""

import itertools
import json
import math
import re
from collections.abc import Mapping, Sequence
from typing import Any

_TABLE = re.compile(r"<script>const worked_out = (.*?)</script>", re.DOTALL)
_MOST = 24  # states
_LONGEST = 600  # characters of one


def states_of(page: str) -> str:
    """A line each: the first and the last, each field at its ends, and some between. Empty for a
    page that works nothing out, or does it in a script of its own."""
    found = _TABLE.search(page)
    try:
        table = json.loads(found[1]) if found else None
        return _lines(**table) if table else ""
    except TypeError, ValueError, KeyError, IndexError, RecursionError:
        return ""  # somebody wrote a table of their own under that name


def _lines(
    fields: Sequence[tuple[str, Sequence[Any]]], names: Sequence[str], rows: Sequence[Sequence[Any]]
) -> str:
    sizes = [len(values) for _, values in fields]
    if math.prod(sizes) != len(rows):  # before all of them are set out, which may be any number
        raise ValueError("These rows are of other fields.")
    places = list(itertools.product(*map(range, sizes)))  # the last field changes fastest
    wanted = [n for n, place in enumerate(places) if _is_at_ends(place, sizes)]
    chosen = sorted({*_spread(wanted, _MOST // 2), *_spread(range(len(places)), _MOST // 2)})
    lines = (
        [f"{len(rows)} states in all. {len(chosen)} of them:"] if len(rows) > len(chosen) else []
    )
    for number in chosen:
        at = {name: values[i] for (name, values), i in zip(fields, places[number], strict=True)}
        shows = dict(zip(names, rows[number], strict=True))
        lines.append(f"{_said(at) or 'always'}: {_said(shows)}"[:_LONGEST])
    return "\n".join(lines)


def _is_at_ends(place: Sequence[int], sizes: Sequence[int]) -> bool:
    return all(at in (0, size - 1) for at, size in zip(place, sizes, strict=True))


def _spread(numbers: Sequence[int], most: int) -> list[int]:
    """The first, the last, and evenly between."""
    if len(numbers) <= most:
        return list(numbers)
    return [numbers[round(each * (len(numbers) - 1) / (most - 1))] for each in range(most)]


def _said(values: Mapping[str, Any]) -> str:
    return ", ".join(
        f"{name}={'nothing' if each is None else json.dumps(each, ensure_ascii=False)}"
        for name, each in values.items()
    )
