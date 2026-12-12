# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""The import's side: a block read off a slide comes back as an ``interactive`` element."""

from __future__ import annotations

import sys
from pathlib import Path

from sdpm.engine.converter.constants import get_emu_per_px
from sdpm.engine.interactive import ELEMENT_TYPE, SOURCE_DIR
from sdpm.engine.interactive.document import stage_size
from sdpm.engine.interactive.package import read_block

# px two sizes may differ by and still be one size: what sdpm.engine.diff lets pass as rounding.
_SAME_SIZE = 2


def extract_interactive_block(node, slide, output_dir, slide_idx: int, block_idx: int):
    """``(element, shape id)`` for the block an ``mc:AlternateContent`` holds, or ``(None, None)``.

    The block's document is written to ``includes/`` as it is in the file and its picture to
    ``images/``; the element names both, so the build needs no browser to put it back.
    Without ``output_dir`` there is nowhere to put the document, and the caller keeps the
    picture as an image.

    The shape id is the one both branches of the ``mc:AlternateContent`` carry, for a caller
    that maps what points at a shape (an animation target) onto the element.
    """
    if output_dir is None:
        return None, None
    block = read_block(node, slide.part)
    if block is None:
        return None, None
    name = f"slide{slide_idx + 1}_block{block_idx + 1}"
    try:
        source_dir = Path(output_dir) / SOURCE_DIR
        source_dir.mkdir(exist_ok=True)
        (source_dir / f"{name}.html").write_text(block.html, encoding="utf-8", newline="")
    except OSError as e:
        print(f"Warning: Failed to save interactive block: {e}", file=sys.stderr)
        return None, None
    emu_per_px = get_emu_per_px()
    x, y, cx, cy = block.box
    elem = {
        "type": ELEMENT_TYPE,
        "src": f"{SOURCE_DIR}/{name}.html",
        "x": round(x / emu_per_px),
        "y": round(y / emu_per_px),
        "width": round(cx / emu_per_px),
        "height": round(cy / emu_per_px),
    }
    # A block sdpm built says in its document what size it was laid out at. When the box is
    # another size, someone resized the block in PowerPoint, which scales the stage and does
    # not lay it out again: both sizes come back, so that a rebuild keeps the stage. Within
    # what the hand-edit diff itself lets pass as rounding, they are one size and the keys
    # stay out. A document PowerPoint made carries no such size.
    stage = stage_size(block.html)
    if stage and (abs(stage[0] - elem["width"]) > _SAME_SIZE or abs(stage[1] - elem["height"]) > _SAME_SIZE):
        elem["stageWidth"], elem["stageHeight"] = stage
    if block.picture and block.picture_type in ("image/png", "image/jpeg"):
        ext = "png" if block.picture_type == "image/png" else "jpg"
        images_dir = Path(output_dir) / "images"
        images_dir.mkdir(exist_ok=True)
        (images_dir / f"{name}.{ext}").write_bytes(block.picture)
        elem["poster"] = f"images/{name}.{ext}"
    if block.alt:
        elem["alt"] = block.alt
    return elem, block.shape_id
