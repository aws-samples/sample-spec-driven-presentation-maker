# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""The organisation pack on this machine: reading it, installing it and removing it.

The pack sdpm reads is the folder ``org_dir`` names in ``config.json`` (read in ``folder``
mode, every check), or else ``<user config>/org``. That default folder is read only when
:func:`install` wrote its marker :data:`MARKER` there, since the marker says the pack
passed every check when it was built; it is read in ``installed`` mode. A default folder
without the marker is not read, and :func:`local_state` says how to install it.

:func:`local_state` keeps one copy of the layer per process. It looks at the pack's
fingerprint at most once every :data:`RECHECK_SECONDS` (``time.monotonic``) and reads the
pack again when the fingerprint changed: the marker's ``(mtime_ns, size)`` for an
installed pack, every file's ``(path, mtime_ns, size)`` for ``org_dir``. It never raises;
what goes wrong is one of the state's ``problems``, each printed once per fingerprint on
stderr as a ``WARNING`` (unless the caller shows the problems itself). A relative
``org_dir`` is such a problem: each sdpm process runs in a working directory of its own.

:func:`install` checks and builds the zip in a staging folder of its own outside the lock,
then, holding the lock ``<user config>/.org.lock`` (a folder), swaps the built pack in with
two renames and writes the marker last. :func:`remove` renames the pack away under the same
lock and deletes it after. A swap that stopped half way is put right by the next install
or remove.
"""

from __future__ import annotations

import json
import os
import secrets
import shutil
import sys
import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator, Literal, Optional

from sdpm import config

from . import limits
from .archive import ArchiveRefused, extract_safe, is_skipped
from .builder import PackRefused, build
from .files import FolderPackFiles
from .pack import BuiltinNames, OrgLayer, builtin_names, read_pack

#: The marker :func:`install` writes last into the installed pack folder.
MARKER = ".sdpm-installed.json"
#: The install / remove lock: poll interval, how long to wait, and the age of a lock that is taken over.
LOCK_POLL_INTERVAL = 0.05
LOCK_TIMEOUT = 10.0
LOCK_STALE_AFTER = 30.0
#: Seconds after which another process's leftover staging, old or removed folder is deleted.
LEFTOVER_AGE = 3600
#: Seconds during which :func:`local_state` answers from its copy without looking at the disk.
RECHECK_SECONDS = 2.0
#: A rename Windows refuses because a file is in use: retries and the wait between them.
RENAME_RETRIES = 3
RENAME_RETRY_INTERVAL = 0.5

_FOLDER = "org"
_LOCK = ".org.lock"
_STAGING = ".org-staging-"
_OLD = ".org-old-"
_REMOVED = ".org-removed-"
_VERSION = "version.json"
_MARKER_FORMAT = 1

Mode = Literal["installed", "folder", "unmarked", "none"]


@dataclass(frozen=True)
class LocalPack:
    """What this machine has as its organisation pack.

    ``mode``: ``installed`` (installed with :func:`install`), ``folder`` (``org_dir``),
    ``unmarked`` (a default folder without the marker; not read) or ``none``. ``layer`` is
    None when nothing is read or ``pack.yaml`` cannot be read. ``installed`` is the marker.
    ``problems`` and ``notices`` are the location's ones followed by the checks' ones.
    """

    mode: Mode
    location: Path
    layer: Optional[OrgLayer] = None
    installed: Optional[dict] = None
    problems: list[str] = field(default_factory=list)
    notices: list[str] = field(default_factory=list)
    fingerprint: Optional[tuple] = None


class InstallRefused(Exception):
    """An install or remove did not happen; the pack on this machine is as it was.

    ``code`` is ``managed_elsewhere``, ``not_a_zip``, ``archive_unsafe``, ``pack_invalid``,
    ``busy``, ``storage_error`` or ``not_installed``; ``reasons`` holds one line per problem.
    """

    def __init__(self, code: str, message: str, reasons: Optional[list[str]] = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.reasons = list(reasons or [])


@dataclass
class InstallResult:
    """An installed pack: its name and version, whether it was already the installed one,
    its item counts (``styles``, ``templates``, ``themes``, ``sources``) and the checks' notices."""

    name: str
    version: str
    same: bool
    counts: dict[str, int]
    notices: list[str]


# --- reading -----------------------------------------------------------------------------

#: ``(location, configured, checked_at, state)`` of the last look at the disk.
_cache: Optional[tuple[Path, bool, float, LocalPack]] = None
#: The ``(location, fingerprint, problems)`` last printed as warnings.
_warned: Optional[tuple] = None


