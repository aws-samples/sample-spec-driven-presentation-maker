# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Tests for sdpm.engine.checks.color (colour token discipline, #135)."""

from __future__ import annotations

import pytest

from sdpm.engine.checks.color import (
    check_inline_color_tokens,
    check_json_color_tokens,
    parse_allowed_colors,
)

_ART_DIRECTION_HTML = """<!doctype html>
<html><head><style>
:root {
    --color-text: #161D26; /* ink */
    --color-bg: #ffffff;
    --accent: #FF9900;
    --accent-alias: var(--accent);  /* var refs are not colours */
    --accent-short: #f90;           /* 3-digit hex is not a token value here */
    /* --retired: #123456; */
    --fs-body: 16pt;
}
.card { --local: #ABCDEF; color: #000000; }
</style></head><body></body></html>
"""


def _project(tmp_path, html=_ART_DIRECTION_HTML):
    project = tmp_path / "proj"
    (project / "specs").mkdir(parents=True, exist_ok=True)
    (project / "specs" / "art-direction.html").write_text(html, encoding="utf-8")
    return project


def _run(tmp_path, text, *, nested=False, html=_ART_DIRECTION_HTML):
    el = {"type": "text", "text": text}
    if nested:
        el = {"type": "group", "elements": [el]}
    return check_inline_color_tokens({"slides": [{"elements": [el]}]}, _project(tmp_path, html))


class TestParseAllowedColors:
    def test_reads_root_hex_tokens_uppercased(self, tmp_path):
        art = _project(tmp_path) / "specs" / "art-direction.html"
        assert parse_allowed_colors(art) == {"#161D26", "#FFFFFF", "#FF9900"}

    def test_missing_file_returns_empty(self, tmp_path):
        assert parse_allowed_colors(tmp_path / "nope.html") == set()

    def test_no_color_tokens_returns_empty(self, tmp_path):
        p = tmp_path / "art.html"
        p.write_text(":root { --fs-body: 16pt; }", encoding="utf-8")
        assert parse_allowed_colors(p) == set()


class TestInlineColors:
    def test_allowed_color_passes(self, tmp_path):
        assert _run(tmp_path, "a {{#FF9900:orange}} b") == []

    def test_case_insensitive_match(self, tmp_path):
        assert _run(tmp_path, "{{#ff9900:orange}} {{#161d26:ink}}") == []

    def test_disallowed_color_reported_as_inline(self, tmp_path):
        joined = "\n".join(_run(tmp_path, "a {{#123456:x}}"))
        assert "#123456" in joined
        assert "page01 elements.[0].text:inline" in joined

    def test_mixed_attrs(self, tmp_path):
        joined = "\n".join(_run(tmp_path, "{{bold,#ABCDEF:x}}"))
        assert "#ABCDEF" in joined and ":inline" in joined

    def test_llm_style_leading_color_in_text(self, tmp_path):
        # {{bold:#112233:x}} is read by the builder as bold + #112233.
        joined = "\n".join(_run(tmp_path, "{{bold:#112233:x}}"))
        assert "#112233" in joined

    def test_nested_directive(self, tmp_path):
        joined = "\n".join(_run(tmp_path, "{{bold:{{#112233:X}}}}"))
        assert "#112233" in joined

    def test_nested_element_path(self, tmp_path):
        joined = "\n".join(_run(tmp_path, "{{#112233:x}}", nested=True))
        assert "elements.[0].elements.[0].text:inline" in joined

    def test_plain_text_with_hash_is_ignored(self, tmp_path):
        assert _run(tmp_path, "colour #123456 without a directive") == []

    def test_counts_and_samples_are_grouped_by_colour(self, tmp_path):
        text = " ".join(f"{{{{#112233:{i}}}}}" for i in range(5))
        warnings = _run(tmp_path, text)
        assert any("#112233 → 5 occurrence(s)" in w and "(+2 more)" in w for w in warnings)

    def test_skipped_without_art_direction(self, tmp_path):
        project = tmp_path / "bare"
        project.mkdir()
        data = {"slides": [{"elements": [{"type": "text", "text": "{{#123456:x}}"}]}]}
        assert check_inline_color_tokens(data, project) == []

    def test_skipped_when_style_has_no_color_tokens(self, tmp_path):
        html = ":root { --fs-body: 16pt; }"
        assert _run(tmp_path, "{{#123456:x}}", html=html) == []


def test_unclosed_root_blocks_do_not_make_the_parser_slow(tmp_path):
    import time

    path = tmp_path / "art-direction.html"
    path.write_text(":root { --a: #FF9900;\n" * 3000 + "x" * 200_000, encoding="utf-8")
    start = time.perf_counter()
    assert parse_allowed_colors(path) == set()
    assert time.perf_counter() - start < 2


