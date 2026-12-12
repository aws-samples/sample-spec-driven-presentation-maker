# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""An effect names its shape by the id the shape ends up with.

Two things happen to a shape id during a build, and they have to happen in one
order. A shape built from JSON is moved off any id the slide's raw XML is about
to bring with it (``free_shape_ids``), because the raw XML — an imported group
kept whole — cannot be renumbered. And a shape that carries an ``id`` is recorded
in the slide's registry, by its shape id, so that an effect can be written
against it once the whole slide exists.

If the record is made before the move, the effect is written against the id the
shape gave up. That id is by definition one the raw XML brings, so the effect
does not fail: it plays on a shape inside the imported group. No two shapes
share an id and nothing is reported.

So everywhere a shape is recorded, it is moved first. These tests put each kind
of target on an id a kept group brings and check which shape the effect names.
"""

from __future__ import annotations

import pytest
from test_animation_group_members import (
    P,
    _box,
    _built,
    _effect,
    _named,
    _shape_id,
    _shapes,
    _slide,
    _targets,
)
from test_shape_ids import _group_xml

from sdpm.engine.timing.identity import GROUP_MEMBER_IDS_KEY


def _kept(*ids: int, **keys) -> dict:
    """An imported group kept as its own XML, whose members carry ``ids``."""
    return {"type": "group", "_groupXml": _group_xml(*ids), "elements": [], **keys}


def _all_ids(slide_el) -> list[str]:
    return [props.get("id") for props in slide_el.find(f"{P}cSld/{P}spTree").iter(f"{P}cNvPr")]


def _assert_names(slide_el, logical_id: str, reserved: set[str]) -> str:
    """The effect names the shape that carries ``logical_id``, and that shape moved."""
    shape = _named(slide_el, logical_id)
    shape_id = _shape_id(shape)
    assert shape_id not in reserved, (
        f"{logical_id!r} is still on {shape_id}, which the kept group brings"
    )
    assert _targets(slide_el) == [shape_id], (
        f"the effect names {_targets(slide_el)}, and {logical_id!r} is shape {shape_id}"
    )
    ids = _all_ids(slide_el)
    assert len(ids) == len(set(ids)), ids
    return shape_id


class TestTheFixturesReallyCollide:
    """Each case below depends on the target first landing on a reserved id."""

    def test_a_box_alone_is_shape_2_and_a_title_is_shape_2(self):
        box = _built(_slide([_box(id="a")], "a"))
        assert _targets(box) == ["2"]
        title = _built({
            "id": "s", "layout": "Title Only",
            "placeholders": {"0": {"text": "Agenda", "id": "title"}}, "elements": [],
            "animations": {"mainSequence": [_effect("show-title", "title")]},
        })
        assert _targets(title) == ["2"]


class TestAnEffectFollowsItsShape:
    RESERVED = {"2", "3", "4", "5", "90"}

    def test_a_top_level_shape(self):
        slide = _built(_slide([_box(id="a"), _kept(2, 3, 4, 5)], "a"))
        _assert_names(slide, "a", self.RESERVED)
        assert _shapes(slide)["2"].find(f"{P}nvSpPr/{P}cNvPr").get("name") == "kept-2"

    def test_a_placeholder(self):
        """The case the order was wrong for.

        A placeholder is recorded before it is filled, long before any element
        is built, and it was moved off a reserved id afterwards.
        """
        slide = _built({
            "id": "s", "layout": "Title Only",
            "placeholders": {"0": {"text": "Agenda", "id": "title"}},
            "elements": [_kept(2, 3, 4, 5)],
            "animations": {"mainSequence": [_effect("show-title", "title")]},
        })
        shape_id = _assert_names(slide, "title", self.RESERVED)
        title = _shapes(slide)[shape_id]
        assert title.find(f"{P}nvSpPr/{P}nvPr/{P}ph") is not None, "the effect names the title"
        assert "Agenda" in "".join(title.itertext())

    def test_a_member_of_a_built_group(self):
        slide = _built(_slide(
            [{"type": "group", "elements": [_box(id="a"), _box(500)]}, _kept(2, 3, 4, 5)], "a",
        ))
        _assert_names(slide, "a", self.RESERVED)

    def test_a_built_group_itself(self):
        """A group is numbered by filling the lowest gap, after its children."""
        slide = _built(_slide(
            [{"type": "group", "id": "g", "elements": [_box(), _box(500)]}, _kept(2, 3, 4, 5)],
            "g",
        ))
        shape_id = _assert_names(slide, "g", self.RESERVED)
        assert _shapes(slide)[shape_id].tag == f"{P}grpSp"

    def test_a_group_nested_in_a_group(self):
        slide = _built(_slide(
            [{"type": "group", "elements": [
                {"type": "group", "id": "inner", "elements": [_box(), _box(500)]}, _box(900),
            ]}, _kept(2, 3, 4, 5, 6, 7)],
            "inner",
        ))
        shape_id = _assert_names(slide, "inner", self.RESERVED | {"6", "7"})
        assert _shapes(slide)[shape_id].tag == f"{P}grpSp"

    def test_a_member_of_the_kept_group_is_named_by_the_id_it_keeps(self):
        """The other side of the rule: the raw XML's ids are the ones that stay."""
        slide = _built(_slide(
            [_box(), _kept(2, 3, **{GROUP_MEMBER_IDS_KEY: {"3": "member"}})], "member",
        ))
        assert _targets(slide) == ["3"]
        assert _shapes(slide)["3"].find(f"{P}nvSpPr/{P}cNvPr").get("name") == "kept-3"

    @pytest.mark.parametrize("motion", [True, False])
    def test_the_ids_are_the_same_whether_or_not_motion_is_on(self, motion):
        """Turning the switches off must not renumber a slide."""
        elements = [_box(id="a"), {"type": "group", "elements": [_box(500, id="b")]},
                    _kept(2, 3, 4, 5)]
        on = _built(_slide(elements, "a", "b"), motion=True)
        other = _built(_slide(elements, "a", "b"), motion=motion)
        assert _all_ids(other) == _all_ids(on)


