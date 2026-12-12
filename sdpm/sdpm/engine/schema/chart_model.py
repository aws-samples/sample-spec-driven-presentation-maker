# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""The shared model of a slide-JSON chart: chart → axes → series → points.

This module is the one table the builder, the linter and the converter consult,
so a field means the same thing, and works on the same chart kinds, everywhere:

- ``chart_kind`` / ``axis_roles``: which kind of chart an element is and which
  axis (``xAxis`` runs across, ``yAxis`` runs up) holds the categories or values.
- ``APPLIES``: for each field, the kinds it has an effect on. The builder does not
  write a field outside its kinds, lint reports it, the converter does not emit it.
  ``NEUTRAL`` holds the values that mean "not written", which lint stays quiet about.
- Enums, the dash-name table and value validators.
- Resolvers: the effective data labels, marker, series line and text of a chart,
  with the defaults applied, so every consumer gets the same answer.

Pure Python: no python-pptx import (like the rest of ``sdpm.engine.schema``).
"""

from __future__ import annotations

import json
import math
import re

# --- Kinds and axes -------------------------------------------------------------

#: Chart kinds. The four bar kinds differ in their axes and in which of
#: ``gapWidth`` / ``overlap`` / axis scale apply.
KINDS = (
    "bar", "barHorizontal", "barStacked", "barStackedHorizontal",
    "line", "area", "pie", "donut", "radar", "scatter",
)

CHART_TYPES = ("bar", "line", "pie", "donut", "radar", "area", "scatter")

_BAR_KINDS = frozenset({"bar", "barHorizontal", "barStacked", "barStackedHorizontal"})
_STACKED_BAR_KINDS = frozenset({"barStacked", "barStackedHorizontal"})


def _flag(value):
    """``True``/``False`` for a value the builder's type table matches, else ``None``.

    The builder looks ``(chartType, stacked, horizontal)`` up in a dict, so ``True``
    and ``1`` (and ``1.0``) match the "on" entry, ``False`` and ``0`` the "off" one.
    A missing or ``null`` value is off.
    """
    if value is None:
        return False
    if isinstance(value, (bool, int, float)):
        if value == 1:
            return True
        if value == 0:
            return False
    return None


def chart_kind(elem: dict) -> str | None:
    """The kind of a chart element (one of ``KINDS``), or ``None``.

    ``None`` when ``chartType`` is missing or not one of ``CHART_TYPES``. A bar is
    stacked / horizontal exactly when the builder's type table builds it so: both
    flags must be values that table matches, otherwise it falls back to a
    clustered vertical bar.
    """
    if not isinstance(elem, dict):
        return None
    chart_type = elem.get("chartType")
    if not isinstance(chart_type, str) or chart_type not in CHART_TYPES:
        return None
    if chart_type != "bar":
        return chart_type
    stacked = _flag(elem.get("stacked"))
    horizontal = _flag(elem.get("horizontal"))
    if stacked is None or horizontal is None:
        return "bar"
    return {
        (False, False): "bar",
        (False, True): "barHorizontal",
        (True, False): "barStacked",
        (True, True): "barStackedHorizontal",
    }[(stacked, horizontal)]


def axis_roles(chart_type, horizontal) -> dict | None:
    """Which axis is the category axis and which the value axis.

    ``xAxis`` is the axis that runs across (``c:axPos`` b/t), ``yAxis`` the one that
    runs up (l/r). Returns ``{"xAxis": "category"|"value", "yAxis": ...}``, or
    ``None`` for pie, donut and an unknown ``chartType`` (no axes).
    """
    if chart_type == "scatter":
        return {"xAxis": "value", "yAxis": "value"}
    if chart_type == "bar" and _flag(horizontal) is True:
        return {"xAxis": "value", "yAxis": "category"}
    if chart_type in ("bar", "line", "area", "radar"):
        return {"xAxis": "category", "yAxis": "value"}
    return None


# --- Which fields apply to which kinds --------------------------------------------

_ALL = frozenset(KINDS)
_WITH_AXES = _ALL - {"pie", "donut"}

#: Field path → the kinds the field has an effect on. Paths are dotted:
#: ``xAxis.min`` is a key of the ``xAxis`` object, ``series.color`` a key of every
#: series, ``point.color`` a key of a ``pointOverrides`` entry and
#: ``dataLabels.content.percent`` one value of a ``dataLabels.content``. A
#: ``dataLabels.*`` path governs that key at every level (chart, series, point).
APPLIES: dict[str, frozenset[str]] = {
    "categories": _ALL - {"scatter"},
    "stacked": _BAR_KINDS | {"area"},
    "horizontal": _BAR_KINDS,
    "smooth": frozenset({"line"}),
    "holeSize": frozenset({"donut"}),
    "gapWidth": _BAR_KINDS,
    "overlap": frozenset({"bar", "barHorizontal"}),
    "title": _ALL,
    "legend": _ALL,
    "style": _ALL,
    "xAxis": _WITH_AXES,
    "yAxis": _WITH_AXES,
    "xAxis.min": frozenset({"barHorizontal", "barStackedHorizontal", "scatter"}),
    "xAxis.max": frozenset({"barHorizontal", "barStackedHorizontal", "scatter"}),
    "xAxis.majorUnit": frozenset({"barHorizontal", "barStackedHorizontal", "scatter"}),
    "yAxis.min": frozenset({"bar", "barStacked", "line", "area", "radar", "scatter"}),
    "yAxis.max": frozenset({"bar", "barStacked", "line", "area", "radar", "scatter"}),
    "yAxis.majorUnit": frozenset({"bar", "barStacked", "line", "area", "radar", "scatter"}),
    "xAxis.gridlines": _WITH_AXES - {"radar"},
    "xAxis.line": _WITH_AXES - {"radar"},
    "yAxis.gridlines": _WITH_AXES,
    "yAxis.line": _WITH_AXES,
    "xAxis.tickMark": _WITH_AXES,
    "yAxis.tickMark": _WITH_AXES,
    "dataLabels": _ALL,
    "dataLabels.content.percent": frozenset({"pie", "donut"}),
    "dataLabels.content.category": _ALL - {"scatter"},
    "marker": frozenset({"line", "radar", "scatter"}),
    "lineWidth": frozenset({"line", "radar"}),
    "dashStyle": frozenset({"line", "radar"}),
    "series.color": _ALL - {"pie", "donut"},
    "series.pointOverrides": _ALL,
    "point.color": _ALL - {"area"},
    "point.gradient": _BAR_KINDS | {"pie", "donut"},
    "xAxis.title": _WITH_AXES - {"radar"},
    "yAxis.title": _WITH_AXES - {"radar"},
    "series.dataLabels": _ALL,
    "point.dataLabel": _ALL,
    "dataLabels.position": _BAR_KINDS | {"line", "pie", "scatter"},
    "series.marker": frozenset({"line", "radar", "scatter"}),
    "point.marker": frozenset({"line", "radar", "scatter"}),
    "marker.lineWidth": frozenset({"line", "radar", "scatter"}),
    "series.lineWidth": frozenset({"line", "radar"}),
    "series.dashStyle": frozenset({"line", "radar"}),
    "series.legend": _ALL - {"pie", "donut"},
}


def applies(path: str, kind: str) -> bool:
    """Whether the field at ``path`` (a key of ``APPLIES``) has an effect on ``kind``."""
    return kind in APPLIES[path]


#: Field path → the values that mean the same as not writing the field, each with
#: the kinds it is neutral on (``None`` = every kind). ``null`` is neutral for every
#: field and is not listed. Only lint uses this: it does not report a neutral value
#: on a kind the field does not apply to. ``point`` is a ``pointOverrides`` entry.
NEUTRAL: dict[str, tuple[tuple[object, frozenset[str] | None], ...]] = {
    "stacked": ((False, None),),
    "horizontal": ((False, None),),
    "smooth": ((False, None),),
    "dataLabels": ((False, None),),
    "xAxis.gridlines": ((False, None),),
    "yAxis.gridlines": ((False, None),),
    "marker": (({}, None),),
    "series.pointOverrides": (({}, None),),
    "xAxis": (({}, None),),
    "yAxis": (({}, None),),
    "point": (({}, None),),
    "series.legend": ((True, None),),
    "series.dataLabels": ((False, None),),
    "point.dataLabel": ((False, None),),
    "series.marker": (({}, None),),
    "point.marker": (({}, None),),
    # python-pptx's template value, which the builder leaves on a stacked bar.
    "overlap": ((100, _STACKED_BAR_KINDS),),
}


def is_neutral(path: str, value, kind: str | None) -> bool:
    """Whether ``value`` at ``path`` means the same as not writing the field."""
    if value is None:
        return True
    for neutral, kinds in NEUTRAL.get(path, ()):
        if kinds is not None and kind not in kinds:
            continue
        if type(value) is type(neutral) and value == neutral:
            return True
    return False


# --- Enums ------------------------------------------------------------------------

#: Marker shapes: OOXML ``ST_MarkerStyle`` without ``auto`` and ``picture`` (``none`` = no marker).
MARKER_SHAPES = ("circle", "diamond", "triangle", "square", "x", "plus", "star", "dash", "dot", "none")

#: Line dash names the chart fields accept (the shape's friendly names).
DASH_STYLES = (
    "solid", "dash", "dot", "dash_dot", "dash_dot_dot",
    "long_dash", "long_dash_dot", "square_dot",
)

#: Dash name → the ``a:prstDash@val`` the builder writes.
DASH_TO_OOXML = {
    "solid": "solid",
    "dash": "dash",
    "dot": "sysDot",
    "dash_dot": "dashDot",
    "dash_dot_dot": "lgDashDotDot",
    "long_dash": "lgDash",
    "long_dash_dot": "lgDashDot",
    "square_dot": "sysDash",
}

# Every ST_PresetLineDashVal value; the three the builder never writes read as the
# nearest name.
_OOXML_TO_DASH = {
    **{ooxml: name for name, ooxml in DASH_TO_OOXML.items()},
    "dot": "dot",
    "sysDashDot": "dash_dot",
    "sysDashDotDot": "dash_dot_dot",
}


def dash_from_ooxml(value) -> str | None:
    """The dash name for an ``a:prstDash@val`` value, or ``None`` if it is not one."""
    return _OOXML_TO_DASH.get(value) if isinstance(value, str) else None


LEGEND_POSITIONS = ("bottom", "right", "left", "top")

#: What a data label can show (``c:showVal`` / ``showCatName`` / ``showSerName`` / ``showPercent``).
DATA_LABEL_CONTENT = ("value", "category", "series", "percent")

#: Kind → the data label ``position`` values it takes (PowerPoint's "Label Position" choices).
LABEL_POSITIONS: dict[str, tuple[str, ...]] = {
    "bar": ("center", "insideEnd", "insideBase", "outsideEnd"),
    "barHorizontal": ("center", "insideEnd", "insideBase", "outsideEnd"),
    "barStacked": ("center", "insideEnd", "insideBase"),
    "barStackedHorizontal": ("center", "insideEnd", "insideBase"),
    "line": ("center", "left", "right", "above", "below"),
    "scatter": ("center", "left", "right", "above", "below"),
    "pie": ("center", "insideEnd", "outsideEnd", "bestFit"),
    "area": (),
    "donut": (),
    "radar": (),
}

#: Label position → the ``c:dLblPos@val`` the builder writes.
LABEL_POSITION_TO_OOXML = {
    "center": "ctr", "insideEnd": "inEnd", "insideBase": "inBase", "outsideEnd": "outEnd",
    "bestFit": "bestFit", "above": "t", "below": "b", "left": "l", "right": "r",
}

#: Keys of the chart's ``style`` object.
STYLE_KEYS = (
    "gridlineColor", "gridlineWidth", "gridlineDash", "axisColor", "axisWidth",
    "font", "titleFont", "legendPosition",
)

#: Keys of a text object (``style.font``, ``style.titleFont``).
FONT_KEYS = ("size", "color")


# --- Validators -------------------------------------------------------------------

_HEX_COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")


def is_number(value) -> bool:
    """An int or float (not a bool) that is finite."""
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def is_int(value) -> bool:
    """An int that is not a bool."""
    return isinstance(value, int) and not isinstance(value, bool)


def is_hex_color(value) -> bool:
    """A ``#RRGGBB`` string."""
    return isinstance(value, str) and bool(_HEX_COLOR_RE.match(value))


