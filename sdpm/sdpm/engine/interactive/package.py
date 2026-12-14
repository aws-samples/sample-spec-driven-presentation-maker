# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""The HTML block as PowerPoint stores it: writing one onto a slide, reading one back.

PowerPoint's "interactive slide" (Copilot's *Create interactive slide*, October 2026) is a web
view on the slide. What the file holds was read from decks Copilot made, not from a published
description of the block itself:

- the slide holds one graphic frame that points at a web-extension part, inside an
  ``mc:AlternateContent`` whose fallback is a plain picture of the same box. A reader that
  does not know the block (LibreOffice, a PDF export, a phone) shows the picture;
- the web-extension part (``ppt/webextensions/webextensionN.xml``, the container content
  add-ins have used since Office 2013) names Microsoft's own add-in and carries one
  property, ``contentBlockHtml``: the whole HTML document as a JSON string, plus the picture
  again as its snapshot;
- nothing else in the package mentions it.

Both branches of the ``mc:AlternateContent`` carry the same shape id and name, as Copilot
writes them, so anything that points at the shape by id (an animation target, a hyperlink)
means the block and its picture alike.

Two things are not as Copilot writes them. The name is sdpm's own (``BLOCK_NAME``), and the
frame is not locked in place: Copilot adds ``noMove`` and ``noResize``, which keep whoever
receives the deck from placing a block and which PowerPoint does not need.

