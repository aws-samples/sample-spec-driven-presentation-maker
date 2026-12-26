# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Tests for sdpm.engine.schema.lint."""

from pathlib import Path

import pytest

from sdpm.engine.schema.chart import chart_fingerprint
from sdpm.engine.schema.lint import lint


# ===================================================================
# line
# ===================================================================

class TestLintLine:
    def test_valid_line(self):
        assert lint([{"elements": [
            {"type": "line", "x1": 80, "y1": 350, "x2": 700, "y2": 350}
        ]}]) == []

    def test_valid_polyline(self):
        assert lint([{"elements": [
            {"type": "line", "points": [[100, 200], [300, 400]], "arrowEnd": "triangle"}
        ]}]) == []

    def test_bbox_keys(self):
        diags = lint([{"elements": [
            {"type": "line", "x": 80, "y": 350, "x2": 700, "y2": 350}
        ]}])
        assert len(diags) == 1
        assert diags[0]["rule"] == "line-bbox-keys"

    def test_missing_coords(self):
        diags = lint([{"elements": [{"type": "line", "color": "#FF0000"}]}])
        assert any(d["rule"] == "line-missing-coords" for d in diags)

    def test_partial_coords(self):
        diags = lint([{"elements": [{"type": "line", "x1": 80, "y1": 350}]}])
        assert any(d["rule"] == "line-missing-coord" and "x2" in d["message"] for d in diags)

    def test_invalid_arrow(self):
        diags = lint([{"elements": [
            {"type": "line", "x1": 0, "y1": 0, "x2": 100, "y2": 100, "arrowEnd": "bad"}
        ]}])
        assert any(d["rule"] == "line-invalid-arrowEnd" for d in diags)

    def test_invalid_dash(self):
        diags = lint([{"elements": [
            {"type": "line", "x1": 0, "y1": 0, "x2": 100, "y2": 100, "dashStyle": "dotdot"}
        ]}])
        assert any(d["rule"] == "line-invalid-dashStyle" for d in diags)

    def test_invalid_connector(self):
        diags = lint([{"elements": [
            {"type": "line", "x1": 0, "y1": 0, "x2": 100, "y2": 100, "connectorType": "zigzag"}
        ]}])
        assert any(d["rule"] == "line-invalid-connectorType" for d in diags)

    def test_points_too_few(self):
        diags = lint([{"elements": [{"type": "line", "points": [[100, 200]]}]}])
        assert any(d["rule"] == "line-points-invalid" for d in diags)


# ===================================================================
# shape
# ===================================================================

class TestLintShape:
    def test_valid(self):
        assert lint([{"elements": [
            {"type": "shape", "shape": "rectangle", "x": 0, "y": 0, "width": 100, "height": 50}
        ]}]) == []

    def test_unknown_name(self):
        diags = lint([{"elements": [
            {"type": "shape", "shape": "banana", "x": 0, "y": 0}
        ]}])
        assert any(d["rule"] == "shape-unknown-name" for d in diags)

    def test_raw_ooxml_preset_is_not_flagged(self):
        # The builder passes camelCase OOXML presets through verbatim
        # (imported decks are full of them) — no noise for those.
        diags = lint([{"elements": [
            {"type": "shape", "shape": "round2SameRect", "x": 0, "y": 0, "width": 100, "height": 50},
            {"type": "shape", "shape": "snip1Rect", "x": 0, "y": 0, "width": 100, "height": 50},
        ]}])
        assert not any(d["rule"] == "shape-unknown-name" for d in diags)

    def test_folded_corner_is_a_known_name(self):
        diags = lint([{"elements": [
            {"type": "shape", "shape": "folded_corner", "x": 0, "y": 0, "width": 100, "height": 50}
        ]}])
        assert not any(d["rule"] == "shape-unknown-name" for d in diags)

    def test_names_match_the_builder(self):
        # Lint stays free of python-pptx, so it keeps its own copy of the
        # names. This fails when the copy and the builder drift apart.
        from sdpm.engine.builder.elements.shape import SHAPE_MAP
        from sdpm.engine.schema.lint import _SHAPE_NAMES
        assert _SHAPE_NAMES == set(SHAPE_MAP)

    def test_guide_names_match_the_builder(self):
        import re
        from pathlib import Path
        from sdpm.engine.builder.elements.shape import SHAPE_MAP
        guide = Path(__file__).parents[1] / "sdpm/references/guides/slide-json-elements.md"
        names = re.search(r'"shape": "(rectangle\|[^"]+)"', guide.read_text()).group(1)
        assert set(names.split("|")) == set(SHAPE_MAP)

    def test_a_lowercase_ooxml_preset_is_not_called_unknown(self):
        # #713. These draw — the builder writes an unmapped name straight into
        # prstGeom — but they carry no uppercase letter, so the camelCase test
        # could not tell them from a typo and lint called every one unknown.
        from sdpm.engine.schema.lint import _OOXML_LOWERCASE_PRESETS
        diags = lint([{"elements": [
            {"type": "shape", "shape": name, "x": 0, "y": 0, "width": 100, "height": 50}
            for name in sorted(_OOXML_LOWERCASE_PRESETS)
        ]}])
        assert [d for d in diags if d["rule"] == "shape-unknown-name"] == []

    def test_the_preset_copy_is_every_lowercase_preset_the_builder_can_write(self):
        # Lint stays free of python-pptx, so it keeps its own copy. This
        # derives the expected set from the enum the builder's own map is
        # built from, so the copy cannot go stale — and it subtracts the
        # names _SHAPE_NAMES already spells, which need no second entry.
        from pptx.enum.shapes import MSO_SHAPE

        from sdpm.engine.schema.lint import _OOXML_LOWERCASE_PRESETS, _SHAPE_NAMES
        lowercase = {m.xml_value for m in MSO_SHAPE
                     if m.xml_value.isalpha() and m.xml_value.islower()}
        assert _OOXML_LOWERCASE_PRESETS == lowercase - _SHAPE_NAMES
        assert not (_OOXML_LOWERCASE_PRESETS & _SHAPE_NAMES)

    def test_every_preset_passes_one_rule_or_the_other(self):
        # The two rules together have to cover the whole enumeration, or a
        # valid shape is still reported as a typo somewhere.
        import re as _re

        from pptx.enum.shapes import MSO_SHAPE

        from sdpm.engine.schema.lint import _OOXML_LOWERCASE_PRESETS, _SHAPE_NAMES
        unreached = [
            v for v in {m.xml_value for m in MSO_SHAPE}
            if v not in _OOXML_LOWERCASE_PRESETS and v not in _SHAPE_NAMES
            and not (_re.fullmatch(r"[a-z][a-zA-Z0-9]*", v) and _re.search(r"[A-Z0-9]", v))
        ]
        assert unreached == []

    def test_a_lowercase_typo_is_still_reported(self):
        # The point of the rule is typos, and widening it must not lose them.
        for typo in ("rectangel", "hart", "octogon", "cirle"):
            diags = lint([{"elements": [
                {"type": "shape", "shape": typo, "x": 0, "y": 0, "width": 100, "height": 50}
            ]}])
            assert any(d["rule"] == "shape-unknown-name" for d in diags), typo

    def test_the_builder_really_writes_these_presets(self, tmp_path):
        # Lint now accepts them, so the claim that they draw has to be pinned
        # against the build rather than read off the enum.
        import re as _re
        from pathlib import Path

        from sdpm.engine.builder import PPTXBuilder
        from sdpm.engine.schema.lint import _OOXML_LOWERCASE_PRESETS

        template = Path(__file__).parents[1] / "sdpm" / "templates" / "blank-light.pptx"
        names = sorted(_OOXML_LOWERCASE_PRESETS)
        builder = PPTXBuilder(str(template),
                              fonts={"fullwidth": "Meiryo", "halfwidth": "Arial"},
                              default_text_color="#000000")
        builder.add_slide({"layout": "Blank", "elements": [
            {"type": "shape", "shape": n, "x": 10, "y": 10, "width": 100, "height": 100}
            for n in names
        ]})
        written = set(_re.findall(r'prst="(\w+)"', builder.prs.slides[-1]._element.xml))
        assert set(names) <= written

    def test_missing_position(self):
        diags = lint([{"elements": [{"type": "shape", "shape": "rectangle", "width": 100}]}])
        assert any("missing 'x'" in d["message"] for d in diags)

    def test_missing_shape_name(self):
        """A shape without 'shape' is silently dropped by the builder — lint must flag it."""
        diags = lint([{"elements": [
            {"type": "shape", "x": 0, "y": 0, "width": 100, "height": 50}
        ]}])
        assert any(d["rule"] == "shape-missing-name" for d in diags)


