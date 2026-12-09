# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Tests for preview/measure.py — viewBox scaling (Phase 1-4)."""

from pathlib import Path

import pytest

from sdpm.engine.preview.measure import measure_from_svg


def _make_svg(vb_w: float, vb_h: float, rect_x: float, rect_y: float, rect_w: float, rect_h: float) -> str:
    """Create a minimal SVG with one text shape for measurement.

    viewBox is ``0 0 {vb_w} {vb_h}`` — LibreOffice uses EMU-scale values here.
    """
    return f"""\
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {vb_w} {vb_h}">
  <g class="Slide">
    <g class="Page"><!-- dummy slide 0 --></g>
  </g>
  <g class="Slide">
    <g class="Page">
      <g class="TextBox">
        <rect class="BoundingBox" x="{rect_x}" y="{rect_y}" width="{rect_w}" height="{rect_h}" />
        <text class="SVGTextShape">
          <tspan class="TextPosition">Hello</tspan>
        </text>
      </g>
    </g>
  </g>
</svg>"""


class TestViewBoxScaling:
    """Ensure measure uses width-based equal-aspect scale (not separate x/y)."""

    def test_16x9_scale_unchanged(self, tmp_path: Path):
        """16:9 viewBox: behaviour is identical to before the fix."""
        # 16:9 EMU viewBox: 25400 x 14287.5 (ratio preserving at 6350 emu/px)
        vb_w, vb_h = 25400.0, 14287.5
        # Shape at viewBox coords (2540, 1428.75) with size (5080, 2857.5)
        svg = _make_svg(vb_w, vb_h, 2540, 1428.75, 5080, 2857.5)
        svg_path = tmp_path / "test.svg"
        svg_path.write_text(svg)

        results = measure_from_svg(svg_path)
        assert 1 in results
        bbox = results[1][0]
        # scale = 1920 / 25400 ≈ 0.07559
        assert bbox.x_px == pytest.approx(192.0, abs=0.1)
        assert bbox.y_px == pytest.approx(108.0, abs=0.1)
        assert bbox.w_px == pytest.approx(384.0, abs=0.1)
        assert bbox.h_px == pytest.approx(216.0, abs=0.1)

    def test_4x3_not_compressed(self, tmp_path: Path):
        """4:3 viewBox: y/h must NOT be 0.75x compressed (the bug this fixes)."""
        # 4:3 EMU viewBox: 19050 x 14287.5 (9144000/480 x 6858000/480)
        vb_w, vb_h = 19050.0, 14287.5
        # Shape at viewBox center-ish: (9525, 7143.75) = half of each dimension
        svg = _make_svg(vb_w, vb_h, 9525.0, 7143.75, 1905.0, 1428.75)
        svg_path = tmp_path / "test.svg"
        svg_path.write_text(svg)

        results = measure_from_svg(svg_path)
        assert 1 in results
        bbox = results[1][0]
        # scale = 1920 / 19050 ≈ 0.10079
        # x_px = 9525 * 0.10079 = 960.0
        # y_px = 7143.75 * 0.10079 = 720.0 (NOT 540.0 which old code would give)
        # w_px = 1905 * 0.10079 = 192.0
        # h_px = 1428.75 * 0.10079 = 144.0 (NOT 108.0 which old code would give)
        assert bbox.x_px == pytest.approx(960.0, abs=0.1)
        assert bbox.y_px == pytest.approx(720.0, abs=0.1)
        assert bbox.w_px == pytest.approx(192.0, abs=0.1)
        assert bbox.h_px == pytest.approx(144.0, abs=0.1)

    def test_4x3_y_not_compressed_explicit(self, tmp_path: Path):
        """Explicit check: with old code (scale_y=1080/vb_h) the y would be 0.75x."""
        # 4:3: viewBox 19050 x 14287.5
        # A shape at y=14287.5 (bottom edge) should map to y=1440 (4:3 canvas height)
        # Old code would give: 14287.5 * (1080 / 14287.5) = 1080 (wrong, cuts 25%)
        # New code gives: 14287.5 * (1920 / 19050) = 1440 (correct)
        vb_w, vb_h = 19050.0, 14287.5
        svg = _make_svg(vb_w, vb_h, 0, 14287.5, 19050.0, 0)
        svg_path = tmp_path / "test.svg"
        svg_path.write_text(svg)

        results = measure_from_svg(svg_path)
        assert 1 in results
        bbox = results[1][0]
        # y_px should be 1440 (full 4:3 height), not 1080
        assert bbox.y_px == pytest.approx(1440.0, abs=0.1)


