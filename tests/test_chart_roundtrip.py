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


def _labels(ch: dict, series: dict):
    from sdpm.engine.schema.chart_model import resolve_data_labels
    return resolve_data_labels(ch, series)


def _tick(axis: str, key: str, value):
    return (_set(**{axis: {"tickLabels": {key: value}}}), None,
            lambda ch, kind: ch[axis]["tickLabels"] == {key: value})


def _label_text(ch: dict) -> dict:
    """The text of series 0's data labels as the JSON resolves it (the keys it writes)."""
    from sdpm.engine.schema.chart_model import resolve_text
    return resolve_text("dataLabels", ch, series=0)


def _label_key(written: dict, without: dict, key: str, value):
    """A data label key: written over labels that are on, read back as series 0's resolved label key."""
    return (_set(dataLabels=written), _set(dataLabels=without or True),
            lambda ch, kind: _labels(ch, ch["series"][0])[key] == value)


def _point_key(key: str, value):
    """A point override key on point 1 of series 0 (a slice also reads back its colour)."""
    return (_series0(pointOverrides={"1": {key: value}}), None,
            lambda ch, kind: ch["series"][0]["pointOverrides"]["1"].get(key) == value)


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
    "xAxis.title": (_set(xAxis={"title": "Across"}), None, lambda ch, k: ch["xAxis"]["title"] == "Across"),
    "yAxis.title": (_set(yAxis={"title": "Up"}), None, lambda ch, k: ch["yAxis"]["title"] == "Up"),
    # (a pie or donut keeps one series, whose labels are then the chart's)
    "series.dataLabels": (_series0(dataLabels={"content": ["series"]}), None,
                          lambda ch, k: [_labels(ch, s) for s in ch["series"]]
                          == [{"content": ["series"]}, None][:len(ch["series"])]),
    "point.dataLabel": (_series0(pointOverrides={"1": {"dataLabel": {"text": "Max"}}}), None,
                        lambda ch, k: ch["series"][0]["pointOverrides"]["1"]["dataLabel"] == {"text": "Max"}),
    # center is a position on every kind that takes one
    "dataLabels.position": (_set(dataLabels={"position": "center"}), _set(dataLabels=True),
                            lambda ch, k: ch["dataLabels"] == {"position": "center"}),
    "series.marker": (_series0(marker={"shape": "diamond"}), None,
                      lambda ch, k: ch["series"][0]["marker"] == {"shape": "diamond"} and "marker" not in ch),
    "point.marker": (_series0(pointOverrides={"1": {"marker": {"shape": "square"}}}), None,
                     lambda ch, k: ch["series"][0]["pointOverrides"]["1"] == {"marker": {"shape": "square"}}),
    "marker.lineWidth": (_set(marker={"lineWidth": 3}), None, lambda ch, k: ch["marker"] == {"lineWidth": 3}),
    "series.lineWidth": (_series0(lineWidth=4), None,
                         lambda ch, k: ch["series"][0]["lineWidth"] == 4 and "lineWidth" not in ch),
    "series.dashStyle": (_series0(dashStyle="dash"), None,
                         lambda ch, k: ch["series"][0]["dashStyle"] == "dash" and "dashStyle" not in ch),
    "series.legend": (_series0(legend=False), None,
                      lambda ch, k: ch["series"][0]["legend"] is False and "legend" not in ch["series"][1]),
    # --- the text, tick labels, label box, centre label, borders and opacity of stage 1b
    "xAxis.titleFont": (_set(xAxis={"title": "X", "titleFont": {"size": 15}}), _set(xAxis={"title": "X"}),
                        lambda ch, k: ch["xAxis"]["titleFont"] == {"size": 15}),
    "yAxis.titleFont": (_set(yAxis={"title": "Y", "titleFont": {"italic": True}}), _set(yAxis={"title": "Y"}),
                        lambda ch, k: ch["yAxis"]["titleFont"] == {"italic": True}),
    "xAxis.tickLabels.font": (_set(xAxis={"tickLabels": {"font": {"color": "#123456"}}}), None,
                              lambda ch, k: ch["xAxis"]["tickLabels"] == {"font": {"color": "#123456"}}),
    "yAxis.tickLabels.font": (_set(yAxis={"tickLabels": {"font": {"size": 13}}}), None,
                              lambda ch, k: ch["yAxis"]["tickLabels"] == {"font": {"size": 13}}),
    "xAxis.tickLabels.numberFormat": _tick("xAxis", "numberFormat", "0.0%"),
    "yAxis.tickLabels.numberFormat": _tick("yAxis", "numberFormat", "#,##0\"k\""),
    "xAxis.tickLabels.rotation": _tick("xAxis", "rotation", -45),
    "xAxis.tickLabels.position": _tick("xAxis", "position", "low"),
    "yAxis.tickLabels.rotation": _tick("yAxis", "rotation", 30),
    "yAxis.tickLabels.position": _tick("yAxis", "position", "none"),
    "dataLabels.font": (_set(dataLabels={"font": {"color": "#123456", "bold": True}}), _set(dataLabels=True),
                        lambda ch, k: _label_text(ch)["color"] == "#123456" and _label_text(ch)["bold"] is True),
    "dataLabels.separator": (_set(dataLabels={"content": ["value", "series"], "separator": " | "}),
                             _set(dataLabels={"content": ["value", "series"]}),
                             lambda ch, k: _labels(ch, ch["series"][0])["separator"] == " | "),
    "dataLabels.fill": _label_key({"fill": "#FFFFFF"}, {}, "fill", "#FFFFFF"),
    "dataLabels.opacity": _label_key({"fill": "#FFFFFF", "opacity": 0.5}, {"fill": "#FFFFFF"}, "opacity", 0.5),
    "dataLabels.line": _label_key({"line": "#123456"}, {}, "line", "#123456"),
    "dataLabels.lineWidth": _label_key({"line": "#123456", "lineWidth": 2}, {"line": "#123456"}, "lineWidth", 2),
    "dataLabels.dashStyle": _label_key({"line": "#123456", "dashStyle": "dash"}, {"line": "#123456"},
                                       "dashStyle", "dash"),
    "dataLabels.leaderLines": _label_key({"leaderLines": False}, {}, "leaderLines", False),
    "centerLabel": (_set(centerLabel=[{"text": "42"}, {"text": "total", "font": {"size": 14}}]), None,
                    lambda ch, k: ch["centerLabel"] == [{"text": "42"}, {"text": "total", "font": {"size": 14}}]),
    # A pie or donut slice's border defaults to the slide background (#000000 on the test deck)
    "series.line": (_series0(line="#123456"), None, lambda ch, k: ch["series"][0]["line"] == "#123456"),
    "series.line.none": (_series0(line="none"), None, lambda ch, k: ch["series"][0]["line"] == "none"),
    "series.opacity": (_series0(opacity=0.5), None, lambda ch, k: ch["series"][0]["opacity"] == 0.5),
    "point.opacity": _point_key("opacity", 0.5),
    "point.line": _point_key("line", "#123456"),
    "point.lineWidth": _point_key("lineWidth", 3),
    "point.dashStyle": _point_key("dashStyle", "dash"),
    "point.explosion": _point_key("explosion", 10),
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
    rules = _lint_rules(_chart(**props))
    if path == "series.line" and kind in ("line", "radar"):
        # A line takes only "none" (its colour is `color`): the value is invalid there
        assert "chart-invalid-value" in rules and "chart-field-no-effect" not in rules
        return
    assert ("chart-field-no-effect" in rules) is (not chart_model.applies(path, kind))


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


class TestThe1bLookIsRead:
    """§17 [1b]: what stage 1a's converter left in _chartXml is read into the model."""

    def test_line_with_differing_marker_sizes(self, tmp_path):
        def edit(chart):
            chart._chartSpace.findall(f".//{_C}ser")[1].find(f"{_C}marker/{_C}size").set("val", "12")
        ch = _edited_chart(tmp_path, edit, chartType="line", categories=["A", "B"],
                           series=[{"name": "a", "values": [1, 2]}, {"name": "b", "values": [2, 1]}])
        assert "marker" not in ch and "marker" not in ch["series"][0]
        assert ch["series"][1]["marker"] == {"size": 12}
        _assert_lints_clean(ch)

    def test_bar_with_a_point_label(self, tmp_path):
        def edit(chart):
            chart.plots[0].series[0].points[1].data_label.text_frame.text = "Max"
        ch = _edited_chart(tmp_path, edit, chartType="bar", categories=["A", "B"], dataLabels=True,
                           series=[{"name": "a", "values": [1, 2]}])
        assert ch["dataLabels"] is True
        assert ch["series"][0]["pointOverrides"] == {"1": {"dataLabel": {"text": "Max"}}}
        _assert_lints_clean(ch)

    def test_vertical_bar_with_axis_titles(self, tmp_path):
        def edit(chart):
            for axis in (chart.category_axis, chart.value_axis):
                axis.has_title = True
                axis.axis_title.text_frame.text = "Units"
        ch = _edited_chart(tmp_path, edit, chartType="bar", categories=["A", "B"],
                           series=[{"name": "a", "values": [1, 2]}])
        assert ch["xAxis"]["title"] == "Units" and ch["yAxis"]["title"] == "Units"
        _assert_lints_clean(ch)

    @pytest.mark.parametrize("show_value, expected", [(True, True), (False, None)])
    def test_scatter_series_labels_without_the_category(self, tmp_path, show_value, expected):
        # showCatName is not read on a scatter chart (LibreOffice draws no X value)
        from pptx.chart.datalabel import DataLabels

        def edit(chart):
            for ser in chart._chartSpace.iter(f"{_C}ser"):
                labels = DataLabels(ser.get_or_add_dLbls())
                labels.show_value = show_value
                labels.show_category_name = True
        ch = _edited_chart(tmp_path, edit, chartType="scatter",
                           series=[{"name": "a", "points": [[1, 2], [3, 4]]}])
        assert ch.get("dataLabels") is expected
        assert "dataLabels" not in ch["series"][0]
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
    {"font": {"bold": "yes", "italic": 1, "family": ""}}, {"titlePosition": "left"}, {"legendFont": {"size": 0}},
    {"chartArea": {"fill": "white", "opacity": 2, "lineWidth": 0}}, {"plotArea": "grey"}, {"titleFont": []},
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
    assert chart.chart_title.text_frame.paragraphs[0].runs[0].font.color.rgb == RGBColor.from_string("FF0000")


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


def test_differing_series_dashes_stay_on_their_series(tmp_path):
    def edit(chart):
        chart._chartSpace.findall(f".//{_C}ser")[1].find(f"{_C}spPr/{_A}ln/{_A}prstDash").set("val", "sysDot")
    ch = _edited_chart(tmp_path, edit, chartType="line", categories=["A", "B"], series=TWO_SERIES, dashStyle="dash")
    assert "dashStyle" not in ch
    assert [s["dashStyle"] for s in ch["series"]] == ["dash", "dot"]


