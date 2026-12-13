# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""An effect can target a shape inside a group, and not only the group as a whole.

A ``group`` is written as a real ``p:grpSp``. Its children are built by the ordinary
element paths and then moved into it, so a child is a shape with an id of its own, and
PowerPoint animates a group member like any other shape. Three places had to agree:

* the build registers a child that carries an ``id`` or ``morphId``, as it does a
  top-level element;
* the import puts the logical id of a targeted member on the child that recreates it;
* a group the import keeps as its own XML (``_groupXml``: rotated, a fill of its own,
  scaled vector art) is written back from that string and its children are not read, so
  the ids of its members go on the group (``_groupMemberIds``), keyed by the shape id
  each member has inside that XML.

Before this, only top-level shapes could be named. A deck with a video inside a group
could be built and then not imported: a media node targets its shape, and the import
refuses a target it cannot put a name on.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from lxml import etree
from pptx import Presentation

from sdpm.engine.builder import PPTXBuilder
from sdpm.engine.converter.pipeline import pptx_to_json
from sdpm.engine.timing.identity import (
    GROUP_MEMBER_IDS_KEY,
    IdentityError,
    morph_shape_name,
    read_identity_extension,
)
from sdpm.engine.timing.model import validate_slide_motion
from sdpm.engine.timing.reader import apply_motion_to_slide_json, read_slide_motion
from sdpm.engine.timing.writer import TimingWriteError

A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
TEMPLATE = Path(__file__).resolve().parent.parent / "sdpm" / "templates" / "blank-dark.pptx"


def _effect(effect_id: str, element: str) -> dict:
    return {
        "id": effect_id,
        "target": {"element": element},
        "preset": {"category": "entrance", "effect": "fade"},
        "start": {"type": "onPageClick", "delayMs": 0},
        "timing": {"durationMs": 500},
    }


def _box(x: int = 100, **keys) -> dict:
    return {"type": "shape", "shape": "rectangle", "x": x, "y": 100, "width": 300,
            "height": 200, "fill": "#333333", **keys}


def _slide(elements: list[dict], *targets: str) -> dict:
    slide = {"id": "s", "layout": "Blank", "elements": elements}
    if targets:
        slide["animations"] = {"mainSequence": [_effect(f"show-{t}", t) for t in targets]}
    return slide


def _builder(base_dir: Path | None = None, *, motion: bool = True) -> PPTXBuilder:
    return PPTXBuilder(
        TEMPLATE, fonts={"fullwidth": "Meiryo", "halfwidth": "Arial"},
        default_text_color="#FFFFFF", base_dir=base_dir,
        animations_enabled=motion, transitions_enabled=motion,
    )


def _built(slide_def: dict, base_dir: Path | None = None, *, motion: bool = True):
    """Build one slide and return its ``p:sld`` element."""
    builder = _builder(base_dir, motion=motion)
    builder.add_slide(slide_def)
    return builder.prs.slides[0]._element


def _targets(slide_el) -> list[str]:
    """Shape ids the slide's object animations point at, media nodes left out."""
    timing = slide_el.find(f"{P}timing")
    if timing is None:
        return []
    media = {t.get("spid") for node in timing.iter(f"{P}cMediaNode") for t in node.iter(f"{P}spTgt")}
    return sorted({t.get("spid") for t in timing.iter(f"{P}spTgt")} - media)


def _shapes(slide_el) -> dict[str, etree._Element]:
    """Every shape node on the slide by its ``p:cNvPr/@id``."""
    out = {}
    for props in slide_el.find(f"{P}cSld/{P}spTree").iter(f"{P}cNvPr"):
        out.setdefault(props.get("id"), props.getparent().getparent())
    return out


def _named(slide_el, logical_id: str) -> etree._Element:
    """The one shape that carries ``logical_id`` in its identity extension."""
    (shape,) = [s for s in _shapes(slide_el).values()
                if read_identity_extension(s).get("element") == logical_id]
    return shape


def _shape_id(shape) -> str:
    return next(shape.iter(f"{P}cNvPr")).get("id")


def _depth(shape) -> int:
    """How many groups the shape is inside."""
    return sum(1 for ancestor in shape.iterancestors() if ancestor.tag == f"{P}grpSp")


