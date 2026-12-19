# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

"""Multi-source asset search and resolution.

Supports multiple asset sources (aws, material, etc.) under assets/{source}/.
Each source has its own manifest.json with a unified schema.

Backward compatible: `icons:{name}` searches all sources (fallback).
New format: `assets:{source}/{name}` searches a specific source.

Load order (the first match wins):
  1. extra_sources from config.json (kind ``external``): explicit override
  2. Built-in ASSETS_DIR/{source}/manifest.json (kind ``builtin``)
  3. Legacy ASSETS_DIR.parent/icons/manifest.json (kind ``builtin``)
  4. User-local get_user_config_dir()/assets/{source}/manifest.json: kind ``user`` when
     the Web UI manages the source (``managedBy: "sdpm"``), else ``external``

A name without a source (``icons:x``, ``assets:x``, bare ``x``) never resolves a ``user``
entry: the user's own assets are referenced as ``assets:<source>/<name>``.
Disabled sources (state.json ``disabled_asset_sources``) only leave search and listing.
"""

import json
import math
import sys
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
from typing import Iterable, Optional

from sdpm.config import ASSETS_DIR, get_disabled_asset_sources, get_extra_sources, get_user_config_dir
from sdpm.utils.svg import _recolor_svg  # noqa: F401 - re-exported for builder
from .download import install_assets  # noqa: F401 - public asset installation API
from .manifest import (
    build_entries,
    parse_manifest,
    problem_summary,
    recolor_protected,  # noqa: F401 - public: the recolorProtected rule
    strip_ext,
    unreadable_reason,
)

#: Entry kinds (``_kind``).
KIND_BUILTIN, KIND_USER, KIND_EXTERNAL = "builtin", "user", "external"
#: The marker the Web UI writes into the manifests of the sources it manages.
MANAGED_BY = "sdpm"


#: In-module name of :func:`strip_ext`.
_strip_ext = strip_ext


# Legacy aliases for backward compatibility
ICON_DIR = ASSETS_DIR
ICON_LOCAL_DIR = ASSETS_DIR

# Cached merged manifest: list of dicts with "source" injected
_manifest_cache: Optional[list[dict]] = None


class _Scope:
    """The asset directories of one build (``assets_dir_scope``) and its merged manifests."""

    def __init__(self, directory: Path, user_dir: Optional[Path] = None):
        self.dir = directory
        self.user_dir = user_dir
        self.manifests: Optional[list[dict]] = None


_scope: ContextVar[Optional[_Scope]] = ContextVar("sdpm_assets_scope", default=None)


@contextmanager
def assets_dir_scope(directory: Path, user_dir: Optional[Path] = None):
    """Resolve built-in assets from ``directory`` and the user's from ``user_dir`` while the block runs.

    Inside the scope only ``directory`` (built-in) and ``user_dir/*/manifest.json``
    (kind ``user``, recolor protected) are read: never config.json's extra_sources nor
    the process's user config directory. The scope belongs to the current context: one
    MCP request, and a thread started with a copy of it. So builds that overlap in one
    process (the remote server downloads each call's assets into that call's own
    directory) each resolve against their own copy.
    """
    token = _scope.set(_Scope(Path(directory), Path(user_dir) if user_dir is not None else None))
    try:
        yield
    finally:
        _scope.reset(token)


def _assets_dir() -> Path:
    scope = _scope.get()
    return scope.dir if scope is not None else ASSETS_DIR


def invalidate_manifest_cache() -> None:
    """Clear cached manifests and config so next access reloads from disk.

    Call when user-local assets or config.json may have changed
    (e.g., at the start of each MCP tool invocation in long-lived processes).
    Also clears the config cache since `_load_manifests()` relies on
    `get_extra_sources()` which reads from the config.
    """
    global _manifest_cache
    _manifest_cache = None
    scope = _scope.get()
    if scope is not None:
        scope.manifests = None
    from sdpm.config import invalidate_cache as _invalidate_config_cache
    _invalidate_config_cache()


