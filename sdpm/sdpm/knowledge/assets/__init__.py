# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

"""Multi-source asset search and resolution.

Supports multiple asset sources (aws, material, etc.) under assets/{source}/.
Each source has its own manifest.json with a unified schema.

Backward compatible: `icons:{name}` searches all sources (fallback).
New format: `assets:{source}/{key}` searches a specific source.

Load order:
  1. extra_sources from config.json (kind ``external``)
  2. Built-in ASSETS_DIR/{source}/manifest.json (kind ``builtin``), by name, with the
     built-in sources added later after the others (``rules.late_rank``)
  3. Legacy ASSETS_DIR.parent/icons/manifest.json (kind ``builtin``)
  4. Organisation (kind ``org``): inside a build scope, its ``org_dir``/{source}/manifest.json;
     outside one, the sources of the organisation pack on this machine that passed its checks
     (``sdpm.knowledge.orgpack.local``)
  5. User-local get_user_config_dir()/assets/{source}/manifest.json: kind ``user`` when
     the Web UI manages the source (``managedBy: "sdpm"``), else ``external``

A reference with a source (``assets:<source>/<key>``) takes the entry of the highest layer
that has the key: the user's (``user`` and ``external``), then the organisation's, then the
built-in one (``sdpm.knowledge.layers``). A name without a source (``icons:x``, ``assets:x``,
bare ``x``) takes the first match in load order and never a ``user`` entry: the user's own
assets are referenced as ``assets:<source>/<key>``.
Disabled sources (state.json ``disabled_asset_sources``) only leave search and listing.
Search and listing also read only the highest layer of each source name and leave out what
the organisation's policy hides (:func:`searchable_entries`); resolution reads every entry.
"""

import json
import math
import re
import sys
import unicodedata
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
from typing import Iterable, Optional

from sdpm.config import ASSETS_DIR, get_disabled_asset_sources, get_extra_sources, get_user_config_dir
from sdpm.knowledge import layers
from sdpm.utils.svg import _recolor_svg  # noqa: F401 - re-exported for builder
from .download import install_assets  # noqa: F401 - public asset installation API
from .manifest import (
    KINDS,
    ParsedManifest,
    build_entries,
    parse_manifest,
    problem_summary,
    recolor_protected,  # noqa: F401 - public: the recolorProtected rule
    strip_ext,
    unreadable_reason,
)
from .rules import late_rank

#: Entry kinds (``_kind``).
KIND_BUILTIN, KIND_ORG, KIND_USER, KIND_EXTERNAL = "builtin", "org", "user", "external"
#: The marker the Web UI writes into the manifests of the sources it manages.
MANAGED_BY = "sdpm"


#: In-module name of :func:`strip_ext`.
_strip_ext = strip_ext


# Legacy aliases for backward compatibility
ICON_DIR = ASSETS_DIR
ICON_LOCAL_DIR = ASSETS_DIR

# Cached merged manifest: list of dicts with "source" injected
_manifest_cache: Optional[list[dict]] = None
# The organisation pack's fingerprint ``_manifest_cache`` was built with.
_manifest_cache_org: Optional[tuple] = None


class _Scope:
    """The asset directories of one build (``assets_dir_scope``) and its merged manifests."""

    def __init__(self, directory: Path, user_dir: Optional[Path] = None, org_dir: Optional[Path] = None):
        self.dir = directory
        self.user_dir = user_dir
        self.org_dir = org_dir
        self.manifests: Optional[list[dict]] = None


_scope: ContextVar[Optional[_Scope]] = ContextVar("sdpm_assets_scope", default=None)