class TestBuild:
    def test_an_effect_can_target_a_child_of_a_group(self):
        slide_el = _built(_slide([{"type": "group", "elements": [_box(id="box"), _box(500)]}], "box"))
        box = _named(slide_el, "box")
        assert _depth(box) == 1 and box.tag == f"{P}sp"
        assert _targets(slide_el) == [_shape_id(box)]

    def test_a_child_of_a_group_inside_a_group(self):
        slide_el = _built(_slide([{"type": "group", "elements": [
            _box(900), {"type": "group", "elements": [_box(id="deep"), _box(500)]}]}], "deep"))
        deep = _named(slide_el, "deep")
        assert _depth(deep) == 2
        assert _targets(slide_el) == [_shape_id(deep)]

    def test_an_id_on_a_nested_group_names_that_group(self):
        slide_el = _built(_slide([{"type": "group", "elements": [
            _box(900), {"type": "group", "id": "pair", "elements": [_box(), _box(500)]}]}], "pair"))
        pair = _named(slide_el, "pair")
        assert pair.tag == f"{P}grpSp" and _depth(pair) == 1
        assert _targets(slide_el) == [_shape_id(pair)]

    def test_a_group_and_one_of_its_children_are_two_targets(self):
        slide_el = _built(_slide(
            [{"type": "group", "id": "figure", "elements": [_box(id="box"), _box(500)]}],
            "figure", "box"))
        figure, box = _named(slide_el, "figure"), _named(slide_el, "box")
        assert figure.tag == f"{P}grpSp" and box.getparent() is figure
        assert _targets(slide_el) == sorted([_shape_id(figure), _shape_id(box)])

    def test_one_id_on_a_child_and_on_another_element_is_refused(self):
        with pytest.raises(IdentityError, match="duplicate element id 'box'"):
            _built(_slide([_box(900, id="box"), {"type": "group", "elements": [_box(id="box")]}]))

    def test_a_morph_id_on_a_child_names_its_shape_for_morph(self):
        slide_el = _built(_slide([{"type": "group", "elements": [_box(morphId="card"), _box(500)]}]))
        names = [props.get("name") for props in slide_el.iter(f"{P}cNvPr")]
        assert names.count(morph_shape_name("card")) == 1

    def test_a_morph_id_on_a_group_names_the_group_and_not_what_is_in_it(self):
        """The Morph name goes on every shape that shares the named shape's id, which is how an
        interactive block's web view and its picture both get it. A group's members are under
        the group and have ids of their own: named too, they would be three shapes with one
        Morph name on a slide."""
        slide_el = _built(_slide([{"type": "group", "morphId": "figure", "elements": [_box(), _box(500)]}]))
        named = [props for props in slide_el.iter(f"{P}cNvPr") if props.get("name") == morph_shape_name("figure")]
        assert len(named) == 1
        assert named[0].getparent().getparent().tag == f"{P}grpSp"

    def test_with_motion_off_an_id_on_a_child_writes_nothing(self):
        # Identity is metadata for motion. A deck that moves nothing gets none of it.
        plain = _built(_slide([{"type": "group", "elements": [_box(), _box(500)]}]), motion=False)
        named = _built(_slide([{"type": "group", "elements": [_box(id="box"), _box(500)]}]),
                       motion=False)
        assert etree.tostring(named) == etree.tostring(plain)

    def test_a_target_in_a_group_whose_child_was_not_named_is_still_unknown(self):
        with pytest.raises(TimingWriteError, match="unknown animation target 'box'"):
            _built(_slide([{"type": "group", "elements": [_box(), _box(500)]}], "box"))


def _kept_group(member_ids: dict | None = None) -> tuple[dict, dict[str, str]]:
    """A group element carrying its own XML, as the import writes one, and the shape id
    of each of its two members by name."""
    slide_el = _built(_slide([{"type": "group", "elements": [_box(), _box(500)]}]), motion=False)
    group = slide_el.find(f"{P}cSld/{P}spTree/{P}grpSp")
    ids = {props.get("name"): props.get("id") for props in group.iter(f"{P}cNvPr")
           if props.getparent().tag != f"{P}nvGrpSpPr"}
    element = {"type": "group", "_groupXml": etree.tostring(group, encoding="unicode"),
               "elements": [_box(), _box(500)]}
    if member_ids is not None:
        element[GROUP_MEMBER_IDS_KEY] = member_ids
    return element, ids


