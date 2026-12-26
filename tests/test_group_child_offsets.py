# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""A group taken apart keeps the place and size of a child that kept its own XML.

A group whose ``off`` differs from its ``chOff`` — what PowerPoint writes once the group has
been dragged — is still taken apart, and every child's x/y is rewritten into slide space. A
child group or shape kept verbatim carries its own ``off`` in the parent's child space, so
without the same rewrite the whole child lands ``chOff - off`` away. The same goes for its
``ext`` once the group has been resized.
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


def _nested3() -> list[dict]:
    """An outer group, a middle group inside it, and the group kept verbatim below that.

    Both groups above the verbatim one are taken apart, so the verbatim group's offset is
    re-based twice: once when the middle group is read, once when the outer one is.
    """
    return [{
        "type": "group",
        "elements": [
            {"type": "group", "elements": [
                {"type": "group", "elements": [
                    {"type": "freeform", "x": 200, "y": 200, "width": 60, "height": 60,
                     "path": TRIANGLE, "fill": "#2266CC"},
                    {"type": "freeform", "x": 280, "y": 200, "width": 60, "height": 60,
                     "path": TRIANGLE, "fill": "#CC4466"},
                ]},
                {"type": "shape", "shape": "rectangle", "x": 200, "y": 300, "width": 120,
                 "height": 40, "fill": "#1A7F45"},
            ]},
            {"type": "shape", "shape": "rectangle", "x": 200, "y": 380, "width": 120,
             "height": 40, "fill": "#C98A0A"},
        ],
    }]


def _boxes(path: Path) -> dict[str, tuple[int, ...]]:
    """Every leaf shape's box on the slide, ``(x, y, width, height)`` in EMU, keyed by its
    first colour: its own ``off`` and ``ext``, taken through every group around it."""
    found: dict[str, tuple[int, ...]] = {}

    def pair(xfrm, tag: str) -> list[int]:
        node = xfrm.find(f"{_A}{tag}")
        return [int(node.get(name)) for name in sorted(node.attrib)]    # x, y or cx, cy

    for leaf in Presentation(str(path)).slides[0].shapes._spTree.iter(f"{_P}sp", f"{_P}pic"):
        xfrm, colour = leaf.find(f"{_P}spPr/{_A}xfrm"), leaf.find(f".//{_A}srgbClr")
        if xfrm is None or colour is None:
            continue
        place, size = pair(xfrm, "off"), pair(xfrm, "ext")
        for group in leaf.iterancestors(f"{_P}grpSp"):
            own = group.find(f"{_P}grpSpPr/{_A}xfrm")
            scale = [e / c for e, c in zip(pair(own, "ext"), pair(own, "chExt"))]
            place = [o + (p - c) * k for o, p, c, k in
                     zip(pair(own, "off"), place, pair(own, "chOff"), scale)]
            size = [e * k for e, k in zip(size, scale)]
        found[colour.get("val")] = tuple(round(value) for value in (*place, *size))
    return found


def _separate(grp, off: int, ch_off: int, scale: float = 1.0) -> None:
    """Separate this group's ``off`` from its ``chOff`` — what PowerPoint writes once the
    group has been dragged. ``scale`` grows ``ext`` against ``chExt``."""
    xfrm = grp.find(f"{_P}grpSpPr/{_A}xfrm")
    for tag, value in (("off", off), ("chOff", ch_off)):
        node = xfrm.find(f"{_A}{tag}")
        node.set("x", str(value))
        node.set("y", str(value))
    ext, ch_ext = xfrm.find(f"{_A}ext"), xfrm.find(f"{_A}chExt")
    ch_ext.set("cx", ext.get("cx"))
    ch_ext.set("cy", ext.get("cy"))
    if scale != 1.0:
        ext.set("cx", str(round(int(ext.get("cx")) * scale)))
        ext.set("cy", str(round(int(ext.get("cy")) * scale)))


def _move_outer_group(path: Path, *, off: int, ch_off: int, scale: float = 1.0) -> None:
    """Move the outer group, and flip its child group so that child keeps its own XML."""
    prs = Presentation(str(path))
    outer = prs.slides[0].shapes._spTree.findall(f"{_P}grpSp")[0]
    _separate(outer, off, ch_off, scale)
    inner = outer.findall(f"{_P}grpSp")[0]
    inner.find(f"{_P}grpSpPr/{_A}xfrm").set("flipH", "1")
    prs.save(str(path))


def _move_nested_groups(path: Path, *, off: int, ch_off: int,
                        middle: tuple[int, int] | None = None) -> None:
    """Move the outer group, optionally the middle one as well, and flip the group below both
    so that it keeps its own XML."""
    prs = Presentation(str(path))
    outer = prs.slides[0].shapes._spTree.findall(f"{_P}grpSp")[0]
    _separate(outer, off, ch_off)
    middle_grp = outer.findall(f"{_P}grpSp")[0]
    if middle is not None:
        _separate(middle_grp, *middle)
    leaf = middle_grp.findall(f"{_P}grpSp")[0]
    leaf.find(f"{_P}grpSpPr/{_A}xfrm").set("flipH", "1")
    prs.save(str(path))


def _rebuilt(out: Path, tmp_path: Path) -> tuple[list[dict], dict, dict]:
    """The JSON read back from ``out``, and the leaf boxes before and after a rebuild."""
    before = _boxes(out)
    back = pptx_to_json(out, tmp_path / "ex")["slides"][0]["elements"]
    again = tmp_path / "again.pptx"
    generate(_deck(tmp_path / "again", back), output_path=again)
    return back, before, _boxes(again)


def _roundtrip(tmp_path: Path, inner: str = "freeforms", **move) -> tuple[list[dict], dict, dict]:
    out = tmp_path / "out.pptx"
    generate(_deck(tmp_path, _nested(inner)), output_path=out)
    _move_outer_group(out, **move)
    return _rebuilt(out, tmp_path)