def is_marker_size(value) -> bool:
    """An integer marker size in points, 2–72 (OOXML ``ST_MarkerSize``)."""
    return is_int(value) and 2 <= value <= 72


def is_line_width(value) -> bool:
    """A line width in points, 0 < w ≤ 1584 (OOXML ``ST_LineWidth``)."""
    return is_number(value) and 0 < value <= 1584


def is_font_size(value) -> bool:
    """A font size in points, 1–4000 (OOXML ``ST_TextFontSize``)."""
    return is_number(value) and 1 <= value <= 4000


# --- Resolvers --------------------------------------------------------------------


def _effective_kind(chart: dict) -> str:
    """The kind the builder draws: an unknown ``chartType`` is built as a bar."""
    return chart_kind(chart) or "bar"


def _valid_content(content, kind: str) -> list | None:
    """The ``content`` list if it is valid for ``kind``, else ``None``."""
    if not isinstance(content, list) or not 1 <= len(content) <= len(DATA_LABEL_CONTENT):
        return None
    if not all(isinstance(c, str) and c in DATA_LABEL_CONTENT for c in content):
        return None
    if len(set(content)) != len(content):
        return None
    kept = [c for c in content
            if f"dataLabels.content.{c}" not in APPLIES or applies(f"dataLabels.content.{c}", kind)]
    return kept or None