@contextmanager
def assets_dir_scope(directory: Path, user_dir: Optional[Path] = None, org_dir: Optional[Path] = None):
    """Resolve built-in assets from ``directory``, the organisation's from ``org_dir`` and the
    user's from ``user_dir`` while the block runs.

    Inside the scope only ``directory``, ``user_dir`` and ``org_dir`` are read:
    ``directory`` is built-in, ``org_dir/*/manifest.json`` is kind ``org`` (the source is
    the folder name, recoloring as its manifest says) and ``user_dir/*/manifest.json`` is
    kind ``user`` (recolor protected). Never config.json's extra_sources nor the process's
    user config directory. The scope belongs to the current context: one
    MCP request, and a thread started with a copy of it. So builds that overlap in one
    process (the remote server downloads each call's assets into that call's own
    directory) each resolve against their own copy.
    """
    token = _scope.set(_Scope(
        Path(directory),
        Path(user_dir) if user_dir is not None else None,
        Path(org_dir) if org_dir is not None else None,
    ))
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
    `get_extra_sources()` which reads from the config. A change of the organisation pack on
    this machine needs no call: `_load_manifests()` rebuilds when its fingerprint changes.
    """
    global _manifest_cache, _manifest_cache_org
    _manifest_cache = None
    _manifest_cache_org = None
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

    Load order (a name without a source takes the first match, ``_find_entry_any``; a
    reference with a source takes the highest layer first, ``_find_entry``):
      1. extra_sources from config.json — explicit user override (``external``)
      2. Built-in: ASSETS_DIR/{source}/manifest.json (``builtin``), in :func:`_builtin_dirs` order
         (by name; a built-in source added later comes after the others, ``rules.late_rank``)
      3. Legacy: ASSETS_DIR.parent/icons/manifest.json, auto-detected (``builtin``)
      4. Organisation (``org``): the sources of the organisation pack on this machine that
         passed its checks (:func:`_local_org_sources`); the cache is rebuilt when the pack's
         fingerprint changes
      5. User-local: get_user_config_dir()/assets/*/manifest.json, auto-discovered
         (``user`` when ``managedBy == "sdpm"``, else ``external``)

    Inside ``assets_dir_scope`` only the scope's directory (2, 3), its ``org_dir`` (4,
    ``*/manifest.json``, the source is the folder name) and its ``user_dir`` (5, all
    ``user``) are read.

    Returns:
        Merged list of asset entries with '_source', '_dir' and '_kind' fields injected.
    """
    global _manifest_cache, _manifest_cache_org
    scope = _scope.get()
    if scope is not None:
        if scope.manifests is not None:
            return scope.manifests
        org_fingerprint, org_sources = None, []
    else:
        org_fingerprint, org_sources = _local_org_sources()
        if _manifest_cache is not None and _manifest_cache_org == org_fingerprint:
            return _manifest_cache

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
        for source_dir in _builtin_dirs(assets_dir):
            manifest_path = source_dir / "manifest.json"
            if not manifest_path.exists():
                continue
            _load_manifest_file(
                manifest_path, source_override=manifest_path.parent.name if scope is not None else None,
                all_assets=all_assets, kind=KIND_BUILTIN,
            )

    # 3. Auto-detect legacy icons/ directory (sibling of assets/)
    legacy_manifest = assets_dir.parent / "icons" / "manifest.json"
    if legacy_manifest.exists():
        _load_manifest_file(legacy_manifest, source_override="icons-legacy", all_assets=all_assets,
                            kind=KIND_BUILTIN)

    # 4. Organisation: inside a scope {source}/manifest.json under its org_dir; outside one
    #    the sources the local pack's checks kept
    if scope is not None:
        if scope.org_dir is not None and scope.org_dir.exists():
            for manifest_path in sorted(scope.org_dir.glob("*/manifest.json")):
                _load_manifest_file(manifest_path, source_override=manifest_path.parent.name,
                                    all_assets=all_assets, kind=KIND_ORG)
    else:
        for source, folder, parsed in org_sources:
            all_assets.extend(build_entries(parsed, files_dir=folder, source_kind=KIND_ORG, source_name=source))

    # 5. User-local: {source}/manifest.json under the user's asset directory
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
        _manifest_cache_org = org_fingerprint
    return all_assets


def _builtin_dirs(assets_dir: Path) -> list[Path]:
    """The source directories under ``assets_dir`` by ``(late_rank(name), path)``.

    Every source but a built-in one added later ranks 0, so they keep their order by name; a
    later built-in source comes after them (``rules.late_rank``).
    """
    return sorted((d for d in assets_dir.iterdir() if d.is_dir()), key=lambda d: (late_rank(d.name), d))


def _org_assets_dir() -> Optional[Path]:
    """The organisation pack's assets/ directory: the scope's ``org_dir`` inside a build scope.

    Outside a build scope there is none: the organisation's sources come from
    :func:`_local_org_sources`, which holds only the items the pack's checks kept.
    """
    scope = _scope.get()
    return scope.org_dir if scope is not None else None


def _local_org():
    """The organisation pack on this machine (``orgpack.local.LocalPack``); None inside a build scope."""
    if _scope.get() is not None:
        return None
    # Imported here: sdpm.knowledge.orgpack imports sdpm.knowledge.assets.rules.
    from sdpm.knowledge.orgpack import local
    return local.local_state()


def _local_org_sources() -> tuple[Optional[tuple], list[tuple[str, Path, ParsedManifest]]]:
    """``(fingerprint, [(source, folder, manifest)])`` of the organisation pack on this machine.

    The manifests hold only the items the pack's checks kept; ``(None, [])`` without a pack
    (and inside a build scope).
    """
    state = _local_org()
    if state is None or state.layer is None:
        return None, []
    return state.fingerprint, [
        (source, state.location / folder, parsed) for source, (folder, parsed) in state.layer.sources.items()
    ]


