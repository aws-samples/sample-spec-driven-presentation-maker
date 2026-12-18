# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Deck specification skeleton and pre-composition validation."""

from __future__ import annotations

import json
import re
from copy import deepcopy
from pathlib import Path
from typing import Any, Literal

from sdpm.engine.schema.lint_outline import lint_outline
from sdpm.engine.schema.slugs import OUTLINE_LINE_RE, OUTLINE_SLUG_RE

DECK_JSON_SKELETON: dict[str, Any] = {
    "template": "",
    "fonts": {"fullwidth": "", "halfwidth": ""},
    "defaultTextColor": "",
    "slideSize": {},
}

# deck.json "outputFormat" values. Absent means "pptx"; the field is written only for
# HTML decks so PPTX deck.json stays unchanged (not part of DECK_JSON_SKELETON).
OUTPUT_FORMATS: tuple[str, ...] = ("pptx", "html")

# deck.json "speakerNotes" values: where the PPTX build puts slide "notes".
# "pptx" (the default when absent) writes them as speaker notes; "markdown" leaves
# them out of the .pptx and writes them to a Markdown file beside it.
# Optional, so not part of DECK_JSON_SKELETON.
SPEAKER_NOTES: tuple[str, ...] = ("pptx", "markdown")

_SUB_ITEM_RE = re.compile(r"^\s{2,}-\s+(body|visual|evidence)\s*:")
_COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")
_REQUIRED_SUB_ITEMS = ("body", "visual", "evidence")


def complete_deck_skeleton(deck: dict) -> dict:
    """Return a copy of deck with every deck.json skeleton field present."""
    completed = deepcopy(deck)
    for key, default in DECK_JSON_SKELETON.items():
        completed.setdefault(key, deepcopy(default))

    fonts = completed.get("fonts")
    if not isinstance(fonts, dict):
        fonts = {}
    else:
        fonts = deepcopy(fonts)
    for key, default in DECK_JSON_SKELETON["fonts"].items():
        fonts.setdefault(key, default)
    completed["fonts"] = fonts
    return completed


def new_deck_json(output_format: str = "pptx") -> dict[str, Any]:
    """deck.json of a new deck: the skeleton, plus ``"outputFormat": "html"`` for HTML decks.

    Raises ValueError for any output_format other than "pptx" or "html".
    """
    if output_format not in OUTPUT_FORMATS:
        raise ValueError(f'output_format must be "pptx" or "html", got {output_format!r}')
    deck = complete_deck_skeleton(DECK_JSON_SKELETON)
    if output_format == "html":
        deck["outputFormat"] = "html"
    return deck


# The places a deck keeps: deck-relative files and folders ("/") that belong to the deck
# and are stored with it. The cloud server stores only these; anything else a run writes
# in the deck workspace is a working file of that run. ``translate/`` holds the translation
# dictionary, which is filled between two run_python calls (``translate_extract()`` and
# ``translate_apply()``), so the cloud server has to keep it too.
KEPT_DECK_PATHS: tuple[str, ...] = (
    "deck.json", "deck.css", "slides/", "specs/", "includes/", "attachments/", "reviews/", "translate/",
)
# Committed import bundles (attachment import): inside a kept place, and read-only.
READ_ONLY_DECK_PATH = "attachments/imports/"
# What importing an sdpm deck into another deck copies (``import_attachment`` with a deck as
# its source): the deck's content, as written. Left behind: ``reviews/`` (comments on the
# source deck) and ``translate/`` (the source's own dictionary, which would stop
# ``translate_extract()`` in the copy). Build outputs are never kept, so never copied.
COPIED_DECK_PATHS: tuple[str, ...] = (
    "deck.json", "deck.css", "slides/", "specs/", "includes/", "attachments/",
)


def is_kept_deck_path(rel: str) -> bool:
    """True when a deck-relative path lies in one of KEPT_DECK_PATHS (prefix match)."""
    rel = (rel or "").replace("\\", "/")
    if rel.startswith("./"):
        rel = rel[2:]
    return rel.startswith(KEPT_DECK_PATHS)