def _label_level(value, kind: str, state: bool, keys: dict, *, point: bool) -> bool:
    """Apply one level of the data label cascade; returns the new on/off state.

    ``false`` turns the labels off, ``true`` on, an object on with its valid keys
    laid over the inherited ones (``keys`` is updated in place). Any other value
    leaves the level as if it were not written.
    """
    if value is False:
        return False
    if value is True:
        return True
    if not isinstance(value, dict):
        return state
    content = _valid_content(value.get("content"), kind)
    if content is not None:
        keys["content"] = content
    number_format = value.get("numberFormat")
    if isinstance(number_format, str) and number_format:
        keys["numberFormat"] = number_format
    position = value.get("position")
    if isinstance(position, str) and position in LABEL_POSITIONS[kind]:
        keys["position"] = position
    text = value.get("text")
    if point and isinstance(text, str) and text:
        keys["text"] = text
    return True


def default_label_content(kind: str) -> list:
    """The ``content`` a data label shows by default: ``percent`` on pie and donut, else ``value``."""
    return ["percent"] if kind in ("pie", "donut") else ["value"]


def default_label_format(content) -> str | None:
    """The default ``numberFormat``: ``"0%"`` when ``content`` shows ``percent`` but not ``value``."""
    return "0%" if "percent" in content and "value" not in content else None


