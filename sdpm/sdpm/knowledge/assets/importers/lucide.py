# SPDX-License-Identifier: MIT-0
"""Lucide → an ``sdpm-assets/2`` catalog.

The icons come from the Lucide repository (:data:`LUCIDE_REPO_URL`) at the tag :data:`LUCIDE_TAG`,
checked against :data:`LUCIDE_COMMIT`. The SVGs are copied byte for byte. Each icon's key is its
file name; its aliases are ``[key, <the earlier names Lucide records>]`` when it has earlier
names (``aliases[].name`` in ``icons/<key>.json``), so the label stays the key; its tags are the
``title`` of each of its Lucide categories (``categories/<id>.json``, ``$extends:<icon>``
expanded). Lucide's keywords (``tags`` in ``icons/<key>.json``) are not used.

Licence: ISC for the set (the manifest's ``license``; the repository's ``LICENSE`` is written
as ``LICENSE.txt``). The icons the licence file lists as derived from Feather, by key or by an
earlier name, carry ``license: MIT`` and the MIT copyright line.

To move to another Lucide release, change :data:`LUCIDE_TAG`, :data:`LUCIDE_COMMIT` and
:data:`IMPORTER_VERSION` together: another importer version re-installs existing catalogs.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from ..manifest import KEY_RE, dump_manifest, parse_manifest
from . import write_catalog, write_file

__all__ = [
    "LUCIDE_REPO_URL", "LUCIDE_TAG", "LUCIDE_COMMIT", "SPARSE_DIRS", "IMPORTER_VERSION", "DESCRIPTION", "LICENSE",
    "LucidePlan", "parse_license", "plan", "install",
]

LUCIDE_REPO_URL = "https://github.com/lucide-icons/lucide.git"
LUCIDE_TAG = "1.94.0"
LUCIDE_COMMIT = "4efd7845f98665cbc764c055fa90f3ac526ffc90"  # pragma: allowlist secret
#: Checked out in cone mode; the files at the repository root (LICENSE) always come with it.
SPARSE_DIRS = ("icons", "categories")
#: The version of these rules, written to ``attrs.sdpm.importer``; a catalog with another one is re-installed.
IMPORTER_VERSION = 1
DESCRIPTION = "Lucide — line icons for UI and presentations (ISC; the icons derived from Feather: MIT)"
LICENSE = "ISC"
#: Seconds each git step may take before the install fails (and releases the install lock).
GIT_TIMEOUT = 600

#: The largest SVG taken (bytes).
MAX_SVG_BYTES = 1024 * 1024
_MAX_CATEGORY = 100
_MAX_ALIAS, _MAX_ALIASES = 200, 50
_MAX_EXTENDS = 10
_EXTENDS = "$extends:"
_FEATHER_HEAD = "derived from the Feather project"
_MIT_HEAD = "The MIT License"
_CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f]")
#: What the HTML engine would inline as active or external content.
_ACTIVE = re.compile(r"<script|<foreignObject|\son[a-z]+\s*=|href\s*=\s*[\"']\s*https?:", re.IGNORECASE)
_VIEWBOX = re.compile(r"<svg\b[^>]*?\bviewBox\s*=\s*[\"']([^\"']*)[\"']", re.IGNORECASE)
_HOLDER = re.compile(r"^Copyright\s*(?:\(c\)|©)?\s*(?:\d{4}(?:\s*-\s*(?:\d{4}|present))?)?[\s,]*", re.IGNORECASE)


@dataclass
class LucidePlan:
    """What :func:`install` writes: the manifest and the SVG file names, with what was left out."""

    manifest: dict
    files: list[str] = field(default_factory=list)
    skipped: list[tuple[str, str]] = field(default_factory=list)   # (name, reason)
    unknown_categories: int = 0
    dropped: int = 0     # values of an icon's JSON that were not used (wrong type, too long)


def parse_license(text: str) -> tuple[str, str, list[str]]:
    """``(ISC copyright line, MIT copyright line, names derived from Feather)`` of Lucide's LICENSE. No I/O.

    The ISC line is the first line that starts with ``Copyright``. The names are the lines after
    the one that says the icons are derived from Feather: blank lines skipped, then up to the
    next blank line (or the MIT heading), split at ``,``. The MIT line is the first ``Copyright`` line after the one
    naming the MIT License. ValueError when any of the three is missing.
    """
    lines = [line.strip() for line in text.splitlines()]
    isc = next((line for line in lines if line.startswith("Copyright")), None)
    if isc is None:
        raise ValueError("no Copyright line")
    head = next((i for i, line in enumerate(lines) if _FEATHER_HEAD in line), None)
    if head is None:
        raise ValueError(f"no line saying the icons are {_FEATHER_HEAD}")
    block: list[str] = []
    for line in lines[head + 1:]:
        if not line:
            if block:
                break
            continue
        if _MIT_HEAD in line:
            break
        block.append(line)
    names = [name.strip() for name in " ".join(block).split(",") if name.strip()]
    if not names:
        raise ValueError("the list of icons derived from Feather is empty")
    mit_head = next((i for i, line in enumerate(lines) if _MIT_HEAD in line), None)
    mit = None
    if mit_head is not None:
        mit = next((line for line in lines[mit_head + 1:] if line.startswith("Copyright")), None)
    if mit is None:
        raise ValueError(f"no Copyright line after '{_MIT_HEAD}'")
    return isc, mit, names


def _holder(line: str) -> str:
    """The copyright holder of a ``Copyright (c) <year>[-<year>|-present] <holder>`` line."""
    return _HOLDER.sub("", line).strip()


def _svg_reason(data: Optional[bytes]) -> Optional[str]:
    """Why the SVG is not taken, or None."""
    if data is None:
        return "no SVG"
    if len(data) > MAX_SVG_BYTES:
        return f"SVG larger than {MAX_SVG_BYTES // 1024} KB"
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return "SVG is not UTF-8"
    if "<svg" not in text:
        return "not an SVG"
    if _ACTIVE.search(text):
        return "SVG has active or external content"
    return None


def _aspect_ratio(data: bytes) -> Optional[float]:
    match = _VIEWBOX.search(data.decode("utf-8"))
    if match is None:
        return None
    parts = match.group(1).replace(",", " ").split()
    try:
        width, height = float(parts[2]), float(parts[3])
    except (IndexError, ValueError):
        return None
    if width <= 0 or height <= 0:
        return None
    ratio = round(width / height, 4)
    return int(ratio) if ratio == int(ratio) else ratio


def _old_names(meta: dict) -> tuple[list[str], int]:
    """The earlier names of ``meta["aliases"]`` (strings or objects with a ``name``) and the values dropped."""
    raw = meta.get("aliases")
    if raw is None:
        return [], 0
    if not isinstance(raw, list):
        return [], 1
    names, dropped = [], 0
    for value in raw:
        name = value.get("name") if isinstance(value, dict) else value
        if isinstance(name, str):
            names.append(name)
        else:
            dropped += 1
    return names, dropped


def _categories(meta: dict) -> tuple[list[str], int]:
    """The category values of ``meta`` that are strings, and the count of the others."""
    raw = meta.get("categories")
    if raw is None:
        return [], 0
    if not isinstance(raw, list):
        return [], 1
    values = [value for value in raw if isinstance(value, str)]
    return values, len(raw) - len(values)


def _category_ids(name: str, icons: dict[str, Any], depth: int = 0, seen: Optional[set] = None) -> list[str]:
    """The category ids of icon ``name``, ``$extends:<icon>`` expanded (depth 10, cycles cut)."""
    seen = set() if seen is None else seen
    if name in seen:
        return []
    seen.add(name)
    meta = icons.get(name)
    if not isinstance(meta, dict):
        return []
    out: list[str] = []
    for value in _categories(meta)[0]:
        if value.startswith(_EXTENDS):
            if depth < _MAX_EXTENDS:
                out.extend(_category_ids(value[len(_EXTENDS):], icons, depth + 1, seen))
        else:
            out.append(value)
    return list(dict.fromkeys(out))


def _titles(categories: dict[str, Any]) -> dict[str, str]:
    """Category id -> its ``title`` (stripped, 1-100 characters); other categories are left out."""
    titles = {}
    for cid, data in categories.items():
        title = data.get("title") if isinstance(data, dict) else None
        if isinstance(title, str) and 1 <= len(title.strip()) <= _MAX_CATEGORY:
            titles[cid] = title.strip()
    return titles


def _aliases(key: str, old: list[str]) -> tuple[list[str], int]:
    """``[key, *old]`` with ``old`` trimmed, empty ones and ones equal to the key or an earlier one
    (``casefold``) dropped, and the limits applied; ``[]`` when no earlier name is left."""
    seen = {key.casefold()}
    kept: list[str] = []
    dropped = 0
    for raw in old:
        name = raw.strip()
        if not name or name.casefold() in seen:
            continue
        if len(name) > _MAX_ALIAS or _CONTROL.search(name) or len(kept) >= _MAX_ALIASES - 1:
            dropped += 1
            continue
        seen.add(name.casefold())
        kept.append(name)
    return ([key, *kept] if kept else []), dropped


def plan(icons: dict[str, Any], categories: dict[str, Any], svgs: dict[str, bytes],
         license_text: str, record: dict) -> LucidePlan:
    """The catalog for Lucide's data. No I/O.

    ``icons`` is ``<name> -> icons/<name>.json`` decoded (anything else for one that could not be
    read), ``categories`` is ``<id> -> categories/<id>.json`` decoded, ``svgs`` is
    ``<name> -> icons/<name>.svg``, ``record`` is written to ``attrs.lucide`` with the counts.
    ValueError (``LICENSE: …`` or ``manifest: …``) when the licence cannot be read or matched to
    the icons, or the manifest would have no items or problems.
    """
    try:
        _isc, mit, feather = parse_license(license_text)
    except ValueError as error:
        raise ValueError(f"LICENSE: {error}") from error
    titles = _titles(categories)
    result = LucidePlan(manifest={})
    olds: dict[str, list[str]] = {}
    items: dict[str, dict] = {}
    for name in sorted(icons):
        meta = icons[name]
        if not isinstance(meta, dict):
            result.skipped.append((name, "icon JSON is not an object"))
            continue
        if KEY_RE.fullmatch(name) is None:
            result.skipped.append((name, "not a valid asset key"))
            continue
        reason = _svg_reason(svgs.get(name))
        if reason is not None:
            result.skipped.append((name, reason))
            continue
        old, dropped = _old_names(meta)
        result.dropped += dropped + _categories(meta)[1]
        olds[name] = [value.strip() for value in old if value.strip()]
        item: dict = {"file": f"{name}.svg"}
        aliases, dropped = _aliases(name, old)
        result.dropped += dropped
        if aliases:
            item["aliases"] = aliases
        ids = _category_ids(name, icons)
        if any(cid not in titles for cid in ids):
            result.unknown_categories += 1
        tags = list(dict.fromkeys(titles[cid] for cid in ids if cid in titles))
        if tags:
            item["tags"] = tags
        ratio = _aspect_ratio(svgs[name])
        if ratio is not None:
            item["aspectRatio"] = ratio
        items[name] = item
        result.files.append(item["file"])

    holder = _holder(mit)
    for listed in feather:
        owners = {key for key, names in olds.items() if listed == key or listed in names}
        if len(owners) != 1:
            found = "no icon" if not owners else f"{len(owners)} icons ({', '.join(sorted(owners))})"
            raise ValueError(f"LICENSE: '{listed}' in the list of icons derived from Feather matches {found}")
        item = items[owners.pop()]
        item.update({"license": "MIT", "creditText": mit, "copyrightHolder": holder})

    attrs_record = dict(record)
    attrs_record.update({"icons": len(items), "skipped": len(result.skipped),
                         "unknownCategories": result.unknown_categories})
    manifest = dump_manifest(source="lucide", items=items, description=DESCRIPTION, license=LICENSE, kind="icon",
                             attrs={"sdpm": {"importer": IMPORTER_VERSION}, "lucide": attrs_record})
    parsed = parse_manifest(manifest, default_source="lucide")
    if parsed is None or not parsed.items:
        raise ValueError("manifest: no icons")
    if parsed.problems:
        raise ValueError(f"manifest: {'; '.join(parsed.problems[:5])}")
    result.manifest = manifest
    return result


def _run_git(args: list[str], cwd: Optional[Path] = None) -> str:
    """Run git (``args`` starts with ``git``) and return its stdout. Tests replace it."""
    return subprocess.run(  # nosec B603 # nosemgrep: python.lang.security.audit.dangerous-subprocess-use-audit
        args, cwd=str(cwd) if cwd is not None else None, check=True, timeout=GIT_TIMEOUT,
        capture_output=True, text=True,
    ).stdout


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _read_json(path: Path) -> Any:
    """The decoded JSON at ``path``, or None when it cannot be read."""
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def install(destination: Path) -> dict:
    """Clone Lucide at :data:`LUCIDE_TAG` (sparse) and write the catalog into ``destination`` (manifest last)."""
    print(f"Downloading Lucide {LUCIDE_TAG}...", file=sys.stderr)
    destination = Path(destination)

    with tempfile.TemporaryDirectory() as tmp:
        repo_dir = Path(tmp) / "lucide"
        print("  Cloning (sparse)...", file=sys.stderr)
        # --config (not -c) so that the checkout of the sparse directories also keeps LF.
        _run_git(["git", "clone", "--config", "core.autocrlf=false", "--depth=1", "--filter=blob:none", "--sparse",
                  "--branch", LUCIDE_TAG, LUCIDE_REPO_URL, str(repo_dir)])
        _run_git(["git", "-C", str(repo_dir), "sparse-checkout", "set", *SPARSE_DIRS])
        commit = _run_git(["git", "-C", str(repo_dir), "rev-parse", "HEAD"]).strip()
        if commit != LUCIDE_COMMIT:
            raise RuntimeError(f"lucide: tag {LUCIDE_TAG} is at {commit}, expected {LUCIDE_COMMIT}")

        icons_dir = repo_dir / "icons"
        icons = {path.stem: _read_json(path) for path in sorted(icons_dir.glob("*.json"))}
        categories = {path.stem: _read_json(path) for path in sorted((repo_dir / "categories").glob("*.json"))}
        svgs: dict[str, bytes] = {}
        for name in icons:
            path = icons_dir / f"{name}.svg"
            if path.is_file() and path.stat().st_size <= MAX_SVG_BYTES:
                svgs[name] = path.read_bytes()
        try:
            license_bytes = (repo_dir / "LICENSE").read_bytes()
            license_text = license_bytes.decode("utf-8")
        except (OSError, UnicodeDecodeError) as error:
            raise RuntimeError(f"lucide LICENSE: {error}") from error
        record = {"repo": LUCIDE_REPO_URL, "tag": LUCIDE_TAG, "commit": commit, "fetchedAt": _now()}
        try:
            result = plan(icons, categories, svgs, license_text, record)
        except ValueError as error:
            raise RuntimeError(f"lucide {error}") from error

        for name, reason in result.skipped:
            print(f"WARNING: skipped {name}: {reason}", file=sys.stderr)
        if result.skipped:
            print(f"  {len(result.skipped)} icons skipped", file=sys.stderr)
        if result.unknown_categories:
            print(f"  {result.unknown_categories} icons with a category without a title", file=sys.stderr)
        if result.dropped:
            print(f"  {result.dropped} values of the icons' JSON not used", file=sys.stderr)
        for filename in result.files:
            write_file(destination, filename, svgs[filename[:-len(".svg")]])
        write_file(destination, "LICENSE.txt", license_bytes)
    manifest_path = write_catalog(destination, result.manifest)

    count = len(result.manifest["assets"])
    print(f"  Extracted: {count} SVG icons", file=sys.stderr)
    print(f"  Manifest: {manifest_path} ({count} entries)", file=sys.stderr)
    print("  Done!", file=sys.stderr)
    return {"source": "lucide", "count": count, "skipped": len(result.skipped), "manifest": str(manifest_path)}
