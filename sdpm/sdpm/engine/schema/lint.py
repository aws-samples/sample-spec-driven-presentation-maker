# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Slide JSON linter — validates elements against slide-json-spec.md."""

from __future__ import annotations

import json
import re
from typing import Sequence

from sdpm.engine.builder.formatting import TEXT_WARPS
from sdpm.engine.schema.chart import chart_edit_ignored, is_xy_point
from sdpm.engine.schema.comments import is_comment_element
from sdpm.engine.timing.model import IDENTITY_KEYS
from sdpm.utils.text import unescaped_brace_in_styled_text

_COLOR_RE = re.compile(r'^#[0-9A-Fa-f]{6}$')
_ALIGN_VALUES = {"left", "center", "right"}
_VALIGN_VALUES = {"top", "middle", "bottom"}


def lint(data: list | dict, *, include_motion: bool = True) -> list[dict]:
    """Lint slide JSON and return diagnostics.

    Args:
        data: Slide list or presentation dict with "slides" key.
        include_motion: Also validate transitions, identities and the animation
            timeline. Pass False when the caller will resolve overrides first
            and then call :func:`lint_motion`, which is what a build does.

    Returns:
        List of diagnostic dicts with slide, element, rule, message.
        Empty list means no issues found.
    """
    slides = data.get("slides", data) if isinstance(data, dict) else data
    if not isinstance(slides, list):
        return []
    diagnostics: list[dict] = []
    for si, slide in enumerate(slides):
        if include_motion:
            diagnostics.extend(_lint_slide_motion(si, slide))
        for ei, elem in enumerate(slide.get("elements") or []):
            diagnostics.extend(_lint_element(si, ei, elem))
    return diagnostics


def lint_motion(
    slides: list[dict],
    *,
    numbers: list[int] | None = None,
    identity_keys: Sequence[str] = IDENTITY_KEYS,
) -> list[dict]:
    """Motion diagnostics only, for slides whose overrides are resolved.

    A build resolves overrides before it validates, because an effect may target
    an element the slide inherits rather than declares: on the unresolved form
    that reads as ``unknown-animation-target``. :func:`lint` therefore takes
    ``include_motion=False`` there and the build calls this afterwards.

    ``numbers`` gives each slide the index it has in the caller's own list, so a
    partial build does not renumber them. Without it a filtered list numbered
    from zero while :func:`lint` numbered from the full deck, and both ended up
    in one diagnostics list carrying a bare ``slide`` integer.

    ``identity_keys`` lets a build with one switch off drop the reachability
    finding for the key that switch governs — ``id`` for animations,
    ``morphId`` for transitions. See
    :data:`sdpm.engine.timing.model.IDENTITY_KEYS`.
    """
    diagnostics: list[dict] = []
    for position, slide in enumerate(slides):
        if isinstance(slide, dict):
            si = numbers[position] if numbers is not None else position
            diagnostics.extend(_lint_slide_motion(si, slide, identity_keys))
    return diagnostics


def lint_and_sanitize(slide: dict) -> tuple[dict, list[dict]]:
    """Validate slide JSON and remove deprecated properties.

    Called before persisting slide JSON (S3 write-back or local file save).
    Text-based only — no PPTX build needed.

    Args:
        slide: Single slide dict (with "elements" key).

    Returns:
        (sanitized_slide, diagnostics) — cleaned dict and list of issues found.
    """
    import copy
    cleaned = copy.deepcopy(slide)
    diagnostics: list[dict] = _lint_slide_motion(0, cleaned)
    for ei, elem in enumerate(cleaned.get("elements") or []):
        diagnostics.extend(_lint_element(0, ei, elem))
        if elem.pop("_spAutoFit", None):
            diagnostics.append(_diag(0, ei, "deprecated-autofit",
                "_spAutoFit is deprecated and was removed. "
                "Use measure to detect overflow instead."))
    return cleaned, diagnostics


def _lint_slide_motion(
    si: int, slide: dict, identity_keys: Sequence[str] = IDENTITY_KEYS
) -> list[dict]:
    """Project path-aware motion diagnostics into the existing lint shape."""
    from sdpm.engine.timing import validate_slide_motion

    return [
        _diag(si, -1, diagnostic.rule, f"{diagnostic.path}: {diagnostic.message}")
        for diagnostic in validate_slide_motion(slide, identity_keys=identity_keys)
    ]