@pytest.mark.parametrize("ooxml, name", [("dot", "dot"), ("sysDashDot", "dash_dot"), ("sysDashDotDot", "dash_dot_dot")])
def test_an_ooxml_dash_the_builder_never_writes_reads_as_the_nearest_name(tmp_path, ooxml, name):
    # python-pptx's dash_style raises on these three values (V21); the converter reads a:prstDash
    def edit(chart):
        for ser in chart._chartSpace.findall(f".//{_C}ser"):
            ser.find(f"{_C}spPr/{_A}ln/{_A}prstDash").set("val", ooxml)
    ch = _edited_chart(tmp_path, edit, chartType="line", categories=["A", "B"], series=TWO_SERIES, dashStyle="dash")
    assert ch["dashStyle"] == name


@pytest.mark.parametrize("shape", ["diamond", "triangle", "square", "x", "plus", "star", "dash", "dot"])
def test_every_marker_shape_round_trips(tmp_path, shape):
    ch = _one_chart(tmp_path, chartType="line", categories=["A", "B"], series=TWO_SERIES, marker={"shape": shape})
    assert ch["marker"] == {"shape": shape}


@pytest.mark.parametrize("symbol", ["auto", "picture"])
def test_a_marker_shape_outside_the_model_is_not_read(tmp_path, symbol):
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

    def test_values_the_series_do_not_share_stay_on_each_series(self):
        from sdpm.engine.converter.chart import hoist_series_defaults
        elem = {"chartType": "line", "series": [
            {"name": "a", "marker": {"shape": "none", "size": 12}, "lineWidth": 4, "dataLabels": True},
            {"name": "b", "marker": {"shape": "none", "size": 6}, "lineWidth": 3},
        ]}
        hoist_series_defaults(elem)
        assert elem["marker"] == {"shape": "none"}
        assert "lineWidth" not in elem and "dataLabels" not in elem
        assert elem["series"] == [{"name": "a", "marker": {"size": 12}, "lineWidth": 4, "dataLabels": True},
                                  {"name": "b", "marker": {"size": 6}, "lineWidth": 3}]

    def test_a_marker_key_one_series_lacks_stays_on_the_others(self):
        from sdpm.engine.converter.chart import hoist_series_defaults
        elem = {"chartType": "scatter", "series": [
            {"name": "a", "marker": {"shape": "diamond", "size": 10}},
            {"name": "b", "marker": {"size": 10}},
        ]}
        hoist_series_defaults(elem)
        assert elem["marker"] == {"size": 10}
        assert elem["series"] == [{"name": "a", "marker": {"shape": "diamond"}}, {"name": "b"}]

    @pytest.mark.parametrize("chart_type", ["bar", "area", "pie", "donut", "scatter"])
    def test_border_lines_stay_on_their_series(self, chart_type):
        from sdpm.engine.converter.chart import hoist_series_defaults
        elem = {"chartType": chart_type, "series": [{"name": "a", "lineWidth": 2, "dashStyle": "dash"}]}
        hoist_series_defaults(elem)
        assert "lineWidth" not in elem and "dashStyle" not in elem
        assert elem["series"] == [{"name": "a", "lineWidth": 2, "dashStyle": "dash"}]


# --- Stage 1b: labels, markers, axis titles, series lines and legend entries ----

_MARKER_KIND_TYPES = ("line", "radar", "scatter")


def _effective(elem: dict, background: str = "#000000", text_hex: str = "#FFFFFF") -> dict:
    """The effective look of every series and point of a chart (§6.1): what a round trip keeps.

    Per series: its resolved data labels and their text, legend entry (when the chart
    has a legend), colour and opacity; on line, radar and scatter its resolved marker
    (and line width, dash and hidden line on line and radar); on bar and area its
    resolved border. Per point
    override: its resolved data label and text, and its resolved marker with its border
    colour and opacity (line, radar, scatter) or its colour, gradient stops, border,
    opacity and explosion (other kinds). A pie or donut slice's border and opacity are
    resolved for every slice (``background`` is the slices' default border colour).
    ``text_hex`` is the deck text colour the label text defaults to.
    """
    from sdpm.engine.schema import chart_model as cm
    kind = cm.chart_kind(elem)

    def text(**where):
        return {**cm.default_text("dataLabels", elem, text_hex, "#000000", "Arial"),
                **cm.resolve_text("dataLabels", elem, **where)}

    def border_keys(*levels):
        return {k: lv[k] for lv in levels for k in ("line", "lineWidth", "dashStyle") if lv.get(k) is not None}

    def opacity(*levels):
        return next((lv["opacity"] for lv in levels if cm.is_opacity(lv.get("opacity"))), 1)

    # A series' legend entry counts only where the chart draws a legend (the builder's rule)
    single_bar = kind in ("bar", "barHorizontal", "barStacked", "barStackedHorizontal") and len(
        elem.get("series", [])) <= 1
    legend_shown = elem.get("legend", not single_bar) is not False
    out = []
    for i, s in enumerate(elem.get("series", [])):
        labels = cm.resolve_data_labels(elem, s)
        entry = {"name": s.get("name"), "labels": labels, "text": text(series=i) if labels else None,
                 "legend": s.get("legend", True) if cm.applies("series.legend", kind) and legend_shown else None,
                 "color": s.get("color") if cm.applies("series.color", kind) else None,
                 "opacity": opacity(s)}
        if kind in _MARKER_KIND_TYPES:
            entry["marker"] = cm.resolve_marker(elem, s)
        if kind in ("line", "radar"):
            entry["line"] = (cm.resolve_series_value("lineWidth", elem, s, kind),
                             cm.resolve_series_value("dashStyle", elem, s, kind), s.get("line") == "none")
        if kind in ("bar", "barHorizontal", "barStacked", "barStackedHorizontal", "area"):
            entry["border"] = cm.resolve_border(border_keys(s), s.get("color"))
        overrides = s.get("pointOverrides") or {}
        keys = sorted(overrides)
        if kind in ("pie", "donut"):
            keys = sorted(set(keys) | {str(j) for j in range(len(s.get("values", [])))}, key=int)
        points = {}
        for key in keys:
            override = overrides.get(key, {})
            point_labels = cm.resolve_data_labels(elem, s, override)
            point = {"labels": point_labels,
                     "text": text(series=i, point=int(key)) if point_labels else None}
            if kind in _MARKER_KIND_TYPES:
                if "color" in override or "marker" in override or "opacity" in override:
                    point["marker"] = cm.resolve_marker(elem, s, override)
                    point["border"] = override.get("color", s.get("color"))
                    point["opacity"] = opacity(override, s)
            else:
                point["color"] = override.get("color")
                gradient = override.get("gradient")
                point["gradient"] = [st["color"] for st in gradient["stops"]] if gradient else None
                if kind in ("pie", "donut"):
                    point["border"] = cm.resolve_border(border_keys(s, override), background)
                    point["opacity"] = opacity(override, s)
                    point["explosion"] = override.get("explosion", 0)
                elif kind != "area" and overrides.get(key):
                    point["border"] = cm.resolve_border(border_keys(s, override), s.get("color"))
                    point["opacity"] = opacity(override, s)
            if point != {"labels": entry["labels"], "text": entry["text"]}:
                points[key] = point
        entry["points"] = points
        out.append(entry)
    return {"kind": kind, "series": out}


def _rebuilt(tmp_path: Path, ch: dict) -> dict:
    """``ch`` built again from its JSON (without ``_chartXml``) and read back."""
    props = {k: v for k, v in ch.items() if k != "type" and not k.startswith("_")}
    return _one_chart(tmp_path, **props)


_VISITORS_VS_TICKET = {
    "chartType": "scatter", "x": 192, "y": 216, "width": 1536, "height": 700,
    "legend": True,
    "marker": {"size": 10},
    "xAxis": {"title": "Visitors per day", "min": 0, "max": 350, "majorUnit": 50},
    "yAxis": {"title": "Ticket price (k JPY)", "min": 0, "max": 8, "majorUnit": 2},
    "series": [
        {"name": "Urban", "color": "#FF9900", "marker": {"shape": "circle"},
         "points": [[120, 3.2], [150, 3.8], [90, 2.9], [300, 6.5], [130, 3.5]],
         "pointOverrides": {"3": {"dataLabel": {"text": "Shibuya", "position": "right"}}}},
        {"name": "Suburban", "color": "#41B3FF", "marker": {"shape": "diamond"},
         "points": [[60, 2.1], [75, 2.4], [80, 2.2], [70, 2.6]]},
        {"name": "Rural", "color": "#2E7D32", "marker": {"shape": "triangle"},
         "points": [[20, 1.1], [30, 1.4], [25, 4.8], [35, 1.2]],
         "pointOverrides": {"2": {"dataLabel": {"text": "Karuizawa", "position": "right"}}}},
        {"name": "Urban mean", "color": "#FF9900", "legend": False,
         "marker": {"shape": "circle", "size": 22, "fill": "none"},
         "dataLabels": {"content": ["series"], "position": "above"}, "points": [[158, 3.98]]},
        {"name": "Suburban mean", "color": "#41B3FF", "legend": False,
         "marker": {"shape": "circle", "size": 22, "fill": "none"},
         "dataLabels": {"content": ["series"], "position": "above"}, "points": [[71.25, 2.33]]},
        {"name": "Rural mean", "color": "#2E7D32", "legend": False,
         "marker": {"shape": "circle", "size": 22, "fill": "none"},
         "dataLabels": {"content": ["series"], "position": "above"}, "points": [[27.5, 2.13]]},
    ],
}


