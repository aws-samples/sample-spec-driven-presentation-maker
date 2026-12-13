# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Unit tests of the shared chart model (``sdpm.engine.schema.chart_model``).

Pure functions only: no PPTX is built here (the round trips are in
``test_chart_roundtrip.py``).
"""

import ast
from pathlib import Path

import pytest

from sdpm.engine.schema import chart as schema_chart
from sdpm.engine.schema import chart_model as cm
from sdpm.engine.schema.chart import CHART_CONTENT_KEYS, chart_edited, chart_fingerprint

_ALL = set(cm.KINDS)
_BARS = {"bar", "barHorizontal", "barStacked", "barStackedHorizontal"}


class TestChartKind:
    @pytest.mark.parametrize("elem, kind", [
        ({"chartType": "bar"}, "bar"),
        ({"chartType": "bar", "horizontal": True}, "barHorizontal"),
        ({"chartType": "bar", "stacked": True}, "barStacked"),
        ({"chartType": "bar", "stacked": True, "horizontal": True}, "barStackedHorizontal"),
        ({"chartType": "bar", "stacked": 1, "horizontal": 1}, "barStackedHorizontal"),
        ({"chartType": "bar", "stacked": False, "horizontal": None}, "bar"),
        # The builder's type table falls back to a clustered vertical bar when
        # either flag is a value it does not match.
        ({"chartType": "bar", "stacked": "yes"}, "bar"),
        ({"chartType": "bar", "stacked": True, "horizontal": "yes"}, "bar"),
        ({"chartType": "bar", "stacked": 2}, "bar"),
        ({"chartType": "line", "stacked": True}, "line"),
        ({"chartType": "area", "stacked": True}, "area"),
        ({"chartType": "pie"}, "pie"),
        ({"chartType": "donut"}, "donut"),
        ({"chartType": "radar"}, "radar"),
        ({"chartType": "scatter"}, "scatter"),
        ({}, None),
        ({"chartType": "column"}, None),
        ({"chartType": ["bar"]}, None),
    ])
    def test_kind(self, elem, kind):
        assert cm.chart_kind(elem) == kind

    def test_every_kind_is_listed(self):
        assert set(cm.KINDS) == {
            "bar", "barHorizontal", "barStacked", "barStackedHorizontal",
            "line", "area", "pie", "donut", "radar", "scatter",
        }


class TestAxisRoles:
    @pytest.mark.parametrize("chart_type, horizontal, roles", [
        ("bar", False, {"xAxis": "category", "yAxis": "value"}),
        ("bar", True, {"xAxis": "value", "yAxis": "category"}),
        ("line", False, {"xAxis": "category", "yAxis": "value"}),
        ("area", False, {"xAxis": "category", "yAxis": "value"}),
        ("radar", False, {"xAxis": "category", "yAxis": "value"}),
        ("scatter", False, {"xAxis": "value", "yAxis": "value"}),
        ("line", True, {"xAxis": "category", "yAxis": "value"}),
        ("pie", False, None),
        ("donut", False, None),
    ])
    def test_roles(self, chart_type, horizontal, roles):
        assert cm.axis_roles(chart_type, horizontal) == roles


class TestPointIndexLimit:
    def test_categories_set_the_limit(self):
        elem = {"chartType": "bar", "categories": ["a", "b", "c"],
                "series": [{"values": [1, 2, 3, 4, 5]}]}
        assert cm.point_index_limit(elem, elem["series"][0]) == 3

    def test_without_categories_the_longest_series_sets_it(self):
        elem = {"chartType": "donut", "series": [{"values": [1, 2]}, {"values": [1, 2, 3, 4]}]}
        assert cm.point_index_limit(elem, elem["series"][0]) == 4
        elem["categories"] = []
        assert cm.point_index_limit(elem, elem["series"][0]) == 4

    def test_scatter_uses_that_series_points(self):
        elem = {"chartType": "scatter", "categories": ["ignored"],
                "series": [{"points": [[1, 2], [3, 4]]}, {"points": [[1, 2], [3, 4], [5, 6]]}]}
        assert cm.point_index_limit(elem, elem["series"][0]) == 2
        assert cm.point_index_limit(elem, elem["series"][1]) == 3


# §3.7: path → kinds where it is ✓ (the rows of stages 1a and 1b).
_APPLIES = {
    "categories": _ALL - {"scatter"},
    "stacked": _BARS | {"area"},
    "horizontal": _BARS,
    "smooth": {"line"},
    "holeSize": {"donut"},
    "gapWidth": _BARS,
    "overlap": {"bar", "barHorizontal"},
    "title": _ALL,
    "legend": _ALL,
    "style": _ALL,
    "xAxis": _ALL - {"pie", "donut"},
    "yAxis": _ALL - {"pie", "donut"},
    **{f"xAxis.{k}": {"barHorizontal", "barStackedHorizontal", "scatter"}
       for k in ("min", "max", "majorUnit")},
    **{f"yAxis.{k}": {"bar", "barStacked", "line", "area", "radar", "scatter"}
       for k in ("min", "max", "majorUnit")},
    "xAxis.gridlines": _BARS | {"line", "area", "scatter"},
    "xAxis.line": _BARS | {"line", "area", "scatter"},
    "yAxis.gridlines": _BARS | {"line", "area", "radar", "scatter"},
    "yAxis.line": _BARS | {"line", "area", "radar", "scatter"},
    "xAxis.tickMark": _ALL - {"pie", "donut"},
    "yAxis.tickMark": _ALL - {"pie", "donut"},
    "dataLabels": _ALL,
    "dataLabels.content.percent": {"pie", "donut"},
    "dataLabels.content.category": _ALL - {"scatter"},
    "marker": {"line", "radar", "scatter"},
    "lineWidth": {"line", "radar"},
    "dashStyle": {"line", "radar"},
    "series.color": _ALL - {"pie", "donut"},
    "series.pointOverrides": _ALL,
    "point.color": _ALL - {"area"},
    "point.gradient": _BARS | {"pie", "donut"},
    "xAxis.title": _ALL - {"pie", "donut", "radar"},
    "yAxis.title": _ALL - {"pie", "donut", "radar"},
    "series.dataLabels": _ALL,
    "point.dataLabel": _ALL,
    "dataLabels.position": _BARS | {"line", "pie", "scatter"},
    "series.marker": {"line", "radar", "scatter"},
    "point.marker": {"line", "radar", "scatter"},
    "marker.lineWidth": {"line", "radar", "scatter"},
    "series.lineWidth": _ALL - {"scatter"},
    "series.dashStyle": _ALL - {"scatter"},
    "series.legend": _ALL - {"pie", "donut"},
    "xAxis.titleFont": _ALL - {"pie", "donut", "radar"},
    "yAxis.titleFont": _ALL - {"pie", "donut", "radar"},
    "xAxis.tickLabels.font": _ALL - {"pie", "donut"},
    "yAxis.tickLabels.font": _ALL - {"pie", "donut"},
    "xAxis.tickLabels.numberFormat": {"barHorizontal", "barStackedHorizontal", "scatter"},
    "yAxis.tickLabels.numberFormat": {"bar", "barStacked", "line", "area", "radar", "scatter"},
    "xAxis.tickLabels.rotation": _ALL - {"pie", "donut", "radar"},
    "xAxis.tickLabels.position": _ALL - {"pie", "donut", "radar"},
    "yAxis.tickLabels.rotation": _ALL - {"pie", "donut"},
    "yAxis.tickLabels.position": _ALL - {"pie", "donut"},
    **{f"dataLabels.{k}": _ALL for k in ("font", "separator", "fill", "opacity", "line", "lineWidth", "dashStyle")},
    "dataLabels.leaderLines": {"pie"},
    "centerLabel": {"donut"},
    "series.line": _BARS | {"area", "pie", "donut"},
    "series.line.none": _ALL - {"scatter"},
    "series.opacity": _ALL,
    "point.opacity": _ALL - {"area"},
    "point.line": _BARS | {"pie", "donut"},
    "point.lineWidth": _BARS | {"pie", "donut"},
    "point.dashStyle": _BARS | {"pie", "donut"},
    "point.explosion": {"pie", "donut"},
}


class TestAppliesAndNeutral:
    def test_applies_holds_exactly_these_rows(self):
        assert {path: set(kinds) for path, kinds in cm.APPLIES.items()} == _APPLIES

    def test_applies(self):
        assert cm.applies("holeSize", "donut")
        assert not cm.applies("holeSize", "bar")
        assert cm.applies("yAxis.min", "bar") and not cm.applies("yAxis.min", "barHorizontal")
        assert cm.applies("dataLabels", "scatter") and cm.applies("point.color", "line")
        assert not cm.applies("point.color", "area") and not cm.applies("yAxis.title", "radar")

    def test_neutral_keys_are_applies_paths(self):
        assert set(cm.NEUTRAL) <= set(cm.APPLIES) | {"point"}

    @pytest.mark.parametrize("path, value, kind", [
        ("holeSize", None, "bar"),
        ("stacked", False, "line"),
        ("horizontal", False, "line"),
        ("smooth", False, "bar"),
        ("dataLabels", False, "scatter"),
        ("xAxis.gridlines", False, "radar"),
        ("yAxis.gridlines", False, "pie"),
        ("marker", {}, "bar"),
        ("series.pointOverrides", {}, "bar"),
        ("xAxis", {}, "pie"),
        ("yAxis", {}, "donut"),
        ("point", {}, "line"),
        ("overlap", 100, "barStacked"),
        ("overlap", 100, "barStackedHorizontal"),
        ("series.legend", True, "pie"),
        ("series.dataLabels", False, "bar"),
        ("point.dataLabel", False, "line"),
        ("series.marker", {}, "bar"),
        ("point.marker", {}, "pie"),
        ("xAxis.titleFont", {}, "radar"),
        ("yAxis.tickLabels.font", {}, "pie"),
        ("dataLabels.font", {}, "bar"),
        ("series.opacity", 1, "line"),
        ("point.opacity", 1.0, "area"),
        ("point.explosion", 0, "bar"),
        ("dataLabels.leaderLines", True, "bar"),
        ("xAxis.tickLabels.position", "nextTo", "radar"),
    ])
    def test_neutral(self, path, value, kind):
        assert cm.is_neutral(path, value, kind)

    @pytest.mark.parametrize("path, value, kind", [
        ("holeSize", 50, "bar"),
        ("gapWidth", 80, "line"),
        ("stacked", True, "line"),
        ("stacked", 0, "line"),
        ("smooth", True, "bar"),
        ("dataLabels", True, "scatter"),
        ("marker", {"size": 8}, "bar"),
        ("overlap", 50, "barStacked"),
        ("overlap", 100, "line"),
        ("overlap", True, "barStacked"),
        ("lineWidth", 2.5, "bar"),
        ("dashStyle", "solid", "bar"),
        ("series.legend", False, "pie"),
        ("series.legend", 1, "pie"),
        ("series.dataLabels", True, "bar"),
        ("series.lineWidth", 2.5, "scatter"),
        ("point.opacity", 0.5, "area"),
        ("point.opacity", True, "area"),
        ("point.explosion", 10, "bar"),
        ("dataLabels.leaderLines", False, "bar"),
        ("xAxis.tickLabels.position", "low", "radar"),
        ("centerLabel", [], "bar"),
    ])
    def test_not_neutral(self, path, value, kind):
        assert not cm.is_neutral(path, value, kind)


# Every ST_PresetLineDashVal value (ECMA-376 §20.1.10.48).
_ST_PRESET_LINE_DASH = (
    "solid", "dot", "dash", "lgDash", "dashDot", "lgDashDot", "lgDashDotDot",
    "sysDash", "sysDot", "sysDashDot", "sysDashDotDot",
)


class TestDash:
    def test_the_eight_names(self):
        assert cm.DASH_STYLES == ("solid", "dash", "dot", "dash_dot", "dash_dot_dot",
                                  "long_dash", "long_dash_dot", "square_dot")
        assert set(cm.DASH_TO_OOXML) == set(cm.DASH_STYLES)

    def test_table(self):
        assert cm.DASH_TO_OOXML == {
            "solid": "solid", "dash": "dash", "dot": "sysDot", "dash_dot": "dashDot",
            "dash_dot_dot": "lgDashDotDot", "long_dash": "lgDash", "long_dash_dot": "lgDashDot",
            "square_dot": "sysDash",
        }

    @pytest.mark.parametrize("name", cm.DASH_STYLES)
    def test_name_round_trips(self, name):
        assert cm.dash_from_ooxml(cm.DASH_TO_OOXML[name]) == name

    @pytest.mark.parametrize("value", _ST_PRESET_LINE_DASH)
    def test_every_ooxml_value_reads_as_a_name(self, value):
        assert cm.dash_from_ooxml(value) in cm.DASH_STYLES

    def test_nearest_names(self):
        assert cm.dash_from_ooxml("dot") == "dot"
        assert cm.dash_from_ooxml("sysDashDot") == "dash_dot"
        assert cm.dash_from_ooxml("sysDashDotDot") == "dash_dot_dot"

    def test_unknown_value(self):
        assert cm.dash_from_ooxml("dashed") is None
        assert cm.dash_from_ooxml(None) is None


class TestEnumsAndValidators:
    def test_enums(self):
        assert cm.MARKER_SHAPES == ("circle", "diamond", "triangle", "square", "x", "plus", "star", "dash",
                                    "dot", "none")
        assert cm.LABEL_POSITIONS == {
            "bar": ("center", "insideEnd", "insideBase", "outsideEnd"),
            "barHorizontal": ("center", "insideEnd", "insideBase", "outsideEnd"),
            "barStacked": ("center", "insideEnd", "insideBase"),
            "barStackedHorizontal": ("center", "insideEnd", "insideBase"),
            "line": ("center", "left", "right", "above", "below"),
            "scatter": ("center", "left", "right", "above", "below"),
            "pie": ("center", "insideEnd", "outsideEnd", "bestFit"),
            "area": (), "donut": (), "radar": (),
        }
        assert set(cm.LABEL_POSITIONS) == set(cm.KINDS)
        assert cm.LABEL_POSITION_TO_OOXML == {
            "center": "ctr", "insideEnd": "inEnd", "insideBase": "inBase", "outsideEnd": "outEnd",
            "bestFit": "bestFit", "above": "t", "below": "b", "left": "l", "right": "r"}
        assert cm.TEXT_PLACES == ("title", "axisTitle", "tickLabels", "legend", "dataLabels", "centerLabel")
        assert cm.AXIS_KEYS == ("title", "min", "max", "majorUnit", "gridlines", "line", "tickMark", "titleFont",
                                "tickLabels")
        assert cm.SERIES_KEYS == ("name", "values", "points", "color", "dataLabels", "marker", "lineWidth",
                                  "dashStyle", "legend", "pointOverrides", "line", "opacity")
        assert cm.POINT_KEYS == ("color", "gradient", "marker", "dataLabel", "opacity", "line", "lineWidth",
                                 "dashStyle", "explosion")
        assert cm.DATA_LABEL_KEYS == ("content", "position", "numberFormat", "font", "separator", "fill",
                                      "opacity", "line", "lineWidth", "dashStyle", "leaderLines")
        assert cm.POINT_LABEL_KEYS == ("content", "position", "numberFormat", "text", "font", "separator",
                                       "fill", "opacity", "line", "lineWidth", "dashStyle")
        assert cm.TICK_LABEL_KEYS == ("font", "numberFormat", "rotation", "position")
        assert cm.TICK_LABEL_POSITIONS == ("nextTo", "low", "high", "none")
        assert cm.TITLE_POSITIONS == ("top", "topLeft")
        assert cm.AREA_KEYS == ("fill", "opacity", "line", "lineWidth", "dashStyle")
        assert cm.CENTER_LABEL_KEYS == ("text", "font")
        assert cm.MARKER_KEYS == ("shape", "size", "fill", "lineWidth")
        assert cm.LEGEND_POSITIONS == ("bottom", "right", "left", "top")
        assert cm.DATA_LABEL_CONTENT == ("value", "category", "series", "percent")
        assert cm.STYLE_KEYS == ("gridlineColor", "gridlineWidth", "gridlineDash", "axisColor",
                                 "axisWidth", "font", "titleFont", "legendPosition", "legendFont",
                                 "titlePosition", "chartArea", "plotArea")
        assert cm.FONT_KEYS == ("size", "color", "bold", "italic", "family")

    def test_is_number(self):
        assert cm.is_number(0) and cm.is_number(-1.5)
        assert not cm.is_number(True)
        assert not cm.is_number(float("nan")) and not cm.is_number(float("inf"))
        assert not cm.is_number("1")

    def test_is_int(self):
        assert cm.is_int(3) and not cm.is_int(3.0) and not cm.is_int(False)

    def test_is_hex_color(self):
        assert cm.is_hex_color("#FF00aa")
        assert not cm.is_hex_color("FF00AA") and not cm.is_hex_color("red") and not cm.is_hex_color(None)

    def test_ranges(self):
        assert cm.is_marker_size(2) and cm.is_marker_size(72)
        assert not cm.is_marker_size(1) and not cm.is_marker_size(73) and not cm.is_marker_size(8.5)
        assert cm.is_line_width(0.25) and cm.is_line_width(1584)
        assert not cm.is_line_width(0) and not cm.is_line_width(1585)
        assert cm.is_font_size(1) and cm.is_font_size(4000)
        assert not cm.is_font_size(0) and not cm.is_font_size(5000) and not cm.is_font_size(True)
        assert cm.is_opacity(0) and cm.is_opacity(1) and cm.is_opacity(0.5)
        assert not cm.is_opacity(-0.1) and not cm.is_opacity(1.5) and not cm.is_opacity(True)
        assert cm.is_explosion(0) and cm.is_explosion(400)
        assert not cm.is_explosion(401) and not cm.is_explosion(8.5) and not cm.is_explosion(True)
        assert cm.is_rotation(-90) and cm.is_rotation(90) and cm.is_rotation(0)
        assert not cm.is_rotation(91) and not cm.is_rotation(45.5) and not cm.is_rotation(False)
        assert cm.is_font_family("Meiryo") and not cm.is_font_family("") and not cm.is_font_family(1)
        assert cm.is_separator("") and cm.is_separator("\n") and cm.is_separator("x" * 32)
        assert not cm.is_separator("x" * 33) and not cm.is_separator(1)
        assert cm.is_fill("none") and cm.is_fill("#FFFFFF") and not cm.is_fill("white")


class TestResolveDataLabels:
    @pytest.mark.parametrize("chart_type", ["bar", "line", "area", "radar"])
    def test_true_takes_the_value_default(self, chart_type):
        assert cm.resolve_data_labels({"chartType": chart_type, "dataLabels": True}) == {"content": ["value"]}

    @pytest.mark.parametrize("chart_type", ["pie", "donut"])
    def test_pie_and_donut_default_to_percent(self, chart_type):
        assert cm.resolve_data_labels({"chartType": chart_type, "dataLabels": True}) == {
            "content": ["percent"], "numberFormat": "0%"}

    @pytest.mark.parametrize("value", [False, None, "yes", 1, ["value"]])
    def test_no_labels(self, value):
        assert cm.resolve_data_labels({"chartType": "bar", "dataLabels": value}) is None
        assert cm.resolve_data_labels({"chartType": "bar"}) is None

    def test_object_overrides_key_by_key(self):
        chart = {"chartType": "pie", "dataLabels": {"content": ["value"], "numberFormat": "#,##0 GB"}}
        assert cm.resolve_data_labels(chart) == {"content": ["value"], "numberFormat": "#,##0 GB"}
        chart = {"chartType": "pie", "dataLabels": {"content": ["category", "percent"]}}
        assert cm.resolve_data_labels(chart) == {"content": ["category", "percent"], "numberFormat": "0%"}
        chart = {"chartType": "donut", "dataLabels": {"content": ["value", "percent"]}}
        assert cm.resolve_data_labels(chart) == {"content": ["value", "percent"]}
        chart = {"chartType": "bar", "dataLabels": {"numberFormat": "0.0"}}
        assert cm.resolve_data_labels(chart) == {"content": ["value"], "numberFormat": "0.0"}
        assert cm.resolve_data_labels({"chartType": "bar", "dataLabels": {}}) == {"content": ["value"]}

    @pytest.mark.parametrize("content", [[], ["x"], ["value", "value"], "value",
                                         ["value", "category", "series", "percent", "value"]])
    def test_invalid_content_falls_back(self, content):
        chart = {"chartType": "bar", "dataLabels": {"content": content, "numberFormat": ""}}
        assert cm.resolve_data_labels(chart) == {"content": ["value"]}

    def test_content_without_effect_is_dropped(self):
        chart = {"chartType": "bar", "dataLabels": {"content": ["percent"]}}
        assert cm.resolve_data_labels(chart) == {"content": ["value"]}
        chart = {"chartType": "bar", "dataLabels": {"content": ["series", "percent"]}}
        assert cm.resolve_data_labels(chart) == {"content": ["series"]}

    @pytest.mark.parametrize("chart_value, series_value, point_value, expected", [
        # every false / true / object combination of the three levels (None = not written)
        (None, None, None, None),
        (None, None, False, None),
        (None, None, True, {"content": ["value"]}),
        (None, None, {"content": ["category"]}, {"content": ["category"]}),
        (None, False, None, None),
        (None, False, True, {"content": ["value"]}),
        (None, True, None, {"content": ["value"]}),
        (None, True, False, None),
        (None, {"numberFormat": "0.0"}, None, {"content": ["value"], "numberFormat": "0.0"}),
        (None, {"numberFormat": "0.0"}, {"position": "insideEnd"},
         {"content": ["value"], "numberFormat": "0.0", "position": "insideEnd"}),
        (True, None, None, {"content": ["value"]}),
        (True, False, None, None),
        (True, False, True, {"content": ["value"]}),
        (True, None, False, None),
        (True, {"content": ["series"]}, None, {"content": ["series"]}),
        (False, True, None, {"content": ["value"]}),
        (False, None, {"text": "Max"}, {"content": ["value"], "text": "Max"}),
        ({"content": ["category"]}, None, None, {"content": ["category"]}),
        ({"content": ["category"]}, {"numberFormat": "0.0"}, None, {"content": ["category"], "numberFormat": "0.0"}),
        ({"content": ["category"]}, False, None, None),
        ({"content": ["category"]}, False, True, {"content": ["category"]}),
        ({"content": ["category"]}, True, {"content": ["value", "category"]}, {"content": ["value", "category"]}),
        ({"numberFormat": "0.0"}, {"numberFormat": "#,##0"}, {"numberFormat": "0%"},
         {"content": ["value"], "numberFormat": "0%"}),
    ])
    def test_the_cascade(self, chart_value, series_value, point_value, expected):
        chart = {"chartType": "bar"}
        if chart_value is not None:
            chart["dataLabels"] = chart_value
        series = {} if series_value is None else {"dataLabels": series_value}
        point = {} if point_value is None else {"dataLabel": point_value}
        assert cm.resolve_data_labels(chart, series, point) == expected

    def test_a_label_on_one_point_only(self):
        chart, series = {"chartType": "scatter"}, {"name": "s"}
        assert cm.resolve_data_labels(chart, series) is None
        point = {"dataLabel": {"text": "Shibuya", "position": "right"}}
        assert cm.resolve_data_labels(chart, series, point) == {
            "content": ["value"], "position": "right", "text": "Shibuya"}

    def test_hide_one_point(self):
        chart, series = {"chartType": "bar"}, {"dataLabels": {"position": "outsideEnd"}}
        assert cm.resolve_data_labels(chart, series) == {"content": ["value"], "position": "outsideEnd"}
        assert cm.resolve_data_labels(chart, series, {"dataLabel": False}) is None

    def test_text_comes_from_the_point_only(self):
        chart = {"chartType": "bar", "dataLabels": {"text": "x"}}
        assert cm.resolve_data_labels(chart, {"dataLabels": {"text": "y"}}) == {"content": ["value"]}
        assert cm.resolve_data_labels(chart, {}, {"dataLabel": {"text": ""}}) == {"content": ["value"]}

    @pytest.mark.parametrize("kind_props, position, kept", [
        ({"chartType": "bar"}, "outsideEnd", True),
        ({"chartType": "bar", "stacked": True}, "outsideEnd", False),
        ({"chartType": "pie"}, "bestFit", True),
        ({"chartType": "line"}, "above", True),
        ({"chartType": "line"}, "insideEnd", False),
        ({"chartType": "donut"}, "center", False),
        ({"chartType": "area"}, "center", False),
        ({"chartType": "radar"}, "center", False),
        ({"chartType": "scatter"}, "right", True),
    ])
    def test_position_is_kept_where_the_kind_takes_it(self, kind_props, position, kept):
        chart = {**kind_props, "dataLabels": {"position": position}}
        assert ("position" in cm.resolve_data_labels(chart)) is kept

    def test_an_invalid_lower_value_inherits(self):
        chart = {"chartType": "bar", "dataLabels": {"content": ["category"], "numberFormat": "0.0"}}
        series = {"dataLabels": {"content": ["x"], "numberFormat": "", "position": "middle"}}
        assert cm.resolve_data_labels(chart, series) == {"content": ["category"], "numberFormat": "0.0"}

    def test_a_percent_label_on_a_pie_point_defaults_to_a_percent_format(self):
        chart = {"chartType": "pie", "dataLabels": {"content": ["value"]}}
        assert cm.resolve_data_labels(chart, {}, {"dataLabel": {"content": ["percent"]}}) == {
            "content": ["percent"], "numberFormat": "0%"}


_MARKER_DEFAULT = {"shape": "circle", "size": 8, "lineWidth": 1.5}


class TestResolveMarker:
    def test_defaults(self):
        assert cm.resolve_marker({"chartType": "line"}) == _MARKER_DEFAULT
        assert cm.resolve_marker({"chartType": "line", "marker": {}}) == _MARKER_DEFAULT

    def test_shape_none(self):
        assert cm.resolve_marker({"chartType": "line", "marker": {"shape": "none"}}) == {
            **_MARKER_DEFAULT, "shape": "none"}

    def test_size(self):
        assert cm.resolve_marker({"chartType": "scatter", "marker": {"size": 12}}) == {**_MARKER_DEFAULT, "size": 12}

    @pytest.mark.parametrize("shape", cm.MARKER_SHAPES)
    def test_every_shape(self, shape):
        assert cm.resolve_marker({"chartType": "line", "marker": {"shape": shape}})["shape"] == shape

    def test_invalid_keys_fall_back(self):
        chart = {"chartType": "line", "marker": {"shape": "auto", "size": 8.5, "fill": "red", "lineWidth": 0}}
        assert cm.resolve_marker(chart) == _MARKER_DEFAULT
        assert cm.resolve_marker({"chartType": "line", "marker": True}) == _MARKER_DEFAULT

    def test_key_by_key_over_the_three_levels(self):
        chart = {"chartType": "scatter", "marker": {"size": 10, "lineWidth": 2}}
        series = {"marker": {"shape": "diamond", "fill": "none"}}
        assert cm.resolve_marker(chart, series) == {"shape": "diamond", "size": 10, "lineWidth": 2, "fill": "none"}
        point = {"marker": {"size": 14, "fill": "#00FF00"}}
        assert cm.resolve_marker(chart, series, point) == {
            "shape": "diamond", "size": 14, "lineWidth": 2, "fill": "#00FF00"}
        assert cm.resolve_marker(chart, {"marker": {"size": 1}}, {"marker": "big"})["size"] == 10

    def test_the_fill_is_written_only_when_a_level_sets_it(self):
        assert "fill" not in cm.resolve_marker({"chartType": "line"}, {"marker": {"size": 9}}, {"color": "#FF0000"})


class TestPlottedIndex:
    def test_every_point_plotted(self):
        assert cm.plotted_index([[1, 2], [3, 4]]) == {0: 0, 1: 1}

    def test_points_that_are_not_plotted_are_skipped(self):
        points = [[1, 2], [None, 3], "x", [4, 5], [1, 2, 3], [True, 1], [6, 7]]
        assert cm.plotted_index(points) == {0: 0, 3: 1, 6: 2}

    def test_not_a_list(self):
        assert cm.plotted_index(None) == {}


class TestLegendEntryIndex:
    @pytest.mark.parametrize("kind", ["barHorizontal", "barStackedHorizontal"])
    def test_a_horizontal_bar_counts_from_the_last_series(self, kind):
        assert [cm.legend_entry_index(kind, i, 4) for i in range(4)] == [3, 2, 1, 0]

    @pytest.mark.parametrize("kind", ["bar", "barStacked", "line", "area", "radar", "scatter"])
    def test_other_kinds_count_in_series_order(self, kind):
        assert [cm.legend_entry_index(kind, i, 4) for i in range(4)] == [0, 1, 2, 3]

    @pytest.mark.parametrize("kind", cm.KINDS)
    def test_it_is_its_own_inverse(self, kind):
        for n in (1, 2, 5):
            assert [cm.legend_entry_index(kind, cm.legend_entry_index(kind, i, n), n) for i in range(n)] == list(range(n))


class TestResolveSeriesValue:
    @pytest.mark.parametrize("kind", ["line", "radar"])
    def test_defaults_and_chart_value(self, kind):
        assert cm.resolve_series_value("lineWidth", {}, {}, kind) == 2.5
        assert cm.resolve_series_value("dashStyle", {}, {}, kind) == "solid"
        chart = {"lineWidth": 4, "dashStyle": "dash"}
        assert cm.resolve_series_value("lineWidth", chart, {}, kind) == 4
        assert cm.resolve_series_value("dashStyle", chart, {}, kind) == "dash"

    def test_invalid_chart_value_falls_back(self):
        chart = {"lineWidth": 0, "dashStyle": "lgDash"}
        assert cm.resolve_series_value("lineWidth", chart, {}, "line") == 2.5
        assert cm.resolve_series_value("dashStyle", chart, {}, "line") == "solid"

    @pytest.mark.parametrize("kind", ["bar", "area", "pie", "donut", "scatter"])
    def test_other_kinds_do_not_inherit(self, kind):
        chart = {"lineWidth": 4, "dashStyle": "dash"}
        assert cm.resolve_series_value("lineWidth", chart, {}, kind) is None
        assert cm.resolve_series_value("dashStyle", chart, {}, kind) is None

    @pytest.mark.parametrize("kind", ["line", "radar"])
    def test_the_series_value_wins(self, kind):
        chart = {"lineWidth": 4, "dashStyle": "dash"}
        series = {"lineWidth": 1, "dashStyle": "dot"}
        assert cm.resolve_series_value("lineWidth", chart, series, kind) == 1
        assert cm.resolve_series_value("dashStyle", chart, series, kind) == "dot"
        invalid = {"lineWidth": -1, "dashStyle": "sysDot"}
        assert cm.resolve_series_value("lineWidth", chart, invalid, kind) == 4
        assert cm.resolve_series_value("dashStyle", {}, invalid, kind) == "solid"


_TEXT = "#FFFFFF"
_BACKGROUND = "#000000"
_MUTED = "#7F7F7F"
_FONT = "Amazon Ember"
_PLAIN = {"bold": False, "italic": False}
_TITLE = {"bold": True, "italic": False}


def _effective(place, elem):
    """What the builder writes at ``place``: the default under the JSON's keys."""
    return {**cm.default_text(place, elem, _TEXT, _BACKGROUND, _FONT), **cm.resolve_text(place, elem)}