# ===================================================================
# textbox
# ===================================================================

class TestLintTextbox:
    def test_missing_height(self):
        diags = lint([{"elements": [
            {"type": "textbox", "x": 0, "y": 0, "width": 100, "text": "hi"}
        ]}])
        assert any(d["rule"] == "textbox-missing-height" for d in diags)

    def test_valid(self):
        assert lint([{"elements": [
            {"type": "textbox", "x": 0, "y": 0, "width": 100, "height": 40, "text": "hi"}
        ]}]) == []


# ===================================================================
# image
# ===================================================================

class TestLintImage:
    def test_missing_src(self):
        diags = lint([{"elements": [{"type": "image", "x": 0, "y": 0, "width": 100}]}])
        assert any(d["rule"] == "image-missing-src" for d in diags)

    def test_valid(self):
        assert lint([{"elements": [
            {"type": "image", "src": "assets:aws/Lambda_48", "x": 0, "y": 0, "width": 100}
        ]}]) == []

    def test_saturation_only_minus_100_applies(self):
        def rules(sat):
            return [d["rule"] for d in lint([{"elements": [
                {"type": "image", "src": "a.png", "x": 0, "y": 0, "width": 100, "saturation": sat}
            ]}])]
        assert rules(-100) == [] and rules(0) == []
        assert rules(50) == ["image-saturation-unsupported"]
        assert rules(-40) == ["image-saturation-unsupported"]


# ===================================================================
# chart
# ===================================================================

class TestLintChart:
    def _base(self, **overrides):
        elem = {
            "type": "chart", "chartType": "bar", "x": 0, "y": 0,
            "width": 800, "height": 400,
            "categories": ["A", "B"], "series": [{"name": "S1", "values": [1, 2]}],
        }
        elem.update(overrides)
        return [{"elements": [elem]}]

    def test_valid(self):
        assert lint(self._base()) == []

    def test_missing_chartType(self):
        slides = self._base()
        del slides[0]["elements"][0]["chartType"]
        diags = lint(slides)
        assert any(d["rule"] == "chart-missing-chartType" for d in diags)

    def test_invalid_chartType(self):
        diags = lint(self._base(chartType="funnel"))
        assert any(d["rule"] == "chart-invalid-chartType" for d in diags)

    def test_radar_chartType_ok(self):
        assert lint(self._base(chartType="radar")) == []

    def test_area_chartType_ok(self):
        assert lint(self._base(chartType="area")) == []
        assert lint(self._base(chartType="area", stacked=True)) == []

    def test_scatter_chartType_ok(self):
        slides = self._base(
            chartType="scatter",
            series=[{"name": "S1", "points": [[1, 2], [3, 4]]}],
        )
        del slides[0]["elements"][0]["categories"]
        assert lint(slides) == []

    def test_scatter_missing_points(self):
        slides = self._base(
            chartType="scatter",
            series=[{"name": "S1", "values": [1, 2]}],
        )
        del slides[0]["elements"][0]["categories"]
        diags = lint(slides)
        assert any(d["rule"] == "chart-missing-points" for d in diags)

    def test_scatter_invalid_points(self):
        slides = self._base(
            chartType="scatter",
            series=[{"name": "S1", "points": [
                [1, 2], [None, 3], [4], [5, "6"], [7, 8, 9], [True, 1], "10,11", [12.5, -3],
            ]}],
        )
        del slides[0]["elements"][0]["categories"]
        diags = lint(slides)
        assert all(d["rule"] == "chart-invalid-point" for d in diags)
        assert [d["message"].split(" is ")[0] for d in diags] == [
            f"scatter series[0] points[{j}]" for j in range(1, 7)
        ]

    def test_missing_series(self):
        diags = lint(self._base(series=[]))
        assert any(d["rule"] == "chart-missing-series" for d in diags)

    def test_non_dict_series_entry(self):
        diags = lint(self._base(series=["oops"]))
        assert any(d["rule"] == "chart-series-not-object" for d in diags)

    def test_series_values_mismatch(self):
        diags = lint(self._base(
            categories=["A", "B", "C"],
            series=[{"name": "S1", "values": [1, 2]}],
        ))
        assert any(d["rule"] == "chart-series-values-mismatch" for d in diags)

    def _rules(self, **overrides):
        return [d["rule"] for d in lint(self._base(**overrides))]

    def test_invalid_point_override_indexes_and_color(self):
        diags = lint(self._base(
            categories=["A", "B", "C"],
            series=[{
                "name": "s",
                "values": [1, 2, 3],
                "pointOverrides": {"5": {"color": "#FF0000"}, "x": {"color": "#00FF00"}, "0": {"color": "red"}},
            }],
        ))
        assert len(diags) == 3
        assert sum(d["rule"] == "chart-invalid-point-index" for d in diags) == 2
        assert sum(d["rule"] == "invalid-color" for d in diags) == 1

    def test_point_index_limit_without_categories_is_the_longest_series(self):
        slides = self._base(series=[{"name": "a", "values": [1, 2, 3]},
                                    {"name": "b", "values": [1], "pointOverrides": {"2": {"color": "#123456"},
                                                                                    "3": {"color": "#123456"}}}])
        del slides[0]["elements"][0]["categories"]
        assert [d["message"] for d in lint(slides)] == [
            "series 'b' pointOverrides index '3' is outside the 3 categories."]

    def test_scatter_point_index_limit_is_the_series_points(self):
        slides = self._base(chartType="scatter", series=[{"name": "s", "points": [[1, 2], [3, 4]],
                                                          "pointOverrides": {"2": {}}}])
        del slides[0]["elements"][0]["categories"]
        assert [d["rule"] for d in lint(slides)] == ["chart-invalid-point-index"]

    def test_gradient_stop_colours_are_checked(self):
        gradient = {"stops": [{"position": 0, "color": "#FF0000"}, {"position": 1, "color": "blue"}]}
        diags = lint(self._base(series=[{"name": "s", "values": [1, 2],
                                         "pointOverrides": {"1": {"gradient": gradient}}}]))
        assert [d["rule"] for d in diags] == ["invalid-color"]
        assert "stops[1].color" in diags[0]["message"]

    def test_valid_point_overrides(self):
        gradient = {"angle": 90, "stops": [{"position": 0, "color": "#FF0000"}, {"position": 1, "color": "#0000FF"}]}
        assert lint(self._base(
            categories=["A", "B", "C"],
            series=[{
                "name": "S1",
                "values": [1, 2, 3],
                "pointOverrides": {"2": {"color": "#123456"}, "0": {"gradient": gradient}, "1": {}},
            }],
        )) == []

    def test_holeSize_on_a_bar_has_no_effect(self):
        assert self._rules(holeSize=50) == ["chart-field-no-effect"]

    def test_holeSize_donut_ok(self):
        assert self._rules(chartType="donut", holeSize=50) == []

    def test_stacked_on_a_pie_has_no_effect(self):
        assert self._rules(chartType="pie", stacked=True) == ["chart-field-no-effect"]

    def test_stacked_bar_ok(self):
        assert self._rules(stacked=True) == []

    def test_no_kind_dependent_check_without_a_valid_chartType(self):
        assert self._rules(chartType="funnel", holeSize=50, stacked=True) == ["chart-invalid-chartType"]
        slides = self._base(holeSize="big")
        del slides[0]["elements"][0]["chartType"]
        assert [d["rule"] for d in lint(slides)] == ["chart-missing-chartType"]

    def test_the_old_rule_names_are_gone(self):
        from sdpm.engine.schema import lint_chart
        source = Path(lint_chart.__file__).read_text()
        assert "chart-holeSize-wrong-type" not in source and "chart-stacked-wrong-type" not in source


# --- Stage 1a of the shared chart model -------------------------------------------

