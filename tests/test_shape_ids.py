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

import json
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
_NS_MC = "http://schemas.openxmlformats.org/markup-compatibility/2006"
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


class TestRawXmlThatArrivesThroughAnInclude:
    """An ``include`` is replaced by the elements of the file it names, and an imported
    group can be one of them. The ids were collected from the slide as written, where the
    include is still one entry with no XML in it, so nothing of that group was reserved
    and built shapes landed on its ids as they did before any of this."""

    def _built(self, tmp_path: Path, included, shapes: int = 8):
        (tmp_path / "inc.json").write_text(json.dumps(included), encoding="utf-8")
        builder = PPTXBuilder(
            str(TEMPLATE), fonts={"fullwidth": "Meiryo", "halfwidth": "Arial"},
            default_text_color="#000000", auto_spacing=False, base_dir=tmp_path,
        )
        elements = [_shape(100 + 20 * n) for n in range(shapes)]
        elements.append({"type": "include", "src": "inc.json"})
        slide = builder.add_slide({"layout": "Blank", "elements": elements})
        return slide._element.find(f"{P}cSld/{P}spTree")

    def test_a_kept_group_in_an_included_file_keeps_its_ids_to_itself(self, tmp_path: Path):
        tree = self._built(tmp_path, [{"type": "group", "_groupXml": _group_xml(4, 5, 6, 7)}])
        ids = _ids(tree)
        assert len(ids) == len(set(ids)), ids
        assert {_named(tree, f"kept-{n}").get("id") for n in (4, 5, 6, 7)} == {"4", "5", "6", "7"}

    def test_the_same_when_the_file_holds_its_elements_under_a_key(self, tmp_path: Path):
        included = {"elements": [{"type": "group", "_groupXml": _group_xml(4, 5, 6, 7)}]}
        tree = self._built(tmp_path, included)
        ids = _ids(tree)
        assert len(ids) == len(set(ids)), ids
        assert {_named(tree, f"kept-{n}").get("id") for n in (4, 5, 6, 7)} == {"4", "5", "6", "7"}

    def test_a_raw_shape_in_an_included_file_too(self, tmp_path: Path):
        xml = (f'<p:sp xmlns:p="{_NS_P}" xmlns:a="{_NS_A}"><p:nvSpPr><p:cNvPr id="3" name="kept-3"/>'
               "<p:cNvSpPr/><p:nvPr/></p:nvSpPr><p:spPr/></p:sp>")
        tree = self._built(tmp_path, [{"type": "rawShape", "_shapeXml": xml}])
        ids = _ids(tree)
        assert len(ids) == len(set(ids)), ids
        assert _named(tree, "kept-3").get("id") == "3"

    def test_a_placeholder_gives_way_to_an_included_group_as_well(self, tmp_path: Path):
        (tmp_path / "inc.json").write_text(
            json.dumps([{"type": "group", "_groupXml": _group_xml(2, 3, 4)}]), encoding="utf-8")
        builder = PPTXBuilder(
            str(TEMPLATE), fonts={"fullwidth": "Meiryo", "halfwidth": "Arial"},
            default_text_color="#000000", auto_spacing=False, base_dir=tmp_path,
            keep_empty_placeholders=True,
        )
        slide = builder.add_slide({"layout": "Title and Content",
                                   "placeholders": {"0": "The title"},
                                   "elements": [{"type": "include", "src": "inc.json"}]})
        tree = slide._element.find(f"{P}cSld/{P}spTree")
        ids = _ids(tree)
        assert len(ids) == len(set(ids)), ids
        assert {_named(tree, f"kept-{n}").get("id") for n in (2, 3, 4)} == {"2", "3", "4"}
        # The placeholders move after they are filled, and what was written stays: the
        # title is still the title, under another number.
        title = _named(tree, "Title 1")
        assert int(title.get("id")) not in {2, 3, 4}, title.get("id")
        assert title.getparent().getparent().find(f".//{A}t").text == "The title"


