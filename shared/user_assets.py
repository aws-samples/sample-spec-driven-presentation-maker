# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""The user's own assets and the built-in asset catalog in the cloud (S3 + DynamoDB).

Security: AWS manages infrastructure security. You manage access control,
data classification, and IAM policies. See SECURITY.md for details.

Shared by the REST API Lambda (api/index.py) and the MCP Runtime (servers/remote).
Like :mod:`shared.user_library`, every function takes the boto3 S3 client / DynamoDB
Table it works on. DynamoDB keys come from :mod:`shared.schema`; the S3 layout is
defined here. Naming, metadata and entry shapes come from :mod:`sdpm.knowledge.assets`.

S3 layout:
  pptx bucket      uploads/{sub}/{uploadId}/source{ext}        (staging, presigned PUT)
                   user-assets/{sub}/{source}/{assetId}{ext}   (inspected asset bodies)
  resource bucket  assets/{source}/manifest.json + files      (built-in catalog)

Every user read and write is keyed by the caller's ``sub``; nothing here takes a key
from a request.
"""

import json
import logging
import time
import uuid
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any, Callable, Iterable, Optional

from shared import schema

from sdpm.knowledge.assets import (
    KIND_BUILTIN,
    KIND_USER,
    MANAGED_BY,
    _check_recolor_protected,
    _strip_ext,
    manifest_items,
)
from sdpm.knowledge.assets.rules import ASSET_NAME_RE, RESERVED_SOURCES, SOURCE_NAME_RE, manifest_entry
from sdpm.knowledge.assets.views import asset_view as _asset_view
from sdpm.knowledge.assets.views import plain_number

logger = logging.getLogger(__name__)

ASSETS_PREFIX = "assets/"
USER_ASSETS_PREFIX = "user-assets/"
UPLOADS_PREFIX = "uploads/"
DISABLED_KIND = "disabledAssetSources"

_CATALOG_TTL = 3600.0
# resource bucket -> (loaded at, entries, descriptions, source names)
_catalog_cache: dict[str, tuple[float, list[dict], dict[str, str], frozenset[str]]] = {}

_BATCH_GET_MAX = 100
_UNPROCESSED_RETRY_DELAYS = (0.05, 0.1, 0.2)
_sleep = time.sleep
_MISSING_CODES = {"NoSuchKey", "404", "NotFound"}
_STORAGE_ONLY_KEYS = ("s3Key",)


class AssetNameTaken(Exception):
    """Another asset of the same source already holds the name."""


class AssetNotFound(Exception):
    """The asset (or source) does not exist for this user."""


class AssetStorageError(Exception):
    """DynamoDB kept a read unprocessed after the retries."""


# ---------------------------------------------------------------------------
# S3 keys
# ---------------------------------------------------------------------------


def user_asset_key(sub: str, source: str, asset_id: str, ext: str) -> str:
    """S3 key of an asset body in the pptx bucket (the name is not part of it)."""
    return f"{USER_ASSETS_PREFIX}{sub}/{source}/{asset_id}{ext}"


def asset_upload_key(sub: str, upload_id: str, ext: str) -> str:
    """S3 key of a staged upload: ``uploads/{sub}/{upload_id}/source{ext}``."""
    return f"{UPLOADS_PREFIX}{sub}/{upload_id}/source{ext}"


def is_missing(error: Exception) -> bool:
    """Whether an S3 read failed because the object does not exist."""
    if isinstance(error, KeyError):
        return True
    code = getattr(error, "response", {}).get("Error", {}).get("Code")
    return code in _MISSING_CODES


def _is_condition_failed(error: Exception) -> bool:
    return getattr(error, "response", {}).get("Error", {}).get("Code") == "ConditionalCheckFailedException"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


# ---------------------------------------------------------------------------
# Built-in catalog (resource bucket)
# ---------------------------------------------------------------------------


def _builtin_source_names(s3: Any, resource_bucket: str) -> list[str]:
    names: list[str] = []
    for page in s3.get_paginator("list_objects_v2").paginate(
        Bucket=resource_bucket, Prefix=ASSETS_PREFIX, Delimiter="/"
    ):
        for prefix in page.get("CommonPrefixes", []):
            name = prefix["Prefix"].removeprefix(ASSETS_PREFIX).rstrip("/")
            if name:
                names.append(name)
    return sorted(names)


def _load_builtin(s3: Any, resource_bucket: str) -> tuple[list[dict], dict[str, str], frozenset[str]]:
    names = _builtin_source_names(s3, resource_bucket)
    entries: list[dict] = []
    descriptions: dict[str, str] = {}
    for source in names:
        key = f"{ASSETS_PREFIX}{source}/manifest.json"
        try:
            data = json.loads(s3.get_object(Bucket=resource_bucket, Key=key)["Body"].read())
        except Exception as error:  # noqa: BLE001 — one unreadable manifest skips its source only
            if not is_missing(error):
                logger.warning("skipping asset manifest %s: %s", key, type(error).__name__)
            continue
        meta = data if isinstance(data, dict) else {}
        if isinstance(meta.get("description"), str):
            descriptions[source] = meta["description"]
        recolor_cfg = meta.get("recolorProtected", False)
        for item in manifest_items(data):
            if not isinstance(item.get("name"), str):
                item["name"] = Path(item["file"]).stem
            item["_source"] = source
            item["_dir"] = None
            item["_kind"] = KIND_BUILTIN
            item["_recolor_protected"] = _check_recolor_protected(recolor_cfg, item)
            entries.append(item)
    return entries, descriptions, frozenset(names)


def _cached_builtin(s3: Any, resource_bucket: str) -> tuple[list[dict], dict[str, str], frozenset[str]]:
    cached = _catalog_cache.get(resource_bucket)
    if cached is not None and time.monotonic() - cached[0] < _CATALOG_TTL:
        return cached[1], cached[2], cached[3]
    entries, descriptions, names = _load_builtin(s3, resource_bucket)
    _catalog_cache[resource_bucket] = (time.monotonic(), entries, descriptions, names)
    return entries, descriptions, names


def builtin_catalog(s3: Any, resource_bucket: str) -> tuple[list[dict], dict[str, str]]:
    """The built-in catalog: ``(entries, {source: description})``, cached per bucket for an hour.

    Sources are the ``assets/<source>/`` prefixes; each ``manifest.json`` is read through
    :func:`sdpm.knowledge.assets.manifest_items` (a list, ``icons`` or ``assets``). A
    manifest that cannot be read is skipped with a WARNING; a failed listing raises.
    The cached entries are shared: callers read them and never change them.
    """
    entries, descriptions, _ = _cached_builtin(s3, resource_bucket)
    return entries, descriptions


def reserved_sources(s3: Any, resource_bucket: str) -> set[str]:
    """Source names a user cannot create: the fixed reserved names and every built-in source."""
    _, _, names = _cached_builtin(s3, resource_bucket)
    return set(RESERVED_SOURCES) | set(names)


# ---------------------------------------------------------------------------
# Records (DynamoDB)
# ---------------------------------------------------------------------------


def _query_all(table: Any, **kwargs: Any) -> list[dict]:
    items: list[dict] = []
    while True:
        resp = table.query(ConsistentRead=True, **kwargs)
        items.extend(resp.get("Items", []))
        last = resp.get("LastEvaluatedKey")
        if not last:
            return items
        kwargs["ExclusiveStartKey"] = last


def _prefix(source: Optional[str]) -> str:
    return schema.USER_ASSET_SK_PREFIX if source is None else f"{schema.USER_ASSET_SK_PREFIX}{source}#"


def list_records(table: Any, sub: str, source: Optional[str] = None) -> list[dict]:
    """The user's asset records (of one source when given), strongly consistent, every page."""
    if source is not None and not SOURCE_NAME_RE.fullmatch(source):
        return []
    return _query_all(
        table,
        KeyConditionExpression="PK = :pk AND begins_with(SK, :prefix)",
        ExpressionAttributeValues={":pk": schema.user_pk(sub), ":prefix": _prefix(source)},
    )