def resolve_data_labels(chart: dict, series: dict | None = None, point: dict | None = None) -> dict | None:
    """The data labels of a series (or of one of its points), or ``None`` for no labels.

    The cascade runs chart ``dataLabels`` → series ``dataLabels`` → point
    ``dataLabel``, starting with no labels: ``false`` turns them off, ``true`` on
    with the keys inherited so far, an object on with its keys laid over them
    (key by key; an invalid value, or a ``content`` value that has no effect on
    the kind, is as if not written). Returns ``{"content": [...],
    "numberFormat"?, "position"?, "text"?}``: ``content`` defaults to
    ``["percent"]`` on pie and donut and ``["value"]`` elsewhere; ``numberFormat``
    to ``"0%"`` when ``content`` shows ``percent`` but not ``value``; ``position``
    is kept only when the kind takes it (``LABEL_POSITIONS``); ``text`` comes
    from the point level only.
    """
    kind = _effective_kind(chart)
    keys: dict = {}
    state = False
    levels = [(chart, "dataLabels", False), (series, "dataLabels", False), (point, "dataLabel", True)]
    for obj, key, is_point in levels:
        if isinstance(obj, dict) and key in obj:
            state = _label_level(obj[key], kind, state, keys, point=is_point)
    if not state:
        return None
    content = keys.get("content") or default_label_content(kind)
    resolved: dict = {"content": content}
    number_format = keys.get("numberFormat") or default_label_format(content)
    if number_format:
        resolved["numberFormat"] = number_format
    for key in ("position", "text"):
        if key in keys:
            resolved[key] = keys[key]
    return resolved


def is_marker_fill(value) -> bool:
    """A marker ``fill``: ``#RRGGBB`` or ``"none"``."""
    return value == "none" or is_hex_color(value)


_MARKER_VALUES = {
    "shape": (lambda v: isinstance(v, str) and v in MARKER_SHAPES, "circle"),
    "size": (is_marker_size, 8),
    "lineWidth": (is_line_width, 1.5),
    "fill": (is_marker_fill, None),
}


def resolve_marker(chart: dict, series: dict | None = None, point: dict | None = None) -> dict:
    """The marker of a line, radar or scatter series or point.

    Returns ``{"shape", "size", "lineWidth", "fill"?}``: each key is the valid value
    of the lowest level that writes it (point → series → chart ``marker``), else
    its default (``circle``, 8, 1.5 pt). ``fill`` (``"none"`` or ``#RRGGBB``) is
    present only when a level writes it; without it the marker is filled with its
    border colour.
    """
    resolved: dict = {}
    for key, (valid, default) in _MARKER_VALUES.items():
        value = default
        for obj in (chart, series, point):
            marker = obj.get("marker") if isinstance(obj, dict) else None
            if isinstance(marker, dict) and valid(marker.get(key)):
                value = marker[key]
        if value is not None:
            resolved[key] = value
    return resolved


_SERIES_VALUES = {
    "lineWidth": (is_line_width, 2.5),
    "dashStyle": (lambda v: isinstance(v, str) and v in DASH_STYLES, "solid"),
}


def resolve_series_value(key: str, chart: dict, series: dict | None, kind: str | None):
    """The ``lineWidth`` or ``dashStyle`` of a line or radar series.

    The series' value when valid, else the chart's, else the default (2.5 pt,
    ``solid``). ``None`` on other kinds: the chart's value is the default of a
    line, not of a border.
    """
    valid, default = _SERIES_VALUES[key]
    if kind not in ("line", "radar"):
        return None
    for obj in (series, chart):
        value = obj.get(key) if isinstance(obj, dict) else None
        if valid(value):
            return value
    return default


