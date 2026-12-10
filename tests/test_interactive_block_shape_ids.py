# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""A block next to a group the import kept as raw XML, once both are in the tree.

The fix that keeps every shape id on a rebuilt slide unique (``sdpm.engine.builder.shape_ids``,
PR #826) and the ``interactive`` element were written apart. That fix reserves the ids raw XML
will bring and moves each shape the build creates off them, finding a shape's id at
``./*/p:cNvPr``. A block is an ``mc:AlternateContent`` whose two shapes share one id three
levels down, so it is never moved; it has to be told the reserved ids when it is numbered.

This test is skipped while that module is not here, and says what is needed when it is: in
``PPTXBuilder.add_slide`` the block's line passes the slide's reserved ids on, as the
group's line does::

    elif elem_type == "interactive":
        self._add_interactive(slide, elem, reserved_ids)

Without it a block takes the id a shape inside the kept group has, and an animation or a
link aimed at one of them can land on the other.
"""

from __future__ import annotations

import io
from pathlib import Path

import pytest
from PIL import Image

pytest.importorskip("sdpm.engine.builder.shape_ids", reason="reserved shape ids are not in this tree (PR #826)")

from sdpm.engine.builder import PPTXBuilder  # noqa: E402
from sdpm.engine.interactive.package import MC_NS, P_NS  # noqa: E402

_NS_A = "http://schemas.openxmlformats.org/drawingml/2006/main"
TEMPLATE = Path(__file__).resolve().parent.parent / "sdpm" / "templates" / "blank-light.pptx"


def _kept_group(*shape_ids: int, group_id: int = 90) -> str:
    """A ``p:grpSp`` holding one shape per id, as the import keeps a group it cannot express."""
    shapes = "".join(
        f'<p:sp><p:nvSpPr><p:cNvPr id="{sid}" name="kept-{sid}"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr>'
        '<p:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="100" cy="100"/></a:xfrm></p:spPr></p:sp>'
        for sid in shape_ids)
    return (f'<p:grpSp xmlns:p="{P_NS}" xmlns:a="{_NS_A}"><p:nvGrpSpPr><p:cNvPr id="{group_id}" name="kept"/>'
            "<p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>"
            '<p:grpSpPr><a:xfrm rot="600000"><a:off x="0" y="0"/><a:ext cx="500" cy="500"/>'
            '<a:chOff x="0" y="0"/><a:chExt cx="500" cy="500"/></a:xfrm></p:grpSpPr>'
            f"{shapes}</p:grpSp>")


def test_a_block_does_not_take_an_id_the_kept_group_brings(tmp_path):
    (tmp_path / "includes").mkdir()
    (tmp_path / "includes" / "dial.html").write_text("<div><button>Go</button></div>", encoding="utf-8")
    picture = io.BytesIO()
    Image.new("RGB", (320, 180), "#336699").save(picture, "PNG")
    (tmp_path / "dial.png").write_bytes(picture.getvalue())

    builder = PPTXBuilder(str(TEMPLATE), fonts={"fullwidth": "Meiryo", "halfwidth": "Arial"},
                          default_text_color="#000000", base_dir=tmp_path)
    # 2 to 6 are what the block would be numbered on an empty slide.
    slide = builder.add_slide({"layout": "Blank", "elements": [
        {"type": "interactive", "src": "includes/dial.html", "poster": "dial.png"},
        {"type": "group", "_groupXml": _kept_group(2, 3, 4, 5, 6)},
    ]})
    assert builder.build_warnings == []
    tree = slide.shapes._spTree
    block = next(n for n in tree if n.tag == f"{{{MC_NS}}}AlternateContent")
    twins = [p.get("id") for p in block.iter(f"{{{P_NS}}}cNvPr")]
    assert len(twins) == 2 and twins[0] == twins[1]  # the web view and its picture are one shape
    others = [p.get("id") for p in tree.iter(f"{{{P_NS}}}cNvPr")
              if not any(ancestor is block for ancestor in p.iterancestors())]
    assert len(others) == len(set(others)), others
    assert twins[0] not in others, (twins[0], others)
    assert {"2", "3", "4", "5", "6", "90"} <= set(others)  # the kept group keeps its own
