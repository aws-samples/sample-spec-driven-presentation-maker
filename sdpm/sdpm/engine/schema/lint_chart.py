# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Chart lint: the checks of a ``chart`` element (``lint.py`` dispatches here).

The chart rules read the shared model in ``chart_model``, so lint reports a field
exactly where the builder ignores it:

- ``chart-field-no-effect``: a field that has no effect on the chart's kind
  (``chart_model.APPLIES``), unless its value means "not written" (``NEUTRAL``);
  the colour, fill or size of a line, radar or scatter point whose marker
  shape resolves to ``none`` (it draws nothing); and a label box's ``lineWidth`` /
  ``dashStyle`` where its resolved ``line`` is missing or ``"none"`` (no border).
- ``chart-renamed-field``: an old field name (``chart_model.RENAMED``), with the
  rewrite for this chart (``chart_model.rename_hint``).
- ``chart-unknown-field``: a key the place does not take (axes, ``tickLabels``,
  series, point overrides, ``dataLabels`` / ``dataLabel``, ``marker``, ``style``,
  ``style.chartArea`` / ``plotArea``, every text object ``font``, ``centerLabel`` lines).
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
_SERIES_LABELS_HINT = (" A series' labels are its `dataLabels`; a point's label is `dataLabel` "
                       "in `pointOverrides`.")
