# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""The build summary names a slide that carries its title only in ``placeholders``."""

import json
from pathlib import Path

from sdpm import tools


def _deck(tmp_path: Path, slide: dict) -> Path:
    r = tools.init_deck_workspace("deck")
    deck = Path(r["output_dir"])
    tools.apply_style(str(deck), style="typographic", template="blank-dark")
    (deck / "specs" / "outline.md").write_text(
        "# Deck\n\n## Intro\n- [intro] Zero-size boxes\n  - body: One paragraph of context\n",
        encoding="utf-8",
    )
    slides = deck / "slides"
    slides.mkdir(exist_ok=True)
    (slides / "intro.json").write_text(json.dumps(slide), encoding="utf-8")
    return deck


def test_build_summary_uses_the_placeholder_title(tmp_path: Path):
    """A slide titled through ``placeholders`` is not "(no title)" in the summary."""
    deck = _deck(
        tmp_path,
        {"id": "intro", "layout": "Title Only", "placeholders": {"0": "zero-size boxes"}, "elements": []},
    )
    assert tools.generate_pptx(str(deck))["slides"] == ["page01 - zero-size boxes"]


def test_build_summary_still_says_no_title_when_there_is_none(tmp_path: Path):
    """A slide with neither a title nor a placeholder keeps the old summary text."""
    deck = _deck(tmp_path, {"id": "intro", "layout": "Blank", "elements": []})
    assert tools.generate_pptx(str(deck))["slides"] == ["page01 - (no title)"]