class TestText:
    def test_muted_text(self):
        assert cm.muted_text("#FFFFFF", "#000000") == "#7F7F7F"
        assert cm.muted_text("000000", "#ffffff") == "#7F7F7F"
        assert cm.muted_text("#232F3E", "#FFFFFF") == "#91979E"

    def test_defaults(self):
        elem = {"chartType": "bar"}
        assert cm.default_text("title", elem, _TEXT, _BACKGROUND, _FONT) == {
            "size": 14, "color": _TEXT, "family": _FONT, **_TITLE}
        assert cm.default_text("tickLabels", elem, _TEXT, _BACKGROUND, _FONT) == {
            "size": 10, "color": _MUTED, "family": _FONT, **_PLAIN}
        assert cm.default_text("dataLabels", elem, _TEXT, _BACKGROUND, _FONT) == {
            "size": 10, "color": _TEXT, "family": _FONT, **_PLAIN}
        assert cm.default_text("legend", elem, _TEXT, _BACKGROUND, _FONT) == {
            "size": 10, "color": _MUTED, "family": _FONT, **_PLAIN}
        assert cm.default_text("centerLabel", elem, _TEXT, _BACKGROUND, _FONT) == {
            "size": 10, "color": _TEXT, "family": _FONT, **_PLAIN}
        assert cm.default_text("tickLabels", elem, _TEXT, _BACKGROUND, None) == {
            "size": 10, "color": _MUTED, **_PLAIN}

    def test_chart_font_size_drops_colour_and_font(self):
        elem = {"chartType": "bar", "_chartFontSize": 1200}
        assert cm.default_text("title", elem, _TEXT, _BACKGROUND, _FONT) == {"size": 14, "family": _FONT, **_TITLE}
        assert cm.default_text("tickLabels", elem, _TEXT, _BACKGROUND, _FONT) == {"size": 12, **_PLAIN}
        assert cm.default_text("dataLabels", elem, _TEXT, _BACKGROUND, _FONT) == {"size": 12, **_PLAIN}
        assert cm.default_text("legend", elem, _TEXT, _BACKGROUND, _FONT) == {
            "size": 10, "color": _MUTED, "family": _FONT, **_PLAIN}
        assert cm.default_text("centerLabel", elem, _TEXT, _BACKGROUND, _FONT) == {
            "size": 10, "color": _TEXT, "family": _FONT, **_PLAIN}

    def test_unknown_place(self):
        with pytest.raises(ValueError):
            cm.default_text("legendTitle", {}, _TEXT, _BACKGROUND, _FONT)
        with pytest.raises(ValueError):
            cm.resolve_text("legendTitle", {})

    def test_axis_title(self):
        elem = {"chartType": "bar"}
        assert cm.default_text("axisTitle", elem, _TEXT, _BACKGROUND, _FONT) == {
            "size": 10, "color": _TEXT, "family": _FONT, **_PLAIN}
        assert cm.default_text("axisTitle", {**elem, "_chartFontSize": 1200}, _TEXT, _BACKGROUND, _FONT) == {
            "size": 12, **_PLAIN}
        styled = {**elem, "style": {"font": {"size": 12, "color": "#FF0000"}}}
        assert cm.resolve_text("axisTitle", styled, axis="yAxis") == {"size": 12, "color": "#FF0000"}

    @pytest.mark.parametrize("place", ["title", "axisTitle", "tickLabels", "legend", "dataLabels", "centerLabel"])
    def test_style_font_colour_reaches_every_place(self, place):
        elem = {"chartType": "bar", "style": {"font": {"color": "#FF0000"}}}
        assert _effective(place, elem)["color"] == "#FF0000"

    def test_style_font_size_does_not_reach_the_title(self):
        elem = {"chartType": "bar", "style": {"font": {"size": 20, "color": "#FF0000"}}}
        assert _effective("title", elem) == {"size": 14, "color": "#FF0000", "family": _FONT, **_TITLE}
        assert _effective("tickLabels", elem)["size"] == 20
        assert _effective("legend", elem)["size"] == 20

    def test_title_font_wins_over_style_font(self):
        elem = {"chartType": "bar", "style": {"font": {"color": "#FF0000"},
                                              "titleFont": {"size": 18, "color": "#00FF00"}}}
        assert _effective("title", elem) == {"size": 18, "color": "#00FF00", "family": _FONT, **_TITLE}
        assert _effective("dataLabels", elem)["color"] == "#FF0000"

    def test_invalid_keys_are_left_to_the_default(self):
        elem = {"chartType": "bar", "style": {"font": {"color": "red", "size": 0, "family": ""},
                                              "titleFont": {"size": 5000, "bold": "yes", "italic": 1}}}
        assert cm.resolve_text("tickLabels", elem) == {}
        assert cm.resolve_text("title", elem) == {}
        assert cm.resolve_text("legend", {"style": {"font": "big"}}) == {}


