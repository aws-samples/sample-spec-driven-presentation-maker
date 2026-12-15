# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Styled-text links that carry other attrs: {{bold,#RRGGBB,14pt,link:URL:text}}.

Parser, lint, the built run (a:hlinkClick and a:solidFill together) and the
PPTX round trip, which keeps a link's own color and leaves a theme-colored
link plain.
"""

import pytest
from lxml import etree
from pptx import Presentation

from sdpm.api import generate
from sdpm.engine.converter.pipeline import pptx_to_json
from sdpm.engine.schema.lint import lint
from sdpm.utils.text import broken_link_in_styled_text, parse_styled_text
from test_roundtrip import _make_deck, _roundtrip

_A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
URL = "https://example.com/a"


def _textbox(text):
    return {"type": "textbox", "x": 100, "y": 100, "width": 800, "height": 100,
            "fontSize": 24, "text": text}


class TestParse:
    @pytest.mark.parametrize("text,seg", [
        ("{{#FF0000,link:https://example.com/a:Go}}",
         {"text": "Go", "link": URL, "color": "#FF0000"}),
        ("{{bold,italic,#00FF00,14pt,link:https://example.com/a:Go}}",
         {"text": "Go", "link": URL, "bold": True, "italic": True,
          "color": "#00FF00", "fontSize": 14}),
        ("{{14pt,link:https://example.com/a:Go}}", {"text": "Go", "link": URL, "fontSize": 14}),
        ("{{#FF0000:{{link:https://example.com/a:Go}}}}",
         {"text": "Go", "link": URL, "color": "#FF0000"}),
    ])
    def test_attrs_and_link(self, text, seg):
        assert parse_styled_text(text, auto_spacing=False) == [seg]
        assert not broken_link_in_styled_text(text)

    def test_nested_link_inside_a_run_of_text(self):
        segs = parse_styled_text("{{bold:a {{link:https://example.com/a:Go}} b}}",
                                 auto_spacing=False)
        assert segs == [{"text": "a ", "bold": True},
                        {"text": "Go", "link": URL, "bold": True},
                        {"text": " b", "bold": True}]

    @pytest.mark.parametrize("text", [
        "{{link,bold:https://example.com/a:Go}}",        # link not last
        "{{link:}}",                                      # nothing after link:
        "{{bold:x}} {{link:https://example.com/{id}:Go}}",  # } in the URL
    ])
    def test_unreadable_link_is_reported_by_lint(self, text):
        assert broken_link_in_styled_text(text)
        rules = [d["rule"] for d in lint([{"elements": [_textbox(text)]}])]
        assert "broken-link-in-styled-text" in rules


def _run_with_text(pptx_path, text):
    for shape in Presentation(str(pptx_path)).slides[0].shapes:
        if shape.has_text_frame:
            for p in shape.text_frame.paragraphs:
                for r in p.runs:
                    if r.text == text:
                        return r
    raise AssertionError(f"no run {text!r}")


class TestBuildAndRoundTrip:
    def test_built_run_has_link_and_color(self, tmp_path):
        deck = _make_deck(tmp_path, [_textbox("See {{#FF0000,link:https://example.com/a:Go}}")])
        out = tmp_path / "out.pptx"
        generate(deck, output_path=out)
        rPr = _run_with_text(out, "Go")._r.find(f"{_A}rPr")
        assert rPr.find(f"{_A}hlinkClick") is not None
        assert rPr.find(f"{_A}solidFill/{_A}srgbClr").get("val") == "FF0000"

    def test_colored_bold_link_round_trips(self, tmp_path):
        text = "See {{bold,#FF0000,link:https://example.com/a:Go}}"
        out = _roundtrip(tmp_path, [_textbox(text)])["elements"][0]
        assert "{{bold,#FF0000,link:https://example.com/a:Go}}" in out["text"]

    def test_plain_link_stays_plain(self, tmp_path):
        out = _roundtrip(tmp_path, [_textbox("See {{link:https://example.com/a:Go}}")])
        assert "{{link:https://example.com/a:Go}}" in out["elements"][0]["text"]

    def test_theme_hlink_color_stays_plain(self, tmp_path):
        deck = _make_deck(tmp_path, [_textbox("See {{link:https://example.com/a:Go}}")])
        pptx_path = tmp_path / "out.pptx"
        generate(deck, output_path=pptx_path)
        prs = Presentation(str(pptx_path))
        for shape in prs.slides[0].shapes:
            for r in shape._element.iter(f"{_A}r"):
                if r.findtext(f"{_A}t") == "Go":
                    rPr = r.find(f"{_A}rPr")
                    fill = etree.Element(f"{_A}solidFill")
                    etree.SubElement(fill, f"{_A}schemeClr").set("val", "hlink")
                    rPr.insert(0, fill)
        prs.save(str(pptx_path))
        slide = pptx_to_json(pptx_path, tmp_path / "extracted")["slides"][0]
        assert "{{link:https://example.com/a:Go}}" in slide["elements"][0]["text"]