class TestVisitorsVsTicket:
    """§13.1: the dev slide drawn natively in stage 1."""

    def _props(self):
        return json.loads(json.dumps(_VISITORS_VS_TICKET))

    def test_the_xml_holds_every_item(self, tmp_path):
        cs = _built_chart(tmp_path, **self._props())._chartSpace
        sers = cs.findall(f".//{_C}ser")
        assert [ser.find(f"{_C}marker/{_C}symbol").get("val") for ser in sers] == [
            "circle", "diamond", "triangle", "circle", "circle", "circle"]
        for ser in sers[3:]:
            marker = ser.find(f"{_C}marker")
            assert marker.find(f"{_C}size").get("val") == "22"
            assert marker.find(f"{_C}spPr/{_A}noFill") is not None
            dlbls = ser.find(f"{_C}dLbls")
            assert dlbls.find(f"{_C}showSerName").get("val") == "1"
            assert dlbls.find(f"{_C}showVal").get("val") == "0"
            assert dlbls.find(f"{_C}dLblPos").get("val") == "t"
        for ser, index, text in ((sers[0], "3", "Shibuya"), (sers[2], "2", "Karuizawa")):
            [dlbl] = ser.findall(f"{_C}dLbls/{_C}dLbl")
            assert dlbl.find(f"{_C}idx").get("val") == index
            assert "".join(t.text for t in dlbl.iter(f"{_A}t")) == text
            assert dlbl.find(f"{_C}dLblPos").get("val") == "r"
        entries = cs.findall(f".//{_C}legend/{_C}legendEntry")
        assert [(e.find(f"{_C}idx").get("val"), e.find(f"{_C}delete").get("val")) for e in entries] == [
            ("3", "1"), ("4", "1"), ("5", "1")]
        titles = {}
        for ax in cs.findall(f".//{_C}valAx"):
            title = ax.find(f"{_C}title")
            titles[ax.find(f"{_C}axPos").get("val")] = (
                "".join(t.text for t in title.iter(f"{_A}t")), dict(title.find(f"{_C}tx/{_C}rich/{_A}bodyPr").attrib))
        assert titles["b"] == ("Visitors per day", {})
        assert titles["l"] == ("Ticket price (k JPY)", {"rot": "-5400000", "vert": "horz"})

    def test_the_effective_values_survive_two_round_trips(self, tmp_path):
        props = self._props()
        first = _one_chart(tmp_path / "a", **props)
        assert _effective(first) == _effective(props)
        means = first["series"][3:]
        assert [s["color"] for s in means] == ["#FF9900", "#41B3FF", "#2E7D32"]
        assert all(s["marker"]["fill"] == "none" and s["legend"] is False for s in means)
        for name in ("xAxis", "yAxis"):
            assert first[name] == props[name]
        second = _rebuilt(tmp_path / "b", first)
        assert _effective(second) == _effective(props)
        content = ("chartType", "categories", "series", "xAxis", "yAxis", "marker", "dataLabels", "legend")
        assert {k: second.get(k) for k in content} == {k: first.get(k) for k in content}

    def test_it_lints_clean(self, tmp_path):
        assert _lint_rules(_chart(**self._props())) == []
        _assert_lints_clean(_one_chart(tmp_path, **self._props()))


# CT_DLbl, CT_Legend, CT_DPt and the axis types (ECMA-376), as far as the builder writes them.
_DLBL_ORDER = ["idx", "delete", "layout", "tx", "numFmt", "spPr", "txPr", "dLblPos", "showLegendKey", "showVal",
               "showCatName", "showSerName", "showPercent", "showBubbleSize", "separator", "extLst"]
_LEGEND_ORDER = ["legendPos", "legendEntry", "layout", "overlay", "spPr", "txPr", "extLst"]
_DPT_ORDER = ["idx", "invertIfNegative", "marker", "bubble3D", "explosion", "spPr", "pictureOptions", "extLst"]
_AXIS_ORDER = ["axId", "scaling", "delete", "axPos", "majorGridlines", "minorGridlines", "title", "numFmt",
               "majorTickMark", "minorTickMark", "tickLblPos", "spPr", "txPr", "crossAx", "crosses", "crossesAt",
               "auto", "lblAlgn", "lblOffset", "tickLblSkip", "tickMarkSkip", "noMultiLvlLbl", "crossBetween",
               "majorUnit", "minorUnit", "dispUnits", "extLst"]


def _in_order(element, order) -> bool:
    positions = [order.index(tag) for tag in _children(element)]
    return positions == sorted(positions)


@pytest.mark.parametrize("chart_type", ["bar", "line", "scatter"])
def test_the_1b_elements_follow_ooxml_schema_order(tmp_path, chart_type):
    values = ({"points": [[1, 2], [3, 4], [5, 6]]} if chart_type == "scatter" else {"values": [1, 2, 3]})
    position = "center"
    series = [
        {"name": "a", **values, "dataLabels": {"numberFormat": "0.0", "position": position}, "pointOverrides": {
            "2": {"dataLabel": {"content": ["series"], "numberFormat": "0.00"}, "color": "#FF0000"},
            "1": {"dataLabel": False},
            "0": {"dataLabel": {"text": "Max"}, "marker": {"shape": "diamond"}}}},
        {"name": "b", **values, "legend": False},
        {"name": "c", **values},
    ]
    props = {"chartType": chart_type, "series": series, "xAxis": {"title": "X"}, "yAxis": {"title": "Y"}}
    if chart_type != "scatter":
        props["categories"] = ["A", "B", "C"]
    cs = _built_chart(tmp_path, **props)._chartSpace
    ser = cs.find(f".//{_C}ser")
    dlbls = ser.findall(f"{_C}dLbls/{_C}dLbl")
    assert [d.find(f"{_C}idx").get("val") for d in dlbls] == ["0", "1", "2"]
    assert all(_in_order(d, _DLBL_ORDER) for d in dlbls)
    assert _children(dlbls[1]) == ["idx", "delete"]
    ser_tags = _children(ser)
    assert ser_tags.index("dLbls") > max(i for i, t in enumerate(ser_tags) if t in ("dPt", "spPr", "marker", "tx"))
    for dpt in ser.findall(f"{_C}dPt"):
        assert _in_order(dpt, _DPT_ORDER)
    legend = cs.find(f".//{_C}legend")
    assert _in_order(legend, _LEGEND_ORDER)
    assert len(legend.findall(f"{_C}legendEntry")) == 1
    for ax in [*cs.findall(f".//{_C}catAx"), *cs.findall(f".//{_C}valAx")]:
        assert ax.find(f"{_C}title") is not None
        assert _in_order(ax, _AXIS_ORDER)


def _dlbl(ser, index: int):
    return next(d for d in ser.findall(f"{_C}dLbls/{_C}dLbl") if d.find(f"{_C}idx").get("val") == str(index))


class TestPointLabels:
    def test_a_point_label_carries_the_series_label_font(self, tmp_path):
        cs = _built_chart(tmp_path, chartType="bar", categories=["A", "B", "C"],
                          style={"font": {"size": 12, "color": "#FF0000"}},
                          series=[{"name": "s", "values": [1, 2, 3], "dataLabels": True, "pointOverrides": {
                              "0": {"dataLabel": {"text": "Max"}}, "1": {"dataLabel": {"position": "insideEnd"}},
                              "2": {"dataLabel": False}}}])._chartSpace
        ser = cs.find(f".//{_C}ser")
        series_rpr = ser.find(f"{_C}dLbls/{_C}txPr/{_A}p/{_A}pPr/{_A}defRPr")
        point_rpr = _dlbl(ser, 1).find(f"{_C}txPr/{_A}p/{_A}pPr/{_A}defRPr")
        for rpr in (series_rpr, point_rpr):
            assert rpr.get("sz") == "1200"
            assert rpr.find(f"{_A}solidFill/{_A}srgbClr").get("val") == "FF0000"
        [run_rpr] = _dlbl(ser, 0).findall(f"{_C}tx/{_C}rich/{_A}p/{_A}r/{_A}rPr")
        assert run_rpr.get("sz") == "1200"
        assert run_rpr.find(f"{_A}solidFill/{_A}srgbClr").get("val") == "FF0000"
        assert _dlbl(ser, 2).find(f"{_C}txPr") is None

    def test_point_label_content_and_number_format(self, tmp_path):
        # V19: content, number format and position-only overrides against a series label
        props = {"chartType": "bar", "categories": ["c0", "c1", "c2", "c3", "c4"], "series": [
            {"name": "S1", "values": [1234.5, 2345.6, 3456.7, 4567.8, 5678.9],
             "dataLabels": {"numberFormat": "#,##0.0", "position": "outsideEnd"},
             "pointOverrides": {"1": {"dataLabel": {"content": ["category"]}},
                                "2": {"dataLabel": {"numberFormat": '0.00,"k"'}},
                                "4": {"dataLabel": {"position": "insideEnd"}}}}]}
        ser = _built_chart(tmp_path / "a", **props)._chartSpace.find(f".//{_C}ser")
        assert [d.find(f"{_C}idx").get("val") for d in ser.findall(f"{_C}dLbls/{_C}dLbl")] == ["1", "2", "4"]
        expected = {1: ("0", "1", "#,##0.0", "outEnd"), 2: ("1", "0", '0.00,"k"', "outEnd"),
                    4: ("1", "0", "#,##0.0", "inEnd")}
        for index, (show_val, show_cat, number_format, position) in expected.items():
            dlbl = _dlbl(ser, index)
            assert (dlbl.find(f"{_C}showVal").get("val"), dlbl.find(f"{_C}showCatName").get("val")) == (
                show_val, show_cat)
            num_fmt = dlbl.find(f"{_C}numFmt")
            assert (num_fmt.get("formatCode"), num_fmt.get("sourceLinked")) == (number_format, "0")
            assert _children(dlbl).index("numFmt") < _children(dlbl).index("spPr")
            assert dlbl.find(f"{_C}dLblPos").get("val") == position
            assert _in_order(dlbl, _DLBL_ORDER)
        ch = _one_chart(tmp_path / "b", **props)
        assert ch["series"][0]["pointOverrides"] == props["series"][0]["pointOverrides"]

    @pytest.mark.parametrize("label", [True, {"position": "insideEnd"}, {"content": ["category"]}, {"text": "Max"},
                                       {"text": "Two\nlines"}])
    def test_a_label_on_one_point_of_a_series_without_labels(self, tmp_path, label):
        # V24: the point label comes back as written (true stays true)
        ch = _one_chart(tmp_path, chartType="bar", categories=["A", "B", "C"],
                        series=[{"name": "s", "values": [1, 2, 3], "pointOverrides": {"1": {"dataLabel": label}}}])
        assert "dataLabels" not in ch and "dataLabels" not in ch["series"][0]
        assert ch["series"][0]["pointOverrides"] == {"1": {"dataLabel": label}}

    def test_a_point_without_its_series_label(self, tmp_path):
        ch = _one_chart(tmp_path, chartType="bar", categories=["A", "B", "C"], dataLabels=True,
                        series=[{"name": "s", "values": [1, 2, 3], "pointOverrides": {"1": {"dataLabel": False}}}])
        assert ch["dataLabels"] is True
        assert ch["series"][0]["pointOverrides"] == {"1": {"dataLabel": False}}

    def test_a_foreign_point_label_with_every_show_off_is_hidden(self, tmp_path):
        # Other software hides a point label by turning every show* off, without c:delete
        def edit(chart):
            dlbl = chart.plots[0].series[0]._element.get_or_add_dLbls().get_or_add_dLbl_for_point(0)
            dlbl.find(f"{_C}showVal").set("val", "0")
        ch = _edited_chart(tmp_path, edit, chartType="bar", categories=["A", "B"], dataLabels=True,
                           series=[{"name": "s", "values": [1, 2]}])
        assert ch["series"][0]["pointOverrides"] == {"0": {"dataLabel": False}}

    @pytest.mark.parametrize("chart_type, position", [("bar", "insideEnd"), ("scatter", "right")])
    def test_hide_one_point(self, tmp_path, chart_type, position):
        # V25: the hidden point keeps c:idx and c:delete only, in index order whatever order the JSON uses
        values = ({"points": [[1, 2], [3, 4], [5, 6]]} if chart_type == "scatter" else {"values": [1, 2, 3]})
        overrides = {"2": {"dataLabel": {"position": position}}, "1": {"dataLabel": False},
                     "0": {"dataLabel": {"position": position}}}
        props = {"chartType": chart_type, "series": [{"name": "s", **values, "dataLabels": True,
                                                      "pointOverrides": overrides}]}
        if chart_type != "scatter":
            props["categories"] = ["A", "B", "C"]
        ser = _built_chart(tmp_path / "a", **props)._chartSpace.find(f".//{_C}ser")
        assert [d.find(f"{_C}idx").get("val") for d in ser.findall(f"{_C}dLbls/{_C}dLbl")] == ["0", "1", "2"]
        assert _children(_dlbl(ser, 1)) == ["idx", "delete"]
        assert _dlbl(ser, 1).find(f"{_C}delete").get("val") == "1"
        ch = _one_chart(tmp_path / "b", **props)
        assert ch["series"][0]["pointOverrides"] == {k: overrides[k] for k in ("0", "1", "2")}

    @pytest.mark.parametrize("order", [(0, 1, 2), (2, 1, 0), (1, 2, 0)])
    def test_hide_one_point_in_any_processing_order(self, tmp_path, order):
        from sdpm.engine.builder.elements.chart_series import _write_point_label
        chart = _built_chart(tmp_path, chartType="bar", categories=["A", "B", "C"], dataLabels=True,
                             series=[{"name": "s", "values": [1, 2, 3]}])
        series = chart.plots[0].series[0]
        shown = {"content": ["value"]}
        for k in order:
            label = None if k == 1 else {"content": ["value"], "position": "insideEnd"}
            _write_point_label(series, k, label, shown, ({"size": 10}, None), ({"size": 10}, None))
        ser = series._element
        assert [d.find(f"{_C}idx").get("val") for d in ser.findall(f"{_C}dLbls/{_C}dLbl")] == ["0", "1", "2"]
        assert _children(_dlbl(ser, 1)) == ["idx", "delete"]

    def test_a_scatter_point_label_follows_the_plotted_point(self, tmp_path):
        # The point that is not plotted is not counted (plotted_index)
        ch = _one_chart(tmp_path, chartType="scatter", series=[
            {"name": "s", "points": [[1, 2], ["x", 3], [5, 6]], "pointOverrides": {"2": {"dataLabel": {"text": "Last"}}}}])
        assert ch["series"][0]["points"] == [[1, 2], [5, 6]]
        assert ch["series"][0]["pointOverrides"] == {"1": {"dataLabel": {"text": "Last"}}}


