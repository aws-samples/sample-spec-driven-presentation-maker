# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""A slide title set through ``placeholders`` is a title.

Regression: the build summary read only ``title``, so a deck whose slides set
their titles the way the guides show, through ``placeholders``, reported
``page01 - (no title)`` for every slide even though the .pptx carried them.
"""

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


def test_no_title():
    assert extract_slide_title({"elements": []}) == ""
    assert extract_slide_title({"placeholders": {"0": "   "}}) == ""
