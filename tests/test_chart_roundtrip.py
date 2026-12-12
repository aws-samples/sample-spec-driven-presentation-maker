# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Chart round-trip tests: chart JSON → PPTX (generate) → JSON (pptx_to_json).

Covers the builder (``engine/builder/elements/chart.py``) and the extractor
(``engine/converter/chart.py``) together: chart types, series, categories,
axes, labels and colours must come back as they went in. Style options the
extractor does not read back are checked on the generated chart XML instead.
"""

import json
import re
from pathlib import Path

import pytest
from pptx import Presentation
from pptx.dml.color import RGBColor

from sdpm.api import generate
from sdpm.engine.converter.pipeline import pptx_to_json
from sdpm.engine.schema.chart import chart_fingerprint
from sdpm.engine.schema.minimal import minimize
from test_roundtrip import _make_deck, _roundtrip

_C = "{http://schemas.openxmlformats.org/drawingml/2006/chart}"
_A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
_HEX = re.compile(r"^#[0-9A-F]{6}$")
_GRADIENT = {"angle": 90, "stops": [{"position": 0, "color": "#FF0000"}, {"position": 1, "color": "#0000FF"}]}


def _children(element) -> list[str]:
    """The local tag names of an element's children, in document order."""
    return [child.tag.split("}")[1] for child in element]


def _chart(**props) -> dict:
    return {"type": "chart", "x": 100, "y": 100, "width": 800, "height": 500, **props}


def _charts(slide: dict) -> list[dict]:
    return [e for e in slide["elements"] if e["type"] == "chart"]


def _one_chart(tmp_path: Path, **props) -> dict:
    charts = _charts(_roundtrip(tmp_path, [_chart(**props)]))
    assert len(charts) == 1
    return charts[0]


def _built_chart(tmp_path: Path, **props):
    """Generate a one-chart deck and return the python-pptx chart object."""
    deck = _make_deck(tmp_path, [_chart(**props)])
    out = tmp_path / "out.pptx"
    generate(deck, output_path=out)
    frames = [s for s in Presentation(str(out)).slides[0].shapes if s.has_chart]
    assert len(frames) == 1
    return frames[0].chart


TWO_SERIES = [
    {"name": "p50", "values": [12, 45, 89], "color": "#FF9900"},
    {"name": "p99", "values": [34, 120, 250], "color": "#41B3FF"},
]


class TestChartTypes:
    @pytest.mark.parametrize("stacked,horizontal", [
        (False, False), (True, False), (False, True), (True, True),
    ])
    def test_bar_variants(self, tmp_path, stacked, horizontal):
        ch = _one_chart(tmp_path, chartType="bar", stacked=stacked, horizontal=horizontal,
                        categories=["Lambda", "ECS", "EC2"], series=TWO_SERIES)
        assert ch["chartType"] == "bar"
        assert ch.get("stacked", False) is stacked
        assert ch.get("horizontal", False) is horizontal

    @pytest.mark.parametrize("marker", [None, {"shape": "none"}])
    def test_line_markers(self, tmp_path, marker):
        props = {"marker": marker} if marker else {}
        ch = _one_chart(tmp_path, chartType="line", categories=["Q1", "Q2"],
                        series=[{"name": "r", "values": [1.5, 2.5]}], **props)
        assert ch["chartType"] == "line"
        assert ch.get("marker") == marker

    @pytest.mark.parametrize("marker", [None, {"shape": "none"}])
    def test_radar_markers(self, tmp_path, marker):
        props = {"marker": marker} if marker else {}
        ch = _one_chart(tmp_path, chartType="radar", categories=["Cost", "Speed", "Safety"],
                        series=TWO_SERIES, **props)
        assert ch["chartType"] == "radar"
        assert ch.get("marker") == marker
        assert ch["categories"] == ["Cost", "Speed", "Safety"]
        assert [s["name"] for s in ch["series"]] == ["p50", "p99"]
        assert [s["values"] for s in ch["series"]] == [[12, 45, 89], [34, 120, 250]]
        assert "_chartRebuildable" not in ch

    def test_radar_builds_a_radar_chart(self, tmp_path):
        chart = _built_chart(tmp_path, chartType="radar", categories=["A", "B", "C"],
                             series=[{"name": "s", "values": [1, 2, 3]}])
        assert chart._chartSpace.find(f".//{_C}radarChart") is not None
        assert chart._chartSpace.find(f".//{_C}barChart") is None

    @pytest.mark.parametrize("stacked", [False, True])
    def test_area_variants(self, tmp_path, stacked):
        ch = _one_chart(tmp_path, chartType="area", stacked=stacked,
                        categories=["Jan", "Feb", "Mar"], series=TWO_SERIES)
        assert ch["chartType"] == "area"
        assert ch.get("stacked", False) is stacked
        assert ch["categories"] == ["Jan", "Feb", "Mar"]
        assert [s["name"] for s in ch["series"]] == ["p50", "p99"]
        assert [s["values"] for s in ch["series"]] == [[12, 45, 89], [34, 120, 250]]
        assert "_chartRebuildable" not in ch

    def test_area_builds_an_area_chart(self, tmp_path):
        chart = _built_chart(tmp_path, chartType="area", categories=["A", "B"],
                             series=[{"name": "s", "values": [1, 2]}])
        assert chart._chartSpace.find(f".//{_C}areaChart") is not None
        assert chart._chartSpace.find(f".//{_C}barChart") is None

    def test_scatter_roundtrip(self, tmp_path):
        pts_a = [[128, 45], [256, 30.5], [512, 22]]
        pts_b = [[128, 60], [512, 35]]
        ch = _one_chart(
            tmp_path,
            chartType="scatter",
            series=[
                {"name": "Lambda", "points": pts_a, "color": "#FF9900"},
                {"name": "Fargate", "points": pts_b, "color": "#41B3FF"},
            ],
            xAxis={"min": 100},
            yAxis={"min": 0},
        )
        assert ch["chartType"] == "scatter"
        assert "categories" not in ch
        assert [s["name"] for s in ch["series"]] == ["Lambda", "Fargate"]
        assert [s["points"] for s in ch["series"]] == [pts_a, pts_b]
        assert all("values" not in s for s in ch["series"])
        assert [s["color"] for s in ch["series"]] == ["#FF9900", "#41B3FF"]
        assert ch["xAxis"] == {"min": 100}
        assert ch["yAxis"] == {"min": 0}
        assert "_chartRebuildable" not in ch

    def test_scatter_builds_a_scatter_chart(self, tmp_path):
        chart = _built_chart(
            tmp_path,
            chartType="scatter",
            series=[{"name": "s", "points": [[1, 2], [3, 4]]}],
            marker={"size": 10},
        )
        assert chart._chartSpace.find(f".//{_C}scatterChart") is not None
        assert chart._chartSpace.find(f".//{_C}barChart") is None
        size_el = chart._chartSpace.find(f".//{_C}ser/{_C}marker/{_C}size")
        assert size_el is not None and size_el.get("val") == "10"

    def test_scatter_blank_point_keeps_the_other_pairs(self, tmp_path):
        # A blank Y cell leaves no c:pt at its idx; pairing X and Y by position
        # would give every later point the next point's Y.
        deck = _make_deck(tmp_path / "a", [_chart(
            chartType="scatter",
            series=[{"name": "s", "points": [[1, 10], [2, 20], [3, 30], [4, 40]]}],
        )])
        source = tmp_path / "a" / "out.pptx"
        generate(deck, output_path=source)
        prs = Presentation(str(source))
        [frame] = [s for s in prs.slides[0].shapes if s.has_chart]
        y_cache = frame.chart._chartSpace.find(f".//{_C}ser/{_C}yVal//{_C}numCache")
        [blank] = [pt for pt in y_cache.findall(f"{_C}pt") if pt.get("idx") == "1"]
        y_cache.remove(blank)
        prs.save(str(source))

        [ch] = _charts(pptx_to_json(source, tmp_path / "a" / "x")["slides"][-1])
        assert ch["series"][0]["points"] == [[1, 10], [3, 30], [4, 40]]

        # Built again from that JSON, the three points come back as they are
        ch["series"][0]["points"].append([5, 50])
        deck = _make_deck(tmp_path / "b", [ch])
        generate(deck, output_path=tmp_path / "b" / "out.pptx")
        [again] = _charts(pptx_to_json(tmp_path / "b" / "out.pptx", tmp_path / "c")["slides"][-1])
        assert again["series"][0]["points"] == [[1, 10], [3, 30], [4, 40], [5, 50]]

    def test_scatter_build_skips_invalid_points(self, tmp_path):
        deck = _make_deck(tmp_path, [_chart(
            chartType="scatter",
            series=[{"name": "s", "points": [[1, 10], [None, 20], [3], [4, "40"], [5, 50]]}],
        )])
        result = generate(deck, output_path=tmp_path / "out.pptx")
        assert "output_path" in result
        rules = [d["rule"] for d in result.get("errors", {}).get("lintDiagnostics", [])]
        assert rules == ["chart-invalid-point"] * 3
        [ch] = _charts(pptx_to_json(tmp_path / "out.pptx", tmp_path / "x")["slides"][-1])
        assert ch["series"][0]["points"] == [[1, 10], [5, 50]]

    def test_pie(self, tmp_path):
        ch = _one_chart(tmp_path, chartType="pie", categories=["A", "B", "C"],
                        series=[{"name": "share", "values": [20, 30, 50]}])
        assert ch["chartType"] == "pie"
        assert "xAxis" not in ch and "yAxis" not in ch

    def test_donut_hole_size(self, tmp_path):
        ch = _one_chart(tmp_path, chartType="donut", categories=["A", "B"],
                        series=[{"name": "s", "values": [30, 70]}], holeSize=60)
        assert ch["chartType"] == "donut"
        assert ch["holeSize"] == 60

    def test_geometry(self, tmp_path):
        ch = _one_chart(tmp_path, chartType="bar", categories=["A"],
                        series=[{"name": "s", "values": [1]}])
        assert (ch["x"], ch["y"], ch["width"], ch["height"]) == (100, 100, 800, 500)


