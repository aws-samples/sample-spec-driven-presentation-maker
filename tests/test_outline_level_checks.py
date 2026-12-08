# SPDX-License-Identifier: MIT-0
"""The outline is checked as a sequence, in the guide that owns how slides are sequenced.

One thing is pinned: where the check sits. The orchestrator picks a backbone and then reads
on, so a check placed after the slide-level vocabulary would be read after the outline is
written. The wording is the guide's own to rewrite.
"""
from __future__ import annotations

from pathlib import Path

GUIDE = Path(__file__).resolve().parents[1] / "sdpm" / "references" / "guides" / "storytelling-vocabulary.md"


def test_the_outline_check_comes_after_the_backbones_and_before_the_slide_vocabulary() -> None:
    text = GUIDE.read_text(encoding="utf-8")
    backbones = text.index("\n## Presentation Structure\n")
    check = text.index("\n## Check the outline\n")
    technique = text.index("\n## Narrative Technique\n")
    assert backbones < check < technique