def local_state(warn: bool = True) -> LocalPack:
    """The organisation pack on this machine, read again only when its fingerprint changed.

    ``warn=False`` is for a caller that shows ``problems`` itself (``status``, ``doctor``):
    nothing is printed on stderr.
    """
    global _cache
    configured = config.configured_org_dir()
    location = configured or config.get_user_config_dir() / _FOLDER
    now = time.monotonic()
    previous = None
    if _cache is not None and _cache[0] == location and _cache[1] == (configured is not None):
        if now - _cache[2] < RECHECK_SECONDS:
            return _cache[3]
        previous = _cache[3]
    try:
        state = _read_folder(location, previous) if configured else _read_default(location, previous)
    except OSError as error:
        state = LocalPack("folder" if configured else "none", location,
                          problems=[f"{location}: cannot be read ({error})"])
    _cache = (location, configured is not None, now, state)
    if warn:
        _warn(state)
    return state


def local_layer() -> Optional[OrgLayer]:
    """The layer of the organisation pack on this machine, or None."""
    return local_state().layer


def _forget() -> None:
    global _cache
    _cache = None


def _warn(state: LocalPack) -> None:
    global _warned
    key = (state.location, state.fingerprint, tuple(state.problems))
    if not state.problems or key == _warned:
        return
    _warned = key
    for problem in state.problems:
        print(f"WARNING: organisation pack {state.location}: {problem}", file=sys.stderr)


def _read(location: Path, mode: Literal["installed", "folder"]) -> tuple[Optional[OrgLayer], list[str], list[str]]:
    """The layer read from ``location`` (None when ``pack.yaml`` cannot be read), its problems and notices."""
    try:
        layer = read_pack(FolderPackFiles(location), builtin_names(), mode)
    except Exception as error:  # an untrusted folder must never stop the caller
        return None, [f"{location}: could not be read ({error})"], []
    problems, notices = list(layer.result.problems), list(layer.result.notices)
    return (layer if layer.name else None), problems, notices


