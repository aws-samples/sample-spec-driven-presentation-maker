# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Tests for sdpm.engine.schema.lint."""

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

    def test_invalid_point_colors_and_xml_indexes_and_color(self):
        diags = lint(self._base(
            categories=["A", "B", "C"],
            series=[{
                "name": "s",
                "values": [1, 2, 3],
                "pointColors": {"5": "#FF0000", "x": "#00FF00", "0": "red"},
            }],
        ))
        assert len(diags) == 3
        assert sum(d["rule"] == "chart-invalid-point-index" for d in diags) == 2
        assert sum(d["rule"] == "invalid-color" for d in diags) == 1

    def test_invalid_point_xml_indexes(self):
        diags = lint(self._base(
            categories=["A", "B", "C"],
            series=[{
                "name": "S1",
                "values": [1, 2, 3],
                "_pointXml": {"x": "<xml/>", "3": "<xml/>"},
            }],
        ))
        assert sum(d["rule"] == "chart-invalid-point-index" for d in diags) == 2

    def test_valid_point_metadata(self):
        assert lint(self._base(
            categories=["A", "B", "C"],
            series=[{
                "name": "S1",
                "values": [1, 2, 3],
                "pointColors": {"2": "#123456"},
                "_pointXml": {"0": "<xml/>"},
            }],
        )) == []

    def test_holeSize_wrong_type(self):
        diags = lint(self._base(chartType="bar", holeSize=50))
        assert any(d["rule"] == "chart-holeSize-wrong-type" for d in diags)

    def test_holeSize_donut_ok(self):
        diags = lint(self._base(chartType="donut", holeSize=50))
        assert not any(d["rule"] == "chart-holeSize-wrong-type" for d in diags)

    def test_stacked_wrong_type(self):
        diags = lint(self._base(chartType="pie", stacked=True))
        assert any(d["rule"] == "chart-stacked-wrong-type" for d in diags)

    def test_stacked_bar_ok(self):
        diags = lint(self._base(chartType="bar", stacked=True))
        assert not any(d["rule"] == "chart-stacked-wrong-type" for d in diags)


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
