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

from sdpm.api import generate
from sdpm.engine.converter.pipeline import pptx_to_json
from sdpm.engine.schema.chart import chart_fingerprint
from sdpm.engine.schema.minimal import minimize
from test_roundtrip import _make_deck, _roundtrip

_C = "{http://schemas.openxmlformats.org/drawingml/2006/chart}"
_A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
_HEX = re.compile(r"^#[0-9A-F]{6}$")
_GRADIENT = (f'<c:spPr xmlns:c="{_C[1:-1]}" xmlns:a="{_A[1:-1]}"><a:gradFill><a:gsLst>'
             '<a:gs pos="0"><a:srgbClr val="FF0000"/></a:gs>'
             '<a:gs pos="100000"><a:srgbClr val="0000FF"/></a:gs>'
             '</a:gsLst></a:gradFill></c:spPr>')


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

    @pytest.mark.parametrize("markers", [True, False])
    def test_line_markers(self, tmp_path, markers):
        ch = _one_chart(tmp_path, chartType="line", markers=markers,
                        categories=["Q1", "Q2"], series=[{"name": "r", "values": [1.5, 2.5]}])
        assert ch["chartType"] == "line"
        assert ch.get("markers", True) is markers

    @pytest.mark.parametrize("markers", [True, False])
    def test_radar_markers(self, tmp_path, markers):
        ch = _one_chart(tmp_path, chartType="radar", markers=markers,
                        categories=["Cost", "Speed", "Safety"], series=TWO_SERIES)
        assert ch["chartType"] == "radar"
        assert ch.get("markers", True) is markers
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
            valueAxis={"min": 0},
        )
        assert ch["chartType"] == "scatter"
        assert "categories" not in ch
        assert [s["name"] for s in ch["series"]] == ["Lambda", "Fargate"]
        assert [s["points"] for s in ch["series"]] == [pts_a, pts_b]
        assert all("values" not in s for s in ch["series"])
        assert [s["color"] for s in ch["series"]] == ["#FF9900", "#41B3FF"]
        assert ch["valueAxis"]["min"] == 0
        assert "_chartRebuildable" not in ch

    def test_scatter_builds_a_scatter_chart(self, tmp_path):
        chart = _built_chart(
            tmp_path,
            chartType="scatter",
            series=[{"name": "s", "points": [[1, 2], [3, 4]]}],
            style={"markerSize": 10},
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
        assert "valueAxis" not in ch and "categoryAxis" not in ch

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
                        series=[{"name": "s", "values": [1, 2, 3], "pointColors": {"2": "#123456"}}])
        assert ch["series"][0]["pointColors"] == {"2": "#123456"}

    def test_pie_colors_come_back_as_point_colors(self, tmp_path):
        ch = _one_chart(tmp_path, chartType="pie", categories=["A", "B"],
                        series=[{"name": "s", "values": [30, 70], "colors": ["#FF0000", "#00FF00"]}])
        assert ch["series"][0]["pointColors"] == {"0": "#FF0000", "1": "#00FF00"}

    def test_pie_point_colors_survive_minimal_rebuild(self, tmp_path):
        # minimal output drops _chartXml, so the rebuild runs the builder on the
        # extracted keys alone: pointColors (what the extractor emits) must be honoured.
        first = _one_chart(tmp_path / "a", chartType="pie", categories=["A", "B"],
                           series=[{"name": "s", "values": [30, 70], "colors": ["#FF0000", "#00FF00"]}])
        [clean] = minimize([first])
        assert "_chartXml" not in clean
        again = _one_chart(tmp_path / "b", **{k: v for k, v in clean.items() if k != "type"})
        assert again["series"][0]["pointColors"] == {"0": "#FF0000", "1": "#00FF00"}

    def test_gradient_point_xml(self, tmp_path):
        ch = _one_chart(tmp_path, chartType="bar", categories=["A", "B"],
                        series=[{"name": "s", "values": [1, 2], "_pointXml": {"1": _GRADIENT}}])
        point_xml = ch["series"][0]["_pointXml"]
        assert list(point_xml) == ["1"]
        assert "gradFill" in point_xml["1"] and "0000FF" in point_xml["1"]

    def test_gradient_point_xml_sits_before_cat_and_val(self, tmp_path):
        """CT_BarSer orders a series' dPt before cat and val (#700).

        The gradient point used to be appended last, so a bar chart wrote
        c:dPt after c:cat / c:val, which a strict consumer rejects.
        """
        chart = _built_chart(tmp_path, chartType="bar", categories=["A", "B"],
                             series=[{"name": "s", "values": [1, 2], "_pointXml": {"1": _GRADIENT}}])
        ser = chart.plots[0].series[0]._element

        assert _children(ser) == ["idx", "order", "tx", "spPr", "dPt", "cat", "val"]

    def test_gradient_point_xml_follows_the_point_colour(self, tmp_path):
        """The dPt python-pptx writes for pointColors stays ahead of the gradient one (#700)."""
        chart = _built_chart(tmp_path, chartType="bar", categories=["A", "B"],
                             series=[{"name": "s", "values": [1, 2], "pointColors": {"0": "#FF0000"},
                                      "_pointXml": {"1": _GRADIENT}}])
        ser = chart.plots[0].series[0]._element

        assert _children(ser) == ["idx", "order", "tx", "spPr", "dPt", "dPt", "cat", "val"]

    @pytest.mark.parametrize("chart_type", ["bar", "area"])
    def test_gradient_point_xml_replaces_the_point_colour(self, tmp_path, chart_type):
        """A point named in both pointColors and _pointXml gets one dPt, the gradient one (#745)."""
        chart = _built_chart(tmp_path, chartType=chart_type, categories=["A", "B"],
                             series=[{"name": "s", "values": [1, 2], "pointColors": {"1": "#FF0000"},
                                      "_pointXml": {"1": _GRADIENT}}])
        ser = chart.plots[0].series[0]._element
        points = [p for p in ser.findall(f"{_C}dPt") if p.find(f"{_C}idx").get("val") == "1"]

        assert len(points) == 1
        assert points[0].find(f"{_C}spPr/{_A}gradFill") is not None

    @pytest.mark.parametrize("chart_type", ["bar", "area"])
    def test_gradient_point_xml_keeps_the_point_order(self, tmp_path, chart_type):
        """The gradient dPt takes the solid one's place, so the points stay in order (#745)."""
        chart = _built_chart(tmp_path, chartType=chart_type, categories=["A", "B", "C"],
                             series=[{"name": "s", "values": [1, 2, 3],
                                      "pointColors": {"0": "#FF0000", "1": "#00FF00", "2": "#0000FF"},
                                      "_pointXml": {"1": _GRADIENT}}])
        ser = chart.plots[0].series[0]._element
        points = ser.findall(f"{_C}dPt")

        assert [p.find(f"{_C}idx").get("val") for p in points] == ["0", "1", "2"]
        assert points[1].find(f"{_C}spPr/{_A}gradFill") is not None