_POINT_LABEL_HINT = " A point's label is `dataLabel` (singular)."
_MARKER_KINDS = ("line", "radar", "scatter")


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
        if self.applies("centerLabel") and elem.get("centerLabel") is not None:
            self.center_label(elem["centerLabel"])

    def center_label(self, lines) -> None:
        if not isinstance(lines, list) or not 1 <= len(lines) <= 4:
            self.invalid("centerLabel", lines, "use a list of 1 to 4 lines such as {\"text\": \"¥12.4B\"}")
            if not isinstance(lines, list):
                return
        for i, row in enumerate(lines):
            where = f"centerLabel[{i}]"
            if not isinstance(row, dict):
                self.invalid(where, row, "use an object with non-empty `text` (and a `font`)")
                continue
            self.unknown(where, row, cm.CENTER_LABEL_KEYS, "a `centerLabel` line")
            text = row.get("text")
            if not (isinstance(text, str) and text):
                self.invalid(f"{where}.text", text, "use non-empty text; the line is skipped without it")
            if row.get("font") is not None:
                self.font_values(f"{where}.font", row["font"])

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
                if key not in axis or key == "tickLabels":
                    continue
                path, extra = f"{name}.{key}", ""
                if cm.applies(f"{other}.{key}", self.kind):
                    extra = (f" On {cm.kind_label(self.kind)} the value axis is `{other}`."
                             if key in ("min", "max", "majorUnit") else f" Use `{other}.{key}`.")
                self.no_effect(path, path, axis[key], extra)
            self.axis_values(name, axis)

    def axis_values(self, name: str, axis: dict) -> None:
        if cm.applies(f"{name}.title", self.kind):
            self.check(f"{name}.title", axis.get("title"), lambda v: isinstance(v, str) and v != "",
                       "use non-empty text (\\n starts a new line)")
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
        if cm.applies(f"{name}.titleFont", self.kind) and axis.get("titleFont") is not None:
            self.font_values(f"{name}.titleFont", axis["titleFont"])
        if axis.get("tickLabels") is not None:
            self.tick_labels(name, axis["tickLabels"])

    def tick_labels(self, name: str, tick_labels) -> None:
        where = f"{name}.tickLabels"
        if not isinstance(tick_labels, dict):
            self.invalid(where, tick_labels, "use a tick labels object")
            return
        self.unknown(where, tick_labels, cm.TICK_LABEL_KEYS, "`tickLabels`")
        other = "yAxis" if name == "xAxis" else "xAxis"
        for key in cm.TICK_LABEL_KEYS:
            if key not in tick_labels:
                continue
            path = f"{where}.{key}"
            extra = ""
            if key == "numberFormat" and cm.applies(f"{other}.tickLabels.{key}", self.kind):
                extra = f" On {cm.kind_label(self.kind)} the value axis is `{other}`."
            if self.no_effect(path, path, tick_labels[key], extra):
                continue
            value = tick_labels[key]
            if key == "font":
                if value is not None:
                    self.font_values(path, value)
            elif key == "numberFormat":
                self.check(path, value, lambda v: isinstance(v, str) and v != "",
                           "use a non-empty Excel number format")
            elif key == "rotation":
                self.check(path, value, cm.is_rotation, "use an integer number of degrees from -90 to 90")
            else:
                self.check(path, value, lambda v: v in cm.TICK_LABEL_POSITIONS,
                           f"use one of {_keys(cm.TICK_LABEL_POSITIONS)}")

    # --- Text objects and fill-and-line objects ------------------------------------

    def font_values(self, where: str, font) -> None:
        """Check a text object (``font``) at ``where`` (its path already applies)."""
        if not isinstance(font, dict):
            self.invalid(where, font, "use a text object")
            return
        self.unknown(where, font, cm.FONT_KEYS, "a text object")
        self.check(f"{where}.size", font.get("size"), cm.is_font_size, "use a number of points from 1 to 4000")
        color = font.get("color")
        if color is not None and not cm.is_hex_color(color):
            self.new("invalid-color", f"`{where}.color` {_show(color)} is not valid #RRGGBB.")
        for key in ("bold", "italic"):
            self.check(f"{where}.{key}", font.get(key), lambda v: isinstance(v, bool), "use true or false")
        self.check(f"{where}.family", font.get("family"), cm.is_font_family, "use a non-empty font family name")

    def fill_value(self, where: str, value, hint: str = "use #RRGGBB, or \"none\"") -> None:
        """A ``fill`` / ``line`` colour: ``#RRGGBB`` or ``"none"``."""
        if value is None or cm.is_fill(value):
            return
        if isinstance(value, str):
            self.new("invalid-color", f"`{where}` {_show(value)} is not valid #RRGGBB.")
        else:
            self.invalid(where, value, hint)

    def area_value(self, where: str, key: str, value) -> None:
        """One fill-and-line key (``fill``, ``opacity``, ``line``, ``lineWidth``, ``dashStyle``)."""
        if key in ("fill", "line"):
            self.fill_value(f"{where}.{key}", value)
        elif key == "opacity":
            self.check(f"{where}.{key}", value, cm.is_opacity, "use a number from 0 (invisible) to 1 (opaque)")
        elif key == "lineWidth":
            self.check(f"{where}.{key}", value, cm.is_line_width, "use a number of points above 0, up to 1584")
        else:
            self.check(f"{where}.{key}", value, cm.is_dash_style, f"use one of {_keys(cm.DASH_STYLES)}")

    def area(self, where: str, obj) -> None:
        """A fill-and-line object (``style.chartArea`` / ``style.plotArea``)."""
        if not isinstance(obj, dict):
            self.invalid(where, obj, "use an object with `fill`, `opacity`, `line`, `lineWidth` or `dashStyle`")
            return
        self.unknown(where, obj, cm.AREA_KEYS, f"`{where}`")
        for key in cm.AREA_KEYS:
            if key in obj:
                self.area_value(where, key, obj[key])

    def data_labels(self) -> None:
        labels = self.elem.get("dataLabels")
        if labels is not None and self.applies("dataLabels") is not False:
            self.label("dataLabels", labels, cm.DATA_LABEL_KEYS, "`dataLabels`", lower_line=self.lower_box_line())

    @staticmethod
    def box_line(labels, inherited=None):
        """The resolved label box ``line`` at a level: its valid ``line``, else the inherited one."""
        line = labels.get("line") if isinstance(labels, dict) else None
        return line if cm.is_fill(line) else inherited

    @staticmethod
    def draws_box_line(labels) -> bool:
        """Whether a ``dataLabels`` / ``dataLabel`` value sets a label box border colour of its own."""
        return isinstance(labels, dict) and cm.is_hex_color(labels.get("line"))

    def lower_box_line(self, series=None) -> bool:
        """Whether a level below sets a label box ``line``: a series' ``dataLabels`` or a point's ``dataLabel``.

        ``series`` limits the search to that series' points; without it every series and point counts.
        """
        for s in [series] if series is not None else (self.elem.get("series") or []):
            if not isinstance(s, dict):
                continue
            if series is None and self.draws_box_line(s.get("dataLabels")):
                return True
            overrides = s.get("pointOverrides")
            if isinstance(overrides, dict) and any(
                    isinstance(p, dict) and self.draws_box_line(p.get("dataLabel")) for p in overrides.values()):
                return True
        return False

    def label(self, where: str, labels, keys, place: str, hint: str = "", inherited_line=None,
              lower_line: bool = False) -> None:
        """Check a ``dataLabels`` / ``dataLabel`` value at ``where`` (its path already applies).

        ``inherited_line`` is the label box ``line`` the upper levels resolve to; ``lower_line`` says a level
        below sets its own ``line``, which draws this level's ``lineWidth`` / ``dashStyle`` there.
        """
        if isinstance(labels, bool):
            return
        if not isinstance(labels, dict):
            if self.kind is not None:
                self.invalid(where, labels, "use true, false or a data label object")
            return
        self.unknown(where, labels, keys, place, hint=hint)
        if self.kind is None:
            return
        content = labels.get("content")
        if content is not None:
            values = content if isinstance(content, list) else []
            unknown = [c for c in values if not (isinstance(c, str) and c in cm.DATA_LABEL_CONTENT)]
            if (not isinstance(content, list) or not 1 <= len(content) <= len(cm.DATA_LABEL_CONTENT)
                    or unknown or len({_show(c) for c in content}) != len(content)):
                self.invalid(f"{where}.content", content,
                             f"use a list of 1 to 4 different values from {_keys(cm.DATA_LABEL_CONTENT)}")
            for c in dict.fromkeys(c for c in values if isinstance(c, str) and c in cm.DATA_LABEL_CONTENT):
                path = f"dataLabels.content.{c}"
                if path in cm.APPLIES and not cm.applies(path, self.kind):
                    self.no_effect(f'{where}.content "{c}"', path, c)
        if "position" in labels and not self.no_effect(f"{where}.position", "dataLabels.position",
                                                       labels["position"]):
            positions = cm.LABEL_POSITIONS[self.kind]
            self.check(f"{where}.position", labels.get("position"), lambda v: v in positions,
                       f"use one of {_keys(positions)} on {cm.kind_label(self.kind)}")
        self.check(f"{where}.numberFormat", labels.get("numberFormat"),
                   lambda v: isinstance(v, str) and v != "", "use a non-empty Excel number format")
        if "text" in keys:
            self.check(f"{where}.text", labels.get("text"), lambda v: isinstance(v, str) and v != "",
                       "use non-empty text (\\n starts a new line)")
        for key in ("font", "separator", *cm.AREA_KEYS, "leaderLines"):
            if key not in labels or key not in keys or labels[key] is None:
                continue
            value = labels[key]
            if self.no_effect(f"{where}.{key}", f"dataLabels.{key}", value):
                continue
            if key == "font":
                self.font_values(f"{where}.font", value)
            elif key == "separator":
                self.check(f"{where}.separator", value, cm.is_separator, "use text of up to 32 characters")
            elif key == "leaderLines":
                self.check(f"{where}.leaderLines", value, lambda v: isinstance(v, bool), "use true or false")
            else:
                self.area_value(where, key, value)
        # §8 condition 3: a box border without a colour is not drawn
        line = self.box_line(labels, inherited_line)
        if (line is None or line == "none") and not lower_line:
            for key in ("lineWidth", "dashStyle"):
                if labels.get(key) is not None:
                    self.new("chart-field-no-effect",
                             f"`{where}.{key}` has no effect: the label box has no border colour `line`, so no "
                             "border is drawn. Add `line` to draw one.")

    def marker(self) -> None:
        marker = self.elem.get("marker")
        if marker is not None and self.applies("marker") is not False:
            self.marker_values("marker", marker)

    def marker_values(self, where: str, marker) -> None:
        """Check a ``marker`` object at ``where`` (its path already applies)."""
        if not isinstance(marker, dict):
            if self.kind is not None:
                self.invalid(where, marker, "use a marker object")
            return
        self.unknown(where, marker, cm.MARKER_KEYS, "`marker`")
        if self.kind is None:
            return
        self.check(f"{where}.shape", marker.get("shape"), lambda v: v in cm.MARKER_SHAPES,
                   f"use one of {_keys(cm.MARKER_SHAPES)}")
        self.check(f"{where}.size", marker.get("size"), cm.is_marker_size, "use an integer from 2 to 72 (points)")
        self.check(f"{where}.lineWidth", marker.get("lineWidth"), cm.is_line_width,
                   "use a number of points above 0, up to 1584")
        fill = marker.get("fill")
        if fill is not None and not cm.is_marker_fill(fill):
            if isinstance(fill, str):
                self.new("invalid-color", f"`{where}.fill` {_show(fill)} is not valid #RRGGBB.")
            else:
                self.invalid(f"{where}.fill", fill, "use #RRGGBB, or \"none\" for a hollow marker")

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
        self.check("style.titlePosition", style.get("titlePosition"), lambda v: v in cm.TITLE_POSITIONS,
                   f"use one of {_keys(cm.TITLE_POSITIONS)}")
        for key in ("font", "titleFont", "legendFont"):
            if style.get(key) is not None:
                self.font_values(f"style.{key}", style[key])
        for key in ("chartArea", "plotArea"):
            if style.get(key) is not None:
                self.area(f"style.{key}", style[key])

    # --- Series and points ---------------------------------------------------------

    def series(self) -> None:
        for i, s in self.series_list():
            where = f"series[{i}]"
            self.unknown(where, s, cm.SERIES_KEYS, "a series", skip=_RENAMED_SERIES, hint=_SERIES_LABELS_HINT)
            if "color" in s:
                self.no_effect(f"{where}.color", "series.color", s["color"],
                               " A slice takes its colour from `pointOverrides`.")
            self.series_look(where, s)
            overrides = s.get("pointOverrides")
            if overrides is None:
                continue
            if not isinstance(overrides, dict):
                self.invalid(f"{where}.pointOverrides", overrides,
                             "use an object keyed by point index, such as {\"0\": {\"color\": \"#FF9900\"}}")
                continue
            self.point_overrides(i, s, overrides)

    def series_look(self, where: str, s: dict) -> None:
        """A series' ``dataLabels``, ``marker``, ``lineWidth``, ``dashStyle`` and ``legend``."""
        if "dataLabels" in s and s["dataLabels"] is not None and not self.no_effect(
                f"{where}.dataLabels", "series.dataLabels", s["dataLabels"]):
            self.label(f"{where}.dataLabels", s["dataLabels"], cm.DATA_LABEL_KEYS, "`dataLabels`",
                       inherited_line=self.box_line(self.elem.get("dataLabels")),
                       lower_line=self.lower_box_line(s))
        if "marker" in s and s["marker"] is not None and not self.no_effect(
                f"{where}.marker", "series.marker", s["marker"]):
            self.marker_values(f"{where}.marker", s["marker"])
        if self.kind is None:
            return
        if "lineWidth" in s and not self.no_effect(f"{where}.lineWidth", "series.lineWidth", s["lineWidth"]):
            self.check(f"{where}.lineWidth", s["lineWidth"], cm.is_line_width,
                       "use a number of points above 0, up to 1584")
        if "dashStyle" in s and not self.no_effect(f"{where}.dashStyle", "series.dashStyle", s["dashStyle"]):
            self.check(f"{where}.dashStyle", s["dashStyle"], lambda v: v in cm.DASH_STYLES,
                       f"use one of {_keys(cm.DASH_STYLES)}")
        if "legend" in s and not self.no_effect(f"{where}.legend", "series.legend", s["legend"]):
            self.check(f"{where}.legend", s["legend"], lambda v: isinstance(v, bool),
                       "use false to leave the series out of the legend")
        if "opacity" in s and not self.no_effect(f"{where}.opacity", "series.opacity", s["opacity"]):
            self.check(f"{where}.opacity", s["opacity"], cm.is_opacity,
                       "use a number from 0 (invisible) to 1 (opaque)")
        if s.get("line") is not None:
            self.series_line(where, s["line"])

    def series_line(self, where: str, line) -> None:
        """A series' ``line``: a border colour (bar, area, pie, donut) or ``"none"`` (also line, radar)."""
        if line == "none":
            self.no_effect(f"{where}.line", "series.line.none", line)
        elif cm.applies("series.line", self.kind):
            self.fill_value(f"{where}.line", line)
        elif cm.applies("series.line.none", self.kind):
            self.invalid(f"{where}.line", line,
                         f"on {cm.kind_label(self.kind)} use \"none\" to hide the line (its colour is `color`)")
        else:
            self.no_effect(f"{where}.line", "series.line", line)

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
            self.unknown(where, value, cm.POINT_KEYS, "a point override", hint=_POINT_LABEL_HINT)
            self.point(where, s, value)

    def point(self, where: str, s: dict, point: dict) -> None:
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
        if "marker" in point and point["marker"] is not None and not self.no_effect(
                f"{where}.marker", "point.marker", point["marker"]):
            self.marker_values(f"{where}.marker", point["marker"])
        if "dataLabel" in point and point["dataLabel"] is not None and not self.no_effect(
                f"{where}.dataLabel", "point.dataLabel", point["dataLabel"]):
            inherited = self.box_line(s.get("dataLabels"), self.box_line(self.elem.get("dataLabels")))
            self.label(f"{where}.dataLabel", point["dataLabel"], cm.POINT_LABEL_KEYS, "a point's `dataLabel`",
                       inherited_line=inherited)
        if self.kind is not None:
            self.point_look(where, point)
        if self.kind in _MARKER_KINDS:
            self.hidden_marker(where, s, point)

    def point_look(self, where: str, point: dict) -> None:
        """A point's ``opacity``, border (``line`` / ``lineWidth`` / ``dashStyle``) and ``explosion``."""
        checks = {
            "opacity": (cm.is_opacity, "use a number from 0 (invisible) to 1 (opaque)"),
            "lineWidth": (cm.is_line_width, "use a number of points above 0, up to 1584"),
            "dashStyle": (cm.is_dash_style, f"use one of {_keys(cm.DASH_STYLES)}"),
            "explosion": (cm.is_explosion, "use an integer from 0 to 400 (% of the radius)"),
        }
        for key in ("opacity", "line", "lineWidth", "dashStyle", "explosion"):
            if key not in point or point[key] is None:
                continue
            if self.no_effect(f"{where}.{key}", f"point.{key}", point[key]):
                continue
            if key == "line":
                self.fill_value(f"{where}.line", point["line"])
            else:
                valid, expected = checks[key]
                self.check(f"{where}.{key}", point[key], valid, expected)

    def hidden_marker(self, where: str, s: dict, point: dict) -> None:
        """§8 condition 2: a point whose marker shape resolves to ``none`` draws no colour, fill or size."""
        if cm.resolve_marker(self.elem, s, point)["shape"] != "none":
            return
        marker = point.get("marker") if isinstance(point.get("marker"), dict) else {}
        keys = [("color", point.get("color")), ("marker.fill", marker.get("fill")),
                ("marker.size", marker.get("size"))]
        for key, value in keys:
            if value is not None:
                self.new("chart-field-no-effect",
                         f"`{where}.{key}` has no effect: this point's marker has the shape `none`, so it "
                         "is not drawn. To draw it, also set the point's `marker.shape`.")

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
