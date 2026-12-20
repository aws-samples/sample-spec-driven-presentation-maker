# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""What a client is shown of the organisation pack: the pack, its defaults and its themes.

:func:`org_view` is the same on every surface: it is the answer of ``GET /org-pack``
(Cloud) and of the Local Web UI's ``org_view``.
:func:`local_view` adds where this machine's pack is read from. Both are pure.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Optional

from sdpm.knowledge import themes

from .pack import OrgLayer

if TYPE_CHECKING:
    from .local import LocalPack


def org_view(layer: Optional[OrgLayer]) -> dict[str, Any]:
    """``{"pack", "defaults", "themes"}`` of ``layer``; ``pack`` None, no defaults and no themes without one.

    A layer without a name (its ``pack.yaml`` could not be read) counts as none. Each
    theme is its :func:`themes.manifest_entry` with ``tokens``, its :func:`themes.token_table`.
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
            "hidden": sorted(policy.hidden.get("themes", ())),
            "items": [themes.manifest_entry(theme) | {"tokens": themes.token_table(theme)}
                      for theme in layer.themes.values()],
        },
    }


def local_view(state: "LocalPack") -> dict[str, Any]:
    """``{"mode", "location", "installedAt", "problems", "notices"}`` of this machine's pack."""
    return {
        "mode": state.mode,
        "location": str(state.location),
        "installedAt": (state.installed or {}).get("installedAt"),
        "problems": list(state.problems),
        "notices": list(state.notices),
    }