def _chart_elem(chart_type="bar", **props):
    elem = {"type": "chart", "chartType": chart_type, "x": 0, "y": 0, "width": 800, "height": 400}
    if chart_type == "scatter":
        elem["series"] = [{"name": "s", "points": [[1, 2], [3, 4]]}]
    else:
        elem["categories"] = ["A", "B"]
        elem["series"] = [{"name": "s", "values": [1, 2]}, {"name": "t", "values": [2, 1]}]
    elem.update(props)
    return elem


def _chart_diags(elem) -> list[dict]:
    return lint([{"elements": [elem]}])


def _chart_rules(chart_type="bar", **props) -> list[str]:
    return [d["rule"] for d in _chart_diags(_chart_elem(chart_type, **props))]


_NEW_RULES = {"chart-field-no-effect", "chart-renamed-field", "chart-unknown-field", "chart-invalid-value"}


class TestChartFieldNoEffect:
    @pytest.mark.parametrize("chart_type, props", [
        ("line", {"stacked": True}),
        ("pie", {"horizontal": True}),
        ("bar", {"smooth": True}),
        ("bar", {"holeSize": 50}),
        ("line", {"gapWidth": 80}),
        ("pie", {"xAxis": {"min": 0}}),
        ("bar", {"marker": {"size": 8}}),
        ("bar", {"lineWidth": 2.5}),
        ("area", {"dashStyle": "solid"}),
        ("scatter", {"categories": ["A", "B"]}),
        ("bar", {"dataLabels": {"content": ["percent"]}}),
        ("scatter", {"dataLabels": {"content": ["category"]}}),
        ("radar", {"yAxis": {"title": "Score"}}),
        ("pie", {"series": [{"name": "s", "values": [1, 2], "legend": False}]}),
        ("bar", {"series": [{"name": "s", "values": [1, 2], "marker": {"shape": "diamond"}}]}),
        ("scatter", {"series": [{"name": "s", "points": [[1, 2]], "lineWidth": 3}]}),
        ("scatter", {"series": [{"name": "s", "points": [[1, 2]], "dashStyle": "dash"}]}),
        ("bar", {"series": [{"name": "s", "values": [1, 2], "pointOverrides": {"0": {"marker": {"size": 9}}}}]}),
        ("area", {"series": [{"name": "s", "values": [1, 2], "pointOverrides": {"0": {"color": "#FF0000"}}}]}),
        ("bar", {"xAxis": {"min": 0}}),
        ("radar", {"xAxis": {"gridlines": True}}),
        ("radar", {"xAxis": {"line": "none"}}),
    ])
    def test_fires(self, chart_type, props):
        assert _chart_rules(chart_type, **props) == ["chart-field-no-effect"]

    @pytest.mark.parametrize("chart_type, props", [
        ("line", {"stacked": False}),
        ("bar", {"smooth": False}),
        ("scatter", {"dataLabels": False}),
        ("pie", {"xAxis": {}}),
        ("bar", {"marker": {}}),
        ("bar", {"holeSize": None}),
        ("radar", {"xAxis": {"gridlines": False}}),
        ("bar", {"stacked": True, "overlap": 100}),
        ("bar", {"stacked": True, "horizontal": True, "overlap": 100}),
        ("donut", {"holeSize": 50}),
        ("line", {"smooth": True, "marker": {"shape": "none"}, "lineWidth": 3, "dashStyle": "dash"}),
        ("bar", {"horizontal": True, "xAxis": {"min": 0, "max": 10, "majorUnit": 2}}),
        ("pie", {"dataLabels": {"content": ["percent", "category"]}}),
    ])
    def test_does_not_fire(self, chart_type, props):
        assert _chart_rules(chart_type, **props) == []

    @pytest.mark.parametrize("value", [0, 5, 50, 95, 10.5, -1])
    def test_bar_holeSize_any_number(self, value):
        assert _chart_rules("bar", holeSize=value) == ["chart-field-no-effect"]

    def test_bar_holeSize_big_is_no_effect_only(self):
        assert _chart_rules("bar", holeSize="big") == ["chart-field-no-effect"]

    def test_stacked_overlap_other_than_100(self):
        assert _chart_rules("bar", stacked=True, overlap=50) == ["chart-field-no-effect"]

    def test_a_container_is_reported_once(self):
        diags = _chart_diags(_chart_elem("pie", xAxis={"min": "x", "title": "T", "gridlines": True}))
        assert [d["rule"] for d in diags] == ["chart-field-no-effect"]
        assert "`xAxis`" in diags[0]["message"]

    def test_the_wrong_axis_names_the_value_axis(self):
        [diag] = _chart_diags(_chart_elem("bar", horizontal=True, yAxis={"min": 0}))
        assert diag["rule"] == "chart-field-no-effect"
        assert "`yAxis.min`" in diag["message"]
        assert "the value axis is `xAxis`" in diag["message"]
        [diag] = _chart_diags(_chart_elem("bar", xAxis={"max": 9}))
        assert "the value axis is `yAxis`" in diag["message"]

    def test_series_colour_on_a_pie(self):
        elem = _chart_elem("pie", series=[{"name": "s", "values": [1, 2], "color": "#FF0000"}])
        assert [d["rule"] for d in _chart_diags(elem)] == ["chart-field-no-effect"]

    @pytest.mark.parametrize("chart_type", ["line", "radar", "scatter"])
    def test_a_marker_point_colour_is_quiet(self, chart_type):
        values = {"points": [[1, 2], [3, 4]]} if chart_type == "scatter" else {"values": [1, 2]}
        elem = _chart_elem(chart_type, series=[{"name": "s", **values, "pointOverrides": {"0": {"color": "#FF0000"}}}])
        assert _chart_diags(elem) == []

    def test_gradient_and_colour_on_a_bar_point(self):
        gradient = {"stops": [{"position": 0, "color": "#FF0000"}, {"position": 1, "color": "#0000FF"}]}
        elem = _chart_elem(series=[{"name": "s", "values": [1, 2],
                                    "pointOverrides": {"1": {"color": "#00FF00", "gradient": gradient}}}])
        [diag] = _chart_diags(elem)
        assert diag["rule"] == "chart-field-no-effect"
        assert "`gradient` wins" in diag["message"]

    def test_nothing_inside_style_is_no_effect(self):
        style = {"gridlineColor": "#111111", "gridlineWidth": 1, "gridlineDash": "dot", "axisColor": "#222222",
                 "axisWidth": 1, "font": {"size": 12, "color": "#333333"}, "titleFont": {"size": 20},
                 "legendPosition": "right"}
        assert _chart_rules("pie", style=style) == []
        assert _chart_rules("bar", style=style) == []


class TestChartRenamedField:
    @pytest.mark.parametrize("props", [
        {"valueAxis": {"min": 0}},
        {"categoryAxis": {"tickMark": "none"}},
        {"markers": False},
        {"numberFormat": "General"},
        {"titleFontSize": 20, "title": "T"},
        {"titleFontColor": "#FF0000"},
        {"style": {"markerSize": 6}},
        {"style": {"lineWidth": 3}},
        {"style": {"gapWidth": 100}},
        {"style": {"fontColor": "#FF0000"}},
        {"style": {"fontSize": 12}},
        {"series": [{"name": "s", "values": [1, 2], "pointColors": {"1": "#FF0000"}}]},
        {"series": [{"name": "s", "values": [1, 2], "colors": ["#FF0000"]}]},
        {"series": [{"name": "s", "values": [1, 2], "_pointXml": {"0": "<c:spPr/>"}}]},
    ])
    def test_fires_and_names_the_rewrite(self, props):
        diags = _chart_diags(_chart_elem("bar", **props))
        assert [d["rule"] for d in diags] == ["chart-renamed-field"]
        assert "the build does not read the old name" in diags[0]["message"]

    def test_the_message_holds_the_rewritten_json(self):
        [diag] = _chart_diags(_chart_elem("pie", dataLabels=True, numberFormat="#,##0 GB"))
        assert '`dataLabels: {"content": ["value"], "numberFormat": "#,##0 GB"}`' in diag["message"]
        [diag] = _chart_diags(_chart_elem("bar", horizontal=True, valueAxis={"min": 0}))
        assert '`xAxis: {"min": 0}`' in diag["message"]

    def test_a_field_that_had_no_effect_is_removed(self):
        [diag] = _chart_diags(_chart_elem("area", numberFormat="General"))
        assert "remove it" in diag["message"]

    def test_the_new_names_are_quiet(self):
        assert _chart_rules("bar", yAxis={"min": 0}, dataLabels={"numberFormat": "0.0"},
                            style={"font": {"color": "#FF0000", "size": 12}, "titleFont": {"size": 20}}) == []