def _diag(slide: int, element: int, rule: str, message: str) -> dict:
    return {"slide": slide, "element": element, "rule": rule, "message": message}


# ---------------------------------------------------------------------------
# Dispatch
# ---------------------------------------------------------------------------

def _lint_element(si: int, ei: int, elem: dict) -> list[dict]:
    if is_comment_element(elem):
        return []
    # A typed element may carry ``_comment`` as an annotation; lint it as usual.
    etype = elem.get("type")
    if etype is None:
        return [_diag(si, ei, "missing-type", "element has no 'type' field")]
    results: list[dict] = []
    checker = _TYPE_CHECKERS.get(etype)
    if checker:
        results.extend(checker(si, ei, elem))
    # Common checks for all element types
    results.extend(_lint_common(si, ei, elem))
    return results


# ===================================================================
# Common checks (all element types)
# ===================================================================

def _lint_common(si: int, ei: int, elem: dict) -> list[dict]:
    results: list[dict] = []
    # opacity
    val = elem.get("opacity")
    if val is not None and (not isinstance(val, (int, float)) or val < 0 or val > 1):
        results.append(_diag(si, ei, "invalid-opacity",
                             f"opacity {val} is out of range. Must be 0–1."))
    # fontSize
    fs = elem.get("fontSize")
    if fs is not None:
        if not isinstance(fs, (int, float)) or fs <= 0:
            results.append(_diag(si, ei, "invalid-fontSize",
                                 f"fontSize {fs} is invalid. Must be a positive number."))
        elif isinstance(fs, float) and fs != 10.5:
            results.append(_diag(si, ei, "invalid-fontSize",
                                 f"fontSize {fs} is non-integer. Only integers and 10.5 are valid."))
    # color fields
    for key in ("fill", "color", "fontColor", "line"):
        c = elem.get(key)
        if isinstance(c, str) and c not in ("none", ""):
            if c.startswith("#") and not _COLOR_RE.match(c):
                results.append(_diag(si, ei, "invalid-color",
                                     f"'{key}' value '{c}' is not valid #RRGGBB."))
    # align
    a = elem.get("align")
    if a is not None and a not in _ALIGN_VALUES:
        results.append(_diag(si, ei, "invalid-align",
                             f"align '{a}' is not valid. Allowed: {sorted(_ALIGN_VALUES)}"))
    # verticalAlign
    va = elem.get("verticalAlign")
    if va is not None and va not in _VALIGN_VALUES:
        results.append(_diag(si, ei, "invalid-verticalAlign",
                             f"verticalAlign '{va}' is not valid. Allowed: {sorted(_VALIGN_VALUES)}"))
    # textWarp preset — a name outside the enumeration makes PowerPoint offer
    # to repair the file, so it is worth saying before the deck is built.
    warp = elem.get("textWarp")
    preset = warp.get("preset") if isinstance(warp, dict) else warp
    if isinstance(preset, str) and preset not in TEXT_WARPS:
        results.append(_diag(si, ei, "invalid-textWarp",
                             f"textWarp preset '{preset}' is not an OOXML warp name."))
    # styled text whose tag holds a bare }
    text = elem.get("text")
    if isinstance(text, str) and unescaped_brace_in_styled_text(text):
        results.append(_diag(si, ei, "unescaped-brace-in-styled-text",
                             "A styled-text tag holds a '}' that is not written '\\\\}'. "
                             "The tag ends at the first '}}', so the rest of the text "
                             "loses the style or the tag prints on the slide as written."))
    # out-of-bounds (bbox elements)
    # Width is a D1 constant (always 1920 px). Height is template-dependent
    # and validated at generate time with the real slide dimensions instead.
    etype = elem.get("type", "")
    if etype in ("shape", "textbox", "image", "chart", "table", "video", "freeform"):
        x = elem.get("x", 0)
        w = elem.get("width", 0)
        if isinstance(x, (int, float)) and isinstance(w, (int, float)) and x + w > 1920:
            results.append(_diag(si, ei, "out-of-bounds",
                                 f"x({x}) + width({w}) = {x+w} exceeds slide width 1920."))
    return results


