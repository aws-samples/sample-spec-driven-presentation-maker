# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""The user's style and template library in the cloud (S3 + DynamoDB).

Security: AWS manages infrastructure security. You manage access control,
data classification, and IAM policies. See SECURITY.md for details.

Shared by the REST API Lambda (api/index.py) and the MCP Runtime
(servers/remote: AwsStorage and tools). Every function takes the boto3 S3
client / DynamoDB Table it works on, so each runtime keeps its own client
lifecycle. DynamoDB keys come from :mod:`shared.schema`; the S3 object layout
is defined here. Rules that are not about storage — the ``<title>``
description and the user-over-bundled shadowing — come from the engine
(:mod:`sdpm.knowledge.reference`).

S3 layout:
  pptx bucket      user-styles/{user_id}/{name}.html
                   user-templates/{user_id}/{name}.pptx
                   user-guides/{user_id}/{name}.md
  resource bucket  references/examples/styles/{name}.html  (bundled styles)
                   templates/{name}.pptx                    (builtin templates)
                   assets/{source}/{file}                   (icon catalog)
                   org/...                                  (organisation pack, read through shared.org_pack)
"""

import json
import logging
import re
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Callable

from shared.schema import (
    BUILTIN_NOTE_SK_PREFIX,
    USER_TEMPLATE_SK_PREFIX,
    builtin_template_key,
    hidden_builtins_key,
    user_pk,
)

logger = logging.getLogger(__name__)

BUILTIN_STYLES_PREFIX = "references/examples/styles/"
BUILTIN_TEMPLATES_PREFIX = "templates/"

_STYLE_NAME_RE = re.compile(r"[a-zA-Z0-9_-]+")


# ---------------------------------------------------------------------------
# Names and S3 keys
# ---------------------------------------------------------------------------


def is_valid_style_name(name: object) -> bool:
    """Whether *name* is a valid style name (letters, digits, ``_`` and ``-``)."""
    return isinstance(name, str) and _STYLE_NAME_RE.fullmatch(name) is not None


def user_styles_prefix(user_id: str) -> str:
    """S3 prefix of the user's styles in the pptx bucket."""
    return f"user-styles/{user_id}/"


def user_style_key(user_id: str, name: str) -> str:
    """S3 key of a user style in the pptx bucket."""
    return f"{user_styles_prefix(user_id)}{name}.html"


def builtin_style_key(name: str) -> str:
    """S3 key of a bundled style in the resource bucket."""
    return f"{BUILTIN_STYLES_PREFIX}{name}.html"


def user_template_s3_key(user_id: str, name: str) -> str:
    """S3 key of a user template in the pptx bucket."""
    return f"user-templates/{user_id}/{name}.pptx"


def builtin_template_s3_key(name: str) -> str:
    """S3 key of a builtin template in the resource bucket."""
    return f"{BUILTIN_TEMPLATES_PREFIX}{name}.pptx"


# ---------------------------------------------------------------------------
# Styles
# ---------------------------------------------------------------------------


def _list_keys(s3: Any, bucket: str, prefix: str) -> list[str]:
    keys: list[str] = []
    for page in s3.get_paginator("list_objects_v2").paginate(Bucket=bucket, Prefix=prefix):
        keys.extend(obj["Key"] for obj in page.get("Contents", []))
    return sorted(keys)


def _list_styles(s3: Any, bucket: str, prefix: str, kind: str, include_html: bool) -> list[dict]:
    from sdpm.knowledge.reference import html_title

    styles: list[dict] = []
    for key in _list_keys(s3, bucket, prefix):
        if not key.endswith(".html"):
            continue
        name = key.removeprefix(prefix).removesuffix(".html")
        try:
            body = s3.get_object(Bucket=bucket, Key=key)["Body"].read().decode("utf-8")
        except Exception:
            if include_html:
                raise
            body = ""
        entry = {"name": name, "description": html_title(body), "kind": kind}
        if include_html:
            entry["html"] = body
        styles.append(entry)
    return styles


def list_builtin_styles(s3: Any, resource_bucket: str, *, include_html: bool = True) -> list[dict]:
    """List the bundled styles uploaded to the resource bucket, sorted by name.

    Returns:
        ``[{name, description, kind: "builtin"[, html]}]``. With *include_html*
        a style whose body cannot be read raises; without it the description is
        left empty.
    """
    return _list_styles(s3, resource_bucket, BUILTIN_STYLES_PREFIX, "builtin", include_html)


