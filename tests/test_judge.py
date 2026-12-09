# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Tests for SVG-based layout judgments (sdpm.engine.preview.judge).

Fixtures are minimal SVG documents mirroring real LibreOffice 26.x export
structure (Slide/Page groups, TextPosition tspans with textLength,
BoundingBox rects, shadow groups, fill-opacity). Calibration against the
official component reference deck is a local-only
step recorded in the spec notes; these tests pin the judgment logic.
"""

import textwrap

import pytest

from sdpm.engine.preview.judge import JudgeIssue, contrast_ratio, judge_from_svg
from sdpm.engine.preview.measure import format_measure_report


def _svg_doc(slide_bodies: list[str], bg_fill: str = "rgb(10,22,40)") -> str:
    """Wrap per-slide Page content in a LibreOffice-like SVG document."""
    slides = '<g class="Slide"><g class="Page"></g></g>'  # dummy slide 0
    for body in slide_bodies:
        slides += f'<g class="Slide"><g class="Page">{body}</g></g>'
    return textwrap.dedent(f"""\
        <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 25400 19050">
         <defs class="SlideBackground">
          <g class="Background">
           <rect fill="{bg_fill}" x="0" y="0" width="25400" height="19050"/>
          </g>
         </defs>
        {slides}
        </svg>""")


def _text(preview: str, x: int, y: int, length: int, fs: int = 800,
          fill: str = "rgb(255,255,255)", lines: list | None = None) -> str:
    """A CustomShape group holding one text element (textbox-like)."""
    if lines is None:
        lines = [(x, y, length, preview)]
    spans = "".join(
        f'<tspan class="TextPosition" x="{lx}" y="{ly}">'
        f'<tspan font-size="{fs}px" textLength="{ll}" fill="{fill}">{lt}</tspan>'
        f"</tspan>"
        for lx, ly, ll, lt in lines
    )
    return (
        '<g class="com.sun.star.drawing.CustomShape"><g>'
        f'<rect class="BoundingBox" fill="none" x="{x}" y="{y - fs}" width="{length}" height="{fs * 2}"/>'
        f'<text class="SVGTextShape"><tspan class="TextParagraph">{spans}</tspan></text>'
        "</g></g>"
    )


def _shape_with_text(preview: str, fill: str, fx: int, fy: int, fw: int, fh: int,
                     tx: int, ty: int, tlen: int, fs: int = 800,
                     tfill: str = "rgb(255,255,255)", extra_path_attrs: str = "",
                     shadow: bool = False) -> str:
    """A CustomShape group with a fill path and a text element."""
    shadow_g = (
        '<g style="opacity: 0.349019607843137">'
        f'<rect x="{fx}" y="{fy}" width="{fw}" height="{fh}" fill="rgb(0,0,0)"/>'
        "</g>"
        if shadow else ""
    )
    d = f"M {fx},{fy} L {fx + fw},{fy} {fx + fw},{fy + fh} {fx},{fy + fh} Z"
    return (
        '<g class="com.sun.star.drawing.CustomShape"><g>'
        f'<rect class="BoundingBox" fill="none" x="{fx}" y="{fy}" width="{fw}" height="{fh}"/>'
        f"{shadow_g}"
        f'<path fill="{fill}" stroke="none" {extra_path_attrs} d="{d}"/>'
        f'<text class="SVGTextShape"><tspan class="TextParagraph">'
        f'<tspan class="TextPosition" x="{tx}" y="{ty}">'
        f'<tspan font-size="{fs}px" textLength="{tlen}" fill="{tfill}">{preview}</tspan>'
        f"</tspan></tspan></text>"
        "</g></g>"
    )


def _fill(fill: str, fx: int, fy: int, fw: int, fh: int) -> str:
    """A CustomShape group that is a filled shape and nothing else."""
    d = f"M {fx},{fy} L {fx + fw},{fy} {fx + fw},{fy + fh} {fx},{fy + fh} Z"
    return (
        '<g class="com.sun.star.drawing.CustomShape"><g>'
        f'<rect class="BoundingBox" fill="none" x="{fx}" y="{fy}" width="{fw}" height="{fh}"/>'
        f'<path fill="{fill}" stroke="none" d="{d}"/>'
        "</g></g>"
    )


def _group(*members: str) -> str:
    """What LibreOffice writes for a group: one ``<g class="Group">`` holding each member's own
    ``<g>``, a nested group included. The group has no box, text or fill of its own."""
    return '<g class="Group">' + "".join(members) + "</g>"


def _judge(svg_text: str, tmp_path):
    p = tmp_path / "t.svg"
    p.write_text(svg_text, encoding="utf-8")
    return judge_from_svg(p)


class TestCollision:
    def test_overlapping_texts_flagged(self, tmp_path):
        body = (
            _text("First long paragraph", 1000, 3000, 8000)
            + _text("Second colliding text", 1000, 3100, 8000)
        )
        res = _judge(_svg_doc([body]), tmp_path)
        assert 1 in res
        assert any(i.kind == "collision" for i in res[1])

    def test_separated_texts_clean(self, tmp_path):
        body = (
            _text("Title text", 1000, 3000, 8000)
            + _text("Body far below", 1000, 8000, 8000)
        )
        assert _judge(_svg_doc([body]), tmp_path) == {}

    def test_title_subtitle_adjacent_lines_clean(self, tmp_path):
        # Standard tight line spacing (subtitle baseline ~1.2x title fs below):
        # the loose em-box would intersect; tight cap-height bbox must not flag
        body = (
            _text("Title", 1000, 3000, 4000, fs=1000)
            + _text("Subtitle", 1000, 4050, 3000, fs=500)
        )
        assert _judge(_svg_doc([body]), tmp_path) == {}

    def test_duplicate_double_draw_clean(self, tmp_path):
        # Highlight pattern: identical string drawn twice at the same position
        body = (
            _text("Phase 2", 5000, 5000, 3000)
            + _text("Phase 2", 5000, 5000, 3000)
        )
        assert _judge(_svg_doc([body]), tmp_path) == {}

    def test_single_glyph_decoration_clean(self, tmp_path):
        # Quote glyph intentionally overlaying the testimonial text
        body = (
            _text("❝", 1000, 3000, 500)
            + _text("Customer testimonial", 1100, 3050, 8000)
        )
        assert _judge(_svg_doc([body]), tmp_path) == {}


class TestOverflow:
    def test_text_wider_than_shape_flagged(self, tmp_path):
        body = _shape_with_text(
            "Way too long", "rgb(68,136,204)",
            fx=5000, fy=5000, fw=2000, fh=1500,
            tx=4500, ty=6000, tlen=4000,
        )
        res = _judge(_svg_doc([body]), tmp_path)
        assert 1 in res
        assert any(i.kind == "overflow" for i in res[1])

    def test_text_inside_shape_clean(self, tmp_path):
        body = _shape_with_text(
            "Fits fine", "rgb(68,136,204)",
            fx=5000, fy=5000, fw=8000, fh=3000,
            tx=6000, ty=6800, tlen=4000,
        )
        assert _judge(_svg_doc([body]), tmp_path) == {}

    def test_plain_textbox_not_judged(self, tmp_path):
        # No fill path → nothing to overflow (textbox height is agent's business)
        body = _text("Standalone textbox with very long content", 1000, 3000, 20000)
        assert _judge(_svg_doc([body]), tmp_path) == {}


class TestContrast:
    def test_dark_on_dark_flagged(self, tmp_path):
        body = _shape_with_text(
            "Dark on dark", "rgb(17,17,17)",
            fx=2000, fy=2000, fw=15000, fh=6000,
            tx=3000, ty=5000, tlen=8000, tfill="rgb(34,34,34)",
        )
        res = _judge(_svg_doc([body]), tmp_path)
        assert 1 in res
        assert any(i.kind == "contrast" for i in res[1])

    def test_white_on_dark_clean(self, tmp_path):
        body = _shape_with_text(
            "Readable", "rgb(17,17,17)",
            fx=2000, fy=2000, fw=15000, fh=6000,
            tx=3000, ty=5000, tlen=8000, tfill="rgb(255,255,255)",
        )
        assert _judge(_svg_doc([body]), tmp_path) == {}

    def test_translucent_fill_composited(self, tmp_path):
        # white fill at 0.078 opacity over dark bg renders dark — white text
        # on it is readable, must NOT flag (translucent card pattern)
        body = _shape_with_text(
            "Card title", "rgb(255,255,255)",
            fx=2000, fy=2000, fw=15000, fh=6000,
            tx=3000, ty=5000, tlen=8000, tfill="rgb(255,255,255)",
            extra_path_attrs='fill-opacity="0.078"',
        )
        assert _judge(_svg_doc([body]), tmp_path) == {}

    def test_gradient_fill_skipped(self, tmp_path):
        d = "M 2000,2000 L 17000,2000 17000,8000 2000,8000 Z"
        body = (
            '<g class="com.sun.star.drawing.CustomShape"><g>'
            f'<path style="fill:url(#gradient1)" d="{d}"/>'
            '<text class="SVGTextShape"><tspan class="TextParagraph">'
            '<tspan class="TextPosition" x="3000" y="5000">'
            '<tspan font-size="800px" textLength="8000" fill="rgb(30,30,30)">On gradient</tspan>'
            "</tspan></tspan></text>"
            "</g></g>"
        )
        assert _judge(_svg_doc([body]), tmp_path) == {}

    def test_text_against_slide_background(self, tmp_path):
        # No underlying fill → judged against slide background (near-black)
        body = _text("Invisible", 1000, 3000, 8000, fill="rgb(12,24,42)")
        res = _judge(_svg_doc([body]), tmp_path)
        assert 1 in res
        assert res[1][0].kind == "contrast"

    def test_shadow_group_not_treated_as_fill(self, tmp_path):
        # The shadow rect is white-ish but sits in an opacity group; only the
        # real fill (dark) counts, so dark text on it must flag via real fill
        body = _shape_with_text(
            "Shadowed", "rgb(17,17,17)",
            fx=2000, fy=2000, fw=15000, fh=6000,
            tx=3000, ty=5000, tlen=8000, tfill="rgb(34,34,34)",
            shadow=True,
        )
        res = _judge(_svg_doc([body]), tmp_path)
        assert 1 in res
        assert any(i.kind == "contrast" for i in res[1])


DARK, LIGHT, WHITE = "rgb(35,46,61)", "rgb(242,243,243)", "rgb(255,255,255)"

#: Figures as lists of shapes in drawing order, each with a text that is wrong in it or none.
PANEL_AND_THREE_TEXTS = [
    _fill(DARK, 1000, 2000, 12000, 6000),
    _text("First text fits", 1500, 3000, 6000),
    _text("Second text far too long", 1500, 4500, 8000),
    _text("Third text overlaps it", 1500, 4600, 8000),
]
BAR_AND_ITS_LABEL = [
    _fill("rgb(61,71,87)", 1000, 9000, 500, 100),
    _text("Label beside the bar", 2000, 9200, 6000),
]
DISCS_FAR_APART = [
    _fill("rgb(22,29,38)", 12000, 2000, 1500, 1500),
    _fill("rgb(22,29,38)", 22000, 7000, 1500, 1500),
    _fill(WHITE, 22500, 7500, 500, 500),
]
WHITE_CARD_ON_A_DARK_PANEL = [
    _fill(DARK, 1000, 2000, 14000, 9000),
    _text("Outer text", 1500, 3000, 4000),
    _shape_with_text("White on white", WHITE, fx=1500, fy=5000, fw=5000, fh=2000,
                     tx=1700, ty=6200, tlen=4000),
    _text("Inner text too long", 1500, 8500, 7000),
    _text("Inner neighbour", 1500, 8600, 7000),
]


def _kinds(res: dict) -> list[tuple[str, str]]:
    """(kind, the first text the message names) for slide 1, in order."""
    return [(i.kind, i.message.split('"')[1]) for i in res.get(1, [])]


class TestGroup:
    """A group is its members. LibreOffice writes ``<g class="Group">`` around each member's
    own ``<g>``; read as one shape, the group gave up its first text only, judged that text
    against the union of every fill in it, and coloured that union with its last fill."""

    def test_texts_in_one_group_that_overlap_are_a_collision(self, tmp_path):
        res = _judge(_svg_doc([_group(*PANEL_AND_THREE_TEXTS)]), tmp_path)
        assert _kinds(res) == [("collision", "Second text far too long")]
        assert "Third text overlaps it" in res[1][0].message

    def test_a_label_beside_a_bar_in_its_group_does_not_overflow_the_bar(self, tmp_path):
        # The label sits beside the bar, in the same group so the two share one alt text.
        assert _judge(_svg_doc([_group(*BAR_AND_ITS_LABEL)]), tmp_path) == {}

    def test_text_near_a_group_is_not_read_against_the_groups_last_fill(self, tmp_path):
        # Two dark discs far apart and a small white mark: the box around all three is not a
        # white panel, and text standing inside that box is on the slide, not on white.
        body = _group(*DISCS_FAR_APART) + _text("White text on the ground", 14000, 5000, 7000)
        assert _judge(_svg_doc([body]), tmp_path) == {}

    def test_a_group_inside_a_group_is_judged_too(self, tmp_path):
        outer = WHITE_CARD_ON_A_DARK_PANEL
        body = _group(outer[0], outer[1], _group(*outer[2:]))
        assert _kinds(_judge(_svg_doc([body]), tmp_path)) == [
            ("collision", "Inner text too long"),
            ("contrast", "White on white"),
        ]

    @pytest.mark.parametrize("figure", [
        PANEL_AND_THREE_TEXTS, BAR_AND_ITS_LABEL, WHITE_CARD_ON_A_DARK_PANEL,
        DISCS_FAR_APART + [_text("White text on the ground", 14000, 5000, 7000)],
    ], ids=["panel-and-texts", "bar-and-label", "white-card-on-dark-panel", "discs-and-text"])
    def test_grouping_a_figure_changes_nothing_about_how_it_is_judged(self, tmp_path, figure):
        flat = _judge(_svg_doc(["".join(figure)]), tmp_path)
        one_group = _judge(_svg_doc([_group(*figure)]), tmp_path)
        nested = _judge(_svg_doc([_group(figure[0], _group(*figure[1:]))]), tmp_path)
        assert one_group == flat
        assert nested == flat


class TestWhatATextSitsOn:
    """Contrast is against the last fill painted under the text. Taking whichever fill covered
    the text most, the first of them on a tie, read a card's text against the panel under the
    card: both cover it whole, and the panel is painted first."""

    def test_white_text_on_a_dark_card_on_a_light_panel_is_readable(self, tmp_path):
        body = _fill(LIGHT, 1000, 2000, 16000, 8000) + _shape_with_text(
            "White on a dark card", DARK, fx=2000, fy=3000, fw=6000, fh=2500,
            tx=2300, ty=4500, tlen=5000)
        assert _judge(_svg_doc([body]), tmp_path) == {}

    def test_a_label_laid_over_a_card_is_read_against_the_card(self, tmp_path):
        body = (
            _fill(LIGHT, 1000, 2000, 16000, 8000)
            + _fill(DARK, 2000, 3000, 6000, 2500)
            + _text("Label laid over a card", 2300, 4500, 5000)
        )
        assert _judge(_svg_doc([body]), tmp_path) == {}

    def test_white_text_on_a_white_card_on_a_dark_panel_is_caught(self, tmp_path):
        # The other way round: the panel under the card is fine for white text, the card is not.
        body = _fill(DARK, 1000, 2000, 16000, 8000) + _shape_with_text(
            "White on a white card", WHITE, fx=2000, fy=3000, fw=6000, fh=2500,
            tx=2300, ty=4500, tlen=5000)
        assert _kinds(_judge(_svg_doc([body]), tmp_path)) == [("contrast", "White on a white card")]

    def test_text_left_on_the_panel_beside_the_card_is_read_against_the_panel(self, tmp_path):
        body = (
            _fill(LIGHT, 1000, 2000, 16000, 8000)
            + _fill(DARK, 2000, 3000, 6000, 2500)
            + _text("White left on the panel", 9000, 4500, 6000)
        )
        assert _kinds(_judge(_svg_doc([body]), tmp_path)) == [("contrast", "White left on the panel")]

    def test_text_under_a_later_fill_is_covered_not_badly_coloured(self, tmp_path):
        # A number kept under the icon tile drawn over it: black on a black slide, and never
        # seen. Whether it can be read is not a question of its colour.
        body = (
            _text("Number under a tile", 2000, 3000, 3000, fill="rgb(0,0,0)")
            + _fill("rgb(255,77,139)", 1500, 2000, 5000, 2000)
        )
        assert _judge(_svg_doc([body], bg_fill="rgb(0,0,0)"), tmp_path) == {}


def _turned(angle: int, lines: list[tuple], fill: str = "rgb(255,255,255)",
            shape: tuple[str, str] | None = None, transform: str | None = None) -> str:
    """A CustomShape whose text LibreOffice turned: ``rotate(angle x y)`` about the start of
    the first line, and every line's TextPosition where that line starts as drawn.
    ``lines`` is ``[(x, y, textLength, text)]``; ``shape`` is ``(fill, path d)``."""
    x0, y0 = lines[0][0], lines[0][1]
    spans = "".join(
        f'<tspan class="TextPosition" x="{x}" y="{y}">'
        f'<tspan font-size="706px" textLength="{length}" fill="{fill}">{text}</tspan></tspan>'
        for x, y, length, text in lines
    )
    path = f'<path fill="{shape[0]}" stroke="none" d="{shape[1]}"/>' if shape else ""
    return (
        '<g class="com.sun.star.drawing.CustomShape"><g>'
        f'{path}<text class="SVGTextShape" transform="{transform or f"rotate({angle} {x0} {y0})"}">'
        f'<tspan class="TextParagraph">{spans}</tspan></text>'
        "</g></g>"
    )


def _path(fill: str, d: str) -> str:
    return ('<g class="com.sun.star.drawing.CustomShape"><g>'
            f'<path fill="{fill}" stroke="none" d="{d}"/></g></g>')


# One figure — a dark panel, two white texts on it, and a nested group holding a white card
# with dark text in two lines — as LibreOffice 26.8 exported it after the group was flipped
# vertically, turned 90° and turned 30° in the PPTX, imported and rebuilt.
_DARK, _WHITE, _INK = "rgb(35,46,61)", "rgb(255,255,255)", "rgb(17,17,17)"
FLIPPED_VERTICALLY = [
    _path(_DARK, "M 7055,5643 L 12346,5643 12346,10934 1764,10934 1764,5643 7055,5643 Z"),
    _turned(180, [(11994, 9749, 4717, "Alpha on panel")]),
    _turned(180, [(11994, 8691, 4756, "Bravo on panel")]),
    _group(_turned(180, [(6726, 7370, 3222, "Charlie on "), (5802, 6523, 1375, "card")], _INK,
                   (_WHITE, "M 5114,6349 L 7759,6349 7759,8112 2468,8112 2468,6349 5114,6349 Z"))),
]
QUARTER_TURN = [
    _path(_DARK, "M 4410,8290 L 4410,2999 9701,2999 9701,13581 4410,13581 4410,8290 Z"),
    _turned(90, [(8519, 3350, 4717, "Alpha on panel")]),
    _turned(90, [(7460, 3350, 4756, "Bravo on panel")]),
    _group(_turned(90, [(6139, 4738, 3222, "Charlie on "), (5292, 5662, 1375, "card")], _INK,
                   (_WHITE, "M 5116,6349 L 5116,3703 6879,3703 6879,8994 5116,8994 5116,6349 Z"))),
]
TURNED_30 = [
    _path(_DARK, "M 5733,10580 L 1151,7934 3796,3352 12960,8643 10315,13225 5733,10580 Z"),
    _turned(30, [(3509, 4553, 4717, "Alpha on panel")]),
    _turned(30, [(2980, 5470, 4756, "Bravo on panel")]),
    _group(_turned(30, [(3521, 7308, 3222, "Charlie on "), (3898, 8504, 1375, "card")], _INK,
                   (_WHITE, "M 4405,8999 L 2114,7676 2995,6149 7577,8795 6696,10321 4405,8999 Z"))),
]


class TestTurnedText:
    """A text LibreOffice turned is judged where it is drawn. It writes the turn as a
    ``rotate()`` on the text; read without it, every text of a flipped or rotated group was
    placed where it would run unturned: off its own card and onto the panel beside it."""

    @pytest.mark.parametrize("figure", [FLIPPED_VERTICALLY, QUARTER_TURN, TURNED_30],
                             ids=["flipped-vertically", "quarter-turn", "turned-30"])
    def test_a_turned_figure_has_nothing_wrong_with_it(self, tmp_path, figure):
        # Before: "Charlie on card" overflowed its card and was unreadable on the panel, and
        # the two lines of the quarter turn collided.
        assert _judge(_svg_doc([_group(*figure)]), tmp_path) == {}

    def test_a_turned_text_is_still_read_against_what_it_is_on(self, tmp_path):
        white_on_white = _group(_turned(
            180, [(6726, 7370, 3222, "Charlie on "), (5802, 6523, 1375, "card")], _WHITE,
            (_WHITE, "M 5114,6349 L 7759,6349 7759,8112 2468,8112 2468,6349 5114,6349 Z")))
        body = _group(*FLIPPED_VERTICALLY[:3], white_on_white)
        assert _kinds(_judge(_svg_doc([body]), tmp_path)) == [("contrast", "Charlie on card")]

    def test_a_turned_text_longer_than_its_shape_still_overflows(self, tmp_path):
        too_long = _turned(180, [(6726, 7370, 6000, "Charlie runs off the card")], _INK,
                           (_WHITE, "M 5114,6349 L 7759,6349 7759,8112 2468,8112 2468,6349 5114,6349 Z"))
        assert ("overflow", "Charlie runs off the card") in _kinds(
            _judge(_svg_doc([too_long]), tmp_path))

    def test_turned_texts_on_top_of_each_other_still_collide(self, tmp_path):
        body = (_turned(180, [(11994, 9749, 4717, "Alpha on panel")])
                + _turned(180, [(11994, 9600, 4756, "Bravo on panel")]))
        assert _kinds(_judge(_svg_doc([body]), tmp_path)) == [("collision", "Alpha on panel")]

    def test_slanted_lines_are_not_judged_for_collision(self, tmp_path):
        # The upright boxes around two lines of a list turned 30° overlap by 60%, and the
        # lines do not touch.
        body = "".join(TURNED_30[1:3])
        assert _judge(_svg_doc([body]), tmp_path) == {}

    def test_a_text_under_a_transform_that_is_not_a_turn_is_not_judged(self, tmp_path):
        # Where it is drawn is not known, so it is neither placed nor guessed at.
        dark_on_dark = _turned(0, [(2000, 3000, 4000, "Somewhere else")], "rgb(12,24,42)",
                               transform="matrix(1 0 0 1 9000 9000)")
        assert _judge(_svg_doc([dark_on_dark]), tmp_path) == {}


class TestSlideSelection:
    def test_slide_indices_filter(self, tmp_path):
        bad = (
            _text("First long paragraph", 1000, 3000, 8000)
            + _text("Second colliding text", 1000, 3100, 8000)
        )
        clean = _text("Fine", 1000, 3000, 3000)
        svg = _svg_doc([bad, clean, bad])
        p = tmp_path / "t.svg"
        p.write_text(svg, encoding="utf-8")
        res = judge_from_svg(p, slide_indices=[2, 3])
        assert 1 not in res
        assert 3 in res


class TestContrastRatio:
    def test_black_white_is_21(self):
        assert abs(contrast_ratio((0, 0, 0), (255, 255, 255)) - 21.0) < 0.1

    def test_symmetric(self):
        a, b = (34, 34, 34), (17, 17, 17)
        assert contrast_ratio(a, b) == contrast_ratio(b, a)


class TestReportIntegration:
    def test_no_judgments_output_unchanged(self):
        base = format_measure_report({}, page_to_slug={})
        with_none = format_measure_report({}, page_to_slug={}, judgments=None)
        with_empty = format_measure_report({}, page_to_slug={}, judgments={})
        assert base == with_none == with_empty

    def test_judgments_appended_with_slug_labels(self):
        judgments = {2: [JudgeIssue("collision", 'text "A" overlaps "B"')]}
        report = format_measure_report(
            {}, page_to_slug={2: "feature-a"}, judgments=judgments
        )
        assert "Layout issues" in report
        assert "Slide feature-a [collision]" in report