def _shape(x: int, y: int, w: int, h: int, text: str | None = None) -> str:
    """One shape as LibreOffice writes it: its own ``BoundingBox`` and, when it has any, its
    own text, a ``TextPosition`` per rendered line."""
    lines = "".join(f'<tspan class="TextPosition"><tspan>{line}</tspan></tspan>' for line in (text or "").split("|"))
    words = f'<text class="SVGTextShape"><tspan class="TextParagraph">{lines}</tspan></text>' if text else ""
    return (
        '<g class="com.sun.star.drawing.CustomShape"><g id="id1">'
        f'<rect class="BoundingBox" stroke="none" fill="none" x="{x}" y="{y}" width="{w}" height="{h}"/>'
        f"{words}</g></g>"
    )


def _group(*members: str) -> str:
    """A group: ``<g class="Group">`` around each member's own ``<g>``, a nested group included."""
    return '<g class="Group">' + "".join(members) + "</g>"


def _measure(tmp_path: Path, body: str) -> list[tuple]:
    """(x, y, w, h, lines, text) per row of one slide; the viewBox is 1920 units wide, so
    units are px."""
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1920 1080">'
        '<g class="Slide"><g class="Page"></g></g>'
        f'<g class="Slide"><g class="Page">{body}</g></g></svg>'
    )
    path = tmp_path / "t.svg"
    path.write_text(svg, encoding="utf-8")
    return [(b.x_px, b.y_px, b.w_px, b.h_px, b.lines, b.text_preview) for b in measure_from_svg(path).get(1, [])]


class TestGroup:
    """Every text in a group has a row, with the box of the shape it is written in. A group
    read as one shape gave one row: the first box in it with the first text in it."""

    def test_each_text_in_a_group_has_its_own_row_and_its_own_box(self, tmp_path: Path):
        panel = _group(
            _shape(100, 320, 600, 300),
            _shape(120, 340, 560, 50, "First text fits"),
            _shape(120, 420, 200, 192, "Second text|is far too|long for|its box"),
            _shape(120, 440, 560, 56, "Third text"),
        )
        bar = _group(_shape(100, 720, 32, 6), _shape(160, 698, 600, 50, "Label beside it"))
        assert _measure(tmp_path, panel + bar) == [
            (120.0, 340.0, 560.0, 50.0, 1, "First text fits"),
            (120.0, 420.0, 200.0, 192.0, 4, "Second textis far to"),
            (120.0, 440.0, 560.0, 56.0, 1, "Third text"),
            (160.0, 698.0, 600.0, 50.0, 1, "Label beside it"),
        ]

    def test_a_group_inside_a_group_is_measured(self, tmp_path: Path):
        body = _group(
            _shape(100, 320, 900, 500),
            _shape(120, 340, 400, 50, "Outer text"),
            _group(_shape(140, 460, 300, 120, "Inner one"), _shape(140, 620, 160, 288, "Inner two")),
        ) + _shape(1100, 470, 700, 65, "Beside the group")
        assert [row[5] for row in _measure(tmp_path, body)] == [
            "Outer text", "Inner one", "Inner two", "Beside the group"]

    def test_a_group_with_no_text_in_it_has_no_row(self, tmp_path: Path):
        assert _measure(tmp_path, _group(_shape(900, 320, 100, 100), _shape(1700, 620, 100, 100))) == []

    def test_a_flipped_group_is_measured_where_it_is_drawn(self, tmp_path: Path):
        # A group flipped left to right, kept as its own XML through an import and rebuilt.
        # LibreOffice writes its members in slide coordinates and no transform on the group:
        # the narrow text that sat at the left of the panel is at its right. Positions are
        # those of a real export, in px.
        body = _group(
            _shape(250, 470, 600, 300),
            _shape(270, 490, 560, 50, "First text fits"),
            _shape(630, 570, 200, 192, "Second text|is far too|long for|its box"),
            _shape(270, 590, 560, 56, "Third text"),
        )
        assert [(row[0], row[2]) for row in _measure(tmp_path, body)] == [
            (270.0, 560.0), (630.0, 200.0), (270.0, 560.0)]