def plotted_index(points) -> dict[int, int]:
    """JSON index → plotted position of a scatter series' ``points``.

    The builder plots only ``[x, y]`` points of two finite numbers (the rule of
    ``chart.is_xy_point``), so a point override's JSON index maps to the position
    among those; a point that is not plotted has no entry.
    """
    mapping: dict[int, int] = {}
    if not isinstance(points, list):
        return mapping
    for j, pt in enumerate(points):
        if isinstance(pt, (list, tuple)) and len(pt) == 2 and all(is_number(v) for v in pt):
            mapping[j] = len(mapping)
    return mapping


def legend_entry_index(kind: str, series_index: int, series_count: int) -> int:
    """The ``c:legendEntry/c:idx`` of a series' legend entry.

    A horizontal bar (clustered or stacked) counts its legend entries from the
    last series (V38), every other kind in series order. The mapping is its own
    inverse, so the converter maps an entry back with the same call.
    """
    if kind in ("barHorizontal", "barStackedHorizontal"):
        return series_count - 1 - series_index
    return series_index


def _hex_rgb(value: str) -> tuple[int, int, int]:
    value = value.lstrip("#")
    return int(value[0:2], 16), int(value[2:4], 16), int(value[4:6], 16)


def _hex(value: str) -> str:
    return "#" + value.lstrip("#").upper()


def muted_text(text_hex: str, background_hex: str) -> str:
    """The muted text colour: text and background mixed 1:1, as ``#RRGGBB``."""
    text, background = _hex_rgb(text_hex), _hex_rgb(background_hex)
    return "#" + "".join(f"{(t + b) // 2:02X}" for t, b in zip(text, background))


#: Text places: the chart title, the axis titles, tick labels, the legend and data labels.
TEXT_PLACES = ("title", "axisTitle", "tickLabels", "legend", "dataLabels")


def default_text(place: str, elem: dict, text_hex: str, background_hex: str, halfwidth: str | None) -> dict:
    """The default text object at ``place``: the keys the builder writes unless the JSON sets them.

    ``title`` is 14 pt in the text colour; ``axisTitle`` (text colour),
    ``tickLabels`` (muted), ``dataLabels`` (text colour) and ``legend`` (muted) are
    10 pt; every place uses the deck's half-width font (``family``). A chart rebuilt
    from extracted JSON carries ``_chartFontSize`` (hundredths of a point): then axis
    titles, tick and data labels default to that size only, and the title to no
    colour; the legend keeps its defaults.
    """
    if place not in TEXT_PLACES:
        raise ValueError(f"unknown text place: {place!r}")
    chart_font_size = elem.get("_chartFontSize") if isinstance(elem, dict) else None
    text = _hex(text_hex)
    muted = muted_text(text_hex, background_hex)
    family = {"family": halfwidth} if halfwidth else {}
    if place == "legend":
        return {"size": 10, "color": muted, **family}
    if place == "title":
        if chart_font_size is not None:
            return {"size": 14, **family}
        return {"size": 14, "color": text, **family}
    if chart_font_size is not None:
        return {"size": chart_font_size / 100} if is_number(chart_font_size) and chart_font_size else {}
    return {"size": 10, "color": muted if place == "tickLabels" else text, **family}


def _valid_font(value) -> dict:
    """The valid ``size`` / ``color`` keys of a text object."""
    if not isinstance(value, dict):
        return {}
    font = {}
    if is_font_size(value.get("size")):
        font["size"] = value["size"]
    if is_hex_color(value.get("color")):
        font["color"] = value["color"]
    return font


def resolve_text(place: str, elem: dict, *, axis: str | None = None, series: int | None = None,
                 point: int | None = None, line: int | None = None) -> dict:
    """The text keys the JSON writes for ``place`` (valid ``size`` / ``color`` only).

    The title takes ``style.titleFont`` over ``style.font`` without its ``size`` (the
    title stays 14 pt unless ``titleFont`` sizes it); the other places take
    ``style.font``. The builder writes ``{**default_text(...), **resolve_text(...)}``.
    ``axis`` (``"xAxis"`` / ``"yAxis"``), ``series``, ``point`` and ``line`` name the
    instance of the place; ``style.font`` is the same for every instance.
    """
    if place not in TEXT_PLACES:
        raise ValueError(f"unknown text place: {place!r}")
    style = elem.get("style") if isinstance(elem, dict) else None
    style = style if isinstance(style, dict) else {}
    font = _valid_font(style.get("font"))
    if place != "title":
        return font
    font.pop("size", None)
    return {**font, **_valid_font(style.get("titleFont"))}