class TestMarkers:
    def test_a_point_on_a_series_without_markers_draws_nothing(self, tmp_path):
        ser = _built_chart(tmp_path, chartType="line", categories=["A", "B"], series=[
            {"name": "s", "values": [1, 2], "marker": {"shape": "none"},
             "pointOverrides": {"0": {"color": "#FF0000"}}}])._chartSpace.find(f".//{_C}ser")
        assert ser.find(f"{_C}dPt") is None

    def test_a_point_hides_its_marker(self, tmp_path):
        props = {"chartType": "line", "categories": ["A", "B"], "series": [
            {"name": "s", "values": [1, 2], "pointOverrides": {"0": {"marker": {"shape": "none"}}}}]}
        ser = _built_chart(tmp_path / "a", **props)._chartSpace.find(f".//{_C}ser")
        [dpt] = ser.findall(f"{_C}dPt")
        assert _children(dpt.find(f"{_C}marker")) == ["symbol"]
        assert dpt.find(f"{_C}marker/{_C}symbol").get("val") == "none"
        ch = _one_chart(tmp_path / "b", **props)
        assert ch["series"][0]["pointOverrides"] == {"0": {"marker": {"shape": "none"}}}

    def test_a_point_marker_is_written_whole(self, tmp_path):
        ser = _built_chart(tmp_path, chartType="radar", categories=["A", "B", "C"], marker={"size": 10},
                           series=[{"name": "s", "values": [1, 2, 3], "color": "#2E7D32",
                                    "marker": {"shape": "diamond", "lineWidth": 2},
                                    "pointOverrides": {"1": {"color": "#FF0000"}}}])._chartSpace.find(f".//{_C}ser")
        [dpt] = ser.findall(f"{_C}dPt")
        assert _children(dpt) == ["idx", "marker"]
        marker = dpt.find(f"{_C}marker")
        assert marker.find(f"{_C}symbol").get("val") == "diamond"
        assert marker.find(f"{_C}size").get("val") == "10"
        ln = marker.find(f"{_C}spPr/{_A}ln")
        assert ln.get("w") == "25400" and ln.find(f"{_A}solidFill/{_A}srgbClr").get("val") == "FF0000"
        assert marker.find(f"{_C}spPr/{_A}solidFill/{_A}srgbClr").get("val") == "FF0000"

    # V20: the marker colour rule and its inverse
    def test_a_hollow_scatter_series_keeps_its_colour(self, tmp_path):
        ch = _one_chart(tmp_path, chartType="scatter", series=[
            {"name": "s", "color": "#FF9900", "marker": {"fill": "none"}, "points": [[1, 2], [3, 4]]}])
        assert ch["series"][0]["color"] == "#FF9900"
        assert ch["marker"] == {"fill": "none"}

    def test_a_point_fill_alone_is_not_a_colour(self, tmp_path):
        ch = _one_chart(tmp_path, chartType="scatter", series=[
            {"name": "s", "color": "#41B3FF", "points": [[1, 2], [3, 4]],
             "pointOverrides": {"1": {"marker": {"fill": "#00FF00"}}}}])
        assert ch["series"][0]["pointOverrides"] == {"1": {"marker": {"fill": "#00FF00"}}}

    def test_a_point_colour_keeps_the_inherited_hollow_fill(self, tmp_path):
        ch = _one_chart(tmp_path, chartType="scatter", series=[
            {"name": "s", "color": "#FF9900", "marker": {"fill": "none"}, "points": [[1, 2], [3, 4]],
             "pointOverrides": {"1": {"color": "#FF0000"}}}])
        assert ch["series"][0]["pointOverrides"] == {"1": {"color": "#FF0000"}}

    def test_a_line_point_colour_alone(self, tmp_path):
        ch = _one_chart(tmp_path, chartType="line", categories=["A", "B", "C"], series=[
            {"name": "s", "color": "#2E7D32", "values": [1, 2, 3], "pointOverrides": {"2": {"color": "#FF0000"}}}])
        assert ch["series"][0]["pointOverrides"] == {"2": {"color": "#FF0000"}}
        assert "marker" not in ch and "marker" not in ch["series"][0]

    def test_a_white_filled_marker_and_its_border(self, tmp_path):
        props = {"chartType": "line", "categories": ["A", "B"], "lineWidth": 2,
                 "marker": {"fill": "#FFFFFF", "lineWidth": 2.5, "size": 9},
                 "series": [{"name": "a", "values": [1, 2], "color": "#FF9900"},
                            {"name": "b", "values": [2, 1], "color": "#41B3FF", "lineWidth": 3}]}
        ch = _one_chart(tmp_path, **props)
        assert ch["marker"] == props["marker"]
        assert [s.get("lineWidth") for s in ch["series"]] == [2, 3]
        assert _effective(ch) == _effective(props)


class TestAxisTitles:
    @pytest.mark.parametrize("title, body", [
        ("Sales (USD)", {"rot": "-5400000", "vert": "horz"}),
        ("売上（億円）", {"vert": "eaVert"}),
    ])
    def test_the_vertical_axis_title_runs_up(self, tmp_path, title, body):
        cs = _built_chart(tmp_path, chartType="bar", categories=["A", "B"], series=TWO_SERIES,
                          xAxis={"title": "Region"}, yAxis={"title": title})._chartSpace
        y_body = cs.find(f".//{_C}valAx/{_C}title/{_C}tx/{_C}rich/{_A}bodyPr")
        assert dict(y_body.attrib) == body
        assert dict(cs.find(f".//{_C}catAx/{_C}title/{_C}tx/{_C}rich/{_A}bodyPr").attrib) == {}

    def test_a_multi_line_title_has_one_paragraph_a_line_with_the_font_on_every_run(self, tmp_path):
        props = {"chartType": "bar", "categories": ["A", "B"], "series": TWO_SERIES,
                 "style": {"font": {"color": "#FF0000"}}, "yAxis": {"title": "Revenue\n(USD)"}}
        cs = _built_chart(tmp_path / "a", **props)._chartSpace
        paragraphs = cs.findall(f".//{_C}valAx/{_C}title/{_C}tx/{_C}rich/{_A}p")
        assert ["".join(t.text for t in p.iter(f"{_A}t")) for p in paragraphs] == ["Revenue", "(USD)"]
        rprs = [r.find(f"{_A}rPr") for p in paragraphs for r in p.findall(f"{_A}r")]
        assert [r.find(f"{_A}solidFill/{_A}srgbClr").get("val") for r in rprs] == ["FF0000", "FF0000"]
        assert _one_chart(tmp_path / "b", **props)["yAxis"] == {"title": "Revenue\n(USD)"}

    def test_a_radar_chart_writes_no_axis_title(self, tmp_path):
        props = {"chartType": "radar", "categories": ["A", "B", "C"], "series": TWO_SERIES}
        assert (_chart_xml(tmp_path / "a", {**props, "yAxis": {"title": "Score"}})
                == _chart_xml(tmp_path / "b", props))


def test_a_minimal_round_trip_keeps_the_1b_fields(tmp_path):
    props = {"chartType": "line", "categories": ["A", "B", "C"], "xAxis": {"title": "Month"},
             "series": [{"name": "a", "values": [1, 2, 3], "color": "#FF9900", "marker": {"shape": "diamond"},
                         "lineWidth": 4, "dashStyle": "dash", "dataLabels": {"position": "above"},
                         "pointOverrides": {"2": {"dataLabel": {"text": "Max"}, "color": "#FF0000"}}},
                        {"name": "b", "values": [3, 2, 1], "color": "#41B3FF", "legend": False}]}
    first = _one_chart(tmp_path / "a", **props)
    [clean] = minimize([first])
    assert "_chartXml" not in clean
    again = _one_chart(tmp_path / "b", **{k: v for k, v in clean.items() if k != "type"})
    assert again["xAxis"] == {"title": "Month"}
    assert _effective(again) == _effective(props)