class TestNoPptxImport:
    def test_chart_model_imports_no_python_pptx(self):
        tree = ast.parse(Path(cm.__file__).read_text(encoding="utf-8"))
        imported = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported |= {alias.name for alias in node.names}
            elif isinstance(node, ast.ImportFrom):
                imported.add(node.module or "")
        assert not any(name == "pptx" or name.startswith("pptx.") for name in imported)
        assert "sdpm.engine.schema.chart" not in imported


# The 20 keys before stage 1a, written out so the old hash does not depend on the module.
_KEYS_BEFORE_1A = (
    "chartType", "stacked", "horizontal", "markers", "smooth", "title",
    "titleFontColor", "titleFontSize", "categories", "series", "valueAxis",
    "categoryAxis", "legend", "gapWidth", "overlap", "dataLabels",
    "numberFormat", "holeSize", "style", "_chartFontSize",
)


def _old_converter_chart() -> dict:
    """A bar chart as the converter before 1a wrote it (V15), with a hand-written ``style.markerSize``."""
    return {
        "type": "chart", "chartType": "bar", "categories": ["a", "b", "c"],
        "series": [{"name": "s", "values": [1, 2, 3], "color": "#4F81BD", "pointColors": {"1": "#FF0000"}}],
        "categoryAxis": {"gridlines": False}, "valueAxis": {"min": 0}, "markers": False,
        "numberFormat": "General", "dataLabels": True, "legend": False, "gapWidth": 80, "overlap": -10,
        "style": {"markerSize": 6}, "_chartFontSize": 1200, "_chartXml": "<c:chartSpace/>",
    }


