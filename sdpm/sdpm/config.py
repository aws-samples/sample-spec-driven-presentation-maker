# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

"""Centralized config loader and user-local directory resolution for sdpm."""

import json
import os
import sys
import tempfile
from pathlib import Path
from typing import Optional

# Path anchors for the skill distribution (package dir = sdpm/, root = its parent).
# All bundled-data lookups must go through these so that moving modules inside
# the package never silently changes what they point at.
# SDPM_SKILL_ROOT overrides the root for installs where the package is
# separated from its bundled data (e.g. pip-installed engine in a container
# with references/ and templates/ copied elsewhere).
PACKAGE_DIR = Path(__file__).resolve().parent
_skill_root_env = os.environ.get("SDPM_SKILL_ROOT")
SKILL_ROOT = Path(_skill_root_env).expanduser() if _skill_root_env else PACKAGE_DIR.parent
ASSETS_DIR = SKILL_ROOT / "assets"
REFERENCES_DIR = SKILL_ROOT / "references"
TEMPLATES_DIR = SKILL_ROOT / "templates"
VENDOR_DIR = SKILL_ROOT / "vendor"
SCRIPTS_DIR = SKILL_ROOT / "scripts"
CACHE_DIR = SKILL_ROOT / ".cache"

_DEFAULTS = {
    "output_dir": "~/Documents/SDPM-Presentations",
    "extra_sources": [],
}

_cache: Optional[dict] = None


def get_user_config_dir() -> Path:
    """Return platform-appropriate user config directory for sdpm.

    - Windows: %APPDATA%/sdpm (default: ~/AppData/Roaming/sdpm)
    - macOS/Linux: $XDG_CONFIG_HOME/sdpm (default: ~/.config/sdpm)

    This function always reads the current environment (no caching) so that
    tests can override via monkeypatch.setenv.
    """
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    return base / "sdpm"


def assets_install_dir() -> Path:
    """Writable base directory for downloaded asset catalogs (the checkout's assets/)."""
    return ASSETS_DIR


def _get_resource_dirs(env_var: Optional[str], subdir: str, bundled: Path) -> list[Path]:
    """Return ordered list of directories for a resource type.

    Search order (first match wins):
      1. $env_var — os.pathsep-separated list (same semantics as PATH)
         On Windows ';', on Unix ':'
      2. get_user_config_dir()/{subdir}/
      3. bundled (package-shipped directory)

    Common pattern shared by templates and styles. Assets use a 4-layer
    structure (extra_sources → user-local → built-in → legacy) and do not
    use this helper.

    Args:
        env_var: Environment variable name to check for override paths.
                 Pass None to skip environment variable lookup.
        subdir: Subdirectory name under get_user_config_dir() (e.g. "templates").
        bundled: Package-shipped fallback directory.

    Returns:
        Ordered list of directories to search.
    """
    dirs: list[Path] = []
    if env_var:
        val = os.environ.get(env_var)
        if val:
            dirs.extend(Path(p).expanduser() for p in val.split(os.pathsep) if p)
    dirs.append(get_user_config_dir() / subdir)
    dirs.append(bundled)
    return dirs


def invalidate_cache() -> None:
    """Clear config cache so next get_config() reloads from disk.

    Call when user may have edited ~/.config/sdpm/config.json at runtime
    (e.g., MCP Local tool invocations where the process is long-lived).
    """
    global _cache
    _cache = None


def get_config() -> dict:
    """Load and cache config. Returns defaults merged with user-local overrides.

    Merge strategy: _DEFAULTS <- get_user_config_dir()/config.json (key-wise).
    Package-internal config.json is NOT read (it was never shipped and
    would be lost on pip upgrade).
    """
    global _cache
    if _cache is not None:
        return _cache
    merged = dict(_DEFAULTS)
    user_path = get_user_config_dir() / "config.json"
    if user_path.exists():
        with open(user_path) as f:
            merged.update(json.load(f))
    _cache = merged
    return _cache


def get_output_dir() -> Path:
    """Resolved output base directory with tilde expansion; an empty value means the default."""
    return Path(get_config()["output_dir"] or _DEFAULTS["output_dir"]).expanduser()


def get_extra_sources() -> list[dict]:
    """Extra asset sources list."""
    return get_config().get("extra_sources", [])


