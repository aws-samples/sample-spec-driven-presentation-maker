# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""No two shapes on a built slide carry the same shape id.

A reference to a shape names it by its slide-local ``p:cNvPr/@id``: an animation
target, a connector's endpoints, a hyperlink. Shapes built from JSON are numbered
by python-pptx from the ids the slide holds at that moment, and a group or shape
the import kept as verbatim XML is appended afterwards with the ids it had in the
source file. Rebuilding a real imported deck therefore put one id on two shapes.

The raw XML keeps its ids — references inside it name shapes by them — so it is
the built shapes that move. Both of python-pptx's numbering rules are involved: a
shape takes one past the highest id in the slide, a group fills the lowest gap.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from lxml import etree

from sdpm.engine.builder import PPTXBuilder
from sdpm.engine.builder.shape_ids import (
    free_shape_ids,
    is_raw_xml_element,
    raw_xml_shape_ids,
)

_NS_P = "http://schemas.openxmlformats.org/presentationml/2006/main"
_NS_A = "http://schemas.openxmlformats.org/drawingml/2006/main"
P = f"{{{_NS_P}}}"
A = f"{{{_NS_A}}}"
TEMPLATE = Path(__file__).resolve().parent.parent / "sdpm" / "templates" / "blank-light.pptx"


def _builder() -> PPTXBuilder:
    return PPTXBuilder(
        str(TEMPLATE),
        fonts={"fullwidth": "Meiryo", "halfwidth": "Arial"},
        default_text_color="#000000",
        auto_spacing=False,
    )


def _shape(x: int = 100, **keys) -> dict:
    return {"type": "shape", "shape": "rect", "x": x, "y": 100,
            "width": 120, "height": 80, **keys}


def _group_xml(*shape_ids: int, name: str = "kept", group_id: int = 90,
               connector: tuple[int, int] | None = None) -> str:
    """A ``p:grpSp`` holding one shape per id, as the import keeps it.

    ``connector`` adds a ``p:cxnSp`` whose endpoints name two of those ids, which
    is what a rebuild breaks if the ids inside this XML are renumbered.
    """
    shapes = "".join(
        f'<p:sp><p:nvSpPr><p:cNvPr id="{sid}" name="kept-{sid}"/><p:cNvSpPr/><p:nvPr/>'
        f'</p:nvSpPr><p:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="100" cy="100"/>'
        "</a:xfrm></p:spPr></p:sp>"
        for sid in shape_ids
    )
    cxn = ""
    if connector is not None:
        start, end = connector
        cxn = (
            '<p:cxnSp><p:nvCxnSpPr><p:cNvPr id="99" name="line"/>'
            f'<p:cNvCxnSpPr><a:stCxn id="{start}" idx="0"/><a:endCxn id="{end}" idx="0"/>'
            "</p:cNvCxnSpPr><p:nvPr/></p:nvCxnSpPr><p:spPr/></p:cxnSp>"
        )
    return (
        f'<p:grpSp xmlns:p="{_NS_P}" xmlns:a="{_NS_A}">'
        f'<p:nvGrpSpPr><p:cNvPr id="{group_id}" name="{name}"/><p:cNvGrpSpPr/><p:nvPr/>'
        "</p:nvGrpSpPr>"
        '<p:grpSpPr><a:xfrm rot="600000"><a:off x="0" y="0"/><a:ext cx="500" cy="500"/>'
        '<a:chOff x="0" y="0"/><a:chExt cx="500" cy="500"/></a:xfrm></p:grpSpPr>'
        f"{shapes}{cxn}"
        "</p:grpSp>"
    )


def _built(*elements: dict):
    slide = _builder().add_slide({"layout": "Blank", "elements": list(elements)})
    return slide._element.find(f"{P}cSld/{P}spTree")


def _ids(tree) -> list[str]:
    return [props.get("id") for props in tree.iter(f"{P}cNvPr")]