def _count(table: Any, sub: str, source: Optional[str] = None) -> int:
    total = 0
    kwargs: dict[str, Any] = {
        "KeyConditionExpression": "PK = :pk AND begins_with(SK, :prefix)",
        "ExpressionAttributeValues": {":pk": schema.user_pk(sub), ":prefix": _prefix(source)},
        "Select": "COUNT",
    }
    while True:
        resp = table.query(ConsistentRead=True, **kwargs)
        total += int(resp.get("Count", 0))
        last = resp.get("LastEvaluatedKey")
        if not last:
            return total
        kwargs["ExclusiveStartKey"] = last


def count(table: Any, sub: str, source: Optional[str] = None) -> int:
    """How many assets the user has (in ``source`` when given)."""
    if source is not None and not SOURCE_NAME_RE.fullmatch(source):
        return 0
    return _count(table, sub, source)


def get_records(table: Any, sub: str, keys: list[tuple[str, str]]) -> dict[tuple[str, str], dict]:
    """The records of ``[(source, name)]`` that exist, by ``(source, name)``.

    ``batch_get_item`` 100 keys at a time with ``ConsistentRead``. Unprocessed keys are
    retried after 50, 100 and 200 ms; any still unprocessed raise AssetStorageError.
    """
    wanted = list(dict.fromkeys(keys))
    found: dict[tuple[str, str], dict] = {}
    client = table.meta.client
    for start in range(0, len(wanted), _BATCH_GET_MAX):
        pending = [schema.user_asset_key(sub, s, n) for s, n in wanted[start:start + _BATCH_GET_MAX]]
        delays = iter(_UNPROCESSED_RETRY_DELAYS)
        while pending:
            resp = client.batch_get_item(RequestItems={table.name: {"Keys": pending, "ConsistentRead": True}})
            for item in resp.get("Responses", {}).get(table.name, []):
                found[(item["source"], item["name"])] = item
            pending = resp.get("UnprocessedKeys", {}).get(table.name, {}).get("Keys", [])
            if pending:
                delay = next(delays, None)
                if delay is None:
                    raise AssetStorageError(f"{len(pending)} asset records stayed unprocessed")
                _sleep(delay)
    return found