def point_index_limit(elem: dict, series: dict) -> int:
    """The number of points a ``pointOverrides`` index must stay below.

    A scatter series: its ``points`` count. Other charts: the ``categories`` count,
    or, without categories, the longest series' ``values`` (the builder names that
    many categories ``Cat1…``).
    """
    if chart_kind(elem) == "scatter":
        points = series.get("points") if isinstance(series, dict) else None
        return len(points) if isinstance(points, list) else 0
    categories = elem.get("categories")
    if isinstance(categories, list) and categories:
        return len(categories)
    all_series = elem.get("series")
    lengths = [len(s["values"]) for s in all_series if isinstance(s, dict) and isinstance(s.get("values"), list)
               ] if isinstance(all_series, list) else []
    return max(lengths, default=0)


# --- Keys each place accepts ----------------------------------------------------

#: Keys of an axis object (``xAxis`` / ``yAxis``).
AXIS_KEYS = ("title", "min", "max", "majorUnit", "gridlines", "line", "tickMark")

#: Keys of a series.
SERIES_KEYS = ("name", "values", "points", "color", "dataLabels", "marker", "lineWidth", "dashStyle",
               "legend", "pointOverrides")

#: Keys of a ``pointOverrides`` entry.
POINT_KEYS = ("color", "gradient", "marker", "dataLabel")

#: Keys of a chart's or a series' ``dataLabels`` object.
DATA_LABEL_KEYS = ("content", "position", "numberFormat")

#: Keys of a point's ``dataLabel`` object.
POINT_LABEL_KEYS = ("content", "position", "numberFormat", "text")

#: Keys of a ``marker`` object (chart, series, point).
MARKER_KEYS = ("shape", "size", "fill", "lineWidth")


def is_gradient(value) -> bool:
    """A gradient object (a shape's ``gradient``) with two or more stops, each ``#RRGGBB``."""
    if not isinstance(value, dict):
        return False
    stops = value.get("stops")
    return (isinstance(stops, list) and len(stops) >= 2
            and all(isinstance(s, dict) and is_hex_color(s.get("color")) for s in stops))


# --- Old field names (§4) ---------------------------------------------------------

#: Old field path → the kinds where the builder before stage 1a read it with an
#: effect. The builder no longer reads these names; lint names the replacement
#: (``rename_hint``). Paths: an element key, ``style.<key>`` or ``series.<key>``.
RENAMED: dict[str, frozenset[str]] = {
    "valueAxis": _WITH_AXES,
    "categoryAxis": _WITH_AXES,
    "markers": frozenset({"line", "radar"}),
    "numberFormat": _ALL - {"scatter"},
    "titleFontSize": _ALL,
    "titleFontColor": _ALL,
    "style.markerSize": frozenset({"line", "radar", "scatter"}),
    "style.lineWidth": frozenset({"line", "radar"}),
    "style.gapWidth": _BAR_KINDS,
    "style.fontColor": _ALL,
    "style.fontSize": _ALL,
    "series.pointColors": _BAR_KINDS | {"pie", "donut"},
    "series.colors": frozenset({"pie", "donut"}),
    "series._pointXml": _BAR_KINDS,
}

_KIND_NAMES = {
    "bar": "bar", "barHorizontal": "horizontal bar", "barStacked": "stacked bar",
    "barStackedHorizontal": "stacked horizontal bar", "line": "line", "area": "area",
    "pie": "pie", "donut": "donut", "radar": "radar", "scatter": "scatter",
}


def kind_label(kind: str) -> str:
    """``kind`` as an English noun phrase: ``a horizontal bar chart``."""
    name = _KIND_NAMES[kind]
    return f"{'an' if name[0] in 'aeiou' else 'a'} {name} chart"


def kinds_label(kinds) -> str:
    """A set of kinds in English: ``line, radar and scatter charts`` (the four bars are ``bar``)."""
    kinds = set(kinds)
    names = []
    if _BAR_KINDS <= kinds:
        names.append("bar")
        kinds -= _BAR_KINDS
    names += [_KIND_NAMES[k] for k in KINDS if k in kinds]
    text = names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]
    return f"{text} charts"


def path_text(path) -> str:
    """A path tuple as text: ``series[0].pointOverrides["1"].color``."""
    out = ""
    for i, step in enumerate(path):
        if isinstance(step, int):
            out += f"[{step}]"
        elif i and isinstance(path[i - 1], str) and path[i - 1] == "pointOverrides":
            out += f'["{step}"]'
        else:
            out += f".{step}" if out else step
    return out


def _renamed_key(path: tuple) -> str:
    if len(path) == 1:
        return path[0]
    if len(path) == 2 and path[0] == "style":
        return f"style.{path[1]}"
    if len(path) == 3 and path[0] == "series" and isinstance(path[1], int):
        return f"series.{path[2]}"
    return ""


def _get(elem: dict, path: tuple):
    value = elem
    for step in path:
        value = value[step]
    return value


