"""Draws a chart as SVG for HTML files."""

import math
from collections.abc import Sequence
from html import escape

from dobby.deliverables.charts import Chart, ChartType

from .look import INK, QUIET, RULE, SERIES

_WIDTH = 700
_HEIGHT = 300
_TOP, _BOTTOM = 34, 28
_ROW = 34  # height of one bar chart row
_TEXT = 6.4  # average width of a character at 13px
_MOST_LABELS = 14


def draw(chart: Chart) -> str:
    match chart.type:
        case ChartType.BAR | ChartType.PIE:  # parts of a whole are easier to compare as bars
            height, body = _bars(chart)
        case ChartType.COLUMN:
            height, body = _HEIGHT, _columns(chart)
        case _:
            height, body = _HEIGHT, _lines(chart)
    about = f"{chart.title or 'Chart'}. The data is in the table below it."
    return (
        f'<svg viewBox="0 0 {_WIDTH} {height}" role="img" aria-label="{escape(about)}" '
        f'font-size="13" fill="#{INK}">{_legend(chart)}{body}</svg>'
    )


def _legend(chart: Chart) -> str:
    if len(chart.series) < 2:
        return ""
    parts, x = [], 0.0
    for index, series in enumerate(chart.series):
        parts.append(f'<rect x="{x}" y="4" width="11" height="11" fill="#{SERIES[index]}"/>')
        parts.append(_text(series.name, x + 16, 14))
        x += 34 + len(series.name) * _TEXT
    return "".join(parts)


def _values(chart: Chart) -> list[float]:
    return [value for series in chart.series for value in series.values if value is not None]


def _scale(chart: Chart) -> tuple[float, float, float]:
    """Lowest and highest tick, and the step between ticks: 1, 2 or 5 times a power of ten."""
    values = _values(chart) or [0]
    low, high = min(0, *values), max(0, *values)
    if low == high:
        high = low + 1
    rough = (high - low) / 4
    power = 10 ** math.floor(math.log10(rough))
    step = next(factor * power for factor in (1, 2, 5, 10) if factor * power >= rough)
    return math.floor(low / step) * step, math.ceil(high / step) * step, step


def _shown(value: float, chart: Chart) -> str:
    text = f"{value:,.{chart.decimals}f}"
    return f"{text}%" if chart.unit == "%" else text


def _grid(chart: Chart, left: float) -> tuple[str, float, float]:
    low, high, step = _scale(chart)
    height = _HEIGHT - _TOP - _BOTTOM
    parts, value = [], low
    while value <= high + step / 2:
        y = _TOP + height * (1 - (value - low) / (high - low))
        parts.append(
            f'<line x1="{left}" x2="{_WIDTH}" y1="{y:.1f}" y2="{y:.1f}" stroke="#E4E7EB"/>'
        )
        label = f"{value:,.0f}" if step >= 1 else f"{value:,.2f}".rstrip("0").rstrip(".")
        parts.append(_text(label, left - 8, y + 4, anchor="end", colour=QUIET))
        value += step
    return "".join(parts), low, high


def _y(value: float, low: float, high: float) -> float:
    return _TOP + (_HEIGHT - _TOP - _BOTTOM) * (1 - (value - low) / (high - low))


def _columns(chart: Chart) -> str:
    left = 52
    grid, low, high = _grid(chart, left)
    band = (_WIDTH - left) / len(chart.categories)
    several = len(chart.series)
    thick = min(44.0, band * 0.72 / several)
    labelled = len(_values(chart)) <= _MOST_LABELS
    parts = [grid]
    for index in range(len(chart.categories)):
        centre = left + band * (index + 0.5)
        for position, series in enumerate(chart.series):
            value = series.values[index]
            if value is None:
                continue
            x = centre + (position - several / 2) * thick + 1
            top, base = sorted((_y(value, low, high), _y(0, low, high)))
            parts.append(_mark(x, top, thick - 2, base - top, SERIES[position]))
            if labelled:
                parts.append(
                    _text(_shown(value, chart), x + thick / 2 - 1, top - 6, anchor="middle")
                )
    parts.append(_categories(chart.categories, left, band))
    return "".join(parts)