def get_record(table: Any, sub: str, source: str, name: str) -> Optional[dict]:
    """One asset record (strongly consistent), or None."""
    return table.get_item(Key=schema.user_asset_key(sub, source, name), ConsistentRead=True).get("Item")


# ---------------------------------------------------------------------------
# Entries and views
# ---------------------------------------------------------------------------


def user_entry(record: dict) -> dict:
    """A record as a catalog entry: the manifest item shape plus ``_source`` / ``_kind="user"``.

    Numbers come back as int / float (DynamoDB returns Decimal), so no Decimal reaches a
    JSON answer, a materialized manifest or an AssetView.
    """
    file = str(record.get("file") or "")
    ext = "." + file.rsplit(".", 1)[-1] if "." in file else ""
    ratio = plain_number(record.get("aspectRatio"))
    size = plain_number(record.get("bytes"))
    tags = record.get("tags")
    description = record.get("description")
    extra = {
        "format": record.get("format") if isinstance(record.get("format"), str) else None,
        "width": plain_number(record.get("width")),
        "height": plain_number(record.get("height")),
        "bytes": int(size) if size is not None else None,
    }
    entry = manifest_entry(
        str(record.get("name") or ""), ext,
        tags=[t for t in tags if isinstance(t, str)] if isinstance(tags, list) else [],
        description=description if isinstance(description, str) else "",
        aspect_ratio=ratio if ratio is not None and ratio > 0 else 1,
        **{k: v for k, v in extra.items() if v is not None},
    )
    sanitized = record.get("sanitized")
    if isinstance(sanitized, dict):
        entry["sanitized"] = {
            "changed": bool(sanitized.get("changed")),
            "visual": bool(sanitized.get("visual")),
            "removed": [r for r in sanitized.get("removed") or [] if isinstance(r, str)],
        }
    for key in ("s3Key", "uploadId", "createdAt", "updatedAt"):
        if isinstance(record.get(key), str):
            entry[key] = record[key]
    entry.update({"_source": record.get("source"), "_dir": None, "_kind": KIND_USER, "_recolor_protected": True})
    return entry


