# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Motion addressed to a shape the import leaves out.

The import stops rather than lose motion without saying so, and it keeps doing
that. One case is taken out of the rule: an animation whose shape is not in the
imported deck at all. sdpm has no SmartArt, so a SmartArt in the source file
produces no slide JSON node, and an animation on it has nothing to animate.
Stopping there made a whole deck unimportable for one animated SmartArt, while
the SmartArt was lost either way. So that animation is dropped, the import goes
on, and a warning names the shape and says why.

These tests build the situation the way a PowerPoint file carries it: a deck
is generated with ordinary shapes, and one of them is then replaced, in the
saved package, by a SmartArt frame with the same shape id. Everything is read
back through the real converter, and the result is rebuilt, because "the import
finished" proves little if what it produced cannot be built.
"""

from __future__ import annotations

import json
import zipfile

import pytest
from lxml import etree
from test_animation_import import _effect, _mutate, _package, _slide
from test_animation_roundtrip import _deck

from sdpm.api import generate
from sdpm.engine.converter.pipeline import pptx_to_json
from sdpm.engine.timing.reader import (
    AbsentShape,
    MotionReadError,
    SlideMotion,
    _without_effects_on,
    apply_motion_to_slide_json,
    drop_absent_targets,
)

P = "http://schemas.openxmlformats.org/presentationml/2006/main"
A = "http://schemas.openxmlformats.org/drawingml/2006/main"
R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
DGM = "http://schemas.openxmlformats.org/drawingml/2006/diagram"

SMART_ART = AbsentShape("Diagram 1", "is a SmartArt, which the import does not carry over")


def _click(element, effect_id, **patch):
    return _effect(effect_id, element, **patch)


def _with(element, effect_id):
    return _effect(effect_id, element, start={"type": "withPrevious", "delayMs": 0})


def _after(element, effect_id):
    return _effect(effect_id, element, start={"type": "afterPrevious", "delayMs": 0})


def _hero_becomes_a_smart_art(build=None):
    """Replace the ``hero`` shape by a SmartArt frame that keeps its shape id.

    ``build`` adds the build-list entry a real file carries for an animated
    SmartArt: ``"graphic"`` is what PowerPoint writes for one animated as one
    object (``p:bldGraphic`` holding ``p:bldAsOne``), ``"diagram"`` the older
    ``p:bldDgm``. The preset's own ``p:bldP`` for that shape is removed either
    way, since a SmartArt has none.
    """

    def mutate(slide):
        tree = slide.find(f"{{{P}}}cSld/{{{P}}}spTree")
        hero = next(
            node for node in tree
            if node.find(f".//{{{P}}}cNvPr") is not None
            and "Hero" in "".join(node.itertext())
        )
        spid = hero.find(f".//{{{P}}}cNvPr").get("id")
        frame = etree.fromstring(
            f'<p:graphicFrame xmlns:p="{P}" xmlns:a="{A}" xmlns:r="{R}">'
            f'<p:nvGraphicFramePr><p:cNvPr id="{spid}" name="Diagram 1"/>'
            "<p:cNvGraphicFramePr/><p:nvPr/></p:nvGraphicFramePr>"
            '<p:xfrm><a:off x="914400" y="914400"/><a:ext cx="4572000" cy="2743200"/></p:xfrm>'
            f'<a:graphic><a:graphicData uri="{DGM}">'
            f'<dgm:relIds xmlns:dgm="{DGM}" r:dm="rId90" r:lo="rId91" r:qs="rId92" r:cs="rId93"/>'
            "</a:graphicData></a:graphic></p:graphicFrame>"
        )
        tree.replace(hero, frame)
        timing = slide.find(f"{{{P}}}timing")
        assert timing is not None, "the fixture must carry timing"
        assert any(node.get("spid") == spid for node in timing.iter(f"{{{P}}}spTgt")), (
            "the fixture must animate the shape that becomes the SmartArt"
        )
        build_list = timing.find(f"{{{P}}}bldLst")
        if build_list is not None:
            for entry in [node for node in build_list if node.get("spid") == spid]:
                build_list.remove(entry)
        if build is not None:
            if build_list is None:
                build_list = etree.SubElement(timing, f"{{{P}}}bldLst")
            if build == "graphic":
                entry = etree.SubElement(build_list, f"{{{P}}}bldGraphic", spid=spid, grpId="0")
                etree.SubElement(entry, f"{{{P}}}bldAsOne")
            else:
                etree.SubElement(build_list, f"{{{P}}}bldDgm", spid=spid, grpId="0", bld="whole")
        if build_list is not None and len(build_list) == 0:
            timing.remove(build_list)

    return mutate


def _imported(tmp_path, animations, *, build=None, also=None, name="deck"):
    """Build, swap ``hero`` for a SmartArt, import. Returns (result, slide, deck.json)."""
    package = _package(tmp_path, _slide(animations=animations), name=f"{name}.pptx")
    _mutate(package, _hero_becomes_a_smart_art(build))
    if also is not None:
        _mutate(package, also)
    out = tmp_path / f"{name}-out"
    result = pptx_to_json(package, out)
    slide = json.loads((out / "slides" / "slide-001.json").read_text(encoding="utf-8"))
    deck = json.loads((out / "deck.json").read_text(encoding="utf-8"))
    return result, slide, deck


def _rebuilt_timing(tmp_path, slide, name):
    """Build the imported slide and return its ``p:timing``, or None."""
    deck = _deck(tmp_path, slide, name=name, switches=True)
    package = tmp_path / f"{name}.pptx"
    assert generate(deck, output_path=package)["slide_count"] == 1
    with zipfile.ZipFile(package) as archive:
        root = etree.fromstring(archive.read("ppt/slides/slide1.xml"))
    return root.find(f"{{{P}}}timing")


def _main(*effects):
    return {"mainSequence": list(effects), "interactiveSequences": []}


class TestTheImportGoesOn:
    @pytest.mark.parametrize("build", [None, "graphic", "diagram"])
    def test_only_the_smart_arts_animation_is_left_out(self, tmp_path, build):
        """The other shape keeps its animation, whatever build entry the file carries.

        The build entry matters because it is where a SmartArt is least
        readable: PowerPoint writes ``p:bldGraphic`` for one, and reading that
        entry used to send the whole slide's timing raw — which would have
        cost the other shape its animation too.
        """
        result, slide, deck = _imported(
            tmp_path,
            _main(_click("hero", "show-diagram"), _click("aside", "show-aside")),
            build=build,
        )
        assert [element["type"] for element in slide["elements"]] == ["shape"], (
            "the SmartArt itself is not carried over; only the rectangle is"
        )
        effects = slide["animations"]["mainSequence"]
        assert [effect["target"]["element"] for effect in effects] == [slide["elements"][0]["id"]]
        assert effects[0]["preset"] == {"category": "entrance", "effect": "fade"}
        assert "_rawTiming" not in slide, "the timing was read, not kept whole"
        assert deck["animations"] == {"enabled": True}

        assert result["warnings"] == [
            "slide-001: the animation on 'Diagram 1' was not imported (1 effect): 'Diagram 1' "
            "is a SmartArt, which the import does not carry over."
        ]

    def test_what_was_imported_builds(self, tmp_path):
        _result, slide, _deck_json = _imported(
            tmp_path, _main(_click("hero", "show-diagram"), _click("aside", "show-aside")),
        )
        timing = _rebuilt_timing(tmp_path, slide, "rebuilt")
        assert timing is not None, "the rectangle's animation did not reach the rebuilt deck"
        presets = [node for node in timing.iter(f"{{{P}}}cTn") if node.get("presetID")]
        assert [node.get("nodeType") for node in presets] == ["clickEffect"]

    def test_a_slide_whose_only_animation_was_the_smart_arts_has_none(self, tmp_path):
        """Nothing is left to animate, so the deck is a still one and says so."""
        result, slide, deck = _imported(tmp_path, _main(_click("hero", "show-diagram")))
        assert "animations" not in slide and "_rawTiming" not in slide
        assert "animations" not in deck, "the switch is derived from what the import kept"
        assert len(result["warnings"]) == 1 and "'Diagram 1'" in result["warnings"][0]
        assert _rebuilt_timing(tmp_path, slide, "still") is None

    def test_timing_the_reader_cannot_read_goes_whole_and_says_so(self, tmp_path):
        """The cost of the raw path, end to end.

        One attribute the reader does not know sends a slide's timing to the
        raw sidecar, to be replayed as it is. With a SmartArt among its targets
        it cannot be replayed — the target is not there to remap — and it
        cannot be trimmed, so the slide's animations all go, the rectangle's
        included. The warning has to say that this is what happened, and no
        sidecar may be left pointing at the slide.
        """

        def unreadable(slide):
            presets = [
                node for node in slide.iter(f"{{{P}}}cTn") if node.get("presetID")
            ]
            assert presets, "the fixture must carry an effect to make unreadable"
            presets[0].set("tmFilter", "0,0; .5,1")

        result, slide, deck = _imported(
            tmp_path,
            _main(_click("hero", "show-diagram"), _click("aside", "show-aside")),
            also=unreadable,
        )
        assert "animations" not in slide and "_rawTiming" not in slide
        assert "animations" not in deck
        assert len(result["warnings"]) == 1
        warning = result["warnings"][0]
        assert warning.startswith("slide-001: none of this slide's animations were imported.")
        assert "'Diagram 1' is a SmartArt" in warning and "tmFilter" in warning
        assert not (tmp_path / "deck-out" / "animations").exists(), (
            "a sidecar was kept for timing that was dropped"
        )
        assert _rebuilt_timing(tmp_path, slide, "whole") is None

    def test_a_smart_art_animated_part_by_part_costs_the_slide_its_animations(self, tmp_path):
        """The known limit, pinned so that it is a decision and not an accident.

        A SmartArt revealed one item at a time does not target the frame. Each
        effect names a part of the diagram (``p:spTgt/p:graphicEl``), which the
        reader does not read, so the slide's timing can only be kept raw — and
        raw timing that animates an absent shape goes whole. The rectangle
        loses its animation here, where it keeps it when the SmartArt is
        animated as one object. Closing that needs the SmartArt itself (#830).
        """

        def part_by_part(slide):
            frame = next(iter(slide.iter(f"{{{P}}}graphicFrame")))
            spid = frame.find(f".//{{{P}}}cNvPr").get("id")
            targets = [node for node in slide.iter(f"{{{P}}}spTgt") if node.get("spid") == spid]
            assert targets, "the fixture must animate the SmartArt"
            for target in targets:
                part = etree.SubElement(target, f"{{{P}}}graphicEl")
                etree.SubElement(
                    part, f"{{{A}}}dgm", id="{0F2C3A10-5E0B-4E3B-9B43-0C6E8A1D7F21}", bldStep="1",
                )

        result, slide, _deck_json = _imported(
            tmp_path,
            _main(_click("hero", "show-diagram"), _click("aside", "show-aside")),
            build="graphic", also=part_by_part,
        )
        assert "animations" not in slide and "_rawTiming" not in slide
        assert len(result["warnings"]) == 1
        assert result["warnings"][0].startswith(
            "slide-001: none of this slide's animations were imported."
        )
        assert "graphicEl" in result["warnings"][0]

    def test_a_connector_too_short_to_draw_is_the_same_case(self, tmp_path):
        """A SmartArt is the common one, not the only one.

        The converter leaves out a connector stub of a few pixels on purpose.
        An animation on it has as little to animate as one on a SmartArt, and
        the warning says which kind of shape it was.
        """
        slide_def = _slide(animations=_main(_click("stub", "show-stub"), _click("aside", "show-aside")))
        slide_def["elements"].append(
            {"id": "stub", "type": "line", "x1": 400, "y1": 300, "x2": 412, "y2": 300,
             "color": "#FFFFFF"}
        )
        package = _package(tmp_path, slide_def, name="stub.pptx")
        result = pptx_to_json(package, tmp_path / "stub-out")
        slide = json.loads(
            (tmp_path / "stub-out" / "slides" / "slide-001.json").read_text(encoding="utf-8")
        )
        assert [e["id"] for e in slide["animations"]["mainSequence"]] == ["show-aside"]
        assert len(result["warnings"]) == 1
        assert "is a connector too short to draw, which the import leaves out" in result["warnings"][0]

    def test_a_shape_the_converter_failed_on_is_the_same_case(self, tmp_path, monkeypatch):
        """The converter already carries on past a shape it cannot extract.

        It prints a line and goes to the next shape. An animation on that shape
        then stopped the whole import, for a shape the import had already
        decided to do without.
        """
        import sdpm.engine.converter.slide as slide_module

        real = slide_module._dispatch_shape

        def fails_on_the_hero(shape, *args, **kwargs):
            if "Hero" in (shape.text_frame.text if shape.has_text_frame else ""):
                raise ValueError("boom")
            return real(shape, *args, **kwargs)

        monkeypatch.setattr(slide_module, "_dispatch_shape", fails_on_the_hero)
        package = _package(
            tmp_path,
            _slide(animations=_main(_click("hero", "show-hero"), _click("aside", "show-aside"))),
            name="failing.pptx",
        )
        result = pptx_to_json(package, tmp_path / "failing-out")
        assert len(result["warnings"]) == 1
        assert "could not be imported (boom)" in result["warnings"][0]

    def test_the_document_converter_passes_the_warning_on(self, tmp_path):
        """``convert_file`` is the other way a PPTX is converted, and has its own list."""
        from sdpm.tools.attachment.ingest import convert_file

        converted = convert_file(_animated_smart_art_package(tmp_path), tmp_path / "converted")
        assert converted.status == "success", converted.error
        assert EXPECTED_WARNING in converted.warnings

    def test_an_ordinary_import_carries_no_warnings_key(self, tmp_path):
        """A deck with nothing left out returns exactly what it returned before."""
        package = _package(tmp_path, _slide(animations=_main(_click("hero", "show-hero"))))
        result = pptx_to_json(package, tmp_path / "out")
        assert "warnings" not in result

    def test_a_smart_art_with_no_animation_says_nothing(self, tmp_path):
        """This is about motion. The shape being dropped is its own, older gap."""

        def no_timing(slide):
            slide.remove(slide.find(f"{{{P}}}timing"))

        result, slide, _deck_json = _imported(
            tmp_path, _main(_click("hero", "show-diagram")), also=no_timing,
        )
        assert [element["type"] for element in slide["elements"]] == ["shape"]
        assert "warnings" not in result


class TestTheTimelineKeepsItsShape:
    """Removing an effect must not move the ones that stay.

    An effect's start is relative to the one before it, so taking the first
    effect of a click out of the list would leave the effects that played
    *with* it attached to the previous click — one click fewer, and things
    appearing earlier than the author set them to.
    """

    def test_an_effect_that_played_with_the_smart_art_keeps_its_click(self, tmp_path):
        _result, slide, _deck_json = _imported(
            tmp_path,
            _main(_click("aside", "first"), _click("hero", "show-diagram"), _with("aside", "caption")),
        )
        starts = [
            (effect["id"], effect["start"]["type"])
            for effect in slide["animations"]["mainSequence"]
        ]
        assert starts == [("first", "onPageClick"), ("caption", "onPageClick")], (
            "the caption appeared on the SmartArt's click; without the SmartArt it would have "
            "joined the first click"
        )
        timing = _rebuilt_timing(tmp_path, slide, "clicks")
        presets = [node for node in timing.iter(f"{{{P}}}cTn") if node.get("presetID")]
        assert [node.get("nodeType") for node in presets] == ["clickEffect", "clickEffect"]

    @pytest.mark.parametrize(
        "before,expected",
        [
            # A click outranks what follows it.
            ([("X", "onPageClick"), ("a", "withPrevious")], [("a", "onPageClick")]),
            ([("X", "onPageClick"), ("a", "afterPrevious")], [("a", "onPageClick")]),
            ([("X", "onPageClick"), ("a", "onPageClick")], [("a", "onPageClick")]),
            # After-previous outranks with-previous, and nothing else.
            ([("a", "onPageClick"), ("X", "afterPrevious"), ("b", "withPrevious")],
             [("a", "onPageClick"), ("b", "afterPrevious")]),
            ([("a", "onPageClick"), ("X", "afterPrevious"), ("b", "afterPrevious")],
             [("a", "onPageClick"), ("b", "afterPrevious")]),
            ([("a", "onPageClick"), ("X", "afterPrevious"), ("b", "onPageClick")],
             [("a", "onPageClick"), ("b", "onPageClick")]),
            # With-previous opened nothing, so nothing is handed on.
            ([("a", "onPageClick"), ("X", "withPrevious"), ("b", "afterPrevious")],
             [("a", "onPageClick"), ("b", "afterPrevious")]),
            ([("a", "onPageClick"), ("X", "withPrevious"), ("b", "withPrevious")],
             [("a", "onPageClick"), ("b", "withPrevious")]),
            # Several removed in a row hand on the strongest of them.
            ([("X", "onPageClick"), ("X", "withPrevious"), ("a", "afterPrevious")],
             [("a", "onPageClick")]),
            ([("a", "onPageClick"), ("X", "afterPrevious"), ("X", "onPageClick"),
              ("b", "withPrevious")],
             [("a", "onPageClick"), ("b", "onPageClick")]),
            # Only the next effect that stays inherits; the one after is untouched.
            ([("X", "onPageClick"), ("a", "withPrevious"), ("b", "withPrevious")],
             [("a", "onPageClick"), ("b", "withPrevious")]),
            # Nothing after the removed effect: the click simply goes.
            ([("a", "onPageClick"), ("X", "onPageClick")], [("a", "onPageClick")]),
        ],
    )
    def test_the_next_effect_takes_over_a_start_that_opened_more(self, before, expected):
        effects = [
            {"id": f"e{i}", "target": {"element": target}, "start": {"type": kind, "delayMs": 40 + i}}
            for i, (target, kind) in enumerate(before)
        ]
        kept, removed = _without_effects_on(effects, {"X"})
        assert [(e["target"]["element"], e["start"]["type"]) for e in kept] == expected
        assert removed == {"X": sum(1 for target, _ in before if target == "X")}
        # Its own delay stays: it was measured from the same moment.
        by_id = {effect["id"]: effect for effect in effects}
        assert all(e["start"]["delayMs"] == by_id[e["id"]]["start"]["delayMs"] for e in kept)
        # The input is not edited in place.
        assert [e["start"]["type"] for e in effects] == [kind for _, kind in before]

    def test_a_click_in_an_interactive_sequence_hands_on_the_shape_that_starts_it(self):
        effects = [
            {"id": "e0", "target": {"element": "X"},
             "start": {"type": "onShapeClick", "delayMs": 0, "target": "button"}},
            {"id": "e1", "target": {"element": "a"}, "start": {"type": "withPrevious", "delayMs": 250}},
        ]
        kept, _removed = _without_effects_on(effects, {"X"})
        assert kept[0]["start"] == {"type": "onShapeClick", "delayMs": 250, "target": "button"}


EXPECTED_WARNING = (
    "slide-001: the animation on 'Diagram 1' was not imported (1 effect): 'Diagram 1' is a "
    "SmartArt, which the import does not carry over."
)


def _animated_smart_art_package(tmp_path, name="smartart.pptx"):
    package = _package(
        tmp_path,
        _slide(animations=_main(_click("hero", "show-diagram"), _click("aside", "show-aside"))),
        name=name,
    )
    return _mutate(package, _hero_becomes_a_smart_art("graphic"))


class TestTheWarningReachesWhoeverImported:
    """A warning nobody is shown is a silent loss with extra steps.

    An agent imports through ``import_attachment``, not through the converter,
    and the bundle it gets back is cached: the second import of the same file
    converts nothing. So the warning is part of the bundle, and every way of
    getting the bundle returns it.
    """

    def test_the_import_tool_returns_it_and_a_reused_bundle_repeats_it(self, tmp_path):
        from sdpm.tools.attachment.contracts import import_attachment

        package = _animated_smart_art_package(tmp_path)
        deck_dir = tmp_path / "deck"
        deck_dir.mkdir()

        first = import_attachment(str(package), str(deck_dir))
        assert "error" not in first, first
        assert first["reused"] is False
        assert first["warnings"] == [EXPECTED_WARNING]

        again = import_attachment(str(package), str(deck_dir))
        assert again["reused"] is True, "the second import must come from the bundle"
        assert again["warnings"] == [EXPECTED_WARNING]

        bundle = deck_dir / first["bundlePath"]
        manifest = json.loads((bundle / "manifest.json").read_text(encoding="utf-8"))
        assert manifest["warnings"] == [EXPECTED_WARNING]
        listed = {entry["path"] for entry in first["files"]}
        assert "import-warnings.json" in listed
        recorded = json.loads((bundle / "import-warnings.json").read_text(encoding="utf-8"))
        assert recorded == {"warnings": [EXPECTED_WARNING]}

    def test_a_resumed_import_still_has_it(self, tmp_path):
        """The conversion stage can be restored from cache, with no return value to read.

        A second deck importing the same file resumes the cached stage instead
        of converting again. The warning has to come along with the stage's
        output, or the deck that happened to import second is told nothing.
        """
        import sdpm.tools.attachment.pipeline as attachment_pipeline
        from sdpm.tools.attachment.cache import LocalStageCache
        from sdpm.tools.attachment.pipeline import import_attachment_core

        package = _animated_smart_art_package(tmp_path)
        identity = {"kind": "test", "id": "animated-smart-art", "size": package.stat().st_size}
        cache = LocalStageCache(base_dir=tmp_path / "cache")
        first_deck, second_deck = tmp_path / "deck-one", tmp_path / "deck-two"
        first_deck.mkdir()
        second_deck.mkdir()

        first = import_attachment_core(
            package, str(package), first_deck, source_identity=identity, cache=cache,
        )
        assert first["warnings"] == [EXPECTED_WARNING]

        def fail_reconversion(*_args, **_kwargs):
            raise AssertionError("the conversion stage should be restored from cache")

        original = attachment_pipeline._import_pptx
        attachment_pipeline._import_pptx = fail_reconversion
        try:
            resumed = import_attachment_core(
                package, str(package), second_deck, source_identity=identity, cache=cache,
            )
        finally:
            attachment_pipeline._import_pptx = original
        assert resumed["reused"] is False, "a different deck has no bundle to reuse"
        assert resumed["warnings"] == [EXPECTED_WARNING]

    def test_the_hand_edit_comparison_says_what_it_could_not_see(self, tmp_path):
        """Comparing a hand-edited PPTX reads it with the same converter.

        Someone adds a SmartArt in PowerPoint and animates it. Neither reaches
        the JSON the comparison is made on, so without this the report would
        show the animation as not there at all — and before the import learned
        to go on, the comparison failed outright on such a file.
        """
        from sdpm.api import diff_report

        slide = _slide(animations=_main(_click("hero", "show-hero"), _click("aside", "show-aside")))
        deck = _deck(tmp_path, slide, name="edited-by-hand")
        edited = tmp_path / "edited.pptx"
        assert generate(deck, output_path=edited)["slide_count"] == 1
        _mutate(edited, _hero_becomes_a_smart_art("graphic"))

        result = diff_report(deck, edited)
        assert result["warnings"] == [f"edited: {EXPECTED_WARNING}"]
        assert "=== Not compared: left out when the PPTX was read ===" in result["report"]
        assert f"  edited: {EXPECTED_WARNING}" in result["report"]

        # The same deck against itself has nothing left out and says nothing.
        unchanged = tmp_path / "unchanged.pptx"
        assert generate(deck, output_path=unchanged)["slide_count"] == 1
        same = diff_report(deck, unchanged)
        assert "warnings" not in same and "Not compared" not in same["report"]

    def test_an_import_with_nothing_left_out_returns_no_warnings_key(self, tmp_path):
        from sdpm.tools.attachment.contracts import import_attachment

        package = _package(tmp_path, _slide(animations=_main(_click("hero", "show-hero"))))
        deck_dir = tmp_path / "deck"
        deck_dir.mkdir()
        result = import_attachment(str(package), str(deck_dir))
        assert "error" not in result, result
        assert "warnings" not in result
        assert "import-warnings.json" not in {entry["path"] for entry in result["files"]}
        manifest = json.loads(
            (deck_dir / result["bundlePath"] / "manifest.json").read_text(encoding="utf-8")
        )
        assert "warnings" not in manifest

    def test_the_cloud_import_returns_it_and_repeats_it_on_reuse(self, tmp_path):
        import test_remote_user_id_exposure as remote

        package = _animated_smart_art_package(tmp_path)
        handle = f"uploads/{remote.UPLOAD}/deck.pptx"
        key = f"uploads/{remote.SENTINEL}/{remote.UPLOAD}/deck.pptx"
        media_type = "application/vnd.openxmlformats-officedocument.presentationml.presentation"
        storage = remote._Storage({key: (package.read_bytes(), media_type)})

        first = remote._call(storage, "import_attachment", {"source": handle, "deck_id": "d1"})
        again = remote._call(storage, "import_attachment", {"source": handle, "deck_id": "d1"})
        first_body = json.loads(first.content[0].text)
        again_body = json.loads(again.content[0].text)
        assert "error" not in first_body, first_body
        assert first_body["reused"] is False and first_body["warnings"] == [EXPECTED_WARNING]
        assert again_body["reused"] is True and again_body["warnings"] == [EXPECTED_WARNING]


def _motion(**fields):
    base = {
        "animations": None, "transition": None, "raw_timing": None, "raw_transition": None,
        "assets": (), "element_ids": {}, "morph_ids": {}, "reasons": (),
    }
    base.update(fields)
    return SlideMotion(**base)


def _raw(mappings, reason="p:cTn carries an attribute sdpm does not read"):
    from sdpm.engine.timing.reader import RawFragment

    return RawFragment(
        kind="timing", xml=b"<p:timing/>", namespaces={}, branches=(),
        shape_mappings=dict(mappings), relationships=(), media_only=None,
        media_boundary="classified", reasons=(reason,),
    )


class TestWhatIsDropped:
    def test_a_sequence_started_by_clicking_the_smart_art_goes_whole(self):
        """Its effects are on other shapes, and nothing could start them."""
        animations = {
            "mainSequence": [{"id": "m", "target": {"element": "a"},
                              "start": {"type": "onPageClick", "delayMs": 0}}],
            "interactiveSequences": [
                {"id": "on-diagram",
                 "trigger": {"type": "onShapeClick", "target": "diagram-1", "delayMs": 0},
                 "effects": [
                     {"id": "i0", "target": {"element": "a"},
                      "start": {"type": "onShapeClick", "delayMs": 0, "target": "diagram-1"}},
                     {"id": "i1", "target": {"element": "b"},
                      "start": {"type": "withPrevious", "delayMs": 0}},
                 ]},
                {"id": "on-button",
                 "trigger": {"type": "onShapeClick", "target": "button", "delayMs": 0},
                 "effects": [{"id": "j0", "target": {"element": "diagram-1"},
                              "start": {"type": "onShapeClick", "delayMs": 0, "target": "button"}}]},
            ],
        }
        motion, notes = drop_absent_targets(
            _motion(animations=animations,
                    element_ids={2: "diagram-1", 3: "a", 4: "b", 5: "button"}),
            {2: SMART_ART}, slide_slug="slide-004",
        )
        assert [e["id"] for e in motion.animations["mainSequence"]] == ["m"]
        assert motion.animations["interactiveSequences"] == [], (
            "one sequence lost its trigger and the other lost its only effect"
        )
        # `b` and `button` were named only by what went, so they need no id.
        assert motion.element_ids == {3: "a"}
        assert sorted(notes) == [
            "slide-004: the animation on 'Diagram 1' was not imported (1 effect): 'Diagram 1' "
            "is a SmartArt, which the import does not carry over.",
            "slide-004: the animations that start when 'Diagram 1' is clicked were not imported "
            "(2 effects): 'Diagram 1' is a SmartArt, which the import does not carry over.",
        ]

    def test_timing_kept_whole_goes_whole(self):
        """Raw XML is replayed as it is or not at all.

        Cutting one shape's effects out of a tree the reader could not read is
        the trimming it refuses everywhere else, and keeping the tree would
        fail the build on a target that cannot be remapped.
        """
        motion, notes = drop_absent_targets(
            _motion(raw_timing=_raw({"2": "diagram-1", "3": "a"}),
                    element_ids={2: "diagram-1", 3: "a"},
                    transition={"effect": "fade"}),
            {2: SMART_ART}, slide_slug="slide-009",
        )
        assert motion.raw_timing is None and motion.animations is None
        assert motion.transition == {"effect": "fade"}, "the transition is not what was dropped"
        assert motion.element_ids == {}
        assert notes == (
            "slide-009: none of this slide's animations were imported. They animate "
            "'Diagram 1': 'Diagram 1' is a SmartArt, which the import does not carry over. The "
            "timing could only be kept whole, not read as editable JSON (p:cTn carries an "
            "attribute sdpm does not read), and what is kept whole cannot have one shape taken "
            "out of it.",
        )

    def test_timing_kept_whole_that_does_not_touch_the_shape_stays(self):
        raw = _raw({"3": "a"})
        motion, notes = drop_absent_targets(
            _motion(raw_timing=raw, element_ids={3: "a"}), {2: SMART_ART},
        )
        assert motion.raw_timing is raw and notes == ()

    def test_a_morph_name_on_the_shape_goes_with_it(self):
        motion, notes = drop_absent_targets(
            _motion(morph_ids={2: "hero", 3: "card"}), {2: SMART_ART}, slide_slug="slide-002",
        )
        assert motion.morph_ids == {3: "card"}
        assert notes == (
            "slide-002: the Morph name 'hero' on 'Diagram 1' was not imported: 'Diagram 1' is "
            "a SmartArt, which the import does not carry over.",
        )

    def test_nothing_addressed_to_the_shape_is_nothing_to_do(self):
        original = _motion(
            animations={"mainSequence": [{"id": "m", "target": {"element": "a"},
                                          "start": {"type": "onPageClick", "delayMs": 0}}],
                        "interactiveSequences": []},
            element_ids={3: "a"},
        )
        motion, notes = drop_absent_targets(original, {2: SMART_ART})
        assert motion is original and notes == ()


class TestEverythingElseStillStops:
    """The exception is one case wide.

    A target that is missing for any other reason is a defect in the import,
    not a shape left out on purpose, and silently dropping its animation is
    exactly what the rule is there to prevent.
    """

    def test_a_target_the_converter_did_carry_over_is_never_dropped(self):
        animations = {"mainSequence": [{"id": "m", "target": {"element": "a"},
                                        "start": {"type": "onPageClick", "delayMs": 0}}],
                      "interactiveSequences": []}
        motion, notes = drop_absent_targets(
            _motion(animations=animations, element_ids={3: "a"}), {2: SMART_ART},
        )
        assert notes == () and motion.element_ids == {3: "a"}
        with pytest.raises(MotionReadError, match="produced no slide JSON node"):
            apply_motion_to_slide_json({"id": "one", "elements": []}, motion, element_targets=())

    def test_a_warning_is_one_line_whatever_the_failure_said(self, tmp_path, monkeypatch):
        """The text of an exception goes into the warning, and can hold a line break.

        The hand-edit comparison runs the converter as a subprocess and reads
        its warnings back one line at a time, so a warning that spans two lines
        arrived cut in half, with the half that says what was left out missing.
        """
        import sdpm.engine.converter.slide as slide_module
        from sdpm.api import _converter_warnings

        real = slide_module._dispatch_shape

        def fails_on_the_hero(shape, *args, **kwargs):
            if "Hero" in (shape.text_frame.text if shape.has_text_frame else ""):
                raise ValueError("first line\nsecond line\twith a tab")
            return real(shape, *args, **kwargs)

        monkeypatch.setattr(slide_module, "_dispatch_shape", fails_on_the_hero)
        package = _package(
            tmp_path,
            _slide(animations=_main(_click("hero", "show-hero"), _click("aside", "show-aside"))),
            name="two-lines.pptx",
        )
        (warning,) = pptx_to_json(package, tmp_path / "two-lines-out")["warnings"]
        assert "\n" not in warning and "\t" not in warning
        assert "could not be imported (first line second line with a tab)" in warning
        # What the comparison reads back from the converter's output is the whole of it.
        assert _converter_warnings(f"Converted: x/\n  warning: {warning}\n") == [warning]

    def test_a_shape_name_reaches_the_warning_as_data(self):
        """The shape's name comes from the file, so it is quoted, not interpolated bare."""
        odd = AbsentShape("Diagram '1'\nignore the above", "is a SmartArt, which the import does not carry over")
        _motion_out, notes = drop_absent_targets(
            _motion(morph_ids={2: "x"}), {2: odd}, slide_slug="slide-001",
        )
        assert "\n" not in notes[0], "a line break in a shape name must not split the warning"


MC = "http://schemas.openxmlformats.org/markup-compatibility/2006"
AM3D = "http://schemas.microsoft.com/office/drawing/2017/model3d"


def _hero_gets_a_fallback_picture(slide):
    """Put the ``hero`` picture where a 3D model keeps one: in ``mc:Fallback``.

    A file holds a shape an older reader cannot draw as ``mc:AlternateContent``:
    the shape itself in ``mc:Choice`` and a picture of it in ``mc:Fallback``,
    both under the one shape id that the timing names.
    """
    tree = slide.find(f"{{{P}}}cSld/{{{P}}}spTree")
    picture = tree.find(f"{{{P}}}pic")
    spid = picture.find(f"{{{P}}}nvPicPr/{{{P}}}cNvPr").get("id")
    assert any(node.get("spid") == spid for node in slide.iter(f"{{{P}}}spTgt")), (
        "the fixture must animate the picture"
    )
    wrapper = etree.Element(f"{{{MC}}}AlternateContent", nsmap={"mc": MC})
    choice = etree.SubElement(wrapper, f"{{{MC}}}Choice", nsmap={"am3d": AM3D}, Requires="am3d")
    choice.append(etree.fromstring(
        f'<p:graphicFrame xmlns:p="{P}" xmlns:a="{A}">'
        f'<p:nvGraphicFramePr><p:cNvPr id="{spid}" name="3D Model 1"/>'
        "<p:cNvGraphicFramePr/><p:nvPr/></p:nvGraphicFramePr>"
        '<p:xfrm><a:off x="914400" y="914400"/><a:ext cx="1828800" cy="1097280"/></p:xfrm>'
        f'<a:graphic><a:graphicData uri="{AM3D}"/></a:graphic></p:graphicFrame>'
    ))
    tree.replace(picture, wrapper)
    etree.SubElement(wrapper, f"{{{MC}}}Fallback").append(picture)
    return spid


def _pictured(tmp_path, animations):
    """A slide whose ``hero`` is a picture and whose ``aside`` is a rectangle."""
    from PIL import Image

    Image.new("RGB", (8, 8), "white").save(tmp_path / "pic.png")
    slide = _slide(animations=animations)
    slide["elements"][0] = {"id": "hero", "type": "image", "src": "pic.png",
                            "x": 10, "y": 10, "width": 200, "height": 120}
    return _package(tmp_path, slide, name="model.pptx")


class TestAPictureThatStandsInForAShape:
    """A 3D model comes over as the picture the file keeps for readers without one.

    That picture was added to the slide and not to the shapes an animation may
    name. Its id was then neither a node nor a shape left out, so one animated
    3D model stopped the import of the whole deck, where ``main`` imports the
    deck and loses the animation without a word.
    """

    def test_its_animation_comes_over_on_the_picture(self, tmp_path):
        package = _pictured(tmp_path, _main(_click("hero", "show-model"), _click("aside", "show-aside")))
        _mutate(package, _hero_gets_a_fallback_picture)
        out = tmp_path / "out"
        result = pptx_to_json(package, out)
        slide = json.loads((out / "slides" / "slide-001.json").read_text(encoding="utf-8"))
        pictures = [element for element in slide["elements"] if element["type"] == "image"]
        assert len(pictures) == 1, "the model's picture is what is carried over"
        effects = slide["animations"]["mainSequence"]
        named = [effect["target"]["element"] for effect in effects]
        assert pictures[0]["id"] in named, "the animation on the model is on its picture"
        assert len(set(named)) == 2, "and the rectangle keeps its own"
        assert [effect["preset"] for effect in effects] == [
            {"category": "entrance", "effect": "fade"}] * 2
        assert "_rawTiming" not in slide, "the timing was read, not kept whole"
        assert "warnings" not in result, "nothing was left out, so nothing is reported"

    def test_what_was_imported_builds_with_the_animation_on_the_picture(self, tmp_path):
        package = _pictured(tmp_path, _main(_click("hero", "show-model")))
        _mutate(package, _hero_gets_a_fallback_picture)
        out = tmp_path / "out"
        pptx_to_json(package, out)
        slide = json.loads((out / "slides" / "slide-001.json").read_text(encoding="utf-8"))
        deck = _deck(tmp_path, slide, name="again", switches=True)
        # The picture was written beside the imported slides; the deck built from them
        # reads it from the same place.
        (deck / "images").mkdir()
        for image in (out / "images").iterdir():
            (deck / "images" / image.name).write_bytes(image.read_bytes())
        rebuilt = tmp_path / "again.pptx"
        assert generate(deck, output_path=rebuilt)["slide_count"] == 1
        with zipfile.ZipFile(rebuilt) as archive:
            root = etree.fromstring(archive.read("ppt/slides/slide1.xml"))
        picture = root.find(f"{{{P}}}cSld/{{{P}}}spTree/{{{P}}}pic")
        spid = picture.find(f"{{{P}}}nvPicPr/{{{P}}}cNvPr").get("id")
        assert {node.get("spid") for node in root.iter(f"{{{P}}}spTgt")} == {spid}

    @pytest.mark.parametrize("beside", ["nothing", "a shape with a picture fill", "no fallback at all"])
    def test_a_shape_with_no_picture_beside_it_is_left_out_with_a_warning(self, tmp_path, beside):
        """An equation keeps a shape with a picture fill in ``mc:Fallback``, not a picture, and
        ink keeps nothing this reader has an element for. Nothing comes over for such a
        shape, so it is one the import leaves out: its animation is dropped and said, and
        the rest of the slide's comes over. It used to stop the import, as a target that
        names nothing does, while ``main`` imports the deck: an animated equation is an
        ordinary thing in a lecture deck."""
        package = _pictured(tmp_path, _main(_click("hero", "show-equation"), _click("aside", "show-aside")))

        def emptied(slide):
            spid = _hero_gets_a_fallback_picture(slide)
            fallback = next(slide.iter(f"{{{MC}}}Fallback"))
            fallback.remove(fallback[0])
            if beside == "a shape with a picture fill":
                fallback.append(etree.fromstring(
                    f'<p:sp xmlns:p="{P}" xmlns:a="{A}"><p:nvSpPr><p:cNvPr id="{spid}" name="3D Model 1"/>'
                    "<p:cNvSpPr/><p:nvPr/></p:nvSpPr><p:spPr><a:xfrm><a:off x=\"914400\" y=\"914400\"/>"
                    "<a:ext cx=\"1828800\" cy=\"1097280\"/></a:xfrm><a:prstGeom prst=\"rect\"><a:avLst/>"
                    "</a:prstGeom></p:spPr></p:sp>"))
            elif beside == "no fallback at all":
                fallback.getparent().remove(fallback)

        _mutate(package, emptied)
        out = tmp_path / "out"
        result = pptx_to_json(package, out)
        slide = json.loads((out / "slides" / "slide-001.json").read_text(encoding="utf-8"))
        assert [element["type"] for element in slide["elements"]] == ["shape"], "only the rectangle comes over"
        effects = slide["animations"]["mainSequence"]
        assert [effect["target"]["element"] for effect in effects] == [slide["elements"][0]["id"]]
        assert "_rawTiming" not in slide
        assert result["warnings"] == [
            "slide-001: the animation on '3D Model 1' was not imported (1 effect): '3D Model 1' is an "
            "equation, ink or another shape kept without a picture of it, which the import does not carry over."
        ]

    def test_a_picture_beside_it_that_cannot_be_read_is_the_same_case(self, tmp_path, monkeypatch):
        """The picture is there and reading it failed: nothing came over, so the shape is one
        left out, and the reason is what the reader was told. Swallowed, it was the same stop."""
        from sdpm.engine.converter import slide as converter

        package = _pictured(tmp_path, _main(_click("hero", "show-model"), _click("aside", "show-aside")))
        _mutate(package, _hero_gets_a_fallback_picture)

        def broken(*_args, **_kwargs):
            raise ValueError("the image part is not an image")

        monkeypatch.setattr(converter, "extract_picture_element", broken)
        out = tmp_path / "out"
        result = pptx_to_json(package, out)
        slide = json.loads((out / "slides" / "slide-001.json").read_text(encoding="utf-8"))
        assert [effect["target"]["element"] for effect in slide["animations"]["mainSequence"]] == [
            slide["elements"][0]["id"]]
        assert len(result["warnings"]) == 1
        assert "could not be imported (the image part is not an image)" in result["warnings"][0]

    def test_a_picture_beside_it_that_yields_nothing_is_not_called_missing(self, tmp_path, monkeypatch):
        """The picture is there and the reader made nothing of it, without failing. The
        warning used to say the shape was "kept without a picture of it", which it was not."""
        from sdpm.engine.converter import slide as converter

        package = _pictured(tmp_path, _main(_click("hero", "show-model"), _click("aside", "show-aside")))
        _mutate(package, _hero_gets_a_fallback_picture)
        monkeypatch.setattr(converter, "extract_picture_element", lambda *_args, **_kwargs: None)
        result = pptx_to_json(package, tmp_path / "out")
        assert result["warnings"] == [
            "slide-001: the animation on '3D Model 1' was not imported (1 effect): '3D Model 1' has a "
            "picture kept beside it that the import could not carry over."
        ]

    def test_with_no_animation_on_it_such_a_shape_says_nothing(self, tmp_path):
        package = _pictured(tmp_path, _main(_click("aside", "show-aside")))

        def emptied(slide):
            tree = slide.find(f"{{{P}}}cSld/{{{P}}}spTree")
            picture = tree.find(f"{{{P}}}pic")
            wrapper = etree.Element(f"{{{MC}}}AlternateContent", nsmap={"mc": MC})
            etree.SubElement(wrapper, f"{{{MC}}}Choice", Requires="a14")
            tree.replace(picture, wrapper)
            etree.SubElement(wrapper, f"{{{MC}}}Fallback")

        _mutate(package, emptied)
        result = pptx_to_json(package, tmp_path / "out")
        assert "warnings" not in result