class TestTitleAndLabels:
    def test_title_text_color_size(self, tmp_path):
        ch = _one_chart(tmp_path, chartType="bar", categories=["A"], series=[{"name": "s", "values": [1]}],
                        title="Latency", titleFontColor="#112233", titleFontSize=20)
        assert ch["title"] == "Latency"
        assert ch["titleFontColor"] == "#112233"
        assert ch["titleFontSize"] == 20

    def test_no_title(self, tmp_path):
        ch = _one_chart(tmp_path, chartType="bar", categories=["A"], series=[{"name": "s", "values": [1]}])
        assert "title" not in ch

    def test_bar_data_labels_number_format(self, tmp_path):
        ch = _one_chart(tmp_path, chartType="bar", categories=["A", "B", "C"], series=TWO_SERIES,
                        dataLabels=True, numberFormat="$#,##0")
        assert ch["dataLabels"] is True
        assert ch["numberFormat"] == "$#,##0"

    def test_pie_data_labels_default_to_percent(self, tmp_path):
        ch = _one_chart(tmp_path, chartType="pie", categories=["A", "B"],
                        series=[{"name": "s", "values": [1, 3]}], dataLabels=True)
        assert ch["dataLabels"] is True
        assert ch["numberFormat"] == "0%"

    def test_pie_value_labels(self, tmp_path):
        chart = _built_chart(tmp_path, chartType="pie", categories=["A", "B"],
                             series=[{"name": "s", "values": [1, 3]}], dataLabels=True, numberFormat="#,##0")
        dl = chart.plots[0].data_labels
        assert dl.show_value is True and dl.show_percentage is False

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
                        valueAxis={"min": 0, "max": 10, "majorUnit": 2, "gridlines": False,
                                   "line": "none", "tickMark": "none"},
                        categoryAxis={"tickMark": "none"})
        assert ch["valueAxis"] == {"min": 0, "max": 10, "majorUnit": 2, "gridlines": False,
                                   "line": "none", "tickMark": "none"}
        assert ch["categoryAxis"]["tickMark"] == "none"

    def test_default_axes_have_value_gridlines(self, tmp_path):
        ch = _one_chart(tmp_path, chartType="line", categories=["A", "B"], series=[{"name": "s", "values": [1, 2]}])
        assert "valueAxis" not in ch  # gridlines on, no scaling: nothing to record

    def test_radar_value_axis_scale(self, tmp_path):
        ch = _one_chart(tmp_path, chartType="radar", categories=["A", "B", "C"],
                        series=[{"name": "s", "values": [1, 2, 3]}],
                        valueAxis={"min": 0, "max": 5, "majorUnit": 1})
        assert ch["chartType"] == "radar"
        assert ch["valueAxis"] == {"min": 0, "max": 5, "majorUnit": 1}

    def test_gridline_and_axis_style(self, tmp_path):
        chart = _built_chart(tmp_path, chartType="bar", categories=["A", "B"],
                             series=[{"name": "s", "values": [1, 2]}],
                             style={"gridlineColor": "#ABCDEF", "gridlineWidth": 1, "gridlineDash": "dot",
                                    "axisColor": "#010203", "axisWidth": 2, "fontColor": "#334455",
                                    "fontSize": 12})
        cs = chart._chartSpace
        gl_ln = cs.find(f".//{_C}valAx/{_C}majorGridlines/{_C}spPr/{_A}ln")
        assert gl_ln.get("w") == "12700"
        assert gl_ln.find(f"{_A}solidFill/{_A}srgbClr").get("val") == "ABCDEF"
        assert gl_ln.find(f"{_A}prstDash").get("val") == "dot"
        for ax in ("valAx", "catAx"):
            ln = cs.find(f".//{_C}{ax}/{_C}spPr/{_A}ln")
            assert ln.get("w") == "25400"
            assert ln.find(f"{_A}solidFill/{_A}srgbClr").get("val") == "010203"
        assert chart.value_axis.tick_labels.font.size.pt == 12
        assert cs.find(f".//{_C}minorGridlines") is None

    def test_explicit_gridlines_true_keeps_styled_gridlines(self, tmp_path):
        chart = _built_chart(tmp_path, chartType="bar", categories=["A"], series=[{"name": "s", "values": [1]}],
                             valueAxis={"gridlines": True, "max": 5})
        assert chart.value_axis.has_major_gridlines
        assert chart.value_axis.maximum_scale == 5

    def test_chart_font_size_applies_with_axis_defs(self, tmp_path):
        chart = _built_chart(tmp_path, chartType="bar", categories=["A"], series=[{"name": "s", "values": [1]}],
                             valueAxis={"max": 5}, dataLabels=True, _chartFontSize=1400)
        assert chart.value_axis.tick_labels.font.size.pt == 14
        assert chart.plots[0].data_labels.font.size.pt == 14

    def test_value_axis_scale_keeps_theme_tick_styling(self, tmp_path):
        # Regression (#630): setting only the scale must not drop theme tick styling.
        scaled = _built_chart(tmp_path / "a", chartType="bar", categories=["A", "B"],
                              series=[{"name": "s", "values": [1, 2]}],
                              valueAxis={"min": 0, "max": 5, "majorUnit": 1})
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
                             series=[{"name": "s", "values": [1, 2]}], valueAxis={"max": 5})
        ln = chart._chartSpace.find(f".//{_C}valAx/{_C}spPr/{_A}ln")
        assert ln is not None and ln.find(f"{_A}solidFill/{_A}srgbClr") is not None

    def test_minimal_round_trip_stays_themed(self, tmp_path):
        # A --minimal round trip drops the _ keys (incl. _chartFontSize); the
        # rebuilt chart must look like fresh JSON, not a styling-preserved import.
        first = _one_chart(tmp_path / "a", chartType="bar", categories=["A", "B"],
                           series=[{"name": "s", "values": [1, 2]}],
                           valueAxis={"min": 0, "max": 5, "majorUnit": 1})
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
                             valueAxis={"line": "none"})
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
                              valueAxis={"max": 5})
        plain = _built_chart(tmp_path / "b", chartType="area", categories=cats, series=series)
        sf = scaled.value_axis.tick_labels.font
        pf = plain.value_axis.tick_labels.font
        assert (sf.size, sf.name, sf.color.rgb) == (pf.size, pf.name, pf.color.rgb)
        assert sf.size.pt == 10 and sf.name is not None

    def test_radar_value_axis_keeps_theme_tick_styling(self, tmp_path):
        # The chart-radar guide sets valueAxis for the scoring scale; the radial
        # tick labels must still get theme styling (#630).
        cats = ["A", "B", "C"]
        series = [{"name": "s", "values": [1, 2, 3]}]
        scaled = _built_chart(tmp_path / "a", chartType="radar", categories=cats, series=series,
                              valueAxis={"min": 0, "max": 5, "majorUnit": 1})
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

    def test_style_gap_width(self, tmp_path):
        ch = _one_chart(tmp_path, chartType="bar", categories=["A", "B", "C"], series=TWO_SERIES,
                        style={"gapWidth": 120})
        assert ch["gapWidth"] == 120

    def test_line_width_marker_size(self, tmp_path):
        chart = _built_chart(tmp_path, chartType="line", categories=["A", "B"],
                             series=[{"name": "s", "values": [1, 2], "color": "#00FF00"}],
                             style={"lineWidth": 4, "markerSize": 11})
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
                           title="T", dataLabels=True, numberFormat="#,##0")
        assert "<c:barChart>" in first["_chartXml"]
        again = _one_chart(tmp_path / "b", **{k: v for k, v in first.items() if k != "type"})
        for key in ("chartType", "categories", "series", "title", "dataLabels", "numberFormat", "legend"):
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
        assert ch["markers"] is False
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

    def test_bad_point_color_index_is_ignored(self, tmp_path):
        ch = _one_chart(tmp_path, chartType="bar", categories=["A"],
                        series=[{"name": "s", "values": [1], "pointColors": {"9": "#123456"}}])
        assert ch["series"][0]["values"] == [1]

    def test_bad_point_xml_is_ignored(self, tmp_path):
        ch = _one_chart(tmp_path, chartType="bar", categories=["A"],
                        series=[{"name": "s", "values": [1], "_pointXml": {"0": "<broken"}}])
        assert ch["series"][0]["values"] == [1]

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
@pytest.mark.parametrize("extra", [{}, {"valueAxis": {"line": "none"}}])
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

    ax_tags = ["valAx"] if extra else ["valAx", "catAx"]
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