def user_entries(records: Iterable[dict]) -> list[dict]:
    """:func:`user_entry` of each record."""
    return [user_entry(r) for r in records]


def asset_view(record: dict, *, url: str) -> dict:
    """The AssetView of a user asset record: the one way a record reaches a response."""
    return _asset_view(user_entry(record), url=url)


def disabled_sources(table: Any, sub: str) -> list[str]:
    """The user's disabled asset sources, read strongly consistent (fresh right after a change)."""
    item = table.get_item(Key=schema.hidden_builtins_key(sub), ConsistentRead=True).get("Item") or {}
    return [s for s in item.get(DISABLED_KIND, []) if isinstance(s, str)]


# ---------------------------------------------------------------------------
# Writes
# ---------------------------------------------------------------------------


def _number(value: Any) -> Optional[Decimal]:
    return Decimal(str(value)) if value is not None else None


def register(s3: Any, bucket: str, table: Any, sub: str, source: str, item: dict, inspected: Any,
             *, now: str) -> tuple[dict, bool]:
    """Store an inspected asset: ``(record, created)``.

    ``item`` holds the checked ``name``, ``tags``, ``description`` and ``uploadId``;
    ``inspected`` is a :class:`sdpm.knowledge.assets.validation.InspectedAsset`. The body
    goes to a fresh key first, then the record is written only if the name is free. When
    the record write fails for any reason the new body is deleted again. A name already
    held by a record of the same ``uploadId`` (the same item registered by an earlier
    request) returns that record with ``created=False``: the same uploadId with the same
    source and name creates at most one asset.

    Raises:
        AssetNameTaken: the name is held by another upload.
    """
    from botocore.exceptions import ClientError

    name = item["name"]
    key = user_asset_key(sub, source, uuid.uuid4().hex, inspected.ext)
    s3.put_object(Bucket=bucket, Key=key, Body=inspected.data, ContentType=inspected.content_type)
    record = {
        **schema.user_asset_key(sub, source, name),
        "source": source,
        "name": name,
        "file": f"{name}{inspected.ext}",
        "s3Key": key,
        "format": inspected.format,
        "bytes": len(inspected.data),
        "aspectRatio": _number(inspected.aspect_ratio),
        "tags": list(item.get("tags") or []),
        "description": item.get("description") or "",
        "sanitized": inspected.sanitized,
        "uploadId": item["uploadId"],
        "createdAt": now,
        "updatedAt": now,
    }
    for attr, value in (("width", inspected.width), ("height", inspected.height)):
        if value is not None:
            record[attr] = _number(value)
    try:
        table.put_item(Item=record, ConditionExpression="attribute_not_exists(PK)")
    except Exception as error:
        try:
            s3.delete_object(Bucket=bucket, Key=key)
        except Exception:  # noqa: BLE001 — best effort; the record write failure is what matters
            logger.warning("asset body left behind after a failed record write", exc_info=True)
        if isinstance(error, ClientError) and _is_condition_failed(error):
            existing = get_record(table, sub, source, name)
            if existing is not None and existing.get("uploadId") == item["uploadId"]:
                return existing, False
            raise AssetNameTaken(f"{source}/{name}") from error
        raise
    return record, True