def test_a_restored_chart_takes_no_1b_field_from_its_json(tmp_path):
    first = _one_chart(tmp_path / "a", chartType="scatter", yAxis={"title": "Y"},
                       series=[{"name": "s", "points": [[1, 2], [3, 4]], "marker": {"shape": "diamond"},
                                "pointOverrides": {"1": {"dataLabel": {"text": "Max"}}}}])
    props = {k: v for k, v in first.items() if k != "type"}
    # The XML draws a triangle and another label while the (unedited) JSON says diamond and "Max"
    props["_chartXml"] = (props["_chartXml"].replace('<c:symbol val="diamond"/>', '<c:symbol val="triangle"/>')
                          .replace("<a:t>Max</a:t>", "<a:t>Top</a:t>"))
    again = _one_chart(tmp_path / "b", **props)
    assert again["marker"] == {"shape": "triangle"}
    assert again["series"][0]["pointOverrides"] == {"1": {"dataLabel": {"text": "Top"}}}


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

    def test_every_outline_slug_has_a_slide_and_every_slide_a_slug(self):
        from sdpm.api import parse_outline_slugs
        slugs = parse_outline_slugs(_CHECK_DECK / "specs" / "outline.md")
        assert len(slugs) == len(set(slugs))
        assert set(slugs) == {p.stem for p in (_CHECK_DECK / "slides").glob("*.json")}

    @pytest.mark.parametrize("slug", sorted(p.stem for p in (_CHECK_DECK / "slides").glob("1b-*.json")))
    def test_the_1b_slides_lint_clean(self, slug):
        slide = _check_slide(slug)
        assert slide["layout"] == "Title Only" and list(slide["placeholders"]) == ["0"]
        assert [e["type"] for e in slide["elements"]] == ["chart"]
        assert _chart_rules(slide) == []


# --- Stage 1b: text, frame, borders and opacity, tick labels, centre label ---------

_CDR = "{http://schemas.openxmlformats.org/drawingml/2006/chartDrawing}"

# §13.5 eval 4: the composition donut
_EVAL_04 = {
    "chartType": "donut", "x": 560, "y": 216, "width": 800, "height": 700, "legend": False, "holeSize": 60,
    "categories": ["Compute", "Storage", "Network", "Other"],
    "centerLabel": [{"text": "¥12.4B", "font": {"size": 40, "bold": True, "color": "#232F3E"}},
                    {"text": "年間コスト", "font": {"size": 16, "color": "#6B7280"}}],
    "series": [{"name": "Cost", "values": [52, 27, 15, 6], "line": "#FFFFFF", "lineWidth": 2,
                "dataLabels": {"content": ["category", "percent"], "separator": "\n",
                               "font": {"size": 14, "color": "#232F3E"}},
                "pointOverrides": {"0": {"color": "#FF9900", "explosion": 8, "dataLabel": {"font": {"bold": True}}},
                                   "1": {"color": "#9CA3AF"}, "2": {"color": "#B8BEC6"}, "3": {"color": "#D1D5DB"}}}],
}

# A bar with every text place a bar has: title, axis titles, tick labels, legend, data labels
_TEXT_BAR = {"chartType": "bar", "title": "Sales", "categories": ["A", "B", "C"],
             "xAxis": {"title": "Region"}, "yAxis": {"title": "Units"}, "dataLabels": True,
             "series": [{"name": "a", "values": [1, 2, 3], "color": "#FF9900"},
                        {"name": "b", "values": [3, 2, 1], "color": "#41B3FF"}]}


def _deck_with(tmp_path: Path, elements: list[dict], *, template="blank-light", text="#000000",
               fonts=None, background=None, slide_background=None) -> Path:
    """A one-slide deck directory with the given template, text colour, fonts and backgrounds."""
    deck = tmp_path / "deck"
    (deck / "slides").mkdir(parents=True)
    (deck / "specs").mkdir()
    settings = {"template": f"{template}.pptx", "fonts": fonts or {"fullwidth": "Meiryo", "halfwidth": "Arial"},
                "defaultTextColor": text}
    if background:
        settings["defaultBackground"] = background
    (deck / "deck.json").write_text(json.dumps(settings))
    (deck / "specs" / "outline.md").write_text("- [s1] test slide\n")
    slide: dict = {"layout": "Blank", "elements": elements}
    if slide_background:
        slide["background"] = slide_background
    (deck / "slides" / "s1.json").write_text(json.dumps(slide, ensure_ascii=False))
    return deck


def _trip(tmp_path: Path, props: dict, **deck):
    """Build ``props`` on a deck made by ``_deck_with``; return the read-back chart and the built chart."""
    out = tmp_path / "out.pptx"
    generate(_deck_with(tmp_path, [_chart(**props)], **deck), output_path=out)
    [frame] = [s for s in Presentation(str(out)).slides[0].shapes if s.has_chart]
    [ch] = _charts(pptx_to_json(out, tmp_path / "x")["slides"][0])
    return ch, frame.chart


def _json(ch: dict) -> dict:
    """A read-back chart's JSON without the element keys and the ``_`` keys (to build it again)."""
    return {k: v for k, v in ch.items() if k != "type" and not k.startswith("_")}


def _text_keys(ch: dict) -> dict:
    """Every text object of a read-back chart, by place."""
    style = ch.get("style", {})
    found = {f"style.{k}": style[k] for k in ("font", "titleFont", "legendFont") if k in style}
    for name in ("xAxis", "yAxis"):
        axis = ch.get(name, {})
        if "titleFont" in axis:
            found[f"{name}.titleFont"] = axis["titleFont"]
        if "font" in axis.get("tickLabels", {}):
            found[f"{name}.tickLabels.font"] = axis["tickLabels"]["font"]
    for level in [ch, *ch["series"]]:
        labels = level.get("dataLabels")
        if isinstance(labels, dict) and "font" in labels:
            found.setdefault("dataLabels.font", []).append(labels["font"])
    for row in ch.get("centerLabel", []):
        if "font" in row:
            found.setdefault("centerLabel.font", []).append(row["font"])
    return found


def _rprs(chart) -> dict:
    """The a:rPr / a:defRPr of each text place of a built chart."""
    cs = chart._chartSpace
    places = {
        "title": cs.findall(f"{_C}chart/{_C}title/{_C}tx/{_C}rich/{_A}p/{_A}r/{_A}rPr"),
        "axisTitle": cs.findall(f".//{_C}catAx/{_C}title//{_A}rPr") + cs.findall(f".//{_C}valAx/{_C}title//{_A}rPr"),
        "tickLabels": [ax.find(f"{_C}txPr/{_A}p/{_A}pPr/{_A}defRPr") for ax in cs.iter(f"{_C}catAx", f"{_C}valAx")],
        "legend": cs.findall(f".//{_C}legend/{_C}txPr/{_A}p/{_A}pPr/{_A}defRPr"),
        "dataLabels": cs.findall(f".//{_C}ser/{_C}dLbls/{_C}txPr/{_A}p/{_A}pPr/{_A}defRPr")
        + cs.findall(f".//{_C}ser/{_C}dLbls/{_C}dLbl/{_C}txPr/{_A}p/{_A}pPr/{_A}defRPr")
        + cs.findall(f".//{_C}ser/{_C}dLbls/{_C}dLbl/{_C}tx/{_C}rich//{_A}rPr"),
    }
    places["centerLabel"] = [r for root in _drawings(chart) for r in root.iter(f"{_A}rPr")]
    return {k: v for k, v in places.items() if v}


def _drawings(chart) -> list:
    from lxml import etree
    return [etree.fromstring(rel.target_part.blob) for rel in chart.part.rels.values()
            if rel.reltype.endswith("/chartUserShapes")]


def _color(r_pr) -> str | None:
    srgb = r_pr.find(f"{_A}solidFill/{_A}srgbClr")
    return None if srgb is None else srgb.get("val")


class TestTextPlaces:
    """V28: the text object at its six places."""

    def test_every_place_writes_its_resolved_text_with_bold_and_italic_set(self, tmp_path):
        """The title is bold by default (as PowerPoint draws a title without ``b``), every other place is not."""
        chart = _built_chart(tmp_path, **_TEXT_BAR, style={"font": {"size": 11, "family": "Georgia"}})
        places = _rprs(chart)
        assert set(places) == {"title", "axisTitle", "tickLabels", "legend", "dataLabels"}
        for place, rprs in places.items():
            for r_pr in rprs:
                assert (r_pr.get("b"), r_pr.get("i")) == ("1" if place == "title" else "0", "0"), place
                assert r_pr.get("sz") == ("1400" if place == "title" else "1100"), place
                assert r_pr.find(f"{_A}latin").get("typeface") == "Georgia", place
                assert _color(r_pr) is not None, place

    def test_a_center_label_line_writes_its_text(self, tmp_path):
        places = _rprs(_built_chart(tmp_path, **_EVAL_04))
        assert [(r.get("sz"), r.get("b"), r.get("i"), _color(r)) for r in places["centerLabel"]] == [
            ("4000", "1", "0", "232F3E"), ("1600", "0", "0", "6B7280")]

    def test_only_the_keys_that_differ_from_the_default_read_back(self, tmp_path):
        props = {**_TEXT_BAR, "style": {"titleFont": {"bold": False}, "legendFont": {"color": "#FF0000"}},
                 "xAxis": {"title": "Region", "titleFont": {"italic": True}},
                 "yAxis": {"title": "Units", "tickLabels": {"font": {"size": 12}}},
                 "dataLabels": {"font": {"size": 9}}}
        ch = _one_chart(tmp_path, **props)
        assert _text_keys(ch) == {
            "style.font": {"family": "Arial"}, "style.titleFont": {"bold": False},
            "style.legendFont": {"color": "#FF0000"}, "xAxis.titleFont": {"italic": True},
            "yAxis.tickLabels.font": {"size": 12}, "dataLabels.font": [{"size": 9}]}
        assert "_chartFontSize" not in ch