class TestFingerprint:
    def test_keys_grow_only_at_the_end(self):
        assert CHART_CONTENT_KEYS[:len(_KEYS_BEFORE_1A)] == _KEYS_BEFORE_1A
        assert CHART_CONTENT_KEYS[len(_KEYS_BEFORE_1A):] == ("xAxis", "yAxis", "marker", "lineWidth", "dashStyle",
                                                             "centerLabel")

    def test_a_1a_json_hashes_the_same_after_center_label(self, monkeypatch):
        elem = {"type": "chart", "chartType": "bar", "categories": ["a", "b"], "xAxis": {"title": "X"},
                "yAxis": {"min": 0}, "marker": {"size": 10}, "lineWidth": 3, "dashStyle": "dash",
                "series": [{"name": "s", "values": [1, 2]}], "style": {"font": {"size": 12}}}
        new_hash = chart_fingerprint(elem)
        monkeypatch.setattr(schema_chart, "CHART_CONTENT_KEYS", CHART_CONTENT_KEYS[:-1])
        assert schema_chart.chart_fingerprint(elem) == new_hash
        elem["_chartFingerprint"] = schema_chart.chart_fingerprint(elem)
        monkeypatch.undo()
        assert chart_edited(elem) is False
        elem["centerLabel"] = [{"text": "42"}]
        assert chart_edited(elem) is True

    def test_old_json_hashes_the_same(self, monkeypatch):
        elem = _old_converter_chart()
        new_hash = chart_fingerprint(elem)
        monkeypatch.setattr(schema_chart, "CHART_CONTENT_KEYS", _KEYS_BEFORE_1A)
        old_hash = schema_chart.chart_fingerprint(elem)
        assert new_hash == old_hash

    def test_old_json_stays_unedited_until_a_new_key_is_added(self, monkeypatch):
        elem = _old_converter_chart()
        monkeypatch.setattr(schema_chart, "CHART_CONTENT_KEYS", _KEYS_BEFORE_1A)
        elem["_chartFingerprint"] = schema_chart.chart_fingerprint(elem)
        monkeypatch.undo()
        assert chart_edited(elem) is False
        elem["yAxis"] = {"min": 0}
        assert chart_edited(elem) is True