# ===================================================================
# line
# ===================================================================

_BBOX_KEYS = {"x", "y", "width", "height"}
_ARROW_VALUES = {"arrow", "triangle", "stealth", "oval", "diamond", "none"}
_DASH_VALUES = {"solid", "dash", "dot", "dash_dot", "long_dash", "square_dot",
                "dash_dot_dot", "long_dash_dot"}
_CONNECTOR_VALUES = {"straight", "elbow", "curved"}


def _lint_line(si: int, ei: int, elem: dict) -> list[dict]:
    results: list[dict] = []
    has_points = "points" in elem
    has_x1 = "x1" in elem
    has_bbox = bool(_BBOX_KEYS & elem.keys())

    if not has_points and not has_x1:
        if has_bbox:
            bbox_found = sorted(_BBOX_KEYS & elem.keys())
            results.append(_diag(
                si, ei, "line-bbox-keys",
                f"line element uses {bbox_found} instead of x1/y1/x2/y2. "
                f"line requires x1/y1 (start) and x2/y2 (end), or points for polyline."))
        else:
            results.append(_diag(
                si, ei, "line-missing-coords",
                "line element has no coordinates. Use x1/y1/x2/y2 or points."))

    if has_x1 and not has_points:
        for k in ("x1", "y1", "x2", "y2"):
            if k not in elem:
                results.append(_diag(
                    si, ei, "line-missing-coord",
                    f"line element missing '{k}'. All of x1/y1/x2/y2 are required."))

    if has_points:
        pts = elem["points"]
        if not isinstance(pts, list) or len(pts) < 2:
            results.append(_diag(
                si, ei, "line-points-invalid",
                "line points must be an array of 2+ coordinate pairs."))

    for key, allowed in (
        ("arrowStart", _ARROW_VALUES),
        ("arrowEnd", _ARROW_VALUES),
        ("dashStyle", _DASH_VALUES),
        ("connectorType", _CONNECTOR_VALUES),
    ):
        val = elem.get(key)
        if val is not None and val not in allowed:
            results.append(_diag(
                si, ei, f"line-invalid-{key}",
                f"line '{key}' value '{val}' is not valid. Allowed: {sorted(allowed)}"))

    return results


# ===================================================================
# shape
# ===================================================================

_SHAPE_NAMES = {
    "rectangle", "rounded_rectangle", "oval", "circle",
    "arrow_right", "arrow_left", "arrow_up", "arrow_down",
    "arrow_circular", "arrow_left_right", "arrow_up_down",
    "arrow_curved_right", "arrow_curved_left", "arrow_curved_up", "arrow_curved_down",
    "arrow_circular_left", "arrow_circular_left_right",
    "triangle", "diamond", "pentagon", "regular_pentagon", "hexagon", "cross",
    "trapezoid", "parallelogram", "chevron", "donut", "arc", "block_arc",
    "chord", "pie", "pie_wedge", "cloud", "lightning_bolt", "star_5_point",
    "no_symbol",
    "callout_rectangle", "callout_rounded_rectangle", "callout_oval",
    "flowchart_process", "flowchart_decision", "flowchart_terminator",
    "left_brace", "right_brace", "left_bracket", "right_bracket",
    "cylinder", "math_not_equal", "folded_corner",
}

# OOXML preset names that are all lowercase, minus the ones _SHAPE_NAMES
# already spells the same way. The builder writes any unmapped name straight
# into prstGeom, so these draw; the camelCase test below lets a mixed-case
# preset through on its shape alone, and these have no uppercase letter to
# recognise, so they need naming. Lint keeps its own copy to stay free of
# python-pptx (as _SHAPE_NAMES does); a test derives the expected set from
# MSO_SHAPE, so the copy cannot go stale.
_OOXML_LOWERCASE_PRESETS = {
    "bevel", "can", "corner", "cube", "decagon", "dodecagon", "ellipse",
    "frame", "funnel", "heart", "heptagon", "moon", "octagon", "plaque",
    "plus", "rect", "ribbon", "sun", "teardrop", "wave",
}


