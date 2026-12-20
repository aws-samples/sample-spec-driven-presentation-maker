# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Colour themes as data: the format, the derivation, the checks and the generated files.

A theme is one JSON file of colour values (``builtin/<id>.json``; :mod:`.format`). From the
few roles it states, :mod:`.derive` gives every colour token the Web UI and the MCP Apps
views draw with, :mod:`.checks` says whether the result can be used, and :mod:`.render`
writes the stylesheets and the list the Web UI reads (``make tokens``). This is the one
implementation; a browser reads generated values and computes no colour.

Check one file with ``uv run python -m sdpm.knowledge.themes check <file.json>``.

Adding a bundled theme: put ``<id>.json`` in ``builtin/``, add the id to :data:`BUILTIN`,
run ``make tokens``, and name it in the Web UI's messages (``settings.colorThemes.<id>``).
"""

from __future__ import annotations

from pathlib import Path

from .checks import APART, GRAPHIC, HAIRLINE, TEXT, Report, Row, check
from .derive import BRIGHTNESSES, TOKENS, derive
from .format import FORMAT, Roles, Theme, ThemeRefused, load
from .render import manifest, manifest_entry, themes_css, token_table, tokens_css

#: The product's default theme, and the bundled themes in the order they are offered.
DEFAULT = "ink"
BUILTIN = ("ink", "violet", "mono", "gruvbox")

_BUILTIN_DIR = Path(__file__).resolve().parent / "builtin"

__all__ = [
    "APART", "BRIGHTNESSES", "BUILTIN", "DEFAULT", "FORMAT", "GRAPHIC", "HAIRLINE", "TEXT", "TOKENS",
    "Report", "Roles", "Row", "Theme", "ThemeRefused",
    "builtin", "check", "derive", "load", "manifest", "manifest_entry", "themes_css", "token_table",
    "tokens_css",
]


def builtin() -> list[Theme]:
    """The bundled themes, in :data:`BUILTIN` order."""
    themes = [load(_BUILTIN_DIR / f"{theme_id}.json", kind="builtin") for theme_id in BUILTIN]
    for theme_id, theme in zip(BUILTIN, themes):
        if theme.id != theme_id:
            raise ThemeRefused([f"builtin/{theme_id}.json: its id is {theme.id}"])
    return themes