# --- rename_hint (§4) --------------------------------------------------------------

def _elem(chart_type="bar", **props) -> dict:
    elem = {"type": "chart", "chartType": chart_type, "x": 0, "y": 0, "width": 800, "height": 400}
    if chart_type == "scatter":
        elem["series"] = [{"name": "s", "points": [[1, 2], [3, 4], [5, 6]]}]
    else:
        elem["categories"] = ["A", "B", "C"]
        elem["series"] = [{"name": "s", "values": [1, 2, 3]}]
    elem.update(props)
    return elem


def _apply(elem: dict, hint: dict) -> dict:
    """Apply a hint the way an agent would: remove the old key, then set each leaf."""
    import copy
    out = copy.deepcopy(elem)
    node = out
    for step in hint["remove"][:-1]:
        node = node[step]
    del node[hint["remove"][-1]]
    for leaf, value in hint["set"]:
        node = out
        for i, step in enumerate(leaf[:-1]):
            if isinstance(step, int) or isinstance(leaf[i + 1], int):
                node = node[step]
            else:
                if not isinstance(node.get(step), dict):
                    node[step] = {}
                node = node[step]
        node[leaf[-1]] = value
    return out


_POINT_XML = {"0": "<c:spPr/>"}

# (chart type, element fields, old path, expected "set" — [] means remove)
_HINT_CASES = [
    # valueAxis: the value axis by position, gridlines: true dropped
    ("bar", {"horizontal": True, "valueAxis": {"min": 0, "max": 100, "gridlines": True}}, ("valueAxis",),
     [(("xAxis", "min"), 0), (("xAxis", "max"), 100)]),
    ("bar", {"stacked": True, "horizontal": True, "valueAxis": {"majorUnit": 5}}, ("valueAxis",),
     [(("xAxis", "majorUnit"), 5)]),
    ("scatter", {"valueAxis": {"min": 0.0, "max": 10.0}}, ("valueAxis",),
     [(("yAxis", "min"), 0.0), (("yAxis", "max"), 10.0)]),
    ("radar", {"valueAxis": {"gridlines": False, "line": "none", "tickMark": "none"}}, ("valueAxis",),
     [(("yAxis", "gridlines"), False), (("yAxis", "line"), "none"), (("yAxis", "tickMark"), "none")]),
    ("bar", {"valueAxis": {"gridlines": True}}, ("valueAxis",), []),
    ("pie", {"valueAxis": {"min": 0}}, ("valueAxis",), []),
    # categoryAxis: only tickMark "none" moves
    ("bar", {"categoryAxis": {"tickMark": "none", "gridlines": False, "min": 3}}, ("categoryAxis",),
     [(("xAxis", "tickMark"), "none")]),
    ("bar", {"horizontal": True, "categoryAxis": {"tickMark": "none"}}, ("categoryAxis",),
     [(("yAxis", "tickMark"), "none")]),
    ("scatter", {"categoryAxis": {"tickMark": "none", "gridlines": False}}, ("categoryAxis",),
     [(("xAxis", "tickMark"), "none")]),
    ("line", {"categoryAxis": {"gridlines": False}}, ("categoryAxis",), []),
    # markers
    ("line", {"markers": False}, ("markers",), [(("marker", "shape"), "none")]),
    ("radar", {"markers": False}, ("markers",), [(("marker", "shape"), "none")]),
    ("line", {"markers": True}, ("markers",), []),
    ("bar", {"markers": False}, ("markers",), []),
    # numberFormat
    ("bar", {"dataLabels": True, "numberFormat": "#,##0"}, ("numberFormat",),
     [(("dataLabels", "numberFormat"), "#,##0")]),
    ("pie", {"dataLabels": True, "numberFormat": "#,##0 GB"}, ("numberFormat",),
     [(("dataLabels", "content"), ["value"]), (("dataLabels", "numberFormat"), "#,##0 GB")]),
    ("donut", {"dataLabels": True, "numberFormat": "0.0%"}, ("numberFormat",),
     [(("dataLabels", "numberFormat"), "0.0%")]),
    ("pie", {"dataLabels": True, "numberFormat": "0%"}, ("numberFormat",), []),
    ("bar", {"numberFormat": "General"}, ("numberFormat",), []),
    ("area", {"dataLabels": False, "numberFormat": "General"}, ("numberFormat",), []),
    ("scatter", {"numberFormat": "0.0"}, ("numberFormat",), []),
    # style.markerSize
    ("scatter", {"style": {"markerSize": 8.5}}, ("style", "markerSize"), [(("marker", "size"), 9)]),
    ("line", {"style": {"markerSize": 12}}, ("style", "markerSize"), [(("marker", "size"), 12)]),
    ("radar", {"style": {"markerSize": 100}}, ("style", "markerSize"), [(("marker", "size"), 72)]),
    ("scatter", {"style": {"markerSize": 1}}, ("style", "markerSize"), [(("marker", "size"), 2)]),
    ("line", {"style": {"markerSize": 7.6}}, ("style", "markerSize"), []),
    ("line", {"markers": False, "style": {"markerSize": 12}}, ("style", "markerSize"), []),
    ("bar", {"style": {"markerSize": 12}}, ("style", "markerSize"), []),
    # style.lineWidth
    ("line", {"style": {"lineWidth": 3}}, ("style", "lineWidth"), [(("lineWidth",), 3)]),
    ("line", {"style": {"lineWidth": 2.5}}, ("style", "lineWidth"), []),
    ("scatter", {"style": {"lineWidth": 3}}, ("style", "lineWidth"), []),
    # style.gapWidth
    ("bar", {"style": {"gapWidth": 120}}, ("style", "gapWidth"), [(("gapWidth",), 120)]),
    ("bar", {"gapWidth": 0, "style": {"gapWidth": 120}}, ("style", "gapWidth"), [(("gapWidth",), 120)]),
    ("bar", {"gapWidth": 100, "style": {"gapWidth": 120}}, ("style", "gapWidth"), []),
    ("bar", {"style": {"gapWidth": 80}}, ("style", "gapWidth"), []),
    ("bar", {"stacked": True, "style": {"gapWidth": 60}}, ("style", "gapWidth"), []),
    ("line", {"style": {"gapWidth": 120}}, ("style", "gapWidth"), []),
    # style.fontColor / fontSize
    ("bar", {"style": {"fontColor": "#FF0000"}}, ("style", "fontColor"), [(("style", "font", "color"), "#FF0000")]),
    ("pie", {"style": {"fontSize": 12}}, ("style", "fontSize"), [(("style", "font", "size"), 12)]),
    ("bar", {"style": {"fontSize": 10}}, ("style", "fontSize"), []),
    # titleFontSize / titleFontColor
    ("bar", {"title": "T", "titleFontSize": 20}, ("titleFontSize",), [(("style", "titleFont", "size"), 20)]),
    ("line", {"title": "T", "titleFontColor": "#00FF00"}, ("titleFontColor",),
     [(("style", "titleFont", "color"), "#00FF00")]),
    ("bar", {"title": "T", "titleFontSize": 14}, ("titleFontSize",), []),
    ("bar", {"titleFontSize": 20}, ("titleFontSize",), []),
    ("bar", {"title": "", "titleFontColor": "#00FF00"}, ("titleFontColor",), []),
    # pointColors / colors / _pointXml
    ("bar", {"series": [{"name": "s", "values": [1, 2, 3], "pointColors": {"1": "#FF0000", "9": "#00FF00"}}]},
     ("series", 0, "pointColors"), [(("series", 0, "pointOverrides", "1", "color"), "#FF0000")]),
    ("pie", {"series": [{"name": "s", "values": [1, 2, 3], "colors": ["#111111"],
                         "pointColors": {"0": "#222222", "2": "#333333"}}]},
     ("series", 0, "pointColors"), [(("series", 0, "pointOverrides", "2", "color"), "#333333")]),
    ("donut", {"series": [{"name": "s", "values": [1, 2, 3], "colors": ["#111111", "#222222"]}]},
     ("series", 0, "colors"), [(("series", 0, "pointOverrides", "0", "color"), "#111111"),
                               (("series", 0, "pointOverrides", "1", "color"), "#222222")]),
    ("pie", {"series": [{"name": "s", "values": [1, 2, 3]}, {"name": "t", "values": [1, 2, 3],
                                                             "pointColors": {"0": "#222222"}}]},
     ("series", 1, "pointColors"), []),
    ("bar", {"series": [{"name": "s", "values": [1, 2, 3], "colors": ["#111111"]}]}, ("series", 0, "colors"), []),
    ("area", {"series": [{"name": "s", "values": [1, 2, 3], "pointColors": {"0": "#00FF00"}}]},
     ("series", 0, "pointColors"), []),
    ("line", {"series": [{"name": "s", "values": [1, 2, 3], "pointColors": {"0": "#00FF00"}}]},
     ("series", 0, "pointColors"), []),
    ("area", {"series": [{"name": "s", "values": [1, 2, 3], "_pointXml": _POINT_XML}]},
     ("series", 0, "_pointXml"), []),
]