def _alternate_content(shape_id: int, *, second: int | None = None) -> etree._Element:
    """An ``mc:AlternateContent`` as a slide holds one: the same shape twice, once for a
    reader that knows the content and once as a plain picture for one that does not, both
    under one id. ``second`` adds another pair in the same node."""
    def pair(sid: int) -> tuple[str, str]:
        return (
            f'<p:graphicFrame><p:nvGraphicFramePr><p:cNvPr id="{sid}" name="block-{sid}"/>'
            "<p:cNvGraphicFramePr/><p:nvPr/></p:nvGraphicFramePr></p:graphicFrame>",
            f'<p:pic><p:nvPicPr><p:cNvPr id="{sid}" name="block-{sid}"/><p:cNvPicPr/><p:nvPr/>'
            "</p:nvPicPr><p:blipFill/><p:spPr/></p:pic>",
        )
    pairs = [pair(shape_id)] + ([pair(second)] if second is not None else [])
    return etree.fromstring(
        f'<mc:AlternateContent xmlns:mc="{_NS_MC}" xmlns:p="{_NS_P}" xmlns:a="{_NS_A}">'
        f'<mc:Choice Requires="we">{"".join(one[0] for one in pairs)}</mc:Choice>'
        f'<mc:Fallback>{"".join(one[1] for one in pairs)}</mc:Fallback>'
        "</mc:AlternateContent>")


class TestAShapeHeldTwice:
    """An ``mc:AlternateContent`` is not a shape, and its ids sit one level further down
    than a shape's. Looked for where a shape keeps its own, there was nothing to move, and
    a block that had taken a reserved id kept it."""

    def _in_a_slide(self, node):
        tree = _built(_shape())
        tree.append(node)
        return tree

    def test_both_branches_move_and_to_the_same_id(self):
        node = _alternate_content(5)
        tree = self._in_a_slide(node)
        free_shape_ids(tree, [node], {5})
        ids = [props.get("id") for props in node.iter(f"{P}cNvPr")]
        assert len(set(ids)) == 1, f"the two branches no longer share an id: {ids}"
        assert ids[0] != "5", "the block kept the id that was reserved"
        others = [props.get("id") for props in tree.iter(f"{P}cNvPr") if props.getparent().getparent().getparent() is tree]
        assert ids[0] not in others, f"{ids[0]} is already another shape's id"

    def test_an_id_that_is_not_reserved_stays(self):
        node = _alternate_content(5)
        tree = self._in_a_slide(node)
        free_shape_ids(tree, [node], {6})
        assert [props.get("id") for props in node.iter(f"{P}cNvPr")] == ["5", "5"]

    def test_two_shapes_in_one_node_move_as_two_pairs(self):
        node = _alternate_content(5, second=6)
        tree = self._in_a_slide(node)
        free_shape_ids(tree, [node], {5, 6})
        choice = [props.get("id") for props in node[0].iter(f"{P}cNvPr")]
        fallback = [props.get("id") for props in node[1].iter(f"{P}cNvPr")]
        assert choice == fallback, f"{choice} against {fallback}"
        assert len(set(choice)) == 2 and not {"5", "6"} & set(choice), choice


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


def _video_slide(tmp_path: Path, *elements: dict):
    """A slide built in a deck folder that holds a video file. Returns ``p:sld``."""
    (tmp_path / "clip.mp4").write_bytes(b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 64)
    builder = PPTXBuilder(
        str(TEMPLATE), fonts={"fullwidth": "Meiryo", "halfwidth": "Arial"},
        default_text_color="#000000", auto_spacing=False, base_dir=tmp_path,
    )
    return builder.add_slide({"layout": "Blank", "elements": list(elements)})._element


def _video(x: int = 100) -> dict:
    return {"type": "video", "src": "clip.mp4", "x": x, "y": 100, "width": 320, "height": 180}


def _play_nodes(slide) -> list[str]:
    """The shape id each video play node in the slide's timing names."""
    return [target.get("spid") for target in slide.iter(f"{P}spTgt")]


