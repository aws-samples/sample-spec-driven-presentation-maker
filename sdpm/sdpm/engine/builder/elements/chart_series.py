# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Chart series and points: colour, line, marker, data labels and point overrides."""
from pptx.chart.datalabel import DataLabels
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_MARKER_STYLE
from pptx.enum.dml import MSO_LINE_DASH_STYLE
from pptx.oxml import parse_xml
from pptx.oxml.ns import nsdecls, qn
from pptx.util import Pt

from sdpm.engine.builder.elements.chart_axes import write_font
from sdpm.engine.builder.formatting import _build_grad_fill_element
from sdpm.engine.schema.chart_model import (
    DASH_TO_OOXML,
    applies,
    is_hex_color,
    point_index_limit,
    resolve_data_labels,
    resolve_marker,
    resolve_series_value,
)

# CT_BarSer and CT_AreaSer order a series' dPt* before dLbls, trendline, errBars, cat and val.
_SERIES_AFTER_DPT = (
    'c:dLbls', 'c:trendline', 'c:errBars', 'c:cat', 'c:val', 'c:shape', 'c:extLst',
)


def _insert_point_in_order(series_el, dpt_el) -> None:
    """Insert a `c:dPt` where the schema puts it, after any the series already has (#700).

    `_insert_in_order` returns an existing child of the tag, which is right for a
    singleton like `c:spPr` and wrong here: a series carries one `c:dPt` per point,
    so appending put the gradient point after `c:cat` and `c:val`.
    """
    before = {qn(t) for t in _SERIES_AFTER_DPT}
    for idx, child in enumerate(series_el):
        if child.tag in before:
            series_el.insert(idx, dpt_el)
            return
    series_el.append(dpt_el)


def _rgb(hex_str: str) -> RGBColor:
    return RGBColor.from_string(hex_str.lstrip("#"))


def write_series_look(series, kind: str, elem: dict, rgb: RGBColor) -> None:
    """The series' own drawing: line and marker (line, radar, scatter) or fill (bar, area)."""
    if kind in ("line", "radar"):
        series.format.line.color.rgb = rgb
        series.format.line.width = Pt(resolve_series_value("lineWidth", elem, None, kind))
        dash = resolve_series_value("dashStyle", elem, None, kind)
        if dash != "solid":
            series.format.line.dash_style = MSO_LINE_DASH_STYLE.from_xml(DASH_TO_OOXML[dash])
    if kind in ("line", "radar", "scatter"):
        # A scatter series keeps python-pptx's no-fill line: markers only
        marker = resolve_marker(elem)
        if marker["shape"] == "none":
            series.marker.style = XL_MARKER_STYLE.NONE
        else:
            series.marker.style = XL_MARKER_STYLE.CIRCLE
            series.marker.size = marker["size"]
            series.marker.format.fill.solid()
            series.marker.format.fill.fore_color.rgb = rgb
            series.marker.format.line.color.rgb = rgb
            series.marker.format.line.width = Pt(1.5)
    elif kind not in ("pie", "donut"):
        series.format.fill.solid()
        series.format.fill.fore_color.rgb = rgb
        # Subtle border on bars for definition
        series.format.line.color.rgb = rgb
        series.format.line.width = Pt(0)


def write_slice_palette(series, palette: list[str]) -> None:
    """Colour every slice of a pie or donut series from the palette (``RRGGBB``)."""
    for j, point in enumerate(series.points):
        point.format.fill.solid()
        point.format.fill.fore_color.rgb = RGBColor.from_string(palette[j % len(palette)])


def write_data_labels(series, kind: str, elem: dict, series_def: dict, font: dict) -> None:
    """The series' data labels (``c:ser/c:dLbls``) from the chart's ``dataLabels``.

    python-pptx creates a series' ``c:dLbls`` with every ``show*`` off, so each is set.
    """
    if kind == "scatter":
        return
    labels = resolve_data_labels(elem, series_def)
    if labels is None:
        return
    data_labels = DataLabels(series._element.get_or_add_dLbls())
    content = labels["content"]
    data_labels.show_value = "value" in content
    data_labels.show_category_name = "category" in content
    data_labels.show_series_name = "series" in content
    data_labels.show_percentage = "percent" in content
    if "numberFormat" in labels:
        data_labels.number_format = labels["numberFormat"]
        data_labels.number_format_is_linked = False
    if font:
        write_font(data_labels.font, font)


def _valid_gradient(gradient) -> bool:
    """A gradient object with at least two stops, each with a ``#RRGGBB`` colour."""
    if not isinstance(gradient, dict):
        return False
    stops = gradient.get("stops")
    return (isinstance(stops, list) and len(stops) >= 2
            and all(isinstance(s, dict) and is_hex_color(s.get("color")) for s in stops))


def _point_keys(overrides: dict, limit: int) -> list[tuple[int, dict]]:
    """The ``pointOverrides`` entries the builder draws, in index order.

    A key is a point index written in ASCII digits, below ``limit``; its value an object.
    """
    entries = []
    for key, value in overrides.items():
        if isinstance(key, str) and key.isascii() and key.isdigit() and isinstance(value, dict):
            index = int(key)
            if index < limit:
                entries.append((index, value))
    return sorted(entries, key=lambda entry: entry[0])


def _gradient_point(index: int, gradient: dict):
    """A ``c:dPt`` whose ``c:spPr`` holds the gradient fill."""
    dpt = parse_xml(f'<c:dPt {nsdecls("c")}><c:idx val="{index}"/><c:spPr/></c:dPt>')
    dpt.find(qn("c:spPr")).append(_build_grad_fill_element(gradient))
    return dpt


def write_point_overrides(series, kind: str, elem: dict, series_def: dict) -> None:
    """The point fills of ``pointOverrides``: a gradient, else a colour (bar kinds, pie, donut)."""
    overrides = series_def.get("pointOverrides")
    if not isinstance(overrides, dict):
        return
    ser_el = series._element
    for index, override in _point_keys(overrides, point_index_limit(elem, series_def)):
        gradient = override.get("gradient")
        if applies("point.gradient", kind) and _valid_gradient(gradient):
            try:
                dpt = _gradient_point(index, gradient)
            except Exception:  # a stop or angle _build_grad_fill_element cannot write
                dpt = None
            if dpt is not None:
                # A point that already has a c:dPt (a slice colour) gets the gradient one in its slot (#745)
                old = next((p for p in ser_el.findall(qn("c:dPt"))
                            if p.find(qn("c:idx")) is not None
                            and p.find(qn("c:idx")).get("val") == str(index)), None)
                if old is not None:
                    ser_el.replace(old, dpt)
                else:
                    _insert_point_in_order(ser_el, dpt)
                continue
        color = override.get("color")
        if applies("point.color", kind) and is_hex_color(color):
            try:
                fill = series.points[index].format.fill
            except IndexError:  # past this series' categories
                continue
            fill.solid()
            fill.fore_color.rgb = _rgb(color)
