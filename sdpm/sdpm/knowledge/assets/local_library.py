# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

"""The local user asset library: what the Local Web UI reads and writes.

User sources live in ``get_user_config_dir()/assets/<source>/`` (``manifest.json`` with
``managedBy: "sdpm"`` plus the files). Only this module writes them. Each write takes the
source's ``.lock`` directory, re-reads the manifest, writes the file and then the manifest
(always ``sdpm-assets/2``, a Phase 1 v1 manifest included) through a temp file and
``os.replace``. Heavy work (reading and inspecting the uploads) runs before the lock is taken.
A managed manifest this version cannot read, or cannot write back, is never written.

Built-in, organisation and external sources (``extra_sources``, hand-placed ones) are read-only here.
``state.json`` (``disabled_asset_sources``) is never written: the Local Web UI's route does
that, using ``source_emptied`` from the delete functions.
"""

from __future__ import annotations

import json
import os
import re
import tempfile
import time
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional
from urllib.parse import quote

from sdpm.knowledge import assets as catalog
from sdpm.knowledge import layers

from .manifest import (
    SDPM_NS,
    ParsedManifest,
    build_entries,
    check_background,
    check_kind,
    dump_manifest,
    parse_manifest,
    web_item,
)
from .rules import (
    EXTENSIONS,
    SOURCE_NAME_RE,
    AssetRejected,
    check_asset_name,
    check_source_name,
    normalize_aliases,
    normalize_description,
    normalize_tags,
    rules_payload,
)
from .validation import inspect_asset
from .views import asset_view

#: Lock timing (seconds). Module constants so tests can shrink them.
LOCK_POLL_INTERVAL = 0.05
LOCK_TIMEOUT = 10.0
LOCK_STALE_AFTER = 30.0

_UPLOAD_ID_RE = re.compile(r"^[0-9a-f]{32}$")
#: The temp file of an interrupted file write in ``_register_one``: ``<name>.<ext>.tmp-<32 hex>``.
_TMP_FILE_RE = re.compile(r"^.+\.[^.]+\.tmp-[0-9a-f]{32}$")
_LOCK_NAME = ".lock"
_MANIFEST = "manifest.json"


# ---------------------------------------------------------------------------
# Paths, catalog views
# ---------------------------------------------------------------------------

def _user_root() -> Path:
    return catalog.get_user_config_dir() / "assets"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def file_url(kind: str, source: str, file: str) -> str:
    """The Local Web UI's file route for an entry: every path segment percent-encoded."""
    segments = "/".join(quote(part, safe="") for part in file.split("/"))
    return f"/api/assets/file/{quote(kind, safe='')}/{quote(source, safe='')}/{segments}"


def entry_url(entry: dict) -> str:
    return file_url(str(entry.get("_kind") or catalog.KIND_EXTERNAL), entry["_source"], entry["file"])


def _view(entry: dict) -> dict:
    return asset_view(entry, url=entry_url(entry))


def _entries() -> list[dict]:
    catalog.invalidate_manifest_cache()
    return catalog._load_manifests()


def _overview_rows(entries: list[dict]) -> list[dict]:
    """The sources the organisation's policy leaves (:func:`catalog.source_overview`)."""
    return catalog.source_overview(
        layers.drop_hidden_assets(entries, catalog.org_policy()), catalog.source_descriptions(),
        disabled_sources=catalog.get_disabled_asset_sources(),
    )


def _holds_content(directory: Path) -> bool:
    """Whether ``directory`` has an entry that counts as content.

    Names starting with ``.`` (the lock, ``.DS_Store``, an interrupted manifest write) and
    the temp files of an interrupted file write do not count.
    """
    try:
        names = os.listdir(directory)
    except OSError:
        return False
    return any(not n.startswith(".") and not _TMP_FILE_RE.fullmatch(n) for n in names)


def _handplaced_dir(directory: Path) -> bool:
    """A user-local folder without a manifest that holds content: a hand-placed source."""
    return directory.is_dir() and not (directory / _MANIFEST).exists() and _holds_content(directory)