def _lint_shape(si: int, ei: int, elem: dict) -> list[dict]:
    results: list[dict] = []
    shape = elem.get("shape")
    if shape is None:
        # The builder silently skips shape elements without a 'shape' key,
        # so the element would vanish from the PPTX with no trace.
        results.append(_diag(si, ei, "shape-missing-name",
                             "shape element requires 'shape' (e.g. 'rectangle'). "
                             "Without it the element is silently dropped from the PPTX."))
    elif shape in _OOXML_LOWERCASE_PRESETS:
        # A preset whose OOXML name is all lowercase, so the camelCase test
        # below cannot tell it from a typo. The builder draws it (verified:
        # 'heart' comes out as <a:prstGeom prst="heart">), so warning here
        # told the composer a working shape did not exist.
        pass
    elif shape not in _SHAPE_NAMES:
        if re.fullmatch(r"[a-z][a-zA-Z0-9]*", shape) and re.search(r"[A-Z0-9]", shape):
            # camelCase = raw OOXML preset (round2SameRect, snip1Rect, …).
            # The builder passes these through verbatim, so they render
            # correctly — common in imported decks. Not worth a warning.
            # (Pure-lowercase typos like 'rectangel' still get flagged.)
            pass
        else:
            results.append(_diag(si, ei, "shape-unknown-name",
                                 f"shape name '{shape}' is not recognized."))
    results.extend(_lint_bbox_required(si, ei, elem, "shape"))
    return results


# ===================================================================
# textbox
# ===================================================================

def _lint_textbox(si: int, ei: int, elem: dict) -> list[dict]:
    results: list[dict] = []
    if "height" not in elem:
        results.append(_diag(si, ei, "textbox-missing-height",
                             "textbox requires 'height'. Text overflow cannot be detected without it."))
    return results


# ===================================================================
# image
# ===================================================================

def _lint_image(si: int, ei: int, elem: dict) -> list[dict]:
    results: list[dict] = []
    if "src" not in elem:
        results.append(_diag(si, ei, "image-missing-src",
                             "image element requires 'src'."))
    results.extend(_lint_bbox_required(si, ei, elem, "image"))
    sat = elem.get("saturation")
    if sat is not None and sat not in (0, -100):
        results.append(_diag(si, ei, "image-saturation-unsupported",
                             f"saturation {sat!r} is not applied; only -100 (grayscale) "
                             "is supported. Use duotone for a tinted look."))
    return results


# ===================================================================
# chart
# ===================================================================

_CHART_TYPES = {"bar", "line", "pie", "donut", "radar", "area", "scatter"}


def _lint_point_keys(
    si: int, ei: int, series_index: int, series_entry: dict, n_categories: int | None,
) -> list[dict]:
    """Validate per-point chart metadata keys and colours."""
    results: list[dict] = []
    series_name = series_entry.get("name", f"series[{series_index}]")

    for field in ("pointColors", "_pointXml"):
        entries = series_entry.get(field)
        if not isinstance(entries, dict):
            continue
        for key, value in entries.items():
            if not isinstance(key, str) or not key.isascii() or not key.isdigit():
                results.append(_diag(
                    si, ei, "chart-invalid-point-index",
                    f"series '{series_name}' {field} key '{key}' is not a non-negative integer index.",
                ))
            elif n_categories is not None and int(key) >= n_categories:
                results.append(_diag(
                    si, ei, "chart-invalid-point-index",
                    f"series '{series_name}' {field} index '{key}' is outside the {n_categories} categories.",
                ))

            if field == "pointColors" and (
                not isinstance(value, str) or not _COLOR_RE.fullmatch(value)
            ):
                results.append(_diag(
                    si, ei, "invalid-color",
                    f"series '{series_name}' pointColors value '{value}' at index '{key}' is not valid #RRGGBB.",
                ))
    return results