class TestSeriesAndCategories:
    def test_names_values_categories(self, tmp_path):
        ch = _one_chart(tmp_path, chartType="bar", categories=["Lambda", "ECS", "EC2"],
                        series=TWO_SERIES)
        assert ch["categories"] == ["Lambda", "ECS", "EC2"]
        assert [s["name"] for s in ch["series"]] == ["p50", "p99"]
        assert [s["values"] for s in ch["series"]] == [[12, 45, 89], [34, 120, 250]]

    def test_non_ascii_and_float_values(self, tmp_path):
        ch = _one_chart(tmp_path, chartType="line", categories=["一月", "二月"],
                        series=[{"name": "売上", "values": [1.25, -3.5]}])
        assert ch["categories"] == ["一月", "二月"]
        assert ch["series"][0]["name"] == "売上"
        assert ch["series"][0]["values"] == [1.25, -3.5]

    def test_missing_categories_get_placeholders(self, tmp_path):
        # Donut charts are often written without categories; the builder fills them in.
        ch = _one_chart(tmp_path, chartType="donut", series=[{"name": "s", "values": [1, 2, 3]}])
        assert ch["categories"] == ["Cat1", "Cat2", "Cat3"]


class TestColors:
    def test_bar_series_colors(self, tmp_path):
        ch = _one_chart(tmp_path, chartType="bar", categories=["A", "B", "C"], series=TWO_SERIES)
        assert [s["color"] for s in ch["series"]] == ["#FF9900", "#41B3FF"]

    def test_line_series_color(self, tmp_path):
        ch = _one_chart(tmp_path, chartType="line", categories=["A", "B"],
                        series=[{"name": "s", "values": [1, 2], "color": "#00FF00"}])
        assert ch["series"][0]["color"] == "#00FF00"

    def test_radar_series_colors(self, tmp_path):
        ch = _one_chart(tmp_path, chartType="radar", categories=["A", "B", "C"], series=TWO_SERIES)
        assert ch["chartType"] == "radar"
        assert [s["color"] for s in ch["series"]] == ["#FF9900", "#41B3FF"]

    def test_area_series_colors(self, tmp_path):
        ch = _one_chart(tmp_path, chartType="area", categories=["A", "B", "C"], series=TWO_SERIES)
        assert ch["chartType"] == "area"
        assert [s["color"] for s in ch["series"]] == ["#FF9900", "#41B3FF"]

    def test_default_colors_are_distinct_theme_colors(self, tmp_path):
        ch = _one_chart(tmp_path, chartType="bar", categories=["A"],
                        series=[{"name": "a", "values": [1]}, {"name": "b", "values": [2]}])
        colors = [s["color"] for s in ch["series"]]
        assert all(_HEX.match(c) for c in colors)
        assert colors[0] != colors[1]

    def test_bar_point_colors(self, tmp_path):
        ch = _one_chart(tmp_path, chartType="bar", categories=["A", "B", "C"],
                        series=[{"name": "s", "values": [1, 2, 3], "pointOverrides": {"2": {"color": "#123456"}}}])
        assert ch["series"][0]["pointOverrides"] == {"2": {"color": "#123456"}}

    def test_pie_point_overrides_colour_their_slices(self, tmp_path):
        ch = _one_chart(tmp_path, chartType="pie", categories=["A", "B"],
                        series=[{"name": "s", "values": [30, 70],
                                 "pointOverrides": {"0": {"color": "#FF0000"}, "1": {"color": "#00FF00"}}}])
        assert ch["series"][0]["pointOverrides"] == {"0": {"color": "#FF0000"}, "1": {"color": "#00FF00"}}

    def test_pie_slices_without_overrides_come_back_in_the_palette(self, tmp_path):
        ch = _one_chart(tmp_path, chartType="pie", categories=["A", "B", "C"],
                        series=[{"name": "s", "values": [1, 2, 3], "pointOverrides": {"1": {"color": "#123456"}}}])
        overrides = ch["series"][0]["pointOverrides"]
        assert list(overrides) == ["0", "1", "2"]
        assert overrides["1"] == {"color": "#123456"}
        assert all(_HEX.match(o["color"]) for o in overrides.values())

    def test_pie_point_overrides_survive_minimal_rebuild(self, tmp_path):
        # minimal output drops _chartXml, so the rebuild runs the builder on the
        # extracted keys alone: pointOverrides (what the extractor emits) must be honoured.
        first = _one_chart(tmp_path / "a", chartType="pie", categories=["A", "B"],
                           series=[{"name": "s", "values": [30, 70],
                                    "pointOverrides": {"0": {"color": "#FF0000"}, "1": {"color": "#00FF00"}}}])
        [clean] = minimize([first])
        assert "_chartXml" not in clean
        again = _one_chart(tmp_path / "b", **{k: v for k, v in clean.items() if k != "type"})
        assert again["series"][0]["pointOverrides"] == {"0": {"color": "#FF0000"}, "1": {"color": "#00FF00"}}

    def test_gradient_point(self, tmp_path):
        ch = _one_chart(tmp_path, chartType="bar", categories=["A", "B"],
                        series=[{"name": "s", "values": [1, 2], "pointOverrides": {"1": {"gradient": _GRADIENT}}}])
        overrides = ch["series"][0]["pointOverrides"]
        assert list(overrides) == ["1"]
        gradient = overrides["1"]["gradient"]
        assert [stop["color"] for stop in gradient["stops"]] == ["#FF0000", "#0000FF"]
        assert [stop["position"] for stop in gradient["stops"]] == [0, 1]
        assert gradient["angle"] == 90

    def test_gradient_point_sits_before_cat_and_val(self, tmp_path):
        """CT_BarSer orders a series' dPt before cat and val (#700).

        The gradient point used to be appended last, so a bar chart wrote
        c:dPt after c:cat / c:val, which a strict consumer rejects.
        """
        chart = _built_chart(tmp_path, chartType="bar", categories=["A", "B"],
                             series=[{"name": "s", "values": [1, 2], "pointOverrides": {"1": {"gradient": _GRADIENT}}}])
        ser = chart.plots[0].series[0]._element

        assert _children(ser) == ["idx", "order", "tx", "spPr", "dPt", "cat", "val"]

    def test_gradient_point_follows_the_point_colour(self, tmp_path):
        """The dPt python-pptx writes for a point colour stays ahead of the gradient one (#700)."""
        chart = _built_chart(tmp_path, chartType="bar", categories=["A", "B"],
                             series=[{"name": "s", "values": [1, 2],
                                      "pointOverrides": {"0": {"color": "#FF0000"}, "1": {"gradient": _GRADIENT}}}])
        ser = chart.plots[0].series[0]._element

        assert _children(ser) == ["idx", "order", "tx", "spPr", "dPt", "dPt", "cat", "val"]

    @pytest.mark.parametrize("chart_type", ["bar", "pie"])
    def test_gradient_wins_over_the_colour(self, tmp_path, chart_type):
        """A point with both a colour and a gradient gets one dPt, the gradient one (#745)."""
        chart = _built_chart(tmp_path, chartType=chart_type, categories=["A", "B"],
                             series=[{"name": "s", "values": [1, 2],
                                      "pointOverrides": {"1": {"color": "#FF0000", "gradient": _GRADIENT}}}])
        ser = chart.plots[0].series[0]._element
        points = [p for p in ser.findall(f"{_C}dPt") if p.find(f"{_C}idx").get("val") == "1"]

        assert len(points) == 1
        assert points[0].find(f"{_C}spPr/{_A}gradFill") is not None
        assert points[0].find(f"{_C}spPr/{_A}solidFill") is None

    @pytest.mark.parametrize("chart_type", ["bar", "pie"])
    def test_gradient_point_keeps_the_point_order(self, tmp_path, chart_type):
        """The gradient dPt takes its place among the coloured ones, so the points stay in order (#745)."""
        chart = _built_chart(tmp_path, chartType=chart_type, categories=["A", "B", "C"],
                             series=[{"name": "s", "values": [1, 2, 3],
                                      "pointOverrides": {"2": {"color": "#0000FF"}, "1": {"gradient": _GRADIENT},
                                                         "0": {"color": "#FF0000"}}}])
        ser = chart.plots[0].series[0]._element
        points = ser.findall(f"{_C}dPt")

        assert [p.find(f"{_C}idx").get("val") for p in points] == ["0", "1", "2"]
        assert points[1].find(f"{_C}spPr/{_A}gradFill") is not None

    def test_area_point_overrides_are_not_drawn(self, tmp_path):
        # An area is one surface per series: a point fill is not drawn, so none is written.
        chart = _built_chart(tmp_path, chartType="area", categories=["A", "B"],
                             series=[{"name": "s", "values": [1, 2],
                                      "pointOverrides": {"1": {"color": "#FF0000", "gradient": _GRADIENT}}}])
        assert chart._chartSpace.find(f".//{_C}dPt") is None


class TestTitleAndLabels:
    def test_title_text_color_size(self, tmp_path):
        ch = _one_chart(tmp_path, chartType="bar", categories=["A"], series=[{"name": "s", "values": [1]}],
                        title="Latency", style={"titleFont": {"color": "#112233", "size": 20}})
        assert ch["title"] == "Latency"
        assert ch["style"]["titleFont"] == {"color": "#112233", "size": 20}

    def test_no_title(self, tmp_path):
        ch = _one_chart(tmp_path, chartType="bar", categories=["A"], series=[{"name": "s", "values": [1]}])
        assert "title" not in ch

    def test_bar_data_labels_number_format(self, tmp_path):
        ch = _one_chart(tmp_path, chartType="bar", categories=["A", "B", "C"], series=TWO_SERIES,
                        dataLabels={"numberFormat": "$#,##0"})
        assert ch["dataLabels"] == {"numberFormat": "$#,##0"}
        assert "numberFormat" not in ch

    def test_pie_data_labels_default_to_percent(self, tmp_path):
        ch = _one_chart(tmp_path, chartType="pie", categories=["A", "B"],
                        series=[{"name": "s", "values": [1, 3]}], dataLabels=True)
        assert ch["dataLabels"] is True
        chart = _built_chart(tmp_path / "b", chartType="pie", categories=["A", "B"],
                             series=[{"name": "s", "values": [1, 3]}], dataLabels=True)
        dl = chart.plots[0].series[0].data_labels
        assert dl.show_percentage is True and dl.show_value is False
        assert dl.number_format == "0%" and dl.number_format_is_linked is False

    def test_pie_value_labels(self, tmp_path):
        chart = _built_chart(tmp_path, chartType="pie", categories=["A", "B"],
                             series=[{"name": "s", "values": [1, 3]}],
                             dataLabels={"content": ["value"], "numberFormat": "#,##0"})
        dl = chart.plots[0].series[0].data_labels
        assert dl.show_value is True and dl.show_percentage is False
        assert dl.number_format == "#,##0"

    def test_no_data_labels(self, tmp_path):
        ch = _one_chart(tmp_path, chartType="bar", categories=["A"], series=[{"name": "s", "values": [1]}])
        assert "dataLabels" not in ch