def _read_default(location: Path, previous: Optional[LocalPack]) -> LocalPack:
    if not location.exists():
        return LocalPack("none", location)
    marker = location / MARKER
    try:
        info = marker.stat()
    except FileNotFoundError:
        return LocalPack("unmarked", location, notices=[
            f"{location} was not installed with sdpm org install and is not read; "
            "install the pack with: sdpm org install <zip>"])
    fingerprint = (info.st_mtime_ns, info.st_size)
    if previous is not None and previous.mode == "installed" and previous.fingerprint == fingerprint:
        return previous
    try:
        installed = json.loads(marker.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        installed = None
        reason = str(error)
    else:
        reason = "is not an object"
    if not isinstance(installed, dict):
        return LocalPack("installed", location, problems=[f"{marker}: cannot be read ({reason})"],
                         fingerprint=fingerprint)
    layer, problems, notices = _read(location, "installed")
    return LocalPack("installed", location, layer, installed, problems, notices, fingerprint)


def _folder_fingerprint(root: Path) -> Optional[tuple]:
    """Every file's ``(path, mtime_ns, size)`` under ``root``, sorted; None past ``MAX_FILES``."""
    files = []
    for folder, dirnames, filenames in os.walk(root):
        relative = Path(folder).relative_to(root).as_posix()
        prefix = "" if relative == "." else relative + "/"
        dirnames[:] = sorted(d for d in dirnames if not is_skipped(prefix + d))
        for name in filenames:
            path = prefix + name
            if is_skipped(path):
                continue
            info = os.lstat(os.path.join(folder, name))
            files.append((path, info.st_mtime_ns, info.st_size))
            if len(files) > limits.MAX_FILES:
                return None
    return tuple(sorted(files))


def _read_folder(location: Path, previous: Optional[LocalPack]) -> LocalPack:
    if not location.is_absolute():
        return LocalPack("folder", location, problems=[
            f"org_dir {location} is not an absolute path; write the folder's full path in config.json"])
    if not location.is_dir():
        return LocalPack("folder", location, problems=[f"org_dir {location} is not a folder"])
    fingerprint = _folder_fingerprint(location)
    if fingerprint is None:
        return LocalPack("folder", location, problems=[
            f"{location}: holds more than {limits.MAX_FILES} files and is not read"])
    if previous is not None and previous.mode == "folder" and previous.fingerprint == fingerprint:
        return previous
    layer, problems, notices = _read(location, "folder")
    return LocalPack("folder", location, layer, None, problems, notices, fingerprint)


# --- installing and removing --------------------------------------------------------------

def install(zip_path: Path, builtin: Optional[BuiltinNames] = None) -> InstallResult:
    """Check the pack zip ``zip_path`` and make it the installed organisation pack.

    ``builtin`` defaults to this checkout's bundled names. The same pack (the same
    ``version.json`` digest) is not swapped in again: the result says ``same``.

    Raises:
        InstallRefused: the pack on this machine is unchanged.
    """
    zip_path = Path(zip_path)
    configured = config.configured_org_dir()
    if configured is not None:
        raise InstallRefused("managed_elsewhere", f"This machine reads its organisation pack from {configured} "
                             "(org_dir in config.json); remove org_dir to install a pack")
    home = config.get_user_config_dir()
    token = secrets.token_hex(8)
    staging = home / f"{_STAGING}{token}"
    old = home / f"{_OLD}{token}"
    swapped = False
    try:
        built, version, counts, notices = _stage(zip_path, staging, builtin)
        with _lock(home):
            _recover(home, keep=staging)
            same = _installed_digest(home / _FOLDER) == version["digest"]
            if not same:
                _swap(home / _FOLDER, built, old, zip_path.name, version["digest"])
                swapped = True
    finally:
        _forget()
        shutil.rmtree(staging, ignore_errors=True)
        # Only a finished swap deletes the previous pack; after a failed one, ``old`` is
        # what the next install or remove puts back.
        if swapped:
            shutil.rmtree(old, ignore_errors=True)
    return InstallResult(version["name"], version["version"], same, counts, notices)


def remove() -> None:
    """Remove the installed organisation pack (``<user config>/org``, never ``org_dir``).

    Raises:
        InstallRefused: ``not_installed``, ``busy`` or ``storage_error``.
    """
    home = config.get_user_config_dir()
    removed = [home / f"{_REMOVED}{secrets.token_hex(8)}"]
    if not home.is_dir():
        raise InstallRefused("not_installed", "No organisation pack is installed")
    try:
        with _lock(home):
            _recover(home, keep=None)
            if not (home / _FOLDER).exists():
                raise InstallRefused("not_installed", "No organisation pack is installed")
            _rename(home / _FOLDER, removed[0])
            _touch(removed[0])
            # A previous pack a failed cleanup left behind goes too, so no later
            # recovery puts it back as the installed pack.
            for old in _leftovers(home, _OLD):
                away = home / f"{_REMOVED}{secrets.token_hex(8)}"
                try:
                    os.rename(old, away)
                except OSError:
                    shutil.rmtree(old, ignore_errors=True)
                else:
                    removed.append(away)
    finally:
        _forget()
    for path in removed:
        shutil.rmtree(path, ignore_errors=True)


def _stage(zip_path: Path, staging: Path, builtin: Optional[BuiltinNames]):
    """Unpack and build the pack in ``staging``: the built folder, ``version.json``, counts, notices."""
    try:
        staging.mkdir(parents=True)
    except OSError as error:
        raise InstallRefused("storage_error", f"The organisation pack could not be unpacked: {error}") from None
    try:
        root = extract_safe(zip_path, staging / "src")
    except ArchiveRefused as refused:
        raise InstallRefused(refused.code, f"{zip_path.name}: the zip was not unpacked", refused.reasons) from None
    except OSError as error:
        raise InstallRefused("not_a_zip", f"{zip_path.name}: the zip was not unpacked",
                             [f"{zip_path.name}: cannot be read ({error})"]) from None
    built = staging / "pack"
    try:
        result = build(root, built, builtin)
        version = json.loads((built / _VERSION).read_text(encoding="utf-8"))
    except PackRefused as refused:
        count = len(refused.result.problems)
        raise InstallRefused("pack_invalid", f"{zip_path.name}: {count} problem{'s' if count != 1 else ''}; "
                             "nothing was installed", refused.result.problems) from None
    except OSError as error:
        raise InstallRefused("storage_error", f"The organisation pack could not be built: {error}") from None
    shutil.rmtree(staging / "src", ignore_errors=True)
    counts = {
        "styles": len(list((built / "styles").glob("*.html"))),
        "templates": len(list((built / "templates").glob("*.pptx"))),
        "themes": len(list((built / "themes").glob("*.json"))),
        "sources": len([p for p in (built / "assets").glob("*") if p.is_dir()]),
    }
    return built, version, counts, list(result.notices)


@contextmanager
def _lock(home: Path) -> Iterator[None]:
    """Hold ``<home>/.org.lock`` (an mkdir lock); a lock older than LOCK_STALE_AFTER is taken over."""
    lock = home / _LOCK
    deadline = time.monotonic() + LOCK_TIMEOUT
    while True:
        try:
            os.mkdir(lock)
            break
        except FileExistsError:
            try:
                if time.time() - lock.stat().st_mtime > LOCK_STALE_AFTER:
                    os.rmdir(lock)
                    continue
            except OSError:
                pass
        except OSError as error:
            raise InstallRefused("storage_error", f"The organisation pack lock could not be taken: {error}") from None
        if time.monotonic() >= deadline:
            raise InstallRefused("busy", "Another install or removal of the organisation pack is running; try again")
        time.sleep(LOCK_POLL_INTERVAL)
    try:
        yield
    finally:
        try:
            os.rmdir(lock)
        except OSError:
            pass


def _leftovers(home: Path, prefix: str) -> list[Path]:
    try:
        return [p for p in home.iterdir() if p.name.startswith(prefix) and p.is_dir()]
    except OSError:
        return []


def _age(path: Path) -> float:
    try:
        return time.time() - path.stat().st_mtime
    except OSError:
        return 0.0


def _recover(home: Path, keep: Optional[Path]) -> None:
    """Put back a pack a stopped swap left renamed away, and delete leftovers older than LEFTOVER_AGE."""
    org = home / _FOLDER
    if not org.exists():
        olds = sorted(_leftovers(home, _OLD), key=_age)
        if olds:
            try:
                os.rename(olds[0], org)
            except OSError as error:
                print(f"ERROR: organisation pack: could not put {olds[0]} back as {org}: {error}", file=sys.stderr)
    for prefix in (_OLD, _REMOVED, _STAGING):
        if prefix == _OLD and not org.exists():
            continue
        for path in _leftovers(home, prefix):
            if path != keep and _age(path) > LEFTOVER_AGE:
                shutil.rmtree(path, ignore_errors=True)


def _installed_digest(org: Path) -> Optional[str]:
    try:
        marker = json.loads((org / MARKER).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return marker.get("digest") if isinstance(marker, dict) else None


def _touch(path: Path) -> None:
    """Date a folder just renamed away now, so the LEFTOVER_AGE rule counts from the rename."""
    try:
        os.utime(path)
    except OSError:
        pass


def _rename(src: Path, dst: Path) -> None:
    for attempt in range(RENAME_RETRIES + 1):
        try:
            os.rename(src, dst)
            return
        except PermissionError as error:
            if sys.platform != "win32":
                raise _storage_error(src, dst, error) from None
            if attempt == RENAME_RETRIES:
                raise InstallRefused("busy", "A file of the organisation pack is in use; close it and try again") from None
            time.sleep(RENAME_RETRY_INTERVAL)
        except OSError as error:
            raise _storage_error(src, dst, error) from None


def _storage_error(src: Path, dst: Path, error: OSError) -> InstallRefused:
    print(f"ERROR: organisation pack: could not rename {src} to {dst}: {error}", file=sys.stderr)
    return InstallRefused("storage_error", f"The organisation pack could not be swapped in: {error}")


def _put_back(src: Path, dst: Path) -> None:
    try:
        os.rename(src, dst)
    except OSError as error:
        print(f"ERROR: organisation pack: could not put {src} back as {dst}: {error}", file=sys.stderr)


def _swap(org: Path, built: Path, old: Path, source: str, digest: str) -> None:
    """``org`` → ``old``, ``built`` → ``org``, then the marker; undone on a failure."""
    moved = org.exists()
    if moved:
        _rename(org, old)
        _touch(old)
    try:
        _rename(built, org)
    except InstallRefused:
        if moved:
            _put_back(old, org)
        raise
    marker = {"format": _MARKER_FORMAT, "installedAt": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
              "from": source, "digest": digest}
    temporary = org / f"{MARKER}.tmp-{secrets.token_hex(8)}"
    try:
        temporary.write_text(json.dumps(marker, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        os.replace(temporary, org / MARKER)
    except OSError as error:
        print(f"ERROR: organisation pack: could not write {org / MARKER}: {error}", file=sys.stderr)
        _put_back(org, built)
        if moved:
            _put_back(old, org)
        raise InstallRefused("storage_error", f"The organisation pack could not be installed: {error}") from None