class TestRenameHint:
    def test_renamed_holds_every_old_field(self):
        assert set(cm.RENAMED) == {
            "valueAxis", "categoryAxis", "markers", "numberFormat", "titleFontSize", "titleFontColor",
            "style.markerSize", "style.lineWidth", "style.gapWidth", "style.fontColor", "style.fontSize",
            "series.pointColors", "series.colors", "series._pointXml",
        }

    def test_a_path_that_is_not_old(self):
        with pytest.raises(KeyError):
            cm.rename_hint(_elem(yAxis={"min": 0}), ("yAxis",))

    @pytest.mark.parametrize("chart_type, props, path, expected", _HINT_CASES)
    def test_hint(self, chart_type, props, path, expected):
        hint = cm.rename_hint(_elem(chart_type, **props), path)
        assert hint["remove"] == path
        assert hint["set"] == expected
        assert "the build does not read the old name" in hint["message"]
        if expected:
            assert "instead and remove" in hint["message"]
        else:
            assert "remove it" in hint["message"]

    @pytest.mark.parametrize("chart_type, props, path, expected", _HINT_CASES)
    def test_the_applied_hint_lints_clean(self, chart_type, props, path, expected):
        from sdpm.engine.schema.lint import lint
        elem = _apply(_elem(chart_type, **props), cm.rename_hint(_elem(chart_type, **props), path))
        rules = [d["rule"] for d in lint([{"elements": [elem]}])]
        assert "chart-field-no-effect" not in rules
        assert path not in _old_paths(elem)
        assert rules.count("chart-renamed-field") == len(_old_paths(elem))

    def test_the_message_shows_the_rewritten_json(self):
        hint = cm.rename_hint(_elem("pie", dataLabels=True, numberFormat="#,##0 GB"), ("numberFormat",))
        assert '`dataLabels: {"content": ["value"], "numberFormat": "#,##0 GB"}`' in hint["message"]
        hint = cm.rename_hint(_elem("bar", style={"fontColor": "#FF0000", "font": {"size": 12}}),
                              ("style", "fontColor"))
        assert '`style.font: {"size": 12, "color": "#FF0000"}`' in hint["message"]
        hint = cm.rename_hint(_elem("bar", series=[{"name": "s", "values": [1, 2, 3], "pointColors": {"1": "#FF0000"}}]),
                              ("series", 0, "pointColors"))
        assert '`series[0].pointOverrides: {"1": {"color": "#FF0000"}}`' in hint["message"]

    def test_point_xml_on_a_bar_asks_for_a_gradient(self):
        elem = _elem("bar", series=[{"name": "s", "values": [1, 2, 3], "_pointXml": _POINT_XML}])
        hint = cm.rename_hint(elem, ("series", 0, "_pointXml"))
        assert hint["set"] == []
        assert "pointOverrides[\"<index>\"].gradient" in hint["message"]

    def test_hints_apply_in_sequence(self):
        elem = _elem("bar", style={"fontColor": "#FF0000", "fontSize": 12})
        for path in (("style", "fontColor"), ("style", "fontSize")):
            elem = _apply(elem, cm.rename_hint(elem, path))
        assert elem["style"] == {"font": {"color": "#FF0000", "size": 12}}

    @pytest.mark.parametrize("order", [("colors", "pointColors"), ("pointColors", "colors")])
    def test_pie_colors_win_over_point_colors_in_either_order(self, order):
        # The old builder drew colors[j] where it had one, pointColors elsewhere.
        elem = _elem("pie", categories=["A", "B", "C", "D"],
                     series=[{"name": "s", "values": [1, 2, 3, 4], "colors": ["#111111", "#222222"],
                              "pointColors": {"1": "#999999", "3": "#333333"}}])
        for key in order:
            elem = _apply(elem, cm.rename_hint(elem, ("series", 0, key)))
        assert elem["series"][0]["pointOverrides"] == {
            "0": {"color": "#111111"}, "1": {"color": "#222222"}, "3": {"color": "#333333"}}

    def test_a_leaf_under_a_non_object_replaces_it(self):
        elem = _elem("bar", dataLabels=True, numberFormat="0.0")
        assert _apply(elem, cm.rename_hint(elem, ("numberFormat",)))["dataLabels"] == {"numberFormat": "0.0"}


