"""Everything that a page can show, for each combination of its fields."""

import inspect
import itertools
import json
import math
from collections.abc import Callable, Mapping
from typing import Any

from bs4 import BeautifulSoup

from .blocks import as_json
from .fields import MOST_VALUES, Value, values_of_fields

type Work = Callable[..., Mapping[str, Any]]

# Finds the row for the values that are set. The shelf keeps every figure on a step of its field.
# The nearest is taken, as a browser may add up to 0.30000000000000004 where Python has 0.3.
_LOOK_UP = """<script>function calc(now) {
  const {fields, names, rows} = worked_out;
  let at = 0;
  for (const [name, values] of fields) {
    const value = now[name];
    const away = (each) => (typeof each === 'number' ? Math.abs(each - value) : Infinity);
    const index = typeof value === 'number'
      ? values.reduce((best, each, i) => (away(each) < away(values[best]) ? i : best), 0)
      : values.indexOf(value);
    if (index < 0) throw new Error(`${name} cannot be ${value}`);
    at = at * values.length + index;
  }
  return Object.fromEntries(names.map((name, i) => [name, rows[at][i]]));
}</script>"""

_EMPTY = (
    "None means that nothing stands in the field {}: anybody can empty a number field, also one "
    'with a value. Return the same names for None, one of them such as "known": False, and let '
    'data-when="known" show the result and data-when="!known" the question. Or use type="range", '
    "which is never empty."
)


def worked_out(html: BeautifulSoup, work: Work) -> str:
    """The table of all results, and the few lines that look them up."""
    fields = values_of_fields(html)
    _refuse_too_many(fields)
    _refuse_other_arguments(work, fields)
    results = [
        _result(work, dict(zip(fields, at, strict=True)))
        for at in itertools.product(*fields.values())
    ]
    names = list(results[0])
    for name in names:
        if name in fields:
            raise ValueError(f"work() returns {name}, which is a field. Call the result otherwise.")
    wanted = {str(output["name"]) for output in html.select("output[name]")}
    if missing := sorted(wanted - {*names, *fields}):
        raise ValueError(
            f"The page shows {', '.join(missing)}, but work() returns only {', '.join(names)}."
        )
    for result in results:
        if result.keys() != results[0].keys():
            other = ", ".join(sorted(result.keys() ^ results[0].keys()))
            raise ValueError(f"work() returns {other} for some values only. Return it always.")
    _refuse_cut_figures(html, fields, results)
    table = {
        "fields": list(fields.items()),
        "names": names,
        "rows": [list(map(result.get, names)) for result in results],
    }
    return f"<script>const worked_out = {as_json(table)}</script>\n{_LOOK_UP}"


def _refuse_cut_figures(
    html: BeautifulSoup, fields: dict[str, list[Value]], results: list[dict[str, Any]]
) -> None:
    """The shelf writes a figure without decimals when nobody asks for them: 0.4 as 0."""
    for output in html.select("output[name]:not([data-places], [data-plain])"):
        name = str(output["name"])
        for value in fields.get(name) or [result[name] for result in results]:
            if isinstance(value, float) and not value.is_integer():
                raise ValueError(
                    f"The output {name} would show {value} without its decimals. Say how many it "
                    'gets, as in data-places="2", or round it in work().'
                )


def _refuse_too_many(fields: dict[str, list[Value]]) -> None:
    count = math.prod(map(len, fields.values()))
    if count > MOST_VALUES:
        sizes = ", ".join(f"{name} {len(values)}" for name, values in fields.items())
        raise ValueError(
            f"{count} combinations are too many ({sizes}). Use larger steps, or fix the value that "
            f"matters least: at most {MOST_VALUES}."
        )
    if not count:
        raise ValueError("A select has no option.")


def _refuse_other_arguments(work: Work, fields: dict[str, list[Value]]) -> None:
    try:
        inspect.signature(work).bind(**dict.fromkeys(fields))
    except TypeError as error:
        raise ValueError(
            f"The fields of the page are {', '.join(fields) or 'none'}, and work() has to take "
            f"exactly these: {error}."
        ) from error


def _result(work: Work, at: dict[str, Value]) -> dict[str, Any]:
    where = ", ".join(f"{name}={value!r}" for name, value in at.items())
    try:
        result = work(**at)
    except Exception as error:
        error.add_note(f"This happened in work() for {where}.")
        if empty := [name for name, value in at.items() if value is None]:
            error.add_note(_EMPTY.format(" and ".join(empty)))
        raise
    if not isinstance(result, Mapping):
        raise ValueError(f"work() has to return a dict, and returns {result!r} for {where}.")
    seen = {}  # by the browser, where a number of numpy is an ordinary one
    for name, value in result.items():
        try:
            seen[name] = json.loads(as_json(value))
        except (TypeError, ValueError) as error:
            raise ValueError(
                f"{name} is {value!r} for {where}, which no page shows: {error}"
            ) from error
    return seen
