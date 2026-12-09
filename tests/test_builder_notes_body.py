# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Speaker notes are written whatever the template's notes master holds.

A notes slide gets its placeholders from the notes master when it is created. PowerPoint
writes the body placeholder onto the notes slide itself when notes are typed, so a deck can
carry a whole script over a notes master with no placeholder at all, and a template taken
from such a deck has the master and none of the slides. python-pptx then has no frame to
write into, and the builder dropped the notes without a word: one deck lost a 33-slide
script that way, and was left with 33 empty notes slides that read as "written and lost".
"""

from __future__ import annotations

import zipfile
from pathlib import Path

import pytest
from lxml import etree

A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
TEMPLATE = Path(__file__).parent.parent / "sdpm" / "templates" / "blank-dark.pptx"

SLIDES = [
    {"id": "one", "layout": "Blank", "elements": [], "notes": "これは台本です。"},
    {"id": "two", "layout": "Blank", "elements": []},
    {"id": "three", "layout": "Blank", "elements": [], "notes": "{{bold:Second}} script."},
]


def _template(tmp_path: Path, drop=lambda kind: True, reindex: dict | None = None) -> Path:
    """blank-dark with its notes master's placeholders removed: every one by default, or
    the kinds ``drop`` picks. ``reindex`` gives the kinds that stay another ``idx``."""
    out = tmp_path / "template.pptx"
    with zipfile.ZipFile(TEMPLATE) as zin, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            if item.filename == "ppt/notesMasters/notesMaster1.xml":
                root = etree.fromstring(data)
                tree = root.find(f"{P}cSld/{P}spTree")
                for sp in list(tree):
                    ph = sp.find(f".//{P}ph")
                    if ph is None:
                        continue
                    if drop(ph.get("type")):
                        tree.remove(sp)
                    elif reindex and ph.get("type") in reindex:
                        ph.set("idx", str(reindex[ph.get("type")]))
                data = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)
            zout.writestr(item, data)
    return out


def _build(tmp_path: Path, template: Path, slides: list[dict] = SLIDES) -> Path:
    from sdpm.engine.builder import PPTXBuilder

    builder = PPTXBuilder(str(template), custom_template=True,
                          fonts={"fullwidth": "Meiryo", "halfwidth": "Arial"},
                          default_text_color="#FFFFFF")
    for slide in slides:
        builder.add_slide(slide)
    out = tmp_path / "deck.pptx"
    builder.save(out)
    return out


def _notes(path: Path) -> list[etree._Element]:
    """The notes slide parts of a built deck, in order."""
    with zipfile.ZipFile(path) as z:
        names = sorted(n for n in z.namelist()
                       if n.startswith("ppt/notesSlides/notesSlide") and n.endswith(".xml"))
        return [etree.fromstring(z.read(n)) for n in names]


def _text(part) -> str:
    return "".join(t.text or "" for t in part.iter(f"{A}t"))


def _placeholders(part) -> list[tuple[str | None, str | None]]:
    return [(ph.get("type"), ph.get("idx")) for ph in part.iter(f"{P}ph")]


class TestNotesMasterWithNoPlaceholder:
    @pytest.fixture()
    def deck(self, tmp_path) -> Path:
        return _build(tmp_path, _template(tmp_path))

    def test_the_notes_are_written(self, deck):
        assert [_text(part) for part in _notes(deck)] == ["これは台本です。", "Second script."]

    def test_a_slide_with_no_notes_gets_no_notes_slide(self, deck):
        # Three slides, two with notes: before, two notes slides and not a character in them.
        assert len(_notes(deck)) == 2

    def test_the_placeholder_is_the_one_powerpoint_writes(self, deck):
        first = _notes(deck)[0]
        assert _placeholders(first) == [("body", "1")]
        (sp,) = first.findall(f"{P}cSld/{P}spTree/{P}sp")
        assert sp.find(f"{P}nvSpPr/{P}cNvPr").get("name").startswith("Notes Placeholder")

    def test_it_sits_on_the_notes_page(self, deck):
        # No master says where the body goes, so the slide says so itself.
        with zipfile.ZipFile(deck) as z:
            size = etree.fromstring(z.read("ppt/presentation.xml")).find(f"{P}notesSz")
        page_w, page_h = int(size.get("cx")), int(size.get("cy"))
        xfrm = _notes(deck)[0].find(f".//{P}spPr/{A}xfrm")
        x, y = (int(xfrm.find(f"{A}off").get(k)) for k in ("x", "y"))
        w, h = (int(xfrm.find(f"{A}ext").get(k)) for k in ("cx", "cy"))
        assert 0 < x and 0 < y and x + w < page_w and y + h < page_h
        assert w > page_w / 2 and h > page_h / 4

    def test_styled_notes_keep_their_styling(self, deck):
        second = _notes(deck)[1]
        bold = [r.find(f"{A}t").text for r in second.iter(f"{A}r")
                if r.find(f"{A}rPr") is not None and r.find(f"{A}rPr").get("b") == "1"]
        assert bold == ["Second"]

    def test_the_notes_come_back_through_the_import(self, deck, tmp_path):
        from sdpm.engine.converter.pipeline import pptx_to_json

        slides = pptx_to_json(deck, tmp_path / "imported")["slides"]
        assert [s.get("notes") for s in slides] == ["これは台本です。", None, "Second script."]

    def test_python_pptx_reads_the_frame_it_could_not_find(self, deck):
        from pptx import Presentation

        frame = Presentation(str(deck)).slides[0].notes_slide.notes_text_frame
        assert frame is not None and frame.text == "これは台本です。"


class TestOtherNotesMasters:
    def test_a_master_with_a_body_placeholder_is_used_as_it_is(self, tmp_path):
        (first, _) = _notes(_build(tmp_path, TEMPLATE))
        assert [kind for kind, _ in _placeholders(first)] == ["sldImg", "body", "sldNum"]
        assert _text(first) == "これは台本です。"

    def test_a_master_with_other_placeholders_and_no_body_gets_one_beside_them(self, tmp_path):
        template = _template(tmp_path, drop=lambda kind: kind == "body")
        (first, _) = _notes(_build(tmp_path, template))
        assert [kind for kind, _ in _placeholders(first)] == ["sldImg", "sldNum", "body"]
        assert _text(first) == "これは台本です。"

    def test_an_index_another_placeholder_holds_is_not_given_twice(self, tmp_path):
        template = _template(tmp_path, drop=lambda kind: kind == "body", reindex={"sldImg": 1})
        (first, _) = _notes(_build(tmp_path, template))
        indexes = [idx for _, idx in _placeholders(first)]
        assert len(set(indexes)) == len(indexes) and ("body", "6") in _placeholders(first)


class TestNotesColour:
    """Notes take the notes page's text colour, not the deck's."""

    @pytest.mark.parametrize("empty_master", [False, True], ids=["as-shipped", "no-placeholder"])
    def test_notes_are_not_written_in_the_decks_text_colour(self, tmp_path, empty_master):
        # The deck's text colour here is white, and the notes page is white.
        template = _template(tmp_path) if empty_master else TEMPLATE
        (first, _) = _notes(_build(tmp_path, template))
        assert first.findall(f".//{A}r/{A}rPr/{A}solidFill") == []

    def test_a_colour_the_notes_ask_for_is_kept(self, tmp_path):
        slides = [{"layout": "Blank", "elements": [], "notes": "Say {{#FF9900:this}} aloud."}]
        (part,) = _notes(_build(tmp_path, TEMPLATE, slides))
        colours = [(r.find(f"{A}t").text, r.find(f"{A}rPr/{A}solidFill/{A}srgbClr").get("val"))
                   for r in part.iter(f"{A}r") if r.find(f"{A}rPr/{A}solidFill") is not None]
        assert colours == [("this", "FF9900")]


def test_notes_that_cannot_be_written_are_named_and_the_build_goes_on(tmp_path, monkeypatch, capsys):
    import sdpm.engine.builder as builder_module

    def broken(notes_slide):
        raise ValueError("no place for a placeholder")

    monkeypatch.setattr(builder_module, "_notes_body", broken)
    out = _build(tmp_path, TEMPLATE)
    assert out.is_file()
    err = capsys.readouterr().err
    assert "speaker notes of slide 1 (one) not written" in err
    assert "speaker notes of slide 3 (three) not written" in err
    assert "no place for a placeholder" in err