class TestLegend:
    def test_single_series_bar_hides_legend(self, tmp_path):
        ch = _one_chart(tmp_path, chartType="bar", categories=["A"], series=[{"name": "s", "values": [1]}])
        assert ch["legend"] is False

    def test_single_series_bar_legend_on_request(self, tmp_path):
        ch = _one_chart(tmp_path, chartType="bar", categories=["A"], series=[{"name": "s", "values": [1]}],
                        legend=True)
        assert ch["legend"] is True

    def test_multi_series_legend_off(self, tmp_path):
        ch = _one_chart(tmp_path, chartType="bar", categories=["A", "B", "C"], series=TWO_SERIES, legend=False)
        assert ch["legend"] is False

    @pytest.mark.parametrize("position,expected", [
        ("top", "TOP"), ("left", "LEFT"), ("right", "RIGHT"), (None, "BOTTOM"), ("nowhere", "BOTTOM"),
    ])
    def test_legend_position(self, tmp_path, position, expected):
        style = {"legendPosition": position} if position else {}
        chart = _built_chart(tmp_path, chartType="bar", categories=["A", "B", "C"], series=TWO_SERIES,
                             style=style)
        assert chart.legend.position.name == expected


class TestAxes:
    def test_value_axis_settings(self, tmp_path):
        ch = _one_chart(tmp_path, chartType="bar", categories=["A", "B"],
                        series=[{"name": "s", "values": [1, 2]}],
                        yAxis={"min": 0, "max": 10, "majorUnit": 2, "gridlines": False,
                               "line": "none", "tickMark": "none"},
                        xAxis={"gridlines": True, "line": "none", "tickMark": "none"})
        assert ch["yAxis"] == {"min": 0, "max": 10, "majorUnit": 2, "gridlines": False,
                               "line": "none", "tickMark": "none"}
        assert ch["xAxis"] == {"gridlines": True, "line": "none", "tickMark": "none"}

    def test_horizontal_bar_value_axis_is_x(self, tmp_path):
        ch = _one_chart(tmp_path, chartType="bar", horizontal=True, categories=["A", "B"],
                        series=[{"name": "s", "values": [1, 2]}],
                        xAxis={"min": 0, "max": 10, "gridlines": False}, yAxis={"tickMark": "none"})
        assert ch["xAxis"] == {"min": 0, "max": 10, "gridlines": False}
        assert ch["yAxis"] == {"tickMark": "none"}

    def test_default_axes_have_value_gridlines(self, tmp_path):
        ch = _one_chart(tmp_path, chartType="line", categories=["A", "B"], series=[{"name": "s", "values": [1, 2]}])
        assert "xAxis" not in ch and "yAxis" not in ch  # default gridlines, no scaling: nothing to record

    def test_radar_value_axis_scale(self, tmp_path):
        ch = _one_chart(tmp_path, chartType="radar", categories=["A", "B", "C"],
                        series=[{"name": "s", "values": [1, 2, 3]}],
                        yAxis={"min": 0, "max": 5, "majorUnit": 1})
        assert ch["chartType"] == "radar"
        assert ch["yAxis"] == {"min": 0, "max": 5, "majorUnit": 1}

    def test_gridline_and_axis_style(self, tmp_path):
        chart = _built_chart(tmp_path, chartType="bar", categories=["A", "B"],
                             series=[{"name": "s", "values": [1, 2]}],
                             style={"gridlineColor": "#ABCDEF", "gridlineWidth": 1, "gridlineDash": "dot",
                                    "axisColor": "#010203", "axisWidth": 2,
                                    "font": {"color": "#334455", "size": 12}})
        cs = chart._chartSpace
        gl_ln = cs.find(f".//{_C}valAx/{_C}majorGridlines/{_C}spPr/{_A}ln")
        assert gl_ln.get("w") == "12700"
        assert gl_ln.find(f"{_A}solidFill/{_A}srgbClr").get("val") == "ABCDEF"
        assert gl_ln.find(f"{_A}prstDash").get("val") == "sysDot"  # the name "dot", as on shapes
        for ax in ("valAx", "catAx"):
            ln = cs.find(f".//{_C}{ax}/{_C}spPr/{_A}ln")
            assert ln.get("w") == "25400"
            assert ln.find(f"{_A}solidFill/{_A}srgbClr").get("val") == "010203"
        assert chart.value_axis.tick_labels.font.size.pt == 12
        assert chart.value_axis.tick_labels.font.color.rgb == RGBColor.from_string("334455")
        assert cs.find(f".//{_C}minorGridlines") is None

    def test_explicit_gridlines_true_keeps_styled_gridlines(self, tmp_path):
        chart = _built_chart(tmp_path, chartType="bar", categories=["A"], series=[{"name": "s", "values": [1]}],
                             yAxis={"gridlines": True, "max": 5})
        assert chart.value_axis.has_major_gridlines
        assert chart.value_axis.maximum_scale == 5

    def test_chart_font_size_applies_with_axis_defs(self, tmp_path):
        chart = _built_chart(tmp_path, chartType="bar", categories=["A"], series=[{"name": "s", "values": [1]}],
                             yAxis={"max": 5}, dataLabels=True, _chartFontSize=1400)
        assert chart.value_axis.tick_labels.font.size.pt == 14
        assert chart.plots[0].series[0].data_labels.font.size.pt == 14

    def test_value_axis_scale_keeps_theme_tick_styling(self, tmp_path):
        # Regression (#630): setting only the scale must not drop theme tick styling.
        scaled = _built_chart(tmp_path / "a", chartType="bar", categories=["A", "B"],
                              series=[{"name": "s", "values": [1, 2]}],
                              yAxis={"min": 0, "max": 5, "majorUnit": 1})
        plain = _built_chart(tmp_path / "b", chartType="bar", categories=["A", "B"],
                             series=[{"name": "s", "values": [1, 2]}])
        sf = scaled.value_axis.tick_labels.font
        pf = plain.value_axis.tick_labels.font
        assert sf.size == pf.size
        assert sf.name == pf.name
        assert sf.color.type == pf.color.type
        assert sf.color.rgb == pf.color.rgb
        # Theme styling, not the python-pptx default (unset).
        assert sf.size.pt == 10 and sf.name is not None

    def test_value_axis_scale_keeps_theme_axis_line(self, tmp_path):
        # The subtle axis line is applied even when only the scale is set.
        chart = _built_chart(tmp_path, chartType="bar", categories=["A", "B"],
                             series=[{"name": "s", "values": [1, 2]}], yAxis={"max": 5})
        ln = chart._chartSpace.find(f".//{_C}valAx/{_C}spPr/{_A}ln")
        assert ln is not None and ln.find(f"{_A}solidFill/{_A}srgbClr") is not None

    def test_minimal_round_trip_stays_themed(self, tmp_path):
        # A --minimal round trip drops the _ keys (incl. _chartFontSize); the
        # rebuilt chart must look like fresh JSON, not a styling-preserved import.
        first = _one_chart(tmp_path / "a", chartType="bar", categories=["A", "B"],
                           series=[{"name": "s", "values": [1, 2]}],
                           yAxis={"min": 0, "max": 5, "majorUnit": 1})
        [stripped] = minimize([{k: v for k, v in first.items()}])
        chart = _built_chart(tmp_path / "b", **{k: v for k, v in stripped.items() if k != "type"})
        assert "_chartFontSize" not in stripped
        f = chart.value_axis.tick_labels.font
        assert f.size.pt == 10 and f.name is not None and f.color.type is not None

    def test_value_axis_line_none_wins_over_theme(self, tmp_path):
        # line "none" removes the value-axis line while the tick labels stay themed,
        # and the axis c:spPr stays in schema order (before c:txPr).
        chart = _built_chart(tmp_path, chartType="bar", categories=["A", "B"],
                             series=[{"name": "s", "values": [1, 2]}],
                             yAxis={"line": "none"})
        val_ax = chart._chartSpace.find(f".//{_C}valAx")
        lns = val_ax.findall(f"{_C}spPr/{_A}ln")
        assert len(lns) == 1 and [c.tag for c in lns[0]] == [f"{_A}noFill"]
        tags = [c.tag for c in val_ax]
        assert tags.index(f"{_C}spPr") < tags.index(f"{_C}txPr")
        assert chart.value_axis.tick_labels.font.size.pt == 10

    def test_area_value_axis_keeps_theme_tick_styling(self, tmp_path):
        cats = ["A", "B", "C"]
        series = [{"name": "s", "values": [1, 2, 3]}]
        scaled = _built_chart(tmp_path / "a", chartType="area", categories=cats, series=series,
                              yAxis={"max": 5})
        plain = _built_chart(tmp_path / "b", chartType="area", categories=cats, series=series)
        sf = scaled.value_axis.tick_labels.font
        pf = plain.value_axis.tick_labels.font
        assert (sf.size, sf.name, sf.color.rgb) == (pf.size, pf.name, pf.color.rgb)
        assert sf.size.pt == 10 and sf.name is not None

    def test_radar_value_axis_keeps_theme_tick_styling(self, tmp_path):
        # The chart-radar guide sets yAxis for the scoring scale; the radial
        # tick labels must still get theme styling (#630).
        cats = ["A", "B", "C"]
        series = [{"name": "s", "values": [1, 2, 3]}]
        scaled = _built_chart(tmp_path / "a", chartType="radar", categories=cats, series=series,
                              yAxis={"min": 0, "max": 5, "majorUnit": 1})
        plain = _built_chart(tmp_path / "b", chartType="radar", categories=cats, series=series)
        sf = scaled.value_axis.tick_labels.font
        pf = plain.value_axis.tick_labels.font
        assert scaled._chartSpace.find(f".//{_C}radarChart") is not None
        assert (sf.size, sf.name, sf.color.rgb) == (pf.size, pf.name, pf.color.rgb)
        assert sf.size.pt == 10 and sf.name is not None