_HTML_BUILD_FILES = frozenset({"deck.json", "specs/outline.md", "specs/art-direction.html", "deck.css"})
_HTML_SLIDE_RE = re.compile(r"^slides/[^/]+\.html$")


def is_html_build_input(rel: str) -> bool:
    """True when a deck-relative path is an input of the HTML build (a rebuild is due).

    deck.json, specs/outline.md, specs/art-direction.html, deck.css and slides/*.html.
    """
    rel = (rel or "").replace("\\", "/")
    if rel.startswith("./"):
        rel = rel[2:]
    return rel in _HTML_BUILD_FILES or bool(_HTML_SLIDE_RE.match(rel))


_PPTX_BUILD_FILES = frozenset({"deck.json", "presentation.json", "specs/outline.md"})


def is_pptx_build_input(rel: str) -> bool:
    """True when a deck-relative path is an input of the PPTX build (a rebuild is due).

    deck.json, presentation.json, specs/outline.md, slides/* and includes/*.
    """
    rel = (rel or "").replace("\\", "/")
    if rel.startswith("./"):
        rel = rel[2:]
    return rel in _PPTX_BUILD_FILES or rel.startswith(("slides/", "includes/"))


def deck_output_format(deck_json: Any) -> Literal["pptx", "html"]:
    """Return the deck's output format: "pptx" when outputFormat is absent or None, or
    when deck.json is not an object.

    Raises ValueError naming the value when outputFormat is anything other than
    "pptx" or "html".
    """
    if not isinstance(deck_json, dict):
        return "pptx"
    value = deck_json.get("outputFormat")
    if value is None:
        return "pptx"
    if value == "pptx":
        return "pptx"
    if value == "html":
        return "html"
    raise ValueError(f'deck.json outputFormat must be "pptx" or "html", got {value!r}')


def deck_speaker_notes(deck_json: Any) -> Literal["pptx", "markdown"]:
    """Return where the deck's speaker notes go: "pptx" when speakerNotes is absent or
    None, or when deck.json is not an object.

    Raises ValueError naming the value when speakerNotes is anything other than
    "pptx" or "markdown".
    """
    if not isinstance(deck_json, dict):
        return "pptx"
    value = deck_json.get("speakerNotes")
    if value is None:
        return "pptx"
    if value == "pptx":
        return "pptx"
    if value == "markdown":
        return "markdown"
    raise ValueError(f'deck.json speakerNotes must be "pptx" or "markdown", got {value!r}')