def _roundtrip3(tmp_path: Path, **move) -> tuple[list[dict], dict, dict]:
    out = tmp_path / "out.pptx"
    generate(_deck(tmp_path, _nested3()), output_path=out)
    _move_nested_groups(out, **move)
    return _rebuilt(out, tmp_path)


def test_a_moved_group_keeps_its_verbatim_child_where_it_was(tmp_path: Path) -> None:
    back, before, after = _roundtrip(tmp_path, off=952500, ch_off=1905000)
    assert [e["type"] for e in back] == ["group"]
    assert "_groupXml" in json.dumps(back), "the flipped child group should keep its own XML"
    assert after == before, "the child group moved by chOff - off"


def test_a_moved_group_with_no_offset_difference_is_unaffected(tmp_path: Path) -> None:
    _, before, after = _roundtrip(tmp_path, off=952500, ch_off=952500)
    assert after == before


@pytest.mark.parametrize("middle", [None, (1905000, 1428750)],
                         ids=["middle left alone", "middle moved too"])
def test_a_moved_group_keeps_a_verbatim_group_two_levels_down(tmp_path: Path, middle) -> None:
    """The group kept verbatim sits two levels down, so its offset is re-based twice.

    Both groups above it are taken apart: the middle one when it is read on its own, the
    outer one when its children are mapped into slide space. The assertions below pin that,
    because a kept-whole ancestor would make the positions match for the wrong reason.
    """
    back, before, after = _roundtrip3(tmp_path, off=952500, ch_off=1905000, middle=middle)
    assert [e["type"] for e in back] == ["group"]
    assert not back[0].get("_groupXml"), "the outer group should be taken apart"
    middle_el = back[0]["elements"][0]
    assert not middle_el.get("_groupXml"), "the middle group should be taken apart"
    assert middle_el["elements"][0].get("_groupXml"), "the flipped group keeps its own XML"
    assert after == before, "the group two levels down moved by chOff - off"


def test_a_group_moved_below_a_plain_one_keeps_its_verbatim_child(tmp_path: Path) -> None:
    """Only the middle group is moved, so the outer one changes nothing on the way down."""
    _, before, after = _roundtrip3(tmp_path, off=952500, ch_off=952500,
                                   middle=(1905000, 1428750))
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


def _wordart(depth: int) -> list[dict]:
    """A WordArt text box beside a plain one, inside this many groups."""
    elements = [
        {"type": "textbox", "x": 200, "y": 200, "width": 400, "height": 120, "text": "ARCH",
         "fontColor": "#2266CC", "textWarp": {"preset": "textArchUp"}},
        {"type": "textbox", "x": 200, "y": 340, "width": 400, "height": 60, "text": "PLAIN",
         "fontColor": "#CC4466"},
    ]
    for _ in range(depth):
        elements = [{"type": "group", "elements": elements}]
    return elements


@pytest.mark.parametrize("scale", [1.0, 1.5, 0.5])
@pytest.mark.parametrize("depth", [1, 2], ids=["direct child", "two levels down"])
def test_a_shape_kept_verbatim_goes_where_its_group_puts_it(tmp_path: Path, depth, scale) -> None:
    """WordArt that no slide-JSON key can hold keeps its own XML, as a ``rawShape``.

    The plain text box beside it is in the same comparison: both have to come out where the
    moved and resized group had drawn them, at the size it had drawn them.
    """
    out = tmp_path / "out.pptx"
    generate(_deck(tmp_path, _wordart(depth)), output_path=out)
    prs = Presentation(str(out))
    tree = prs.slides[0].shapes._spTree
    for group in tree.iter(f"{_P}grpSp"):
        _separate(group, off=952500, ch_off=1905000, scale=scale)
    # A guide that is a formula has no place in `adjustments`, so this shape stays verbatim.
    guide = etree.SubElement(tree.find(f".//{_A}prstTxWarp/{_A}avLst"), f"{_A}gd")
    guide.set("name", "adj")
    guide.set("fmla", "*/ 100 w ss")
    prs.save(str(out))

    back, before, after = _rebuilt(out, tmp_path)
    for _ in range(depth):
        assert not back[0].get("_groupXml"), "every group should be taken apart"
        back = back[0]["elements"]
    assert [e["type"] for e in back] == ["rawShape", "textbox"]
    assert after == before


@pytest.mark.parametrize("scale", [1.5, 0.5])
def test_a_gradient_filled_child_group_is_resized_with_its_parent(tmp_path: Path, scale) -> None:
    """A group with a gradient fill keeps its own XML, but does not keep its parent whole."""
    out = tmp_path / "out.pptx"
    generate(_deck(tmp_path, _nested("rectangles")), output_path=out)
    prs = Presentation(str(out))
    outer = prs.slides[0].shapes._spTree.find(f"{_P}grpSp")
    _separate(outer, off=952500, ch_off=1905000, scale=scale)
    fill = etree.Element(f"{_A}gradFill")
    stops = etree.SubElement(fill, f"{_A}gsLst")
    for pos, colour in (("0", "FF0000"), ("100000", "0000FF")):
        stop = etree.SubElement(stops, f"{_A}gs")
        stop.set("pos", pos)
        etree.SubElement(stop, f"{_A}srgbClr").set("val", colour)
    outer.find(f"{_P}grpSp/{_P}grpSpPr/{_A}xfrm").addnext(fill)
    prs.save(str(out))

    back, before, after = _rebuilt(out, tmp_path)
    assert not back[0].get("_groupXml"), "the outer group should be taken apart"
    assert back[0]["elements"][0].get("_groupXml"), "the filled group keeps its own XML"
    assert after == before