def _read_manifest(manifest_path: Path):
    """The parsed manifest, or None (with a one-line stderr warning) when it cannot be read."""
    try:
        with open(manifest_path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError, UnicodeDecodeError) as error:
        print(f"WARNING: skipping asset manifest {manifest_path}: {type(error).__name__}", file=sys.stderr)
        return None


def _user_local_dir_kind(directory: Path) -> Optional[str]:
    """``user`` for a source the Web UI manages, ``external`` for a hand-placed one, None if unreadable."""
    manifest_path = directory / "manifest.json"
    try:
        with open(manifest_path, encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        return KIND_EXTERNAL
    except (OSError, json.JSONDecodeError, UnicodeDecodeError) as error:
        print(f"WARNING: skipping asset manifest {manifest_path}: {type(error).__name__}", file=sys.stderr)
        return None
    return _manifest_kind(data)


def _manifest_kind(data) -> str:
    return KIND_USER if isinstance(data, dict) and data.get("managedBy") == MANAGED_BY else KIND_EXTERNAL


def _load_manifest_file(
    manifest_path: Path,
    source_override: Optional[str],
    all_assets: list[dict],
    files_dir: Optional[Path] = None,
    recolor_override=None,
    kind: Optional[str] = KIND_EXTERNAL,
    force_protected: bool = False,
) -> None:
    """Load a single manifest.json (v1 or v2) and append its entries to all_assets.

    A manifest that is missing or cannot be read is skipped with a stderr warning; items
    and values that break the format's rules are skipped with one warning per manifest.

    Args:
        manifest_path: Path to manifest.json.
        source_override: If set, use this as source name instead of manifest's own.
        all_assets: List to append loaded assets to (mutated in place).
        files_dir: Directory containing the actual files. Defaults to manifest's parent.
        recolor_override: An extra source's ``recolorProtected``; replaces the manifest's setting.
        kind: The entries' ``_kind``; None derives it from the manifest's ``managedBy``.
        force_protected: Protect every entry from recoloring (user assets in a build scope).
    """
    data = _read_manifest(manifest_path)
    if data is None:
        return
    parsed = parse_manifest(data, default_source=manifest_path.parent.name)
    if parsed is None:
        reason = unreadable_reason(data)
        if reason is not None:
            print(f"WARNING: asset manifest {manifest_path}: {reason}", file=sys.stderr)
        return
    summary = problem_summary(str(manifest_path), parsed)
    if summary is not None:
        print(f"WARNING: {summary}", file=sys.stderr)
    entry_kind = kind if kind is not None else _manifest_kind(data)
    all_assets.extend(build_entries(
        parsed, files_dir=files_dir or manifest_path.parent, source_kind=entry_kind,
        source_name=source_override, recolor_override=recolor_override, force_protected=force_protected,
    ))


def _load_manifests() -> list[dict]:
    """Load and merge all manifest.json files from all asset sources.

    Load order (earlier entries win on name collision via first-match semantics
    in `_find_entry` / `_find_entry_any`):
      1. extra_sources from config.json — explicit user override (``external``)
      2. Built-in: ASSETS_DIR/{source}/manifest.json (``builtin``)
      3. Legacy: ASSETS_DIR.parent/icons/manifest.json, auto-detected (``builtin``)
      4. User-local: get_user_config_dir()/assets/*/manifest.json, auto-discovered
         (``user`` when ``managedBy == "sdpm"``, else ``external``)

    Inside ``assets_dir_scope`` only the scope's directory (2, 3) and its ``user_dir``
    (4, all ``user``) are read.

    Returns:
        Merged list of asset entries with '_source', '_dir' and '_kind' fields injected.
    """
    global _manifest_cache
    scope = _scope.get()
    cached = scope.manifests if scope is not None else _manifest_cache
    if cached is not None:
        return cached

    assets_dir = _assets_dir()
    all_assets: list[dict] = []

    # 1. Extra sources from config.json (explicit override — highest priority).
    #    Call get_extra_sources() directly so runtime config changes are picked
    #    up after invalidate_manifest_cache().
    if scope is None:
        for entry in get_extra_sources():
            manifest_path = Path(entry["manifest"]).expanduser()
            source_name = entry.get("source")
            files_dir = Path(entry["files_dir"]).expanduser() if "files_dir" in entry else None
            _load_manifest_file(
                manifest_path, source_override=source_name, all_assets=all_assets,
                files_dir=files_dir, recolor_override=entry.get("recolorProtected"),
            )

    # 2. Built-in: assets/{source}/manifest.json
    #    Inside a scope the source is the directory name (the S3 prefix the build copied it from).
    if assets_dir.exists():
        for manifest_path in sorted(assets_dir.glob("*/manifest.json")):
            _load_manifest_file(
                manifest_path, source_override=manifest_path.parent.name if scope is not None else None,
                all_assets=all_assets, kind=KIND_BUILTIN,
            )

    # 3. Auto-detect legacy icons/ directory (sibling of assets/)
    legacy_manifest = assets_dir.parent / "icons" / "manifest.json"
    if legacy_manifest.exists():
        _load_manifest_file(legacy_manifest, source_override="icons-legacy", all_assets=all_assets,
                            kind=KIND_BUILTIN)

    # 4. User-local: {source}/manifest.json under the user's asset directory
    user_assets = _user_assets_dir()
    if user_assets is not None and user_assets.exists():
        for manifest_path in sorted(user_assets.glob("*/manifest.json")):
            if scope is not None:
                _load_manifest_file(manifest_path, source_override=None, all_assets=all_assets,
                                    kind=KIND_USER, force_protected=True)
            else:
                _load_manifest_file(manifest_path, source_override=None, all_assets=all_assets, kind=None)

    if scope is not None:
        scope.manifests = all_assets
    else:
        _manifest_cache = all_assets
    return all_assets


def _user_assets_dir() -> Optional[Path]:
    """The directory of the user's sources: the scope's ``user_dir``, or the user config's assets/."""
    scope = _scope.get()
    if scope is not None:
        return scope.user_dir
    return get_user_config_dir() / "assets"


class AssetsNotInstalledError(RuntimeError):
    """No asset catalog (icon pack) is installed.

    Raised instead of exiting so that long-lived hosts (the MCP server) survive
    a missing catalog and can report it; the CLI converts it to exit status 1.
    """

    def __init__(self) -> None:
        self.install_command = assets_install_command()
        super().__init__(
            "Assets not installed. Icon catalogs are required for slide generation. "
            f"Run: {self.install_command}"
        )


def assets_install_command() -> str:
    """The command that installs the official icon catalogs into this checkout."""
    return "uv run python3 scripts/download_aws_icons.py && uv run python3 scripts/download_material_icons.py"


def assets_installed() -> bool:
    """True when at least one asset (of any kind) is discoverable."""
    return bool(_load_manifests())


def catalog_installed() -> bool:
    """True when a catalog other than the Web UI's own assets is discoverable (``builtin`` or ``external``)."""
    return any(item.get("_kind") in (KIND_BUILTIN, KIND_EXTERNAL) for item in _load_manifests())


def _assets_not_installed_error() -> None:
    raise AssetsNotInstalledError()


def _find_entry(source: str, name: str) -> Optional[dict]:
    """The first entry of ``source`` whose reference key is ``name`` and whose file exists."""
    for item in _load_manifests():
        if item.get("_source") == source and item["_key"] == name and (item["_dir"] / item["file"]).exists():
            return item
    return None


def _find_entry_any(name: str) -> Optional[dict]:
    """The first entry of any source but the user's own whose reference key is ``name`` and whose file exists."""
    for item in _load_manifests():
        if item.get("_kind") == KIND_USER:
            continue
        if item["_key"] == name and (item["_dir"] / item["file"]).exists():
            return item
    return None


def _find_by_manifest(source: str, name: str) -> Optional[Path]:
    """Find an asset file using manifest metadata.

    Looks up the manifest for the given source and resolves the file path
    using the 'file' field, which may contain subdirectory paths.

    Args:
        source: Source name (e.g. "aws", "material").
        name: Asset name without extension.

    Returns:
        Path if found via manifest, None otherwise.
    """
    item = _find_entry(source, name)
    return item["_dir"] / item["file"] if item is not None else None


def _find_file_in_dir(directory: Path, name: str) -> Optional[Path]:
    """Search for a file by name (without extension) in a directory.

    Args:
        directory: Directory to search in.
        name: File name without extension.

    Returns:
        Path if found, None otherwise.
    """
    for ext in [".svg", ".png", ".gif", ".jpg", ".jpeg"]:
        path = directory / f"{name}{ext}"
        if path.exists():
            return path
    return None


def check_asset_exists(ref: str, theme: str = "light") -> bool:
    """Check if an asset exists without raising error.

    Args:
        ref: Asset reference — `assets:source/name` or `icons:name` or bare name.
        theme: Theme hint (unused currently, reserved for future).

    Returns:
        True if asset file exists.
    """
    try:
        resolve_asset_path(ref, theme=theme)
        return True
    except (FileNotFoundError, ValueError):
        return False


# Backward-compatible aliases
check_icon_exists = check_asset_exists


def is_recolor_protected(ref: str) -> bool:
    """Check if an asset is recolor-protected (e.g. brand icons).

    ``assets:<source>/<name>`` looks at that source's entry only; ``icons:<name>`` and
    ``assets:<name>`` at the entry a name without a source resolves to.

    Args:
        ref: Asset reference — `assets:source/name` or `icons:name`.

    Returns:
        True if the asset should not be recolored.
    """
    if ref.startswith("assets:"):
        remainder = ref.split(":", 1)[1]
        if "/" in remainder:
            source, name = remainder.split("/", 1)
            item = _find_entry(source, _strip_ext(name))
        else:
            item = _find_entry_any(_strip_ext(remainder))
    elif ref.startswith("icons:"):
        item = _find_entry_any(_strip_ext(ref.split(":", 1)[1]))
    else:
        return False
    return bool(item.get("_recolor_protected", False)) if item is not None else False


def _locate(ref: str, *, quiet: bool = False) -> tuple[Path, Optional[str]]:
    """The file ``ref`` names and the kind of the source it was found in."""
    name_part = ref.split(":", 1)[1] if ref.startswith(("assets:", "icons:")) else ref
    if ".." in Path(name_part).parts:
        raise ValueError(f"Asset reference must not contain '..': {ref}")
    if ref.startswith("assets:"):
        # assets:aws/Arch_Amazon-S3 → search specific source
        remainder = ref.split(":", 1)[1]
        if "/" in remainder:
            source, name = remainder.split("/", 1)
            name = _strip_ext(name)
            item = _find_entry(source, name)
            if item is not None:
                return item["_dir"] / item["file"], item.get("_kind")
            # Fallback: direct file search in source dir
            source_dir = _assets_dir() / source
            if source_dir.exists():
                result = _find_file_in_dir(source_dir, name)
                if result:
                    return result, KIND_BUILTIN
            raise FileNotFoundError(f"Asset not found: {ref}")
        # assets:name — no source specified, search all
        return _find_in_all_sources_kind(_strip_ext(remainder), quiet=quiet)
    if ref.startswith("icons:"):
        # icons:Arch_Amazon-S3 → search all sources (backward compat)
        return _find_in_all_sources_kind(_strip_ext(ref.split(":", 1)[1]), quiet=quiet)
    # Bare name
    return _find_in_all_sources_kind(_strip_ext(ref), quiet=quiet)


def resolve_asset_path(ref: str, theme: str = "light") -> Path:
    """Resolve asset reference to file path.

    Supports:
        - `assets:source/name` — search specific source directory
        - `icons:name` — search all sources but the user's own (backward compatible)
        - bare name — search all sources but the user's own

    Disabled sources still resolve: disabling only affects search and listing.

    Args:
        ref: Asset reference string.
        theme: Theme hint (unused currently, reserved for future).

    Returns:
        Resolved file Path.

    Raises:
        ValueError: If the reference contains a ``..`` segment.
        FileNotFoundError: If asset not found in any source.
    """
    return _locate(ref)[0]


def asset_kind(ref: str) -> Optional[str]:
    """The kind (``builtin`` | ``user`` | ``external``) of the source ``ref`` resolves to, or None."""
    try:
        return _locate(ref, quiet=True)[1]
    except (FileNotFoundError, ValueError, AssetsNotInstalledError):
        return None


def _search_dirs() -> list[tuple[Path, Optional[str]]]:
    """Directories for the direct file search, in the order of `_load_manifests()`, with their kind."""
    scope = _scope.get()
    search_dirs: list[tuple[Path, Optional[str]]] = []

    # 1. extra_sources
    if scope is None:
        for entry in get_extra_sources():
            if "files_dir" in entry:
                d = Path(entry["files_dir"]).expanduser()
            else:
                d = Path(entry["manifest"]).expanduser().parent
            if d.exists():
                search_dirs.append((d, KIND_EXTERNAL))

    # 2. Built-in
    assets_dir = _assets_dir()
    if assets_dir.exists():
        for source_dir in sorted(assets_dir.iterdir()):
            if source_dir.is_dir():
                search_dirs.append((source_dir, KIND_BUILTIN))

    # 3. Legacy icons/ directory
    legacy_icons = assets_dir.parent / "icons"
    if legacy_icons.exists() and all(d != legacy_icons for d, _ in search_dirs):
        search_dirs.append((legacy_icons, KIND_BUILTIN))

    # 4. User-local assets
    user_assets = _user_assets_dir()
    if user_assets is not None and user_assets.exists():
        for source_dir in sorted(user_assets.iterdir()):
            if source_dir.is_dir():
                kind = KIND_USER if scope is not None else _user_local_dir_kind(source_dir)
                search_dirs.append((source_dir, kind))
    return search_dirs


def _find_in_all_sources_kind(name: str, *, quiet: bool = False) -> tuple[Path, Optional[str]]:
    # Manifest-based lookup (handles subdirectory paths)
    item = _find_entry_any(name)
    if item is not None:
        return item["_dir"] / item["file"], item.get("_kind")

    # Fallback: direct file search in the same priority order as _load_manifests(),
    # without the user's own sources (and the ones whose manifest cannot be read).
    search_dirs = [(d, kind) for d, kind in _search_dirs() if kind not in (KIND_USER, None)]
    if not search_dirs:
        _assets_not_installed_error()

    for directory, kind in search_dirs:
        result = _find_file_in_dir(directory, name)
        if result:
            return result, kind

    if not quiet:
        print(f"Error: Asset not found: {name}", file=sys.stderr)
        print(f"  Searched: {', '.join(str(d) for d, _ in search_dirs)}", file=sys.stderr)
        print("", file=sys.stderr)
        print("Assets may be incomplete. Try:", file=sys.stderr)
        print("  uv run python3 scripts/download_aws_icons.py", file=sys.stderr)
    raise FileNotFoundError(f"Asset not found: {name}")


def _find_in_all_sources(name: str) -> Path:
    """Search all asset sources but the user's own for a file by name.

    First checks manifests (supports subdirectory paths in 'file' field),
    then falls back to direct file search in source directories.

    Fallback search order mirrors `_load_manifests()`:
      1. extra_sources (explicit override)
      2. Built-in ASSETS_DIR
      3. Legacy icons/
      4. Hand-placed user-local sources under get_user_config_dir()/assets/
         (sources the Web UI manages are skipped)

    Args:
        name: File name without extension.

    Returns:
        Resolved file Path.

    Raises:
        FileNotFoundError: If not found in any source.
    """
    return _find_in_all_sources_kind(name)[0]


# Backward-compatible alias
resolve_icon_path = resolve_asset_path


def source_descriptions() -> dict[str, str]:
    """``{source: description}`` from the manifests: built-in, then user-local, then extra_sources.

    Later ones override, so the description reflects the source that wins on a name
    collision. Inside ``assets_dir_scope``: the scope's directory, then its ``user_dir``.
    """
    scope = _scope.get()
    descriptions: dict[str, str] = {}

    def take(manifest_path: Path, source_override: Optional[str] = None) -> None:
        data = _read_manifest(manifest_path)
        if not isinstance(data, dict):
            return
        source = source_override or data.get("source", manifest_path.parent.name)
        if "description" in data:
            descriptions[source] = data["description"]

    assets_dir = _assets_dir()
    if assets_dir.exists():
        for manifest_path in sorted(assets_dir.glob("*/manifest.json")):
            take(manifest_path, manifest_path.parent.name if scope is not None else None)
    user_assets = _user_assets_dir()
    if user_assets is not None and user_assets.exists():
        for manifest_path in sorted(user_assets.glob("*/manifest.json")):
            take(manifest_path)
    if scope is None:
        for entry in get_extra_sources():
            take(Path(entry["manifest"]).expanduser(), entry.get("source"))
    return descriptions


# ---------------------------------------------------------------------------
# Search: pure functions over a list of entries
# ---------------------------------------------------------------------------

def _norm(value) -> str:
    return str(value or "").lower().replace(" ", "").replace("-", "").replace("_", "")


def search_entries(
    entries: list[dict],
    query: str,
    *,
    limit: int = 20,
    source_filter: Optional[str] = None,
    type_filter: Optional[str] = None,
    theme_filter: Optional[str] = None,
    disabled_sources: Iterable[str] = (),
) -> list[dict]:
    """Search ``entries`` by keywords: one ``{query, matches, total}`` per space-separated term.

    Entries of disabled sources are left out first. Only what the entries say is used:
    ``theme_filter`` (``dark`` / ``light``) leaves out entries whose ``background`` is set
    to the other one (``both`` and no ``background`` stay in), and ``type_filter`` compares the source's ``type`` attribute. User assets
    (kind ``user``) pass any ``type_filter`` and also match on their description and
    source name. Matches are ordered by name length, then name.
    """
    disabled = set(disabled_sources)
    active = [e for e in entries if e.get("_source") not in disabled]
    queries = query.lower().split()
    background = theme_filter if theme_filter in ("dark", "light") else None
    all_results: list[dict] = []

    for q in queries:
        q_norm = q.replace(" ", "").replace("-", "").replace("_", "")
        matches: list[tuple[tuple[int, str], dict]] = []

        for asset in active:
            is_user = asset.get("_kind") == KIND_USER
            if source_filter and asset.get("_source") != source_filter:
                continue
            if type_filter and not is_user and asset.get("_type") != type_filter:
                continue
            if background and (asset.get("background") or background) not in (background, "both"):
                continue

            name = str(asset.get("name") or "")
            words = [w for w in [*(asset.get("tags") or []), *(asset.get("aliases") or [])] if isinstance(w, str)]
            words_norm = " ".join(words).lower().replace(" ", "")
            found = q_norm in _norm(name) or q_norm in words_norm
            if not found and is_user:
                found = q_norm in _norm(asset.get("description")) or q_norm in _norm(asset.get("_source"))
            if found:
                matches.append(((len(name), name), asset))

        matches.sort(key=lambda x: x[0])

        result_items = []
        for _, asset in matches[:limit]:
            source = asset.get("_source", "unknown")
            ref = f"assets:{source}/{asset['_key']}"
            ratio = asset.get("aspectRatio", 1)
            try:
                ratio = float(ratio)
            except (TypeError, ValueError):
                ratio = 1.0
            h = int(100 / ratio) if ratio > 0 and math.isfinite(ratio) else 100
            result_items.append({
                "name": asset.get("name", ""),
                "ref": ref,
                "source": source,
                "category": asset.get("_category", ""),
                "type": asset.get("_type", ""),
                "description": asset.get("description", ""),
                "size_hint": f"w:100 h:{h}" if h != 100 else "",
            })

        all_results.append({
            "query": q,
            "matches": result_items,
            "total": len(matches),
        })

    return all_results


def summarize_sources(
    entries: list[dict], descriptions: dict[str, str], *, disabled_sources: Iterable[str] = ()
) -> list[dict]:
    """``[{source, count, description}]`` by source name, disabled sources left out, sorted by name."""
    disabled = set(disabled_sources)
    counts: dict[str, int] = {}
    for item in entries:
        src = item.get("_source", "unknown")
        if src in disabled:
            continue
        counts[src] = counts.get(src, 0) + 1
    return [{"source": s, "count": c, "description": descriptions.get(s, "")} for s, c in sorted(counts.items())]


def tag_summary(entries: list[dict]) -> list[dict]:
    """``[{tag, count, lastUsed}]``: one row per exact tag spelling over ``entries``.

    ``count`` is the number of entries carrying the tag; ``lastUsed`` the newest
    ``attrs.sdpm.createdAt`` among them ("" when none has one). Sorted by count, then
    lastUsed (both descending), then tag.
    """
    counts: dict[str, int] = {}
    last: dict[str, str] = {}
    for item in entries:
        attrs = item.get("attrs")
        record = attrs.get("sdpm") if isinstance(attrs, dict) else None
        created = record.get("createdAt") if isinstance(record, dict) else None
        created = created if isinstance(created, str) else ""
        for tag in dict.fromkeys(t for t in item.get("tags") or [] if isinstance(t, str) and t):
            counts[tag] = counts.get(tag, 0) + 1
            if created > last.get(tag, ""):
                last[tag] = created
            else:
                last.setdefault(tag, "")
    rows = [{"tag": tag, "count": count, "lastUsed": last[tag]} for tag, count in counts.items()]
    rows.sort(key=lambda r: r["tag"])
    rows.sort(key=lambda r: (r["count"], r["lastUsed"]), reverse=True)
    return rows


def search_response(
    entries: list[dict],
    descriptions: dict[str, str],
    query: str,
    *,
    limit: int = 20,
    source_filter: str = "",
    type_filter: str = "",
    theme_filter: str = "",
    disabled_sources: Iterable[str] = (),
) -> dict:
    """The ``search_assets`` answer: ``{query: "", sources}`` for an empty query, else ``{query, results}``.

    ``all_disabled: True`` is added when there are entries but every one is in a disabled source.
    """
    disabled = set(disabled_sources)
    if not query.strip():
        response: dict = {"query": "", "sources": summarize_sources(entries, descriptions, disabled_sources=disabled)}
    else:
        response = {
            "query": query,
            "results": search_entries(
                entries, query, limit=limit,
                source_filter=source_filter or None,
                type_filter=type_filter or None,
                theme_filter=theme_filter or None,
                disabled_sources=disabled,
            ),
        }
    if entries and all(item.get("_source") in disabled for item in entries):
        response["all_disabled"] = True
    return response


def source_overview(
    entries: list[dict], descriptions: dict[str, str], *, disabled_sources: Iterable[str] = ()
) -> list[dict]:
    """Every source, disabled ones included, for the Web UI.

    One row per (kind, source): ``{source, kind, count, description, enabled, editable,
    conflict}``, sorted by name. ``editable`` is True for the user's own sources;
    ``conflict`` is True on a user source that shares its name with a built-in one.
    """
    disabled = set(disabled_sources)
    counts: dict[tuple[str, str], int] = {}
    for item in entries:
        key = (str(item.get("_kind") or KIND_EXTERNAL), str(item.get("_source", "unknown")))
        counts[key] = counts.get(key, 0) + 1
    builtin_names = {source for kind, source in counts if kind == KIND_BUILTIN}
    rows = []
    for (kind, source), count in sorted(counts.items(), key=lambda kv: (kv[0][1], kv[0][0])):
        rows.append({
            "source": source,
            "kind": kind,
            "count": count,
            "description": descriptions.get(source, ""),
            "enabled": source not in disabled,
            "editable": kind == KIND_USER,
            "conflict": kind == KIND_USER and source in builtin_names,
        })
    return rows


def entry_for_ref(entries: list[dict], ref: str) -> Optional[dict]:
    """The first entry of ``assets:<source>/<key>``'s source with that reference key, or None."""
    if not ref.startswith("assets:"):
        return None
    remainder = ref.split(":", 1)[1]
    if "/" not in remainder:
        return None
    source, key = remainder.split("/", 1)
    for item in entries:
        if item.get("_source") == source and item["_key"] == key:
            return item
    return None


def list_sources(disabled_sources: Optional[Iterable[str]] = None) -> list[dict]:
    """List the enabled asset sources with counts and descriptions.

    Args:
        disabled_sources: Sources to leave out; None reads state.json's ``disabled_asset_sources``.

    Returns:
        List of dicts with 'source', 'count', and 'description' keys, sorted by source name.
    """
    if disabled_sources is None:
        disabled_sources = get_disabled_asset_sources()
    return summarize_sources(_load_manifests(), source_descriptions(), disabled_sources=disabled_sources)


def search_assets(
    query: str,
    limit: int = 20,
    source_filter: Optional[str] = None,
    type_filter: Optional[str] = None,
    theme_filter: Optional[str] = None,
    disabled_sources: Optional[Iterable[str]] = None,
) -> list[dict]:
    """Search assets by keywords using merged manifests.

    Args:
        query: Search keyword(s), space-separated for multiple queries.
        limit: Maximum results per query term.
        source_filter: Filter by source (e.g. "aws", "material").
        type_filter: Filter by type (e.g. "service", "resource").
        theme_filter: Background the asset is placed on: dark or light; assets made for both, and assets that do not say, stay in.
        disabled_sources: Sources to leave out; None reads state.json's ``disabled_asset_sources``.

    Returns:
        List of result dicts, each with 'query' and 'matches' keys.

    Raises:
        AssetsNotInstalledError: No asset of any source is discoverable.
    """
    manifests = _load_manifests()
    if not manifests:
        _assets_not_installed_error()
    if disabled_sources is None:
        disabled_sources = get_disabled_asset_sources()
    return search_entries(
        manifests, query, limit=limit, source_filter=source_filter, type_filter=type_filter,
        theme_filter=theme_filter, disabled_sources=disabled_sources,
    )


def print_search_results(results: list[dict], limit: int = 20) -> None:
    """Print search results to stdout in human-readable format.

    Args:
        results: Output from search_assets().
        limit: Max results shown (for "and N more" message).
    """
    for result in results:
        print(f"# {result['query']}")
        for m in result["matches"]:
            label_parts = [m["source"]]
            if m["category"]:
                label_parts.append(m["category"])
            if m["type"]:
                label_parts.append(m["type"])
            label = f"{m['name']} [{'/'.join(label_parts)}]"
            size_str = f"  ({m['size_hint']})" if m["size_hint"] else ""
            print(f"  {label:<60}{size_str}")
            if m["description"]:
                print(f"    {m['description']}")
            print(f"    {m['ref']}")
        if result["total"] > limit:
            print(f"  ... and {result['total'] - limit} more")
        print()


# Backward-compatible alias
icon_search = search_assets