def _apply_hint(elem: dict, hint: dict) -> dict:
    """A copy of ``elem`` with ``hint`` applied (remove the old path, then set each leaf)."""
    import copy
    out = copy.deepcopy(elem)
    *parent, last = hint["remove"]
    _get(out, tuple(parent)).pop(last, None)
    for leaf, value in hint["set"]:
        node = out
        for i, step in enumerate(leaf[:-1]):
            if isinstance(step, int) or isinstance(leaf[i + 1], int):  # a list and its index
                node = node[step]
                continue
            if not isinstance(node.get(step), dict):
                node[step] = {}
            node = node[step]
        node[leaf[-1]] = copy.deepcopy(value)
    return out


def _display_path(leaf: tuple) -> tuple:
    """The part of a leaf path a message shows whole: ``yAxis``, ``style.font``, ``series[0].pointOverrides``."""
    if leaf[0] == "style":
        return leaf[:2]
    if leaf[0] == "series":
        return leaf[:3]
    return leaf[:1]


#: A hint's reason when the rewrite would equal the new default (§4 rule 2).
_SAME_AS_DEFAULT = "same as default"


def _is_point_key(key, limit: int) -> bool:
    return isinstance(key, str) and key.isascii() and key.isdigit() and int(key) < limit


def _hint_value_axis(elem, path, value, kind):
    if kind not in RENAMED[path[0]]:
        return f"{kind_label(kind)} has no axes"
    if not isinstance(value, dict):
        return "it is not an object, so the build never read it"
    horizontal = kind in ("barHorizontal", "barStackedHorizontal")
    if path[0] == "valueAxis":
        target = "xAxis" if horizontal else "yAxis"
        kept = {k: value[k] for k in ("min", "max", "majorUnit") if value.get(k) is not None}
        if value.get("gridlines") is False:
            kept["gridlines"] = False
        for key in ("line", "tickMark"):
            if value.get(key) == "none":
                kept[key] = "none"
    else:
        target = "yAxis" if horizontal else "xAxis"
        kept = {"tickMark": "none"} if value.get("tickMark") == "none" else {}
    if not kept:
        return ("the build read only its tickMark: \"none\"" if path[0] == "categoryAxis"
                else _SAME_AS_DEFAULT)
    return [((target, key), v) for key, v in kept.items()]


def _hint_markers(elem, path, value, kind):
    if kind not in RENAMED["markers"]:
        return f"markers were read on line and radar charts only, not on {kind_label(kind)}"
    if value:
        return "markers are drawn by default"
    return [(("marker", "shape"), "none")]


def _hint_number_format(elem, path, value, kind):
    if kind == "scatter":
        return "a scatter chart drew no data labels"
    if not elem.get("dataLabels"):
        return "it formatted data labels only, and this chart shows none"
    if not isinstance(value, str) or not value:
        return "it is not a format string"
    if kind in ("pie", "donut"):
        if "%" not in value:
            return [(("dataLabels", "content"), ["value"]), (("dataLabels", "numberFormat"), value)]
        if value == "0%":
            return _SAME_AS_DEFAULT
    return [(("dataLabels", "numberFormat"), value)]


def _hint_title_font(elem, path, value, kind):
    if not elem.get("title"):
        return "the chart has no title"
    key = "size" if path[0] == "titleFontSize" else "color"
    if not value or (key == "size" and value == 14):
        return _SAME_AS_DEFAULT
    return [(("style", "titleFont", key), value)]


def _hint_marker_size(elem, path, value, kind):
    if kind not in RENAMED["style.markerSize"]:
        return f"markers were drawn on line, radar and scatter charts only, not on {kind_label(kind)}"
    if kind in ("line", "radar") and "markers" in elem and not elem["markers"]:
        return "this chart drew no markers (markers: false)"
    if not value:
        return _SAME_AS_DEFAULT
    if not is_number(value):
        return "it is not a marker size"
    size = min(72, max(2, math.floor(value + 0.5)))
    if size == 8:
        return _SAME_AS_DEFAULT
    return [(("marker", "size"), size)]


def _hint_line_width(elem, path, value, kind):
    if kind not in RENAMED["style.lineWidth"]:
        return f"it set the line of line and radar charts only, not of {kind_label(kind)}"
    if not value or value == 2.5:
        return _SAME_AS_DEFAULT
    if not is_number(value):
        return "it is not a line width"
    return [(("lineWidth",), value)]


def _hint_gap_width(elem, path, value, kind):
    if kind not in RENAMED["style.gapWidth"]:
        return f"it set the gap of bar charts only, not of {kind_label(kind)}"
    if elem.get("gapWidth"):
        return "the element's gapWidth won over it"
    default = 60 if kind in _STACKED_BAR_KINDS else 80
    if not value or value == default:
        return _SAME_AS_DEFAULT
    if not is_int(value):
        return "it is not a gap width"
    return [(("gapWidth",), value)]


