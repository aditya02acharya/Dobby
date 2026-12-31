"""The fields of a page, and every value that a person can set in each."""

import json
import re
from decimal import Decimal

from bs4 import BeautifulSoup, Tag

type Value = bool | int | float | str | None  # None: nothing stands in a number field yet

MOST_VALUES = 3000  # of one field, and of all fields together
_WHERE = ["main", "aside"]  # where the shelf looks for fields
_NUMBER = re.compile(r"-?([0-9]+(\.[0-9]+)?|\.[0-9]+)([eE][-+]?[0-9]+)?")  # as HTML writes it


def values_of_fields(html: BeautifulSoup) -> dict[str, list[Value]]:
    called: dict[str, list[Tag]] = {}
    for field in html.select("input[name], select[name], textarea[name]"):
        name = str(field["name"])
        if field.find_parent(_WHERE) is None:
            raise ValueError(f"The field {name} stands outside of <main>, where it does nothing.")
        called.setdefault(name, []).append(field)
    fields: dict[str, list[Value]] = {}
    for name, group in called.items():
        if all(field.get("type") == "radio" for field in group):
            fields[name] = _choices(group)
        elif len(group) > 1:
            raise ValueError(f"Two fields are called {name}. Give each its own name.")
        else:
            fields[name] = _values(group[0], name)
    _refuse_values_between(html, fields)
    return fields


def _values(field: Tag, name: str) -> list[Value]:
    if field.name == "select" and not field.has_attr("multiple"):
        return [_option(option) for option in field.select("option")]
    match field.get("type"):
        case "checkbox":
            return [False, True]
        case "range" | "number":
            return _steps(field, name)
    raise ValueError(
        f'What can be put into the field {name} cannot be listed. Use type="range", "number", '
        '"checkbox" or "radio", or a select of one choice; or leave out work and write a page with '
        "its own calc."
    )


def _option(option: Tag) -> str:
    # A browser joins ordinary spaces only, and keeps the hard one of "10\N{NO-BREAK SPACE}kg".
    words = re.sub(r"[ \t\n\f\r]+", " ", option.get_text()).strip(" ")
    return str(option.get("value", words))


def _choices(group: list[Tag]) -> list[Value]:
    values: list[Value] = [str(each.get("value", "on")) for each in group]
    return values if any(each.has_attr("checked") for each in group) else ["", *values]


def _steps(field: Tag, name: str) -> list[Value]:
    try:
        low, high, step = (_number(field[key]) for key in ("min", "max", "step"))
        start = _number(field.get("value") or field["min"])
    except (KeyError, ValueError) as error:
        raise ValueError(f"The field {name} needs min, max and step, each a number.") from error
    if step <= 0 or high <= low:
        raise ValueError(f"The field {name} needs a max above its min, and a step above 0.")
    count = int((high - low) / step) + 1
    if count > MOST_VALUES:
        raise ValueError(f"The field {name} has {count} steps, at most {MOST_VALUES}. Widen step.")
    if (high - low) % step:
        # The buttons and the chart of the shelf would go on to max, which was not worked out.
        last = low + (count - 1) * step
        raise ValueError(f"No step of the field {name} leads to its max {high}. Make it {last}.")
    if not low <= start <= high or (start - low) % step:
        # The page would show this value, and the results of the step beside it.
        raise ValueError(f"The field {name} begins with {start}, which is none of its steps.")
    steps: list[Value] = [_plain(low + index * step) for index in range(count)]
    return steps if field.get("value") or field["type"] == "range" else [None, *steps]


def _number(written: object) -> Decimal:
    if not _NUMBER.fullmatch(str(written)):
        raise ValueError(f"{written} is not a number as HTML writes it.")
    return Decimal(str(written))


def _plain(value: Decimal) -> int | float:
    return int(value) if value == value.to_integral_value() else float(value)


def _refuse_values_between(html: BeautifulSoup, fields: dict[str, list[Value]]) -> None:
    """The page looks up the nearest step, so any other value would stand beside wrong results."""
    for output in html.select("output[name][data-step]"):
        name, by = str(output["name"]), str(output["data-step"])
        field = html.find("input", {"name": name, "type": ["range", "number"]})
        if field and by and _number(by) % _number(field["step"]):
            raise ValueError(f"data-step={by} of {name} leads between the steps of its field.")
    for sentence in html.select("[data-show]"):
        written = str(sentence["data-show"])
        try:
            shown = dict(json.loads(written))
        except (TypeError, ValueError) as error:
            raise ValueError(f"data-show='{written}' is not JSON such as {{\"n\": 2}}.") from error
        for name, value in shown.items():
            if name in fields and value is not None and value not in fields[name]:
                raise ValueError(f"data-show sets {name} to {value}, which its field cannot have.")
