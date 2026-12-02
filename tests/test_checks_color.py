# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Tests for sdpm.engine.checks.color (inline colour token discipline, #135)."""

from __future__ import annotations

from sdpm.engine.checks.color import (
    check_inline_color_tokens,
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
