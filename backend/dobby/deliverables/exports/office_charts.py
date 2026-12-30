"""Charts that Office can edit, with their data in a workbook inside the file."""

from dataclasses import dataclass
from typing import Any

from lxml import etree  # ty: ignore[missing-module-member] (it is compiled)
from pptx import Presentation
from pptx.chart.chart import Chart as OfficeChart
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import (
    XL_CHART_TYPE,
    XL_LABEL_POSITION,
    XL_LEGEND_POSITION,
    XL_MARKER_STYLE,
    XL_TICK_MARK,
)
from pptx.oxml.ns import qn
from pptx.util import Pt

from dobby.deliverables.charts import Chart, ChartType

from .look import OWN, Palette

_TYPES = {
    ChartType.COLUMN: XL_CHART_TYPE.COLUMN_CLUSTERED,
    ChartType.BAR: XL_CHART_TYPE.BAR_CLUSTERED,
    ChartType.LINE: XL_CHART_TYPE.LINE_MARKERS,
    ChartType.AREA: XL_CHART_TYPE.AREA,
    ChartType.PIE: XL_CHART_TYPE.PIE,
}
_MOST_LABELS = 14  # beyond this, a value on every mark cannot be read
_MARKERS_UP_TO = 24  # points on a line


@dataclass(frozen=True)
class ChartFiles:
    xml: bytes
    workbook: bytes


def chart_data(chart: Chart) -> CategoryChartData:
    data = CategoryChartData(number_format=_number_format(chart))
    data.categories = chart.categories
    for series in chart.series:
        data.add_series(series.name, series.values)
    return data


def chart_type(chart: Chart) -> XL_CHART_TYPE:
    return _TYPES[chart.type]


def chart_files(chart: Chart, width: int, height: int, palette: Palette = OWN) -> ChartFiles:
    """The parts of a chart, for a kind of document that python-pptx does not write."""
    deck = Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    frame = slide.shapes.add_chart(chart_type(chart), 0, 0, width, height, chart_data(chart))
    dress(frame.chart, chart, points=9.5, palette=palette)
    part = frame.chart.part
    return ChartFiles(part.blob, part.chart_workbook.xlsx_part.blob)


def dress(office: OfficeChart, chart: Chart, *, points: float, palette: Palette = OWN) -> None:
    """Quiet axes, thin marks and values on the marks when there are few of them."""
    _drop_frame(office)
    office.has_title = False  # the title is text of the page, where it can be read and searched
    office.font.name, office.font.size = palette.font, Pt(points)
    office.font.color.rgb = RGBColor.from_string(palette.quiet)
    several = len(chart.series) > 1
    office.has_legend = several or chart.type is ChartType.PIE
    if office.legend is not None:
        office.legend.position = XL_LEGEND_POSITION.TOP
        if chart.type is ChartType.PIE:
            office.legend.position = XL_LEGEND_POSITION.RIGHT
        office.legend.include_in_layout = False
        office.legend.font.size = Pt(points)
        office.legend.font.color.rgb = RGBColor.from_string(palette.ink)
    plot = office.plots[0]
    points_shown = len(chart.categories) * len(chart.series)
    labelled = points_shown <= _MOST_LABELS and chart.type is not ChartType.AREA
    if chart.type is ChartType.PIE:
        _paint_slices(plot, len(chart.categories), palette)
    else:
        _axes(office, chart, palette, labelled=labelled)
        _paint_series(plot, chart, palette)
    if chart.type in (ChartType.COLUMN, ChartType.BAR):
        plot.gap_width = 60 if several else 85
        plot.overlap = -6 if several else 0
    if labelled:
        _labels(plot, chart, points, palette)


def _drop_frame(office: OfficeChart) -> None:
    """No box and no background: the page is the background."""
    space = office._chartSpace  # noqa: SLF001
    look = etree.fromstring(
        f'<c:spPr xmlns:c="{space.nsmap["c"]}" xmlns:a="{space.nsmap["a"]}">'
        "<a:noFill/><a:ln><a:noFill/></a:ln></c:spPr>"
    )
    space.find(qn("c:chart")).addnext(look)


