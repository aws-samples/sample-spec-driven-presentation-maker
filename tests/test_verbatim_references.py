# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""What a group or shape kept verbatim refers to comes along with its XML.

The XML names a link's address and a picture's file by a relationship of the slide it was read
from. The rebuilt slide has none of those relationships, so whatever the import does not save is
a dead link or a missing picture there.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest
from lxml import etree
from PIL import Image
from pptx import Presentation
from pptx.opc.constants import RELATIONSHIP_TYPE as RT
from pptx.oxml.ns import qn
from pptx.util import Emu

from sdpm.api import generate
from sdpm.engine.converter import pptx_to_json

URL = "https://example.com/a?b=1&c=2"
_R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"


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
    (deck / "slides" / "s1.json").write_text(json.dumps({"layout": "Blank", "elements": elements}))
    return deck


def _source(tmp_path: Path, kept: str):
    """A presentation whose only element the import keeps verbatim, and the text box in it."""
    box = {"type": "textbox", "x": 200, "y": 200, "width": 400, "height": 120, "text": "GO",
           "textWarp": {"preset": "textArchUp"}}
    out = tmp_path / "source.pptx"
    generate(_deck(tmp_path / "source", [box] if kept == "shape" else [
        {"type": "group", "elements": [box]}]), output_path=out)
    prs = Presentation(str(out))
    shape = prs.slides[0].shapes[0]
    if kept == "group":
        shape.rotation = 15.0
        shape = shape.shapes[0]
    else:
        # A guide that is a formula has no place in `textWarp`, so this one stays verbatim.
        warp = shape._element.find(f".//{qn('a:prstTxWarp')}")
        guide = etree.SubElement(warp.find(qn("a:avLst")), qn("a:gd"))
        guide.set("name", "adj")
        guide.set("fmla", "*/ 100 w ss")
    return prs, shape


def _add_link(shape, tag: str, rid: str, **attributes: str) -> None:
    """A link on the shape itself, or for ``hlinkMouseOver`` and "text click" on its text."""
    on_text = tag in ("text click", "hlinkMouseOver")
    parent = shape._element.find(f".//{qn('a:rPr' if on_text else 'p:cNvPr')}")
    link = etree.SubElement(parent, qn(f"a:{'hlinkClick' if tag == 'text click' else tag}"))
    link.set(qn("r:id"), rid)
    for name, value in attributes.items():
        link.set(name, value)


def _rebuilt(tmp_path: Path, prs, forget: str = "") -> tuple[dict, object]:
    """The element read back from *prs*, and the slide built from it. ``forget`` names a key an
    older import did not write."""
    source = tmp_path / "in.pptx"
    prs.save(str(source))
    (elem,) = pptx_to_json(source, tmp_path / "extracted")["slides"][0]["elements"]
    if forget:
        del elem[forget]
    deck = _deck(tmp_path / "again", [elem])
    if (tmp_path / "extracted" / "images").exists():
        shutil.copytree(tmp_path / "extracted" / "images", deck / "images")
    again = tmp_path / "again.pptx"
    generate(deck, output_path=again)
    return elem, Presentation(str(again)).slides[0]


def _references(slide) -> list[tuple[str, str]]:
    """Every (element, target) the slide's XML refers to by relationship id."""
    rels = slide.part.rels
    return [(etree.QName(node).localname, rels[rid].target_ref if rid in rels else None)
            for node in slide._element.iter()
            for name, rid in node.attrib.items() if name.startswith(_R) and rid]


@pytest.mark.parametrize("kept", ["group", "shape"])
@pytest.mark.parametrize("tag", ["text click", "hlinkMouseOver", "hlinkClick", "hlinkHover"])
def test_a_link_still_leads_where_it_did(tmp_path: Path, kept: str, tag: str) -> None:
    prs, shape = _source(tmp_path, kept)
    _add_link(shape, tag, prs.slides[0].part.relate_to(URL, RT.HYPERLINK, is_external=True))
    elem, slide = _rebuilt(tmp_path, prs)
    assert elem.get(f"_{kept}Xml"), "the element should be kept verbatim"
    assert _references(slide) == [("hlinkClick" if tag == "text click" else tag, URL)]


@pytest.mark.parametrize("kept", ["group", "shape"])
def test_a_jump_to_another_slide_is_dropped_and_said(tmp_path: Path, kept: str, capsys) -> None:
    """The slide it leads to may not be built yet, or not be in the deck at all."""
    prs, shape = _source(tmp_path, kept)
    other = prs.slides.add_slide(prs.slide_layouts[6])
    _add_link(shape, "hlinkClick", prs.slides[0].part.relate_to(other.part, RT.SLIDE),
              action="ppaction://hlinksldjump")
    _, slide = _rebuilt(tmp_path, prs)
    assert _references(slide) == []
    assert "link dropped" in capsys.readouterr().err


def test_an_action_that_needs_no_target_stays(tmp_path: Path, capsys) -> None:
    """"Next slide" is all in ``action``: PowerPoint writes it with an empty ``r:id``."""
    prs, shape = _source(tmp_path, "group")
    _add_link(shape, "hlinkClick", "", action="ppaction://hlinkshowjump?jump=nextslide")
    _, slide = _rebuilt(tmp_path, prs)
    (link,) = slide._element.iter(qn("a:hlinkClick"))
    assert link.get("action") == "ppaction://hlinkshowjump?jump=nextslide"
    assert "link dropped" not in capsys.readouterr().err


def test_a_deck_imported_before_links_were_saved_gets_no_dead_link(tmp_path: Path) -> None:
    prs, shape = _source(tmp_path, "group")
    _add_link(shape, "text click", prs.slides[0].part.relate_to(URL, RT.HYPERLINK, is_external=True))
    _, slide = _rebuilt(tmp_path, prs, forget="_groupLinks")
    assert _references(slide) == []


def test_a_gradient_filled_group_brings_its_picture(tmp_path: Path) -> None:
    """Its fill is why it is kept, in a branch of its own that saved the XML alone."""
    Image.new("RGB", (40, 30), "#33AA55").save(tmp_path / "picture.png")
    prs, _ = _source(tmp_path, "group")
    group = prs.slides[0].shapes[0]
    group.rotation = 0
    group.shapes.add_picture(str(tmp_path / "picture.png"), Emu(1400000), Emu(1400000))
    fill = etree.Element(qn("a:gradFill"))
    stops = etree.SubElement(fill, qn("a:gsLst"))
    for pos, colour in (("0", "FF0000"), ("100000", "0000FF")):
        stop = etree.SubElement(stops, qn("a:gs"))
        stop.set("pos", pos)
        etree.SubElement(stop, qn("a:srgbClr")).set("val", colour)
    group._element.find(f"{qn('p:grpSpPr')}/{qn('a:xfrm')}").addnext(fill)
    elem, slide = _rebuilt(tmp_path, prs)
    assert elem.get("_groupXml"), "the group should be kept verbatim"
    ((kind, target),) = _references(slide)
    assert kind == "blip" and target, "the picture is gone from the rebuilt group"