def _readonly_names(entries: list[dict]) -> tuple[set[str], set[str], set[str]]:
    """(built-in source names, external source names, organisation source names) of the current catalog.

    External names include the hand-placed user-local folders without a manifest. Names
    starting with ``.`` are never source names.
    """
    builtin = {e["_source"] for e in entries if e.get("_kind") == catalog.KIND_BUILTIN}
    external = {e["_source"] for e in entries if e.get("_kind") == catalog.KIND_EXTERNAL}
    org = {e["_source"] for e in entries if e.get("_kind") == catalog.KIND_ORG}
    assets_dir = catalog._assets_dir()
    if assets_dir.is_dir():
        builtin |= {d.name for d in assets_dir.iterdir() if d.is_dir() and not d.name.startswith(".")}
    root = _user_root()
    if root.is_dir():
        external |= {d.name for d in root.iterdir() if not d.name.startswith(".") and _handplaced_dir(d)}
    return builtin, external, org


def _user_source_dir(source: Any) -> Optional[Path]:
    """The directory of the existing user source ``source``, or None."""
    if not isinstance(source, str) or not SOURCE_NAME_RE.fullmatch(source):
        return None
    directory = _user_root() / source
    if not (directory / _MANIFEST).is_file():
        return None
    if catalog._user_local_dir_kind(directory) != catalog.KIND_USER:
        return None
    return directory


def _writable_dir(source: Any, entries: list[dict]) -> Path:
    """The directory of user source ``source``; read_only for built-in / external, else not_found."""
    directory = _user_source_dir(source)
    if directory is not None:
        return directory
    if any(e.get("_source") == source and e.get("_kind") != catalog.KIND_USER for e in entries):
        raise AssetRejected("read_only", f"Source '{source}' cannot be changed here")
    raise AssetRejected("not_found", f"Source '{source}' does not exist")


# ---------------------------------------------------------------------------
# Lock and manifest I/O
# ---------------------------------------------------------------------------

@contextmanager
def _source_lock(directory: Path):
    """Hold ``<directory>/.lock`` (an mkdir lock); a lock older than LOCK_STALE_AFTER is taken over."""
    lock = directory / _LOCK_NAME
    deadline = time.monotonic() + LOCK_TIMEOUT
    while True:
        try:
            os.mkdir(lock)
            break
        except FileNotFoundError:
            directory.mkdir(parents=True, exist_ok=True)
            continue
        except FileExistsError:
            try:
                if time.time() - lock.stat().st_mtime > LOCK_STALE_AFTER:
                    os.rmdir(lock)
                    continue
            except OSError:
                pass
        if time.monotonic() >= deadline:
            raise AssetRejected("busy", f"Source '{directory.name}' is busy; try again")
        time.sleep(LOCK_POLL_INTERVAL)
    try:
        yield
    finally:
        try:
            os.rmdir(lock)
        except OSError:
            pass


def _read_source_manifest(directory: Path) -> Optional[ParsedManifest]:
    """The user source's manifest (None when there is none).

    read_only when the Web UI does not manage it, manages it in a format this version
    cannot read (a newer format, an ``assets`` object without ``format``, a broken v1), or
    the reader skipped an item or dropped a value (a rewrite would erase them).
    """
    path = directory / _MANIFEST
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        return None
    except (OSError, json.JSONDecodeError, UnicodeDecodeError) as error:
        raise AssetRejected("storage_error", f"The manifest of '{directory.name}' cannot be read: {error}")
    if not isinstance(data, dict) or data.get("managedBy") != catalog.MANAGED_BY:
        raise AssetRejected("read_only", f"Source '{directory.name}' is not managed by the Web UI")
    parsed = parse_manifest(data, default_source=directory.name)
    if parsed is None:
        raise AssetRejected(
            "read_only", f"Source '{directory.name}' was written in a format this version cannot change"
        )
    if parsed.problems:
        # A rewrite from parsed.items would drop the skipped items and values.
        raise AssetRejected(
            "read_only",
            f"Source '{directory.name}' has items or values the current format cannot store "
            f"({parsed.problems[0]}); fix the manifest by hand",
        )
    return parsed


