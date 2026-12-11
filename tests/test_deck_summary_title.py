# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""A slide title set through ``placeholders`` is a title.

Regression: the build summary read only ``title``, so a deck whose slides set
their titles the way the guides show, through ``placeholders``, reported
``page01 - (no title)`` for every slide even though the .pptx carried them.
"""

from sdpm.engine.notes import slide_title_text
from sdpm.utils.deck_summary import extract_slide_title


def test_title_string():
    assert extract_slide_title({"title": "A title"}) == "A title"


def test_title_object():
    assert extract_slide_title({"title": {"text": "A title"}}) == "A title"


def test_title_from_placeholder():
    slide = {"layout": "Title Only", "placeholders": {"0": "zero-size boxes"}, "elements": []}
    assert extract_slide_title(slide) == "zero-size boxes"


def test_title_prefers_the_title_field():
    slide = {"title": "field", "placeholders": {"0": "placeholder"}}
    assert extract_slide_title(slide) == "field"


def test_placeholder_zero_is_the_title_whatever_the_order():
    """Dict order is author order, so the first non-empty value can be a body or subtitle."""
    slide = {"placeholders": {"1": "body text", "0": "Real title"}}
    assert extract_slide_title(slide) == "Real title"


def test_a_deleted_title_placeholder_means_no_title():
    """``"0": ""`` removes the title placeholder; a body placeholder is not a title."""
    assert extract_slide_title({"placeholders": {"0": "", "1": "body text"}}) == ""
    assert extract_slide_title({"placeholders": {"1": "body text"}}) == ""


def test_placeholder_object_form():
    slide = {"placeholders": {"0": {"text": "Dict title", "fontSize": 28}}}
    assert extract_slide_title(slide) == "Dict title"


def test_placeholder_styled_text_is_plain():
    """The notes heading already reads the title without markup, so the summary does too."""
    slide = {"placeholders": {"0": "{{bold:Styled}} title"}}
    assert extract_slide_title(slide) == "Styled title"
    assert slide_title_text(slide) == "Styled title"


def test_no_title():
    assert extract_slide_title({"elements": []}) == ""
    assert extract_slide_title({"placeholders": {"0": "   "}}) == ""
