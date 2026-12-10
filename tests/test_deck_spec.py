# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Tests for deck.json skeleton completion and pre-composition validation."""

from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path

import pytest

from sdpm.api import check_specs, init
from sdpm.engine.schema.deck_spec import (
    DECK_JSON_SKELETON,
    OUTPUT_FORMATS,
    complete_deck_skeleton,
    deck_output_format,
    validate_specs,
)

_VALID_DECK = {
    "template": "blank-dark",
    "fonts": {"fullwidth": "Noto Sans JP", "halfwidth": "Amazon Ember"},
    "defaultTextColor": "#A1B2C3",
    "slideSize": {"width": 1920, "height": 1080, "ptPerPx": 0.5},
    "title": "Deck",
}
_VALID_OUTLINE = """# Deck

## Opening
- [intro] The opening claim
  - body: State the main point.
  - visual: Show a concise diagram.
  - evidence: Source 1.
"""


def _validate(
    *,
    deck: dict | None = None,
    outline: str = _VALID_OUTLINE,
    assigned_slugs: list[str] | None = None,
) -> dict:
    return validate_specs(
        deepcopy(_VALID_DECK if deck is None else deck),
        outline,
        assigned_slugs,
    )


def test_complete_deck_skeleton_fills_fields_without_mutating_input() -> None:
    original = {"template": "custom", "fonts": {"halfwidth": "Inter"}, "extra": 1}

    completed = complete_deck_skeleton(original)

    # The animation and transition switches are deliberately absent: an absent switch
    # already reads as off, and test_api_init_pptx_deck_json_is_byte_identical pins what a
    # new PPTX deck.json contains — the same rule outputFormat follows.
    assert completed == {
        "template": "custom",
        "fonts": {"fullwidth": "", "halfwidth": "Inter"},
        "defaultTextColor": "",
        "slideSize": {},
        "extra": 1,
    }
    assert original == {"template": "custom", "fonts": {"halfwidth": "Inter"}, "extra": 1}
    assert completed is not DECK_JSON_SKELETON


@pytest.mark.parametrize("key", list(DECK_JSON_SKELETON))
def test_validate_specs_rejects_missing_skeleton_key(key: str) -> None:
    deck = deepcopy(_VALID_DECK)
    del deck[key]

    result = _validate(deck=deck)

    assert f"deck.json missing key: {key}" in result["errors"]
    assert result["ok"] is False


def test_validate_specs_rejects_missing_halfwidth_font_key_only() -> None:
    deck = deepcopy(_VALID_DECK)
    del deck["fonts"]["halfwidth"]
    assert "deck.json missing key: fonts.halfwidth" in _validate(deck=deck)["errors"]

    deck = deepcopy(_VALID_DECK)
    del deck["fonts"]["fullwidth"]
    result = _validate(deck=deck)
    assert not [e for e in result["errors"] if "fullwidth" in e]
    assert "deck.json fonts.fullwidth is empty" in result["warnings"]


def test_validate_specs_accepts_missing_optional_motion_switches() -> None:
    assert _validate()["ok"] is True


def test_validate_specs_rejects_invalid_optional_motion_switches() -> None:
    deck = deepcopy(_VALID_DECK)
    deck["animations"] = {"enabled": "yes"}
    result = _validate(deck=deck)
    assert "deck.json animations.enabled: animations.enabled must be boolean" in result["errors"]


def test_validate_specs_rejects_empty_template() -> None:
    deck = deepcopy(_VALID_DECK)
    deck["template"] = ""
    assert "deck.json template is empty" in _validate(deck=deck)["errors"]


@pytest.mark.parametrize("color", ["red", "#12345", "#GGGGGG", ""])
def test_validate_specs_rejects_invalid_default_text_color(color: str) -> None:
    deck = deepcopy(_VALID_DECK)
    deck["defaultTextColor"] = color
    assert "deck.json defaultTextColor must match #RRGGBB" in _validate(deck=deck)["errors"]


def test_validate_specs_rejects_empty_halfwidth_font() -> None:
    deck = deepcopy(_VALID_DECK)
    deck["fonts"]["halfwidth"] = " "
    assert "deck.json fonts.halfwidth is empty" in _validate(deck=deck)["errors"]