def _video_ids(slide) -> list[str]:
    return [pic.find(f"{P}nvPicPr/{P}cNvPr").get("id") for pic in slide.iter(f"{P}pic")]


class TestAVideoTakesItsPlayNodeWithIt:
    """A video's play node names the video by its shape id, and is written first.

    python-pptx's ``add_movie`` puts the node into ``p:timing`` when it creates the
    picture. A picture then moved off an id the raw XML brings left the node on the
    old id — which is the raw shape's — so the play control belonged to a rectangle
    inside an imported group and the video had none. No two shapes shared an id, so
    nothing that only looks for duplicates could see it.
    """

    def test_the_fixture_puts_the_video_on_an_id_the_kept_group_brings(self, tmp_path: Path):
        """Without this the tests below would pass by never moving anything."""
        alone = _video_slide(tmp_path, _video())
        assert _video_ids(alone) == ["2"] and _play_nodes(alone) == ["2"]

    def test_a_moved_video_is_still_what_its_play_node_names(self, tmp_path: Path):
        slide = _video_slide(tmp_path, _video(), {"type": "group", "_groupXml": _group_xml(2, 3)})
        (video,) = _video_ids(slide)
        assert video not in {"2", "3", "90"}, "the video stayed on an id the kept group brings"
        assert _play_nodes(slide) == [video]
        ids = _ids(slide)
        assert len(ids) == len(set(ids)), ids

    def test_two_videos_each_keep_their_own(self, tmp_path: Path):
        slide = _video_slide(
            tmp_path, _video(), _video(500), {"type": "group", "_groupXml": _group_xml(2, 3)},
        )
        videos = _video_ids(slide)
        assert len(set(videos)) == 2 and not {"2", "3", "90"} & set(videos), videos
        assert _play_nodes(slide) == videos, "each play node names its own video, in order"

    def test_the_second_video_moves_while_the_first_stays(self, tmp_path: Path):
        """The node to follow is not always the first one in the timing.

        The first video is on 2, which nothing reserves. The second is on 3, which
        the kept group brings, so it is the second play node that has to follow.
        """
        slide = _video_slide(
            tmp_path, _video(), _video(500), {"type": "group", "_groupXml": _group_xml(3, 4)},
        )
        first, second = _video_ids(slide)
        assert first == "2" and second not in {"3", "4", "90"}, (first, second)
        assert _play_nodes(slide) == [first, second]

    def test_a_video_inside_a_built_group_too(self, tmp_path: Path):
        slide = _video_slide(
            tmp_path,
            {"type": "group", "elements": [_video(), _shape(500)]},
            {"type": "group", "_groupXml": _group_xml(2, 3, 4)},
        )
        (video,) = _video_ids(slide)
        assert video not in {"2", "3", "4", "90"}
        assert _play_nodes(slide) == [video]

    def test_a_video_that_did_not_move_is_left_as_it_was(self, tmp_path: Path):
        slide = _video_slide(tmp_path, _video(), {"type": "group", "_groupXml": _group_xml(7, 8)})
        assert _video_ids(slide) == ["2"] and _play_nodes(slide) == ["2"]

    def test_only_the_moved_shapes_node_is_retargeted(self, tmp_path: Path):
        """A node that names another shape keeps naming it.

        The second video is on an id nothing reserves, so it stays, and its play
        node must not be touched when the first one moves.
        """
        slide = _video_slide(tmp_path, _video(), _video(500))
        tree = slide.find(f"{P}cSld/{P}spTree")
        first, second = list(tree.iter(f"{P}pic"))
        assert _video_ids(slide) == ["2", "3"] and _play_nodes(slide) == ["2", "3"]
        free_shape_ids(tree, [first], {2})
        moved = first.find(f"{P}nvPicPr/{P}cNvPr").get("id")
        assert moved not in {"2", "3"}
        assert _play_nodes(slide) == [moved, "3"]
        assert second.find(f"{P}nvPicPr/{P}cNvPr").get("id") == "3"