def _old_paths(elem: dict) -> list:
    paths = [(k,) for k in cm.RENAMED if "." not in k and k in elem]
    paths += [("style", k) for k in elem.get("style", {}) if f"style.{k}" in cm.RENAMED]
    paths += [("series", i, k) for i, s in enumerate(elem["series"]) for k in s if f"series.{k}" in cm.RENAMED]
    return paths


# --- Stage 1b: text places, borders, the donut's centre label -----------------------


class TestResolveText1b:
    _ELEM = {
        "chartType": "bar",
        "style": {"font": {"size": 12, "color": "#111111", "family": "Arial", "bold": True},
                  "titleFont": {"color": "#222222"}, "legendFont": {"italic": True}},
        "xAxis": {"titleFont": {"size": 9}, "tickLabels": {"font": {"color": "#333333"}}},
        "dataLabels": {"font": {"size": 11}},
        "series": [{"name": "s", "values": [1, 2], "dataLabels": {"font": {"color": "#444444"}},
                    "pointOverrides": {"1": {"dataLabel": {"font": {"bold": False}}}}}],
        "centerLabel": [{"text": "a", "font": {"size": 30}}, {"text": "b"}],
    }

    def test_the_title_takes_title_font_over_style_font_without_its_size(self):
        assert cm.resolve_text("title", self._ELEM) == {"color": "#222222", "family": "Arial", "bold": True}

    def test_axis_title_and_tick_labels_take_their_axis_object(self):
        assert cm.resolve_text("axisTitle", self._ELEM, axis="xAxis") == {
            "size": 9, "color": "#111111", "family": "Arial", "bold": True}
        assert cm.resolve_text("axisTitle", self._ELEM, axis="yAxis") == self._ELEM["style"]["font"]
        assert cm.resolve_text("tickLabels", self._ELEM, axis="xAxis") == {
            "size": 12, "color": "#333333", "family": "Arial", "bold": True}

    def test_the_legend_takes_legend_font(self):
        assert cm.resolve_text("legend", self._ELEM) == {**self._ELEM["style"]["font"], "italic": True}

    def test_data_labels_cascade_chart_series_point(self):
        assert cm.resolve_text("dataLabels", self._ELEM) == {
            "size": 11, "color": "#111111", "family": "Arial", "bold": True}
        assert cm.resolve_text("dataLabels", self._ELEM, series=0) == {
            "size": 11, "color": "#444444", "family": "Arial", "bold": True}
        assert cm.resolve_text("dataLabels", self._ELEM, series=0, point=1) == {
            "size": 11, "color": "#444444", "family": "Arial", "bold": False}
        assert cm.resolve_text("dataLabels", self._ELEM, series=0, point=0)["bold"] is True

    def test_center_label_lines(self):
        assert cm.resolve_text("centerLabel", self._ELEM, line=0)["size"] == 30
        assert cm.resolve_text("centerLabel", self._ELEM, line=1) == self._ELEM["style"]["font"]
        assert cm.resolve_text("centerLabel", self._ELEM, line=5) == self._ELEM["style"]["font"]

    def test_a_label_that_is_true_has_no_font(self):
        elem = {"chartType": "bar", "dataLabels": True, "series": [{"dataLabels": True}]}
        assert cm.resolve_text("dataLabels", elem, series=0) == {}


class TestEastAsianFont:
    def test_an_east_asian_family_is_its_own(self):
        assert cm.east_asian_font("Hiragino Mincho ProN", "Meiryo") == "Hiragino Mincho ProN"
        assert cm.east_asian_font("メイリオ", None) == "メイリオ"

    def test_a_latin_family_takes_the_deck_full_width_font(self):
        assert cm.east_asian_font("Arial", "Meiryo") == "Meiryo"
        assert cm.east_asian_font("Arial", "") is None
        assert cm.east_asian_font(None, None) is None