def org_policy() -> layers.Policy:
    """The organisation's policy: the pack on this machine's outside a build scope, else none."""
    state = _local_org()
    if state is None or state.layer is None:
        return layers.EMPTY_POLICY
    return state.layer.policy


def searchable_entries(entries: list[dict]) -> list[dict]:
    """The entries search and listing read: the highest layer of each source name, without
    what the organisation's policy (:func:`org_policy`) hides."""
    return layers.drop_hidden_assets(layers.winning_sources(entries), org_policy())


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
    return ("uv run python3 scripts/download_aws_icons.py && uv run python3 scripts/download_material_icons.py"
            " && uv run python3 scripts/download_lucide_icons.py")


def assets_installed() -> bool:
    """True when at least one asset (of any kind) is discoverable."""
    return bool(_load_manifests())


def catalog_installed() -> bool:
    """True when a catalog other than the Web UI's own assets is discoverable (``builtin`` or ``external``)."""
    return any(item.get("_kind") in (KIND_BUILTIN, KIND_EXTERNAL) for item in _load_manifests())


def _assets_not_installed_error() -> None:
    raise AssetsNotInstalledError()


def _find_entry(source: str, name: str) -> Optional[dict]:
    """The entry of ``source`` whose reference key is ``name`` and whose file exists, from the highest layer.

    User (``user`` and ``external``) over organisation over built-in
    (``layers.rank``); within one layer the first in load order.
    """
    found = [
        item for item in _load_manifests()
        if item.get("_source") == source and item["_key"] == name and (item["_dir"] / item["file"]).exists()
    ]
    found.sort(key=lambda item: -layers.rank(item.get("_kind") or KIND_EXTERNAL))
    return found[0] if found else None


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

    ``assets:<source>/<key>`` looks at that source's entry only; ``icons:<name>`` and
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
    """The kind (``builtin`` | ``org`` | ``user`` | ``external``) of the source ``ref`` resolves to, or None."""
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
        for source_dir in _builtin_dirs(assets_dir):
            search_dirs.append((source_dir, KIND_BUILTIN))

    # 3. Legacy icons/ directory
    legacy_icons = assets_dir.parent / "icons"
    if legacy_icons.exists() and all(d != legacy_icons for d, _ in search_dirs):
        search_dirs.append((legacy_icons, KIND_BUILTIN))

    # 4. Organisation (inside a scope only: outside one, an organisation file is reached
    #    through its manifest entry, so a file the pack's checks left out is not found)
    org_assets = scope.org_dir if scope is not None else _org_assets_dir()
    if org_assets is not None and org_assets.exists():
        for source_dir in sorted(org_assets.iterdir()):
            if source_dir.is_dir():
                search_dirs.append((source_dir, KIND_ORG))

    # 5. User-local assets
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
        print("  uv run python3 scripts/download_lucide_icons.py", file=sys.stderr)
    raise FileNotFoundError(f"Asset not found: {name}")


def _find_in_all_sources(name: str) -> Path:
    """Search all asset sources but the user's own for a file by name.

    First checks manifests (supports subdirectory paths in 'file' field),
    then falls back to direct file search in source directories.

    Fallback search order mirrors `_load_manifests()`:
      1. extra_sources (explicit override)
      2. Built-in ASSETS_DIR
      3. Legacy icons/
      4. The organisation's sources
      5. Hand-placed user-local sources under get_user_config_dir()/assets/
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
    """``{source: description}`` from the manifests: built-in, then organisation, then
    user-local, then extra_sources.

    Later ones override, so the description reflects the source that wins on a name
    collision. The organisation's come from the pack on this machine
    (:func:`_local_org_sources`). Inside ``assets_dir_scope``: the scope's directory, then
    its ``org_dir``, then its ``user_dir``.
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
    if scope is not None:
        if scope.org_dir is not None and scope.org_dir.exists():
            for manifest_path in sorted(scope.org_dir.glob("*/manifest.json")):
                take(manifest_path, manifest_path.parent.name)
    else:
        for source, _folder, parsed in _local_org_sources()[1]:
            if parsed.description is not None:
                descriptions[source] = parsed.description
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

#: Most searches one ``search_assets`` call runs.
MAX_QUERIES = 10
#: Most values one filter (``source_filter``, ``kind_filter``, ``theme_filter``, ``tag_filter``) takes.
MAX_FILTER_VALUES = 50
#: Most matches per search, or assets listed, one call returns.
MAX_LIMIT = 100
#: ``theme_filter`` values.
THEMES = ("dark", "light")
#: Tags listed per source in the vocabulary.
VOCABULARY_TAGS = 50