class TestBarAndLineStyle:
    def test_gap_width_and_overlap(self, tmp_path):
        ch = _one_chart(tmp_path, chartType="bar", categories=["A", "B", "C"], series=TWO_SERIES,
                        gapWidth=50, overlap=20)
        assert (ch["gapWidth"], ch["overlap"]) == (50, 20)

    @pytest.mark.parametrize("stacked,expected", [(False, 80), (True, 60)])
    def test_default_gap_width(self, tmp_path, stacked, expected):
        ch = _one_chart(tmp_path, chartType="bar", stacked=stacked, categories=["A", "B", "C"], series=TWO_SERIES)
        assert ch["gapWidth"] == expected

    def test_gap_width_zero_is_kept(self, tmp_path):
        ch = _one_chart(tmp_path, chartType="bar", categories=["A", "B", "C"], series=TWO_SERIES, gapWidth=0)
        assert ch["gapWidth"] == 0

    def test_line_width_marker_size(self, tmp_path):
        chart = _built_chart(tmp_path, chartType="line", categories=["A", "B"],
                             series=[{"name": "s", "values": [1, 2], "color": "#00FF00"}],
                             lineWidth=4, marker={"size": 11})
        series = chart.plots[0].series[0]
        assert series.format.line.width.pt == 4
        assert series.marker.size == 11
        assert series.marker.style.name == "CIRCLE"

    def test_smooth_is_written(self, tmp_path):
        chart = _built_chart(tmp_path, chartType="line", categories=["A", "B"],
                             series=[{"name": "s", "values": [1, 2]}], smooth=True)
        smooth = chart._chartSpace.find(f".//{_C}ser/{_C}smooth")
        assert smooth is not None and smooth.get("val") == "1"

    def test_smooth_round_trips(self, tmp_path):
        ch = _one_chart(tmp_path, chartType="line", categories=["A", "B"],
                        series=[{"name": "s", "values": [1, 2]}], smooth=True)
        assert ch.get("smooth") is True

    def test_not_smooth_is_not_recorded(self, tmp_path):
        ch = _one_chart(tmp_path, chartType="line", categories=["A", "B"],
                        series=[{"name": "s", "values": [1, 2]}])
        assert "smooth" not in ch


class TestRebuildFromExtracted:
    """The extractor keeps the whole chart XML in ``_chartXml``; rebuilding restores it
    while the structured fields still match ``_chartFingerprint``."""

    def test_second_round_trip_is_stable(self, tmp_path):
        first = _one_chart(tmp_path / "a", chartType="bar", categories=["A", "B", "C"], series=TWO_SERIES,
                           title="T", dataLabels={"numberFormat": "#,##0"})
        assert first["dataLabels"] == {"numberFormat": "#,##0"}
        assert "<c:barChart>" in first["_chartXml"]
        again = _one_chart(tmp_path / "b", **{k: v for k, v in first.items() if k != "type"})
        for key in ("chartType", "categories", "series", "title", "dataLabels", "legend"):
            assert again[key] == first[key], key

    def test_user_shapes_survive(self, tmp_path):
        first = _one_chart(tmp_path / "a", chartType="bar", categories=["A"], series=[{"name": "s", "values": [1]}])
        drawing = ('<c:userShapes xmlns:c="http://schemas.openxmlformats.org/drawingml/2006/chart" '
                   'xmlns:cdr="http://schemas.openxmlformats.org/drawingml/2006/chartDrawing"/>')
        props = {k: v for k, v in first.items() if k != "type"}
        props["_chartUserShapes"] = drawing
        again = _one_chart(tmp_path / "b", **props)
        assert again["_chartUserShapes"] == drawing

    def test_edited_values_win_over_chart_xml(self, tmp_path):
        first = _one_chart(tmp_path / "a", chartType="bar", categories=["A", "B"],
                           series=[{"name": "s", "values": [1, 2]}])
        props = {k: v for k, v in first.items() if k != "type"}
        props["categories"] = ["X", "Y"]
        props["series"][0]["values"] = [7, 9]
        again = _one_chart(tmp_path / "b", **props)
        assert again["categories"] == ["X", "Y"]
        assert again["series"][0]["values"] == [7, 9]

    def test_edited_title_and_color_win_over_chart_xml(self, tmp_path):
        first = _one_chart(tmp_path / "a", chartType="line", categories=["A", "B"], title="Old",
                           series=[{"name": "s", "values": [1, 2], "color": "#FF0000"}], smooth=True)
        props = {k: v for k, v in first.items() if k != "type"}
        props["title"] = "New"
        props["series"][0]["color"] = "#00FF00"
        again = _one_chart(tmp_path / "b", **props)
        assert again["title"] == "New"
        assert again["series"][0]["color"] == "#00FF00"
        assert again["smooth"] is True

    def _tagged(self, tmp_path: Path) -> dict:
        """Extracted chart whose _chartXml title differs from its JSON title."""
        out = _one_chart(tmp_path, chartType="bar", categories=["A", "B"], title="JSON",
                         series=[{"name": "s", "values": [1, 2]}])
        assert ">JSON<" in out["_chartXml"]
        out["_chartXml"] = out["_chartXml"].replace(">JSON<", ">FROM_XML<")
        return {k: v for k, v in out.items() if k != "type"}

    def test_unedited_chart_restores_chart_xml(self, tmp_path):
        props = self._tagged(tmp_path / "a")
        props["x"] += 50  # geometry is not chart content
        props["series"][0]["values"] = [1.0, 2.0]  # same numbers, other spelling
        assert _one_chart(tmp_path / "b", **props)["title"] == "FROM_XML"

    def test_chart_xml_without_fingerprint_is_restored(self, tmp_path):
        # JSON extracted before the fingerprint existed keeps the old behaviour
        props = self._tagged(tmp_path / "a")
        del props["_chartFingerprint"]
        props["title"] = "Edited"
        assert _one_chart(tmp_path / "b", **props)["title"] == "FROM_XML"

    def test_edit_skips_chart_xml(self, tmp_path):
        props = self._tagged(tmp_path / "a")
        props["title"] = "Edited"
        assert _one_chart(tmp_path / "b", **props)["title"] == "Edited"

    def test_fingerprint_survives_the_written_json(self, tmp_path):
        # what an agent edits is the slide file on disk, not the in-memory dict
        deck = _make_deck(tmp_path, [_chart(chartType="line", categories=["A", "B"], smooth=True,
                                            series=[{"name": "s", "values": [1.5, 2]}])])
        generate(deck, output_path=tmp_path / "out.pptx")
        pptx_to_json(tmp_path / "out.pptx", tmp_path / "x")
        [slide_file] = (tmp_path / "x" / "slides").glob("slide-*.json")
        [ch] = _charts(json.loads(slide_file.read_text()))
        assert ch["_chartFingerprint"] == chart_fingerprint(ch)

    def test_broken_chart_xml_falls_back_to_normal_build(self, tmp_path, capsys):
        ch = _one_chart(tmp_path, chartType="line", categories=["A", "B"],
                        series=[{"name": "s", "values": [1, 2], "color": "#00FF00"}], _chartXml="<not xml")
        assert "chart XML restore failed" in capsys.readouterr().err
        assert ch["chartType"] == "line"
        assert ch["series"][0]["color"] == "#00FF00"

    def test_user_shapes_survive_an_edit(self, tmp_path):
        props = self._tagged(tmp_path / "a")
        props["_chartUserShapes"] = _USER_SHAPES
        props["title"] = "Edited"
        again = _one_chart(tmp_path / "b", **props)
        assert again["title"] == "Edited"  # built from its JSON
        assert again["_chartUserShapes"] == _USER_SHAPES

    def test_built_chart_is_rebuildable(self, tmp_path):
        ch = _one_chart(tmp_path, chartType="bar", categories=["A"], series=[{"name": "s", "values": [1]}])
        assert "_chartRebuildable" not in ch

    def test_edited_radar_is_built_from_json(self, tmp_path):
        (tmp_path / "a").mkdir()
        source = _foreign_chart_pptx(tmp_path / "a" / "in.pptx", "radar")
        [ch] = _charts(pptx_to_json(source, tmp_path / "a" / "x")["slides"][-1])
        assert ch["chartType"] == "radar"
        assert ch["marker"] == {"shape": "none"}
        assert "_chartRebuildable" not in ch
        ch["series"][0]["values"] = [5, 6]
        deck = _make_deck(tmp_path / "b", [ch])
        result = generate(deck, output_path=tmp_path / "b" / "out.pptx")
        assert "errors" not in result
        assert _plot_tags(tmp_path / "b" / "out.pptx") == ["radarChart"]
        [again] = _charts(pptx_to_json(tmp_path / "b" / "out.pptx", tmp_path / "c")["slides"][-1])
        assert again["series"][0]["values"] == [5, 6]

    def test_unedited_radar_keeps_its_series_lines(self, tmp_path):
        (tmp_path / "a").mkdir()
        source = _foreign_chart_pptx(tmp_path / "a" / "in.pptx", "radar")
        [ch] = _charts(pptx_to_json(source, tmp_path / "a" / "x")["slides"][-1])
        deck = _make_deck(tmp_path / "b", [ch])
        generate(deck, output_path=tmp_path / "b" / "out.pptx")
        [frame] = [s for s in Presentation(str(tmp_path / "b" / "out.pptx")).slides[0].shapes if s.has_chart]
        assert frame.chart._chartSpace.find(f".//{_C}ser/{_C}spPr/{_A}ln") is None

    def test_edited_area_is_built_from_json(self, tmp_path):
        (tmp_path / "a").mkdir()
        source = _foreign_chart_pptx(tmp_path / "a" / "in.pptx", "area")
        [ch] = _charts(pptx_to_json(source, tmp_path / "a" / "x")["slides"][-1])
        assert ch["chartType"] == "area"
        assert "_chartRebuildable" not in ch
        ch["series"][0]["values"] = [5, 6]
        deck = _make_deck(tmp_path / "b", [ch])
        result = generate(deck, output_path=tmp_path / "b" / "out.pptx")
        assert "errors" not in result
        assert _plot_tags(tmp_path / "b" / "out.pptx") == ["areaChart"]
        [again] = _charts(pptx_to_json(tmp_path / "b" / "out.pptx", tmp_path / "c")["slides"][-1])
        assert again["series"][0]["values"] == [5, 6]

    def test_edited_scatter_is_built_from_json(self, tmp_path):
        ch = _one_chart(
            tmp_path / "a",
            chartType="scatter",
            series=[{"name": "s", "points": [[1, 10], [2, 20]], "color": "#FF9900"}],
        )
        ch["series"][0]["points"] = [[1, 10], [2, 99]]
        deck = _make_deck(tmp_path / "b", [ch])
        result = generate(deck, output_path=tmp_path / "b" / "out.pptx")
        assert "errors" not in result
        assert _plot_tags(tmp_path / "b" / "out.pptx") == ["scatterChart"]
        [again] = _charts(pptx_to_json(tmp_path / "b" / "out.pptx", tmp_path / "c")["slides"][-1])
        assert again["series"][0]["points"] == [[1, 10], [2, 99]]


