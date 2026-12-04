# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""A group taken apart keeps the place of a child group that kept its own XML.

A group whose ``off`` differs from its ``chOff`` — what PowerPoint writes once the group has
been dragged — is still taken apart, and every child's x/y is rewritten into slide space. A
child group kept verbatim carries its own ``off`` in the parent's child space, so without the
same rewrite the whole child lands ``chOff - off`` away.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from lxml import etree
from pptx import Presentation

from sdpm.api import generate
from sdpm.engine.converter import pptx_to_json

_A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
_P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"

TRIANGLE = [{"cmd": "M", "x": 0, "y": 60}, {"cmd": "L", "x": 60, "y": 60},
            {"cmd": "L", "x": 30, "y": 0}, {"cmd": "Z"}]


def _deck(tmp_path: Path, elements: list[dict]) -> Path:
    deck = tmp_path / "deck"
    (deck / "slides").mkdir(parents=True)
    (deck / "specs").mkdir()
    (deck / "deck.json").write_text(json.dumps({
        "template": "blank-dark.pptx",
        "fonts": {"fullwidth": "Meiryo", "halfwidth": "Arial"},
        "defaultTextColor": "#FFFFFF",
    }))
    (deck / "specs" / "outline.md").write_text("- [s1] test slide\n")
    (deck / "slides" / "s1.json").write_text(json.dumps({"layout": "Blank", "elements": elements},
                                                        ensure_ascii=False))
    return deck


def _nested(inner: str = "freeforms") -> list[dict]:
    """An outer group of one child group and one plain rectangle.

    The child holds freeforms or plain rectangles. That decides why its XML is kept: with
    freeforms a scaled parent is already kept whole for them, so the rectangles are the case
    where only the child's own flip keeps it.
    """
    if inner == "freeforms":
        children = [
            {"type": "freeform", "x": 200, "y": 200, "width": 60, "height": 60,
             "path": TRIANGLE, "fill": "#2266CC"},
            {"type": "freeform", "x": 280, "y": 200, "width": 60, "height": 60,
             "path": TRIANGLE, "fill": "#CC4466"},
        ]
    else:
        children = [
            {"type": "shape", "shape": "rectangle", "x": 200, "y": 200, "width": 60,
             "height": 60, "fill": "#2266CC"},
            {"type": "shape", "shape": "rectangle", "x": 280, "y": 200, "width": 60,
             "height": 60, "fill": "#CC4466"},
        ]
    return [{
        "type": "group",
        "elements": [
            {"type": "group", "elements": children},
            {"type": "shape", "shape": "rectangle", "x": 200, "y": 300, "width": 120,
             "height": 40, "fill": "#1A7F45"},
        ],
    }]


def _positions(path: Path) -> dict[str, tuple[int, int]]:
    """Every leaf shape's absolute offset in EMU, keyed by its fill colour."""
    found: dict[str, tuple[int, int]] = {}

    def walk(node, dx: int, dy: int) -> None:
        for child in node:
            tag = etree.QName(child).localname
            if tag == "grpSp":
                xfrm = child.find(f"{_P}grpSpPr/{_A}xfrm")
                off, ch_off = xfrm.find(f"{_A}off"), xfrm.find(f"{_A}chOff")
                walk(child, dx + int(off.get("x")) - int(ch_off.get("x")),
                     dy + int(off.get("y")) - int(ch_off.get("y")))
            elif tag in ("sp", "pic"):
                off = child.find(f".//{_A}off")
                colour = child.find(f".//{_A}srgbClr")
                if off is not None and colour is not None:
                    found[colour.get("val")] = (int(off.get("x")) + dx, int(off.get("y")) + dy)

    walk(Presentation(str(path)).slides[0].shapes._spTree, 0, 0)
    return found


def _move_outer_group(path: Path, *, off: int, ch_off: int, scale: float = 1.0) -> None:
    """Separate the outer group's ``off`` from its ``chOff``, and flip its child group so
    that child keeps its own XML. ``scale`` grows ``ext`` against ``chExt``."""
    prs = Presentation(str(path))
    outer = prs.slides[0].shapes._spTree.findall(f"{_P}grpSp")[0]
    xfrm = outer.find(f"{_P}grpSpPr/{_A}xfrm")
    xfrm.find(f"{_A}off").set("x", str(off))
    xfrm.find(f"{_A}off").set("y", str(off))
    xfrm.find(f"{_A}chOff").set("x", str(ch_off))
    xfrm.find(f"{_A}chOff").set("y", str(ch_off))
    ext, ch_ext = xfrm.find(f"{_A}ext"), xfrm.find(f"{_A}chExt")
    ch_ext.set("cx", ext.get("cx"))
    ch_ext.set("cy", ext.get("cy"))
    if scale != 1.0:
        ext.set("cx", str(round(int(ext.get("cx")) * scale)))
        ext.set("cy", str(round(int(ext.get("cy")) * scale)))
    outer.findall(f"{_P}grpSpPr")[0]  # keep the lookup explicit
    inner = outer.findall(f"{_P}grpSp")[0]
    inner.find(f"{_P}grpSpPr/{_A}xfrm").set("flipH", "1")
    prs.save(str(path))


def _roundtrip(tmp_path: Path, inner: str = "freeforms", **move) -> tuple[list[dict], dict, dict]:
    out = tmp_path / "out.pptx"
    generate(_deck(tmp_path, _nested(inner)), output_path=out)
    _move_outer_group(out, **move)
    before = _positions(out)
    back = pptx_to_json(out, tmp_path / "ex")["slides"][0]["elements"]
    again = tmp_path / "again.pptx"
    generate(_deck(tmp_path / "again", back), output_path=again)
    return back, before, _positions(again)


def test_a_moved_group_keeps_its_verbatim_child_where_it_was(tmp_path: Path) -> None:
    back, before, after = _roundtrip(tmp_path, off=952500, ch_off=1905000)
    assert [e["type"] for e in back] == ["group"]
    assert "_groupXml" in json.dumps(back), "the flipped child group should keep its own XML"
    assert after == before, "the child group moved by chOff - off"


def test_a_moved_group_with_no_offset_difference_is_unaffected(tmp_path: Path) -> None:
    _, before, after = _roundtrip(tmp_path, off=952500, ch_off=952500)
    assert after == before


@pytest.mark.parametrize("scale", [1.5, 0.5])
@pytest.mark.parametrize("inner", ["rectangles", "freeforms"])
def test_a_scaled_group_holding_such_a_child_is_kept_whole(tmp_path: Path, scale, inner) -> None:
    """Re-basing the child's offset under a scale would also have to scale its interior,
    which is why its XML was kept in the first place. So the parent stays verbatim.

    With rectangles inside, the child's own flip is the only reason its XML is kept, so this
    is the case that needs the parent's condition to look at its children.
    """
    back, before, after = _roundtrip(tmp_path, inner, off=952500, ch_off=1905000, scale=scale)
    assert [e["type"] for e in back] == ["group"]
    assert back[0].get("_groupXml"), "the whole outer group should be kept verbatim"
    assert after == before
