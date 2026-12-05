# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Extract live-preview layout regions from slide element annotations."""

import math
import re

_REGION_COMMENT = re.compile(r"^region:\s*(.+)$", re.IGNORECASE)


def _legacy_region_name(comment: object) -> str | None:
    """Return the region name a pre-``region``-key comment encodes (``region: <name>``)."""
    if not isinstance(comment, str):
        return None
    value = comment.strip()
    if value.lower() == "content region":
        return "content"
    match = _REGION_COMMENT.fullmatch(value)
    if not match:
        return None
    name = match.group(1).strip()
    return name or None


def region_name(element: object) -> str | None:
    """The name of the layout region an element declares, or None.

    A region names itself with the ``region`` key; its ``_comment`` is then free
    text (what the content composer should put there). The older form, the name
    inside ``_comment`` (``region: <name>``, or the shorthand ``content region``),
    is still read. When ``region`` is present it decides, even if it is malformed.
    """
    if not isinstance(element, dict):
        return None
    if "region" in element:
        name = element["region"]
        if not isinstance(name, str):
            return None
        return name.strip() or None
    return _legacy_region_name(element.get("_comment"))


def declares_region(element: object) -> bool:
    """True when an element means to be a region, well-formed or not (lint uses it)."""
    if not isinstance(element, dict):
        return False
    if "region" in element:
        return True
    comment = element.get("_comment")
    return isinstance(comment, str) and comment.strip().lower().startswith("region")


def _is_number(value: object) -> bool:
    """Accept finite JSON numbers, excluding booleans."""
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def is_comment_element(element: object) -> bool:
    """True for a comment-only entry in ``elements`` — no ``type``, and ``_comment`` or ``region``.

    Section markers (``{"_comment": "--- Problem ---"}``) and layout regions
    (``{"region": "body", "_comment": "..", "x": .., "y": .., "w": .., "h": ..}``,
    or the older ``{"_comment": "region: body", ...}``) are comment-only and
    produce no shape. An element that *has* a ``type`` is a real element even
    when it also carries ``_comment`` (the spec allows the key inside elements as
    an annotation); it must be built, diffed and linted like any other element.
    """
    return (
        isinstance(element, dict)
        and "type" not in element
        and ("_comment" in element or "region" in element)
    )


def extract_regions(slide: dict) -> list[dict]:
    """Extract valid 1920-based layout regions from a slide definition.

    A region is a slide element with a ``region`` name (``region_name``) and
    numeric ``x`` / ``y`` / ``w`` / ``h`` (``width`` / ``height`` accepted).
    Malformed names and non-numeric bounds are ignored.
    """
    if not isinstance(slide, dict):
        return []
    elements = slide.get("elements")
    if not isinstance(elements, list):
        return []

    regions: list[dict] = []
    for element in elements:
        if not isinstance(element, dict):
            continue
        name = region_name(element)
        width = element.get("w", element.get("width"))
        height = element.get("h", element.get("height"))
        bounds = (element.get("x"), element.get("y"), width, height)
        if name is None or not all(_is_number(value) for value in bounds):
            continue
        x, y, w, h = bounds
        regions.append({"name": name, "x": x, "y": y, "w": w, "h": h})
    return regions