class TestChartUnknownField:
    @pytest.mark.parametrize("chart_type, props, where", [
        ("bar", {"xAxis": {"label": "Units"}}, "xAxis.label"),
        ("bar", {"yAxis": {"tickLabels": {"angle": 45}}}, "yAxis.tickLabels.angle"),
        ("bar", {"dataLabels": {"text": "x"}}, "dataLabels.text"),
        ("line", {"marker": {"color": "#FF0000"}}, "marker.color"),
        ("bar", {"style": {"legendFont": {"weight": 700}}}, "style.legendFont.weight"),
        ("bar", {"style": {"chartArea": {"border": "#000000"}}}, "style.chartArea.border"),
        ("bar", {"style": {"plotArea": {"gradient": {}}}}, "style.plotArea.gradient"),
        ("bar", {"style": {"font": {"underline": True}}}, "style.font.underline"),
        ("bar", {"style": {"titleFont": {"fontSize": 20}}}, "style.titleFont.fontSize"),
        ("bar", {"xAxis": {"titleFont": {"name": "Arial"}}}, "xAxis.titleFont.name"),
        ("bar", {"yAxis": {"tickLabels": {"font": {"weight": 1}}}}, "yAxis.tickLabels.font.weight"),
        ("bar", {"dataLabels": {"font": {"weight": 1}}}, "dataLabels.font.weight"),
        ("donut", {"centerLabel": [{"text": "42", "color": "#FF0000"}]}, "centerLabel[0].color"),
        ("donut", {"centerLabel": [{"text": "42", "font": {"weight": 1}}]}, "centerLabel[0].font.weight"),
        ("line", {"series": [{"name": "s", "values": [1, 2], "marker": {"border": 1}}]}, "series[0].marker.border"),
        ("bar", {"series": [{"name": "s", "values": [1, 2], "dataLabels": {"text": "x"}}]},
         "series[0].dataLabels.text"),
        ("bar", {"series": [{"name": "s", "values": [1, 2], "pointOverrides": {"0": {"dataLabel": {"leaderLines": False}}}}]},
         'series[0].pointOverrides["0"].dataLabel.leaderLines'),
        ("bar", {"series": [{"name": "s", "values": [1, 2], "fill": "#FF0000"}]}, "series[0].fill"),
        ("bar", {"series": [{"name": "s", "values": [1, 2], "pointOverrides": {"0": {"fill": "#FF0000"}}}]},
         'series[0].pointOverrides["0"].fill'),
    ])
    def test_fires(self, chart_type, props, where):
        diags = _chart_diags(_chart_elem(chart_type, **props))
        assert [d["rule"] for d in diags] == ["chart-unknown-field"]
        assert f"`{where}`" in diags[0]["message"]

    def test_the_message_lists_the_keys_of_the_place(self):
        [diag] = _chart_diags(_chart_elem(xAxis={"label": "T"}))
        assert "`title`, `min`, `max`, `majorUnit`, `gridlines`, `line`, `tickMark`" in diag["message"]

    def test_a_point_label_is_named_dataLabel(self):
        elem = _chart_elem(series=[{"name": "s", "values": [1, 2], "pointOverrides": {"0": {"dataLabels": True}}}])
        [diag] = _chart_diags(elem)
        assert diag["rule"] == "chart-unknown-field"
        assert '`series[0].pointOverrides["0"].dataLabels`' in diag["message"]
        assert "`dataLabel` (singular)" in diag["message"]

    def test_a_series_label_is_named_dataLabels(self):
        elem = _chart_elem(series=[{"name": "s", "values": [1, 2], "dataLabel": True}])
        [diag] = _chart_diags(elem)
        assert diag["rule"] == "chart-unknown-field"
        assert "its `dataLabels`" in diag["message"]

    def test_text_is_a_point_key_only(self):
        assert _chart_rules("bar", dataLabels={"text": "x"}) == ["chart-unknown-field"]
        elem = _chart_elem(series=[{"name": "s", "values": [1, 2], "pointOverrides": {"0": {"dataLabel": {"text": "x"}}}}])
        assert _chart_diags(elem) == []

    def test_underscore_and_old_keys_are_not_unknown(self):
        elem = _chart_elem(style={"_note": 1, "markerSize": 6},
                           series=[{"name": "s", "values": [1, 2], "_x": 1, "pointColors": {"0": "#FF0000"}}],
                           xAxis={"_y": 2})
        assert "chart-unknown-field" not in [d["rule"] for d in _chart_diags(elem)]

    def test_centerLabel_works_on_a_donut_only(self):
        assert _chart_rules("donut", centerLabel=[{"text": "42"}]) == []
        assert _chart_rules("bar", centerLabel=[{"text": "42"}]) == ["chart-field-no-effect"]


class TestChartInvalidValue:
    @pytest.mark.parametrize("chart_type, props", [
        ("bar", {"gapWidth": 900}),
        ("bar", {"gapWidth": "wide"}),
        ("bar", {"gapWidth": True}),
        ("bar", {"overlap": -200}),
        ("donut", {"holeSize": 0}),
        ("donut", {"holeSize": 5}),
        ("donut", {"holeSize": 95}),
        ("donut", {"holeSize": "big"}),
        ("donut", {"holeSize": 50.5}),
        ("line", {"lineWidth": 0}),
        ("radar", {"dashStyle": "lgDash"}),
        ("line", {"marker": {"shape": "auto"}}),
        ("line", {"marker": {"size": 8.5}}),
        ("line", {"marker": {"lineWidth": 0}}),
        ("line", {"marker": {"fill": 1}}),
        ("bar", {"xAxis": {"title": ""}}),
        ("scatter", {"yAxis": {"title": 5}}),
        ("bar", {"dataLabels": {"position": "bestFit"}}),
        ("bar", {"stacked": True, "dataLabels": {"position": "outsideEnd"}}),
        ("line", {"dataLabels": {"position": "insideEnd"}}),
        ("pie", {"dataLabels": {"position": "above"}}),
        ("scatter", {"dataLabels": {"content": ["x"]}}),
        ("bar", {"series": [{"name": "s", "values": [1, 2], "dataLabels": "yes"}]}),
        ("bar", {"series": [{"name": "s", "values": [1, 2], "legend": "no"}]}),
        ("line", {"series": [{"name": "s", "values": [1, 2], "lineWidth": 0}]}),
        ("radar", {"series": [{"name": "s", "values": [1, 2], "dashStyle": "sysDot"}]}),
        ("line", {"series": [{"name": "s", "values": [1, 2], "marker": {"shape": "picture"}}]}),
        ("bar", {"series": [{"name": "s", "values": [1, 2], "pointOverrides": {"0": {"dataLabel": {"text": ""}}}}]}),
        ("bar", {"series": [{"name": "s", "values": [1, 2],
                             "pointOverrides": {"0": {"dataLabel": {"position": "above"}}}}]}),
        ("line", {"series": [{"name": "s", "values": [1, 2], "pointOverrides": {"0": {"marker": {"size": 100}}}}]}),
        ("scatter", {"marker": "big"}),
        ("bar", {"yAxis": {"min": 10, "max": 10}}),
        ("bar", {"yAxis": {"min": "0"}}),
        ("bar", {"yAxis": {"majorUnit": 0}}),
        ("bar", {"yAxis": {"gridlines": "yes"}}),
        ("bar", {"xAxis": {"line": "dash"}}),
        ("bar", {"xAxis": {"tickMark": "out"}}),
        ("bar", {"xAxis": "none"}),
        ("bar", {"dataLabels": "yes"}),
        ("bar", {"dataLabels": {"content": []}}),
        ("bar", {"dataLabels": {"content": ["value", "value"]}}),
        ("bar", {"dataLabels": {"content": ["x"]}}),
        ("bar", {"dataLabels": {"numberFormat": ""}}),
        ("bar", {"series": [{"name": "s", "values": [1, 2], "pointOverrides": []}]}),
        ("bar", {"series": [{"name": "s", "values": [1, 2], "pointOverrides": {"0": "#FF0000"}}]}),
        ("bar", {"series": [{"name": "s", "values": [1, 2],
                             "pointOverrides": {"0": {"gradient": {"stops": [{"color": "#FF0000"}]}}}}]}),
    ])
    def test_fires(self, chart_type, props):
        assert _chart_rules(chart_type, **props) == ["chart-invalid-value"]

    @pytest.mark.parametrize("style", [
        {"gridlineColor": "grey"},
        {"axisColor": "#12345"},
        {"gridlineWidth": 0},
        {"gridlineWidth": 2000},
        {"axisWidth": True},
        {"gridlineDash": "dashed"},
        {"gridlineDash": "sysDot"},
        {"legendPosition": "middle"},
        {"font": "big"},
        {"font": {"size": 0}},
        {"titleFont": {"size": 5000}},
        "dark",
    ])
    def test_style_rows(self, style):
        assert _chart_rules("bar", style=style) == ["chart-invalid-value"]

    @pytest.mark.parametrize("key", ["font", "titleFont"])
    def test_style_text_colour(self, key):
        assert _chart_rules("bar", style={key: {"color": "red"}}) == ["invalid-color"]

    def test_style_is_checked_without_a_valid_chartType(self):
        assert _chart_rules("funnel", style={"gridlineDash": "dashed"}) == [
            "chart-invalid-chartType", "chart-invalid-value"]

    def test_a_field_with_no_effect_gets_no_value_check(self):
        assert _chart_rules("pie", gapWidth=900, xAxis={"min": "x"}, marker={"shape": "diamond"}) == [
            "chart-field-no-effect"] * 3

    @pytest.mark.parametrize("chart_type, props", [
        ("bar", {"gapWidth": 0}),
        ("bar", {"gapWidth": 500, "overlap": -100}),
        ("donut", {"holeSize": 10}),
        ("donut", {"holeSize": 90}),
        ("line", {"marker": {"shape": "none", "size": 72}, "lineWidth": 1584, "dashStyle": "long_dash_dot"}),
        ("scatter", {"xAxis": {"min": -1.5, "max": 2}, "yAxis": {"majorUnit": 0.5, "gridlines": False}}),
        ("bar", {"dataLabels": {"content": ["value", "category", "series"], "numberFormat": "#,##0"}}),
        ("bar", {"dataLabels": {"position": "outsideEnd"}, "xAxis": {"title": "Region"}, "yAxis": {"title": "売上\n(億円)"}}),
        ("line", {"marker": {"shape": "diamond", "fill": "none", "lineWidth": 2}}),
        ("scatter", {"marker": {"shape": "star", "fill": "#FFFFFF"}, "dataLabels": {"position": "above"}}),
        ("pie", {"dataLabels": {"position": "bestFit"}}),
    ])
    def test_does_not_fire(self, chart_type, props):
        assert _chart_rules(chart_type, **props) == []