_USER_SHAPES = ('<c:userShapes xmlns:c="http://schemas.openxmlformats.org/drawingml/2006/chart" '
                'xmlns:cdr="http://schemas.openxmlformats.org/drawingml/2006/chartDrawing"/>')


def _plot_tags(pptx: Path) -> list[str]:
    """Plot element names (barChart, areaChart…) of the chart on a PPTX's last slide."""
    [frame] = [s for s in list(Presentation(str(pptx)).slides)[-1].shapes if s.has_chart]
    plot_area = frame.chart._chartSpace.find(f".//{_C}plotArea")
    return [el.tag.removeprefix(_C) for el in plot_area if el.tag.endswith("Chart")]


def _foreign_chart_pptx(path: Path, kind: str) -> Path:
    """A one-chart PPTX built directly with python-pptx."""
    from copy import deepcopy

    from pptx.chart.data import CategoryChartData
    from pptx.enum.chart import XL_CHART_TYPE
    from pptx.util import Inches

    def add(prs, chart_type):
        data = CategoryChartData()
        data.categories = ["A", "B"]
        data.add_series("s", (1, 2))
        slide = prs.slides.add_slide(prs.slide_layouts[-1])
        return slide.shapes.add_chart(chart_type, Inches(1), Inches(1), Inches(6), Inches(4), data).chart

    template = Path(__file__).parent.parent / "sdpm" / "templates" / "blank-dark.pptx"
    prs = Presentation(str(template))
    if kind == "combo":
        # a clustered column chart with a line plot on the same axes
        chart = add(prs, XL_CHART_TYPE.COLUMN_CLUSTERED)
        line = deepcopy(add(Presentation(str(template)), XL_CHART_TYPE.LINE)._chartSpace.find(f".//{_C}lineChart"))
        bar = chart._chartSpace.find(f".//{_C}barChart")
        for mine, theirs in zip(line.findall(f"{_C}axId"), bar.findall(f"{_C}axId")):
            mine.set("val", theirs.get("val"))
        bar.addnext(line)
    elif kind == "scatter_lines":
        # PowerPoint's scatter with lines, which chartType "scatter" does not describe
        from pptx.chart.data import XyChartData
        data = XyChartData()
        xy = data.add_series("s")
        xy.add_data_point(1, 1)
        xy.add_data_point(2, 2)
        slide = prs.slides.add_slide(prs.slide_layouts[-1])
        slide.shapes.add_chart(XL_CHART_TYPE.XY_SCATTER_LINES, Inches(1), Inches(1), Inches(6), Inches(4), data)
    else:
        add(prs, {"area": XL_CHART_TYPE.AREA, "radar": XL_CHART_TYPE.RADAR,
                  "stacked100": XL_CHART_TYPE.COLUMN_STACKED_100}[kind])
    prs.save(str(path))
    return path


class TestChartsTheJsonCannotDescribe:
    """A chart read back as a type chartType does not have (100% stacked, combo)
    keeps its ``_chartXml`` when edited, instead of turning into a bar chart."""

    def _extract(self, tmp_path: Path, kind: str) -> tuple[dict, list[str]]:
        tmp_path.mkdir(parents=True)
        source = _foreign_chart_pptx(tmp_path / "in.pptx", kind)
        out = pptx_to_json(source, tmp_path / "x")
        [ch] = _charts(out["slides"][-1])
        return ch, _plot_tags(source)

    def _build(self, tmp_path: Path, elem: dict) -> tuple[dict, list[str]]:
        deck = _make_deck(tmp_path, [elem])
        result = generate(deck, output_path=tmp_path / "out.pptx")
        return result, _plot_tags(tmp_path / "out.pptx")

    @pytest.mark.parametrize("kind", ["stacked100", "combo", "scatter_lines"])
    def test_edited_chart_keeps_its_type(self, tmp_path, kind):
        ch, original = self._extract(tmp_path / "a", kind)
        assert ch["_chartRebuildable"] is False
        ch["series"][0]["values"] = [5, 6]
        result, plots = self._build(tmp_path / "b", ch)
        assert plots == original
        rules = [d["rule"] for d in result.get("errors", {}).get("lintDiagnostics", [])]
        assert "chart-edit-ignored" in rules

    def test_unedited_chart_has_no_diagnostic(self, tmp_path):
        ch, original = self._extract(tmp_path / "a", "stacked100")
        result, plots = self._build(tmp_path / "b", ch)
        assert plots == original
        assert "errors" not in result

    def test_without_chart_xml_it_is_built_from_json(self, tmp_path):
        ch, _ = self._extract(tmp_path / "a", "stacked100")
        ch["series"][0]["values"] = [5, 6]
        del ch["_chartXml"]
        result, plots = self._build(tmp_path / "b", ch)
        assert plots == ["barChart"]
        assert "errors" not in result

    def test_empty_chart_keeps_its_xml(self, tmp_path):
        ch = _one_chart(tmp_path / "a", chartType="line", series=[])
        assert ch["_chartRebuildable"] is False
        ch["series"][0]["values"] = [5]  # the dummy series the extractor adds
        _, plots = self._build(tmp_path / "b", {k: v for k, v in ch.items()})
        assert plots == ["lineChart"]
        [frame] = [s for s in Presentation(str(tmp_path / "b" / "out.pptx")).slides[0].shapes if s.has_chart]
        assert frame.chart._chartSpace.findall(f".//{_C}ser") == []


class TestInvalidInput:
    def test_unknown_chart_type_degrades_to_bar(self, tmp_path):
        ch = _one_chart(tmp_path, chartType="funnel", categories=["A"], series=[{"name": "s", "values": [1]}])
        assert ch["chartType"] == "bar"

    def test_unsupported_combination_drops_flag(self, tmp_path):
        # pie has no stacked/horizontal variant: the flags are ignored, the type kept
        ch = _one_chart(tmp_path, chartType="pie", stacked=True, horizontal=True, categories=["A", "B"],
                        series=[{"name": "s", "values": [1, 2]}])
        assert ch["chartType"] == "pie"
        assert "stacked" not in ch and "horizontal" not in ch

    def test_line_stacked_has_no_variant(self, tmp_path):
        ch = _one_chart(tmp_path, chartType="line", stacked=True, categories=["A"], series=[{"name": "s", "values": [1]}])
        assert ch["chartType"] == "line"
        assert "stacked" not in ch

    def test_short_values_are_kept_short(self, tmp_path):
        ch = _one_chart(tmp_path, chartType="bar", categories=["A", "B", "C"], series=[{"name": "s", "values": [1]}])
        assert ch["categories"] == ["A", "B", "C"]
        assert ch["series"][0]["values"] == [1]

    def test_missing_values_round_trip_as_none(self, tmp_path):
        ch = _one_chart(tmp_path, chartType="line", categories=["A", "B"],
                        series=[{"name": "s", "values": [1, None]}])
        assert ch["series"][0]["values"] == [1, None]

    def test_no_series_keeps_an_empty_chart(self, tmp_path):
        ch = _one_chart(tmp_path, chartType="bar", series=[])
        # extractor's decorative-chart path: dummy series so the builder can rebuild it
        assert ch["series"] == [{"name": "", "values": [1]}]
        assert "_chartXml" in ch

    @pytest.mark.parametrize("overrides", [
        {"9": {"color": "#123456"}}, {"-1": {"color": "#123456"}}, {"x": {"color": "#123456"}},
        {"0": "#123456"}, {"0": {"color": "red"}},
    ])
    def test_bad_point_override_is_ignored(self, tmp_path, overrides):
        ch = _one_chart(tmp_path, chartType="bar", categories=["A"],
                        series=[{"name": "s", "values": [1], "pointOverrides": overrides}])
        assert ch["series"][0]["values"] == [1]
        assert "pointOverrides" not in ch["series"][0]

    @pytest.mark.parametrize("gradient", [
        {"stops": [{"position": 0, "color": "#FF0000"}]},
        {"stops": [{"position": 0, "color": "red"}, {"position": 1, "color": "#0000FF"}]},
        {"stops": [{"position": "a", "color": "#FF0000"}, {"position": None, "color": "#0000FF"}]},
        "<broken",
    ])
    def test_bad_point_gradient_falls_back_to_the_colour(self, tmp_path, gradient):
        ch = _one_chart(tmp_path, chartType="bar", categories=["A"],
                        series=[{"name": "s", "values": [1],
                                 "pointOverrides": {"0": {"gradient": gradient, "color": "#123456"}}}])
        assert ch["series"][0]["pointOverrides"] == {"0": {"color": "#123456"}}

    def test_invalid_series_color_is_an_error(self, tmp_path):
        deck = _make_deck(tmp_path, [_chart(chartType="bar", categories=["A"],
                                            series=[{"name": "s", "values": [1], "color": "red"}])])
        with pytest.raises(ValueError):
            generate(deck, output_path=tmp_path / "out.pptx")