class TestBuildFromKeptXml:
    """A group written back from ``_groupXml``: its children are not built, so the ids of
    its members are on the group, keyed by the shape id inside that XML."""

    def test_a_member_is_found_by_the_shape_id_it_has_in_the_xml(self):
        element, ids = _kept_group()
        first, second = sorted(ids.values(), key=int)
        element[GROUP_MEMBER_IDS_KEY] = {second: "box"}
        slide_el = _built(_slide([element], "box"))
        box = _named(slide_el, "box")
        assert _depth(box) == 1 and _shape_id(box) == second
        assert _targets(slide_el) == [second]

    def test_an_id_on_a_child_is_not_what_names_a_member(self):
        # The XML is what is built. A child of such a group is there to be read.
        element, _ = _kept_group()
        element["elements"][0]["id"] = "box"
        with pytest.raises(TimingWriteError, match="unknown animation target 'box'"):
            _built(_slide([element], "box"))

    def test_a_member_id_that_names_no_shape_stops_the_build(self):
        element, _ = _kept_group({"999": "box"})
        with pytest.raises(TimingWriteError, match="'box'.*produced no shape"):
            _built(_slide([element], "box"))

    def test_a_member_id_another_element_also_carries_is_refused(self):
        element, ids = _kept_group()
        element[GROUP_MEMBER_IDS_KEY] = {next(iter(ids.values())): "box"}
        with pytest.raises(IdentityError, match="duplicate element id 'box'"):
            _built(_slide([_box(900, id="box"), element]))


def _grouped_source(tmp_path: Path, *, turn: bool = False, morph_id: str | None = None) -> Path:
    """A deck whose animated shape sits inside a group, as PowerPoint's Group command
    leaves it: one slide built flat with "box" animated, then both shapes moved into a
    ``p:grpSp``. ``turn`` rotates the group, which makes the import keep it as XML;
    ``morph_id`` gives the other member the ``!!`` name sdpm writes for that morphId."""
    builder = _builder(tmp_path)
    builder.add_slide(_slide([_box(id="box"), _box(500)], "box"))
    flat = tmp_path / "flat.pptx"
    builder.save(flat)

    prs = Presentation(str(flat))
    slide = prs.slides[0]
    group = slide.shapes.add_group_shape([s for s in slide.shapes if not s.is_placeholder])
    if turn:
        group._element.find(f"{P}grpSpPr/{A}xfrm").set("rot", "600000")
    if morph_id:
        other = group._element.findall(f"{P}sp")[1]
        other.find(f"{P}nvSpPr/{P}cNvPr").set("name", morph_shape_name(morph_id))
    out = tmp_path / "grouped.pptx"
    prs.save(str(out))
    return out


def _imported(tmp_path: Path, source: Path) -> dict:
    return pptx_to_json(source, tmp_path / "imported")["slides"][0]


def _source_target_name(source: Path) -> str:
    slide_el = Presentation(str(source)).slides[0]._element
    (spid,) = _targets(slide_el)
    return next(_shapes(slide_el)[spid].iter(f"{P}cNvPr")).get("name")