@pytest.mark.parametrize(
    "slide_size",
    [
        {"height": 1080, "ptPerPx": 0.5},
        {"width": 1920, "ptPerPx": 0.5},
        {"width": 0, "height": 1080, "ptPerPx": 0.5},
        {"width": 1920, "height": -1, "ptPerPx": 0.5},
    ],
)
def test_validate_specs_rejects_non_positive_or_missing_dimensions(slide_size: dict) -> None:
    deck = deepcopy(_VALID_DECK)
    deck["slideSize"] = slide_size
    assert "deck.json slideSize requires positive width and height" in _validate(deck=deck)["errors"]


@pytest.mark.parametrize(
    "outline,expected",
    [
        ("- [Bad_slug] Invalid slug\n", "outline.md line 1: invalid slug"),
        (
            "- [same] First\n  - body: x\n  - visual: y\n  - evidence: z\n"
            "- [same] Second\n  - body: x\n  - visual: y\n  - evidence: z\n",
            "outline.md line 5: duplicate slug",
        ),
        ("# Empty deck\n", "outline.md line 0: no slides"),
        (
            "- [defs] Deck defs\n",
            "outline.md line 1: reserved slug (defs and thumbnail name deck files); rename the slide",
        ),
    ],
)
def test_validate_specs_maps_outline_lint_errors_with_line_numbers(
    outline: str,
    expected: str,
) -> None:
    assert expected in _validate(outline=outline)["errors"]


def test_validate_specs_rejects_assigned_slug_absent_from_outline() -> None:
    result = _validate(assigned_slugs=["intro", "missing"])
    assert "outline.md assigned slug not found: missing" in result["errors"]


def test_validate_specs_warns_for_empty_fullwidth_font() -> None:
    deck = deepcopy(_VALID_DECK)
    deck["fonts"]["fullwidth"] = ""
    assert "deck.json fonts.fullwidth is empty" in _validate(deck=deck)["warnings"]


def test_validate_specs_warns_for_missing_pt_per_px() -> None:
    deck = deepcopy(_VALID_DECK)
    del deck["slideSize"]["ptPerPx"]
    assert "deck.json slideSize.ptPerPx is missing" in _validate(deck=deck)["warnings"]


@pytest.mark.parametrize("missing", ["body", "visual", "evidence"])
def test_validate_specs_warns_for_each_missing_slide_sub_item(missing: str) -> None:
    items = {
        "body": "State the point.",
        "visual": "Show the diagram.",
        "evidence": "Source 1.",
    }
    del items[missing]
    outline = "- [intro] Claim\n" + "".join(
        f"  - {key}: {value}\n" for key, value in items.items()
    )

    result = _validate(outline=outline)

    assert f"outline.md line 1: slide intro missing {missing}" in result["warnings"]


def test_validate_specs_warns_when_outline_contains_tbd() -> None:
    outline = _VALID_OUTLINE.replace("Source 1.", "[TBD]")
    assert "outline.md contains [TBD]" in _validate(outline=outline)["warnings"]


def test_validate_specs_returns_validated_slugs() -> None:
    result = _validate(assigned_slugs=["intro"])
    assert result == {"ok": True, "errors": [], "warnings": [], "slugs": ["intro"]}


_TITLE_WARNING = (
    "deck.json title is empty: set it to the deck title the cover shows "
    "(the PPTX document title)"
)
_MISSING = object()


@pytest.mark.parametrize("title", [_MISSING, "", "   ", None, 1])
@pytest.mark.parametrize("output_format", [None, "pptx"])
def test_validate_specs_warns_when_a_pptx_deck_has_no_title(title: object, output_format: str | None) -> None:
    deck = deepcopy(_VALID_DECK)
    if title is _MISSING:
        del deck["title"]
    else:
        deck["title"] = title
    if output_format:
        deck["outputFormat"] = output_format
    result = _validate(deck=deck)
    assert result["warnings"] == [_TITLE_WARNING]
    assert result["ok"] is True  # a warning, not an error: the build still runs


def test_validate_specs_does_not_ask_an_html_deck_for_a_title() -> None:
    deck = deepcopy(_VALID_DECK)
    del deck["title"]
    deck["outputFormat"] = "html"
    assert _validate(deck=deck)["warnings"] == []