def _lint_chart(si: int, ei: int, elem: dict) -> list[dict]:
    results: list[dict] = []
    ct = elem.get("chartType")
    if ct is None:
        results.append(_diag(si, ei, "chart-missing-chartType",
                             "chart element has no 'chartType'. Specify bar, line, pie, donut, radar, area, or scatter."))
    elif ct not in _CHART_TYPES:
        results.append(_diag(si, ei, "chart-invalid-chartType",
                             f"chartType '{ct}' is not valid. Allowed: {sorted(_CHART_TYPES)}"))

    series = elem.get("series")
    if not series:
        results.append(_diag(si, ei, "chart-missing-series",
                             "chart element has no 'series' data."))
    elif not isinstance(series, list):
        results.append(_diag(si, ei, "chart-series-not-object",
                             f"chart 'series' must be a list of objects, got {type(series).__name__}."))
    elif ct == "scatter":
        for i, s in enumerate(series):
            if not isinstance(s, dict):
                results.append(_diag(
                    si, ei, "chart-series-not-object",
                    f"series[{i}] must be an object with 'points', got {type(s).__name__}."))
                continue
            points = s.get("points")
            if not points or not isinstance(points, list):
                results.append(_diag(
                    si, ei, "chart-missing-points",
                    f"scatter series[{i}] has no 'points' (expected a list of [x, y] pairs)."))
            else:
                for j, pt in enumerate(points):
                    if not is_xy_point(pt):
                        results.append(_diag(
                            si, ei, "chart-invalid-point",
                            f"scatter series[{i}] points[{j}] is {json.dumps(pt, default=str)}, "
                            "not [x, y] with two numbers; the build skips it."))
            results.extend(_lint_point_keys(si, ei, i, s, None))
    else:
        cats = elem.get("categories", [])
        n_categories = len(cats) if "categories" in elem and isinstance(cats, list) else None
        if cats:
            n_cats = len(cats)
            for i, s in enumerate(series):
                if not isinstance(s, dict):
                    results.append(_diag(
                        si, ei, "chart-series-not-object",
                        f"series[{i}] must be an object with 'values', got {type(s).__name__}."))
                    continue
                vals = s.get("values", [])
                if len(vals) != n_cats:
                    results.append(_diag(
                        si, ei, "chart-series-values-mismatch",
                        f"series[{i}] has {len(vals)} values but categories has {n_cats}."))
        for i, s in enumerate(series):
            if isinstance(s, dict):
                results.extend(_lint_point_keys(si, ei, i, s, n_categories))

    if elem.get("holeSize") is not None and ct != "donut":
        results.append(_diag(si, ei, "chart-holeSize-wrong-type",
                             f"holeSize is only valid for chartType 'donut', not '{ct}'."))
    if elem.get("stacked") and ct not in ("bar", "area", None):
        results.append(_diag(si, ei, "chart-stacked-wrong-type",
                             f"stacked is only valid for chartType 'bar' or 'area', not '{ct}'."))

    results.extend(_lint_bbox_required(si, ei, elem, "chart"))
    if chart_edit_ignored(elem):
        results.append(_diag(
            si, ei, "chart-edit-ignored",
            "this chart was read back from a PPTX as a chart type or combination of plots that "
            "chartType cannot describe, so the build keeps the original chart from _chartXml and "
            "the edits to its JSON are not applied. Delete _chartXml to build it from its JSON "
            f"as a '{ct}' chart instead (the original chart type and styling are then lost)."))
    return results


# ===================================================================
# table
# ===================================================================

def _lint_table(si: int, ei: int, elem: dict) -> list[dict]:
    results: list[dict] = []
    headers = elem.get("headers")
    rows = elem.get("rows")

    if not headers:
        results.append(_diag(si, ei, "table-missing-headers",
                             "table element has no 'headers'."))
    if not rows:
        results.append(_diag(si, ei, "table-missing-rows",
                             "table element has no 'rows'."))

    if headers and isinstance(headers, list):
        n_cols = len(headers)
        col_widths = elem.get("colWidths")
        if col_widths and isinstance(col_widths, list) and len(col_widths) != n_cols:
            results.append(_diag(
                si, ei, "table-column-count-mismatch",
                f"colWidths has {len(col_widths)} entries but headers has {n_cols} columns."))
        if rows and isinstance(rows, list):
            for ri, row in enumerate(rows):
                if isinstance(row, list) and len(row) != n_cols:
                    results.append(_diag(
                        si, ei, "table-column-count-mismatch",
                        f"rows[{ri}] has {len(row)} cells but headers has {n_cols} columns."))

    results.extend(_lint_bbox_required(si, ei, elem, "table"))
    return results