def _named(tree, name: str) -> etree._Element:
    for props in tree.iter(f"{P}cNvPr"):
        if props.get("name") == name:
            return props
    raise AssertionError(f"no shape named {name!r} among {[p.get('name') for p in tree.iter(f'{P}cNvPr')]}")


class TestWhichIdsAreReserved:
    def test_a_kept_group_reserves_itself_and_its_members(self):
        assert raw_xml_shape_ids([{"type": "group", "_groupXml": _group_xml(2, 3, group_id=7)}]) == {7, 2, 3}

    def test_a_raw_shape_reserves_its_id(self):
        xml = (f'<p:sp xmlns:p="{_NS_P}"><p:nvSpPr><p:cNvPr id="4" name="w"/><p:cNvSpPr/>'
               "<p:nvPr/></p:nvSpPr><p:spPr/></p:sp>")
        assert raw_xml_shape_ids([{"type": "rawShape", "_shapeXml": xml}]) == {4}

    def test_raw_xml_inside_a_built_group_is_reserved_too(self):
        elements = [{"type": "group", "elements": [
            _shape(), {"type": "group", "_groupXml": _group_xml(5, group_id=6)}]}]
        assert raw_xml_shape_ids(elements) == {5, 6}

    def test_a_slide_with_no_raw_xml_reserves_nothing(self):
        assert raw_xml_shape_ids([_shape(), {"type": "group", "elements": [_shape()]}]) == set()

    def test_unreadable_xml_reserves_nothing_and_does_not_raise(self):
        # The injection site reports it; this pass is not where that is decided.
        assert raw_xml_shape_ids([{"type": "group", "_groupXml": "<p:grpSp"}]) == set()

    @pytest.mark.parametrize("elem, expected", [
        ({"type": "group", "_groupXml": "<p:grpSp/>"}, True),
        ({"type": "rawShape", "_shapeXml": "<p:sp/>"}, True),
        ({"type": "group", "elements": []}, False),
        ({"type": "group", "_groupXml": ""}, False),
        ({"type": "shape"}, False),
    ])
    def test_which_elements_are_written_from_raw_xml(self, elem, expected):
        assert is_raw_xml_element(elem) is expected


