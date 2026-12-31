"""Values of Python as blocks of a page."""

import json
from datetime import date
from decimal import Decimal
from html import escape
from typing import Any

_MOST = 2**53  # the browser rounds larger whole numbers


def block(name: str, value: Any) -> str:
    try:
        text = as_json(value)
    except (TypeError, ValueError) as error:
        raise ValueError(f"The record {name} cannot be put in: {error}") from error
    return f'<script type="application/json" id="{escape(name)}">{text}</script>'


def as_json(value: Any) -> str:
    """Raises for what a browser would show otherwise or not at all, such as NaN."""
    text = json.dumps(
        value, default=_plain, allow_nan=False, ensure_ascii=False, separators=(",", ":")
    )
    json.loads(text, parse_int=_refuse_too_long)
    # Inside a script only "<" could end the block or begin another one.
    return text.replace("<", "\\u003c")


def _refuse_too_long(written: str) -> None:
    if abs(int(written)) > _MOST:
        raise ValueError(f"A browser would round {written}. Give it as a text.")


def _rows(table: Any) -> list[dict[str, Any]]:
    """With the labels of its rows where they say something: `groupby` puts its groups there."""
    if not table.columns.is_unique:
        raise ValueError("Two columns have the same name, and only one of them would stay.")
    if table.index.name is not None or table.index.inferred_type != "integer":
        table = table.reset_index()
    return table.to_dict("records")


def _plain(value: Any) -> Any:
    """What json does not know: tables and numbers of pandas and numpy, dates."""
    if hasattr(value, "columns"):
        return _rows(value)
    if hasattr(value, "to_dict"):
        if not value.index.is_unique:
            raise ValueError("Several values have the same label, and only one of them would stay.")
        return value.to_dict()
    if hasattr(value, "tolist"):
        return value.tolist()
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, date) and value == value:  # the missing date of pandas is not itself
        return value.isoformat()
    raise TypeError(f"{value!r} is neither a number, a text, a list nor a dict.")