def list_user_styles(s3: Any, pptx_bucket: str, user_id: str, *, include_html: bool = False) -> list[dict]:
    """List the user's styles in the pptx bucket, sorted by name.

    Returns:
        ``[{name, description, kind: "user"[, html]}]``. With *include_html*
        a style whose body cannot be read raises; without it the description is
        left empty.
    """
    return _list_styles(s3, pptx_bucket, user_styles_prefix(user_id), "user", include_html)


def merge_styles(user_styles: list[dict], builtin_styles: list[dict]) -> list[dict]:
    """One entry per name: the user's style replaces the bundled style of the same name.

    Same rule as the filesystem listing (:func:`sdpm.knowledge.reference.merge_style_lists`).
    """
    from sdpm.knowledge.reference import merge_style_lists

    return merge_style_lists(user_styles, builtin_styles)


def compose_items(items: list[dict], order: tuple[str, ...]) -> list[dict]:
    """One row per name, the highest layer winning (:func:`sdpm.knowledge.layers.compose`).

    The rows are grouped by kind in ``order`` (styles list ``("user", "org", "builtin")``,
    templates ``("builtin", "org", "user")``), each group by name.
    """
    from sdpm.knowledge import layers

    return sorted(layers.compose(items), key=lambda row: order.index(row["kind"]))


# ---------------------------------------------------------------------------
# Guides
# ---------------------------------------------------------------------------


def user_guides_prefix(user_id: str) -> str:
    """S3 prefix of the user's guides in the pptx bucket."""
    return f"user-guides/{user_id}/"


def user_guide_key(user_id: str, name: str) -> str:
    """S3 key of a user guide in the pptx bucket."""
    return f"{user_guides_prefix(user_id)}{name}.md"


def list_user_guides(s3: Any, pptx_bucket: str, user_id: str) -> list[dict]:
    """The user's guides in the pptx bucket, as collection source entries, sorted by name.

    Returns ``[{name, location, text}]`` — what
    :func:`sdpm.knowledge.reference.build_collection` merges. The raw text always comes
    back, because a guide's description and tags live in its own frontmatter: unlike a
    style, there is nothing to list without reading it.

    An object whose body cannot be read comes back with empty text, so the merge reports
    it as invalid against its key rather than dropping it from the listing. A guide that
    vanishes silently is the failure this collection is built to avoid.
    """
    prefix = user_guides_prefix(user_id)
    entries: list[dict] = []
    for key in _list_keys(s3, pptx_bucket, prefix):
        if not key.endswith(".md"):
            continue
        try:
            text = s3.get_object(Bucket=pptx_bucket, Key=key)["Body"].read().decode("utf-8")
        except Exception:  # noqa: BLE001 — reported through the collection's invalid list
            text = ""
        entries.append({"name": key.removeprefix(prefix).removesuffix(".md"), "location": key, "text": text})
    return entries


# ---------------------------------------------------------------------------
# Icon catalog
# ---------------------------------------------------------------------------

# (resource bucket, icon id) -> SVG bytes, or None when the catalog has no such icon.
# The catalog is static between deploys, so hits and misses live for the container.
# An organisation icon is kept under (resource bucket, "org@<marker ETag>", icon id): a new
# pack has a new marker, so neither an old body nor an old miss is used after it.
_icon_cache: dict[tuple[str, ...], bytes | None] = {}
_ICON_CACHE_MAX = 1024
_MISSING_CODES = {"NoSuchKey", "404", "NotFound"}


def _is_missing(exc: Exception) -> bool:
    if isinstance(exc, KeyError):
        return True
    code = getattr(exc, "response", {}).get("Error", {}).get("Code")
    return code in _MISSING_CODES