def _hint_font(elem, path, value, kind):
    key = "color" if path[1] == "fontColor" else "size"
    if not value or (key == "size" and value == 10):
        return _SAME_AS_DEFAULT
    return [(("style", "font", key), value)]


def _hint_point_colors(elem, path, value, kind):
    index = path[1]
    if kind not in RENAMED["series.pointColors"]:
        return f"point colours were not drawn on {kind_label(kind)}"
    if kind in ("pie", "donut") and index != 0:
        return "a pie or donut read the point colours of its first series only"
    if not isinstance(value, dict):
        return "it is not an object"
    series = elem["series"][index]
    limit = point_index_limit(elem, series)
    covered = 0
    if kind in ("pie", "donut") and isinstance(series.get("colors"), list):
        covered = len(series["colors"])
    # An index pointOverrides already fills keeps it: that is what the build draws, and
    # it is where the colors hint (or a _pointXml gradient, which won over pointColors)
    # went when it was applied first.
    overrides = series.get("pointOverrides")
    taken = {k for k, v in overrides.items() if isinstance(v, dict) and ("color" in v or "gradient" in v)
             } if isinstance(overrides, dict) else set()
    sets = [(("series", index, "pointOverrides", k, "color"), c) for k, c in value.items()
            if _is_point_key(k, limit) and int(k) >= covered and k not in taken and is_hex_color(c)]
    return sets or "none of its entries was a drawn point colour"


def _hint_colors(elem, path, value, kind):
    index = path[1]
    if kind not in RENAMED["series.colors"] or index != 0:
        return "it was read on the first series of a pie or donut only"
    if not isinstance(value, list):
        return "it is not a list"
    limit = point_index_limit(elem, elem["series"][index])
    sets = [(("series", index, "pointOverrides", str(j), "color"), c)
            for j, c in enumerate(value[:limit]) if is_hex_color(c)]
    return sets or "none of its entries was a drawn slice colour"


def _hint_point_xml(elem, path, value, kind):
    if kind not in RENAMED["series._pointXml"]:
        return f"point fills were not drawn on {kind_label(kind)}"
    return []


_HINTS = {
    "valueAxis": _hint_value_axis,
    "categoryAxis": _hint_value_axis,
    "markers": _hint_markers,
    "numberFormat": _hint_number_format,
    "titleFontSize": _hint_title_font,
    "titleFontColor": _hint_title_font,
    "style.markerSize": _hint_marker_size,
    "style.lineWidth": _hint_line_width,
    "style.gapWidth": _hint_gap_width,
    "style.fontColor": _hint_font,
    "style.fontSize": _hint_font,
    "series.pointColors": _hint_point_colors,
    "series.colors": _hint_colors,
    "series._pointXml": _hint_point_xml,
}


def rename_hint(elem: dict, path) -> dict:
    """How to rewrite the old field at ``path`` (a key of ``RENAMED``) on this chart.

    ``path`` is a tuple of ``str`` / ``int`` steps: ``("valueAxis",)``,
    ``("style", "markerSize")``, ``("series", 0, "pointColors")``. Returns
    ``{"remove": path, "set": [(leaf path, value), ...], "message": str}``: remove the
    old key, then set each leaf (a leaf under a value that is not an object replaces
    it with ``{}`` first). The rewrite is offered only where the old builder read the
    field with an effect; ``set`` is empty when it had none, or when the rewrite
    would equal the new default (§4).
    """
    path = tuple(path)
    key = _renamed_key(path)
    if key not in _HINTS:
        raise KeyError(f"not an old chart field: {path!r}")
    kind = chart_kind(elem) or "bar"
    sets = _HINTS[key](elem, path, _get(elem, path), kind)
    old = path_text(path)
    head = f"`{old}` is an old chart field name; the build does not read the old name."
    if sets == _SAME_AS_DEFAULT:
        return {"remove": path, "set": [],
                "message": f"{head} On this chart the new default gives the same result: remove it."}
    if isinstance(sets, str):
        return {"remove": path, "set": [],
                "message": f"{head} It had no effect on this chart ({sets}): remove it."}
    if not sets:  # _pointXml on a bar chart: the gradient is written again by hand
        return {"remove": path, "set": [], "message": (
            f"{head} Write each point's fill as `series[{path[1]}].pointOverrides[\"<index>\"].gradient`, "
            "a gradient object as a shape's `gradient` takes, and remove it.")}
    hint = {"remove": path, "set": sets}
    after = _apply_hint(elem, hint)
    shown = list(dict.fromkeys(_display_path(leaf) for leaf, _ in sets))
    rewritten = ", ".join(
        f"`{path_text(p)}: {json.dumps(_get(after, p), ensure_ascii=False)}`" for p in shown)
    hint["message"] = f"{head} On this chart write {rewritten} instead and remove `{old}`."
    return hint
