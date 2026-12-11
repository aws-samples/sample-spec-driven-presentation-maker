# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Preview: PNG generation, layout imbalance check."""

import sys
from pathlib import Path

from pptx import Presentation

from sdpm.engine import emu_per_px as _emu_per_px

from .backend import detect_backend, get_work_dir  # noqa: F401


def export_pdf(pptx_path, pdf_path, work_dir=None):
    """Export PPTX to PDF via detected presentation backend."""
    backend = detect_backend()
    if backend is None:
        print("Warning: PDF export skipped (no presentation app available)", file=sys.stderr)
        return False
    return backend.export_pdf(Path(pptx_path), Path(pdf_path), work_dir=work_dir)


def check_layout_imbalance(pptx_path, slide_defs=None):
    """Detect slides where bbox centroid deviates from content area center and print results."""
    alerts = check_layout_imbalance_data(pptx_path, slide_defs)
    if alerts:
        print(f"⚠️  Layout bias detected ({len(alerts)} slides):")
        for a in alerts:
            print(f"  page{a['slide']:02d} ({a['layout']}) | {a['bbox']} | centroid offset: {a['offset']} ({a['direction']})")
        print("  → MUST FIX unless the layout type is intentionally asymmetric (e.g. title, section, agenda, thankyou).")
        print("  → Action: Increase element heights, expand spacing between elements, or add content to fill the empty area. Fix one slide at a time. Do NOT batch-fix.")


def check_layout_imbalance_data(pptx_path, slide_defs=None):
    """Detect slides where bbox centroid deviates from content area center."""
    _THRESHOLD = 0.03
    prs = Presentation(str(pptx_path))
    emu = _emu_per_px(prs.slide_width)
    _SW = int(prs.slide_width / emu)
    _SH = int(prs.slide_height / emu)
    _TITLE_BOTTOM = int(_SH * 0.13)
    _CONTENT_BOTTOM = int(_SH * 0.88)
    _CY = (_TITLE_BOTTOM + _CONTENT_BOTTOM) / 2
    _CA_H = _CONTENT_BOTTOM - _TITLE_BOTTOM
    alerts = []
    for slide_idx, slide in enumerate(prs.slides, 1):
        layout = "content"
        if slide_defs and slide_idx <= len(slide_defs):
            layout = slide_defs[slide_idx - 1].get("layout", "content")
        min_x, min_y, max_x, max_y = _SW, _SH, 0, 0
        has_elem = False
        for shape in slide.shapes:
            if shape.is_placeholder:
                continue
            # A shape with no a:xfrm has no position of its own: legal OOXML, and what a
            # rawShape the importer kept verbatim can carry. There is nothing to measure (#741).
            if shape.left is None or shape.top is None or shape.width is None or shape.height is None:
                continue
            x = int(shape.left / emu)
            y = int(shape.top / emu)
            min_x, min_y = min(min_x, x), min(min_y, y)
            max_x, max_y = max(max_x, x + int(shape.width / emu)), max(max_y, y + int(shape.height / emu))
            has_elem = True
        # An interactive block is on the slide and not among python-pptx's shapes; without
        # it a slide with text on one side and a block on the other reads as lopsided.
        from sdpm.engine.interactive.package import block_boxes

        for left, top, width, height in block_boxes(slide):
            x, y = int(left / emu), int(top / emu)
            min_x, min_y = min(min_x, x), min(min_y, y)
            max_x, max_y = max(max_x, x + int(width / emu)), max(max_y, y + int(height / emu))
            has_elem = True
        if not has_elem:
            continue
        cy = (min_y + max_y) / 2
        dy = (cy - _CY) / _CA_H
        if abs(dy) > _THRESHOLD:
            alerts.append({
                "slide": slide_idx,
                "layout": layout,
                "bbox": f"x={min_x}..{max_x} y={min_y}..{max_y} (of {_SW}x{_SH})",
                "offset": f"{dy:+.1%}",
                "direction": "bottom-heavy" if dy > 0 else "top-heavy",
            })
    return alerts