class TestAVideoOnASlideThatAlsoAnimates:
    """A video has two things that name it by shape id, written at two moments.

    Its play node is written by python-pptx when the picture is created, and an
    effect on the video is written from the registry once the slide exists. Both
    have to follow the picture when it is moved off an id a kept group brings.
    """

    def _slide(self, tmp_path, *targets: str) -> dict:
        (tmp_path / "clip.mp4").write_bytes(b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 64)
        video = {"type": "video", "id": "clip", "src": "clip.mp4", "x": 100, "y": 100,
                 "width": 320, "height": 180}
        return _slide([video, _box(600, id="a"), _kept(2, 3, 4, 5)], *targets)

    def _media_targets(self, slide_el) -> list[str]:
        timing = slide_el.find(f"{P}timing")
        return [t.get("spid") for node in timing.iter(f"{P}cMediaNode")
                for t in node.iter(f"{P}spTgt")]

    def _effect_targets(self, slide_el) -> list[str]:
        """The shapes the effects name. ``_targets`` cannot say this here: it takes
        the play node's shape out of the answer, and the video is both."""
        timing = slide_el.find(f"{P}timing")
        return sorted({
            t.get("spid") for t in timing.iter(f"{P}spTgt")
            if not any(parent.tag == f"{P}cMediaNode" for parent in t.iterancestors())
        })

    def test_the_play_node_and_the_effect_both_name_the_video(self, tmp_path):
        slide = _built(self._slide(tmp_path, "clip"), tmp_path)
        video = _shape_id(_named(slide, "clip"))
        assert video not in {"2", "3", "4", "5", "90"}
        assert self._media_targets(slide) == [video], "the play control is on another shape"
        assert self._effect_targets(slide) == [video], "the effect is on another shape"

    def test_an_effect_on_another_shape_leaves_the_play_node_on_the_video(self, tmp_path):
        slide = _built(self._slide(tmp_path, "a"), tmp_path)
        video = _shape_id(_named(slide, "clip"))
        assert self._media_targets(slide) == [video]
        assert self._effect_targets(slide) == [_shape_id(_named(slide, "a"))]

    def test_with_motion_off_the_play_node_still_follows(self, tmp_path):
        slide = _built(self._slide(tmp_path), tmp_path, motion=False)
        (video,) = [pic.find(f"{P}nvPicPr/{P}cNvPr").get("id") for pic in slide.iter(f"{P}pic")]
        assert video not in {"2", "3", "4", "5", "90"}
        assert self._media_targets(slide) == [video]