def _manifest_doc(source: str, parsed: Optional[ParsedManifest], items: dict[str, dict]) -> dict:
    """The v2 manifest of ``items``, keeping the source's description, license and kind."""
    try:
        return dump_manifest(
            source=source, items=items,
            description=parsed.description if parsed is not None else None,
            license=parsed.license if parsed is not None else None,
            kind=parsed.kind if parsed is not None else None,
            managed_by=catalog.MANAGED_BY, recolor=False,
            attrs=(parsed.attrs or None) if parsed is not None else None,
        )
    except ValueError:
        raise AssetRejected(
            "read_only",
            f"Source '{source}' has an asset key the current format cannot store; fix the manifest by hand",
        )


def _write_manifest(directory: Path, manifest: dict) -> None:
    fd, tmp = tempfile.mkstemp(dir=directory, prefix=".manifest.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(manifest, f, ensure_ascii=False, indent=2)
        os.replace(tmp, directory / _MANIFEST)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def _items(parsed: Optional[ParsedManifest]) -> dict[str, dict]:
    return dict(parsed.items) if parsed is not None else {}


def _upload_id(item: dict) -> Any:
    record = item.get("attrs", {}).get(SDPM_NS)
    return record.get("uploadId") if isinstance(record, dict) else None


def _user_entry(source: str, directory: Path, parsed: Optional[ParsedManifest], key: str, item: dict) -> dict:
    """The catalog entry of one item, as the catalog would load it."""
    one = ParsedManifest(
        version=2, source=parsed.source if parsed is not None else source, description=None, license=None,
        managed_by=catalog.MANAGED_BY, kind=parsed.kind if parsed is not None else None, recolor=False,
        items={key: item}, problems=[],
    )
    return build_entries(one, files_dir=directory, source_kind=catalog.KIND_USER, source_name=source)[0]


def _within(directory: Path, file: Any) -> Optional[Path]:
    """``directory / file`` when it stays inside ``directory``."""
    if not isinstance(file, str) or not file:
        return None
    path = (directory / file).resolve()
    return path if path.is_relative_to(directory.resolve()) else None


def _remove_if_empty(directory: Path) -> None:
    try:
        directory.rmdir()
    except OSError:
        pass


# ---------------------------------------------------------------------------
# Reads
# ---------------------------------------------------------------------------

def overview() -> dict:
    """``{sources: source_overview(...), rules: rules_payload(reserved), catalog_installed}``."""
    entries = _entries()
    builtin, external, org = _readonly_names(entries)
    return {
        "sources": _overview_rows(entries),
        "rules": rules_payload(builtin | external | org),
        "catalog_installed": catalog.catalog_installed(),
    }


def list_assets(source: str, kind: str, offset: int = 0, limit: int = 100) -> dict:
    """``{assets: [AssetView], total}`` of one existing (kind, source), sorted by label, then key.

    Shadowed and disabled sources open too; what the organisation's policy hides does not.
    """
    if isinstance(offset, bool) or not isinstance(offset, int) or offset < 0 \
            or isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
        raise AssetRejected("invalid_request", "offset must be >= 0 and limit >= 1")
    entries = _entries()
    if not any(r["source"] == source and r["kind"] == kind for r in _overview_rows(entries)):
        raise AssetRejected("not_found", f"Source '{source}' ({kind}) does not exist")
    visible = layers.drop_hidden_assets(entries, catalog.org_policy())
    matching = [e for e in visible if e.get("_source") == source and (e.get("_kind") or catalog.KIND_EXTERNAL) == kind]
    matching.sort(key=lambda e: (str(e.get("label") or ""), e["_key"]))
    return {"assets": [_view(e) for e in matching[offset:offset + limit]], "total": len(matching)}


def asset_names(source: str) -> list[str]:
    """The reference keys of user source ``source`` ([] when it does not exist)."""
    entries = _entries()
    return sorted({
        e["_key"] for e in entries
        if e.get("_source") == source and e.get("_kind") == catalog.KIND_USER
    })


def tag_summary(source: str) -> list[dict]:
    """``[{tag, count, lastUsed}]`` over user source ``source`` ([] when it does not exist)."""
    return catalog.tag_summary([
        e for e in _entries()
        if e.get("_source") == source and e.get("_kind") == catalog.KIND_USER
    ])


def source_dirs() -> dict[str, str]:
    """``{"<kind>/<source>": absolute directory}`` in load order (first wins); for the file route only."""
    dirs: dict[str, str] = {}
    for entry in _entries():
        key = f"{entry.get('_kind') or catalog.KIND_EXTERNAL}/{entry['_source']}"
        if key not in dirs:
            dirs[key] = str(Path(entry["_dir"]).expanduser().absolute())
    return dirs


def check_enable_target(source: str) -> None:
    """Raise not_found unless ``source`` is a source of the catalog (any kind)."""
    if not any(r["source"] == source for r in _overview_rows(_entries())):
        raise AssetRejected("not_found", f"Source '{source}' does not exist")


# ---------------------------------------------------------------------------
# Register
# ---------------------------------------------------------------------------

def _check_batch(items: Any) -> None:
    if not isinstance(items, list) or not items:
        raise AssetRejected("invalid_request", "items must be a non-empty list")
    seen: set[str] = set()
    for item in items:
        if not isinstance(item, dict) or not isinstance(item.get("path"), str):
            raise AssetRejected("invalid_request", "Each item needs a path")
        upload_id, ext = item.get("uploadId"), item.get("ext")
        if not isinstance(upload_id, str) or not _UPLOAD_ID_RE.fullmatch(upload_id):
            raise AssetRejected("invalid_request", "uploadId must be 32 lowercase hex digits")
        if not isinstance(ext, str) or ext.lower() not in EXTENSIONS:
            raise AssetRejected("invalid_request", "ext must be .svg, .png, .jpg or .jpeg")
        if upload_id in seen:
            raise AssetRejected("invalid_request", "An uploadId appears twice in one batch")
        seen.add(upload_id)
        check_kind(item.get("kind"))
        check_background(item.get("background"))


def _check_register_source(source: Any, entries: list[dict]) -> Path:
    builtin, external, org = _readonly_names(entries)
    directory = _user_source_dir(source)
    if directory is None and isinstance(source, str):
        # An external source, or a user-local folder with its own (hand-written or
        # unreadable) manifest or with hand-placed files and no manifest, is not ours to
        # write. A built-in name goes on to check_source_name (source_reserved).
        if source in external or (SOURCE_NAME_RE.fullmatch(source) and (
            (_user_root() / source / _MANIFEST).exists() or _handplaced_dir(_user_root() / source)
        )):
            raise AssetRejected("read_only", f"Source '{source}' cannot be changed here")
    check_source_name(source, reserved=builtin | external | org, taken=external)
    return directory if directory is not None else _user_root() / source


def _rejected(error: AssetRejected) -> dict:
    return {"status": "rejected", "code": error.code, "message": error.message}


def _register_one(source: str, directory: Path, prepared: dict) -> dict:
    """One item, inside the lock: idempotent on uploadId, never overwrites a file."""
    name, upload_id, inspected = prepared["key"], prepared["uploadId"], prepared["inspected"]
    with _source_lock(directory):
        parsed = _read_source_manifest(directory)
        items = _items(parsed)
        existing = items.get(name)
        if existing is not None:
            if _upload_id(existing) == upload_id:
                return {"status": "available", "asset": _view(_user_entry(source, directory, parsed, name, existing))}
            raise AssetRejected("name_taken", f"'{source}/{name}' already exists")
        target = directory / f"{name}{inspected.ext}"
        if target.exists():
            raise AssetRejected("name_taken", f"A file named '{target.name}' already exists in '{source}'")
        now = _now()
        record = {
            "format": inspected.format, "width": inspected.width, "height": inspected.height,
            "bytes": len(inspected.data), "sanitized": inspected.sanitized, "uploadId": upload_id,
            "createdAt": now, "updatedAt": now,
        }
        item = web_item(
            ext=inspected.ext, key=name, tags=prepared["tags"], description=prepared["description"],
            kind=prepared["kind"], background=prepared["background"], aspect_ratio=inspected.aspect_ratio,
            sdpm={k: v for k, v in record.items() if v is not None}, aliases=prepared["aliases"],
        )
        items[name] = item
        manifest = _manifest_doc(source, parsed, items)  # before any file is written
        tmp = directory / f"{target.name}.tmp-{uuid.uuid4().hex}"
        try:
            tmp.write_bytes(inspected.data)
            os.replace(tmp, target)
        except OSError as error:
            tmp.unlink(missing_ok=True)
            raise AssetRejected("storage_error", f"The file cannot be written: {error}")
        try:
            _write_manifest(directory, manifest)
        except OSError as error:
            target.unlink(missing_ok=True)
            raise AssetRejected("storage_error", f"The manifest cannot be written: {error}")
    return {"status": "available", "asset": _view(_user_entry(source, directory, parsed, name, item))}


def register(source: str, items: list[dict]) -> list[dict]:
    """Store uploaded files in user source ``source`` (created when missing).

    ``items``: ``[{path, uploadId, ext, key, aliases?, tags, description, kind?, background?}]``
    (``key`` is the reference key; ``aliases`` the names people search for, the first being the
    label shown). A malformed batch (uploadId, ext, a repeated uploadId,
    a kind or background outside the rules) or a source that cannot take new assets raises
    AssetRejected for the whole batch. Otherwise one result per item, in input order:
    ``{status: "available", asset}`` or ``{status: "rejected", code, message}``.
    """
    _check_batch(items)
    entries = _entries()
    directory = _check_register_source(source, entries)

    results: list[Optional[dict]] = [None] * len(items)
    prepared: list[tuple[int, dict]] = []
    names: set[str] = set()
    # Everything heavy happens here, before any lock is taken.
    for index, item in enumerate(items):
        try:
            key = item.get("key")
            check_asset_name(key)
            if key in names:
                raise AssetRejected("name_taken", f"'{key}' appears twice in this import")
            names.add(key)
            aliases = normalize_aliases(item.get("aliases"), key=key)
            tags = normalize_tags(item.get("tags"))
            description = normalize_description(item.get("description"))
            try:
                data = Path(item["path"]).read_bytes()
            except OSError as error:
                raise AssetRejected("storage_error", f"The uploaded file cannot be read: {error}")
            inspected = inspect_asset(data, f"source{item['ext'].lower()}")
        except AssetRejected as error:
            results[index] = _rejected(error)
            continue
        prepared.append((index, {
            "key": key, "aliases": aliases, "uploadId": item["uploadId"], "tags": tags,
            "description": description, "inspected": inspected,
            "kind": check_kind(item.get("kind")), "background": check_background(item.get("background")),
        }))

    if prepared:
        directory.mkdir(parents=True, exist_ok=True)
    for index, entry in prepared:
        try:
            results[index] = _register_one(source, directory, entry)
        except AssetRejected as error:
            results[index] = _rejected(error)
    catalog.invalidate_manifest_cache()
    return [r for r in results if r is not None]


# ---------------------------------------------------------------------------
# Update and delete
# ---------------------------------------------------------------------------

def update(source: str, key: str, *, new_key: Optional[str] = None, tags: Any = None,
           description: Any = None, kind: Any = None, background: Any = None) -> dict:
    """Rename an asset of a user source and / or change its tags, description, kind and background.

    ``None`` leaves a value as it is; ``""`` clears ``kind`` / ``background``. The AssetView.
    """
    if all(v is None for v in (new_key, tags, description, kind, background)):
        raise AssetRejected("invalid_request", "Nothing to change")
    directory = _writable_dir(source, _entries())
    if new_key is not None:
        check_asset_name(new_key)
    new_tags = normalize_tags(tags) if tags is not None else None
    new_description = normalize_description(description) if description is not None else None
    new_kind = check_kind(kind) if kind is not None else None
    new_background = check_background(background) if background is not None else None

    with _source_lock(directory):
        parsed = _read_source_manifest(directory)
        items = _items(parsed)
        old = items.get(key)
        if old is None:
            raise AssetRejected("not_found", f"'{source}/{key}' does not exist")
        item = dict(old)
        current = key
        move: Optional[tuple[Path, Path]] = None
        if new_key is not None and new_key != key:
            ext = Path(item["file"]).suffix
            old_path, new_path = _within(directory, item["file"]), directory / f"{new_key}{ext}"
            if new_key in items or new_path.exists():
                raise AssetRejected("name_taken", f"'{source}/{new_key}' already exists")
            if old_path is None:
                raise AssetRejected("storage_error", f"'{source}/{key}' has an invalid file path")
            move = (old_path, new_path)
            item["file"] = new_path.name
            current = new_key
        if new_tags is not None:
            item["tags"] = new_tags
        if new_description is not None:
            item["description"] = new_description
        for field, given, value in (("kind", kind, new_kind), ("background", background, new_background)):
            if given is None:
                continue
            if value:
                item[field] = value
            else:
                item.pop(field, None)
        attrs = dict(item.get("attrs") or {})
        record = attrs.get(SDPM_NS)
        attrs[SDPM_NS] = {**(record if isinstance(record, dict) else {}), "updatedAt": _now()}
        item["attrs"] = attrs
        items = {(current if k == key else k): (item if k == key else v) for k, v in items.items()}
        manifest = _manifest_doc(source, parsed, items)  # before the file moves
        if move is not None:
            try:
                os.replace(*move)
            except OSError as error:
                raise AssetRejected("storage_error", f"The file cannot be renamed: {error}")
        try:
            _write_manifest(directory, manifest)
        except OSError as error:
            if move is not None:
                try:
                    os.replace(move[1], move[0])
                except OSError:
                    pass
            raise AssetRejected("storage_error", f"The manifest cannot be written: {error}")
    catalog.invalidate_manifest_cache()
    return _view(_user_entry(source, directory, parsed, current, item))


def delete_asset(source: str, key: str) -> dict:
    """Delete one asset of a user source: ``{source_emptied}`` (True when it was the last one)."""
    directory = _writable_dir(source, _entries())
    with _source_lock(directory):
        parsed = _read_source_manifest(directory)
        items = _items(parsed)
        item = items.pop(key, None)
        if item is None:
            raise AssetRejected("not_found", f"'{source}/{key}' does not exist")
        path = _within(directory, item.get("file"))
        manifest = _manifest_doc(source, parsed, items) if items else None
        try:
            if manifest is not None:
                _write_manifest(directory, manifest)
            else:
                (directory / _MANIFEST).unlink(missing_ok=True)
            if path is not None:
                path.unlink(missing_ok=True)
        except OSError as error:
            raise AssetRejected("storage_error", f"The asset cannot be deleted: {error}")
        emptied = not items
    if emptied:
        _remove_if_empty(directory)
    catalog.invalidate_manifest_cache()
    return {"source_emptied": emptied}


def delete_source(source: str) -> dict:
    """Delete a user source's listed files and its manifest: ``{count, source_emptied: True}``.

    Files the manifest does not list stay; the directory goes only when it is empty.
    """
    directory = _writable_dir(source, _entries())
    with _source_lock(directory):
        listed = list(_items(_read_source_manifest(directory)).values())
        try:
            for item in listed:
                path = _within(directory, item.get("file"))
                if path is not None:
                    path.unlink(missing_ok=True)
            (directory / _MANIFEST).unlink(missing_ok=True)
        except OSError as error:
            raise AssetRejected("storage_error", f"The source cannot be deleted: {error}")
    _remove_if_empty(directory)
    catalog.invalidate_manifest_cache()
    return {"count": len(listed), "source_emptied": True}