def _series_chart(chart_type: str, series: dict, **props) -> dict:
    values = {"points": [[1, 2], [3, 4]]} if chart_type == "scatter" else {"values": [1, 2]}
    return _chart_elem(chart_type, series=[{"name": "s", **values, **series}], **props)


class TestChart1bLint:
    """§17 [1b]: the stage 1b fields."""

    @pytest.mark.parametrize("chart_type", ["donut", "area", "radar"])
    def test_position_where_no_position_applies_is_no_effect_only(self, chart_type):
        assert _chart_rules(chart_type, dataLabels={"position": "center"}) == ["chart-field-no-effect"]
        elem = _series_chart(chart_type, {"dataLabels": {"position": "center"}})
        assert [d["rule"] for d in _chart_diags(elem)] == ["chart-field-no-effect"]
        elem = _series_chart(chart_type, {"pointOverrides": {"0": {"dataLabel": {"position": "center"}}}})
        assert [d["rule"] for d in _chart_diags(elem)] == ["chart-field-no-effect"]

    def test_bar_best_fit_is_invalid_only(self):
        assert _chart_rules("bar", dataLabels={"position": "bestFit"}) == ["chart-invalid-value"]

    def test_a_pie_series_legend_true_is_quiet(self):
        assert _chart_diags(_series_chart("pie", {"legend": True})) == []

    def test_point_label_content_and_number_format_pass(self):
        elem = _series_chart("bar", {"dataLabels": True, "pointOverrides": {
            "0": {"dataLabel": {"content": ["category"]}}, "1": {"dataLabel": {"numberFormat": "0.0%"}}}})
        assert _chart_diags(elem) == []

    def test_hide_one_point_is_quiet(self):
        elem = _series_chart("scatter", {"dataLabels": True, "pointOverrides": {"1": {"dataLabel": False}}})
        assert _chart_diags(elem) == []

    def test_scatter_content(self):
        assert _chart_rules("scatter", dataLabels={"content": ["category"]}) == ["chart-field-no-effect"]
        assert _chart_rules("scatter", dataLabels={"content": ["x"]}) == ["chart-invalid-value"]
        assert _chart_rules("scatter", dataLabels={"content": ["value", "series"]}) == []

    @pytest.mark.parametrize("override", [{"color": "#FF0000"}, {"marker": {"size": 12}}, {"marker": {"fill": "none"}}])
    def test_a_point_on_a_hidden_marker_series(self, override):
        elem = _series_chart("line", {"marker": {"shape": "none"}, "pointOverrides": {"0": override}})
        diags = _chart_diags(elem)
        assert [d["rule"] for d in diags] == ["chart-field-no-effect"]
        assert "marker has the shape `none`" in diags[0]["message"]

    def test_a_point_that_draws_its_own_marker_is_quiet(self):
        elem = _series_chart("line", {"marker": {"shape": "none"}, "pointOverrides": {
            "0": {"color": "#FF0000", "marker": {"shape": "circle", "size": 12}}}})
        assert _chart_diags(elem) == []

    @pytest.mark.parametrize("chart_type", ["line", "radar", "scatter"])
    def test_a_hidden_marker_inherited_from_the_chart(self, chart_type):
        elem = _series_chart(chart_type, {"pointOverrides": {"0": {"color": "#FF0000", "marker": {"size": 12}}}},
                             marker={"shape": "none"})
        assert [d["rule"] for d in _chart_diags(elem)] == ["chart-field-no-effect"] * 2
        elem["series"][0]["pointOverrides"]["0"]["marker"]["shape"] = "diamond"
        assert _chart_diags(elem) == []

    def test_a_point_that_hides_its_marker_is_quiet(self):
        assert _chart_diags(_series_chart("line", {"pointOverrides": {"0": {"marker": {"shape": "none"}}}})) == []

    def test_the_visitors_vs_ticket_chart_lints_clean(self):
        elem = {"type": "chart", "x": 192, "y": 216, "width": 1536, "height": 700, **_VISITORS_VS_TICKET}
        assert _chart_diags(elem) == []

    def test_marker_fill_colour(self):
        assert _chart_rules("line", marker={"fill": "red"}) == ["invalid-color"]
        assert _chart_rules("line", marker={"fill": "#12345"}) == ["invalid-color"]