class TestResolveDataLabels1b:
    def test_separator_box_and_leader_lines(self):
        chart = {"chartType": "pie", "dataLabels": {"separator": "\n", "fill": "#FFFFFF", "leaderLines": False},
                 "series": [{"dataLabels": {"line": "#808080", "lineWidth": 0.75}}]}
        series = chart["series"][0]
        assert cm.resolve_data_labels(chart, series) == {
            "content": ["percent"], "numberFormat": "0%", "separator": "\n", "fill": "#FFFFFF",
            "line": "#808080", "lineWidth": 0.75, "leaderLines": False}
        point = {"dataLabel": {"opacity": 0.5, "dashStyle": "dash", "leaderLines": True}}
        resolved = cm.resolve_data_labels(chart, series, point)
        assert (resolved["opacity"], resolved["dashStyle"], resolved["leaderLines"]) == (0.5, "dash", False)

    def test_leader_lines_only_on_a_pie(self):
        assert "leaderLines" not in cm.resolve_data_labels({"chartType": "donut", "dataLabels": {"leaderLines": False}})

    def test_invalid_values_are_not_written(self):
        chart = {"chartType": "bar", "dataLabels": {"separator": "x" * 33, "fill": "white", "opacity": 2,
                                                    "lineWidth": 0, "dashStyle": "dashed"}}
        assert cm.resolve_data_labels(chart) == {"content": ["value"]}


class TestBorders:
    @pytest.mark.parametrize("args, keys", [
        (("#FFFFFF", 1, "solid", "#FFFFFF"), {"lineWidth": 1}),
        (("#FFFFFF", 2, "solid", "#FFFFFF"), {"lineWidth": 2}),
        (("#FF0000", 1, "solid", "#FFFFFF"), {"line": "#FF0000"}),
        (("#FFFFFF", 1, "dash", "#FFFFFF"), {"dashStyle": "dash"}),
        (("#FF0000", 1, "solid", None), {"line": "#FF0000"}),
        (("#ff0000", 3, "dot", None), {"line": "#FF0000", "lineWidth": 3, "dashStyle": "dot"}),
    ])
    def test_minimal_border(self, args, keys):
        assert cm.minimal_border(*args) == keys

    @pytest.mark.parametrize("args", [
        ("#FFFFFF", 1, "solid", "#FFFFFF"), ("#FF0000", 2.5, "dash", "#FFFFFF"), ("#FF0000", 1, "solid", None),
        ("#000000", 1, "long_dash", "#FFFFFF"),
    ])
    def test_the_shortest_keys_draw_the_same_border(self, args):
        color, width, dash, default = args
        assert cm.resolve_border(cm.minimal_border(*args), default) == {"color": color, "width": width, "dash": dash}

    def test_resolve_border(self):
        assert cm.resolve_border({}, "#FFFFFF") is None
        assert cm.resolve_border({"line": "none", "lineWidth": 3}, "#FFFFFF") == "none"
        assert cm.resolve_border({"lineWidth": 2}, "#ffffff") == {"color": "#FFFFFF", "width": 2, "dash": "solid"}
        assert cm.resolve_border({"line": "#FF0000"}, None) == {"color": "#FF0000", "width": 1, "dash": "solid"}
        assert cm.resolve_border({"lineWidth": 2, "dashStyle": "dash"}, None) is None
        assert cm.resolve_border({"line": "red", "lineWidth": 0, "dashStyle": "dashed"}, "#FFFFFF") is None

    def test_valid_area(self):
        assert cm.valid_area({"fill": "#FFFFFF", "opacity": 0.5, "line": "red", "lineWidth": 2, "x": 1}) == {
            "fill": "#FFFFFF", "opacity": 0.5, "lineWidth": 2}
        assert cm.valid_area("none") == {}


def _rounded(geometry):
    return {k: tuple(round(v, 4) for v in values) for k, values in geometry.items()}


class TestCenterLabelGeometry:
    def test_the_v34_numbers(self):
        assert _rounded(cm.center_label_geometry(7, 6, False, "bottom", 60)) == {
            "plot": (0.1143, 0.05, 0.7714, 0.9), "box": (0.2917, 0.257, 0.7083, 0.743)}

    def test_a_wide_frame_centres_the_square(self):
        plot = cm.center_label_geometry(16, 9, False, "bottom", 50)["plot"]
        x, y, w, h = plot
        assert round(x + w / 2, 6) == 0.5 and round(y + h / 2, 6) == 0.5
        assert round(h, 6) == 0.9 and round(w * 16, 6) == round(h * 9, 6)

    @pytest.mark.parametrize("position, region", [
        ("top", (0, 0.15, 1, 0.85)), ("bottom", (0, 0, 1, 0.85)),
        ("left", (0.25, 0, 0.75, 1)), ("right", (0, 0, 0.75, 1)),
    ])
    def test_the_legend_side_is_left_free(self, position, region):
        width, height = 8, 6
        g = cm.center_label_geometry(width, height, True, position, 50)
        x, y, w, h = g["plot"]
        rx, ry, rw, rh = region
        # The square is 90 % of the shorter side of what is left, centred in it
        side = 0.9 * min(rw * width, rh * height)
        assert round(w * width, 6) == round(side, 6) and round(h * height, 6) == round(side, 6)
        assert round(x + w / 2, 6) == round(rx + rw / 2, 6) and round(y + h / 2, 6) == round(ry + rh / 2, 6)
        # The box: centred on the square, 0.9 × the hole's diameter
        x0, y0, x1, y1 = g["box"]
        assert round((x0 + x1) / 2, 6) == round(x + w / 2, 6)
        assert round((x1 - x0) * width, 6) == round(0.9 * side * 0.5, 6)

    @pytest.mark.parametrize("hole", [None, 5, 95, "big"])
    def test_an_invalid_hole_takes_50(self, hole):
        assert cm.center_label_geometry(7, 6, False, "bottom", hole) == cm.center_label_geometry(7, 6, False,
                                                                                                "bottom", 50)

    def test_center_label_lines(self):
        elem = {"centerLabel": [{"text": "a"}, {"text": ""}, "b", {"font": {}}, {"text": "c"}, {"text": "d"}]}
        assert cm.center_label_lines(elem) == [(0, "a")]
        assert cm.center_label_lines({"centerLabel": [{"text": "a"}, {"text": "b"}]}) == [(0, "a"), (1, "b")]
        assert cm.center_label_lines({"centerLabel": "x"}) == []


class TestHoistTextDefaults:
    def test_a_key_every_place_shares_moves_to_style_font(self):
        from sdpm.engine.converter.chart import hoist_text_defaults
        elem = {"chartType": "bar", "title": "T", "legend": True,
                "style": {"titleFont": {"size": 20, "family": "Arial"}, "legendFont": {"family": "Arial"}},
                "xAxis": {"tickLabels": {"font": {"family": "Arial"}}},
                "yAxis": {"min": 0, "tickLabels": {"font": {"family": "Arial", "color": "#FF0000"}}},
                "dataLabels": {"font": {"family": "Arial"}}}
        hoist_text_defaults(elem)
        assert elem["style"] == {"font": {"family": "Arial"}, "titleFont": {"size": 20}}
        assert "xAxis" not in elem
        assert elem["yAxis"] == {"min": 0, "tickLabels": {"font": {"color": "#FF0000"}}}
        assert elem["dataLabels"] is True

    def test_the_title_size_is_not_hoisted(self):
        from sdpm.engine.converter.chart import hoist_text_defaults
        elem = {"chartType": "pie", "title": "T", "legend": True,
                "style": {"titleFont": {"size": 12}, "legendFont": {"size": 12}}}
        hoist_text_defaults(elem)
        assert elem["style"] == {"font": {"size": 12}, "titleFont": {"size": 12}}

    def test_one_place_that_differs_keeps_the_key_everywhere(self):
        from sdpm.engine.converter.chart import hoist_text_defaults
        elem = {"chartType": "donut", "legend": False, "dataLabels": {"font": {"family": "Arial"}},
                "centerLabel": [{"text": "a", "font": {"family": "Arial"}}, {"text": "b"}]}
        hoist_text_defaults(elem)
        assert "style" not in elem
        assert elem["centerLabel"] == [{"text": "a", "font": {"family": "Arial"}}, {"text": "b"}]

    def test_series_label_fonts_are_not_counted_and_stay(self):
        from sdpm.engine.converter.chart import hoist_text_defaults
        elem = {"chartType": "line", "legend": True, "style": {"legendFont": {"family": "Arial"}},
                "xAxis": {"tickLabels": {"font": {"family": "Arial"}}},
                "yAxis": {"tickLabels": {"font": {"family": "Arial"}}},
                "series": [{"name": "a", "dataLabels": {"font": {"family": "Meiryo"}}}]}
        hoist_text_defaults(elem)
        assert elem["style"] == {"font": {"family": "Arial"}}
        assert elem["series"][0]["dataLabels"] == {"font": {"family": "Meiryo"}}