def test_api_check_specs_reads_tmp_deck(tmp_path: Path) -> None:
    deck_dir = tmp_path / "deck"
    (deck_dir / "specs").mkdir(parents=True)
    (deck_dir / "deck.json").write_text(json.dumps(_VALID_DECK), encoding="utf-8")
    (deck_dir / "specs" / "outline.md").write_text(_VALID_OUTLINE, encoding="utf-8")

    result = check_specs(deck_dir, assigned_slugs=["intro"])

    assert result == {"ok": True, "errors": [], "warnings": [], "slugs": ["intro"]}


def test_api_check_specs_reports_missing_files(tmp_path: Path) -> None:
    result = check_specs(tmp_path)
    assert result == {
        "ok": False,
        "errors": ["deck.json is missing", "specs/outline.md is missing"],
        "warnings": [],
        "slugs": [],
    }


@pytest.mark.parametrize(
    "deck,expected",
    [({}, "pptx"), ({"outputFormat": None}, "pptx"), ({"outputFormat": "pptx"}, "pptx"),
     ({"outputFormat": "html"}, "html")],
)
def test_deck_output_format_default_and_explicit(deck: dict, expected: str) -> None:
    assert deck_output_format(deck) == expected
    assert OUTPUT_FORMATS == ("pptx", "html")


@pytest.mark.parametrize("value", ["HTML", "pdf", "", 1])
def test_deck_output_format_rejects_unknown_value(value: object) -> None:
    with pytest.raises(ValueError, match="outputFormat"):
        deck_output_format({"outputFormat": value})


def test_validate_specs_rejects_invalid_output_format() -> None:
    deck = deepcopy(_VALID_DECK)
    deck["outputFormat"] = "pdf"
    result = _validate(deck=deck)
    assert 'deck.json outputFormat must be "pptx" or "html"' in result["errors"]
    assert result["ok"] is False
    assert "outputFormat" not in result


def test_validate_specs_reports_output_format_only_for_html_decks() -> None:
    deck = deepcopy(_VALID_DECK)
    deck["outputFormat"] = "pptx"
    assert _validate(deck=deck, assigned_slugs=["intro"]) == {
        "ok": True, "errors": [], "warnings": [], "slugs": ["intro"],
    }
    deck["outputFormat"] = "html"
    assert _validate(deck=deck, assigned_slugs=["intro"]) == {
        "ok": True, "errors": [], "warnings": [], "slugs": ["intro"], "outputFormat": "html",
    }


def test_api_check_specs_reports_html_output_format(tmp_path: Path) -> None:
    deck_dir = tmp_path / "deck"
    (deck_dir / "specs").mkdir(parents=True)
    (deck_dir / "deck.json").write_text(
        json.dumps({**_VALID_DECK, "outputFormat": "html"}), encoding="utf-8"
    )
    (deck_dir / "specs" / "outline.md").write_text(_VALID_OUTLINE, encoding="utf-8")

    assert check_specs(deck_dir)["outputFormat"] == "html"


def test_api_init_default_writes_unchanged_skeleton(tmp_path: Path) -> None:
    result = init("deck", output_dir=tmp_path / "pptx")
    written = Path(result["deck_json"]).read_text(encoding="utf-8")
    expected = complete_deck_skeleton(DECK_JSON_SKELETON)
    assert json.loads(written) == expected
    assert "outputFormat" not in written

    explicit = init("deck", output_dir=tmp_path / "explicit", output_format="pptx")
    assert Path(explicit["deck_json"]).read_text(encoding="utf-8") == written


def test_api_init_html_writes_output_format(tmp_path: Path) -> None:
    result = init("deck", output_dir=tmp_path / "html", output_format="html")
    data = json.loads(Path(result["deck_json"]).read_text(encoding="utf-8"))
    assert data == {**complete_deck_skeleton(DECK_JSON_SKELETON), "outputFormat": "html"}
    assert deck_output_format(data) == "html"


def test_api_init_rejects_unknown_output_format(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="output_format"):
        init("deck", output_dir=tmp_path / "bad", output_format="pdf")
    assert not (tmp_path / "bad").exists()


@pytest.mark.parametrize("name", ["/abs/deck", "sub/deck", "..\\deck", "C:\\decks\\deck"])
def test_api_init_rejects_a_path_as_the_name(tmp_path: Path, monkeypatch, name: str) -> None:
    """The deck folder is <timestamp>-<name> one level under the deck root; a path in the
    name is refused before anything is created (it used to nest the path under the root)."""
    root = tmp_path / "root"
    monkeypatch.setenv("SDPM_DECK_ROOT", str(root))
    with pytest.raises(ValueError, match="without a path"):
        init(name)
    assert not root.exists()