# Katakana (U+30A1-U+30F6, U+30FD-U+30FE) to the hiragana 0x60 below.
_KANA_TO_HIRAGANA = {c: c - 0x60 for c in [*range(0x30A1, 0x30F7), *range(0x30FD, 0x30FF)]}


_WORD = re.compile(r"[^\W_]+")


def _words(value) -> list[str]:
    """The words of a value: NFKC, lower case, katakana as hiragana, split at every character that is not a letter or digit."""
    text = unicodedata.normalize("NFKC", str(value or "")).lower().translate(_KANA_TO_HIRAGANA)
    return _WORD.findall(text)


def _fold(value) -> str:
    """A value's words joined: the form a query word is compared in."""
    return "".join(_words(value))


def _owner(entry: dict) -> str:
    """``builtin`` for the bundled catalogs, ``org`` for the organisation's sources, ``user`` for
    everything the user placed or configured."""
    kind = entry.get("_kind")
    if kind == KIND_BUILTIN:
        return "builtin"
    if kind == KIND_ORG:
        return "org"
    return "user"


def _queries(value) -> list:
    """``queries`` as a list: a string is one search, None is none."""
    if value is None:
        return []
    if isinstance(value, str):
        return [value]
    return list(value)


class _FilterShape(ValueError):
    """A filter that is not a string or a list of at most :data:`MAX_FILTER_VALUES` strings."""


def _values(value, arg: str) -> list[str]:
    """A filter's values: None none, a string one, a list its stripped non-empty strings once each, in order.

    Raises _FilterShape (``<arg> takes up to 50 strings``) for any other value, a list
    element that is not a string, or more than :data:`MAX_FILTER_VALUES` elements.
    """
    if value is None:
        return []
    items = [value] if isinstance(value, str) else value
    if (not isinstance(items, (list, tuple)) or len(items) > MAX_FILTER_VALUES
            or not all(isinstance(v, str) for v in items)):
        raise _FilterShape(f"{arg} takes up to {MAX_FILTER_VALUES} strings")
    return list(dict.fromkeys(v.strip() for v in items if v.strip()))


def _tag_key(tag: str) -> str:
    """The form tags are compared in for ``tag_filter``: NFKC, casefold, outer spaces dropped."""
    return unicodedata.normalize("NFKC", tag).casefold().strip()


class _Field:
    """One key, alias or description: its words (:func:`_words`) joined, with the offsets where each starts and ends."""

    __slots__ = ("text", "starts", "ends")

    def __init__(self, value):
        self.text = ""
        self.starts: set[int] = set()
        self.ends: set[int] = set()
        for word in _words(value):
            self.starts.add(len(self.text))
            self.text += word
            self.ends.add(len(self.text))

    def level(self, word: str) -> Optional[int]:
        """1 the word is whole words here, 2 it starts at a word's start, else None.

        A word may run on into the following words (``route53`` is whole words of "Route 53").
        A non-ASCII word (a script written without spaces) is level 2 anywhere in the joined
        words, and when it contains them and they are 2 or more characters.
        """
        found = None
        at = self.text.find(word)
        while at >= 0:
            if at in self.starts and at + len(word) in self.ends:
                return 1
            if at in self.starts:
                found = 2
            at = self.text.find(word, at + 1)
        if found:
            return found
        if self.text and not word.isascii() and (word in self.text or (len(self.text) >= 2 and self.text in word)):
            return 2
        return None


class _Folded:
    """One entry's fields in words, computed once per call: the key, then each alias, and the description."""

    __slots__ = ("entry", "fields", "description")

    def __init__(self, entry: dict):
        self.entry = entry
        aliases = [v for v in entry.get("aliases") or [] if isinstance(v, str)]
        self.fields = [_Field(entry.get("_key"))] + [_Field(v) for v in aliases]
        self.description = _Field(entry.get("description"))

    def level(self, word: str) -> Optional[int]:
        """Where a folded word matches: 1 whole words, 2 from a word's start (key or alias), 3 the description."""
        best = None
        for field in self.fields:
            found = field.level(word)
            if found == 1:
                return 1
            best = found or best
        if best:
            return best
        if self.description.level(word):
            return 3
        return None


def _rank(item: _Folded, words: list[str]) -> Optional[int]:
    """1 every word is whole words, 3 every word only in the description, 2 the rest; None when a word misses."""
    levels = set()
    for word in words:
        found = item.level(word)
        if found is None:
            return None
        levels.add(found)
    if not levels:
        return None
    return 1 if levels == {1} else 3 if levels == {3} else 2


