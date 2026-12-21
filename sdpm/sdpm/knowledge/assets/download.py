# SPDX-License-Identifier: MIT-0
"""Install the official asset catalogs into an SDPM asset directory.

This module only launches installs; each vendor's rules live in ``importers`` (imported lazily,
so the generic asset modules never load them).
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import threading
import time
from pathlib import Path
from typing import Literal, Optional

from sdpm.config import assets_install_dir

from .manifest import FORMAT_V2
from .rules import BUILTIN_SOURCES

SUPPORTED_SOURCES = BUILTIN_SOURCES


def install_assets(sources: list[str], dest: Path | None = None) -> dict:
    """Install official asset catalogs and return per-source results.

    Args:
        sources: Source names to install, from :data:`SUPPORTED_SOURCES`.
        dest: Base assets directory. Defaults to :func:`assets_install_dir`.
    """
    normalized = list(dict.fromkeys(source.strip().lower() for source in sources if source.strip()))
    unsupported = [source for source in normalized if source not in SUPPORTED_SOURCES]
    if unsupported:
        choices = ", ".join(SUPPORTED_SOURCES)
        raise ValueError(f"Unsupported asset source(s): {', '.join(unsupported)}. Choose from: {choices}")
    if not normalized:
        raise ValueError("At least one asset source is required")

    from .importers import aws, lucide, material

    base = Path(dest).expanduser() if dest is not None else assets_install_dir()
    installers = {"aws": aws.install, "material": material.install, "lucide": lucide.install}
    results = [installers[source](base / source) for source in normalized]
    return {"destination": str(base), "sources": results}


#: The background install's owner touches the lock this often (seconds) ...
INSTALL_LOCK_HEARTBEAT = 30
#: ... and a lock untouched for longer than this (seconds) is left over from a process that ended.
INSTALL_LOCK_STALE_AFTER = 120
_INSTALL_LOCK = ".install.lock"

_background: dict = {"state": "idle", "error": None, "thread": None, "waiter": None}
_background_lock = threading.Lock()


def _lock_path() -> Path:
    return assets_install_dir() / _INSTALL_LOCK


def _lock_is_fresh(lock: Path) -> bool:
    """True when another process holds ``lock`` and touched it within INSTALL_LOCK_STALE_AFTER."""
    try:
        mtime = lock.stat().st_mtime
    except OSError:
        return False
    return time.time() - mtime <= INSTALL_LOCK_STALE_AFTER


def install_status() -> dict:
    """State of the background installation: idle | running | done | failed.

    ``running`` also when another process holds a fresh install lock.
    """
    if _background["state"] != "running" and _lock_is_fresh(_lock_path()):
        return {"state": "running", "error": None}
    return {"state": _background["state"], "error": _background["error"]}


def _outdated_sources(sources=SUPPORTED_SOURCES) -> list[str]:
    """Installed catalogs among ``sources`` that are not the current importer's output.

    Outdated: unreadable, not ``sdpm-assets/2``, or ``attrs.sdpm.importer`` other than the
    importer's ``IMPORTER_VERSION``. A source without a manifest is skipped.
    """
    from .importers import aws, lucide, material

    versions = {"aws": aws.IMPORTER_VERSION, "material": material.IMPORTER_VERSION,
                "lucide": lucide.IMPORTER_VERSION}
    base = assets_install_dir()
    outdated = []
    for source in sources:
        path = base / source / "manifest.json"
        if not path.exists():
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            outdated.append(source)
            continue
        if not isinstance(data, dict) or data.get("format") != FORMAT_V2:
            outdated.append(source)
            continue
        attrs = data.get("attrs")
        record = attrs.get("sdpm") if isinstance(attrs, dict) else None
        importer = record.get("importer") if isinstance(record, dict) else None
        if importer != versions.get(source):
            outdated.append(source)
    return outdated


def _missing_sources(sources=SUPPORTED_SOURCES) -> list[str]:
    """Built-in sources among ``sources`` without a manifest, when at least one of them has one (else []).

    A new built-in source joins an install that has the others; an install without any is left
    to the first-install rule (``_try_start``).
    """
    base = assets_install_dir()
    missing = [source for source in sources if not (base / source / "manifest.json").exists()]
    return missing if len(missing) < len(sources) else []


def _take_lock() -> Optional[Path]:
    """The install lock if this process got it, else None (fresh lock held elsewhere, or an error)."""
    lock = _lock_path()
    try:
        lock.parent.mkdir(parents=True, exist_ok=True)
        try:
            os.mkdir(lock)
            return lock
        except FileExistsError:
            if _lock_is_fresh(lock):
                return None
        try:
            os.rmdir(lock)  # left over from a process that ended
        except FileNotFoundError:
            pass
        os.mkdir(lock)
        return lock
    except FileExistsError:
        return None
    except OSError as error:
        print(f"WARNING: asset install lock: {error}", file=sys.stderr)
        return None


def _heartbeat(lock: Path, stop: threading.Event) -> None:
    while not stop.wait(INSTALL_LOCK_HEARTBEAT):
        try:
            os.utime(lock)
        except OSError as error:
            print(f"WARNING: asset install lock: {error}", file=sys.stderr)
            return


def _try_start(sources=SUPPORTED_SOURCES) -> Literal["started", "locked", "not_needed"]:
    """Start the background install of what ``sources`` need, if anything and if the lock is free.

    A missing catalog installs every source; otherwise the outdated ones are re-installed, and
    the missing ones when another built-in source is installed (``_missing_sources``).
    """
    from sdpm.knowledge.assets import catalog_installed, invalidate_manifest_cache

    with _background_lock:
        if _background["state"] == "running":
            return "locked"
        if not catalog_installed():
            todo = list(sources)
        else:
            pending = set(_outdated_sources(sources)) | set(_missing_sources(sources))
            todo = [source for source in sources if source in pending]
        if not todo:
            return "not_needed"
        lock = _take_lock()
        if lock is None:
            return "locked"
        _background["state"] = "running"
        _background["error"] = None
        stop = threading.Event()

        def _run() -> None:
            try:
                install_assets(todo)
                invalidate_manifest_cache()
                _background["state"] = "done"
            except Exception as error:  # noqa: BLE001 - reported through install_status
                _background["error"] = str(error)
                _background["state"] = "failed"
                print(f"Asset installation failed: {error}", file=sys.stderr)
            finally:
                stop.set()
                try:
                    os.rmdir(lock)
                except FileNotFoundError:
                    pass

        thread = threading.Thread(target=_run, name="sdpm-install-assets", daemon=True)
        _background["thread"] = thread
        threading.Thread(target=_heartbeat, args=(lock, stop), name="sdpm-install-assets-heartbeat",
                         daemon=True).start()
        thread.start()
    return "started"


def _wait_for_lock() -> None:
    """Retry every INSTALL_LOCK_HEARTBEAT seconds until this process starts the install or none is needed."""
    from sdpm.knowledge.assets import invalidate_manifest_cache

    while True:
        time.sleep(INSTALL_LOCK_HEARTBEAT)
        if _background["state"] == "running":
            return
        invalidate_manifest_cache()
        if _try_start() != "locked":
            return


def _start_waiter() -> None:
    with _background_lock:
        waiter = _background.get("waiter")
        if waiter is not None and waiter.is_alive():
            return
        waiter = threading.Thread(target=_wait_for_lock, name="sdpm-install-assets-waiter", daemon=True)
        _background["waiter"] = waiter
        waiter.start()


def ensure_assets_installed_async() -> bool:
    """Install the official catalogs in a background thread if none is present, one is outdated,
    or a built-in one is missing while another is installed.

    Assets the Web UI manages (kind ``user``) do not count as a catalog; extra_sources and
    hand-placed sources do (see ``catalog_installed``). An installed catalog that is not the
    current importer's output (unreadable, not ``sdpm-assets/2``, or another
    ``attrs.sdpm.importer`` version) is re-installed. A built-in source without a manifest is
    installed when another built-in source has one, so a new built-in source reaches existing
    installs; with none of them installed (extra_sources only) nothing starts.

    Called by long-lived hosts at startup so that a clone-free setup needs no
    separate install step. Returns True when an installation was started. Local servers start
    in numbers, so the install takes ``.install.lock`` in :func:`assets_install_dir` first; a
    process that finds a fresh lock starts nothing and keeps one waiter thread that retries
    until the owner is done (or its lock goes stale). Never raises — a failure is recorded in
    :func:`install_status` and the host keeps serving; ``search_assets`` reports the state to
    the agent.
    """
    result = _try_start()
    if result == "locked" and _background["state"] != "running":
        _start_waiter()
    return result == "started"


def _parse_sources(value: str) -> list[str]:
    return [source.strip() for source in value.split(",") if source.strip()]


def main(argv: list[str] | None = None) -> None:
    """CLI entry point for installing one or more asset catalogs."""
    parser = argparse.ArgumentParser(description="Install official asset catalogs for SDPM.")
    parser.add_argument(
        "--sources",
        default=",".join(SUPPORTED_SOURCES),
        help=f"Comma-separated sources to install (default: {','.join(SUPPORTED_SOURCES)})",
    )
    args = parser.parse_args(argv)
    try:
        install_assets(_parse_sources(args.sources))
    except ValueError as error:
        parser.error(str(error))


def source_main(source: str, argv: list[str] | None = None) -> None:
    """Compatibility CLI used by the historical per-source scripts."""
    parser = argparse.ArgumentParser(description=f"Install the {source} asset catalog for SDPM.")
    parser.add_argument("--if-outdated", action="store_true",
                        help="install only when the catalog is missing or not the current importer's output")
    args = parser.parse_args(argv)
    manifest = assets_install_dir() / source / "manifest.json"
    if args.if_outdated and manifest.exists() and source not in _outdated_sources([source]):
        return
    install_assets([source])


if __name__ == "__main__":
    # `python -m` on this module has never installed a catalog. Launchers from before the
    # refresh step run it as a step of `sdpm update`, after the pull, so it is where they
    # reach the new code: the bridge finishes their update (see sdpm._launcher_bridge).
    from sdpm._launcher_bridge import run as _finish_old_launcher_update

    _finish_old_launcher_update()
