# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""An animation whose target is an interactive block, once both are in the tree.

Object animations (``sdpm.engine.timing``, PR #595) and the ``interactive`` element were
written apart. They meet at one thing: an animation names its target by shape id, and a block
is two shapes in the file (the web view and the picture shown where it cannot run) that
share one id. This test is skipped while only one of the two is here, and says what the
other needs when both are:

- **build** needs nothing: the block's node is registered like any element's, and the id
  both branches share is the animation's target;
- **import** needs the block in the list that maps a source shape id to the element that
  recreates it, in ``sdpm/sdpm/engine/converter/slide.py`` where the block is read::

      if _block_shape_id is not None:
          element_targets.append((_block_shape_id, block_elem))

  Without it the import of a deck sdpm itself built stops with "the imported timing targets
  shapes that produced no slide JSON node".
"""

from __future__ import annotations

import io
import json
from pathlib import Path

import pytest
from PIL import Image
from pptx import Presentation

pytest.importorskip("sdpm.engine.timing", reason="object animations are not in this tree (PR #595)")

from sdpm import api  # noqa: E402
from sdpm.engine.interactive.package import P_NS, read_block  # noqa: E402

TEMPLATE = Path(__file__).parent.parent / "sdpm" / "templates" / "blank-dark.pptx"

SLIDE = {
    "layout": "Title Only", "placeholders": {"0": "A dial"},
    "elements": [{"type": "interactive", "id": "dial", "src": "includes/dial.html", "poster": "images/dial.png",
                  "x": 960, "y": 200, "width": 880, "height": 660}],
    "animations": {"mainSequence": [
        {"id": "show-dial", "target": {"element": "dial"}, "preset": {"category": "entrance", "effect": "fade"},
         "start": {"type": "onPageClick", "delayMs": 0}, "timing": {"durationMs": 500},
         "afterEffect": {"type": "none"}, "sound": None}]},
}


@pytest.fixture()
def built(tmp_path) -> Path:
    deck = tmp_path / "deck"
    for name in ("slides", "specs", "includes", "images"):
        (deck / name).mkdir(parents=True)
    (deck / "deck.json").write_text(json.dumps({
        "template": str(TEMPLATE), "fonts": {"halfwidth": "Arial", "fullwidth": "Meiryo"},
        "defaultTextColor": "#FFFFFF", "animations": {"enabled": True}}), encoding="utf-8")
    (deck / "includes" / "dial.html").write_text("<div><button>Go</button></div>", encoding="utf-8")
    picture = io.BytesIO()
    Image.new("RGB", (320, 180), "#336699").save(picture, "PNG")
    (deck / "images" / "dial.png").write_bytes(picture.getvalue())
    (deck / "slides" / "s01.json").write_text(json.dumps(SLIDE), encoding="utf-8")
    (deck / "specs" / "outline.md").write_text("- [s01] a slide\n", encoding="utf-8")
    api.generate(deck, output_path=tmp_path / "out.pptx")
    return tmp_path / "out.pptx"


def test_an_animation_targets_the_block_and_its_picture_alike(built):
    slide = Presentation(str(built)).slides[0]
    [block] = [b for b in (read_block(n, slide.part) for n in slide.shapes._spTree) if b is not None]
    targets = {t.get("spid") for t in slide._element.iter(f"{{{P_NS}}}spTgt")}
    assert targets == {str(block.shape_id)}


def test_the_animation_comes_back_on_the_block(built, tmp_path):
    from sdpm.engine.converter.pipeline import pptx_to_json

    pptx_to_json(built, tmp_path / "imported")
    [path] = (tmp_path / "imported" / "slides").glob("*.json")
    slide = json.loads(path.read_text(encoding="utf-8"))
    [block] = [e for e in slide["elements"] if e["type"] == "interactive"]
    [effect] = slide["animations"]["mainSequence"]
    assert block.get("id") and effect["target"] == {"element": block["id"]}


MC_NS = "http://schemas.openxmlformats.org/markup-compatibility/2006"


def _morphing(tmp_path) -> Path:
    """Two slides that each hold the block under one Morph name, with a Morph between them."""
    deck = tmp_path / "morph"
    for name in ("slides", "specs", "includes", "images"):
        (deck / name).mkdir(parents=True)
    (deck / "deck.json").write_text(json.dumps({
        "template": str(TEMPLATE), "fonts": {"halfwidth": "Arial", "fullwidth": "Meiryo"},
        "defaultTextColor": "#FFFFFF", "transitions": {"enabled": True}}), encoding="utf-8")
    (deck / "includes" / "dial.html").write_text("<div><button>Go</button></div>", encoding="utf-8")
    picture = io.BytesIO()
    Image.new("RGB", (320, 180), "#336699").save(picture, "PNG")
    (deck / "images" / "dial.png").write_bytes(picture.getvalue())
    block = dict(SLIDE["elements"][0], morphId="dial")
    for slug, x in (("s01", 960), ("s02", 200)):
        (deck / "slides" / f"{slug}.json").write_text(json.dumps({
            "layout": "Title Only", "placeholders": {"0": "A dial"},
            "elements": [dict(block, x=x)], "transition": {"effect": "morph"}}), encoding="utf-8")
    (deck / "specs" / "outline.md").write_text("- [s01] here\n- [s02] there\n", encoding="utf-8")
    api.generate(deck, output_path=tmp_path / "morph.pptx")
    return tmp_path / "morph.pptx"


def test_a_morph_name_is_on_the_block_and_its_picture_alike(tmp_path):
    """Morph pairs two shapes by name. A reader that cannot run the block shows its picture,
    and the picture kept the name "Interactive Block" while the web view took the Morph name,
    so there the block had nothing to be paired by."""
    for slide in Presentation(str(_morphing(tmp_path))).slides:
        # Among the shapes: the Morph transition is an mc:AlternateContent of its own.
        [block] = slide.shapes._spTree.findall(f"{{{MC_NS}}}AlternateContent")
        names = {branch.tag.rsplit("}", 1)[1]: next(branch.iter(f"{{{P_NS}}}cNvPr")).get("name") for branch in block}
        assert names == {"Choice": "!!sdpm-morph-dial", "Fallback": "!!sdpm-morph-dial"}
        # The title beside the block is another shape, with another id, and keeps its own name.
        inside = set(block.iter(f"{{{P_NS}}}cNvPr"))
        others = [node.get("name") for node in slide.shapes._spTree.iter(f"{{{P_NS}}}cNvPr") if node not in inside]
        assert len(others) >= 2 and "!!sdpm-morph-dial" not in others, others


def test_the_morph_name_comes_back_on_the_block(tmp_path):
    from sdpm.engine.converter.pipeline import pptx_to_json

    pptx_to_json(_morphing(tmp_path), tmp_path / "imported")
    for path in sorted((tmp_path / "imported" / "slides").glob("*.json")):
        slide = json.loads(path.read_text(encoding="utf-8"))
        [block] = [e for e in slide["elements"] if e["type"] == "interactive"]
        assert block["morphId"] == "dial"
        assert slide["transition"]["effect"] == "morph"