def _ref(entry: dict) -> str:
    return f"assets:{entry.get('_source', 'unknown')}/{entry['_key']}"


def _label(entry: dict) -> str:
    return str(entry.get("label") or entry["_key"])


def _entry_tags(entry: dict) -> list[str]:
    return [t for t in entry.get("tags") or [] if isinstance(t, str) and t]


def _match_item(entry: dict) -> dict:
    """One match: ``ref`` and ``owner`` always, the other fields only when they say something."""
    key = entry["_key"]
    owner = _owner(entry)
    item: dict = {"ref": _ref(entry), "owner": owner}
    label = entry.get("label")
    if label and label != key:
        item["label"] = label
    for field, value in (
        ("kind", entry.get("kind")),
        ("background", entry.get("background")),
        ("type", entry.get("_type")),
        ("description", entry.get("description")),
    ):
        if value:
            item[field] = value
    ratio = entry.get("aspectRatio", 1)
    try:
        ratio = float(ratio)
    except (TypeError, ValueError):
        ratio = 1.0
    h = int(100 / ratio) if ratio > 0 and math.isfinite(ratio) else 100
    if h != 100:
        item["size_hint"] = f"w:100 h:{h}"
    tags = _entry_tags(entry)
    if tags:
        item["tags"] = tags
    return item


def _passes(entry: dict, sources: set, kinds: set, themes: set, tags: set) -> bool:
    """Whether ``entry`` passes every filter given (an empty set is no filter).

    Within a filter any value passes. An asset without a kind or a background stays in
    ``kinds`` / ``themes``, ``both`` passes any theme; an asset without tags leaves ``tags``
    (compared as :func:`_tag_key`).
    """
    if sources and entry.get("_source") not in sources:
        return False
    if kinds and entry.get("kind") and entry.get("kind") not in kinds:
        return False
    background = entry.get("background")
    if themes and background and background != "both" and background not in themes:
        return False
    if tags and not any(_tag_key(t) in tags for t in _entry_tags(entry)):
        return False
    return True


def _order(item: _Folded, rank: int, folded_words: list[str]) -> tuple:
    """The sort key of a match within the results.

    ``(rank, 0 when the key or an alias is the whole query, the shortest key or alias a word
    matched in (the label when only the description matched), the label, the source's
    ``rules.late_rank``, ref)``; the last three only make ties deterministic, a built-in source
    added later coming after the others. Bundled and the user's own assets are ordered alike.
    """
    entry = item.entry
    joined = "".join(folded_words)
    exact = 0 if any(field.text == joined for field in item.fields) else 1
    label = _fold(_label(entry))
    lengths = [len(field.text) for field in item.fields if any(field.level(w) for w in folded_words)]
    matched = min(lengths) if lengths else len(label)
    return (rank, exact, matched, label, late_rank(str(entry.get("_source", ""))), _ref(entry))


#: The last sentence of a zero-hit hint when no filter explains it.
_EMPTY_QUERIES = "Empty queries with no filters list every source with its kinds and tags."


def _search_one(
    query: str, folded: list[_Folded], unfiltered: list[_Folded], *, limit: int, filtered: bool
) -> dict:
    """One query's ``{query, total, matches, hint?}`` over the filtered entries ``folded``."""
    words = [w for w in _WORD.findall(unicodedata.normalize("NFKC", query)) if _fold(w)]
    folded_words = [_fold(w) for w in words]
    ranked = []
    for item in folded:
        rank = _rank(item, folded_words)
        if rank is not None:
            ranked.append((_order(item, rank, folded_words), item.entry))
    ranked.sort(key=lambda pair: pair[0])
    total = len(ranked)
    result: dict = {"query": query, "total": total, "matches": [_match_item(e) for _, e in ranked[:limit]]}
    if total == 0 or total > limit:
        counts = {w: sum(1 for item in folded if item.level(f) is not None) for w, f in zip(words, folded_words)}
        sentences = []
        if total == 0:
            missing = [w for w, n in counts.items() if n == 0]
            if missing:
                sentences.append(f"No asset matches: {', '.join(missing)}.")
            elif len(counts) >= 2:
                sentences.append(
                    "Each word matches on its own, but no asset matches all of them: search them as separate queries."
                )
            without = 0
            if filtered and folded_words:
                without = sum(1 for item in unfiltered if _rank(item, folded_words) is not None)
                if without:
                    sentences.append(f"{without} match without the filters.")
            if not without and (missing or len(counts) < 2):
                sentences.append(_EMPTY_QUERIES)
        else:
            sentences.append(f"Showing {limit} of {total}: add a word or a filter, or raise limit.")
        result["hint"] = {"words": counts, "next": " ".join(sentences)}
    return result