def update(table: Any, sub: str, source: str, name: str, *, tags: Optional[list[str]] = None,
           description: Optional[str] = None, now: Optional[str] = None) -> dict:
    """Change an asset's tags and / or description: the updated record.

    Raises:
        AssetNotFound: no such asset.
    """
    from botocore.exceptions import ClientError

    sets, names, values = ["#u = :u"], {"#u": "updatedAt"}, {":u": now or _now()}
    if tags is not None:
        sets.append("#t = :t")
        names["#t"], values[":t"] = "tags", list(tags)
    if description is not None:
        sets.append("#d = :d")
        names["#d"], values[":d"] = "description", description
    try:
        resp = table.update_item(
            Key=schema.user_asset_key(sub, source, name),
            UpdateExpression="SET " + ", ".join(sets),
            ExpressionAttributeNames=names,
            ExpressionAttributeValues=values,
            ConditionExpression="attribute_exists(PK)",
            ReturnValues="ALL_NEW",
        )
    except ClientError as error:
        if _is_condition_failed(error):
            raise AssetNotFound(f"{source}/{name}") from error
        raise
    return resp["Attributes"]


def rename(table: Any, sub: str, source: str, name: str, new_name: str, *, now: Optional[str] = None) -> dict:
    """Give an asset a new name (the body stays where it is): the new record.

    The new record (every attribute, ``uploadId`` included) is created only if the name
    is free; the old one is then deleted only if it still exists, else the new one goes.

    Raises:
        AssetNotFound: no such asset (or it went away during the rename).
        AssetNameTaken: ``new_name`` is held.
    """
    from botocore.exceptions import ClientError

    old = get_record(table, sub, source, name)
    if old is None:
        raise AssetNotFound(f"{source}/{name}")
    file = str(old.get("file") or "")
    ext = "." + file.rsplit(".", 1)[-1] if "." in file else ""
    new_key = schema.user_asset_key(sub, source, new_name)
    new = {**old, **new_key, "name": new_name, "file": f"{new_name}{ext}", "updatedAt": now or _now()}
    try:
        table.put_item(Item=new, ConditionExpression="attribute_not_exists(PK)")
    except ClientError as error:
        if _is_condition_failed(error):
            raise AssetNameTaken(f"{source}/{new_name}") from error
        raise
    try:
        table.delete_item(Key=schema.user_asset_key(sub, source, name), ConditionExpression="attribute_exists(PK)")
    except ClientError as error:
        table.delete_item(Key=new_key)
        if _is_condition_failed(error):
            raise AssetNotFound(f"{source}/{name}") from error
        raise
    return new


def _forget_disabled(table: Any, sub: str, source: str) -> None:
    """Take ``source`` off the disabled list; a lost race only skips this cleanup."""
    from shared import user_library

    try:
        user_library.update_hidden_builtins(table, sub, DISABLED_KIND, lambda names: [n for n in names if n != source])
    except user_library.HiddenConflict:
        logger.warning("disabled asset sources not cleaned up after a delete (conflict)")


def _delete_body(s3: Any, bucket: str, key: Any) -> None:
    if not isinstance(key, str) or not key.startswith(USER_ASSETS_PREFIX):
        return
    try:
        s3.delete_object(Bucket=bucket, Key=key)
    except Exception:  # noqa: BLE001 — the record is gone, so nothing resolves the body any more
        logger.warning("asset body not deleted", exc_info=True)


def delete(s3: Any, bucket: str, table: Any, sub: str, source: str, name: str) -> bool:
    """Delete one asset (record first, then body). True when it was the source's last asset.

    The source then leaves the disabled list too, so a source created again under the
    same name does not start disabled.

    Raises:
        AssetNotFound: no such asset.
    """
    from botocore.exceptions import ClientError

    try:
        resp = table.delete_item(
            Key=schema.user_asset_key(sub, source, name),
            ConditionExpression="attribute_exists(PK)",
            ReturnValues="ALL_OLD",
        )
    except ClientError as error:
        if _is_condition_failed(error):
            raise AssetNotFound(f"{source}/{name}") from error
        raise
    _delete_body(s3, bucket, resp.get("Attributes", {}).get("s3Key"))
    emptied = count(table, sub, source) == 0
    if emptied:
        _forget_disabled(table, sub, source)
    return emptied