def _lines(chart: Chart) -> str:
    left = 52
    grid, low, high = _grid(chart, left)
    band = (_WIDTH - left) / len(chart.categories)
    parts = [grid]
    for position, series in enumerate(chart.series):
        colour = SERIES[position]
        points = [
            (left + band * (index + 0.5), _y(value, low, high), value)
            for index, value in enumerate(series.values)
            if value is not None
        ]
        path = " ".join(f"{x:.1f},{y:.1f}" for x, y, _ in points)
        if chart.type is ChartType.AREA and points:
            base = _y(max(low, 0), low, high)
            area = f"{points[0][0]:.1f},{base:.1f} {path} {points[-1][0]:.1f},{base:.1f}"
            parts.append(f'<polygon points="{area}" fill="#{colour}" fill-opacity=".12"/>')
        parts.append(
            f'<polyline points="{path}" fill="none" stroke="#{colour}" stroke-width="2" '
            'stroke-linejoin="round" stroke-linecap="round"/>'
        )
        if len(points) <= 24:
            parts += [
                f'<circle cx="{x:.1f}" cy="{y:.1f}" r="4" fill="#{colour}" stroke="#fff" '
                f'stroke-width="1.5"><title>{_shown(value, chart)}</title></circle>'
                for x, y, value in points
            ]
        if points:
            x, y, value = points[-1]
            parts.append(_text(_shown(value, chart), x, y - 10, anchor="middle"))
    parts.append(_categories(chart.categories, left, band))
    return "".join(parts)


def _bars(chart: Chart) -> tuple[int, str]:
    several = len(chart.series)
    row = _ROW + (several - 1) * 18
    name = min(260.0, 14 + _TEXT * max(len(category) for category in chart.categories))
    low, high = min(0, *(_values(chart) or [0])), max(0, *(_values(chart) or [0]))
    span = (high - low) or 1
    width = _WIDTH - name - 70
    zero = name + width * -low / span
    top = 26 if several > 1 else 4
    parts = []
    for index, category in enumerate(chart.categories):
        y = top + index * row
        shown = _shortened(category, int(name / _TEXT))
        parts.append(_text(shown, name - 10, y + row / 2 + 4, anchor="end"))
        thick = (row - 12) / several
        for position, series in enumerate(chart.series):
            value = series.values[index]
            if value is None:
                continue
            length = width * abs(value) / span
            x = zero if value >= 0 else zero - length
            bar_y = y + 6 + position * thick
            parts.append(_mark(x, bar_y, length, thick - 2, SERIES[position]))
            end = x + length + 6 if value >= 0 else x - 6
            anchor = "start" if value >= 0 else "end"
            parts.append(_text(_shown(value, chart), end, bar_y + thick / 2 + 3.5, anchor=anchor))
    height = top + row * len(chart.categories) + 4
    parts.append(
        f'<line x1="{zero:.1f}" x2="{zero:.1f}" y1="{top}" y2="{height - 4}" stroke="#{RULE}"/>'
    )
    return height, "".join(parts)


def _mark(x: float, y: float, width: float, height: float, colour: str) -> str:
    return (
        f'<rect x="{x:.1f}" y="{y:.1f}" width="{max(width, 0.5):.1f}" '
        f'height="{max(height, 0.5):.1f}" fill="#{colour}"/>'
    )


def _categories(categories: Sequence[str], left: float, band: float) -> str:
    """As many names as fit side by side, always with the first."""
    longest = max(len(category) for category in categories)
    room = max(1, int(band / _TEXT) - 1)
    every = 1 if longest <= room or len(categories) <= 8 else math.ceil(longest * _TEXT / band)
    return "".join(
        _text(
            _shortened(category, room * every),
            left + band * (index + 0.5),
            _HEIGHT - 8,
            anchor="middle",
        )
        for index, category in enumerate(categories)
        if index % every == 0
    )


def _shortened(text: str, room: int) -> str:
    return text if len(text) <= room else f"{text[: max(1, room - 1)]}…"


def _text(text: str, x: float, y: float, *, anchor: str = "start", colour: str = INK) -> str:
    return (
        f'<text x="{x:.1f}" y="{y:.1f}" text-anchor="{anchor}" fill="#{colour}">'
        f"{escape(text)}</text>"
    )
