# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Tests for style directory resolution and merged listing."""

import os
from pathlib import Path

import pytest

from sdpm.api import _find_style_in_dirs, get_styles_dirs
from sdpm.knowledge.reference import BUNDLED_STYLES_DIR, list_styles, list_styles_merged


@pytest.fixture
def temp_styles_dir(tmp_path: Path) -> Path:
    d = tmp_path / "styles"
    d.mkdir()
    (d / "elegant-dark.html").write_text("<html><head><title>Elegant Dark — dark theme</title></head></html>")
    (d / "custom-brand.html").write_text("<html><head><title>Custom Brand — my company</title></head></html>")
    return d


# ---------------------------------------------------------------------------
# get_styles_dirs
# ---------------------------------------------------------------------------


def test_styles_dir_includes_bundled() -> None:
    dirs = get_styles_dirs()
    assert BUNDLED_STYLES_DIR in dirs


def test_styles_dir_respects_env(monkeypatch: pytest.MonkeyPatch, temp_styles_dir: Path) -> None:
    monkeypatch.setenv("SDPM_STYLES_DIR", str(temp_styles_dir))
    dirs = get_styles_dirs()
    assert dirs[0] == temp_styles_dir


def test_styles_dir_includes_user_local(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """User-local styles dir appears between env override and bundled."""
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.setenv("APPDATA", str(tmp_path))
    monkeypatch.delenv("SDPM_STYLES_DIR", raising=False)
    dirs = get_styles_dirs()
    assert dirs[0] == tmp_path / "sdpm" / "styles"
    assert dirs[-1] == BUNDLED_STYLES_DIR


def test_styles_dir_supports_multiple_env_paths(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    d1 = tmp_path / "a"
    d2 = tmp_path / "b"
    d1.mkdir()
    d2.mkdir()
    monkeypatch.setenv("SDPM_STYLES_DIR", f"{d1}{os.pathsep}{d2}")
    dirs = get_styles_dirs()
    assert dirs[0] == d1
    assert dirs[1] == d2


# ---------------------------------------------------------------------------
# _find_style_in_dirs
# ---------------------------------------------------------------------------


def test_find_style_accepts_name_with_or_without_extension(temp_styles_dir: Path) -> None:
    assert _find_style_in_dirs("elegant-dark", [temp_styles_dir]) == temp_styles_dir / "elegant-dark.html"
    assert _find_style_in_dirs("elegant-dark.html", [temp_styles_dir]) == temp_styles_dir / "elegant-dark.html"


def test_find_style_first_match_wins(tmp_path: Path) -> None:
    d1 = tmp_path / "a"
    d2 = tmp_path / "b"
    d1.mkdir()
    d2.mkdir()
    (d1 / "shared.html").write_text("d1")
    (d2 / "shared.html").write_text("d2")
    found = _find_style_in_dirs("shared", [d1, d2])
    assert found == d1 / "shared.html"


def test_find_style_returns_none_when_missing(tmp_path: Path) -> None:
    assert _find_style_in_dirs("missing", [tmp_path]) is None


# ---------------------------------------------------------------------------
# list_styles_merged
# ---------------------------------------------------------------------------


def test_list_styles_merged_combines_dirs(tmp_path: Path) -> None:
    user = tmp_path / "user"
    user.mkdir()
    (user / "custom.html").write_text("<html><title>Custom</title></html>")

    bundled = tmp_path / "bundled"
    bundled.mkdir()
    (bundled / "elegant.html").write_text("<html><title>Elegant</title></html>")

    result = list_styles_merged([user, bundled])
    names = [s["name"] for s in result]
    assert "custom" in names
    assert "elegant" in names


def test_list_styles_merged_user_shadows_bundled(tmp_path: Path) -> None:
    """When a style name exists in multiple dirs, the first dir wins."""
    user = tmp_path / "user"
    user.mkdir()
    (user / "elegant.html").write_text("<html><title>User Override</title></html>")

    bundled = tmp_path / "bundled"
    bundled.mkdir()
    (bundled / "elegant.html").write_text("<html><title>Bundled Version</title></html>")

    result = list_styles_merged([user, bundled])
    elegant_entries = [s for s in result if s["name"] == "elegant"]
    assert len(elegant_entries) == 1
    assert "User Override" in elegant_entries[0]["description"]


def test_list_styles_merged_skips_missing_dirs(tmp_path: Path) -> None:
    missing = tmp_path / "missing"  # does not exist
    existing = tmp_path / "existing"
    existing.mkdir()
    (existing / "foo.html").write_text("<html><title>Foo</title></html>")

    result = list_styles_merged([missing, existing])
    assert len(result) == 1
    assert result[0]["name"] == "foo"


def test_list_styles_merged_empty_returns_empty(tmp_path: Path) -> None:
    assert list_styles_merged([tmp_path / "a", tmp_path / "b"]) == []


# ---------------------------------------------------------------------------
# list_styles (single directory, backward compatible)
# ---------------------------------------------------------------------------


def test_list_styles_single_dir_still_works(temp_styles_dir: Path) -> None:
    result = list_styles(temp_styles_dir)
    names = [s["name"] for s in result]
    assert "elegant-dark" in names
    assert "custom-brand" in names


# ---------------------------------------------------------------------------
# hidden built-ins (sdpm.knowledge.hidden)
# ---------------------------------------------------------------------------


from sdpm.knowledge.hidden import drop_hidden, hide_error, is_hidden, mark_hidden, updated_hidden


_THREE_STYLES = [
    {"name": "a", "description": "", "kind": "builtin"},
    {"name": "b", "description": "", "kind": "user"},
    {"name": "c", "description": "", "kind": "builtin"},
]


def test_drop_hidden_leaves_out_hidden_builtins_only() -> None:
    # "b" is the user's own: a hidden list naming it changes nothing.
    assert [s["name"] for s in drop_hidden(_THREE_STYLES, ["c", "b"])] == ["a", "b"]


def test_drop_hidden_defaults_kind_to_builtin() -> None:
    assert drop_hidden([{"name": "a"}], []) == [{"name": "a", "kind": "builtin"}]
    assert drop_hidden([{"name": "a"}], ["a"]) == []


def test_mark_hidden_keeps_every_item_and_flags_hidden_builtins() -> None:
    marked = mark_hidden(_THREE_STYLES, ["c", "b"])
    assert {s["name"]: s["hidden"] for s in marked} == {"a": False, "b": False, "c": True}


def test_hide_error_refuses_own_unknown_and_the_last_visible() -> None:
    assert hide_error(_THREE_STYLES, [], "a") is None
    assert hide_error(_THREE_STYLES, [], "b") == "Only a built-in or organisation item can be hidden"
    assert hide_error(_THREE_STYLES, [], "zz") == "Only a built-in or organisation item can be hidden"
    only_builtins = [s for s in _THREE_STYLES if s["kind"] == "builtin"]
    assert hide_error(only_builtins, ["c"], "a") == "The last visible one cannot be hidden"
    assert hide_error(only_builtins, ["c"], "c") is None  # already hidden: nothing changes


def test_an_organisation_item_can_be_hidden() -> None:
    items = [*_THREE_STYLES, {"name": "d", "description": "", "kind": "org"}]
    assert hide_error(items, [], "d") is None
    assert [s["name"] for s in drop_hidden(items, ["d"])] == ["a", "b", "c"]
    assert {s["name"]: s["hidden"] for s in mark_hidden(items, ["d"])}["d"] is True
    only_org = [{"name": "d", "description": "", "kind": "org"}]
    assert hide_error(only_org, [], "d") == "The last visible one cannot be hidden"


def test_an_organisation_item_counts_toward_the_last_visible_rule() -> None:
    items = [{"name": "acme", "kind": "org"}, {"name": "b", "kind": "user"}, {"name": "c", "kind": "builtin"}]
    assert hide_error(items, [], "acme") is None
    assert is_hidden(items[0], ["acme"]) is True
    assert [i["name"] for i in drop_hidden(items, ["acme"])] == ["b", "c"]
    # The last-visible rule counts the organisation item.
    org_and_builtin = [items[0], items[2]]
    assert hide_error(org_and_builtin, ["c"], "acme") == "The last visible one cannot be hidden"
    assert hide_error(org_and_builtin, ["acme"], "c") == "The last visible one cannot be hidden"


def test_updated_hidden_adds_once_and_removes() -> None:
    assert updated_hidden(["a"], "c", True) == ["a", "c"]
    assert updated_hidden(["a", "c"], "c", True) == ["a", "c"]
    assert updated_hidden(["a", "c"], "a", False) == ["c"]
    assert updated_hidden([], "gone", False) == []


# ---------------------------------------------------------------------------
# build_styles_listing
# ---------------------------------------------------------------------------


from sdpm.knowledge.reference import build_styles_listing


def test_build_styles_listing_leaves_out_hidden_names_entirely() -> None:
    payload = build_styles_listing(_THREE_STYLES, ["c"])
    assert payload == {"styles": [_THREE_STYLES[0], _THREE_STYLES[1]]}


def test_build_styles_listing_lists_everything_when_nothing_hidden() -> None:
    assert len(build_styles_listing(_THREE_STYLES, [])["styles"]) == 3


# ---------------------------------------------------------------------------
# list_styles_visible (filesystem integration)
# ---------------------------------------------------------------------------


from sdpm.api import list_styles_visible


def test_list_styles_visible_tags_user_kind_and_drops_hidden(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.setenv("APPDATA", str(tmp_path))

    user_dir = tmp_path / "sdpm" / "styles"
    user_dir.mkdir(parents=True)
    (user_dir / "my-style.html").write_text("<html><title>My Style</title></html>")

    bundled = tmp_path / "bundled"
    bundled.mkdir()
    (bundled / "default.html").write_text("<html><title>Default</title></html>")
    (bundled / "other.html").write_text("<html><title>Other</title></html>")

    result = list_styles_visible([("user", user_dir), ("builtin", bundled)], hidden_names=["other"])
    assert {s["name"]: s["kind"] for s in result} == {"my-style": "user", "default": "builtin"}


# ---------------------------------------------------------------------------
# get_hidden_builtins
# ---------------------------------------------------------------------------


def test_get_hidden_builtins_reads_state_and_tolerates_bad_shapes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from sdpm.config import get_hidden_builtins, update_state

    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.setenv("APPDATA", str(tmp_path))
    assert get_hidden_builtins("styles") == []
    update_state("hidden_builtins", {"styles": ["report", 3], "templates": "bad"})
    assert get_hidden_builtins("styles") == ["report"]
    assert get_hidden_builtins("templates") == []
    update_state("hidden_builtins", ["not", "a", "dict"])
    assert get_hidden_builtins("styles") == []


# ---------------------------------------------------------------------------
# get_state / update_state
# ---------------------------------------------------------------------------


from sdpm.config import get_state, update_state


def test_get_state_returns_empty_when_no_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.setenv("APPDATA", str(tmp_path))
    assert get_state() == {}


def test_update_state_creates_and_updates(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.setenv("APPDATA", str(tmp_path))
    update_state("hidden_builtins", ["a", "b"])
    state = get_state()
    assert state["hidden_builtins"] == ["a", "b"]

    update_state("hidden_builtins", ["a"])
    state = get_state()
    assert state["hidden_builtins"] == ["a"]


# ---------------------------------------------------------------------------
# apply_style metadata
# ---------------------------------------------------------------------------


def test_merge_style_metadata_extracts_root_text_color_without_mutation() -> None:
    from sdpm.api import merge_style_metadata

    original = {"template": "", "defaultTextColor": "#111111"}
    html = "<style>body { --color-text: #BADBAD; } :root { --color-text: #ABCDEF; }</style>"
    result = merge_style_metadata(html, None, original)

    assert result["defaultTextColor"] == "#ABCDEF"
    assert original["defaultTextColor"] == "#111111"


def test_merge_style_metadata_extracts_root_background_as_default_background() -> None:
    from sdpm.api import merge_style_metadata, style_field_sources

    html = ":root { --color-text: #111111; --color-bg: #FFF6E5; --color-surface: #FFFFFF; }"
    result = merge_style_metadata(html, None, {"template": ""})

    assert result["defaultBackground"] == "#FFF6E5"
    assert style_field_sources(result)["defaultBackground"] == "style --color-bg"


def test_merge_style_metadata_without_color_bg_leaves_background_unset() -> None:
    from sdpm.api import merge_style_metadata

    result = merge_style_metadata(":root { --color-text: #111111; }", None, {"template": ""})

    assert "defaultBackground" not in result


def test_builder_applies_default_background_to_slides_without_their_own(tmp_path: Path) -> None:
    from pptx import Presentation

    from sdpm.config import TEMPLATES_DIR
    from sdpm.engine.builder import PPTXBuilder

    builder = PPTXBuilder(
        TEMPLATES_DIR / "blank-light.pptx",
        fonts={"fullwidth": "Arial", "halfwidth": "Arial"},
        default_text_color="#111111",
        default_background="#FFF6E5",
    )
    assert builder.is_dark is False
    builder.add_slide({"layout": "Blank", "elements": []})
    builder.add_slide({"layout": "Blank", "background": "#0A0A0A", "elements": []})
    out = tmp_path / "out.pptx"
    builder.save(out)

    slides = Presentation(str(out)).slides
    assert str(slides[0].background.fill.fore_color.rgb) == "FFF6E5"
    assert str(slides[1].background.fill.fore_color.rgb) == "0A0A0A"


def test_merge_style_metadata_fills_only_empty_template_fields() -> None:
    from sdpm.api import merge_style_metadata

    deck = {
        "fonts": {"fullwidth": "Existing JP", "halfwidth": ""},
        "slideSize": {"width": 1600, "height": ""},
    }
    analysis = {
        "fonts": {"fullwidth": "Analyzed JP", "halfwidth": "Analyzed Latin"},
        "slide_size": {"width": 1920, "height": 1080, "ptPerPx": 0.5},
    }
    result = merge_style_metadata(
        ":root { --color-text: rgb(1, 2, 3); }",
        analysis,
        deck,
    )

    assert result["defaultTextColor"] == "rgb(1, 2, 3)"
    assert result["fonts"] == {
        "fullwidth": "Existing JP",
        "halfwidth": "Analyzed Latin",
    }
    assert result["slideSize"] == {
        "width": 1600,
        "height": 1080,
        "ptPerPx": 0.5,
    }


def test_apply_style_without_template_updates_only_text_color(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from sdpm.api import apply_style

    styles = tmp_path / "styles"
    styles.mkdir()
    (styles / "custom.html").write_text(
        "<style>:root { --color-text: #123456; }</style>",
        encoding="utf-8",
    )
    monkeypatch.setenv("SDPM_STYLES_DIR", str(styles))

    deck = tmp_path / "deck"
    (deck / "specs").mkdir(parents=True)
    deck_json = deck / "deck.json"
    deck_json.write_text(
        '{"template":"","fonts":{"fullwidth":"","halfwidth":""},"defaultTextColor":""}',
        encoding="utf-8",
    )

    result = apply_style(deck, "custom")
    metadata = __import__("json").loads(deck_json.read_text(encoding="utf-8"))

    assert result["updated"] == {"defaultTextColor": "#123456", "slideSize": {}}
    assert metadata["defaultTextColor"] == "#123456"
    assert metadata["fonts"] == {"fullwidth": "", "halfwidth": ""}
    assert metadata["slideSize"] == {}
    assert (deck / "specs" / "art-direction.html").exists()


def test_apply_style_with_template_fills_empty_analysis_fields(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import json

    import sdpm.engine.analyzer
    from sdpm.api import apply_style

    styles = tmp_path / "styles"
    styles.mkdir()
    (styles / "custom.html").write_text(
        "<style>:root { --color-text: #FFFFFF; }</style>",
        encoding="utf-8",
    )
    monkeypatch.setenv("SDPM_STYLES_DIR", str(styles))
    monkeypatch.setattr(
        sdpm.engine.analyzer,
        "analyze_template",
        lambda _path: {
            "fonts": {"fullwidth": "Analyzed JP", "halfwidth": "Analyzed Latin"},
            "slide_size": {"width": 1920, "height": 1080, "ptPerPx": 0.5},
        },
    )

    deck = tmp_path / "deck"
    (deck / "specs").mkdir(parents=True)
    (deck / "template.pptx").write_bytes(b"test placeholder")
    deck_json = deck / "deck.json"
    deck_json.write_text(
        json.dumps(
            {
                "template": "template.pptx",
                "fonts": {"fullwidth": "Existing JP", "halfwidth": ""},
                "defaultTextColor": "",
            }
        ),
        encoding="utf-8",
    )

    result = apply_style(deck, "custom")
    metadata = json.loads(deck_json.read_text(encoding="utf-8"))

    assert result["updated"] == {
        "defaultTextColor": "#FFFFFF",
        "fonts": {"fullwidth": "Existing JP", "halfwidth": "Analyzed Latin"},
        "slideSize": {"width": 1920, "height": 1080, "ptPerPx": 0.5},
    }
    assert metadata["fonts"]["fullwidth"] == "Existing JP"


@pytest.mark.parametrize("template", ["selected", "selected.pptx"])
def test_tools_apply_style_persists_template_and_analysis(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    template: str,
) -> None:
    import json

    import sdpm.engine.analyzer
    from sdpm.tools import apply_style

    styles = tmp_path / "styles"
    templates = tmp_path / "templates"
    styles.mkdir()
    templates.mkdir()
    (styles / "custom.html").write_text(
        "<style>:root { --color-text: #ABCDEF; }</style>",
        encoding="utf-8",
    )
    (templates / "selected.pptx").write_bytes(b"test placeholder")
    monkeypatch.setenv("SDPM_STYLES_DIR", str(styles))
    monkeypatch.setenv("SDPM_TEMPLATES_DIR", str(templates))
    monkeypatch.setattr(
        sdpm.engine.analyzer,
        "analyze_template",
        lambda _path: {
            "fonts": {"fullwidth": "Analyzed JP", "halfwidth": "Analyzed Latin"},
            "slide_size": {"width": 1920, "height": 1080, "ptPerPx": 0.5},
        },
    )

    deck = tmp_path / "deck"
    (deck / "specs").mkdir(parents=True)
    deck_json = deck / "deck.json"
    deck_json.write_text(
        json.dumps(
            {
                "template": "",
                "fonts": {"fullwidth": "", "halfwidth": ""},
                "defaultTextColor": "",
            }
        ),
        encoding="utf-8",
    )

    result = apply_style(str(deck), "custom", template)
    metadata = json.loads(deck_json.read_text(encoding="utf-8"))

    assert result["updated"]["template"] == template
    assert metadata["template"] == template
    assert metadata["defaultTextColor"] == "#ABCDEF"
    assert metadata["fonts"] == {
        "fullwidth": "Analyzed JP",
        "halfwidth": "Analyzed Latin",
    }
    assert metadata["slideSize"] == {
        "width": 1920,
        "height": 1080,
        "ptPerPx": 0.5,
    }


def test_missing_deck_fields_flags_unfilled_text_color() -> None:
    from sdpm.api import merge_style_metadata, missing_deck_fields

    deck = {"template": "blank-dark", "fonts": {"halfwidth": "", "fullwidth": ""}, "defaultTextColor": ""}
    analysis = {"fonts": {"halfwidth": "Latin", "fullwidth": "JP"}, "slide_size": {"width": 1920, "height": 1080}}
    themed = {**analysis, "theme_colors": {"text": "#FFFFFF"}}
    dual = "<style>:root { --dark-text: #FFF; --light-text: #000; }</style>"
    single = "<style>:root { --color-text: #123456; }</style>"
    assert missing_deck_fields(merge_style_metadata(dual, analysis, deck)) == ["defaultTextColor"]
    assert merge_style_metadata(dual, themed, deck)["defaultTextColor"] == "#FFFFFF"
    assert merge_style_metadata(single, themed, deck)["defaultTextColor"] == "#123456"
    assert missing_deck_fields(merge_style_metadata(single, analysis, deck)) == []
    assert missing_deck_fields({}) == ["template", "fonts", "defaultTextColor", "slideSize"]