class TestDefaultTextReadsBack:
    """§17 [1b]: what the converter reads from a builder-made chart, and the colour of a rebuilt one."""

    @pytest.mark.parametrize("slide_background", [None, "#F2F3F3"])
    def test_a_default_bar_reads_back_with_the_family_only(self, tmp_path, slide_background):
        ch, _ = _trip(tmp_path, _TEXT_BAR, slide_background=slide_background)
        assert "_chartFontSize" not in ch
        assert _text_keys(ch) == {"style.font": {"family": "Arial"}}
        assert ch["dataLabels"] is True and ch["style"] == {"font": {"family": "Arial"}}

    def test_style_font_color_reaches_the_five_places_of_a_rebuilt_bar(self, tmp_path):
        ch, _ = _trip(tmp_path / "a", _TEXT_BAR)
        props = _json(ch)
        props["style"] = {"font": {**props["style"]["font"], "color": "#FF0000"}}
        _, chart = _trip(tmp_path / "b", props)
        places = _rprs(chart)
        assert set(places) == {"title", "axisTitle", "tickLabels", "legend", "dataLabels"}
        assert {place: {_color(r) for r in rprs} for place, rprs in places.items()} == {
            place: {"FF0000"} for place in places}

    def test_style_font_color_reaches_the_labels_and_center_label_of_eval_4(self, tmp_path):
        props = json.loads(json.dumps(_EVAL_04))
        for row in props["centerLabel"]:
            row["font"].pop("color")
        props["series"][0]["dataLabels"]["font"].pop("color")
        props["style"] = {"font": {"color": "#FF0000"}}
        places = _rprs(_built_chart(tmp_path, **props))
        assert set(places) == {"dataLabels", "centerLabel"}
        assert len(places["dataLabels"]) == 2  # the series' labels and point 0's
        assert {_color(r) for rprs in places.values() for r in rprs} == {"FF0000"}

    def test_the_check_deck_settings_keep_a_colour_per_place(self, tmp_path):
        deck = {"text": "#232F3E", "fonts": {"fullwidth": "Hiragino Sans", "halfwidth": "Arial"}}
        first, built = _trip(tmp_path / "a", _TEXT_BAR, **deck)
        keys = _text_keys(first)
        assert keys["style.titleFont"]["color"] == "#232F3E"
        assert keys["xAxis.titleFont"]["color"] == keys["yAxis.titleFont"]["color"] == "#232F3E"
        assert keys["dataLabels.font"] == [{"color": "#232F3E"}]
        assert keys["xAxis.tickLabels.font"]["color"] == keys["yAxis.tickLabels.font"]["color"] == "#91979E"
        assert keys["style.legendFont"]["color"] == "#91979E"
        again, rebuilt = _trip(tmp_path / "b", _json(first), **deck)
        colours = {p: [_color(r) for r in rprs] for p, rprs in _rprs(built).items()}
        assert {p: [_color(r) for r in rprs] for p, rprs in _rprs(rebuilt).items()} == colours
        assert _json(again) == _json(first)

    def test_a_legacy_chart_font_size_builds_size_only_tick_and_label_text(self, tmp_path):
        chart = _built_chart(tmp_path, chartType="bar", categories=["A"], series=[{"name": "s", "values": [1]}],
                             dataLabels=True, _chartFontSize=1200)
        places = _rprs(chart)
        for place in ("tickLabels", "dataLabels"):
            for r_pr in places[place]:
                assert r_pr.get("sz") == "1200" and _color(r_pr) is None and r_pr.find(f"{_A}latin") is None


class TestEastAsianText:
    """V42: a:ea next to a:latin at every place, lang="ja-JP" on Japanese runs."""

    def _props(self, **style):
        return {**_TEXT_BAR, "title": "売上\nSales", "legend": True, "style": style,
                "series": [{**_TEXT_BAR["series"][0], "pointOverrides": {"1": {"dataLabel": {"text": "最大"}}}},
                           _TEXT_BAR["series"][1]]}

    def test_the_deck_full_width_font_is_written_after_latin_everywhere(self, tmp_path):
        chart = _built_chart(tmp_path, **self._props())
        places = _rprs(chart)
        assert set(places) == {"title", "axisTitle", "tickLabels", "legend", "dataLabels"}
        for place, rprs in places.items():
            for r_pr in rprs:
                tags = _children(r_pr)
                assert tags[tags.index("latin") + 1] == "ea", place
                assert r_pr.find(f"{_A}ea").get("typeface") == "Meiryo", place
        runs = chart._chartSpace.findall(f"{_C}chart/{_C}title/{_C}tx/{_C}rich/{_A}p/{_A}r")
        assert [r.find(f"{_A}t").text for r in runs] == ["売上", "Sales"]
        assert [r.find(f"{_A}rPr").get("lang") for r in runs] == ["ja-JP", None]
        r0, r1 = (r.find(f"{_A}rPr") for r in runs)
        assert {k: v for k, v in r0.attrib.items() if k != "lang"} == dict(r1.attrib)
        label_run = chart._chartSpace.find(f".//{_C}dLbl/{_C}tx/{_C}rich//{_A}rPr")
        assert label_run.get("lang") == "ja-JP"
        assert all(r.get("lang") is None for r in places["tickLabels"] + places["legend"])

    def test_an_east_asian_family_is_its_own_ea(self, tmp_path):
        chart = _built_chart(tmp_path, **self._props(font={"family": "Hiragino Mincho ProN"}))
        for rprs in _rprs(chart).values():
            assert {r.find(f"{_A}ea").get("typeface") for r in rprs} == {"Hiragino Mincho ProN"}

    def test_no_full_width_font_writes_no_ea(self, tmp_path):
        out = tmp_path / "out.pptx"
        generate(_deck_with(tmp_path, [_chart(**_EVAL_04), _chart(**self._props())],
                            fonts={"fullwidth": "", "halfwidth": "Arial"}), output_path=out)
        charts = [s.chart for s in Presentation(str(out)).slides[0].shapes if s.has_chart]
        for chart in charts:
            assert all(r.find(f"{_A}ea") is None for rprs in _rprs(chart).values() for r in rprs)

    def test_nothing_of_ea_reads_back(self, tmp_path):
        ch = _one_chart(tmp_path, **self._props())
        assert "ea" not in str(_text_keys(ch)) and "lang" not in str(_text_keys(ch))
        assert ch["series"][0]["pointOverrides"] == {"1": {"dataLabel": {"text": "最大"}}}


class TestBorderDefaults:
    """§2.3: the default border colour and the shortest keys read back (r7 finding 1)."""

    @staticmethod
    def _slice_lines(chart) -> list[tuple]:
        return [(ln.get("w"), ln.find(f"{_A}solidFill/{_A}srgbClr").get("val"))
                for ln in chart._chartSpace.iter(f"{_A}ln") if ln.getparent().getparent().tag == f"{_C}dPt"]

    def test_eval_4_on_a_white_slide_keeps_only_the_width(self, tmp_path):
        ch, built = _trip(tmp_path / "a", _EVAL_04)
        series = ch["series"][0]
        assert series["lineWidth"] == 2 and "line" not in series
        assert "lineWidth" not in ch and "line" not in ch
        assert self._slice_lines(built) == [("25400", "FFFFFF")] * 4
        _, rebuilt = _trip(tmp_path / "b", _json(ch))
        assert self._slice_lines(rebuilt) == [("25400", "FFFFFF")] * 4

    def test_eval_4_on_a_dark_deck_keeps_the_colour_too(self, tmp_path):
        ch, _ = _trip(tmp_path, _EVAL_04, background="#0F1B2A")
        assert (ch["series"][0]["line"], ch["series"][0]["lineWidth"]) == ("#FFFFFF", 2)

    @pytest.mark.parametrize("series, w, keys", [
        ({"line": "#FFFFFF"}, "12700", {"line": "#FFFFFF"}),
        ({"line": "#FF9900"}, "12700", {"lineWidth": 1}),
        ({"dashStyle": "dash"}, "12700", {"dashStyle": "dash"}),
        ({"lineWidth": 3}, "38100", {"lineWidth": 3}),
    ])
    def test_a_bar_border(self, tmp_path, series, w, keys):
        props = {"chartType": "bar", "categories": ["A", "B"],
                 "series": [{"name": "s", "values": [1, 2], "color": "#FF9900", **series}]}
        ch, built = _trip(tmp_path / "a", props)
        ln = built._chartSpace.find(f".//{_C}ser/{_C}spPr/{_A}ln")
        assert ln.get("w") == w
        assert {k: ch["series"][0][k] for k in ("line", "lineWidth", "dashStyle") if k in ch["series"][0]} == keys
        _, rebuilt = _trip(tmp_path / "b", _json(ch))
        again = rebuilt._chartSpace.find(f".//{_C}ser/{_C}spPr/{_A}ln")
        from lxml import etree
        assert etree.tostring(again) == etree.tostring(ln)

    def test_a_donut_border_in_the_slide_background_reads_as_its_width(self, tmp_path):
        props = {**_EVAL_04, "series": [{**_EVAL_04["series"][0], "lineWidth": None}]}
        props["series"][0].pop("lineWidth")
        ch, built = _trip(tmp_path / "a", props)
        assert ch["series"][0]["lineWidth"] == 1 and "line" not in ch["series"][0]
        _, rebuilt = _trip(tmp_path / "b", _json(ch))
        assert self._slice_lines(rebuilt) == self._slice_lines(built) == [("12700", "FFFFFF")] * 4

    def test_the_chart_line_width_does_not_reach_a_bar_border(self, tmp_path):
        props = {"chartType": "bar", "categories": ["A", "B"], "lineWidth": 3,
                 "series": [{"name": "s", "values": [1, 2], "color": "#FF9900"}]}
        chart = _built_chart(tmp_path, **props)
        ln = chart._chartSpace.find(f".//{_C}ser/{_C}spPr/{_A}ln")
        assert ln.get("w") is None and ln.find(f"{_A}solidFill/{_A}srgbClr").get("val") == "FF9900"
        assert "chart-field-no-effect" in _lint_rules(_chart(**props))

    def test_a_label_box_width_without_a_line_draws_no_border(self, tmp_path):
        props = {"chartType": "bar", "categories": ["A", "B"], "dataLabels": {"lineWidth": 2},
                 "series": [{"name": "s", "values": [1, 2]}]}
        dlbls = _built_chart(tmp_path, **props)._chartSpace.find(f".//{_C}ser/{_C}dLbls")
        assert dlbls.find(f"{_C}spPr") is None
        assert _lint_rules(_chart(**props)) == ["chart-field-no-effect"]

    def test_a_plot_area_width_without_a_line_is_silent(self, tmp_path):
        props = {"chartType": "bar", "categories": ["A", "B"], "style": {"plotArea": {"lineWidth": 2}},
                 "series": [{"name": "s", "values": [1, 2]}]}
        sp_pr = _built_chart(tmp_path, **props)._chartSpace.find(f".//{_C}plotArea/{_C}spPr")
        assert _children(sp_pr) == ["noFill"]
        assert _lint_rules(_chart(**props)) == []