class TestChart1bTextFrameLint:
    """§8 / §9 [1b]: text objects, tick labels, label boxes, frame, borders, centre label."""

    @pytest.mark.parametrize("chart_type, props", [
        ("bar", {"style": {"font": {"size": 0}}}),
        ("bar", {"style": {"titleFont": {"bold": "yes"}}}),
        ("bar", {"style": {"legendFont": {"italic": 1}}}),
        ("bar", {"style": {"font": {"family": ""}}}),
        ("bar", {"style": {"titlePosition": "left"}}),
        ("bar", {"style": {"chartArea": {"opacity": 2}}}),
        ("bar", {"style": {"plotArea": {"lineWidth": 0}}}),
        ("bar", {"style": {"chartArea": {"dashStyle": "dashed"}}}),
        ("bar", {"style": {"chartArea": "grey"}}),
        ("bar", {"xAxis": {"title": "X", "titleFont": {"size": 5000}}}),
        ("bar", {"xAxis": {"tickLabels": {"rotation": 120}}}),
        ("bar", {"xAxis": {"tickLabels": {"rotation": 45.5}}}),
        ("bar", {"yAxis": {"tickLabels": {"position": "outside"}}}),
        ("bar", {"yAxis": {"tickLabels": {"numberFormat": ""}}}),
        ("bar", {"yAxis": {"tickLabels": "none"}}),
        ("bar", {"dataLabels": {"separator": "x" * 33}}),
        ("bar", {"dataLabels": {"opacity": -1}}),
        ("bar", {"dataLabels": {"font": {"bold": "no"}}}),
        ("pie", {"dataLabels": {"leaderLines": "no"}}),
        ("donut", {"centerLabel": []}),
        ("donut", {"centerLabel": [{"text": str(i)} for i in range(5)]}),
        ("donut", {"centerLabel": [{"text": ""}]}),
        ("donut", {"centerLabel": ["42"]}),
        ("donut", {"centerLabel": "42"}),
        ("line", {"series": [{"name": "s", "values": [1, 2], "line": "#FF0000"}]}),
        ("bar", {"series": [{"name": "s", "values": [1, 2], "opacity": 1.5}]}),
        ("bar", {"series": [{"name": "s", "values": [1, 2], "line": 1}]}),
        ("pie", {"series": [{"name": "s", "values": [1, 2], "pointOverrides": {"0": {"explosion": 500}}}]}),
        ("pie", {"series": [{"name": "s", "values": [1, 2], "pointOverrides": {"0": {"explosion": True}}}]}),
        ("bar", {"series": [{"name": "s", "values": [1, 2], "pointOverrides": {"0": {"lineWidth": 2000}}}]}),
        ("bar", {"series": [{"name": "s", "values": [1, 2], "pointOverrides": {"0": {"opacity": "half"}}}]}),
    ])
    def test_invalid_value(self, chart_type, props):
        assert _chart_rules(chart_type, **props) == ["chart-invalid-value"]

    @pytest.mark.parametrize("chart_type, props", [
        ("bar", {"style": {"font": {"color": "red"}}}),
        ("bar", {"style": {"chartArea": {"fill": "white"}}}),
        ("bar", {"style": {"plotArea": {"line": "#12345"}}}),
        ("bar", {"dataLabels": {"fill": "grey"}}),
        ("bar", {"yAxis": {"tickLabels": {"font": {"color": "blue"}}}}),
        ("donut", {"centerLabel": [{"text": "42", "font": {"color": "navy"}}]}),
        ("bar", {"series": [{"name": "s", "values": [1, 2], "line": "black"}]}),
        ("bar", {"series": [{"name": "s", "values": [1, 2], "pointOverrides": {"0": {"line": "black"}}}]}),
    ])
    def test_invalid_color(self, chart_type, props):
        assert _chart_rules(chart_type, **props) == ["invalid-color"]

    @pytest.mark.parametrize("chart_type, props", [
        ("bar", {"centerLabel": [{"text": "42"}]}),
        ("scatter", {"series": [{"name": "s", "points": [[1, 2]], "line": "none"}]}),
        ("scatter", {"series": [{"name": "s", "points": [[1, 2]], "line": "#FF0000"}]}),
        ("bar", {"dataLabels": {"leaderLines": False}}),
        ("donut", {"dataLabels": {"leaderLines": False}}),
        ("radar", {"xAxis": {"titleFont": {"size": 12}}}),
        ("radar", {"xAxis": {"tickLabels": {"rotation": 45}}}),
        ("bar", {"xAxis": {"tickLabels": {"numberFormat": "0.0"}}}),
        ("pie", {"yAxis": {"tickLabels": {"font": {"size": 12}}}}),
        ("area", {"series": [{"name": "s", "values": [1, 2], "pointOverrides": {"0": {"opacity": 0.5}}}]}),
        ("line", {"series": [{"name": "s", "values": [1, 2], "pointOverrides": {"0": {"lineWidth": 2}}}]}),
        ("bar", {"series": [{"name": "s", "values": [1, 2], "pointOverrides": {"0": {"explosion": 10}}}]}),
        ("bar", {"lineWidth": 3}),
        # §8 condition 3: a label box border without its colour
        ("bar", {"dataLabels": {"lineWidth": 2}}),
        ("bar", {"dataLabels": {"line": "none", "dashStyle": "dash"}}),
        ("bar", {"series": [{"name": "s", "values": [1, 2], "dataLabels": {"lineWidth": 2}}]}),
        ("bar", {"series": [{"name": "s", "values": [1, 2],
                             "pointOverrides": {"0": {"dataLabel": {"dashStyle": "dash"}}}}]}),
    ])
    def test_no_effect(self, chart_type, props):
        assert _chart_rules(chart_type, **props) == ["chart-field-no-effect"]

    @pytest.mark.parametrize("props", [
        {"dataLabels": {"lineWidth": 2},
         "series": [{"name": "s", "values": [1, 2], "dataLabels": {"line": "#333333"}}]},
        {"dataLabels": {"dashStyle": "dash"},
         "series": [{"name": "s", "values": [1, 2], "pointOverrides": {"1": {"dataLabel": {"line": "#333333"}}}}]},
        {"series": [{"name": "s", "values": [1, 2], "dataLabels": {"lineWidth": 2},
                     "pointOverrides": {"0": {"dataLabel": {"line": "#333333"}}}}]},
    ])
    def test_condition_3_counts_a_line_set_lower_down(self, props):
        """A border width or dash is drawn where a lower level sets the box ``line``."""
        assert _chart_rules("bar", **props) == []

    def test_condition_3_lower_line_none_still_reports(self):
        assert _chart_rules("bar", dataLabels={"lineWidth": 2},
                            series=[{"name": "s", "values": [1, 2], "dataLabels": {"line": "none"}}]) == [
            "chart-field-no-effect"]

    def test_condition_3_reports_each_key(self):
        assert _chart_rules("bar", dataLabels={"lineWidth": 2, "dashStyle": "dash"}) == ["chart-field-no-effect"] * 2

    @pytest.mark.parametrize("chart_type, props", [
        ("bar", {"style": {"font": {"size": 12, "color": "#FF0000", "bold": True, "italic": False,
                                    "family": "Arial"}, "titleFont": {}, "legendFont": {"family": "Meiryo"},
                           "titlePosition": "topLeft", "chartArea": {"fill": "none", "line": "#000000"},
                           "plotArea": {"lineWidth": 2}}}),
        ("bar", {"xAxis": {"title": "X", "titleFont": {"bold": True}, "tickLabels": {"rotation": -45}},
                 "yAxis": {"tickLabels": {"numberFormat": "0%", "position": "none", "font": {}}}}),
        ("bar", {"horizontal": True, "xAxis": {"tickLabels": {"numberFormat": "0%"}}}),
        ("radar", {"xAxis": {"tickLabels": {"font": {"size": 9}, "position": "nextTo"}}}),
        ("pie", {"dataLabels": {"leaderLines": False, "separator": "\n", "font": {"bold": True}}}),
        ("bar", {"dataLabels": {"line": "#808080", "lineWidth": 0.75, "fill": "#FFFFFF", "opacity": 0.8}}),
        ("bar", {"dataLabels": {"line": "#808080"},
                 "series": [{"name": "s", "values": [1, 2], "dataLabels": {"lineWidth": 2},
                             "pointOverrides": {"0": {"dataLabel": {"dashStyle": "dash"}}}}]}),
        ("donut", {"centerLabel": [{"text": "¥12.4B", "font": {"size": 40, "bold": True}}, {"text": "total"}]}),
        ("line", {"series": [{"name": "s", "values": [1, 2], "line": "none", "opacity": 0.5,
                              "pointOverrides": {"0": {"opacity": 1}}}]}),
        ("bar", {"series": [{"name": "s", "values": [1, 2], "line": "#FFFFFF", "lineWidth": 2, "opacity": 0,
                             "pointOverrides": {"0": {"line": "none", "dashStyle": "dash", "opacity": 0.5}}}]}),
        ("donut", {"series": [{"name": "s", "values": [1, 2], "line": "#FFFFFF", "lineWidth": 2,
                               "pointOverrides": {"0": {"explosion": 8, "lineWidth": 3}}}]}),
        ("bar", {"series": [{"name": "s", "values": [1, 2], "pointOverrides": {"0": {"explosion": 0}}}]}),
        ("area", {"series": [{"name": "s", "values": [1, 2], "pointOverrides": {"0": {"opacity": 1}}}]}),
        ("bar", {"dataLabels": {"leaderLines": True}}),
    ])
    def test_does_not_fire(self, chart_type, props):
        assert _chart_rules(chart_type, **props) == []

    def test_a_restored_chart_gets_none_of_the_model_rules(self):
        elem = _chart_elem("bar", centerLabel=[{"text": "x"}], style={"font": {"bold": "yes"}},
                           _chartXml="<c:chartSpace/>")
        elem["_chartFingerprint"] = chart_fingerprint(elem)
        assert _chart_diags(elem) == []