def _listing(passing: list[dict], limit: int) -> dict:
    """``{total, items, hint?}``: the entries the filters select, by label, then ref (a built-in
    source added later after the others, ``rules.late_rank``).

    Each item is ``{ref, label}`` plus ``kind`` / ``background`` when the asset has them;
    ``label`` is there even when it is the key.
    """
    ordered = sorted(passing, key=lambda e: (_fold(_label(e)), late_rank(str(e.get("_source", ""))), _ref(e)))
    items = []
    for entry in ordered[:limit]:
        item = {"ref": _ref(entry), "label": _label(entry)}
        for field in ("kind", "background"):
            if entry.get(field):
                item[field] = entry[field]
        items.append(item)
    listing: dict = {"total": len(ordered), "items": items}
    if len(ordered) > limit:
        listing["hint"] = {"next": f"Showing {limit} of {len(ordered)}: add queries or a filter, or raise limit."}
    elif not ordered:
        listing["hint"] = {"next": f"No asset passes these filters together. {_EMPTY_QUERIES}"}
    return listing


def source_vocabulary(
    entries: list[dict], descriptions: dict[str, str], *, disabled_sources: Iterable[str] = ()
) -> list[dict]:
    """``[{source, owner, count, description?, kinds?, tags?, more_tags?}]``: one row per (source, owner) of enabled entries.

    ``kinds`` are the row's asset kinds, most common first; ``tags`` the first
    :data:`VOCABULARY_TAGS` of :func:`tag_summary`, ``more_tags`` how many more there are.
    Sorted by source, then owner.
    """
    disabled = set(disabled_sources)
    rows: dict[tuple[str, str], list[dict]] = {}
    for entry in entries:
        source = str(entry.get("_source", "unknown"))
        if source in disabled:
            continue
        rows.setdefault((source, _owner(entry)), []).append(entry)
    out = []
    for (source, owner), group in sorted(rows.items(), key=lambda kv: kv[0]):
        row: dict = {"source": source, "owner": owner, "count": len(group)}
        if descriptions.get(source):
            row["description"] = descriptions[source]
        kinds: dict[str, int] = {}
        for entry in group:
            if entry.get("kind"):
                kinds[entry["kind"]] = kinds.get(entry["kind"], 0) + 1
        if kinds:
            row["kinds"] = sorted(kinds, key=lambda k: (-kinds[k], k))
        tags = [r["tag"] for r in tag_summary(group)]
        if tags:
            row["tags"] = tags[:VOCABULARY_TAGS]
        if len(tags) > VOCABULARY_TAGS:
            row["more_tags"] = len(tags) - VOCABULARY_TAGS
        out.append(row)
    return out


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
    queries,
    *,
    limit: int = 20,
    source_filter=(),
    kind_filter=(),
    theme_filter=(),
    tag_filter=(),
    disabled_sources: Iterable[str] = (),
) -> dict:
    """The ``search_assets`` answer.

    The four filters (each one value or a list, :func:`_values`) select the enabled entries
    searched or listed: any value within a filter, every filter given (:func:`_passes`).

    ``queries`` (a list; a string is one search) runs each search over the selected entries:
    ``{results: [{query, total, matches, hint?}]}``. Each search is words (:func:`_words`) that
    must all match: start at a word's start in the key, an alias or the description, possibly
    running on into the following words; a non-ASCII word also matches inside one of them or
    when it contains one of 2 or more characters. Ordered by :func:`_rank`, then
    :func:`_order`: a key or alias equal to the whole query first, then shorter names.
    No search left after dropping blank ones lists the selected entries when a filter is
    given (``{listing}``, :func:`_listing`), else the sources (``{sources}``,
    :func:`source_vocabulary`).
    More than :data:`MAX_QUERIES` searches, a ``limit`` outside 1-:data:`MAX_LIMIT`, a filter
    of the wrong shape, or a value outside the allowed ones (a tag no enabled asset has)
    answers ``{results: [], error, allowed?, hint?}`` without searching, every problem in one
    ``error``. ``all_disabled: True`` is added when there are entries but every one is in a
    disabled source.
    """
    disabled = set(disabled_sources)
    raw = _queries(queries)
    searches = [q for q in raw if isinstance(q, str) and q.strip()]
    active = [e for e in entries if e.get("_source") not in disabled]
    errors: list[str] = []
    allowed: dict[str, list[str]] = {}
    hint: Optional[dict] = None
    if len(raw) > MAX_QUERIES:
        errors.append(f"queries takes at most {MAX_QUERIES} searches")
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= MAX_LIMIT:
        errors.append(f"limit must be an integer from 1 to {MAX_LIMIT}")
    values: dict[str, list[str]] = {}
    for arg, value in (("source_filter", source_filter), ("kind_filter", kind_filter),
                       ("theme_filter", theme_filter), ("tag_filter", tag_filter)):
        try:
            values[arg] = _values(value, arg)
        except _FilterShape as e:
            errors.append(str(e))
            values[arg] = []
    allowed_values = {
        "source_filter": sorted({str(e.get("_source", "unknown")) for e in active}),
        "kind_filter": list(KINDS),
        "theme_filter": list(THEMES),
    }
    for arg, choices in allowed_values.items():
        unknown = [v for v in values[arg] if v not in choices]
        if unknown:
            errors.extend(f"{arg} '{v}' is not one of the allowed values." for v in unknown)
            allowed[arg] = choices
    if values["tag_filter"]:
        known = {_tag_key(t) for e in active for t in _entry_tags(e)}
        unknown = [v for v in values["tag_filter"] if _tag_key(v) not in known]
        if unknown:
            errors.extend(f"tag_filter '{v}' is not a tag of any enabled source." for v in unknown)
            hint = {"next": "Empty queries with no filters list every source with its tags."}
    response: dict
    if errors:
        response = {"results": [], "error": " ".join(errors)}
        if allowed:
            response["allowed"] = allowed
        if hint:
            response["hint"] = hint
    else:
        filtered = any(values.values())
        selected = (
            set(values["source_filter"]), set(values["kind_filter"]), set(values["theme_filter"]),
            {_tag_key(t) for t in values["tag_filter"]},
        )
        if searches:
            unfiltered = [_Folded(e) for e in active]
            folded = [f for f in unfiltered if _passes(f.entry, *selected)]
            response = {
                "results": [
                    _search_one(q, folded, unfiltered, limit=limit, filtered=filtered) for q in searches
                ],
            }
        elif filtered:
            response = {"listing": _listing([e for e in active if _passes(e, *selected)], limit)}
        else:
            response = {"sources": source_vocabulary(entries, descriptions, disabled_sources=disabled)}
    if entries and all(item.get("_source") in disabled for item in entries):
        response["all_disabled"] = True
    return response