def test_extracted_chart_is_json_serialisable(tmp_path):
    ch = _one_chart(tmp_path, chartType="donut", categories=["A", "B"],
                    series=[{"name": "s", "values": [1, 2]}], holeSize=50, dataLabels=True)
    json.dumps(ch)
    out = pptx_to_json(tmp_path / "out.pptx", tmp_path / "again")
    assert _charts(out["slides"][0])[0]["holeSize"] == 50


@pytest.mark.parametrize("chart_type", ["bar", "line", "radar"])
@pytest.mark.parametrize("extra", [{}, {"yAxis": {"line": "none"}}, {"xAxis": {"line": "none", "gridlines": True}}])
def test_axis_sppr_follows_ooxml_schema_order(tmp_path, chart_type, extra):
    chart = _built_chart(
        tmp_path,
        chartType=chart_type,
        categories=["A", "B", "C"],
        series=[{"name": "s", "values": [1, 2, 3]}],
        **extra,
    )
    cs = chart._chartSpace
    cs_tags = [child.tag for child in cs]
    assert f"{_C}spPr" in cs_tags
    for later in (f"{_C}txPr", f"{_C}externalData", f"{_C}printSettings", f"{_C}userShapes", f"{_C}extLst"):
        if later in cs_tags:
            assert cs_tags.index(f"{_C}spPr") < cs_tags.index(later)

    ax_tags = ["valAx", "catAx"]
    for ax_name in ax_tags:
        ax = cs.find(f".//{_C}{ax_name}")
        assert ax is not None
        tags = [child.tag for child in ax]
        assert f"{_C}spPr" in tags
        sppr_idx = tags.index(f"{_C}spPr")
        if f"{_C}tickLblPos" in tags:
            assert tags.index(f"{_C}tickLblPos") < sppr_idx
        for later in (f"{_C}txPr", f"{_C}crossAx", f"{_C}crosses", f"{_C}crossBetween"):
            if later in tags:
                assert sppr_idx < tags.index(later)
        if f"{_C}majorGridlines" in tags:
            gl_idx = tags.index(f"{_C}majorGridlines")
            for later in (f"{_C}numFmt", f"{_C}tickLblPos", f"{_C}spPr", f"{_C}txPr", f"{_C}crossAx"):
                if later in tags:
                    assert gl_idx < tags.index(later)


@pytest.mark.parametrize("stacked", [False, True])
@pytest.mark.parametrize("horizontal", [False, True])
def test_bar_gap_width_and_overlap_follow_ooxml_schema_order(tmp_path, stacked, horizontal):
    chart = _built_chart(tmp_path, chartType="bar", categories=["A", "B", "C"],
                         series=TWO_SERIES, stacked=stacked, horizontal=horizontal)
    bar = chart._chartSpace.find(f".//{_C}barChart")
    tags = [child.tag.removeprefix(_C) for child in bar]
    gap_idx, overlap_idx = tags.index("gapWidth"), tags.index("overlap")
    last_ser = max(i for i, t in enumerate(tags) if t in ("ser", "dLbls"))
    first_ax = tags.index("axId")
    assert last_ser < gap_idx < overlap_idx < first_ax


# --- Stage 1a of the shared chart model ------------------------------------------

_KIND_PROPS = {
    "bar": {"chartType": "bar"},
    "barHorizontal": {"chartType": "bar", "horizontal": True},
    "barStacked": {"chartType": "bar", "stacked": True},
    "barStackedHorizontal": {"chartType": "bar", "stacked": True, "horizontal": True},
    "line": {"chartType": "line"},
    "area": {"chartType": "area"},
    "pie": {"chartType": "pie"},
    "donut": {"chartType": "donut"},
    "radar": {"chartType": "radar"},
    "scatter": {"chartType": "scatter"},
}


def _base(kind: str) -> dict:
    """A two-series chart of ``kind`` with three points per series."""
    props = json.loads(json.dumps(_KIND_PROPS[kind]))
    if kind == "scatter":
        props["series"] = [{"name": "a", "points": [[1, 2], [3, 4], [5, 6]]},
                           {"name": "b", "points": [[2, 3], [4, 5], [6, 7]]}]
    else:
        props["categories"] = ["A", "B", "C"]
        props["series"] = [{"name": "a", "values": [1, 2, 3]}, {"name": "b", "values": [3, 2, 1]}]
    return props


def _set(**fields):
    return lambda props, kind: props.update(json.loads(json.dumps(fields)))


def _series0(**fields):
    return lambda props, kind: props["series"][0].update(json.loads(json.dumps(fields)))


def _gridlines(axis: str):
    """The axis' gridlines set to the opposite of its default, so writing them changes the chart."""
    from sdpm.engine.builder.elements.chart_axes import default_gridlines
    return lambda props, kind: props.update({axis: {"gridlines": not default_gridlines(kind, axis)}})


def _gridlines_check(axis: str):
    from sdpm.engine.builder.elements.chart_axes import default_gridlines

    def check(ch, kind):
        default = default_gridlines(kind, axis)
        return ch.get(axis, {}).get("gridlines", default) is (not default)
    return check


def _axis_value(axis: str, key: str, value):
    return (_set(**{axis: {key: value}}), None, lambda ch, kind: ch[axis][key] == value)


# Field path of chart_model.APPLIES → (write the field, write the "without" form or
# None for the plain base, check the read-back JSON or None for "the XML is unchanged").
_ROWS = {
    "categories": (_set(categories=["X", "Y", "Z"]), None, lambda ch, k: ch["categories"] == ["X", "Y", "Z"]),
    "stacked": (_set(stacked=True), None, lambda ch, k: ch.get("stacked") is True),
    "horizontal": (_set(horizontal=True), None, lambda ch, k: ch.get("horizontal") is True),
    "smooth": (_set(smooth=True), None, lambda ch, k: ch.get("smooth") is True),
    "holeSize": (_set(holeSize=60), None, lambda ch, k: ch["holeSize"] == 60),
    "gapWidth": (_set(gapWidth=120), None, lambda ch, k: ch["gapWidth"] == 120),
    "overlap": (_set(overlap=20), None, lambda ch, k: ch["overlap"] == 20),
    "title": (_set(title="T"), None, lambda ch, k: ch["title"] == "T"),
    "legend": (_set(legend=False), None, lambda ch, k: ch["legend"] is False),
    "style": (_set(title="T", style={"titleFont": {"size": 20, "color": "#112233"}}), _set(title="T"),
              lambda ch, k: ch["style"]["titleFont"] == {"size": 20, "color": "#112233"}),
    "xAxis": (_set(xAxis={"tickMark": "none"}), None, lambda ch, k: ch["xAxis"] == {"tickMark": "none"}),
    "yAxis": (_set(yAxis={"tickMark": "none"}), None, lambda ch, k: ch["yAxis"] == {"tickMark": "none"}),
    "xAxis.min": _axis_value("xAxis", "min", 1),
    "xAxis.max": _axis_value("xAxis", "max", 500),
    "xAxis.majorUnit": _axis_value("xAxis", "majorUnit", 50),
    "yAxis.min": _axis_value("yAxis", "min", 1),
    "yAxis.max": _axis_value("yAxis", "max", 500),
    "yAxis.majorUnit": _axis_value("yAxis", "majorUnit", 50),
    "xAxis.gridlines": (_gridlines("xAxis"), None, _gridlines_check("xAxis")),
    "yAxis.gridlines": (_gridlines("yAxis"), None, _gridlines_check("yAxis")),
    "xAxis.line": _axis_value("xAxis", "line", "none"),
    "yAxis.line": _axis_value("yAxis", "line", "none"),
    "xAxis.tickMark": _axis_value("xAxis", "tickMark", "none"),
    "yAxis.tickMark": _axis_value("yAxis", "tickMark", "none"),
    "dataLabels": (_set(dataLabels=True), None, lambda ch, k: ch["dataLabels"] is True),
    "dataLabels.content.percent": (_set(dataLabels={"content": ["value", "percent"]}),
                                   _set(dataLabels={"content": ["value"]}),
                                   lambda ch, k: ch["dataLabels"] == {"content": ["value", "percent"]}),
    "dataLabels.content.category": (_set(dataLabels={"content": ["value", "category"]}),
                                    _set(dataLabels={"content": ["value"]}),
                                    lambda ch, k: ch["dataLabels"] == {"content": ["value", "category"]}),
    "marker": (_set(marker={"size": 12}), None, lambda ch, k: ch["marker"] == {"size": 12}),
    "lineWidth": (_set(lineWidth=4), None, lambda ch, k: ch["lineWidth"] == 4),
    "dashStyle": (_set(dashStyle="dot"), None, lambda ch, k: ch["dashStyle"] == "dot"),
    "series.color": (_series0(color="#123456"), None, lambda ch, k: ch["series"][0]["color"] == "#123456"),
    "series.pointOverrides": (_series0(pointOverrides={}), None, None),
    "point.color": (_series0(pointOverrides={"1": {"color": "#123456"}}), None,
                    lambda ch, k: ch["series"][0]["pointOverrides"]["1"] == {"color": "#123456"}),
    "point.gradient": (_series0(pointOverrides={"1": {"gradient": _GRADIENT}}), None,
                       lambda ch, k: [s["color"] for s in ch["series"][0]["pointOverrides"]["1"]["gradient"]["stops"]]
                       == ["#FF0000", "#0000FF"]),
}