def _axes(office: OfficeChart, chart: Chart, palette: Palette, *, labelled: bool) -> None:
    category, value = office.category_axis, office.value_axis
    category.format.line.color.rgb = RGBColor.from_string(palette.rule)
    category.major_tick_mark = XL_TICK_MARK.NONE
    category.has_major_gridlines = False
    category.tick_labels.font.color.rgb = RGBColor.from_string(palette.ink)
    if chart.type is ChartType.BAR:
        category.reverse_order = True  # the first line of the data at the top
    value.format.line.fill.background()
    value.major_tick_mark = value.minor_tick_mark = XL_TICK_MARK.NONE
    value.has_major_gridlines = not labelled
    if labelled:
        value.visible = False  # every mark carries its value, so the scale would repeat it
    else:
        value.major_gridlines.format.line.color.rgb = RGBColor.from_string(palette.grid)
        value.major_gridlines.format.line.width = Pt(0.75)
    if chart.type in (ChartType.COLUMN, ChartType.BAR, ChartType.AREA):
        numbers = [each for series in chart.series for each in series.values if each is not None]
        if min(numbers, default=0) >= 0:
            value.minimum_scale = 0  # a bar that does not start at zero misstates its value


def _paint_series(plot: Any, chart: Chart, palette: Palette) -> None:
    for index, series in enumerate(plot.series):
        colour = RGBColor.from_string(palette.series[index])
        if chart.type is ChartType.LINE:
            series.smooth = False
            series.format.line.color.rgb = colour
            series.format.line.width = Pt(2)
            series.marker.style = XL_MARKER_STYLE.CIRCLE
            series.marker.format.fill.solid()
            series.marker.format.fill.fore_color.rgb = colour
            series.marker.format.line.color.rgb = RGBColor.from_string(palette.paper)
            series.marker.size = 7 if len(chart.categories) <= _MARKERS_UP_TO else 2
            continue
        series.format.fill.solid()
        series.format.fill.fore_color.rgb = colour
        if chart.type is ChartType.AREA:
            _see_through(series, 25)
            series.format.line.color.rgb = colour
            series.format.line.width = Pt(2)
        else:
            series.invert_if_negative = False


def _see_through(series: Any, percent: int) -> None:
    colour = series._element.find(f".//{qn('a:solidFill')}/{qn('a:srgbClr')}")  # noqa: SLF001
    etree.SubElement(colour, qn("a:alpha")).set("val", str(percent * 1000))


def _paint_slices(plot: Any, count: int, palette: Palette) -> None:
    for index in range(count):
        colour = palette.series[index % len(palette.series)]
        point = plot.series[0].points[index]
        point.format.fill.solid()
        point.format.fill.fore_color.rgb = RGBColor.from_string(colour)
        point.format.line.color.rgb = RGBColor.from_string(palette.paper)
        point.format.line.width = Pt(1.5)


def _labels(plot: Any, chart: Chart, points: float, palette: Palette) -> None:
    plot.has_data_labels = True
    labels = plot.data_labels
    labels.show_value = True
    labels.number_format, labels.number_format_is_linked = _number_format(chart), False
    labels.font.size = Pt(points)
    labels.font.color.rgb = RGBColor.from_string(palette.ink)
    if chart.type is ChartType.LINE:
        labels.position = XL_LABEL_POSITION.ABOVE
    elif chart.type in (ChartType.COLUMN, ChartType.BAR, ChartType.PIE):
        labels.position = XL_LABEL_POSITION.OUTSIDE_END


def _number_format(chart: Chart) -> str:
    number = "#,##0" + ("." + "0" * chart.decimals if chart.decimals else "")
    return f'{number}"%"' if chart.unit.strip() == "%" else number