# ===================================================================
# freeform
# ===================================================================

_FREEFORM_CMDS = {"M", "L", "C", "Q", "A", "Z"}


def _lint_freeform(si: int, ei: int, elem: dict) -> list[dict]:
    results: list[dict] = []
    path = elem.get("path")
    paths = elem.get("paths")
    custom = elem.get("customGeometry")

    if not path and not paths and not custom:
        results.append(_diag(si, ei, "freeform-missing-path",
                             "freeform element has no 'path', 'paths', or 'customGeometry'."))

    if path and isinstance(path, list):
        first = path[0] if path else None
        if isinstance(first, dict) and first.get("cmd") != "M":
            results.append(_diag(si, ei, "freeform-no-moveTo",
                                 "freeform path must start with 'M' (moveTo) command."))
        for pi, cmd in enumerate(path):
            if not isinstance(cmd, dict):
                results.append(_diag(
                    si, ei, "freeform-invalid-cmd",
                    f"freeform path[{pi}] must be an object like {{\"cmd\": \"M\", ...}}, got {type(cmd).__name__}."))
                continue
            c = cmd.get("cmd")
            if c and c not in _FREEFORM_CMDS:
                results.append(_diag(
                    si, ei, "freeform-invalid-cmd",
                    f"freeform path[{pi}] cmd '{c}' is not valid. Allowed: {sorted(_FREEFORM_CMDS)}"))

    results.extend(_lint_bbox_required(si, ei, elem, "freeform"))
    return results


# ===================================================================
# include
# ===================================================================

def _lint_include(si: int, ei: int, elem: dict) -> list[dict]:
    if "src" not in elem:
        return [_diag(si, ei, "include-missing-src",
                       "include element requires 'src'.")]
    return []


# ===================================================================
# video
# ===================================================================

def _lint_video(si: int, ei: int, elem: dict) -> list[dict]:
    results: list[dict] = []
    if "src" not in elem:
        results.append(_diag(si, ei, "video-missing-src",
                             "video element requires 'src'."))
    results.extend(_lint_bbox_required(si, ei, elem, "video"))
    return results


# ===================================================================
# Scope note: syntax and value-domain checks only
# ===================================================================
# This linter validates declared values (missing keys, invalid enums/colors,
# count mismatches, silent-drop hazards). Layout QUALITY rules were tried
# here and removed — judging rendering outcomes from declared values is the
# wrong layer. Rejected, with reasons:
# - text overflow estimation: real overflow is measured from LibreOffice SVG
#   (measure / run_python's measure_slides), which the compose workflow
#   already runs on every save. A heuristic duplicate sat right at the
#   measured boundary (fontSize x 2.35/line) and added noise, not safety.
# - minimum font size: no universal threshold exists — chart legends use 10,
#   diagram annotations 11 (both per official guides). Per-deck minimums are
#   the Token Discipline check's job (checks/font_size.py).
# - declared-color contrast: the declared fill/background rarely matches what
#   actually renders behind text (template backgrounds, overlays, gradients).
#   Contrast belongs in rendering-based measurement (SVG), not here.

# ===================================================================
# Helpers
# ===================================================================

def _lint_bbox_required(si: int, ei: int, elem: dict, etype: str) -> list[dict]:
    results: list[dict] = []
    for k in ("x", "y"):
        if k not in elem:
            results.append(_diag(si, ei, f"{etype}-missing-{k}",
                                 f"{etype} element missing '{k}'."))
    return results


# ===================================================================
# Registry
# ===================================================================

_TYPE_CHECKERS = {
    "line": _lint_line,
    "shape": _lint_shape,
    "textbox": _lint_textbox,
    "image": _lint_image,
    "chart": _lint_chart,
    "table": _lint_table,
    "freeform": _lint_freeform,
    "include": _lint_include,
    "video": _lint_video,
}