class TestConverterBackground:
    """§3.9: the converter's background is the slide's, else the first master's bg1."""

    def test_builder_background(self):
        from sdpm.engine.converter.color import builder_background
        colours = {"lt1": "#FFFFFF", "dk1": "#000000"}
        assert builder_background(colours, {"bg1": "lt1", "tx1": "dk1"}) == "#FFFFFF"
        assert builder_background(colours, {"bg1": "dk1", "tx1": "lt1"}) == "#000000"
        assert builder_background(colours, {}) == "#FFFFFF"
        assert builder_background({}, {"bg1": "lt1"}) is None

    def test_extract_slide_hands_the_slide_background_to_the_chart(self, tmp_path, monkeypatch):
        from pptx.chart.data import CategoryChartData
        from pptx.enum.chart import XL_CHART_TYPE
        from pptx.util import Inches

        import sdpm.engine.converter.chart as converter_chart
        from sdpm.engine.converter.slide import extract_slide

        prs = Presentation()
        for background in ("F2F3F3", None):
            slide = prs.slides.add_slide(prs.slide_layouts[6])
            if background:
                slide.background.fill.solid()
                slide.background.fill.fore_color.rgb = RGBColor.from_string(background)
            data = CategoryChartData()
            data.categories = ["A", "B"]
            data.add_series("s", (1, 2))
            slide.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(1), Inches(1), Inches(4), Inches(3), data)
        seen = []
        original = converter_chart.extract_chart_element

        def record(*args, **kwargs):
            seen.append(kwargs.get("slide_background"))
            return original(*args, **kwargs)
        monkeypatch.setattr(converter_chart, "extract_chart_element", record)
        master = {"lt1": "#0F1B2A", "dk1": "#FFFFFF"}
        for slide in prs.slides:
            extract_slide(slide, master, {"bg1": "lt1"}, builder_background="#FFFFFF", output_dir=tmp_path)
        extract_slide(prs.slides[1], master, {"bg1": "lt1"}, builder_background=None, output_dir=tmp_path)
        assert seen == ["#F2F3F3", "#FFFFFF", None]

    def test_without_a_background_the_defaults_use_white(self, tmp_path):
        from sdpm.engine.converter.chart import extract_chart_element
        out = tmp_path / "out.pptx"
        generate(_deck_with(tmp_path, [_chart(chartType="bar", categories=["A"],
                                              series=[{"name": "s", "values": [1]}])]), output_path=out)
        [frame] = [s for s in Presentation(str(out)).slides[0].shapes if s.has_chart]
        assert "xAxis" not in extract_chart_element(frame, builder_text_color="#000000")
        dark = extract_chart_element(frame, builder_text_color="#000000", slide_background="#000000")
        # both tick labels are muted against white, not against the black slide
        assert dark["style"]["font"]["color"] == "#7F7F7F"


class TestTickLabels:
    """V29: numberFormat (value axes), rotation and position."""

    def test_written_and_read_back(self, tmp_path):
        props = {"chartType": "line", "categories": ["A", "B"], "series": TWO_SERIES[:1],
                 "xAxis": {"tickLabels": {"rotation": -45, "position": "low"}},
                 "yAxis": {"tickLabels": {"numberFormat": '#,##0"万人"', "position": "high"}}}
        cs = _built_chart(tmp_path / "a", **props)._chartSpace
        cat, val = cs.find(f".//{_C}catAx"), cs.find(f".//{_C}valAx")
        assert dict(cat.find(f"{_C}txPr/{_A}bodyPr").attrib) == {"rot": "-2700000", "vert": "horz"}
        assert (cat.find(f"{_C}tickLblPos").get("val"), val.find(f"{_C}tickLblPos").get("val")) == ("low", "high")
        assert dict(val.find(f"{_C}numFmt").attrib) == {"formatCode": '#,##0"万人"', "sourceLinked": "0"}
        assert _in_order(cat, _AXIS_ORDER) and _in_order(val, _AXIS_ORDER)
        ch = _one_chart(tmp_path / "b", **props)
        assert (ch["xAxis"], ch["yAxis"]) == (props["xAxis"], props["yAxis"])

    def test_a_number_format_on_the_category_axis_is_not_written(self, tmp_path):
        props = {"chartType": "bar", "categories": ["A", "B", "C"], "series": TWO_SERIES[:1],
                 "xAxis": {"tickLabels": {"numberFormat": "0.0"}}}
        cat = _built_chart(tmp_path, **props)._chartSpace.find(f".//{_C}catAx")
        assert cat.find(f"{_C}numFmt") is None or cat.find(f"{_C}numFmt").get("formatCode") != "0.0"
        assert _lint_rules(_chart(**props)) == ["chart-field-no-effect"]


class TestLabelBoxSeparatorLeaderLines:
    """V30: one c:spPr / c:separator / c:showLeaderLines each, in CT_DLbls / CT_DLbl order."""

    def test_bar_box_and_separator(self, tmp_path):
        props = {"chartType": "bar", "categories": ["A", "B", "C"], "series": [
            {"name": "s", "values": [1, 2, 3], "dataLabels": {"content": ["value", "category"], "separator": "\n",
                                                               "fill": "#FFFFFF", "line": "#808080", "lineWidth": 0.75},
             "pointOverrides": {"2": {"dataLabel": {"fill": "#232F3E", "opacity": 0.8, "font": {"color": "#FFFF00"}}}}}]}
        ser = _built_chart(tmp_path / "a", **props)._chartSpace.find(f".//{_C}ser")
        dlbls = ser.find(f"{_C}dLbls")
        order = ["dLbl", "delete", "numFmt", "spPr", "txPr", "dLblPos", "showLegendKey", "showVal", "showCatName",
                 "showSerName", "showPercent", "showBubbleSize", "separator", "showLeaderLines", "leaderLines",
                 "extLst"]
        assert _in_order(dlbls, order)
        for tag in ("spPr", "separator", "showLeaderLines"):
            assert len(dlbls.findall(f"{_C}{tag}")) == 1, tag
        assert dlbls.find(f"{_C}separator").text == "\n"
        [dlbl] = dlbls.findall(f"{_C}dLbl")
        assert _in_order(dlbl, _DLBL_ORDER) and len(dlbl.findall(f"{_C}spPr")) == 1
        assert dlbl.find(f"{_C}separator").text == "\n"
        box = dlbl.find(f"{_C}spPr")
        assert box.find(f"{_A}solidFill/{_A}srgbClr/{_A}alpha").get("val") == "80000"
        assert box.find(f"{_A}ln/{_A}solidFill/{_A}srgbClr").get("val") == "808080"
        ch = _one_chart(tmp_path / "b", **props)
        assert ch["dataLabels"] == props["series"][0]["dataLabels"]
        assert ch["series"][0]["pointOverrides"] == {
            "2": {"dataLabel": {"font": {"color": "#FFFF00"}, "fill": "#232F3E", "opacity": 0.8}}}

    def test_pie_leader_lines_off(self, tmp_path):
        props = {"chartType": "pie", "categories": ["A", "B"], "dataLabels": {"leaderLines": False},
                 "series": [{"name": "s", "values": [1, 2],
                             "pointOverrides": {"0": {"color": "#FF9900"}, "1": {"color": "#41B3FF"}}}]}
        dlbls = _built_chart(tmp_path / "a", **props)._chartSpace.find(f".//{_C}ser/{_C}dLbls")
        assert [e.get("val") for e in dlbls.findall(f"{_C}showLeaderLines")] == ["0"]
        assert _one_chart(tmp_path / "b", **props)["dataLabels"] == {"leaderLines": False}


class TestSeriesAndPointBorders:
    """V31: series and point borders and opacity, every slice's border, explosion."""

    def test_every_donut_slice_carries_the_series_border(self, tmp_path):
        cs = _built_chart(tmp_path, **_EVAL_04)._chartSpace
        dpts = cs.findall(f".//{_C}ser/{_C}dPt")
        assert len(dpts) == 4
        for dpt in dpts:
            assert _in_order(dpt, _DPT_ORDER)
            ln = dpt.find(f"{_C}spPr/{_A}ln")
            assert (ln.get("w"), ln.find(f"{_A}solidFill/{_A}srgbClr").get("val")) == ("25400", "FFFFFF")
        assert dpts[0].find(f"{_C}explosion").get("val") == "8"
        assert _children(dpts[0])[:3] == ["idx", "explosion", "spPr"]

    def test_a_bar_point_carries_the_series_border_and_opacity(self, tmp_path):
        props = {"chartType": "bar", "categories": ["A", "B", "C", "D"], "series": [
            {"name": "s", "values": [1, 2, 3, 4], "color": "#41B3FF", "opacity": 0.5, "line": "#1F4E79",
             "lineWidth": 1.5, "pointOverrides": {"0": {"color": "#FF9900"},
                                                  "3": {"color": "#DDDDDD", "line": "#FF9900", "lineWidth": 2,
                                                        "dashStyle": "dash", "opacity": 1}}}]}
        ser = _built_chart(tmp_path / "a", **props)._chartSpace.find(f".//{_C}ser")
        assert ser.find(f"{_C}spPr/{_A}solidFill/{_A}srgbClr/{_A}alpha").get("val") == "50000"
        p0, p3 = ser.findall(f"{_C}dPt")
        assert p0.find(f"{_C}spPr/{_A}solidFill/{_A}srgbClr/{_A}alpha").get("val") == "50000"
        assert p0.find(f"{_C}spPr/{_A}ln").get("w") == "19050"
        assert p3.find(f"{_C}spPr/{_A}solidFill/{_A}srgbClr/{_A}alpha") is None
        assert p3.find(f"{_C}spPr/{_A}ln/{_A}prstDash").get("val") == "dash"
        ch = _one_chart(tmp_path / "b", **props)
        assert {k: ch["series"][0][k] for k in ("opacity", "line", "lineWidth")} == {
            "opacity": 0.5, "line": "#1F4E79", "lineWidth": 1.5}
        assert ch["series"][0]["pointOverrides"] == {
            "0": {"color": "#FF9900"},
            "3": {"color": "#DDDDDD", "line": "#FF9900", "lineWidth": 2, "dashStyle": "dash", "opacity": 1}}
        assert _effective(ch) == _effective(props)

    def test_a_bar_point_with_only_a_border_is_filled_with_the_series_colour(self, tmp_path):
        props = {"chartType": "bar", "categories": ["A", "B"], "series": [
            {"name": "s", "values": [1, 2], "color": "#41B3FF", "pointOverrides": {"1": {"dashStyle": "dash"}}}]}
        dpt = _built_chart(tmp_path / "a", **props)._chartSpace.find(f".//{_C}dPt")
        assert dpt.find(f"{_C}spPr/{_A}solidFill/{_A}srgbClr").get("val") == "41B3FF"
        assert _one_chart(tmp_path / "b", **props)["series"][0]["pointOverrides"] == {"1": {"dashStyle": "dash"}}

    @pytest.mark.parametrize("chart_type", ["scatter", "line"])
    def test_a_marker_fill_opacity(self, tmp_path, chart_type):
        values = {"points": [[1, 2], [3, 4]]} if chart_type == "scatter" else {"values": [1, 2]}
        props = {"chartType": chart_type, "series": [{"name": "s", "color": "#FF9900", "opacity": 0.4, **values,
                                                     "pointOverrides": {"1": {"opacity": 1}}}]}
        if chart_type != "scatter":
            props["categories"] = ["A", "B"]
        ser = _built_chart(tmp_path / "a", **props)._chartSpace.find(f".//{_C}ser")
        assert ser.find(f"{_C}marker/{_C}spPr/{_A}solidFill/{_A}srgbClr/{_A}alpha").get("val") == "40000"
        ch = _one_chart(tmp_path / "b", **props)
        assert ch["series"][0]["opacity"] == 0.4
        assert ch["series"][0]["pointOverrides"] == {"1": {"opacity": 1}}

    @pytest.mark.parametrize("chart_type, xl_type", [("pie", "PIE"), ("donut", "DOUGHNUT")])
    def test_explosion_keeps_the_chart_type(self, tmp_path, chart_type, xl_type):
        props = {"chartType": chart_type, "categories": ["A", "B"], "series": [
            {"name": "s", "values": [1, 2],
             "pointOverrides": {"0": {"color": "#FF9900", "explosion": 12}, "1": {"color": "#41B3FF"}}}]}
        chart = _built_chart(tmp_path / "a", **props)
        assert str(chart.chart_type).split(" ")[0] == xl_type
        dpt = chart._chartSpace.find(f".//{_C}dPt")
        assert _children(dpt) == ["idx", "explosion", "spPr"]
        ch = _one_chart(tmp_path / "b", **props)
        assert ch["chartType"] == chart_type and "_chartRebuildable" not in ch
        assert ch["series"][0]["pointOverrides"]["0"] == {"color": "#FF9900", "explosion": 12}


