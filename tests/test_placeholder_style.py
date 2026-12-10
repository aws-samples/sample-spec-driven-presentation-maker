# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""A placeholder's style keys are applied, every one the guide names.

``placeholders["0"] = {"text": …, "fontSize": 44}`` built at the layout's size: the builder
never read ``fontSize``, while the guide gives "Long title → reduce fontSize" as the first
use of the object form. ``fontColor`` was read, and then written over every run, so a
keyword coloured inline in the same placeholder lost its colour.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from lxml import etree

A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
ROOT = Path(__file__).parent.parent
TEMPLATE = ROOT / "sdpm" / "templates" / "blank-dark.pptx"
GUIDE = ROOT / "sdpm" / "references" / "guides" / "slide-json-spec.md"


def _title(value, layout: str = "Title and Content"):
    """Build one slide whose title placeholder is ``value``; return the placeholder shape."""
    from sdpm.engine.builder import PPTXBuilder

    builder = PPTXBuilder(str(TEMPLATE), fonts={"fullwidth": "Meiryo", "halfwidth": "Arial"},
                          default_text_color="#FFFFFF")
    builder.add_slide({"layout": layout, "placeholders": {"0": value}, "elements": []})
    return builder.prs.slides[0].shapes.title


def _runs(shape) -> list[tuple[str, str | None, str | None]]:
    """(text, size in hundredths of a point, colour) of each run."""
    out = []
    for r in shape._element.iter(f"{A}r"):
        props = r.find(f"{A}rPr")
        colour = props.find(f"{A}solidFill/{A}srgbClr") if props is not None else None
        out.append((r.find(f"{A}t").text,
                    props.get("sz") if props is not None else None,
                    colour.get("val") if colour is not None else None))
    return out


class TestFontSize:
    @pytest.mark.parametrize("layout", ["Title and Content", "Title Only", "Title Slide"])
    def test_font_size_is_applied(self, layout):
        assert _runs(_title({"text": "A long title", "fontSize": 28}, layout)) \
            == [("A long title", "2800", None)]

    def test_a_size_written_inline_keeps_its_own(self):
        runs = _runs(_title({"text": "A {{60pt:big}} word", "fontSize": 28}))
        assert [(text, size) for text, size, _ in runs] \
            == [("A ", "2800"), ("big", "6000"), (" word", "2800")]

    def test_no_font_size_leaves_the_size_to_the_layout(self):
        assert _runs(_title({"text": "A title"})) == [("A title", None, None)]
        assert _runs(_title("A title")) == [("A title", None, None)]


class TestFontColor:
    def test_font_color_is_the_colour_of_text_that_names_none(self):
        assert _runs(_title({"text": "A title", "fontColor": "#00FF00"})) \
            == [("A title", None, "00FF00")]

    def test_a_colour_written_inline_keeps_its_own(self):
        runs = _runs(_title({"text": "{{#FF9900:AWS}} Service Overview", "fontColor": "#00FF00"}))
        assert [(text, colour) for text, _, colour in runs] \
            == [("AWS", "FF9900"), (" Service Overview", "00FF00")]

    def test_no_font_color_leaves_the_colour_to_the_template(self):
        runs = _runs(_title({"text": "{{#FF9900:AWS}} Service Overview"}))
        assert [(text, colour) for text, _, colour in runs] \
            == [("AWS", "FF9900"), (" Service Overview", None)]


class TestEveryKeyTheGuideNames:
    """The object form's keys, as ``slide-json-spec`` lists them. Each must change what is
    built: a key that is accepted and not read is how ``fontSize`` went unnoticed."""

    KEYS = {
        "fontSize": 28, "fontColor": "#FF9900", "bold": True, "italic": True, "align": "center",
        "offsetX": 20, "offsetY": -10, "offsetWidth": 40, "offsetHeight": 30,
    }

    @pytest.mark.parametrize("key", sorted(KEYS))
    def test_the_guide_names_it(self, key):
        guide = GUIDE.read_text(encoding="utf-8")
        assert f'"{key}"' in guide or f"`{key}`" in guide

    @pytest.mark.parametrize("key", sorted(KEYS))
    def test_it_changes_the_placeholder(self, key):
        plain = etree.tostring(_title({"text": "A title"})._element)
        styled = etree.tostring(_title({"text": "A title", key: self.KEYS[key]})._element)
        assert styled != plain