def delete_source(s3: Any, bucket: str, table: Any, sub: str, source: str) -> int:
    """Delete every asset of a source (each record, then its body): how many were deleted.

    Raises:
        AssetNotFound: the user has no such source.
    """
    from botocore.exceptions import ClientError

    records = list_records(table, sub, source)
    if not records:
        raise AssetNotFound(source)
    deleted = 0
    for record in records:
        try:
            table.delete_item(Key={"PK": record["PK"], "SK": record["SK"]}, ConditionExpression="attribute_exists(PK)")
        except ClientError as error:
            if _is_condition_failed(error):
                continue  # deleted by another request meanwhile
            raise
        _delete_body(s3, bucket, record.get("s3Key"))
        deleted += 1
    _forget_disabled(table, sub, source)
    return deleted


def set_enabled(table: Any, sub: str, source: str, enabled: bool) -> list[str]:
    """Enable or disable a source for search: the disabled sources as written.

    Raises:
        shared.user_library.HiddenConflict: the list kept changing under the write.
    """
    from shared import user_library

    def change(names: list[str]) -> list[str]:
        if enabled:
            return [n for n in names if n != source]
        return names if source in names else [*names, source]

    return user_library.update_hidden_builtins(table, sub, DISABLED_KIND, change)


# ---------------------------------------------------------------------------
# Build-time materialization (servers/remote)
# ---------------------------------------------------------------------------


def user_asset_refs(refs: Iterable[str]) -> list[tuple[str, str]]:
    """``(source, name)`` of every ``source/name`` ref that could name a user asset.

    ``refs`` are asset references without the ``assets:`` / ``icons:`` prefix. Bare
    names never resolve a user asset, so they are left out. Built-in source names are
    kept: a user source of the same name still resolves where the built-in has no such name.
    """
    keys: list[tuple[str, str]] = []
    for ref in refs:
        if not isinstance(ref, str) or "/" not in ref:
            continue
        source, name = ref.split("/", 1)
        name = _strip_ext(name)
        if SOURCE_NAME_RE.fullmatch(source) and ASSET_NAME_RE.fullmatch(name):
            keys.append((source, name))
    return list(dict.fromkeys(keys))


def write_user_assets(records: Iterable[dict], read: Callable[[str], bytes], dest_dir: Path) -> None:
    """Write each record's body to ``dest_dir/user-assets/<source>/<file>`` plus a manifest per source.

    ``read`` fetches a body by its pptx-bucket key. A body that cannot be read is skipped
    with a WARNING: the build goes on and reports the asset as not found.
    """
    by_source: dict[str, list[dict]] = {}
    for record in records:
        entry = user_entry(record)
        source, file = entry["_source"], entry["file"]
        if not isinstance(source, str) or not SOURCE_NAME_RE.fullmatch(source) or Path(file).name != file:
            continue
        try:
            data = read(entry["s3Key"])
        except Exception:  # noqa: BLE001 — recoverable: the asset is reported missing, a rebuild retries
            logger.warning("user asset body not fetched", exc_info=True)
            continue
        target = dest_dir / "user-assets" / source / file
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        by_source.setdefault(source, []).append(
            {k: v for k, v in entry.items() if not k.startswith("_") and k not in _STORAGE_ONLY_KEYS}
        )
    for source, icons in by_source.items():
        manifest = {"source": source, "managedBy": MANAGED_BY, "recolorProtected": True, "icons": icons}
        (dest_dir / "user-assets" / source / "manifest.json").write_text(
            json.dumps(manifest, ensure_ascii=False), encoding="utf-8"
        )


def materialize(s3: Any, bucket: str, table: Any, sub: str, refs: Iterable[str], dest_dir: Path) -> None:
    """Fetch the user assets ``refs`` name into ``dest_dir/user-assets`` (disabled sources too).

    Failures are logged as WARNING and skipped; the build reports what stays unresolved.
    """
    keys = user_asset_refs(refs)
    if not keys:
        return
    try:
        records = get_records(table, sub, keys)
    except Exception:  # noqa: BLE001 — recoverable, as above
        logger.warning("user asset records not fetched (%d refs)", len(keys), exc_info=True)
        return
    write_user_assets(
        records.values(), lambda key: s3.get_object(Bucket=bucket, Key=key)["Body"].read(), dest_dir
    )
