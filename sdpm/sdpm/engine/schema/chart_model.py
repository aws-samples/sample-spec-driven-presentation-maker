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


# --- Which fields apply to which kinds (stage 1a) --------------------------------

_ALL = frozenset(KINDS)
_WITH_AXES = _ALL - {"pie", "donut"}

#: Field path → the kinds the field has an effect on. Paths are dotted:
#: ``xAxis.min`` is a key of the ``xAxis`` object, ``series.color`` a key of every
#: series, ``point.color`` a key of a ``pointOverrides`` entry and
#: ``dataLabels.content.percent`` one value of the chart's ``dataLabels.content``.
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
    "dataLabels": _ALL - {"scatter"},
    "dataLabels.content.percent": frozenset({"pie", "donut"}),
    "dataLabels.content.category": _ALL - {"scatter"},
    "marker": frozenset({"line", "radar", "scatter"}),
    "lineWidth": frozenset({"line", "radar"}),
    "dashStyle": frozenset({"line", "radar"}),
    "series.color": _ALL - {"pie", "donut"},
    "series.pointOverrides": _ALL,
    "point.color": _BAR_KINDS | {"pie", "donut"},
    "point.gradient": _BAR_KINDS | {"pie", "donut"},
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

#: Marker shapes of stage 1a (``none`` = no marker).
MARKER_SHAPES = ("circle", "none")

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

#: Keys of the chart's ``style`` object (stage 1a).
STYLE_KEYS = (
    "gridlineColor", "gridlineWidth", "gridlineDash", "axisColor", "axisWidth",
    "font", "titleFont", "legendPosition",
)

#: Keys of a text object (``style.font``, ``style.titleFont``) in stage 1a.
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


def resolve_data_labels(chart: dict, series: dict | None = None, point: dict | None = None) -> dict | None:
    """The data labels a chart's series show, or ``None`` for no labels.

    Returns ``{"content": [...], "numberFormat"?: str}``. ``dataLabels: true`` takes
    every default; an object overrides them key by key (an invalid value, or a
    ``content`` value that has no effect on the chart's kind, falls back to the
    default); ``false`` or any other value means no labels. Defaults: ``content``
    is ``["percent"]`` on pie and donut, ``["value"]`` elsewhere; ``numberFormat``
    is ``"0%"`` when ``content`` shows ``percent`` but not ``value``.

    ``series`` and ``point`` are the lower levels of the cascade; stage 1a has no
    label keys there, so the result is the chart's.
    """
    value = chart.get("dataLabels") if isinstance(chart, dict) else None
    if value is not True and not isinstance(value, dict):
        return None
    kind = _effective_kind(chart)
    options = value if isinstance(value, dict) else {}
    content = _valid_content(options.get("content"), kind)
    if content is None:
        content = ["percent"] if kind in ("pie", "donut") else ["value"]
    resolved: dict = {"content": content}
    number_format = options.get("numberFormat")
    if isinstance(number_format, str) and number_format:
        resolved["numberFormat"] = number_format
    elif "percent" in content and "value" not in content:
        resolved["numberFormat"] = "0%"
    return resolved


def resolve_marker(chart: dict, series: dict | None = None, point: dict | None = None) -> dict:
    """The marker of a line, radar or scatter series: ``{"shape", "size"}``.

    Each key is the chart's ``marker`` value when valid, else its default
    (``circle``, 8). ``series`` and ``point`` are the lower levels of the cascade;
    stage 1a has no marker keys there.
    """
    marker = chart.get("marker") if isinstance(chart, dict) else None
    marker = marker if isinstance(marker, dict) else {}
    shape = marker.get("shape")
    size = marker.get("size")
    return {
        "shape": shape if isinstance(shape, str) and shape in MARKER_SHAPES else "circle",
        "size": size if is_marker_size(size) else 8,
    }


_SERIES_VALUES = {
    "lineWidth": (is_line_width, 2.5),
    "dashStyle": (lambda v: isinstance(v, str) and v in DASH_STYLES, "solid"),
}


def resolve_series_value(key: str, chart: dict, series: dict | None, kind: str | None):
    """The ``lineWidth`` or ``dashStyle`` of a line or radar series.

    The chart's value when valid, else the default (2.5 pt, ``solid``). ``None`` on
    other kinds: the chart's value is the default of a line, not of a border.
    ``series`` is the lower level of the cascade; stage 1a has no series key.
    """
    valid, default = _SERIES_VALUES[key]
    if kind not in ("line", "radar"):
        return None
    value = chart.get(key) if isinstance(chart, dict) else None
    return value if valid(value) else default


def _hex_rgb(value: str) -> tuple[int, int, int]:
    value = value.lstrip("#")
    return int(value[0:2], 16), int(value[2:4], 16), int(value[4:6], 16)


def _hex(value: str) -> str:
    return "#" + value.lstrip("#").upper()


def muted_text(text_hex: str, background_hex: str) -> str:
    """The muted text colour: text and background mixed 1:1, as ``#RRGGBB``."""
    text, background = _hex_rgb(text_hex), _hex_rgb(background_hex)
    return "#" + "".join(f"{(t + b) // 2:02X}" for t, b in zip(text, background))


#: Text places of stage 1a.
TEXT_PLACES = ("title", "tickLabels", "dataLabels", "legend")


def default_text(place: str, elem: dict, text_hex: str, background_hex: str, halfwidth: str | None) -> dict:
    """The default text object at ``place``: the keys the builder writes unless the JSON sets them.

    ``title`` is 14 pt in the text colour; ``tickLabels`` (muted), ``dataLabels``
    (text colour) and ``legend`` (muted) are 10 pt; every place uses the deck's
    half-width font (``family``). A chart rebuilt from extracted JSON carries
    ``_chartFontSize`` (hundredths of a point): then tick and data labels default to
    that size only, and the title to no colour; the legend keeps its defaults.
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


def resolve_text(place: str, elem: dict) -> dict:
    """The text keys the JSON writes for ``place`` (valid ``size`` / ``color`` only).

    The title takes ``style.titleFont`` over ``style.font`` without its ``size`` (the
    title stays 14 pt unless ``titleFont`` sizes it); the other places take
    ``style.font``. The builder writes ``{**default_text(...), **resolve_text(...)}``.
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
