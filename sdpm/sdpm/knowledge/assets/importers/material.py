# SPDX-License-Identifier: MIT-0
"""Material Symbols (outlined, weight 400) → an ``sdpm-assets/2`` catalog."""

from __future__ import annotations

import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from ..manifest import KEY_RE, dump_manifest
from . import write_catalog, write_file

__all__ = [
    "MATERIAL_REPO_URL", "MATERIAL_SVG_SUBDIR", "MATERIAL_CATEGORIES", "DESCRIPTION", "LICENSE",
    "MaterialPlan", "plan", "install", "_categorize",
]

MATERIAL_REPO_URL = "https://github.com/marella/material-symbols.git"
MATERIAL_SVG_SUBDIR = "svg/400/outlined"
DESCRIPTION = "Material Symbols by Google — general-purpose icons for UI and presentations (Apache 2.0)"
LICENSE = "Apache-2.0"
#: Seconds each git step may take before the install fails (and releases the install lock).
GIT_TIMEOUT = 600

MATERIAL_CATEGORIES: dict[str, list[str]] = {
    "action": [
        "search", "home", "settings", "delete", "done", "info", "check_circle",
        "visibility", "favorite", "bookmark", "lock", "thumb_up", "build",
        "code", "bug_report", "schedule", "trending_up", "analytics",
        "dashboard", "receipt", "assignment", "launch", "open_in_new",
        "power_settings_new", "shopping_cart", "account_balance",
    ],
    "communication": [
        "email", "chat", "phone", "message", "forum", "call",
        "contact_mail", "contact_phone", "notifications",
    ],
    "content": [
        "add", "remove", "create", "save", "send", "link", "flag",
        "filter_list", "sort", "copy", "paste", "undo", "redo",
    ],
    "navigation": [
        "arrow_back", "arrow_forward", "arrow_upward", "arrow_downward",
        "chevron_left", "chevron_right", "expand_more", "expand_less",
        "menu", "close", "refresh", "fullscreen", "more_vert", "more_horiz",
    ],
    "file": [
        "folder", "file", "upload", "download", "cloud", "cloud_upload",
        "cloud_download", "attach_file", "description",
    ],
    "hardware": [
        "computer", "phone_android", "phone_iphone", "tablet", "tv",
        "keyboard", "mouse", "memory", "storage", "dns", "router",
    ],
    "social": [
        "person", "group", "people", "share", "public", "school",
        "work", "business", "engineering",
    ],
    "alert": ["warning", "error", "notification_important"],
    "editor": [
        "format_bold", "format_italic", "format_list_bulleted",
        "format_list_numbered", "title", "table_chart",
    ],
    "maps": ["place", "map", "directions", "local_shipping", "flight", "hotel"],
}

_ICON_TO_CATEGORY = {
    icon: category
    for category, icons in MATERIAL_CATEGORIES.items()
    for icon in icons
}


def _categorize(name: str) -> str:
    """Return the category for a Material Symbol."""
    return _ICON_TO_CATEGORY.get(name, "general")


def _generate_material_tags(name: str, category: str) -> list[str]:
    tags = [category]
    for word in name.replace("_", " ").split():
        if len(word) > 1 and word not in tags:
            tags.append(word)
    return tags


@dataclass
class MaterialPlan:
    """What :func:`install` writes: the manifest and the SVG names whose stem is not a valid key."""

    manifest: dict
    skipped: list[str] = field(default_factory=list)


def plan(svg_names: list[str]) -> MaterialPlan:
    """The catalog for the SVG file names ``svg_names``. No I/O."""
    items: dict[str, dict] = {}
    skipped: list[str] = []
    for filename in svg_names:
        stem = filename.rsplit(".", 1)[0]
        if KEY_RE.fullmatch(stem) is None:
            skipped.append(filename)
            continue
        category = _categorize(stem)
        items[stem] = {
            "file": filename,
            "name": stem.replace("_", " ").title(),
            "tags": _generate_material_tags(stem, category),
            "aspectRatio": 1,
            "attrs": {"material": {"category": category, "type": "outlined"}},
        }
    manifest = dump_manifest(source="material", items=dict(sorted(items.items())), description=DESCRIPTION,
                             license=LICENSE, kind="icon")
    return MaterialPlan(manifest=manifest, skipped=skipped)


def install(destination: Path) -> dict:
    """Clone Material Symbols (sparse) and write the catalog into ``destination`` (manifest last)."""
    print("Downloading Material Symbols (outlined, weight 400)...", file=sys.stderr)
    destination = Path(destination)

    with tempfile.TemporaryDirectory() as tmp:
        repo_dir = Path(tmp) / "material-symbols"
        print("  Cloning (sparse)...", file=sys.stderr)
        subprocess.run(  # nosec B603 # nosemgrep: python.lang.security.audit.dangerous-subprocess-use-audit
            ["git", "clone", "--depth=1", "--filter=blob:none", "--sparse", MATERIAL_REPO_URL, str(repo_dir)],
            check=True,
            capture_output=True,
            timeout=GIT_TIMEOUT,
        )
        subprocess.run(  # nosec B603 # nosemgrep: python.lang.security.audit.dangerous-subprocess-use-audit
            ["git", "sparse-checkout", "set", MATERIAL_SVG_SUBDIR],
            cwd=str(repo_dir),
            check=True,
            capture_output=True,
            timeout=GIT_TIMEOUT,
        )

        svg_dir = repo_dir / MATERIAL_SVG_SUBDIR
        if not svg_dir.exists():
            raise RuntimeError(f"{MATERIAL_SVG_SUBDIR} not found in repo")

        svg_files = sorted(svg_dir.glob("*.svg"))
        result = plan([svg_file.name for svg_file in svg_files])
        for name in result.skipped:
            print(f"WARNING: skipped {name}: not a valid asset key", file=sys.stderr)
        wanted = {item["file"] for item in result.manifest["assets"].values()}
        for svg_file in svg_files:
            if svg_file.name in wanted:
                write_file(destination, svg_file.name, svg_file.read_bytes())
    manifest_path = write_catalog(destination, result.manifest)

    count = len(result.manifest["assets"])
    print(f"  Extracted: {count} SVG icons", file=sys.stderr)
    print(f"  Manifest: {manifest_path} ({count} entries)", file=sys.stderr)
    print("  Done!", file=sys.stderr)
    return {"source": "material", "count": count, "manifest": str(manifest_path)}
