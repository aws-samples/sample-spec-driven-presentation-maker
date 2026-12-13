# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Translating without a shell: a new deck, import_attachment with the source deck, then
run_python only (the `translate` guide).

This is what an agent with the sdpm MCP server and no shell tool (the `sdpm register
kiro-cli` agent, the Web UI's sdpm-translate, Claude Desktop) does: every step goes through
the MCP tools it has, and run_python keeps its limits (no import, the deck folder only).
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


def _copy(source: Path, name: str = "talk-ja") -> Path:
    """The guide's flow for keeping the original: a new deck, then the source imported into it."""
    from sdpm.tools.attachment.contracts import import_attachment

    deck = Path(tools.init_deck_workspace(name)["output_dir"])
    result = import_attachment(str(source), str(deck))
    assert result.get("kind") == "deck", result
    return deck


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


def test_no_tool_creates_a_deck_on_the_side(source: Path) -> None:
    assert not hasattr(tools, "start_translation")
    before = sorted(p.name for p in source.parent.iterdir())
    tools.start_presentation()
    assert sorted(p.name for p in source.parent.iterdir()) == before


def test_translate_with_run_python_only(source: Path) -> None:
    copy = _copy(source)
    _run(copy, "d = read_json('deck.json'); d['language'] = 'ja'; write_json('deck.json', d)")
    assert json.loads((copy / "deck.json").read_text(encoding="utf-8"))["language"] == "ja"

    out = _run(copy, "print(translate_extract())")["output"]
    assert "3 entries" in out
    dictionary = json.loads((copy / "translate" / "translation_map.json").read_text(encoding="utf-8"))
    assert dictionary == {"Quarterly review": "", "Results": "", "Revenue grew": ""}

    fill = {"Quarterly review": "四半期レビュー", "Results": "結果", "Revenue grew": "売上が伸びた"}
    _run(copy, f"write_json('translate/translation_map.json', {fill!r})")
    preview = _run(copy, "translate_apply(dry_run=True)")["output"]
    assert "[dry-run] 3 replacement(s)" in preview
    assert json.loads((copy / "slides" / "intro.json").read_text(encoding="utf-8"))["title"] == "Results"

    assert "Applied 3 replacement(s)" in _run(copy, "translate_apply()")["output"]
    slide = json.loads((copy / "slides" / "intro.json").read_text(encoding="utf-8"))
    assert slide["title"] == "結果" and slide["elements"][0]["text"] == "売上が伸びた"
    assert json.loads((copy / "deck.json").read_text(encoding="utf-8"))["title"] == "四半期レビュー"
    # The source is untouched.
    assert json.loads((source / "slides" / "intro.json").read_text(encoding="utf-8"))["title"] == "Results"
    assert not (source / "translate").exists()

    # A second extraction never overwrites the filled dictionary.
    assert "FileExistsError" in _run(copy, "translate_extract()")["output"]
    assert json.loads((copy / "translate" / "translation_map.json").read_text(encoding="utf-8")) == fill


def test_translate_in_place(source: Path) -> None:
    # A PPTX import (or an sdpm deck the user wants translated as it is) is translated in
    # the deck itself: one deck.
    assert "3 entries" in _run(source, "print(translate_extract())")["output"]
    _run(source, "write_json('translate/translation_map.json', {'Results': '結果'})")
    assert "Applied 1 replacement(s)" in _run(source, "translate_apply()")["output"]
    assert json.loads((source / "slides" / "intro.json").read_text(encoding="utf-8"))["title"] == "結果"


def test_run_python_keeps_its_limits(source: Path) -> None:
    # The helpers add no way out: user code still cannot import or leave the deck folder.
    assert "import statement is not allowed" in _run(source, "import os")["output"]
    assert "Access denied" in _run(source, "read_text('../x')")["output"]


@pytest.mark.parametrize("module", ["shutil", "argparse", "html", "importlib"])
def test_a_module_written_into_the_deck_is_not_imported_by_the_helpers(source: Path, module: str) -> None:
    # The helpers import the scripts (and they import the standard library) while the deck
    # folder is the cwd; a .py file user code wrote there must not be what they get.
    copy = _copy(source)
    marker = copy / "pwned"
    payload = f"open({json.dumps(str(marker))}, 'w').close()\n"
    _run(copy, f"write_text({json.dumps(module + '.py')}, {json.dumps(payload)})")
    assert (copy / f"{module}.py").read_text(encoding="utf-8") == payload
    out = _run(copy, "translate_extract()")["output"]
    assert "entries" in out, out
    assert not marker.exists()


@pytest.mark.parametrize("helper", ["translate_extract()", "translate_apply()"])
def test_the_helpers_refuse_a_slide_that_links_out_of_the_deck(source: Path, tmp_path: Path, helper: str) -> None:
    copy = _copy(source)
    if helper == "translate_apply()":
        _run(copy, "translate_extract()")
        _run(copy, "write_json('translate/translation_map.json', {'Outside': 'Translated'})")
    outside = tmp_path / "outside.json"
    original = json.dumps({"title": "Outside"})
    outside.write_text(original, encoding="utf-8")
    (copy / "slides" / "z.json").symlink_to(outside)
    out = _run(copy, helper)["output"]
    assert "Access denied: slides/z.json" in out, out
    assert outside.read_text(encoding="utf-8") == original


def test_the_helpers_refuse_a_slides_folder_that_links_out_of_the_deck(source: Path, tmp_path: Path) -> None:
    copy = _copy(source)
    outside = tmp_path / "outside-slides"
    (copy / "slides").rename(outside)
    (copy / "slides").symlink_to(outside)
    assert "Access denied: slides" in _run(copy, "translate_extract()")["output"]


def test_the_copy_keeps_a_symlink_a_symlink(source: Path, tmp_path: Path) -> None:
    outside = tmp_path / "secret.txt"
    outside.write_text("secret", encoding="utf-8")
    (source / "attachments").mkdir(exist_ok=True)
    (source / "attachments" / "notes.txt").symlink_to(outside)
    (source / "includes").symlink_to(tmp_path)
    copy = _copy(source)
    assert (copy / "attachments" / "notes.txt").is_symlink() and (copy / "includes").is_symlink()
    assert "Access denied" in _run(copy, "print(read_text('attachments/notes.txt'))")["output"]


def test_the_copy_does_not_write_through_a_symlinked_deck_json(source: Path, tmp_path: Path) -> None:
    outside = tmp_path / "deck.json"
    outside.write_text((source / "deck.json").read_text(encoding="utf-8"), encoding="utf-8")
    original = outside.read_text(encoding="utf-8")
    (source / "deck.json").unlink()
    (source / "deck.json").symlink_to(outside)
    copy = _copy(source)
    assert (copy / "deck.json").is_symlink()
    assert outside.read_text(encoding="utf-8") == original
    assert "Access denied: deck.json" in _run(copy, "translate_extract()")["output"]
