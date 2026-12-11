# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""The translate role without a shell: start_translation, then run_python only.

This is what an agent with the sdpm MCP server and no shell tool (the `sdpm register
kiro-cli` agent, the Web UI's sdpm-translate, Claude Desktop) does: every step goes through
the two MCP tools it has, and run_python keeps its limits (no import, the deck folder only).
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from sdpm import tools

_ROOT = Path(__file__).resolve().parents[1]


def _sandbox_tools():
    p = str(_ROOT / "servers" / "local")
    if p not in sys.path:
        sys.path.insert(0, p)
    import importlib

    return importlib.import_module("sandbox_tools")


def _run(deck: Path, code: str) -> dict:
    return json.loads(_sandbox_tools().run_python("translate", code, str(deck)))


@pytest.fixture
def source(tmp_path: Path) -> Path:
    deck = Path(tools.init_deck_workspace("talk")["output_dir"])
    tools.apply_style(str(deck), style="typographic", template="blank-dark")
    deck_json = json.loads((deck / "deck.json").read_text(encoding="utf-8"))
    deck_json["title"] = "Quarterly review"
    (deck / "deck.json").write_text(json.dumps(deck_json), encoding="utf-8")
    (deck / "slides").mkdir(exist_ok=True)
    slide = {"layout": "Title Only", "title": "Results", "elements": [
        {"type": "textbox", "x": 100, "y": 300, "width": 800, "height": 100, "text": "Revenue grew"},
    ]}
    (deck / "slides" / "intro.json").write_text(json.dumps(slide), encoding="utf-8")
    return deck


def test_start_translation_creates_the_sibling_and_leaves_an_existing_one(source: Path) -> None:
    d = tools.start_translation(str(source), "ja")["deck"]
    sibling = Path(d["sibling"])
    assert d["sibling_exists"] is False
    assert json.loads((sibling / "deck.json").read_text(encoding="utf-8"))["language"] == "ja"
    assert (sibling / "slides" / "intro.json").is_file()
    assert not (sibling / "translate").exists()
    (sibling / "slides" / "intro.json").write_text("{}", encoding="utf-8")
    assert tools.start_translation(str(source), "ja")["deck"]["sibling_exists"] is True
    assert (sibling / "slides" / "intro.json").read_text(encoding="utf-8") == "{}"


@pytest.mark.parametrize("language", ["../elsewhere", "ja/x", "", "Japanese language"])
def test_start_translation_takes_a_language_tag_only(source: Path, language: str) -> None:
    with pytest.raises(ValueError, match="BCP 47"):
        tools.start_translation(str(source), language)
    assert sorted(p.name for p in source.parent.iterdir()) == [source.name]


def test_translate_with_run_python_only(source: Path) -> None:
    sibling = Path(tools.start_translation(str(source), "ja")["deck"]["sibling"])

    out = _run(sibling, "print(translate_extract())")["output"]
    assert "3 entries" in out
    dictionary = json.loads((sibling / "translate" / "translation_map.json").read_text(encoding="utf-8"))
    assert dictionary == {"Quarterly review": "", "Results": "", "Revenue grew": ""}

    fill = {"Quarterly review": "四半期レビュー", "Results": "結果", "Revenue grew": "売上が伸びた"}
    _run(sibling, f"write_json('translate/translation_map.json', {fill!r})")
    preview = _run(sibling, "translate_apply(dry_run=True)")["output"]
    assert "[dry-run] 3 replacement(s)" in preview
    assert json.loads((sibling / "slides" / "intro.json").read_text(encoding="utf-8"))["title"] == "Results"

    assert "Applied 3 replacement(s)" in _run(sibling, "translate_apply()")["output"]
    slide = json.loads((sibling / "slides" / "intro.json").read_text(encoding="utf-8"))
    assert slide["title"] == "結果" and slide["elements"][0]["text"] == "売上が伸びた"
    assert json.loads((sibling / "deck.json").read_text(encoding="utf-8"))["title"] == "四半期レビュー"
    # The source is untouched.
    assert json.loads((source / "slides" / "intro.json").read_text(encoding="utf-8"))["title"] == "Results"
    assert not (source / "translate").exists()

    # A second extraction never overwrites the filled dictionary.
    assert "FileExistsError" in _run(sibling, "translate_extract()")["output"]
    assert json.loads((sibling / "translate" / "translation_map.json").read_text(encoding="utf-8")) == fill


def test_run_python_keeps_its_limits(source: Path) -> None:
    # The helpers add no way out: user code still cannot import or leave the deck folder.
    assert "import statement is not allowed" in _run(source, "import os")["output"]
    assert "Access denied" in _run(source, "read_text('../x')")["output"]


@pytest.mark.parametrize("module", ["shutil", "argparse", "html", "importlib"])
def test_a_module_written_into_the_deck_is_not_imported_by_the_helpers(source: Path, module: str) -> None:
    # The helpers import the scripts (and they import the standard library) while the deck
    # folder is the cwd; a .py file user code wrote there must not be what they get.
    sibling = Path(tools.start_translation(str(source), "ja")["deck"]["sibling"])
    marker = sibling / "pwned"
    payload = f"open({json.dumps(str(marker))}, 'w').close()\n"
    _run(sibling, f"write_text({json.dumps(module + '.py')}, {json.dumps(payload)})")
    assert (sibling / f"{module}.py").read_text(encoding="utf-8") == payload
    out = _run(sibling, "translate_extract()")["output"]
    assert "entries" in out, out
    assert not marker.exists()


@pytest.mark.parametrize("helper", ["translate_extract()", "translate_apply()"])
def test_the_helpers_refuse_a_slide_that_links_out_of_the_deck(source: Path, tmp_path: Path, helper: str) -> None:
    sibling = Path(tools.start_translation(str(source), "ja")["deck"]["sibling"])
    if helper == "translate_apply()":
        _run(sibling, "translate_extract()")
        _run(sibling, "write_json('translate/translation_map.json', {'Outside': 'Translated'})")
    outside = tmp_path / "outside.json"
    original = json.dumps({"title": "Outside"})
    outside.write_text(original, encoding="utf-8")
    (sibling / "slides" / "z.json").symlink_to(outside)
    out = _run(sibling, helper)["output"]
    assert "Access denied: slides/z.json" in out, out
    assert outside.read_text(encoding="utf-8") == original


def test_the_helpers_refuse_a_slides_folder_that_links_out_of_the_deck(source: Path, tmp_path: Path) -> None:
    sibling = Path(tools.start_translation(str(source), "ja")["deck"]["sibling"])
    outside = tmp_path / "outside-slides"
    (sibling / "slides").rename(outside)
    (sibling / "slides").symlink_to(outside)
    assert "Access denied: slides" in _run(sibling, "translate_extract()")["output"]


def test_start_translation_keeps_a_symlink_a_symlink(source: Path, tmp_path: Path) -> None:
    outside = tmp_path / "secret.txt"
    outside.write_text("secret", encoding="utf-8")
    (source / "notes.txt").symlink_to(outside)
    (source / "linked").symlink_to(tmp_path)
    sibling = Path(tools.start_translation(str(source), "ja")["deck"]["sibling"])
    assert (sibling / "notes.txt").is_symlink() and (sibling / "linked").is_symlink()
    assert "Access denied" in _run(sibling, "print(read_text('notes.txt'))")["output"]


def test_start_translation_does_not_write_through_a_symlinked_deck_json(source: Path, tmp_path: Path) -> None:
    outside = tmp_path / "deck.json"
    outside.write_text((source / "deck.json").read_text(encoding="utf-8"), encoding="utf-8")
    original = outside.read_text(encoding="utf-8")
    (source / "deck.json").unlink()
    (source / "deck.json").symlink_to(outside)
    sibling = Path(tools.start_translation(str(source), "ja")["deck"]["sibling"])
    assert (sibling / "deck.json").is_symlink()
    assert outside.read_text(encoding="utf-8") == original
    assert "Access denied: deck.json" in _run(sibling, "translate_extract()")["output"]