def _chart_xml(tmp_path: Path, props: dict) -> bytes:
    from lxml import etree
    return etree.tostring(_built_chart(tmp_path, **props)._chartSpace)


@pytest.fixture(scope="module")
def built_xml(tmp_path_factory):
    """The chart part XML of a one-chart deck, cached by the chart's JSON."""
    cache: dict[str, bytes] = {}

    def build(props: dict) -> bytes:
        key = json.dumps(props, sort_keys=True)
        if key not in cache:
            cache[key] = _chart_xml(tmp_path_factory.mktemp("xml"), props)
        return cache[key]
    return build


def test_the_table_covers_every_applies_row():
    from sdpm.engine.schema import chart_model
    assert set(_ROWS) == set(chart_model.APPLIES)


@pytest.mark.parametrize("kind", list(_KIND_PROPS))
@pytest.mark.parametrize("path", list(_ROWS))
def test_a_field_works_exactly_where_applies_says(tmp_path, built_xml, path, kind):
    """✓: built and read back, the effective value is the one written. —: the builder
    writes nothing for it (the chart XML is the one built without the field)."""
    from sdpm.engine.schema import chart_model
    write, without, check = _ROWS[path]
    props = _base(kind)
    write(props, kind)
    reference = _base(kind)
    if without is not None:
        without(reference, kind)
    if chart_model.applies(path, kind) and check is not None:
        assert check(_one_chart(tmp_path, **props), kind)
    else:
        assert built_xml(props) == built_xml(reference)
    # Lint reports a field (with a value other than "not written") exactly where it has no effect
    no_effect = "chart-field-no-effect" in _lint_rules(_chart(**props))
    assert no_effect is (not chart_model.applies(path, kind))


@pytest.mark.parametrize("chart_type", ["bar", "line", "area", "pie", "donut", "radar"])
def test_series_data_labels_follow_ooxml_schema_order(tmp_path, chart_type):
    # ECMA-376 CT_DLbls (python-pptx deletes its own copy of the sequence)
    order = ["dLbl", "delete", "numFmt", "spPr", "txPr", "dLblPos", "showLegendKey", "showVal", "showCatName",
             "showSerName", "showPercent", "showBubbleSize", "separator", "showLeaderLines", "leaderLines",
             "extLst"]
    chart = _built_chart(tmp_path, chartType=chart_type, categories=["A", "B"],
                         series=[{"name": "a", "values": [1, 2]}, {"name": "b", "values": [2, 1]}],
                         dataLabels={"content": ["value", "category"], "numberFormat": "0.0"},
                         style={"font": {"color": "#FF0000"}})
    for ser in chart._chartSpace.iter(f"{_C}ser"):
        dlbls = ser.find(f"{_C}dLbls")
        assert dlbls is not None
        positions = [order.index(tag) for tag in _children(dlbls)]
        assert positions == sorted(positions)
        assert dlbls.find(f"{_C}numFmt").get("sourceLinked") == "0"
        shown = {tag: dlbls.find(f"{_C}{tag}").get("val")
                 for tag in ("showVal", "showCatName", "showSerName", "showPercent")}
        assert shown == {"showVal": "1", "showCatName": "1", "showSerName": "0", "showPercent": "0"}


def _edited_chart(tmp_path: Path, edit, **props) -> dict:
    """Build a one-chart deck, change its chart with ``edit(chart)``, read it back."""
    deck = _make_deck(tmp_path, [_chart(**props)])
    out = tmp_path / "out.pptx"
    generate(deck, output_path=out)
    prs = Presentation(str(out))
    [frame] = [s for s in prs.slides[0].shapes if s.has_chart]
    edit(frame.chart)
    prs.save(str(out))
    [ch] = _charts(pptx_to_json(out, tmp_path / "x")["slides"][-1])
    return ch


def _lint_rules(elem: dict) -> list[str]:
    from sdpm.engine.schema.lint import lint
    return [d["rule"] for d in lint([{"elements": [elem]}])]


def _assert_lints_clean(ch: dict) -> None:
    """The chart read back, and the same JSON built without _chartXml, get no chart rule."""
    for elem in (ch, {k: v for k, v in ch.items() if k != "_chartXml"}):
        rules = _lint_rules(elem)
        assert [r for r in rules if r.startswith("chart-") or r == "invalid-color"] == []


def _all_keys(value) -> set:
    if isinstance(value, dict):
        return set(value) | {k for v in value.values() for k in _all_keys(v)}
    if isinstance(value, list):
        return {k for v in value for k in _all_keys(v)}
    return set()


class TestNo1bLookIsRead:
    """Stage 1a's converter reads only the 1a fields; later looks stay in _chartXml."""

    def test_line_with_differing_marker_sizes(self, tmp_path):
        def edit(chart):
            chart._chartSpace.findall(f".//{_C}ser")[1].find(f"{_C}marker/{_C}size").set("val", "12")
        ch = _edited_chart(tmp_path, edit, chartType="line", categories=["A", "B"],
                           series=[{"name": "a", "values": [1, 2]}, {"name": "b", "values": [2, 1]}])
        assert "marker" not in _all_keys(ch)
        _assert_lints_clean(ch)

    def test_bar_with_a_point_label(self, tmp_path):
        def edit(chart):
            chart.plots[0].series[0].points[1].data_label.text_frame.text = "Max"
        ch = _edited_chart(tmp_path, edit, chartType="bar", categories=["A", "B"], dataLabels=True,
                           series=[{"name": "a", "values": [1, 2]}])
        assert ch["dataLabels"] is True
        assert "pointOverrides" not in ch["series"][0]
        assert "dataLabel" not in _all_keys(ch)
        _assert_lints_clean(ch)

    def test_vertical_bar_with_axis_titles(self, tmp_path):
        def edit(chart):
            for axis in (chart.category_axis, chart.value_axis):
                axis.has_title = True
                axis.axis_title.text_frame.text = "Units"
        ch = _edited_chart(tmp_path, edit, chartType="bar", categories=["A", "B"],
                           series=[{"name": "a", "values": [1, 2]}])
        assert "title" not in ch.get("xAxis", {}) and "title" not in ch.get("yAxis", {})
        _assert_lints_clean(ch)

    def test_scatter_with_series_labels(self, tmp_path):
        from pptx.chart.datalabel import DataLabels

        def edit(chart):
            for ser in chart._chartSpace.iter(f"{_C}ser"):
                labels = DataLabels(ser.get_or_add_dLbls())
                labels.show_value = True
                labels.show_category_name = True
        ch = _edited_chart(tmp_path, edit, chartType="scatter",
                           series=[{"name": "a", "points": [[1, 2], [3, 4]]}])
        keys = _all_keys(ch)
        assert not keys & {"marker", "dataLabels", "dataLabel", "pointOverrides"}
        assert "xAxis" not in ch
        _assert_lints_clean(ch)


@pytest.mark.parametrize("horizontal", [False, True])
@pytest.mark.parametrize("stacked", [False, True])
def test_overlap_is_read_on_clustered_bars_only(tmp_path, stacked, horizontal):
    ch = _one_chart(tmp_path, chartType="bar", stacked=stacked, horizontal=horizontal,
                    categories=["A", "B"], series=TWO_SERIES)
    if stacked:
        assert "overlap" not in ch
    else:
        assert ch["overlap"] == -10


@pytest.mark.parametrize("gap_width", [900, -1, "wide", 1.5, True])
def test_invalid_gap_width_builds_the_default(tmp_path, gap_width):
    chart = _built_chart(tmp_path, chartType="bar", categories=["A", "B"], series=TWO_SERIES, gapWidth=gap_width)
    assert chart._chartSpace.find(f".//{_C}barChart/{_C}gapWidth").get("val") == "80"


@pytest.mark.parametrize("overlap", [-200, 101, "a", 2.5])
def test_invalid_overlap_builds_the_default(tmp_path, overlap):
    chart = _built_chart(tmp_path, chartType="bar", categories=["A", "B"], series=TWO_SERIES, overlap=overlap)
    assert chart._chartSpace.find(f".//{_C}barChart/{_C}overlap").get("val") == "-10"


@pytest.mark.parametrize("hole_size", [0, 5, 95, "big", 50.5, True])
def test_invalid_hole_size_keeps_the_template_hole(tmp_path, hole_size):
    chart = _built_chart(tmp_path, chartType="donut", categories=["A", "B"],
                         series=[{"name": "s", "values": [1, 2]}], holeSize=hole_size)
    assert chart._chartSpace.find(f".//{_C}doughnutChart/{_C}holeSize").get("val") == "50"


@pytest.mark.parametrize("props", [
    {"chartType": "bar", "categories": ["A", "B"], "series": TWO_SERIES, "dataLabels": {"numberFormat": "0.0"},
     "yAxis": {"min": 0, "max": 300, "gridlines": False}, "xAxis": {"tickMark": "none"}},
    {"chartType": "line", "categories": ["A", "B"], "series": TWO_SERIES, "marker": {"shape": "none"},
     "lineWidth": 4, "dashStyle": "dash", "dataLabels": True, "smooth": True},
    {"chartType": "radar", "categories": ["A", "B", "C"], "series": TWO_SERIES, "marker": {"size": 5},
     "yAxis": {"min": 0, "max": 300, "majorUnit": 100}},
    {"chartType": "pie", "categories": ["A", "B"], "series": [{"name": "s", "values": [1, 2]}],
     "dataLabels": {"content": ["value", "category"]}, "title": "T"},
    {"chartType": "scatter", "series": [{"name": "s", "points": [[1, 2], [3, 4]]}], "marker": {"size": 10},
     "xAxis": {"min": 0, "gridlines": True}, "yAxis": {"max": 10}},
])
def test_imported_json_is_unedited(tmp_path, props):
    from sdpm.engine.schema.chart import chart_edited, restores_chart_xml
    ch = _one_chart(tmp_path, **props)
    assert not chart_edited(ch)
    assert restores_chart_xml(ch)


