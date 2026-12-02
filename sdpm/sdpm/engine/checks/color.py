# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Colour token discipline check for inline directives.

Verifies that every colour set inline in a text string (``{{#FF9900:text}}``,
``{{bold,#FF9900:text}}``, nested or link forms) is one of the ``#RRGGBB``
values declared as a custom property in the ``:root`` block of the project's
active style (specs/art-direction.html).

Only inline directives are checked here: a colour given as a JSON key
(``fill``, ``color`` and so on) is a separate slice. Like the font-size check,
this emits warnings only and does not block generation.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Iterable

from sdpm.engine.checks.font_size import find_art_direction
from sdpm.utils.text import parse_styled_text

_ROOT_OPEN_RE = re.compile(r":root\s*\{", re.IGNORECASE)
_CSS_COMMENT_RE = re.compile(r"/\*.*?\*/", re.DOTALL)
# `--name: #RRGGBB;` declarations. `var(--other)` references and other value
# forms (rgb(), 3-digit hex) are not captured.
_COLOR_TOKEN_RE = re.compile(r"--[\w-]+\s*:\s*(#[0-9A-Fa-f]{6})\s*(?:;|$)", re.MULTILINE)


def parse_allowed_colors(art_direction_path: Path) -> set[str]:
    """Extract allowed ``#RRGGBB`` values (upper-case) from the ``:root`` block.

    Returns an empty set if the file is missing or declares no hex colour token.
    """
    if not art_direction_path.exists():
        return set()

    text = _CSS_COMMENT_RE.sub("", art_direction_path.read_text(encoding="utf-8"))
    allowed: set[str] = set()
    pos = 0
    while (opened := _ROOT_OPEN_RE.search(text, pos)) is not None:
        end = text.find("}", opened.end())
        if end == -1:
            break  # unclosed block: no later `}` exists either, so stop instead of rescanning
        body = text[opened.end():end]
        allowed.update(m.group(1).upper() for m in _COLOR_TOKEN_RE.finditer(body))
        pos = end + 1
    return allowed


def _inline_colors(text: str) -> Iterable[str]:
    """Yield ``#RRGGBB`` values (upper-case) set inline in a string.

    Parsed by the renderer's own ``parse_styled_text`` so the check sees exactly
    the colours the builder applies.
    """
    if "{{" not in text:
        return
    for seg in parse_styled_text(text, auto_spacing=False):
        if "color" in seg:
            yield seg["color"].upper()


def _walk_inline_colors(node) -> Iterable[tuple[list[str], str]]:
    """Yield (path, colour) for inline directives found in string values."""
    if isinstance(node, dict):
        for k, v in node.items():
            for sub_path, color in _walk_inline_colors(v):
                yield ([str(k)] + sub_path, color)
    elif isinstance(node, list):
        for i, v in enumerate(node):
            for sub_path, color in _walk_inline_colors(v):
                yield ([f"[{i}]"] + sub_path, color)
    elif isinstance(node, str):
        for color in _inline_colors(node):
            yield ([], color)


def check_inline_color_tokens(
    slides_data: dict,
    json_path: Path,
) -> list[str]:
    """Check inline ``{{#RRGGBB:...}}`` colours against the style's colour tokens.

    Returns list of warning messages. Empty list if no violations, if
    art-direction.html is not found, or if it declares no hex colour token
    (in which case the check is skipped).
    """
    art_direction = find_art_direction(json_path)
    if art_direction is None:
        return []

    allowed = parse_allowed_colors(art_direction)
    if not allowed:
        return []

    violations: dict[str, list[str]] = {}
    for slide_idx, slide in enumerate(slides_data.get("slides", []), start=1):
        slug = slide.get("id", "")
        base = f"page{slide_idx:02d}({slug})" if slug else f"page{slide_idx:02d}"
        for path, color in _walk_inline_colors(slide):
            if color not in allowed:
                location = base + (" " + ".".join(path) if path else "") + ":inline"
                violations.setdefault(color, []).append(location)

    if not violations:
        return []

    display_base = json_path if json_path.is_dir() else json_path.parent
    try:
        display_path = art_direction.relative_to(display_base)
    except ValueError:
        display_path = art_direction.name
    allowed_str = ", ".join(sorted(allowed))
    warnings = [
        f"inline colour token discipline: allowed colours = [{allowed_str}] "
        f"(from {display_path})"
    ]
    for color in sorted(violations):
        locs = violations[color]
        sample = ", ".join(locs[:3])
        more = f" (+{len(locs) - 3} more)" if len(locs) > 3 else ""
        warnings.append(f"  {color} → {len(locs)} occurrence(s): {sample}{more}")
    return warnings
