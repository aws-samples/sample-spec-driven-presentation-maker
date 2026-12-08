# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Slides from earlier versions carry layout regions; they still build, and draw nothing."""


def test_slides_with_old_regions_build_silently(tmp_path, capsys) -> None:
    import json

    from sdpm import api, tools

    from pathlib import Path

    deck = Path(tools.init_deck_workspace("deck")["output_dir"])
    api.apply_style(deck, "briefing", "blank-dark")
    (deck / "specs" / "outline.md").write_text(
        "# O\n\n## A\n- [one] T\n  - body: b\n  - visual: v\n  - evidence: e\n"
    )
    (deck / "slides" / "one.json").write_text(json.dumps({
        "layout": "Title Only", "placeholders": {"title": "Hello"}, "notes": "",
        "elements": [{"_comment": "region: body", "x": 96, "y": 210, "w": 1728, "h": 640},
                     {"region": "aside", "x": 96, "y": 860, "w": 1728, "h": 100},
                     {"region": "media", "_comment": "a photo of the device",
                      "x": 1000, "y": 210, "w": 824, "h": 640},
                     {"_comment": "--- section ---"}],
    }))
    capsys.readouterr()
    tools.generate_pptx(deck)
    assert "unknown element type" not in capsys.readouterr().err
