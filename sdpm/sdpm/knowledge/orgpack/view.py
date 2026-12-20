# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""What the Web UI is told about the organisation pack: its name, its defaults and its themes.

:func:`pack_view` is the answer of ``GET /org-pack`` (Cloud) and the common part of
``GET /api/org-pack`` (Local, which adds where the pack was read from).
"""

from __future__ import annotations

from typing import Any, Optional

from sdpm.knowledge.themes import render

from .pack import OrgLayer


def pack_view(layer: Optional[OrgLayer]) -> dict[str, Any]:
    """``{pack, defaults, themes}`` of ``layer``.

    ``pack`` is ``{name, version, description}``, or None without a layer (or one whose
    ``pack.yaml`` could not be read). ``defaults`` names the policy's default style,
    template and theme (each None when unset). ``themes`` holds the theme ids the policy
    hides and every organisation theme with its swatches and token table.
    """
    if layer is None or not layer.name:
        return {"pack": None, "defaults": {"style": None, "template": None, "theme": None},
                "themes": {"hidden": [], "items": []}}
    policy = layer.policy
    return {
        "pack": {"name": layer.name, "version": layer.version, "description": layer.description},
        "defaults": {"style": policy.default_style, "template": policy.default_template,
                     "theme": policy.default_theme},
        "themes": {
            "hidden": sorted(policy.hidden.get("themes", frozenset())),
            "items": [{**render.manifest_entry(theme), "tokens": render.token_table(theme)}
                      for theme in layer.themes.values()],
        },
    }
