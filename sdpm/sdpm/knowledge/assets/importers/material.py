# SPDX-License-Identifier: MIT-0
"""Material Symbols (outlined, weight 400) → an ``sdpm-assets/2`` catalog.

The SVGs come from :data:`MATERIAL_REPO_URL`; each icon's tags are its categories in Google Fonts'
icon metadata (:data:`METADATA_URL`, Google's spelling), looked up by the key without a trailing
``-fill``. The label is the key (no aliases). The manifest's top-level ``attrs`` records the
importer version (``attrs.sdpm.importer``) and what was imported (``attrs.material``: the SVG
commit and the metadata fetch, or its error when the categories were unavailable).
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional
from urllib.request import urlopen

from ..manifest import KEY_RE, dump_manifest
from . import write_catalog, write_file

__all__ = [
    "MATERIAL_REPO_URL", "MATERIAL_SVG_SUBDIR", "METADATA_URL", "IMPORTER_VERSION", "DESCRIPTION", "LICENSE",
    "MaterialPlan", "parse_metadata", "plan", "install",
]

MATERIAL_REPO_URL = "https://github.com/marella/material-symbols.git"
MATERIAL_SVG_SUBDIR = "svg/400/outlined"
DESCRIPTION = "Material Symbols by Google — general-purpose icons for UI and presentations (Apache 2.0)"
LICENSE = "Apache-2.0"
#: The version of these rules, written to ``attrs.sdpm.importer``; a catalog with another one is re-installed.
IMPORTER_VERSION = 2
#: Seconds each git step may take before the install fails (and releases the install lock).
GIT_TIMEOUT = 600

#: The Google Fonts metadata that lists each Material Symbol's categories.
METADATA_URL = "https://fonts.google.com/metadata/icons?key=material_symbols&incomplete=true"
#: Seconds the metadata request may stay silent before it fails.
METADATA_TIMEOUT = 60
#: The largest metadata body read (bytes); a larger one is refused.
MAX_METADATA_BYTES = 50 * 1024 * 1024
#: The family the SVGs belong to; metadata entries that do not support it are not used.
_FAMILY = "Material Symbols Outlined"
_XSSI_PREFIX = ")]}'"
_MAX_CATEGORY = 100


def _fetch_metadata() -> bytes:
    """The body at :data:`METADATA_URL`; ValueError when it is larger than :data:`MAX_METADATA_BYTES`."""
    with urlopen(METADATA_URL, timeout=METADATA_TIMEOUT) as response:  # nosec B310 - fixed https URL
        body = response.read(MAX_METADATA_BYTES + 1)
    if len(body) > MAX_METADATA_BYTES:
        raise ValueError(f"metadata is larger than {MAX_METADATA_BYTES // (1024 * 1024)} MB")
    return body


def _str_list(value) -> bool:
    return isinstance(value, list) and all(isinstance(item, str) for item in value)


def parse_metadata(body: bytes) -> tuple[dict[str, list[str]], int, Optional[int]]:
    """Google Fonts' icon metadata as (name -> categories, skipped count, maxVersion). No I/O.

    Only entries of the Material Symbols Outlined family are used, the first of a name wins.
    Entries of the wrong shape are skipped and counted; so is each category value that is not
    1-100 characters after stripping (the entry is kept). ``maxVersion`` is the largest integer
    ``version`` of the used entries, None when none has one. ValueError when the body is not
    JSON (after a first ``)]}'`` line) or has no ``icons`` list.
    """
    text = body.decode("utf-8")
    first, _, rest = text.partition("\n")
    if first.strip() == _XSSI_PREFIX:
        text = rest
    data = json.loads(text)
    if not isinstance(data, dict) or not isinstance(data.get("icons"), list):
        raise ValueError("metadata has no icons list")
    table: dict[str, list[str]] = {}
    skipped = 0
    max_version: Optional[int] = None
    for entry in data["icons"]:
        if (not isinstance(entry, dict) or not isinstance(entry.get("name"), str)
                or not _str_list(entry.get("categories")) or not _str_list(entry.get("unsupported_families"))):
            skipped += 1
            continue
        if _FAMILY in entry["unsupported_families"] or entry["name"] in table:
            continue
        categories = []
        for value in entry["categories"]:
            value = value.strip()
            if 1 <= len(value) <= _MAX_CATEGORY:
                categories.append(value)
            else:
                skipped += 1
        table[entry["name"]] = categories
        version = entry.get("version")
        if isinstance(version, int) and not isinstance(version, bool):
            max_version = version if max_version is None else max(max_version, version)
    return table, skipped, max_version


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _load_categories() -> tuple[Optional[dict[str, list[str]]], dict]:
    """The name -> categories table (None when unavailable) and the record of the fetch.

    A failure is not fatal: it is printed and recorded (``error``), and the catalog is
    imported without categories.
    """
    url = METADATA_URL
    fetched_at = _now()
    try:
        body = _fetch_metadata()
        table, skipped, max_version = parse_metadata(body)
    except Exception as error:  # noqa: BLE001 - any failure imports without categories
        reason = f"{type(error).__name__}: {error}"
        print(f"WARNING: Material Symbols categories unavailable ({reason}); importing without categories",
              file=sys.stderr)
        return None, {"url": url, "fetchedAt": fetched_at, "error": reason}
    record: dict = {"url": url, "fetchedAt": fetched_at,
                    "sha256": hashlib.sha256(body).hexdigest(), "icons": len(table)}
    if max_version is not None:
        record["maxVersion"] = max_version
    record["skipped"] = skipped
    return table, record


@dataclass
class MaterialPlan:
    """What :func:`install` writes: the manifest, the SVG names whose stem is not a valid key, and
    the keys without a category (only when a categories table was given)."""

    manifest: dict
    skipped: list[str] = field(default_factory=list)
    uncategorized: list[str] = field(default_factory=list)


def plan(svg_names: list[str], categories: Optional[dict[str, list[str]]], record: dict) -> MaterialPlan:
    """The catalog for the SVG file names ``svg_names``. No I/O.

    ``categories`` is :func:`parse_metadata`'s table (None when unavailable); ``record`` is the
    import record written to ``attrs.material``.
    """
    items: dict[str, dict] = {}
    skipped: list[str] = []
    uncategorized: list[str] = []
    for filename in svg_names:
        stem = filename.rsplit(".", 1)[0]
        if KEY_RE.fullmatch(stem) is None:
            skipped.append(filename)
            continue
        item: dict = {"file": filename}
        if categories is not None:
            name = stem[:-len("-fill")] if stem.endswith("-fill") else stem
            tags = categories.get(name)
            if tags:
                item["tags"] = list(tags)
            else:
                uncategorized.append(stem)
        item["aspectRatio"] = 1
        item["attrs"] = {"material": {"type": "outlined"}}
        items[stem] = item
    manifest = dump_manifest(source="material", items=dict(sorted(items.items())), description=DESCRIPTION,
                             license=LICENSE, kind="icon",
                             attrs={"sdpm": {"importer": IMPORTER_VERSION}, "material": record})
    return MaterialPlan(manifest=manifest, skipped=skipped, uncategorized=sorted(uncategorized))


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

        commit = subprocess.run(  # nosec B603 # nosemgrep: python.lang.security.audit.dangerous-subprocess-use-audit
            ["git", "rev-parse", "HEAD"],
            cwd=str(repo_dir),
            check=True,
            capture_output=True,
            text=True,
            timeout=GIT_TIMEOUT,
        ).stdout.strip()

        svg_dir = repo_dir / MATERIAL_SVG_SUBDIR
        if not svg_dir.exists():
            raise RuntimeError(f"{MATERIAL_SVG_SUBDIR} not found in repo")

        print("  Fetching categories...", file=sys.stderr)
        categories, fetch_record = _load_categories()
        record = {"svg": {"repo": MATERIAL_REPO_URL, "commit": commit}, "categories": fetch_record}
        svg_files = sorted(svg_dir.glob("*.svg"))
        result = plan([svg_file.name for svg_file in svg_files], categories, record)
        for name in result.skipped:
            print(f"WARNING: skipped {name}: not a valid asset key", file=sys.stderr)
        if result.uncategorized:
            first = ", ".join(result.uncategorized[:5])
            print(f"  {len(result.uncategorized)} icons without a category (first: {first})", file=sys.stderr)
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