class TestImport:
    def test_a_targeted_member_gets_its_id_on_the_child_that_builds_it(self, tmp_path):
        slide = _imported(tmp_path, _grouped_source(tmp_path))
        (group,) = slide["elements"]
        assert group["type"] == "group" and "_groupXml" not in group and "id" not in group
        assert [child.get("id") for child in group["elements"]] == ["box", None]
        assert [e["target"] for e in slide["animations"]["mainSequence"]] == [{"element": "box"}]
        assert validate_slide_motion(slide) == []

    def test_the_rebuilt_deck_animates_the_same_member(self, tmp_path):
        source = _grouped_source(tmp_path)
        slide_el = _built(_imported(tmp_path, source), tmp_path / "imported")
        (spid,) = _targets(slide_el)
        target = _shapes(slide_el)[spid]
        assert next(target.iter(f"{P}cNvPr")).get("name") == _source_target_name(source)
        assert _depth(target) == 1

    def test_a_morph_name_on_a_member_comes_back_as_the_childs_morph_id(self, tmp_path):
        slide = _imported(tmp_path, _grouped_source(tmp_path, morph_id="partner"))
        (group,) = slide["elements"]
        assert [child.get("morphId") for child in group["elements"]] == [None, "partner"]

    def test_a_group_with_a_video_in_it_imports(self, tmp_path):
        # A media node targets its shape, so every video is a timing target. Inside a
        # group it had no node to name, and the import of a deck sdpm built stopped.
        (tmp_path / "v.mp4").write_bytes(b"FAKE_MP4")
        builder = _builder(tmp_path, motion=False)
        builder.add_slide(_slide([{"type": "group", "elements": [
            _box(), {"type": "video", "src": "v.mp4", "x": 800, "y": 100, "width": 320, "height": 180},
        ]}]))
        builder.save(tmp_path / "video.pptx")
        slide = _imported(tmp_path, tmp_path / "video.pptx")
        (group,) = slide["elements"]
        assert [child["type"] for child in group["elements"]] == ["shape", "video"]


class TestImportOfAGroupKeptAsXml:
    def test_a_targeted_member_is_named_on_the_group(self, tmp_path):
        source = _grouped_source(tmp_path, turn=True)
        slide = _imported(tmp_path, source)
        (group,) = slide["elements"]
        assert "_groupXml" in group
        (spid,) = _targets(Presentation(str(source)).slides[0]._element)
        assert group[GROUP_MEMBER_IDS_KEY] == {spid: "box"}
        # Not on a child: nothing reads those when the group is written back.
        assert [child.get("id") for child in group["elements"]] == [None, None]
        assert [e["target"] for e in slide["animations"]["mainSequence"]] == [{"element": "box"}]
        assert validate_slide_motion(slide) == []

    def test_the_rebuilt_deck_animates_the_same_member(self, tmp_path):
        source = _grouped_source(tmp_path, turn=True)
        slide_el = _built(_imported(tmp_path, source), tmp_path / "imported")
        (spid,) = _targets(slide_el)
        target = _shapes(slide_el)[spid]
        assert next(target.iter(f"{P}cNvPr")).get("name") == _source_target_name(source)
        assert _depth(target) == 1 and target.getparent().find(f"{P}grpSpPr/{A}xfrm").get("rot")

    def test_a_morph_name_in_it_does_not_stop_the_import(self, tmp_path):
        # The name is in the XML that is written back, so there is nothing to place.
        # It used to be "a morphId that produced no slide JSON node", and an error.
        source = _grouped_source(tmp_path, turn=True, morph_id="partner")
        slide = _imported(tmp_path, source)
        (group,) = slide["elements"]
        assert "morphId" not in group and all("morphId" not in c for c in group["elements"])
        slide_el = _built(slide, tmp_path / "imported")
        names = [props.get("name") for props in slide_el.iter(f"{P}cNvPr")]
        assert names.count(morph_shape_name("partner")) == 1

    def test_an_untargeted_kept_group_gets_no_member_ids(self, tmp_path):
        builder = _builder(tmp_path)
        builder.add_slide(_slide([_box(900, id="solo"), _box(), _box(500)], "solo"))
        builder.save(tmp_path / "flat.pptx")
        prs = Presentation(str(tmp_path / "flat.pptx"))
        slide = prs.slides[0]
        members = [s for s in slide.shapes if not s.is_placeholder][1:]
        slide.shapes.add_group_shape(members)._element.find(f"{P}grpSpPr/{A}xfrm").set("rot", "600000")
        prs.save(str(tmp_path / "grouped.pptx"))

        imported = _imported(tmp_path, tmp_path / "grouped.pptx")
        (group,) = [e for e in imported["elements"] if e["type"] == "group"]
        assert "_groupXml" in group and GROUP_MEMBER_IDS_KEY not in group