def test_api_init_puts_a_named_deck_one_level_under_the_deck_root(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("SDPM_DECK_ROOT", str(tmp_path))
    deck = Path(init("lambda-overview")["output_dir"])
    assert deck.parent == tmp_path and deck.name.endswith("-lambda-overview")


_PPTX_DECK_JSON_BYTES = (
    b'{\n  "template": "",\n  "fonts": {\n    "fullwidth": "",\n    "halfwidth": ""\n  },\n'
    b'  "defaultTextColor": "",\n  "slideSize": {}\n}\n'
)


def test_api_init_pptx_deck_json_is_byte_identical(tmp_path: Path) -> None:
    result = init("deck", output_dir=tmp_path / "pptx")
    assert Path(result["deck_json"]).read_bytes() == _PPTX_DECK_JSON_BYTES


def test_new_deck_json() -> None:
    from sdpm.engine.schema import new_deck_json

    assert new_deck_json() == complete_deck_skeleton(DECK_JSON_SKELETON)
    assert new_deck_json("pptx") == new_deck_json()
    assert "outputFormat" not in new_deck_json("pptx")
    assert new_deck_json("html") == {**complete_deck_skeleton(DECK_JSON_SKELETON), "outputFormat": "html"}
    new_deck_json()["fonts"]["fullwidth"] = "changed"  # a fresh copy each call
    assert DECK_JSON_SKELETON["fonts"]["fullwidth"] == ""
    with pytest.raises(ValueError, match="output_format"):
        new_deck_json("pdf")


@pytest.mark.parametrize("rel, expected", [
    ("deck.json", True),
    ("specs/outline.md", True),
    ("specs/art-direction.html", True),
    ("deck.css", True),
    ("slides/intro.html", True),
    ("./slides/intro.html", True),
    ("slides\\intro.html", True),
    ("slides/intro.json", False),
    ("slides/sub/intro.html", False),
    ("specs/brief.md", False),
    ("output.html", False),
    ("preview/intro.html", False),
    ("images/a.png", False),
    ("", False),
])
def test_is_html_build_input(rel: str, expected: bool) -> None:
    from sdpm.engine.schema import is_html_build_input

    assert is_html_build_input(rel) is expected


@pytest.mark.parametrize("rel, expected", [
    ("deck.json", True),
    ("presentation.json", True),
    ("specs/outline.md", True),
    ("slides/title.json", True),
    ("./slides/title.json", True),
    ("slides\\title.json", True),
    ("includes/code.json", True),
    ("specs/brief.md", False),
    ("specs/art-direction.html", False),
    ("deck.css", False),
    ("attachments/x/data.csv", False),
    ("output.pptx", False),
    ("", False),
])
def test_is_pptx_build_input(rel: str, expected: bool) -> None:
    from sdpm.engine.schema import is_pptx_build_input

    assert is_pptx_build_input(rel) is expected


@pytest.mark.parametrize("payload", [[], "deck", 3, None])
def test_deck_output_format_treats_a_non_object_as_pptx(payload: object) -> None:
    assert deck_output_format(payload) == "pptx"


@pytest.mark.parametrize("text, expected", [
    (None, "pptx"),  # no deck.json
    ("{not json", "pptx"),
    ("[]", "pptx"),
    ("{}", "pptx"),
    ('{"outputFormat": "pptx"}', "pptx"),
    ('{"outputFormat": "html"}', "html"),
])
def test_read_deck_format(tmp_path: Path, text: str | None, expected: str) -> None:
    from sdpm.engine.schema import read_deck_format

    if text is not None:
        (tmp_path / "deck.json").write_text(text, encoding="utf-8")
    assert read_deck_format(tmp_path) == expected
    assert read_deck_format(str(tmp_path)) == expected


def test_read_deck_format_rejects_an_invalid_output_format(tmp_path: Path) -> None:
    from sdpm.engine.schema import read_deck_format

    (tmp_path / "deck.json").write_text('{"outputFormat": "htlm"}', encoding="utf-8")
    with pytest.raises(ValueError, match="htlm"):
        read_deck_format(tmp_path)