@pytest.mark.parametrize("style", [
    {"font": {"color": "red"}}, {"gridlineDash": "dashed"}, {"font": {"size": 0}}, {"titleFont": {"size": 5000}},
    {"gridlineColor": "grey"}, {"gridlineWidth": 0}, {"axisColor": 1}, {"axisWidth": 2000},
    {"legendPosition": "middle"}, {"gridlineDash": ["dash"]}, {"font": "big"},
])
def test_an_invalid_style_key_builds_its_default(tmp_path, style):
    base = {"chartType": "bar", "categories": ["A", "B"], "series": TWO_SERIES, "title": "T", "dataLabels": True}
    assert _chart_xml(tmp_path / "a", {**base, "style": style}) == _chart_xml(tmp_path / "b", base)


class TestMinimalAndRestore:
    _LINE = {"chartType": "line", "categories": ["A", "B"], "series": TWO_SERIES,
             "yAxis": {"min": 0, "max": 300}, "marker": {"shape": "none"}, "lineWidth": 4,
             "dashStyle": "dash", "dataLabels": {"numberFormat": "0.0"}}
    _BAR = {"chartType": "bar", "categories": ["A", "B"], "series": [
        {"name": "s", "values": [1, 2], "pointOverrides": {"0": {"color": "#123456"}, "1": {"gradient": _GRADIENT}}}]}

    @pytest.mark.parametrize("props,keys", [
        (_LINE, ("yAxis", "marker", "lineWidth", "dashStyle", "dataLabels")),
        (_BAR, ()),
    ])
    def test_minimal_round_trip_keeps_the_new_fields(self, tmp_path, props, keys):
        first = _one_chart(tmp_path / "a", **props)
        [clean] = minimize([first])
        assert "_chartXml" not in clean
        again = _one_chart(tmp_path / "b", **{k: v for k, v in clean.items() if k != "type"})
        for key in keys:
            assert again[key] == props[key], key
        assert ([s.get("pointOverrides") for s in again["series"]]
                == [s.get("pointOverrides") for s in first["series"]])
        if props is self._BAR:
            assert first["series"][0]["pointOverrides"]["0"] == {"color": "#123456"}
            assert "gradient" in first["series"][0]["pointOverrides"]["1"]

    def test_a_restored_chart_takes_nothing_from_its_json(self, tmp_path):
        first = _one_chart(tmp_path / "a", **self._LINE)
        props = {k: v for k, v in first.items() if k != "type"}
        # The XML draws 6 pt lines while the (unedited) JSON says 4 pt
        assert 'w="50800"' in props["_chartXml"]
        props["_chartXml"] = props["_chartXml"].replace('w="50800"', 'w="76200"')
        again = _one_chart(tmp_path / "b", **props)
        assert again["lineWidth"] == 6

    def test_second_round_trip_is_unchanged(self, tmp_path):
        first = _one_chart(tmp_path / "a", **self._LINE)
        again = _one_chart(tmp_path / "b", **{k: v for k, v in first.items() if k != "type"})
        content = ("chartType", "categories", "series", "yAxis", "marker", "lineWidth", "dashStyle",
                   "dataLabels", "legend", "_chartFingerprint")
        assert {k: again.get(k) for k in content} == {k: first.get(k) for k in content}


def _txpr_color(el) -> str | None:
    srgb = el.find(f"{_C}txPr/{_A}p/{_A}pPr/{_A}defRPr/{_A}solidFill/{_A}srgbClr")
    return None if srgb is None else srgb.get("val")


def test_style_font_color_reaches_tick_labels_and_legend(tmp_path):
    chart = _built_chart(tmp_path, chartType="bar", categories=["A", "B"], series=TWO_SERIES, title="T",
                         dataLabels=True, style={"font": {"color": "#FF0000"}})
    cs = chart._chartSpace
    assert _txpr_color(cs.find(f".//{_C}catAx")) == "FF0000"
    assert _txpr_color(cs.find(f".//{_C}valAx")) == "FF0000"
    assert _txpr_color(cs.find(f".//{_C}legend")) == "FF0000"
    assert all(_txpr_color(ser.find(f"{_C}dLbls")) == "FF0000" for ser in cs.iter(f"{_C}ser"))
    assert chart.chart_title.text_frame.paragraphs[0].font.color.rgb == RGBColor.from_string("FF0000")


@pytest.mark.parametrize("chart_type", ["line", "radar"])
@pytest.mark.parametrize("dash", ["dash", "dot", "dash_dot", "dash_dot_dot", "long_dash", "long_dash_dot",
                                  "square_dot"])
def test_chart_dash_style_round_trips(tmp_path, chart_type, dash):
    from sdpm.engine.schema.chart_model import DASH_TO_OOXML
    ch = _one_chart(tmp_path, chartType=chart_type, categories=["A", "B", "C"], series=TWO_SERIES, dashStyle=dash)
    assert ch["dashStyle"] == dash
    assert all("dashStyle" not in s for s in ch["series"])
    chart = _built_chart(tmp_path / "b", chartType=chart_type, categories=["A", "B", "C"], series=TWO_SERIES,
                         dashStyle=dash)
    vals = {ser.find(f"{_C}spPr/{_A}ln/{_A}prstDash").get("val") for ser in chart._chartSpace.iter(f"{_C}ser")}
    assert vals == {DASH_TO_OOXML[dash]}


def test_solid_dash_style_writes_no_prst_dash(tmp_path):
    chart = _built_chart(tmp_path, chartType="line", categories=["A", "B"], series=TWO_SERIES, dashStyle="solid")
    assert chart._chartSpace.find(f".//{_C}ser/{_C}spPr/{_A}ln/{_A}prstDash") is None


def test_differing_series_dashes_are_not_read(tmp_path):
    def edit(chart):
        chart._chartSpace.findall(f".//{_C}ser")[1].find(f"{_C}spPr/{_A}ln/{_A}prstDash").set("val", "sysDot")
    ch = _edited_chart(tmp_path, edit, chartType="line", categories=["A", "B"], series=TWO_SERIES, dashStyle="dash")
    assert "dashStyle" not in _all_keys(ch)


@pytest.mark.parametrize("symbol", ["diamond", "auto"])
def test_a_marker_shape_outside_stage_1a_is_not_read(tmp_path, symbol):
    def edit(chart):
        for sym in chart._chartSpace.iter(f"{_C}symbol"):
            sym.set("val", symbol)
    ch = _edited_chart(tmp_path, edit, chartType="line", categories=["A", "B"], series=TWO_SERIES,
                       marker={"size": 10})
    assert ch["marker"] == {"size": 10}
    assert "shape" not in _all_keys(ch.get("marker", {})) and all("marker" not in s for s in ch["series"])


class TestHoistSeriesDefaults:
    def test_values_every_series_shares_move_to_the_chart(self):
        from sdpm.engine.converter.chart import hoist_series_defaults
        look = {"marker": {"shape": "none", "size": 5}, "lineWidth": 4, "dashStyle": "dash",
                "dataLabels": {"numberFormat": "0.0"}}
        elem = {"chartType": "line", "series": [{"name": "a", **look}, {"name": "b", **json.loads(json.dumps(look))}]}
        hoist_series_defaults(elem)
        assert {k: elem[k] for k in look} == look
        assert elem["series"] == [{"name": "a"}, {"name": "b"}]

    def test_one_series_is_hoisted_too(self):
        from sdpm.engine.converter.chart import hoist_series_defaults
        elem = {"chartType": "radar", "series": [{"name": "a", "lineWidth": 3, "dataLabels": True}]}
        hoist_series_defaults(elem)
        assert (elem["lineWidth"], elem["dataLabels"], elem["series"]) == (3, True, [{"name": "a"}])

    def test_values_the_series_do_not_share_are_written_nowhere(self):
        from sdpm.engine.converter.chart import hoist_series_defaults
        elem = {"chartType": "line", "series": [
            {"name": "a", "marker": {"shape": "none", "size": 12}, "lineWidth": 4, "dataLabels": True},
            {"name": "b", "marker": {"shape": "none", "size": 6}, "lineWidth": 3},
        ]}
        hoist_series_defaults(elem)
        assert elem["marker"] == {"shape": "none"}
        assert "lineWidth" not in elem and "dataLabels" not in elem
        assert elem["series"] == [{"name": "a"}, {"name": "b"}]

    @pytest.mark.parametrize("chart_type", ["bar", "area", "pie", "donut", "scatter"])
    def test_border_lines_stay_on_their_series(self, chart_type):
        from sdpm.engine.converter.chart import hoist_series_defaults
        elem = {"chartType": chart_type, "series": [{"name": "a", "lineWidth": 2, "dashStyle": "dash"}]}
        hoist_series_defaults(elem)
        assert "lineWidth" not in elem and "dashStyle" not in elem
        assert elem["series"] == [{"name": "a", "lineWidth": 2, "dashStyle": "dash"}]


_CHECK_DECK = Path(__file__).parent / "fixtures" / "chart-check"


def _check_slide(slug: str) -> dict:
    return json.loads((_CHECK_DECK / "slides" / f"{slug}.json").read_text(encoding="utf-8"))


def _chart_rules(slide: dict) -> list[str]:
    from sdpm.engine.schema.lint import lint
    return [d["rule"] for d in lint([slide]) if d["rule"].startswith("chart-") or d["rule"] == "invalid-color"]


class TestCheckDeck:
    """The PowerPoint check deck (tests/fixtures/chart-check) builds as its slides say."""

    def test_the_a5_slide_is_an_unedited_imported_chart(self):
        # Built and read back with the code before stage 1a, so it still carries pointColors;
        # the 1a builder restores it from _chartXml and lint stays silent on it.
        from sdpm.engine.schema.chart import restores_chart_xml
        slide = _check_slide("1a-a5-area-point-colour")
        elem = slide["elements"][0]
        assert elem["series"][0]["pointColors"] == {"1": "#FF9900", "3": "#2E7D32"}
        assert restores_chart_xml(elem)
        assert not [r for r in _chart_rules(slide) if r.startswith("chart-")]

    @pytest.mark.parametrize("slug", ["1a-style-gridline-dot", "1a-style-font-colour"])
    def test_the_json_slides_lint_clean(self, slug):
        assert _chart_rules(_check_slide(slug)) == []