_VISITORS_VS_TICKET = {
    "chartType": "scatter", "legend": True, "marker": {"size": 10},
    "xAxis": {"title": "Visitors per day", "min": 0, "max": 350, "majorUnit": 50},
    "yAxis": {"title": "Ticket price (k JPY)", "min": 0, "max": 8, "majorUnit": 2},
    "series": [
        {"name": "Urban", "color": "#FF9900", "marker": {"shape": "circle"},
         "points": [[120, 3.2], [150, 3.8], [90, 2.9], [300, 6.5], [130, 3.5]],
         "pointOverrides": {"3": {"dataLabel": {"text": "Shibuya", "position": "right"}}}},
        {"name": "Rural mean", "color": "#2E7D32", "legend": False,
         "marker": {"shape": "circle", "size": 22, "fill": "none"},
         "dataLabels": {"content": ["series"], "position": "above"}, "points": [[27.5, 2.13]]},
    ],
}


def _v15_charts() -> list[dict]:
    """What the converter before stage 1a wrote (V15), with a hand-written ``style.markerSize``."""
    cases = [
        {"chartType": "bar", "categories": ["a", "b", "c"], "categoryAxis": {"gridlines": False},
         "numberFormat": "#,##0", "dataLabels": True, "legend": False, "gapWidth": 80, "overlap": -10,
         "series": [{"name": "s", "values": [1, 2, 3], "color": "#4F81BD", "pointColors": {"1": "#FF0000"}}]},
        {"chartType": "pie", "categories": ["a", "b", "c"], "numberFormat": "0%", "dataLabels": True,
         "legend": True, "series": [{"name": "s", "values": [1, 2, 3],
                                     "pointColors": {"0": "#4F81BD", "1": "#C0504D", "2": "#9BBB59"}}]},
        {"chartType": "line", "categories": ["a", "b", "c"], "categoryAxis": {"gridlines": False},
         "markers": False, "legend": True, "style": {"markerSize": 6, "lineWidth": 1.5},
         "series": [{"name": "s", "values": [1, 2, 3], "color": "#4F81BD"},
                    {"name": "t", "values": [3, 2, 1], "color": "#C0504D"}]},
        {"chartType": "area", "categories": ["a", "b", "c"], "categoryAxis": {"gridlines": False},
         "numberFormat": "General", "legend": True,
         "series": [{"name": "s", "values": [1, 2, 3], "color": "#4F81BD", "pointColors": {"0": "#00FF00"}}]},
        {"chartType": "scatter", "valueAxis": {"max": 10.0, "min": 0.0},
         "categoryAxis": {"gridlines": False, "tickMark": "none"}, "legend": True, "style": {"markerSize": 6},
         "series": [{"name": "s", "points": [[1, 2], [3, 4]], "color": "#4F81BD"}]},
    ]
    out = []
    for case in cases:
        elem = {"type": "chart", "x": 100, "y": 100, "width": 800, "height": 500, **case,
                "_chartFontSize": 1200, "_chartXml": "<c:chartSpace/>"}
        elem["_chartFingerprint"] = chart_fingerprint(elem)
        out.append(elem)
    return out


def _chart_rule_names(elem) -> list[str]:
    return [d["rule"] for d in _chart_diags(elem) if d["rule"].startswith("chart-") or d["rule"] == "invalid-color"]


class TestRestoredChart:
    @pytest.mark.parametrize("index", range(5))
    def test_an_unedited_old_import_is_silent(self, index):
        assert _chart_rule_names(_v15_charts()[index]) == []

    @pytest.mark.parametrize("index", range(5))
    def test_an_edited_old_import_names_the_renames(self, index):
        elem = _v15_charts()[index]
        series = elem["series"][0]
        if "points" in series:
            series["points"][0] = [1, 3]
        else:
            series["values"][0] = 9
        rules = _chart_rule_names(elem)
        assert "chart-renamed-field" in rules
        assert "chart-unknown-field" not in rules

    def test_a_restored_chart_keeps_the_existing_rules(self):
        elem = _v15_charts()[0]
        del elem["x"]
        elem["series"][0]["pointOverrides"] = {"7": {"color": "red"}}
        elem["_chartFingerprint"] = chart_fingerprint(elem)
        rules = [d["rule"] for d in _chart_diags(elem)]
        assert sorted(rules) == ["chart-invalid-point-index", "chart-missing-x", "invalid-color"]

    def test_a_restored_chart_gets_no_model_rule(self):
        elem = _chart_elem("bar", holeSize="big", valueAxis={"min": 0}, xAxis={"label": "T"}, gapWidth=900,
                           _chartXml="<c:chartSpace/>")
        elem["_chartFingerprint"] = chart_fingerprint(elem)
        assert not {d["rule"] for d in _chart_diags(elem)} & _NEW_RULES
        elem["_chartRebuildable"] = False
        elem["gapWidth"] = 901  # edited, but only _chartXml can rebuild it
        assert [d["rule"] for d in _chart_diags(elem)] == ["chart-edit-ignored"]
        del elem["_chartXml"]
        assert {d["rule"] for d in _chart_diags(elem)} == _NEW_RULES


# ===================================================================
# table
# ===================================================================

class TestLintTable:
    def _base(self, **overrides):
        elem = {
            "type": "table", "x": 0, "y": 0, "width": 800, "height": 200,
            "headers": ["A", "B", "C"],
            "rows": [["1", "2", "3"], ["4", "5", "6"]],
        }
        elem.update(overrides)
        return [{"elements": [elem]}]

    def test_valid(self):
        assert lint(self._base()) == []

    def test_missing_headers(self):
        slides = self._base()
        del slides[0]["elements"][0]["headers"]
        diags = lint(slides)
        assert any(d["rule"] == "table-missing-headers" for d in diags)

    def test_missing_rows(self):
        slides = self._base()
        del slides[0]["elements"][0]["rows"]
        diags = lint(slides)
        assert any(d["rule"] == "table-missing-rows" for d in diags)

    def test_colWidths_mismatch(self):
        diags = lint(self._base(colWidths=[100, 200]))
        assert any(d["rule"] == "table-column-count-mismatch" for d in diags)

    def test_row_column_mismatch(self):
        diags = lint(self._base(rows=[["1", "2"]]))
        assert any(d["rule"] == "table-column-count-mismatch" for d in diags)


# ===================================================================
# freeform
# ===================================================================

class TestLintFreeform:
    def test_valid(self):
        assert lint([{"elements": [
            {"type": "freeform", "x": 0, "y": 0, "width": 100, "height": 100,
             "path": [{"cmd": "M", "x": 0, "y": 0}, {"cmd": "L", "x": 100, "y": 100}]}
        ]}]) == []

    def test_missing_path(self):
        diags = lint([{"elements": [
            {"type": "freeform", "x": 0, "y": 0, "width": 100, "height": 100}
        ]}])
        assert any(d["rule"] == "freeform-missing-path" for d in diags)

    def test_no_moveTo(self):
        diags = lint([{"elements": [
            {"type": "freeform", "x": 0, "y": 0, "width": 100, "height": 100,
             "path": [{"cmd": "L", "x": 100, "y": 100}]}
        ]}])
        assert any(d["rule"] == "freeform-no-moveTo" for d in diags)

    def test_non_dict_path_entry(self):
        diags = lint([{"elements": [
            {"type": "freeform", "x": 0, "y": 0, "width": 100, "height": 100,
             "path": ["M 0 0"]}
        ]}])
        assert any(d["rule"] == "freeform-invalid-cmd" for d in diags)

    def test_invalid_cmd(self):
        diags = lint([{"elements": [
            {"type": "freeform", "x": 0, "y": 0, "width": 100, "height": 100,
             "path": [{"cmd": "M", "x": 0, "y": 0}, {"cmd": "X", "x": 50, "y": 50}]}
        ]}])
        assert any(d["rule"] == "freeform-invalid-cmd" for d in diags)

    def test_customGeometry_ok(self):
        diags = lint([{"elements": [
            {"type": "freeform", "x": 0, "y": 0, "width": 100, "height": 100,
             "customGeometry": "<xml/>"}
        ]}])
        assert not any(d["rule"] == "freeform-missing-path" for d in diags)