class TestMinimalImportOfAGroupKeptAsXml:
    """The minimal output drops ``_groupXml``, so the group is built from its children."""

    def _imported(self, tmp_path):
        source = _grouped_source(tmp_path, turn=True)
        return source, pptx_to_json(source, tmp_path / "imported", minimal=True)["slides"][0]

    def test_a_targeted_member_is_named_on_its_child(self, tmp_path):
        _, slide = self._imported(tmp_path)
        (group,) = slide["elements"]
        assert "_groupXml" not in group and GROUP_MEMBER_IDS_KEY not in group
        assert [child.get("id") for child in group["elements"]] == ["box", None]
        assert validate_slide_motion(slide) == []

    def test_the_rebuilt_deck_animates_the_same_member(self, tmp_path):
        source, slide = self._imported(tmp_path)
        slide_el = _built(slide, tmp_path / "imported")
        (spid,) = _targets(slide_el)
        target = _shapes(slide_el)[spid]
        assert next(target.iter(f"{P}cNvPr")).get("name") == _source_target_name(source)
        assert _depth(target) == 1


class TestWhichNodeIsNamed:
    """``_kept_groups`` and ``apply_motion_to_slide_json``: the rule on its own."""

    def test_only_the_outermost_kept_group_is_where_members_are_looked_for(self):
        from sdpm.engine.converter.slide import _kept_groups

        deep = {"type": "shape"}
        inner_kept = {"type": "group", "_groupXml": "<x/>", "elements": [deep]}
        outer_kept = {"type": "group", "_groupXml": "<x/>", "elements": [inner_kept]}
        built_child = {"type": "shape"}
        nested_kept = {"type": "group", "_groupXml": "<x/>", "elements": [{"type": "shape"}]}
        built = {"type": "group", "elements": [built_child, nested_kept]}

        unbuilt, kept = _kept_groups([outer_kept, built])
        assert [id(g) for g in kept] == [id(outer_kept), id(nested_kept)]
        assert id(inner_kept) in unbuilt and id(deep) in unbuilt
        assert id(built_child) not in unbuilt and id(nested_kept) not in unbuilt

    def _motion(self, **ids):
        from sdpm.engine.timing.reader import SlideMotion

        return SlideMotion(
            animations=None, transition=None, raw_timing=None, raw_transition=None,
            assets=(), element_ids=ids.get("element_ids", {}), morph_ids=ids.get("morph_ids", {}),
            reasons=(),
        )

    def test_an_id_for_a_member_of_a_kept_group_goes_on_the_group(self):
        group = {"type": "group", "_groupXml": "<x/>", "elements": []}
        slide = {"elements": [group]}
        apply_motion_to_slide_json(
            slide, self._motion(element_ids={7: "box"}), kept_group_members={7: group})
        assert group[GROUP_MEMBER_IDS_KEY] == {"7": "box"}

    def test_a_morph_id_for_a_member_of_a_kept_group_needs_no_place(self):
        group = {"type": "group", "_groupXml": "<x/>", "elements": []}
        slide = {"elements": [group]}
        apply_motion_to_slide_json(
            slide, self._motion(morph_ids={7: "partner"}), kept_group_members={7: group})
        assert GROUP_MEMBER_IDS_KEY not in group and "morphId" not in group

    def test_an_element_of_its_own_is_named_before_a_kept_group_is_asked(self):
        element = {"type": "shape"}
        group = {"type": "group", "_groupXml": "<x/>", "elements": []}
        apply_motion_to_slide_json(
            {"elements": [element, group]}, self._motion(element_ids={7: "box"}),
            element_targets=((7, element),), kept_group_members={7: group})
        assert element["id"] == "box" and GROUP_MEMBER_IDS_KEY not in group


def test_the_source_helper_makes_what_it_says(tmp_path):
    """The fixture, checked: the animated shape is inside a group, and still the target."""
    slide = Presentation(str(_grouped_source(tmp_path))).slides[0]
    (spid,) = _targets(slide._element)
    assert _depth(_shapes(slide._element)[spid]) == 1
    motion = read_slide_motion(slide._element, slide_slug="slide-001", part=slide.part)
    assert list(motion.element_ids.values()) == ["box"]