def load_catalog_icons(s3: Any, resource_bucket: str, ids: Any) -> dict[str, bytes]:
    """Read catalog icons ``<source>/<key>`` from the resource bucket.

    The loader for :func:`sdpm.knowledge.assets.style_icons.inline_style_icons_many`.
    ``assets/<source>/<key>.svg`` is read first; only for the ids not found there the
    built-in catalog is read once and the entry's file is fetched (a source whose reference
    keys differ from its file names). An id the built-in catalog does not have is looked up
    in the organisation's catalog (:mod:`shared.org_pack`). Malformed ids are never queried.
    Missing icons are left out of the result.
    """
    from sdpm.knowledge.assets import entry_for_ref
    from sdpm.knowledge.assets.style_icons import is_icon_id

    from shared import org_pack, user_assets
    from shared.user_assets import ASSETS_PREFIX

    wanted = sorted({i for i in ids if isinstance(i, str) and is_icon_id(i)})
    pending = [i for i in wanted if (resource_bucket, i) not in _icon_cache]
    if pending:
        if len(_icon_cache) + len(pending) > _ICON_CACHE_MAX:
            _icon_cache.clear()
        missing: list[str] = []

        def read(icon_id: str, key: str) -> bool:
            """Cache the body of ``key`` for ``icon_id``; False when it does not exist."""
            return _read_icon(s3, resource_bucket, key, (resource_bucket, icon_id))

        def fetch(icon_id: str) -> None:
            if not read(icon_id, f"{ASSETS_PREFIX}{icon_id}.svg"):
                missing.append(icon_id)

        with ThreadPoolExecutor(max_workers=8) as pool:
            list(pool.map(fetch, pending))
        if missing:
            try:
                entries, _ = user_assets.builtin_catalog(s3, resource_bucket)
            except Exception:  # noqa: BLE001 — the icons stay missing, as before
                logger.warning("asset catalog not read for %d style icons", len(missing), exc_info=True)
                entries = None
            for icon_id in missing:
                entry = entry_for_ref(entries, f"assets:{icon_id}") if entries is not None else None
                if entry is None or not read(icon_id, f"{ASSETS_PREFIX}{entry['_source']}/{entry['file']}"):
                    if entries is not None:
                        _icon_cache[(resource_bucket, icon_id)] = None
    found: dict[str, bytes] = {}
    for icon_id in wanted:
        body = _icon_cache.get((resource_bucket, icon_id))
        if body is not None:
            found[icon_id] = body
    unfound = [i for i in wanted if i not in found]
    if unfound:
        layer = org_pack.current(s3, resource_bucket)
        etag = org_pack.marker_etag(resource_bucket)
        if layer is not None and etag is not None:
            entries = org_pack.org_entries(layer)
            for icon_id in unfound:
                cache_key = (resource_bucket, f"org@{etag}", icon_id)
                if cache_key not in _icon_cache:
                    if len(_icon_cache) >= _ICON_CACHE_MAX:
                        _icon_cache.clear()
                    entry = entry_for_ref(entries, f"assets:{icon_id}")
                    key = org_pack.asset_key(entry["_source"], entry["file"]) if entry is not None else None
                    if key is None or not _read_icon(s3, resource_bucket, key, cache_key):
                        _icon_cache[cache_key] = None
                body = _icon_cache.get(cache_key)
                if body is not None:
                    found[icon_id] = body
    return found


def _read_icon(s3: Any, resource_bucket: str, key: str, cache_key: tuple[str, ...]) -> bool:
    """Cache the body of ``key`` under ``cache_key``; False when it does not exist.

    Any other failure caches nothing (the icon is drawn as missing this time) and is True.
    """
    try:
        body = s3.get_object(Bucket=resource_bucket, Key=key)["Body"].read()
    except Exception as exc:  # noqa: BLE001 — a failed icon is drawn as missing
        return not _is_missing(exc)
    _icon_cache[cache_key] = body
    return True


# ---------------------------------------------------------------------------
# Hidden built-ins
# ---------------------------------------------------------------------------


def get_hidden_builtins(table: Any, user_id: str, kind: str) -> list[str]:
    """Names of the built-in ``kind`` ("styles" | "templates") the user has hidden."""
    item = table.get_item(Key=hidden_builtins_key(user_id)).get("Item") or {}
    return list(item.get(kind, []))


class HiddenConflict(Exception):
    """The hidden list kept changing under :func:`update_hidden_builtins`; nothing was written."""


_HIDDEN_ATTEMPTS = 5