class TestChartFrame:
    """V32 / V33: chartArea, plotArea and titlePosition."""

    def test_chart_and_plot_area(self, tmp_path):
        style = {"chartArea": {"fill": "#F2F3F3", "line": "#232F3E", "lineWidth": 1.5, "dashStyle": "dash"},
                 "plotArea": {"fill": "#FFFFFF", "opacity": 0.5}}
        props = {"chartType": "pie", "categories": ["A"], "series": [{"name": "s", "values": [1],
                                                                       "pointOverrides": {"0": {"color": "#FF9900"}}}],
                 "style": style}
        cs = _built_chart(tmp_path / "a", **props)._chartSpace
        chart_sp, plot_sp = cs.find(f"{_C}spPr"), cs.find(f".//{_C}plotArea/{_C}spPr")
        assert _children(chart_sp) == ["solidFill", "ln"] and _children(plot_sp) == ["solidFill"]
        assert chart_sp.find(f"{_A}ln/{_A}prstDash").get("val") == "dash"
        assert plot_sp.find(f"{_A}solidFill/{_A}srgbClr/{_A}alpha").get("val") == "50000"
        assert _one_chart(tmp_path / "b", **props)["style"] == {**style, "font": {"family": "Arial"}}

    def test_unset_keeps_the_transparent_frame(self, tmp_path, built_xml):
        props = {"chartType": "bar", "title": "T", "categories": ["A"], "series": [{"name": "s", "values": [1]}]}
        cs = _built_chart(tmp_path, **props)._chartSpace
        assert _children(cs.find(f"{_C}spPr")) == ["noFill"]
        assert _children(cs.find(f".//{_C}plotArea/{_C}spPr")) == ["noFill"]
        assert cs.find(f"{_C}chart/{_C}title/{_C}layout/{_C}manualLayout") is None
        same = {**props, "style": {"chartArea": {}, "plotArea": {}, "titlePosition": "top"}}
        assert built_xml(same) == built_xml(props)

    def test_title_top_left(self, tmp_path):
        props = {"chartType": "bar", "title": "T", "categories": ["A"], "series": [{"name": "s", "values": [1]}],
                 "style": {"titlePosition": "topLeft"}}
        title = _built_chart(tmp_path / "a", **props)._chartSpace.find(f"{_C}chart/{_C}title")
        manual = title.find(f"{_C}layout/{_C}manualLayout")
        assert {_children(manual)[i]: c.get("val") for i, c in enumerate(manual)} == {
            "xMode": "edge", "yMode": "edge", "x": "0", "y": "0"}
        assert title.find(f"{_C}overlay").get("val") == "0"
        assert _children(title)[:3] == ["tx", "layout", "overlay"]
        assert _one_chart(tmp_path / "b", **props)["style"]["titlePosition"] == "topLeft"


class TestCenterLabel:
    """V34: the donut's centre label in the chart's drawing part."""

    @staticmethod
    def _boxes(chart) -> list:
        return [a for root in _drawings(chart) for a in root
                if a.find(f"{_CDR}sp/{_CDR}nvSpPr/{_CDR}cNvPr") is not None
                and a.find(f"{_CDR}sp/{_CDR}nvSpPr/{_CDR}cNvPr").get("name") == "sdpm-centerLabel"]

    def test_the_rebuild_path_fixes_the_plot_area_and_writes_the_box(self, tmp_path):
        chart = _built_chart(tmp_path, **_EVAL_04)
        assert str(chart.chart_type).split(" ")[0] == "DOUGHNUT"
        manual = chart._chartSpace.find(f".//{_C}plotArea/{_C}layout/{_C}manualLayout")
        assert _children(chart._chartSpace.find(f".//{_C}plotArea"))[0] == "layout"
        assert manual.find(f"{_C}layoutTarget").get("val") == "inner"
        [box] = self._boxes(chart)
        assert box.find(f"{_CDR}sp/{_CDR}nvSpPr/{_CDR}cNvSpPr").get("txBox") == "1"
        body = box.find(f"{_CDR}sp/{_CDR}txBody/{_A}bodyPr")
        assert (body.get("anchor"), body.get("lIns"), body.get("wrap")) == ("ctr", "0", "square")
        lines = box.findall(f"{_CDR}sp/{_CDR}txBody/{_A}p")
        assert ["".join(t.text for t in p.iter(f"{_A}t")) for p in lines] == ["¥12.4B", "年間コスト"]
        assert [p.find(f"{_A}pPr").get("algn") for p in lines] == ["ctr", "ctr"]
        assert [p.find(f"{_A}r/{_A}rPr").get("lang") for p in lines] == [None, "ja-JP"]

    def test_read_back_and_restored(self, tmp_path):
        first = _one_chart(tmp_path / "a", **_EVAL_04)
        assert first["centerLabel"] == _EVAL_04["centerLabel"]
        assert "_chartUserShapes" not in first
        # The unedited chart is restored from _chartXml and gets exactly one box again
        chart = _built_chart(tmp_path / "b", **{k: v for k, v in first.items() if k != "type"})
        assert len(self._boxes(chart)) == 1
        again = _one_chart(tmp_path / "c", **{k: v for k, v in first.items() if k != "type"})
        assert again["centerLabel"] == first["centerLabel"]
        assert again["_chartFingerprint"] == first["_chartFingerprint"]

    def test_the_box_joins_the_other_text_boxes(self, tmp_path):
        other = ('<c:userShapes xmlns:c="http://schemas.openxmlformats.org/drawingml/2006/chart" '
                 'xmlns:cdr="http://schemas.openxmlformats.org/drawingml/2006/chartDrawing" '
                 'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"><cdr:relSizeAnchor>'
                 '<cdr:from><cdr:x>0</cdr:x><cdr:y>0</cdr:y></cdr:from><cdr:to><cdr:x>0.2</cdr:x><cdr:y>0.1</cdr:y>'
                 '</cdr:to><cdr:sp macro="" textlink=""><cdr:nvSpPr><cdr:cNvPr id="7" name="note"/><cdr:cNvSpPr/>'
                 '</cdr:nvSpPr><cdr:spPr/><cdr:txBody><a:bodyPr/><a:p><a:r><a:t>Note</a:t></a:r></a:p></cdr:txBody>'
                 '</cdr:sp></cdr:relSizeAnchor></c:userShapes>')
        props = {**_EVAL_04, "_chartUserShapes": other}
        chart = _built_chart(tmp_path / "a", **props)
        [root] = _drawings(chart)
        names = [el.get("name") for el in root.iter(f"{_CDR}cNvPr")]
        ids = [el.get("id") for el in root.iter(f"{_CDR}cNvPr")]
        assert names == ["note", "sdpm-centerLabel"] and len(set(ids)) == 2
        ch = _one_chart(tmp_path / "b", **props)
        assert ch["centerLabel"] == _EVAL_04["centerLabel"]
        assert "note" in ch["_chartUserShapes"] and "sdpm-centerLabel" not in ch["_chartUserShapes"]

    def test_an_unreadable_drawing_skips_the_label(self, tmp_path, capsys):
        chart = _built_chart(tmp_path, **{**_EVAL_04, "_chartUserShapes": "<not xml"})
        assert "centerLabel skipped" in capsys.readouterr().err
        assert [rel.target_part.blob for rel in chart.part.rels.values()
                if rel.reltype.endswith("/chartUserShapes")] == [b"<not xml"]

    def test_invalid_lines_are_skipped(self, tmp_path):
        chart = _built_chart(tmp_path, **{**_EVAL_04, "centerLabel": [{"text": ""}, "x", {"text": "42"}]})
        [box] = self._boxes(chart)
        assert ["".join(t.text for t in p.iter(f"{_A}t")) for p in box.iter(f"{_A}p")] == ["42"]
        assert _drawings(_built_chart(tmp_path / "b", **{**_EVAL_04, "centerLabel": [{"text": ""}]})) == []


class TestMinimalAndRestore1b:
    _PROPS = {**_TEXT_BAR, "style": {"titlePosition": "topLeft", "legendFont": {"size": 12},
                                     "chartArea": {"fill": "#F2F3F3"}},
              "yAxis": {"title": "Units", "titleFont": {"bold": True}, "tickLabels": {"numberFormat": "0.0"}},
              "series": [{**_TEXT_BAR["series"][0], "opacity": 0.5, "line": "#000000",
                          "dataLabels": {"separator": " ", "fill": "#FFFFFF"}},
                         _TEXT_BAR["series"][1]]}

    def test_minimal_round_trip_keeps_the_1b_fields(self, tmp_path):
        first = _one_chart(tmp_path / "a", **self._PROPS)
        [clean] = minimize([first])
        again = _one_chart(tmp_path / "b", **{k: v for k, v in clean.items() if k != "type"})
        for key in ("style", "yAxis", "series", "dataLabels"):
            assert again.get(key) == first.get(key), key
        assert _effective(again) == _effective(self._PROPS)

    def test_a_restored_chart_takes_no_1b_field(self, tmp_path):
        first = _one_chart(tmp_path / "a", **self._PROPS)
        props = {k: v for k, v in first.items() if k != "type"}
        assert 'val="50000"' in props["_chartXml"]
        props["_chartXml"] = props["_chartXml"].replace('val="50000"', 'val="25000"')
        again = _one_chart(tmp_path / "b", **props)
        assert again["series"][0]["opacity"] == 0.25