# ===================================================================
# include
# ===================================================================

class TestLintInclude:
    def test_valid(self):
        assert lint([{"elements": [{"type": "include", "src": "arch.json"}]}]) == []

    def test_missing_src(self):
        diags = lint([{"elements": [{"type": "include"}]}])
        assert any(d["rule"] == "include-missing-src" for d in diags)


# ===================================================================
# video
# ===================================================================

class TestLintVideo:
    def test_valid(self):
        assert lint([{"elements": [
            {"type": "video", "src": "demo.mp4", "x": 0, "y": 0, "width": 800, "height": 450}
        ]}]) == []

    def test_missing_src(self):
        diags = lint([{"elements": [
            {"type": "video", "x": 0, "y": 0, "width": 800, "height": 450}
        ]}])
        assert any(d["rule"] == "video-missing-src" for d in diags)


# ===================================================================
# Common checks
# ===================================================================

class TestLintCommon:
    def test_missing_type(self):
        diags = lint([{"elements": [{"x": 0, "y": 0}]}])
        assert any(d["rule"] == "missing-type" for d in diags)

    def test_invalid_opacity(self):
        diags = lint([{"elements": [
            {"type": "shape", "shape": "rectangle", "x": 0, "y": 0, "opacity": 1.5}
        ]}])
        assert any(d["rule"] == "invalid-opacity" for d in diags)

    def test_valid_opacity(self):
        diags = lint([{"elements": [
            {"type": "shape", "shape": "rectangle", "x": 0, "y": 0, "opacity": 0.5}
        ]}])
        assert not any(d["rule"] == "invalid-opacity" for d in diags)

    # fontSize
    def test_fontSize_integer_ok(self):
        assert lint([{"elements": [
            {"type": "textbox", "x": 0, "y": 0, "width": 100, "height": 40, "fontSize": 14}
        ]}]) == []

    def test_fontSize_10_5_ok(self):
        assert lint([{"elements": [
            {"type": "textbox", "x": 0, "y": 0, "width": 100, "height": 40, "fontSize": 10.5}
        ]}]) == []

    def test_fontSize_non_integer_float(self):
        diags = lint([{"elements": [
            {"type": "textbox", "x": 0, "y": 0, "width": 100, "height": 40, "fontSize": 11.5}
        ]}])
        assert any(d["rule"] == "invalid-fontSize" for d in diags)

    def test_fontSize_zero(self):
        diags = lint([{"elements": [
            {"type": "textbox", "x": 0, "y": 0, "width": 100, "height": 40, "fontSize": 0}
        ]}])
        assert any(d["rule"] == "invalid-fontSize" for d in diags)

    def test_fontSize_negative(self):
        diags = lint([{"elements": [
            {"type": "textbox", "x": 0, "y": 0, "width": 100, "height": 40, "fontSize": -12}
        ]}])
        assert any(d["rule"] == "invalid-fontSize" for d in diags)

    # color
    def test_invalid_color_short(self):
        diags = lint([{"elements": [
            {"type": "shape", "shape": "rectangle", "x": 0, "y": 0, "fill": "#FFF"}
        ]}])
        assert any(d["rule"] == "invalid-color" for d in diags)

    def test_valid_color(self):
        diags = lint([{"elements": [
            {"type": "shape", "shape": "rectangle", "x": 0, "y": 0, "fill": "#FF9900"}
        ]}])
        assert not any(d["rule"] == "invalid-color" for d in diags)

    def test_color_none_ok(self):
        diags = lint([{"elements": [
            {"type": "shape", "shape": "rectangle", "x": 0, "y": 0, "fill": "none"}
        ]}])
        assert not any(d["rule"] == "invalid-color" for d in diags)

    # align
    def test_invalid_align(self):
        diags = lint([{"elements": [
            {"type": "textbox", "x": 0, "y": 0, "width": 100, "height": 40, "align": "justify"}
        ]}])
        assert any(d["rule"] == "invalid-align" for d in diags)

    def test_invalid_verticalAlign(self):
        diags = lint([{"elements": [
            {"type": "shape", "shape": "rectangle", "x": 0, "y": 0, "verticalAlign": "center"}
        ]}])
        assert any(d["rule"] == "invalid-verticalAlign" for d in diags)

    # textWarp
    def test_invalid_textWarp_preset(self):
        """A name outside ``ST_TextShapeType`` makes PowerPoint offer to repair
        the file, so it is worth catching before the deck is built."""
        diags = lint([{"elements": [
            {"type": "textbox", "x": 0, "y": 0, "width": 400, "height": 200,
             "textWarp": {"preset": "arch"}}
        ]}])
        assert any(d["rule"] == "invalid-textWarp" for d in diags)

    def test_a_real_warp_preset_is_not_flagged(self):
        diags = lint([{"elements": [
            {"type": "textbox", "x": 0, "y": 0, "width": 400, "height": 200,
             "textWarp": {"preset": "textArchUp", "adjustments": [0.5]}}
        ]}])
        assert not any(d["rule"] == "invalid-textWarp" for d in diags)

    # textOutline
    def test_invalid_textOutline(self):
        """The builder leaves such an outline out, which only the lint tells the author."""
        diags = lint([{"elements": [
            {"type": "textbox", "x": 0, "y": 0, "width": 400, "height": 200,
             "textOutline": {"color": "white", "width": 2}}
        ]}])
        (found,) = [d for d in diags if d["rule"] == "invalid-textOutline"]
        assert "color 'white'" in found["message"]

    def test_a_textOutline_the_builder_writes_is_not_flagged(self):
        diags = lint([{"elements": [
            {"type": "textbox", "x": 0, "y": 0, "width": 400, "height": 200,
             "textOutline": {"color": "#FFFFFF", "width": 1.5, "opacity": 0.8}}
        ]}])
        assert not any(d["rule"] == "invalid-textOutline" for d in diags)

    # out-of-bounds
    def test_out_of_bounds_x(self):
        diags = lint([{"elements": [
            {"type": "shape", "shape": "rectangle", "x": 1800, "y": 0, "width": 200, "height": 50}
        ]}])
        assert any(d["rule"] == "out-of-bounds" for d in diags)

    def test_height_not_checked(self):
        """Height OOB is not checked by lint — it is template-dependent and
        validated at generate time with real slide dimensions (R2/D2)."""
        diags = lint([{"elements": [
            {"type": "shape", "shape": "rectangle", "x": 0, "y": 1000, "width": 100, "height": 500}
        ]}])
        assert not any(d["rule"] == "out-of-bounds" for d in diags)

    def test_within_bounds(self):
        diags = lint([{"elements": [
            {"type": "shape", "shape": "rectangle", "x": 0, "y": 0, "width": 1920, "height": 1080}
        ]}])
        assert not any(d["rule"] == "out-of-bounds" for d in diags)

    def test_height_exceeds_4x3_no_warning(self):
        """A 4:3 canvas is 1920x1440 — elements beyond 1080 should NOT trigger
        out-of-bounds since lint is slide-size agnostic."""
        diags = lint([{"elements": [
            {"type": "shape", "shape": "rectangle", "x": 0, "y": 1100, "width": 800, "height": 300}
        ]}])
        assert not any(d["rule"] == "out-of-bounds" for d in diags)

    # presentation dict format
    def test_presentation_dict(self):
        diags = lint({"slides": [{"elements": [
            {"type": "line", "x": 80, "y": 350, "x2": 700, "y2": 350}
        ]}]})
        assert any(d["rule"] == "line-bbox-keys" for d in diags)

    def test_multiple_slides(self):
        diags = lint([
            {"elements": [{"type": "line", "x1": 0, "y1": 0, "x2": 10, "y2": 10}]},
            {"elements": [{"type": "line", "x": 0, "y": 0, "x2": 10, "y2": 10}]},
        ])
        assert len([d for d in diags if d["rule"] == "line-bbox-keys"]) == 1
        assert diags[0]["slide"] == 1

    def test_empty(self):
        assert lint([]) == []
        assert lint({"slides": []}) == []