def update_hidden_builtins(
    table: Any, user_id: str, kind: str, change: Callable[[list[str]], list[str]]
) -> list[str]:
    """Apply ``change`` to the user's hidden ``kind`` and write the result, unless another write came first.

    The item carries a ``version`` number; the write is conditioned on the one read, so two
    overlapping requests cannot drop each other's change. A lost race reads again and retries.

    Returns:
        The hidden names of ``kind`` as written.

    Raises:
        HiddenConflict: every attempt lost a race.
    """
    from botocore.exceptions import ClientError

    key = hidden_builtins_key(user_id)
    for _ in range(_HIDDEN_ATTEMPTS):
        item = table.get_item(Key=key, ConsistentRead=True).get("Item")
        names = list((item or {}).get(kind, []))
        new_names = change(list(names))
        if new_names == names:
            return names
        version = (item or {}).get("version")
        if item is None:
            condition, values = "attribute_not_exists(PK)", None
        else:
            condition, values = "#v = :v", {":v": version}
        kwargs: dict[str, Any] = {"ConditionExpression": condition}
        if item is not None:
            kwargs["ExpressionAttributeNames"] = {"#v": "version"}
            kwargs["ExpressionAttributeValues"] = values
        try:
            table.put_item(Item={**(item or key), kind: new_names, "version": (version or 0) + 1}, **kwargs)
        except ClientError as error:
            if error.response.get("Error", {}).get("Code") != "ConditionalCheckFailedException":
                raise
            continue
        return new_names
    raise HiddenConflict(user_id)


# ---------------------------------------------------------------------------
# Templates
# ---------------------------------------------------------------------------


def parse_analysis(raw: Any) -> dict:
    """Decode a stored ``analysisJson`` attribute ({} when absent or empty)."""
    if not raw or raw == "{}":
        return {}
    return json.loads(raw) if isinstance(raw, str) else raw


def list_builtin_templates(s3: Any, table: Any, resource_bucket: str) -> list[dict]:
    """List the builtin templates with their analysis-cache rows.

    S3 decides which templates exist; DynamoDB (``TEMPLATE#{name}`` / ``META``)
    caches their analysis, valid while its ``s3ETag`` matches the object's ETag.

    Returns:
        ``[{name, s3Key, s3ETag, cache, fresh}]`` in S3 listing order: *cache* is
        the cache row ({} when there is none), *fresh* whether it matches the object.
    """
    resp = s3.list_objects_v2(Bucket=resource_bucket, Prefix=BUILTIN_TEMPLATES_PREFIX)
    found: dict[str, tuple[str, str]] = {}
    for obj in resp.get("Contents", []):
        key = obj["Key"]
        if key.endswith(".pptx"):
            name = key.removeprefix(BUILTIN_TEMPLATES_PREFIX).removesuffix(".pptx")
            found[name] = (key, obj["ETag"])
    if not found:
        return []

    ddb_resp = table.meta.client.batch_get_item(
        RequestItems={table.name: {"Keys": [builtin_template_key(n) for n in found]}}
    )
    cache = {item["name"]: item for item in ddb_resp.get("Responses", {}).get(table.name, [])}

    results = []
    for name, (key, etag) in found.items():
        row = cache.get(name, {})
        results.append({
            "name": name,
            "s3Key": key,
            "s3ETag": etag,
            "cache": row,
            "fresh": bool(row) and row.get("s3ETag") == etag,
        })
    return results


def builtin_template_cache_item(name: str, s3_key: str, etag: str, analysis: dict) -> dict:
    """The analysis-cache row written after analysing a builtin template."""
    return {
        **builtin_template_key(name),
        "name": name,
        "s3Key": s3_key,
        "s3ETag": etag,
        "fonts": analysis.get("fonts", {}),
        "analysisJson": json.dumps(analysis, ensure_ascii=False),
    }


def list_builtin_template_notes(table: Any, user_id: str) -> dict[str, str]:
    """The user's notes on builtin templates, by template name."""
    resp = table.query(
        KeyConditionExpression="PK = :pk AND begins_with(SK, :prefix)",
        ExpressionAttributeValues={":pk": user_pk(user_id), ":prefix": BUILTIN_NOTE_SK_PREFIX},
    )
    return {
        item["SK"].removeprefix(BUILTIN_NOTE_SK_PREFIX): item.get("description", "")
        for item in resp.get("Items", [])
    }


def list_user_templates(table: Any, user_id: str) -> list[dict]:
    """The user's template records (``TEMPLATE#{name}``), as stored."""
    resp = table.query(
        KeyConditionExpression="PK = :pk AND begins_with(SK, :prefix)",
        ExpressionAttributeValues={":pk": user_pk(user_id), ":prefix": USER_TEMPLATE_SK_PREFIX},
    )
    return resp.get("Items", [])
