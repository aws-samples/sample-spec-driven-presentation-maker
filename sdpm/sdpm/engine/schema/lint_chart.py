# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Chart lint: the checks of a ``chart`` element (``lint.py`` dispatches here).

The chart rules read the shared model in ``chart_model``, so lint reports a field
exactly where the builder ignores it:

- ``chart-field-no-effect``: a field that has no effect on the chart's kind
  (``chart_model.APPLIES``), unless its value means "not written" (``NEUTRAL``).
- ``chart-renamed-field``: an old field name (``chart_model.RENAMED``), with the
  rewrite for this chart (``chart_model.rename_hint``).
- ``chart-unknown-field``: a key the place does not take (axes, series, point
  overrides, ``dataLabels``, ``marker``, ``style``, ``style.font``, ``style.titleFont``).
- ``chart-invalid-value``: a value outside its type, range or names, for a field
  that has an effect on the kind.

A chart the builder restores from ``_chartXml`` gets none of these four: its JSON
has no effect, and editing a key to satisfy lint would rebuild it from the JSON and
lose the original look.
"""

from __future__ import annotations

import json

from sdpm.engine.schema import chart_model as cm
from sdpm.engine.schema.chart import chart_edit_ignored, is_xy_point, restores_chart_xml

_CHART_TYPES = set(cm.CHART_TYPES)

# Old names at each level, which chart-renamed-field reports instead of chart-unknown-field.
_RENAMED_STYLE = {p.split(".", 1)[1] for p in cm.RENAMED if p.startswith("style.")}
_RENAMED_SERIES = {p.split(".", 1)[1] for p in cm.RENAMED if p.startswith("series.")}
_RENAMED_ELEMENT = [p for p in cm.RENAMED if "." not in p]

_ELEMENT_FIELDS = [p for p in cm.APPLIES if "." not in p]
_LABELS_HINT = " Data labels are set for the whole chart with the chart's `dataLabels`."


def _diag(slide: int, element: int, rule: str, message: str) -> dict:
    return {"slide": slide, "element": element, "rule": rule, "message": message}


def _keys(keys) -> str:
    return ", ".join(f"`{k}`" for k in keys)


def _show(value) -> str:
    return json.dumps(value, ensure_ascii=False, default=str)


class _ChartLint:
    """The checks of one chart element; ``new_rules`` is False for a restored chart."""

    def __init__(self, si: int, ei: int, elem: dict):
        self.si, self.ei, self.elem = si, ei, elem
        self.kind = cm.chart_kind(elem)
        self.new_rules = not restores_chart_xml(elem)
        self.results: list[dict] = []

    def add(self, rule: str, message: str) -> None:
        self.results.append(_diag(self.si, self.ei, rule, message))

    def new(self, rule: str, message: str) -> None:
        """Report one of the four model rules (not on a chart restored from ``_chartXml``)."""
        if self.new_rules:
            self.add(rule, message)

    def applies(self, path: str) -> bool | None:
        """Whether ``path`` has an effect on the kind; ``None`` when the kind is unknown."""
        return None if self.kind is None else cm.applies(path, self.kind)

    # --- chart-field-no-effect ---------------------------------------------------

    def no_effect(self, where: str, path: str, value, extra: str = "") -> bool:
        """Report ``where`` if ``path`` has no effect on the kind; True when it has none."""
        if self.kind is None or cm.applies(path, self.kind):
            return False
        if not cm.is_neutral(path, value, self.kind):
            self.new("chart-field-no-effect",
                     f"`{where}` has no effect on {cm.kind_label(self.kind)}; it works on "
                     f"{cm.kinds_label(cm.APPLIES[path])}.{extra} Remove it.")
        return True

    # --- chart-invalid-value -----------------------------------------------------

    def invalid(self, where: str, value, expected: str) -> None:
        self.new("chart-invalid-value", f"`{where}` is {_show(value)}; {expected}.")

    def check(self, where: str, value, valid, expected: str) -> None:
        if value is not None and not valid(value):
            self.invalid(where, value, expected)

    # --- chart-unknown-field -----------------------------------------------------

    def unknown(self, where: str, obj: dict, known, place: str, skip=(), hint: str = "") -> None:
        for key in obj:
            if not isinstance(key, str) or key.startswith("_") or key in known or key in skip:
                continue
            extra = hint if key in ("dataLabels", "dataLabel") else ""
            self.new("chart-unknown-field",
                     f"`{where}.{key}` is not a chart field; {place} takes {_keys(known)}.{extra}")

    # --- The element -------------------------------------------------------------

    def run(self) -> list[dict]:
        self.existing_rules()
        self.renamed()
        self.element_fields()
        self.axes()
        self.data_labels()
        self.marker()
        self.style()
        self.series()
        return self.results

    def existing_rules(self) -> None:
        elem, ct = self.elem, self.elem.get("chartType")
        if ct is None:
            self.add("chart-missing-chartType",
                     "chart element has no 'chartType'. Specify bar, line, pie, donut, radar, area, or scatter.")
        elif ct not in _CHART_TYPES:
            self.add("chart-invalid-chartType",
                     f"chartType '{ct}' is not valid. Allowed: {sorted(_CHART_TYPES)}")

        series = elem.get("series")
        if not series:
            self.add("chart-missing-series", "chart element has no 'series' data.")
        elif not isinstance(series, list):
            self.add("chart-series-not-object",
                     f"chart 'series' must be a list of objects, got {type(series).__name__}.")
        elif ct == "scatter":
            for i, s in enumerate(series):
                if not isinstance(s, dict):
                    self.add("chart-series-not-object",
                             f"series[{i}] must be an object with 'points', got {type(s).__name__}.")
                    continue
                points = s.get("points")
                if not points or not isinstance(points, list):
                    self.add("chart-missing-points",
                             f"scatter series[{i}] has no 'points' (expected a list of [x, y] pairs).")
                else:
                    for j, pt in enumerate(points):
                        if not is_xy_point(pt):
                            self.add("chart-invalid-point",
                                     f"scatter series[{i}] points[{j}] is {json.dumps(pt, default=str)}, "
                                     "not [x, y] with two numbers; the build skips it.")
        else:
            cats = elem.get("categories", [])
            if cats:
                n_cats = len(cats)
                for i, s in enumerate(series):
                    if not isinstance(s, dict):
                        self.add("chart-series-not-object",
                                 f"series[{i}] must be an object with 'values', got {type(s).__name__}.")
                        continue
                    vals = s.get("values", [])
                    if len(vals) != n_cats:
                        self.add("chart-series-values-mismatch",
                                 f"series[{i}] has {len(vals)} values but categories has {n_cats}.")

        for k in ("x", "y"):
            if k not in elem:
                self.add(f"chart-missing-{k}", f"chart element missing '{k}'.")
        if chart_edit_ignored(elem):
            self.add(
                "chart-edit-ignored",
                "this chart was read back from a PPTX as a chart type or combination of plots that "
                "chartType cannot describe, so the build keeps the original chart from _chartXml and "
                "the edits to its JSON are not applied. Delete _chartXml to build it from its JSON "
                f"as a '{ct}' chart instead (the original chart type and styling are then lost).")

    def series_list(self) -> list[tuple[int, dict]]:
        series = self.elem.get("series")
        if not isinstance(series, list):
            return []
        return [(i, s) for i, s in enumerate(series) if isinstance(s, dict)]

    def renamed(self) -> None:
        paths = [(key,) for key in _RENAMED_ELEMENT if key in self.elem]
        style = self.elem.get("style")
        if isinstance(style, dict):
            paths += [("style", key) for key in style if key in _RENAMED_STYLE]
        for i, s in self.series_list():
            paths += [("series", i, key) for key in s if key in _RENAMED_SERIES]
        for path in paths:
            self.new("chart-renamed-field", cm.rename_hint(self.elem, path)["message"])

    def element_fields(self) -> None:
        elem = self.elem
        for path in _ELEMENT_FIELDS:
            if path in elem:
                self.no_effect(path, path, elem[path])
        if self.applies("holeSize"):
            self.check("holeSize", elem.get("holeSize"), lambda v: cm.is_int(v) and 10 <= v <= 90,
                       "use an integer from 10 to 90 (the hole in % of the donut)")
        if self.applies("gapWidth"):
            self.check("gapWidth", elem.get("gapWidth"), lambda v: cm.is_int(v) and 0 <= v <= 500,
                       "use an integer from 0 to 500 (the gap between bars in % of a bar)")
        if self.applies("overlap"):
            self.check("overlap", elem.get("overlap"), lambda v: cm.is_int(v) and -100 <= v <= 100,
                       "use an integer from -100 to 100 (the overlap of clustered bars in %)")
        if self.applies("lineWidth"):
            self.check("lineWidth", elem.get("lineWidth"), cm.is_line_width,
                       "use a number of points above 0, up to 1584")
        if self.applies("dashStyle"):
            self.check("dashStyle", elem.get("dashStyle"), lambda v: v in cm.DASH_STYLES,
                       f"use one of {_keys(cm.DASH_STYLES)}")

    def axes(self) -> None:
        for name in ("xAxis", "yAxis"):
            axis = self.elem.get(name)
            if axis is None or self.applies(name) is False:
                continue
            if not isinstance(axis, dict):
                if self.kind is not None:
                    self.invalid(name, axis, "use an axis object")
                continue
            self.unknown(name, axis, cm.AXIS_KEYS, "an axis")
            if self.kind is None:
                continue
            other = "yAxis" if name == "xAxis" else "xAxis"
            for key in cm.AXIS_KEYS:
                if key not in axis:
                    continue
                path, extra = f"{name}.{key}", ""
                if cm.applies(f"{other}.{key}", self.kind):
                    extra = (f" On {cm.kind_label(self.kind)} the value axis is `{other}`."
                             if key in ("min", "max", "majorUnit") else f" Use `{other}.{key}`.")
                self.no_effect(path, path, axis[key], extra)
            self.axis_values(name, axis)

    def axis_values(self, name: str, axis: dict) -> None:
        if cm.applies(f"{name}.min", self.kind):
            for key in ("min", "max"):
                self.check(f"{name}.{key}", axis.get(key), cm.is_number, "use a finite number")
            self.check(f"{name}.majorUnit", axis.get("majorUnit"), lambda v: cm.is_number(v) and v > 0,
                       "use a positive number")
            low, high = axis.get("min"), axis.get("max")
            if cm.is_number(low) and cm.is_number(high) and low >= high:
                self.new("chart-invalid-value",
                         f"`{name}.min` ({_show(low)}) is not below `{name}.max` ({_show(high)}); "
                         "the build then scales the axis itself.")
        if cm.applies(f"{name}.gridlines", self.kind):
            self.check(f"{name}.gridlines", axis.get("gridlines"), lambda v: isinstance(v, bool),
                       "use true or false")
        if cm.applies(f"{name}.line", self.kind):
            self.check(f"{name}.line", axis.get("line"), lambda v: v == "none",
                       "use \"none\" to hide the axis line")
        if cm.applies(f"{name}.tickMark", self.kind):
            self.check(f"{name}.tickMark", axis.get("tickMark"), lambda v: v == "none",
                       "use \"none\" to hide the tick marks")

    def data_labels(self) -> None:
        labels = self.elem.get("dataLabels")
        if labels is None or self.applies("dataLabels") is False:
            return
        if isinstance(labels, bool):
            return
        if not isinstance(labels, dict):
            if self.kind is not None:
                self.invalid("dataLabels", labels, "use true, false or a data label object")
            return
        self.unknown("dataLabels", labels, cm.DATA_LABEL_KEYS, "`dataLabels`")
        if self.kind is None:
            return
        content = labels.get("content")
        if content is not None:
            values = content if isinstance(content, list) else []
            unknown = [c for c in values if not (isinstance(c, str) and c in cm.DATA_LABEL_CONTENT)]
            if (not isinstance(content, list) or not 1 <= len(content) <= len(cm.DATA_LABEL_CONTENT)
                    or unknown or len({_show(c) for c in content}) != len(content)):
                self.invalid("dataLabels.content", content,
                             f"use a list of 1 to 4 different values from {_keys(cm.DATA_LABEL_CONTENT)}")
            for c in dict.fromkeys(c for c in values if isinstance(c, str) and c in cm.DATA_LABEL_CONTENT):
                path = f"dataLabels.content.{c}"
                if path in cm.APPLIES and not cm.applies(path, self.kind):
                    self.no_effect(f'dataLabels.content "{c}"', path, c)
        self.check("dataLabels.numberFormat", labels.get("numberFormat"),
                   lambda v: isinstance(v, str) and v != "", "use a non-empty Excel number format")

    def marker(self) -> None:
        marker = self.elem.get("marker")
        if marker is None or self.applies("marker") is False:
            return
        if not isinstance(marker, dict):
            if self.kind is not None:
                self.invalid("marker", marker, "use a marker object")
            return
        self.unknown("marker", marker, cm.MARKER_KEYS, "`marker`")
        if self.kind is None:
            return
        self.check("marker.shape", marker.get("shape"), lambda v: v in cm.MARKER_SHAPES,
                   f"use one of {_keys(cm.MARKER_SHAPES)}")
        self.check("marker.size", marker.get("size"), cm.is_marker_size, "use an integer from 2 to 72 (points)")

    def style(self) -> None:
        style = self.elem.get("style")
        if style is None:
            return
        if not isinstance(style, dict):
            self.invalid("style", style, "use a style object")
            return
        self.unknown("style", style, cm.STYLE_KEYS, "`style`", skip=_RENAMED_STYLE)
        for key in ("gridlineColor", "axisColor"):
            self.check(f"style.{key}", style.get(key), cm.is_hex_color, "use #RRGGBB")
        for key in ("gridlineWidth", "axisWidth"):
            self.check(f"style.{key}", style.get(key), cm.is_line_width,
                       "use a number of points above 0, up to 1584")
        self.check("style.gridlineDash", style.get("gridlineDash"), lambda v: v in cm.DASH_STYLES,
                   f"use one of {_keys(cm.DASH_STYLES)}")
        self.check("style.legendPosition", style.get("legendPosition"), lambda v: v in cm.LEGEND_POSITIONS,
                   f"use one of {_keys(cm.LEGEND_POSITIONS)}")
        for key in ("font", "titleFont"):
            font = style.get(key)
            if font is None:
                continue
            if not isinstance(font, dict):
                self.invalid(f"style.{key}", font, "use a text object")
                continue
            self.unknown(f"style.{key}", font, cm.FONT_KEYS, f"`style.{key}`")
            self.check(f"style.{key}.size", font.get("size"), cm.is_font_size,
                       "use a number of points from 1 to 4000")
            color = font.get("color")
            if color is not None and not cm.is_hex_color(color):
                self.new("invalid-color", f"`style.{key}.color` {_show(color)} is not valid #RRGGBB.")

    # --- Series and points ---------------------------------------------------------

    def series(self) -> None:
        for i, s in self.series_list():
            where = f"series[{i}]"
            self.unknown(where, s, cm.SERIES_KEYS, "a series", skip=_RENAMED_SERIES, hint=_LABELS_HINT)
            if "color" in s:
                self.no_effect(f"{where}.color", "series.color", s["color"],
                               " A slice takes its colour from `pointOverrides`.")
            overrides = s.get("pointOverrides")
            if overrides is None:
                continue
            if not isinstance(overrides, dict):
                self.invalid(f"{where}.pointOverrides", overrides,
                             "use an object keyed by point index, such as {\"0\": {\"color\": \"#FF9900\"}}")
                continue
            self.point_overrides(i, s, overrides)

    def point_overrides(self, i: int, s: dict, overrides: dict) -> None:
        name = s.get("name", f"series[{i}]")
        limit = cm.point_index_limit(self.elem, s)
        what = "points of this series" if self.kind == "scatter" else "categories"
        for key, value in overrides.items():
            where = cm.path_text(("series", i, "pointOverrides", key))
            if not isinstance(key, str) or not key.isascii() or not key.isdigit():
                self.add("chart-invalid-point-index",
                         f"series '{name}' pointOverrides key '{key}' is not a non-negative integer index.")
            elif int(key) >= limit:
                self.add("chart-invalid-point-index",
                         f"series '{name}' pointOverrides index '{key}' is outside the {limit} {what}.")
            if not isinstance(value, dict):
                self.invalid(where, value, "use an object such as {\"color\": \"#FF9900\"}")
                continue
            self.unknown(where, value, cm.POINT_KEYS, "a point override", hint=_LABELS_HINT)
            self.point(where, value)

    def point(self, where: str, point: dict) -> None:
        color, gradient = point.get("color"), point.get("gradient")
        color_applies = not self.no_effect(f"{where}.color", "point.color", color) if "color" in point else False
        gradient_applies = (not self.no_effect(f"{where}.gradient", "point.gradient", gradient)
                            if "gradient" in point else False)
        if color_applies and color is not None and not cm.is_hex_color(color):
            self.add("invalid-color", f"`{where}.color` {_show(color)} is not valid #RRGGBB.")
        if gradient_applies and gradient is not None:
            self.point_gradient(where, gradient)
            if color is not None and cm.is_gradient(gradient) and self.kind is not None:
                self.new("chart-field-no-effect",
                         f"`{where}.color` has no effect: the point's `gradient` wins over its `color`. "
                         "Remove one of them.")

    def point_gradient(self, where: str, gradient) -> None:
        stops = gradient.get("stops") if isinstance(gradient, dict) else None
        if not isinstance(stops, list) or len(stops) < 2 or not all(isinstance(st, dict) for st in stops):
            self.invalid(f"{where}.gradient", gradient,
                         "use a gradient object (as a shape's `gradient`) with two or more `stops`")
            return
        for j, stop in enumerate(stops):
            if not cm.is_hex_color(stop.get("color")):
                self.add("invalid-color",
                         f"`{where}.gradient.stops[{j}].color` {_show(stop.get('color'))} is not valid #RRGGBB.")


def lint_chart(si: int, ei: int, elem: dict) -> list[dict]:
    """Diagnostics for one chart element."""
    return _ChartLint(si, ei, elem).run()