class TestABuiltSlide:
    def test_a_shape_does_not_take_an_id_the_kept_group_brings(self):
        # 2 and 3 are what the first built shapes would be numbered.
        tree = _built(_shape(), _shape(300), {"type": "group", "_groupXml": _group_xml(2, 3)})
        ids = _ids(tree)
        assert len(ids) == len(set(ids)), ids
        assert {_named(tree, "kept-2").get("id"), _named(tree, "kept-3").get("id")} == {"2", "3"}

    def test_a_built_group_does_not_take_an_id_the_kept_group_brings(self):
        # A group fills the lowest free id, so it reaches ids a shape never would.
        tree = _built({"type": "group", "elements": [_shape(), _shape(300)]},
                      {"type": "group", "_groupXml": _group_xml(2, 3, 4, 5, 6)})
        ids = _ids(tree)
        assert len(ids) == len(set(ids)), ids

    def test_a_child_of_a_built_group_does_not_take_one_either(self):
        # The inner group comes first, so its children are the first shapes of the
        # slide and are numbered 2 and 3 before anything else has moved.
        tree = _built({"type": "group", "elements": [
            {"type": "group", "elements": [_shape(300), _shape(500)]}, _shape()]},
            {"type": "group", "_groupXml": _group_xml(2, 3)})
        ids = _ids(tree)
        assert len(ids) == len(set(ids)), ids
        assert {_named(tree, "kept-2").get("id"), _named(tree, "kept-3").get("id")} == {"2", "3"}

    def test_a_kept_group_inside_a_built_group_keeps_every_id_in_it(self):
        tree = _built({"type": "group", "elements": [
            _shape(), {"type": "group", "_groupXml": _group_xml(2, 3)}]})
        ids = _ids(tree)
        assert len(ids) == len(set(ids)), ids
        assert _named(tree, "kept").get("id") == "90"
        assert {_named(tree, "kept-2").get("id"), _named(tree, "kept-3").get("id")} == {"2", "3"}

    def test_a_placeholder_does_not_keep_an_id_the_kept_group_brings(self):
        builder = PPTXBuilder(
            str(TEMPLATE), fonts={"fullwidth": "Meiryo", "halfwidth": "Arial"},
            default_text_color="#000000", auto_spacing=False, keep_empty_placeholders=True,
        )
        slide = builder.add_slide({
            "layout": "Title and Content",
            "title": "t",
            "elements": [{"type": "group", "_groupXml": _group_xml(2, 3, 4)}],
        })
        tree = slide._element.find(f"{P}cSld/{P}spTree")
        ids = _ids(tree)
        assert len(ids) == len(set(ids)), ids
        # The two cloned from the layout would have been numbered 2 and 3.
        cloned = [_named(tree, name).get("id") for name in ("Title 1", "Content Placeholder 2")]
        assert not {int(one) for one in cloned} & {2, 3, 4}, cloned
        assert {_named(tree, f"kept-{n}").get("id") for n in (2, 3, 4)} == {"2", "3", "4"}

    def test_the_kept_group_keeps_its_own_id(self):
        tree = _built(_shape(), {"type": "group", "_groupXml": _group_xml(2, 3)})
        assert _named(tree, "kept").get("id") == "90"

    def test_the_sp_tree_keeps_its_own_id(self):
        tree = _built(_shape(), {"type": "group", "_groupXml": _group_xml(2, 3)})
        assert tree.find(f"{P}nvGrpSpPr/{P}cNvPr").get("id") == "1"

    def test_a_connector_inside_the_kept_group_still_names_its_two_shapes(self):
        tree = _built(_shape(), _shape(300),
                      {"type": "group", "_groupXml": _group_xml(2, 3, connector=(2, 3))})
        endpoints = {tree.find(f".//{A}stCxn").get("id"), tree.find(f".//{A}endCxn").get("id")}
        assert endpoints == {_named(tree, "kept-2").get("id"), _named(tree, "kept-3").get("id")}

    def test_a_slide_with_no_raw_xml_is_numbered_as_before(self):
        # Still the unbroken run from 1 that python-pptx hands out on its own:
        # with nothing reserved, no shape is moved.
        tree = _built(_shape(), _shape(300), {"type": "group", "elements": [_shape(500)]})
        ids = _ids(tree)
        assert sorted(ids, key=int) == [str(n) for n in range(1, len(ids) + 1)], ids


class TestTheMoveItself:
    def test_nothing_is_reserved_so_nothing_moves(self):
        tree = _built(_shape())
        before = _ids(tree)
        free_shape_ids(tree, list(tree), set())
        assert _ids(tree) == before

    def test_a_moved_id_lands_clear_of_both_the_tree_and_the_reserved_set(self):
        tree = _built(_shape())
        shape = [node for node in tree if node.tag == f"{P}sp"][0]
        shape.find(f"{P}nvSpPr/{P}cNvPr").set("id", "4")
        free_shape_ids(tree, [shape], {4, 5, 9})
        assert shape.find(f"{P}nvSpPr/{P}cNvPr").get("id") == "10"

    def test_a_descendant_of_a_moved_node_is_left_alone(self):
        # Those are either shapes already moved by the call for their own element,
        # or members of raw XML, whose ids have to stay as the source wrote them.
        tree = _built({"type": "group", "elements": [_shape(), _shape(300)]})
        group = [node for node in tree if node.tag == f"{P}grpSp"][0]
        inner = [props.get("id") for props in group.iter(f"{P}cNvPr")][1:]
        free_shape_ids(tree, [group], {int(group.find(f"{P}nvGrpSpPr/{P}cNvPr").get("id"))})
        assert [props.get("id") for props in group.iter(f"{P}cNvPr")][1:] == inner