def read_deck_format(deck_dir: str | Path) -> Literal["pptx", "html"]:
    """Output format of the deck in ``deck_dir``, read from its deck.json.

    "pptx" when deck.json is missing, unreadable, not JSON or not an object (the PPTX
    build then reports the problem). Raises ValueError for an explicit invalid
    outputFormat, which stops every build.
    """
    try:
        deck_json = json.loads((Path(deck_dir) / "deck.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return "pptx"
    return deck_output_format(deck_json)


def _is_non_empty(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _is_positive_number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0


def _outline_slugs(lines: list[str]) -> list[str]:
    slugs: list[str] = []
    for line in lines:
        match = OUTLINE_LINE_RE.match(line.strip())
        if match and OUTLINE_SLUG_RE.fullmatch(match.group(1)):
            slugs.append(match.group(1))
    return slugs


def _outline_structure_warnings(lines: list[str]) -> list[str]:
    warnings: list[str] = []
    current: tuple[int, str] | None = None
    found: set[str] = set()

    def finish_slide() -> None:
        if current is None:
            return
        missing = [key for key in _REQUIRED_SUB_ITEMS if key not in found]
        if missing:
            line_number, slug = current
            warnings.append(
                f"outline.md line {line_number}: slide {slug} missing {', '.join(missing)}"
            )

    for line_number, line in enumerate(lines, 1):
        stripped = line.strip()
        slide_match = OUTLINE_LINE_RE.match(stripped)
        if slide_match:
            finish_slide()
            current = (line_number, slide_match.group(1))
            found = set()
            continue
        if current is not None and stripped.startswith("#"):
            finish_slide()
            current = None
            found = set()
            continue
        sub_item_match = _SUB_ITEM_RE.match(line)
        if current is not None and sub_item_match:
            found.add(sub_item_match.group(1))

    finish_slide()
    return warnings


def validate_specs(
    deck_json: dict,
    outline_text: str,
    assigned_slugs: list[str] | None = None,
) -> dict:
    """Validate deck.json and outline.md before slide composition."""
    errors: list[str] = []
    warnings: list[str] = []

    for key in DECK_JSON_SKELETON:
        if key not in deck_json:
            errors.append(f"deck.json missing key: {key}")
    fonts = deck_json.get("fonts")
    if isinstance(fonts, dict):
        if "halfwidth" not in fonts:
            errors.append("deck.json missing key: fonts.halfwidth")
    else:
        fonts = {}

    if "template" in deck_json and not _is_non_empty(deck_json.get("template")):
        errors.append("deck.json template is empty")

    text_color = deck_json.get("defaultTextColor")
    if "defaultTextColor" in deck_json and (
        not isinstance(text_color, str) or not _COLOR_RE.fullmatch(text_color)
    ):
        errors.append("deck.json defaultTextColor must match #RRGGBB")

    bg = deck_json.get("defaultBackground")
    if "defaultBackground" in deck_json and bg not in ("", None) and (
        not isinstance(bg, str) or not _COLOR_RE.fullmatch(bg)
    ):
        errors.append("deck.json defaultBackground must match #RRGGBB")

    output_format: str | None = None
    if "outputFormat" in deck_json:
        try:
            output_format = deck_output_format(deck_json)
        except ValueError:
            errors.append('deck.json outputFormat must be "pptx" or "html"')

    if "speakerNotes" in deck_json:
        try:
            deck_speaker_notes(deck_json)
        except ValueError:
            errors.append('deck.json speakerNotes must be "pptx" or "markdown"')

    if "narration" in deck_json and not isinstance(deck_json.get("narration"), bool):
        errors.append("deck.json narration must be true or false")

    # The PPTX build falls back to the first slide's title placeholder, which a cover
    # drawn with elements does not keep, so the document title is often left empty.
    if output_format != "html" and not _is_non_empty(deck_json.get("title")):
        warnings.append(
            "deck.json title is empty: set it to the deck title the cover shows "
            "(the PPTX document title)"
        )

    if not _is_non_empty(fonts.get("halfwidth")):
        errors.append("deck.json fonts.halfwidth is empty")
    if not _is_non_empty(fonts.get("fullwidth")):
        warnings.append("deck.json fonts.fullwidth is empty")

    slide_size = deck_json.get("slideSize")
    if not isinstance(slide_size, dict) or not all(
        _is_positive_number(slide_size.get(key)) for key in ("width", "height")
    ):
        errors.append("deck.json slideSize requires positive width and height")
    if not isinstance(slide_size, dict) or not slide_size.get("ptPerPx"):
        warnings.append("deck.json slideSize.ptPerPx is missing")

    lines = outline_text.splitlines()
    slugs = _outline_slugs(lines)
    lint_messages = {
        "slug-pattern": "invalid slug",
        "slug-reserved": "reserved slug (defs and thumbnail name deck files); rename the slide",
        "slug-duplicate": "duplicate slug",
        "no-slides": "no slides",
    }
    for diagnostic in lint_outline(outline_text):
        rule = diagnostic["rule"]
        line_number = diagnostic["line"]
        errors.append(f"outline.md line {line_number}: {lint_messages.get(rule, rule)}")

    outline_slug_set = set(slugs)
    for slug in assigned_slugs or []:
        if slug not in outline_slug_set:
            errors.append(f"outline.md assigned slug not found: {slug}")

    warnings.extend(_outline_structure_warnings(lines))
    if "[TBD]" in outline_text:
        warnings.append("outline.md contains [TBD]")

    result: dict[str, Any] = {
        "ok": not errors,
        "errors": errors,
        "warnings": warnings,
        "slugs": slugs,
    }
    # PPTX results keep exactly {ok, errors, warnings, slugs}; consumers read absence as pptx.
    if output_format == "html":
        result["outputFormat"] = "html"
    return result