class TestJsonColors:
    @pytest.mark.parametrize("key", [
        "background", "color", "fill", "defaultTextColor", "fontColor", "iconColor",
        "line", "defaultBackground", "axisColor", "gridlineColor", "fgColor", "bgColor",
    ])
    def test_solid_colour_keys(self, tmp_path, key):
        project = _project(tmp_path)
        data = {"slides": [{}, {"id": "intro", "elements": [{key: "#ff9900"}]}]}
        assert check_json_color_tokens(data, project) == []
        data["slides"][1]["elements"][0][key] = "#abcdef"
        warnings = check_json_color_tokens(data, project)
        assert warnings == [
            "JSON colour token discipline: allowed colours = [#161D26, #FF9900, #FFFFFF] "
            "(from specs/art-direction.html)",
            f"  #ABCDEF → 1 occurrence(s): page02(intro) elements.[0].{key}",
        ]

    def test_nested_group_and_table_style_paths(self, tmp_path):
        data = {"slides": [{"id": "intro", "elements": [
            {"type": "group", "elements": [{"type": "shape", "fill": "#abcdef"}]},
            {"type": "table", "style": {"header": {"background": "#ABCDEF"}}},
        ]}]}
        warnings = check_json_color_tokens(data, _project(tmp_path))
        assert warnings[1] == (
            "  #ABCDEF → 2 occurrence(s): page01(intro) elements.[0].elements.[0].fill, "
            "page01(intro) elements.[1].style.header.background"
        )

    def test_deck_defaults_and_slide_overrides(self, tmp_path):
        data = {
            "defaultTextColor": "#123456", "defaultBackground": "#ffffff",
            "slides": [{"defaultTextColor": "#abcdef", "background": "#123456"}],
        }
        warnings = check_json_color_tokens(data, _project(tmp_path))
        assert warnings[1:] == [
            "  #123456 → 2 occurrence(s): deck defaultTextColor, page01 background",
            "  #ABCDEF → 1 occurrence(s): page01 defaultTextColor",
        ]

    @pytest.mark.parametrize("value", [
        "accent1", "none", "var(--accent)", "rgb(0,0,0)", "#abc", "#abcdef00",
        "#abcdef extra", "linear-gradient(#abcdef, #123456)", 123, None,
        {"stops": [{"color": "#abcdef"}]},
    ])
    def test_non_solid_hex_values_are_ignored(self, tmp_path, value):
        data = {"slides": [{"elements": [{"fill": value}]}]}
        assert check_json_color_tokens(data, _project(tmp_path)) == []

    def test_gradients_and_unrelated_hex_strings_ignored(self, tmp_path):
        gradient = {"stops": [{"color": "#abcdef"}]}
        data = {"slides": [{"id": "#abcdef", "elements": [{
            "text": "#abcdef {{#abcdef:inline}}", "name": "#abcdef",
            "gradient": gradient, "lineGradient": gradient, "textGradient": gradient,
        }]}]}
        project = _project(tmp_path)
        assert check_json_color_tokens(data, project) == []
        assert "text:inline" in check_inline_color_tokens(data, project)[1]

    def test_shadow_colours_are_exempt_but_glow_is_checked(self, tmp_path):
        element = {"fill": "#ff9900", "shadow": {"color": "#000000"}}
        data = {"slides": [{"elements": [element]}]}
        project = _project(tmp_path)
        assert check_json_color_tokens(data, project) == []

        element["glow"] = {"color": "#000000"}
        assert check_json_color_tokens(data, project)[1:] == [
            "  #000000 → 1 occurrence(s): page01 elements.[0].glow.color",
        ]

    def test_json_and_inline_warnings_are_independent(self, tmp_path):
        data = {"slides": [{"elements": [{"fill": "#abcdef", "text": "{{#abcdef:x}}"}]}]}
        project = _project(tmp_path)
        assert check_json_color_tokens(data, project)[1].endswith("elements.[0].fill")
        assert check_inline_color_tokens(data, project)[1].endswith("elements.[0].text:inline")

    def test_grouped_warnings_limit_location_samples(self, tmp_path):
        data = {"slides": [{"elements": [{"fill": "#abcdef"}] * 5}]}
        warnings = check_json_color_tokens(data, _project(tmp_path))
        assert warnings[1] == (
            "  #ABCDEF → 5 occurrence(s): page01 elements.[0].fill, "
            "page01 elements.[1].fill, page01 elements.[2].fill (+2 more)"
        )

    def test_missing_style_or_no_tokens(self, tmp_path):
        data = {"slides": [{"background": "#abcdef"}]}
        assert check_json_color_tokens(data, tmp_path) == []
        assert check_json_color_tokens(data, _project(tmp_path, ":root { --fs-body: 16pt; }")) == []

    def test_legacy_json_path(self, tmp_path):
        project = _project(tmp_path)
        path = project / "presentation.json"
        path.write_text("{}", encoding="utf-8")
        warnings = check_json_color_tokens({"slides": [{"background": "#abcdef"}]}, path)
        assert "(from specs/art-direction.html)" in warnings[0]

    def test_build_config_emits_warnings_without_blocking(self, tmp_path, template_16x9):
        import json

        from sdpm.api import _resolve_config

        project = _project(tmp_path)
        (project / "deck.json").write_text(json.dumps({
            "template": str(template_16x9),
            "fonts": {"fullwidth": "Meiryo", "halfwidth": "Arial"},
            "defaultTextColor": "#ffffff",
        }), encoding="utf-8")
        (project / "specs" / "outline.md").write_text("- [intro] Intro\n", encoding="utf-8")
        (project / "slides").mkdir()
        (project / "slides" / "intro.json").write_text(json.dumps({
            "layout": "Blank", "background": "#abcdef", "elements": [],
        }), encoding="utf-8")
        config = _resolve_config(project)
        assert "  #ABCDEF → 1 occurrence(s): page01(intro) background" in config.warnings