def configured_org_dir() -> Optional[Path]:
    """The organisation pack folder ``config.json`` names in ``org_dir`` (``~`` expanded), or None.

    ``org_dir`` is for a pack folder the user keeps themselves (a git working copy, say);
    an empty string counts as not set.
    """
    value = get_config().get("org_dir")
    if isinstance(value, str) and value:
        return Path(value).expanduser()
    return None


def get_org_dir() -> Path:
    """The organisation pack folder sdpm reads.

    ``org_dir`` from ``config.json`` when set (see :func:`configured_org_dir`), else
    ``get_user_config_dir() / "org"``, where ``sdpm org install`` puts the pack.
    """
    return configured_org_dir() or get_user_config_dir() / "org"


# ── State (app-managed, separate from user-editable config) ──


def get_state() -> dict:
    """Load app state from state.json. Returns empty dict if missing.

    state.json stores app-managed data (hidden built-ins, etc.) separately
    from config.json which is user-editable settings.
    """
    state_path = get_user_config_dir() / "state.json"
    if state_path.exists():
        with open(state_path) as f:
            return json.load(f)
    return {}


def update_state(key: str, value: object) -> None:
    """Update a single key in state.json (read-modify-write).

    Creates the file and parent directory if they don't exist.
    """
    config_dir = get_user_config_dir()
    config_dir.mkdir(parents=True, exist_ok=True)
    state_path = config_dir / "state.json"
    state = {}
    if state_path.exists():
        with open(state_path) as f:
            state = json.load(f)
    state[key] = value
    _write_state(state_path, state)


def _write_state(state_path: Path, state: dict) -> None:
    """Write state.json atomically: a temp file in the same directory, then os.replace.

    The local MCP server and the local Web UI share this file, so a reader must never
    see it half written.
    """
    fd, tmp = tempfile.mkstemp(dir=state_path.parent, prefix=".state.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w") as f:
            json.dump(state, f, ensure_ascii=False, indent=2)
        os.replace(tmp, state_path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


# Legacy (<= 0.17): builtin notes lived in the analysis cache entry
# template_metadata["builtin:<name>"].description. The Web UI mirrors this
# migration in web-ui/src/lib/local/sdpmPaths.ts (getBuiltinTemplateNotes).
def get_hidden_builtins(kind: str) -> list[str]:
    """Names of the built-in ``kind`` ("styles" | "templates") the user has hidden.

    Stored in state.json under ``hidden_builtins`` (``{"styles": [...], "templates": [...]}``),
    the local counterpart of the cloud's ``HIDDEN_BUILTINS`` item. The Web UI writes it.
    """
    record = get_state().get("hidden_builtins") or {}
    names = record.get(kind) if isinstance(record, dict) else None
    return [n for n in names if isinstance(n, str)] if isinstance(names, list) else []


def get_disabled_asset_sources() -> list[str]:
    """Names of the asset sources the user has turned off for search.

    Stored in state.json under ``disabled_asset_sources``, the local counterpart of the
    cloud's ``HIDDEN_BUILTINS.disabledAssetSources``. Only the Web UI writes it.
    """
    names = get_state().get("disabled_asset_sources")
    return [n for n in names if isinstance(n, str)] if isinstance(names, list) else []


_LEGACY_BUILTIN_PREFIX = "builtin:"


def get_builtin_template_notes() -> dict[str, str]:
    """Per-user notes on builtin templates: ``{template name: note}``.

    Stored in state.json under ``builtin_template_notes``, apart from the
    regenerable analysis cache — the local counterpart of the cloud's
    ``BUILTIN_NOTE#<name>`` items. Notes still in the legacy location are moved
    here on first read (best effort: a read-only config dir keeps them readable
    without the rewrite).

    A legacy note wins over one already in the new section: once a note has been
    moved, only a <= 0.17 install (sharing this state.json) writes the legacy
    location again, so a note found there is the newer edit.
    """
    state = get_state()
    notes = dict(state.get("builtin_template_notes") or {})
    metadata = state.get("template_metadata") or {}
    migrated = False
    for key, entry in metadata.items():
        if not key.startswith(_LEGACY_BUILTIN_PREFIX) or not isinstance(entry, dict) or "description" not in entry:
            continue
        note = entry.pop("description")
        name = key[len(_LEGACY_BUILTIN_PREFIX):]
        if isinstance(note, str) and note.strip():
            notes[name] = note.strip()
        migrated = True
    if migrated:
        state["builtin_template_notes"] = notes
        state["template_metadata"] = metadata
        try:
            _write_state(get_user_config_dir() / "state.json", state)
        except OSError:
            pass
    return notes