def source_overview(
    entries: list[dict], descriptions: dict[str, str], *, disabled_sources: Iterable[str] = ()
) -> list[dict]:
    """Every source, disabled ones included, for the Web UI.

    One row per (kind, source): ``{source, kind, count, description, enabled, editable,
    conflict}`` (+ ``shadowedBy``), sorted by name. ``editable`` is True for the user's own
    sources; ``conflict`` is True on a user source that shares its name with a built-in or
    organisation one. A row whose source name also has a row of a higher layer carries
    ``shadowedBy``: the kind of the highest-ranked one (``user`` before ``external``).
    Callers pass the entries the organisation's policy leaves (``layers.drop_hidden_assets``).
    """
    disabled = set(disabled_sources)
    counts: dict[tuple[str, str], int] = {}
    for item in entries:
        key = (str(item.get("_kind") or KIND_EXTERNAL), str(item.get("_source", "unknown")))
        counts[key] = counts.get(key, 0) + 1
    shared_names = {source for kind, source in counts if kind in (KIND_BUILTIN, KIND_ORG)}
    top: dict[str, str] = {}
    for kind, source in counts:
        best = top.get(source)
        if best is None or (layers.rank(kind), kind == KIND_USER) > (layers.rank(best), best == KIND_USER):
            top[source] = kind
    rows = []
    for (kind, source), count in sorted(counts.items(), key=lambda kv: (kv[0][1], kv[0][0])):
        row = {
            "source": source,
            "kind": kind,
            "count": count,
            "description": descriptions.get(source, ""),
            "enabled": source not in disabled,
            "editable": kind == KIND_USER,
            "conflict": kind == KIND_USER and source in shared_names,
        }
        if layers.rank(top[source]) > layers.rank(kind):
            row["shadowedBy"] = top[source]
        rows.append(row)
    return rows


def ref_parts(ref: str) -> Optional[tuple[str, str]]:
    """``(source, key)`` of ``assets:<source>/<key>``, or None for any other form."""
    if not isinstance(ref, str) or not ref.startswith("assets:"):
        return None
    remainder = ref.split(":", 1)[1]
    if "/" not in remainder:
        return None
    source, key = remainder.split("/", 1)
    return source, key