Written as Copilot writes it on 2026-12-10, a block opened and ran in PowerPoint for the
web without a repair prompt, in the editor and in the slide show. Written as it is now
(sdpm's name, no ``noMove`` or ``noResize``), a block opened and ran in PowerPoint for Mac
on 2026-12-12: it was moved and resized there, ran at its new box and was saved with both
shapes at it and its name kept. PowerPoint let its ratio change as well, ``noChangeAspect``
or not. Since the change the web was not tried again, and Windows and iPad never were.
"""

from __future__ import annotations

import io
import json
import random
import uuid
from dataclasses import dataclass
from xml.sax.saxutils import escape

from lxml import etree
from pptx.opc.constants import RELATIONSHIP_TYPE as RT
from pptx.opc.package import Part
from pptx.oxml import parse_xml

from sdpm.utils import xml_safe

A_NS = "http://schemas.openxmlformats.org/drawingml/2006/main"
P_NS = "http://schemas.openxmlformats.org/presentationml/2006/main"
R_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
MC_NS = "http://schemas.openxmlformats.org/markup-compatibility/2006"
WE_NS = "http://schemas.microsoft.com/office/webextensions/webextension/2010/11"
PCA_NS = "http://schemas.microsoft.com/office/powerpoint/2013/contentapp"
RT_WEBEXTENSION = "http://schemas.microsoft.com/office/2011/relationships/webextension"
CT_WEBEXTENSION = "application/vnd.ms-office.webextension+xml"

# The add-in that draws the block, and the property it reads, exactly as Copilot writes them.
ADDIN_ID = "fa000000210"
ADDIN_VERSION = "1.0.0.0"
ADDIN_STORE = "en-US"
ADDIN_STORE_TYPE = "sdxcatalog"
HTML_PROPERTY = "contentBlockHtml"
# The object's name in PowerPoint's Selection Pane. Copilot writes "Copilot Content Block";
# PowerPoint does not go by the name (a block named this way opened and ran in PowerPoint
# for Mac), and a deck sdpm made should not carry another product's name on every block.
BLOCK_NAME = "HTML Block"

_ATTR = {'"': "&quot;"}


@dataclass(frozen=True)
class Block:
    """One block read from a slide."""

    html: str
    box: tuple[int, int, int, int]  # x, y, cx, cy in EMU
    picture: bytes | None  # the fallback picture
    picture_type: str | None  # its content type
    shape_id: int | None
    alt: str | None


def _webextension_xml(html: str, snapshot_rid: str) -> bytes:
    # ensure_ascii: Copilot writes every non-ASCII character as \uXXXX, so the value is
    # plain ASCII whatever the document holds.
    value = escape(json.dumps(html, ensure_ascii=True), _ATTR)
    guid = "{" + str(uuid.uuid4()).upper() + "}"
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\r\n'
        f'<we:webextension xmlns:we="{WE_NS}" id="{guid}">'
        f'<we:reference id="{ADDIN_ID}" version="{ADDIN_VERSION}" store="{ADDIN_STORE}" '
        f'storeType="{ADDIN_STORE_TYPE}"/>'
        "<we:alternateReferences/>"
        f'<we:properties><we:property name="{HTML_PROPERTY}" value="{value}"/></we:properties>'
        "<we:bindings/>"
        f'<we:snapshot xmlns:r="{R_NS}" r:embed="{snapshot_rid}"/>'
        "</we:webextension>"
    ).encode("utf-8")


def _frame_xml(shape_id: int, we_rid: str, img_rid: str, box: tuple[int, int, int, int], alt: str | None) -> str:
    x, y, cx, cy = box
    creation = "{" + str(uuid.uuid4()).upper() + "}"
    # Not a secret: PowerPoint's own per-object modification id, any 32-bit number.
    mod_id = random.randint(1, 2**32 - 1)  # nosec B311
    descr = f' descr="{escape(alt, _ATTR)}"' if alt else ""
    nv = (
        f'<p:cNvPr id="{shape_id}" name="{BLOCK_NAME}"{descr} title="{BLOCK_NAME}"><a:extLst>'
        '<a:ext uri="{FF2B5EF4-FFF2-40B4-BE49-F238E27FC236}">'
        f'<a16:creationId xmlns:a16="http://schemas.microsoft.com/office/drawing/2014/main" id="{creation}"/>'
        "</a:ext></a:extLst></p:cNvPr>"
    )
    return (
        f'<mc:AlternateContent xmlns:mc="{MC_NS}" xmlns:a="{A_NS}" xmlns:r="{R_NS}" xmlns:p="{P_NS}">'
        f'<mc:Choice xmlns:we="{WE_NS}" xmlns:pca="{PCA_NS}" Requires="we pca">'
        "<p:graphicFrame><p:nvGraphicFramePr>"
        f"{nv}"
        # Copilot also writes noMove and noResize. PowerPoint does not need them: without
        # them a block was moved and resized in PowerPoint for Mac, ran at its new box and
        # was saved with both shapes at it (2026-12-11). Left out, so that whoever receives
        # the deck can place a block. noChangeAspect is kept because Copilot writes it and it
        # does no harm; it does not hold the ratio. In PowerPoint for Mac the corner handles
        # and the edge handles both changed it (1.61 : 1 to 1.11 : 1, 2026-12-12), and the
        # stage, which keeps its own ratio, showed between bands. So the stage's size is
        # kept apart from the box (the element's stageWidth / stageHeight).
        '<p:cNvGraphicFramePr><a:graphicFrameLocks noGrp="1" noChangeAspect="1"/>'
        "</p:cNvGraphicFramePr>"
        '<p:nvPr><p:extLst><p:ext uri="{D42A27DB-BD31-4B8C-83A1-F6EECF244321}">'
        f'<p14:modId xmlns:p14="http://schemas.microsoft.com/office/powerpoint/2010/main" val="{mod_id}"/>'
        "</p:ext></p:extLst></p:nvPr></p:nvGraphicFramePr>"
        f'<p:xfrm><a:off x="{x}" y="{y}"/><a:ext cx="{cx}" cy="{cy}"/></p:xfrm>'
        f'<a:graphic><a:graphicData uri="{WE_NS}">'
        f'<we:webextensionref xmlns:we="{WE_NS}" r:id="{we_rid}"/>'
        "</a:graphicData></a:graphic></p:graphicFrame></mc:Choice>"
        "<mc:Fallback><p:pic><p:nvPicPr>"
        f"{nv}"
        '<p:cNvPicPr><a:picLocks noGrp="1" noRot="1" noChangeAspect="1" '
        'noEditPoints="1" noAdjustHandles="1" noChangeArrowheads="1" noChangeShapeType="1"/></p:cNvPicPr>'
        "<p:nvPr/></p:nvPicPr>"
        f'<p:blipFill><a:blip r:embed="{img_rid}"/><a:stretch><a:fillRect/></a:stretch></p:blipFill>'
        f'<p:spPr><a:xfrm><a:off x="{x}" y="{y}"/><a:ext cx="{cx}" cy="{cy}"/></a:xfrm>'
        '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr></p:pic></mc:Fallback>'
        "</mc:AlternateContent>"
    )


def add_block(prs, slide, html: str, picture: bytes, *,
              box: tuple[int, int, int, int] | None = None, alt: str | None = None):
    """Put an HTML block on *slide* and return the node appended to its shape tree.

    The block's two shapes share one id, one past every id the slide holds. In a build the
    slide may later receive raw XML that brings that id with it; the build's pass over each
    new element (``sdpm.engine.builder.shape_ids.free_shape_ids``) then moves both shapes of
    the ``mc:AlternateContent`` together to a free one.

    Args:
        html: the whole document the block runs, self-contained.
        picture: what a reader that cannot run the block shows in its place (PNG or JPEG).
        box: ``(x, y, cx, cy)`` in EMU; the whole slide when omitted.
        alt: alt text, written on the block and on its picture.
    """
    box = tuple(int(v) for v in (box or (0, 0, prs.slide_width, prs.slide_height)))
    package = prs.part.package
    image_part, img_rid = slide.part.get_or_add_image_part(io.BytesIO(picture))

    partname = package.next_partname("/ppt/webextensions/webextension%d.xml")
    we_part = Part(partname, CT_WEBEXTENSION, package, b"")
    snapshot_rid = we_part.relate_to(image_part, RT.IMAGE)
    we_part._blob = _webextension_xml(html, snapshot_rid)
    we_rid = slide.part.relate_to(we_part, RT_WEBEXTENSION)

    sp_tree = slide.shapes._spTree
    ids = {int(i) for i in sp_tree.xpath("//@id") if str(i).isdigit()}
    node = parse_xml(_frame_xml(max(ids, default=1) + 1, we_rid, img_rid, box, alt))
    sp_tree.append(node)
    return node


def is_alternate_content(node) -> bool:
    return isinstance(node.tag, str) and node.tag == f"{{{MC_NS}}}AlternateContent"


_BLOCK_REF = (f"{{{MC_NS}}}Choice/{{{P_NS}}}graphicFrame/{{{A_NS}}}graphic/{{{A_NS}}}graphicData/"
              f"{{{WE_NS}}}webextensionref")


def _frame_box(frame) -> tuple[int, int, int, int] | None:
    """``(x, y, cx, cy)`` in EMU of a block's graphic frame, or None when it has no usable box."""
    off = frame.find(f"{{{P_NS}}}xfrm/{{{A_NS}}}off")
    ext = frame.find(f"{{{P_NS}}}xfrm/{{{A_NS}}}ext")
    if off is None or ext is None:
        return None
    try:
        return int(off.get("x", 0)), int(off.get("y", 0)), int(ext.get("cx", 0)), int(ext.get("cy", 0))
    except ValueError:
        return None


def block_boxes(slide) -> list[tuple[int, int, int, int]]:
    """The box of every block on *slide*, ``(x, y, cx, cy)`` in EMU, in drawing order.

    For code that asks python-pptx what is on a slide: ``slide.shapes`` lists the shapes
    python-pptx knows, and an ``mc:AlternateContent`` is not one of them, so a block is on
    the slide and missing from that list. Nothing but the slide's own XML is read.
    """
    boxes = []
    for node in slide.shapes._spTree:
        if not is_alternate_content(node):
            continue
        ref = node.find(_BLOCK_REF)
        box = _frame_box(ref.getparent().getparent().getparent()) if ref is not None else None
        if box is not None:
            boxes.append(box)
    return boxes


def read_block(node, slide_part) -> Block | None:
    """The block an ``mc:AlternateContent`` node of a slide holds, or None when it holds
    something else (a 3D model, an equation) or the block cannot be read."""
    if not is_alternate_content(node):
        return None
    ref = node.find(_BLOCK_REF)
    if ref is None:
        return None
    try:
        part = slide_part.related_part(ref.get(f"{{{R_NS}}}id"))
        root = xml_safe.fromstring(part.blob)
    except (KeyError, etree.XMLSyntaxError):
        return None
    value = next((p.get("value") for p in root.iter(f"{{{WE_NS}}}property")
                  if p.get("name") == HTML_PROPERTY), None)
    if value is None:
        return None
    try:
        html = json.loads(value)
    except ValueError:
        return None
    if not isinstance(html, str):
        return None

    frame = ref.getparent().getparent().getparent()
    box = _frame_box(frame)
    if box is None:
        return None  # no box, or one that is not numbers: the caller keeps the picture, as before
    props = frame.find(f"{{{P_NS}}}nvGraphicFramePr/{{{P_NS}}}cNvPr")
    shape_id = int(props.get("id")) if props is not None and (props.get("id") or "").isdigit() else None
    alt = (props.get("descr") or "").strip() or None if props is not None else None

    picture = picture_type = None
    blip = node.find(f"{{{MC_NS}}}Fallback/{{{P_NS}}}pic/{{{P_NS}}}blipFill/{{{A_NS}}}blip")
    if blip is not None:
        try:
            image = slide_part.related_part(blip.get(f"{{{R_NS}}}embed"))
            picture, picture_type = image.blob, image.content_type
        except KeyError:
            pass
    return Block(html, box, picture, picture_type, shape_id, alt)


def slide_blocks(slide) -> list[Block]:
    """Every block on *slide* that can be read, in drawing order (blocks sit only at the
    slide's top level: the builder refuses one inside a group)."""
    blocks = []
    for node in slide.shapes._spTree:
        block = read_block(node, slide.part)
        if block is not None:
            blocks.append(block)
    return blocks


__all__ = ["BLOCK_NAME", "Block", "add_block", "block_boxes", "is_alternate_content", "read_block", "slide_blocks"]
