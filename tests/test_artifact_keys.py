# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""shared.artifact_keys — the latest-epoch selector, slide previews and compose keys.

HTML deck keys and the template cache are covered by tests/test_html_artifacts.py.
"""

import pytest

from shared import artifact_keys as ak


def test_latest_by_slug_highest_epoch_wins_and_first_wins_on_ties():
    parse = {"a1": ("a", 1), "a3": ("a", 3), "a2": ("a", 2), "b5": ("b", 5), "b5'": ("b", 5)}
    assert ak.latest_by_slug(["a1", "a3", "a2", "b5", "b5'", "zz"], parse.get) == {"a": "a3", "b": "b5"}
    assert ak.latest_by_slug([], parse.get) == {}


def test_slide_preview_keys():
    assert ak.slide_preview_slug_epoch("previews/d1/intro_100.webp") == ("intro", 100)
    assert ak.slide_preview_slug_epoch("previews/d1/slide_01_100.webp") == ("slide_01", 100)
    assert ak.slide_preview_slug_epoch("previews/d1/intro.webp") is None
    keys = [
        "previews/d1/intro_100.webp",
        "previews/d1/intro_200.webp",
        "previews/d1/demo-1_150.png",
        "previews/d1/slide_01_50.webp",
        "previews/d1/slide_01_60.webp",
        "previews/d1/thumbnail_300.webp",
        "previews/d1/notes.txt",
    ]
    assert ak.build_slide_key_map(keys) == {
        "intro": "previews/d1/intro_200.webp",
        "demo-1": "previews/d1/demo-1_150.png",
        "slide_01": "previews/d1/slide_01_60.webp",
        "thumbnail": "previews/d1/thumbnail_300.webp",
    }


def test_slide_preview_of_a_leading_dash_slug_is_read_without_the_dash():
    """Current behaviour, kept on purpose (findings F1): the search is not anchored at "/"."""
    assert ak.build_slide_key_map(["previews/d1/-intro_200.webp"]) == {"intro": "previews/d1/-intro_200.webp"}


def test_compose_keys_build_and_parse():
    prefix = ak.compose_prefix("d1")
    assert prefix == "decks/d1/compose/"
    assert ak.compose_key(prefix, "intro", 100) == "decks/d1/compose/intro_100.json"
    assert ak.compose_key(prefix, ak.COMPOSE_DEFS, 7) == "decks/d1/compose/defs_7.json"
    assert ak.compose_key("", "-intro", 5) == "-intro_5.json"
    assert ak.compose_slug_epoch("decks/d1/compose/intro_100.json", prefix) == ("intro", 100)
    assert ak.compose_slug_epoch("decks/d1/compose/slide_3_100.json", prefix) == ("slide_3", 100)
    assert ak.compose_slug_epoch("decks/d1/compose/defs_7.json", prefix) == ("defs", 7)
    assert ak.compose_slug_epoch("-intro_5.json") == ("-intro", 5)
    for key in ("decks/d2/compose/intro_1.json", "decks/d1/compose/intro.json",
                "decks/d1/compose/_1.json", "decks/d1/compose/intro_1.json.tmp"):
        assert ak.compose_slug_epoch(key, prefix) is None


def test_latest_compose_keys_mixed_slugs():
    prefix = ak.compose_prefix("d1")
    keys = [
        f"{prefix}intro_100.json",
        f"{prefix}intro_300.json",
        f"{prefix}intro_200.json",
        f"{prefix}intro-2_400.json",
        f"{prefix}slide_1_50.json",
        f"{prefix}slide_10_40.json",
        f"{prefix}defs_100.json",
        f"{prefix}defs_250.json",
        "decks/d2/compose/intro_999.json",
        f"{prefix}notes.txt",
    ]
    assert ak.latest_compose_keys(keys, prefix) == {
        "intro": f"{prefix}intro_300.json",
        "intro-2": f"{prefix}intro-2_400.json",
        "slide_1": f"{prefix}slide_1_50.json",
        "slide_10": f"{prefix}slide_10_40.json",
        ak.COMPOSE_DEFS: f"{prefix}defs_250.json",
    }
    assert ak.latest_compose_keys(["intro_1.json", "intro_2.json"]) == {"intro": "intro_2.json"}


def test_compose_lookup_is_exact_not_a_prefix_match():
    """slug ``slide`` vs legacy ``slide_N_*.json``, slug ``intro`` vs ``intro_2_*.json``."""
    prefix = ak.compose_prefix("d1")
    keys = [f"{prefix}slide_3_500.json", f"{prefix}slide_100.json", f"{prefix}intro_2_900.json"]
    latest = ak.latest_compose_keys(keys, prefix)
    assert latest["slide"] == f"{prefix}slide_100.json"
    assert "intro" not in latest


def test_superseded_compose_keys():
    prefix = ak.compose_prefix("d1")
    keys = [
        f"{prefix}intro_100.json",
        f"{prefix}intro_300.json",
        f"{prefix}intro_2_100.json",
        f"{prefix}slide_1_100.json",
        f"{prefix}slide_100.json",
        f"{prefix}defs_100.json",
        f"{prefix}defs_300.json",
        f"{prefix}intro.json",
    ]
    assert ak.superseded_compose_keys(keys, prefix, ["intro"], 300) == [f"{prefix}intro_100.json"]
    assert ak.superseded_compose_keys(keys, prefix, ["slide"], 300) == [f"{prefix}slide_100.json"]
    assert ak.superseded_compose_keys(keys, prefix, [ak.COMPOSE_DEFS], 300) == [f"{prefix}defs_100.json"]
    assert ak.superseded_compose_keys(keys, prefix, ["intro", ak.COMPOSE_DEFS], 100) == []
    assert ak.superseded_compose_keys(["intro_1.json", "intro_2_1.json"], "", ["intro"], 5) == ["intro_1.json"]


def test_block_keys_build_and_select_by_slug_and_epoch():
    prefix = ak.block_prefix("d1")
    assert prefix == "html/d1/block/"
    assert ak.block_key(prefix, "intro_2", 300, 1) == "html/d1/block/intro_2_300_1.html"
    assert ak.block_key("", "intro", 5, 0) == "intro_5_0.html"
    with pytest.raises(ValueError):
        ak.block_key(prefix, "../x", 1, 0)
    keys = [f"{prefix}intro_300_10.html", f"{prefix}intro_300_2.html", f"{prefix}intro_100_0.html",
            f"{prefix}intro_2_300_0.html", f"{prefix}intro_300.html", "html/d2/block/intro_300_0.html"]
    assert ak.block_keys_of(keys, prefix, "intro", 300) == [f"{prefix}intro_300_2.html", f"{prefix}intro_300_10.html"]
    assert ak.block_keys_of(keys, prefix, "intro_2", 300) == [f"{prefix}intro_2_300_0.html"]
    assert ak.block_keys_of(keys, prefix, "intro", 200) == []


def test_superseded_block_keys():
    prefix = ak.block_prefix("d1")
    keys = [f"{prefix}intro_100_0.html", f"{prefix}intro_100_1.html", f"{prefix}intro_300_0.html",
            f"{prefix}intro_2_100_0.html", f"{prefix}other_100_0.html"]
    assert ak.superseded_block_keys(keys, prefix, ["intro"], 300) == [
        f"{prefix}intro_100_0.html", f"{prefix}intro_100_1.html"]
    assert ak.superseded_block_keys(keys, prefix, ["intro"], 100) == []
    assert ak.superseded_block_keys(["a_1_0.html", "a_1_0.json"], "", ["a"], 2) == ["a_1_0.html"]


def test_no_notes_pptx_key_sits_beside_the_build():
    assert ak.no_notes_pptx_key("pptx/d1/0b0e6c3e.pptx") == "pptx/d1/0b0e6c3e.nonotes.pptx"
    for key in ("uploads/u1/a.pptx", "pptx/../a.pptx", "pptx/d1/a.pdf", "pptx/d1/a.nonotes.pptx", None, 1):
        assert ak.no_notes_pptx_key(key) is None