def entry_for_ref(entries: list[dict], ref: str) -> Optional[dict]:
    """The first entry of ``assets:<source>/<key>``'s source with that reference key, or None."""
    parts = ref_parts(ref)
    if parts is None:
        return None
    source, key = parts
    for item in entries:
        if item.get("_source") == source and item["_key"] == key:
            return item
    return None


def list_sources(disabled_sources: Optional[Iterable[str]] = None) -> list[dict]:
    """List the enabled asset sources with counts and descriptions.

    Args:
        disabled_sources: Sources to leave out; None reads state.json's ``disabled_asset_sources``.

    Reads :func:`searchable_entries`.

    Returns:
        List of dicts with 'source', 'count', and 'description' keys, sorted by source name.
    """
    if disabled_sources is None:
        disabled_sources = get_disabled_asset_sources()
    return summarize_sources(
        searchable_entries(_load_manifests()), source_descriptions(), disabled_sources=disabled_sources,
    )


def search_assets(
    queries=None,
    limit: int = 20,
    source_filter=None,
    kind_filter=None,
    theme_filter=None,
    tag_filter=None,
    disabled_sources: Optional[Iterable[str]] = None,
) -> dict:
    """Run ``queries`` over the merged manifests' :func:`searchable_entries` (:func:`search_response`).

    Args:
        queries: Searches (a string is one); each is words that must all match.
        limit: Maximum matches per search, or assets listed (1-100).
        source_filter: Sources, one or more.
        kind_filter: Kinds, one or more; assets without a kind stay in.
        theme_filter: Backgrounds the asset is placed on, dark or light; assets made for both, and assets that do not say, stay in.
        tag_filter: Tags, one or more; assets without tags are left out.
        disabled_sources: Sources to leave out; None reads state.json's ``disabled_asset_sources``.

    Returns:
        The whole answer: ``{results}``, ``{listing}`` or ``{sources}`` (plus ``all_disabled``).

    Raises:
        AssetsNotInstalledError: No asset of any source is discoverable.
        ValueError: The answer is an error (a filter value is not allowed, a bad limit, more
            than MAX_QUERIES searches).
    """
    manifests = _load_manifests()
    if not manifests:
        _assets_not_installed_error()
    if disabled_sources is None:
        disabled_sources = get_disabled_asset_sources()
    response = search_response(
        searchable_entries(manifests), source_descriptions(), queries, limit=limit, source_filter=source_filter,
        kind_filter=kind_filter, theme_filter=theme_filter, tag_filter=tag_filter,
        disabled_sources=disabled_sources,
    )
    if "error" in response:
        raise ValueError(response["error"])
    return response


def _print_hint(hint: Optional[dict]) -> None:
    if hint and hint.get("next"):
        print(f"  {hint['next']}")


def print_search_results(response: dict, limit: int = 20) -> None:
    """Print a :func:`search_assets` answer to stdout in human-readable format.

    Args:
        response: Output from search_assets(): results, a listing or the sources.
        limit: Max results shown (for "and N more" message).
    """
    for result in response.get("results", []):
        print(f"# {result['query']}")
        for m in result["matches"]:
            label_parts = [m[field] for field in ("kind", "background", "type") if m.get(field)]
            name = m.get("label") or m["ref"].rsplit("/", 1)[-1]
            label = f"{name} [{'/'.join(label_parts)}]" if label_parts else name
            if m.get("tags"):
                label += f"  tags: {', '.join(m['tags'])}"
            size_str = f"  ({m['size_hint']})" if m.get("size_hint") else ""
            print(f"  {label:<60}{size_str}")
            if m.get("description"):
                print(f"    {m['description']}")
            print(f"    {m['ref']}")
        if result["total"] > limit:
            print(f"  ... and {result['total'] - limit} more")
        _print_hint(result.get("hint"))
        print()
    if "listing" in response:
        listing = response["listing"]
        print(f"# {listing['total']} assets")
        for item in listing["items"]:
            parts = [item[field] for field in ("kind", "background") if item.get(field)]
            print(f"  {item['label']} [{'/'.join(parts)}]" if parts else f"  {item['label']}")
            print(f"    {item['ref']}")
        _print_hint(listing.get("hint"))
    for row in response.get("sources", []):
        print(f"# {row['source']} ({row['owner']}, {row['count']})")
        if row.get("description"):
            print(f"  {row['description']}")
        if row.get("kinds"):
            print(f"  kinds: {', '.join(row['kinds'])}")
        if row.get("tags"):
            more = f" (+{row['more_tags']} more)" if row.get("more_tags") else ""
            print(f"  tags: {', '.join(row['tags'])}{more}")


# Backward-compatible alias
icon_search = search_assets
