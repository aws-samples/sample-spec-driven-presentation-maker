# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""The organisation pack in the cloud: the built pack the SdpmOrg stack syncs to S3.

Security: AWS manages infrastructure security. You manage access control,
data classification, and IAM policies. See SECURITY.md for details.

Shared by the REST API Lambda (api/index.py) and the MCP Runtime (servers/remote). Like
:mod:`shared.user_assets`, every function takes the boto3 S3 client / DynamoDB Table it
works on. The pack's rules (what passes, layer precedence, policy) come from
:mod:`sdpm.knowledge.orgpack` and :mod:`sdpm.knowledge.layers`; this module only reads.

S3 layout:
  resource bucket  org/pack.yaml, org/policy.yaml, org/styles/, org/templates/, org/themes/,
                   org/assets/{source}/   (the built pack)
                   org/version.json       (the marker, written after everything else)

:func:`current` checks the marker at most once every :data:`CHECK_INTERVAL` seconds per
bucket and reads the pack again only when the marker's ETag changed. Everything derived
from the layer (asset entries, source names, style rows) is computed from the layer the
caller holds, never kept in the one-hour built-in catalog cache, so a new pack is seen
within seconds of its deployment.
"""

from __future__ import annotations

import json
import logging
import threading
import time
from typing import Any, Optional

from shared import schema
from shared.user_assets import is_missing
from shared.user_library import BUILTIN_STYLES_PREFIX, BUILTIN_TEMPLATES_PREFIX

from sdpm.knowledge import layers, themes
from sdpm.knowledge.assets import KIND_ORG
from sdpm.knowledge.assets.manifest import build_entries
from sdpm.knowledge.assets.rules import BUILTIN_SOURCES
from sdpm.knowledge.orgpack import BuiltinNames, OrgLayer, PackEntry, read_pack

logger = logging.getLogger(__name__)

ORG_PREFIX = "org/"
MARKER_KEY = "org/version.json"
#: Seconds between two checks of the marker.
CHECK_INTERVAL = 15.0
#: Seconds before a failed check or read is tried again.
RETRY_INTERVAL = 5.0

#: The clock the checks are timed with (tests replace it).
_clock = time.time

_lock = threading.Lock()
# resource bucket -> {checked_at, etag, layer, failed}
_state: dict[str, dict[str, Any]] = {}
# (layer, its asset entries), newest last
_entries_memo: list[tuple[OrgLayer, list[dict]]] = []
_ENTRIES_MEMO_MAX = 4


class OrgPackUnavailable(Exception):
    """The organisation pack could not be read, and no earlier read is held."""


# ---------------------------------------------------------------------------
# Reading the pack from S3
# ---------------------------------------------------------------------------


class S3PackFiles:
    """The files of the built pack under ``org/`` in ``bucket`` (an orgpack ``PackFiles``).

    The listing is taken once, when the object is made. Bodies are read on first use and
    kept: the pack is bounded by :mod:`sdpm.knowledge.orgpack.limits`, and a template's
    or asset's bytes are only read when they are used.
    """

    def __init__(self, s3: Any, bucket: str):
        self._s3 = s3
        self._bucket = bucket
        self._entries: dict[str, PackEntry] = {}
        self._etags: dict[str, str] = {}
        self._bodies: dict[str, bytes] = {}
        for page in s3.get_paginator("list_objects_v2").paginate(Bucket=bucket, Prefix=ORG_PREFIX):
            for obj in page.get("Contents", []):
                path = obj["Key"].removeprefix(ORG_PREFIX)
                if not path or path.endswith("/"):
                    continue
                self._entries[path] = PackEntry(path, int(obj.get("Size", 0)))
                self._etags[path] = obj.get("ETag", "")
        self._entries = dict(sorted(self._entries.items()))

    def entries(self) -> list[PackEntry]:
        return list(self._entries.values())

    def read(self, path: str) -> bytes:
        if path not in self._entries:
            raise ValueError(f"{path}: is not a file of the pack")
        body = self._bodies.get(path)
        if body is None:
            body = self._s3.get_object(Bucket=self._bucket, Key=self.key(path))["Body"].read()
            self._bodies[path] = body
        return body

    def local_path(self, path: str) -> None:
        return None

    def etag(self, path: str) -> str:
        """The ETag the listing gave the file ``path`` ("" when it is not listed)."""
        return self._etags.get(path, "")

    def key(self, path: str) -> str:
        """The S3 key of the pack file ``path``."""
        return f"{ORG_PREFIX}{path}"


def _stems(s3: Any, bucket: str, prefix: str, suffix: str) -> frozenset[str]:
    names = set()
    for page in s3.get_paginator("list_objects_v2").paginate(Bucket=bucket, Prefix=prefix):
        for obj in page.get("Contents", []):
            rest = obj["Key"].removeprefix(prefix)
            if "/" not in rest and rest.endswith(suffix):
                names.add(rest.removesuffix(suffix))
    return frozenset(names)


def builtin_names(s3: Any, bucket: str) -> BuiltinNames:
    """The built-in names a pack in ``bucket`` is read against.

    Styles and templates are the ones uploaded to the resource bucket (where
    :mod:`shared.user_library` lists them); themes and asset sources are this checkout's.
    """
    return BuiltinNames(
        styles=_stems(s3, bucket, BUILTIN_STYLES_PREFIX, ".html"),
        templates=_stems(s3, bucket, BUILTIN_TEMPLATES_PREFIX, ".pptx"),
        themes=frozenset(themes.BUILTIN),
        sources=frozenset(BUILTIN_SOURCES),
        asset_keys=None,
    )


def _error_code(error: Exception) -> str:
    return str(getattr(error, "response", {}).get("Error", {}).get("Code") or type(error).__name__)


def _has_items(layer: OrgLayer) -> bool:
    return bool(layer.styles or layer.templates or layer.themes or layer.sources)


def _log_result(layer: OrgLayer, etag: str) -> None:
    """Log what reading the pack of marker ``etag`` found (called once per ETag)."""
    problems = layer.result.problems
    if not layer.name or (problems and not _has_items(layer)):
        logger.error("org pack %s not used: %s", etag, "; ".join(problems) or "pack.yaml has no name")
    elif problems:
        logger.warning("org pack %s: items left out: %s", etag, "; ".join(problems))
    if layer.result.notices:
        logger.info("org pack %s: %s", etag, "; ".join(layer.result.notices))


def current(s3: Any, bucket: str, *, strict: bool = False) -> Optional[OrgLayer]:
    """The organisation's layer in ``bucket``, or None when there is no (usable) pack.

    The marker ``org/version.json`` is checked with ``head_object`` at most once every
    :data:`CHECK_INTERVAL` seconds (sooner when the clock went back); the pack is read again
    only when its ETag changed. A missing marker means no pack. A failed check or read
    keeps the layer read before and is tried again after :data:`RETRY_INTERVAL` seconds. A
    pack whose ``pack.yaml`` cannot be read gives None.

    Raises:
        OrgPackUnavailable: with ``strict``, when the pack could not be read and nothing
            was read before.
    """
    with _lock:
        state = _state.setdefault(bucket, {"checked_at": None, "etag": None, "layer": None, "failed": False})
        now = _clock()
        checked_at = state["checked_at"]
        if checked_at is None or not 0 <= now - checked_at < CHECK_INTERVAL:
            _check(s3, bucket, state, now)
        if strict and state["failed"]:
            raise OrgPackUnavailable(bucket)
        return state["layer"]


def _retry_soon(state: dict[str, Any], now: float) -> None:
    state["checked_at"] = now - CHECK_INTERVAL + RETRY_INTERVAL


def _check(s3: Any, bucket: str, state: dict[str, Any], now: float) -> None:
    try:
        etag = s3.head_object(Bucket=bucket, Key=MARKER_KEY)["ETag"]
    except Exception as error:  # noqa: BLE001 — any failure keeps what was read before
        if is_missing(error):
            state.update(checked_at=now, etag=None, layer=None, failed=False)
            return
        logger.warning("org pack marker not read: %s", _error_code(error))
        if state["checked_at"] is None:
            state["failed"] = True
        _retry_soon(state, now)
        return
    if etag == state["etag"]:
        state["checked_at"] = now
        return
    try:
        layer = read_pack(S3PackFiles(s3, bucket), builtin_names(s3, bucket), "installed")
    except Exception as error:  # noqa: BLE001 — a failed read keeps what was read before
        if state["layer"] is not None:
            logger.warning("org pack not read again, the previous one is used: %s", _error_code(error))
        else:
            logger.error("org pack unavailable: %s", _error_code(error))
            state["failed"] = True
        _retry_soon(state, now)
        return
    _log_result(layer, etag)
    state.update(checked_at=now, etag=etag, layer=layer if layer.name else None, failed=False)


def marker_etag(bucket: str) -> Optional[str]:
    """The marker ETag of the layer :func:`current` holds for ``bucket`` (no S3 call)."""
    with _lock:
        state = _state.get(bucket)
        return state["etag"] if state is not None and state["layer"] is not None else None


# ---------------------------------------------------------------------------
# What the layer holds (pure; None is the empty layer)
# ---------------------------------------------------------------------------


def policy(layer: Optional[OrgLayer]) -> layers.Policy:
    """The organisation's policy (no hidden names, no defaults without a layer)."""
    return layer.policy if layer is not None else layers.EMPTY_POLICY


def org_entries(layer: Optional[OrgLayer]) -> list[dict]:
    """The asset entries of the organisation's sources (``_kind`` ``org``), in source order.

    Kept for the last few layers; callers read the entries and never change them.
    """
    if layer is None:
        return []
    for held, entries in _entries_memo:
        if held is layer:
            return entries
    entries = []
    for source, (_folder, parsed) in layer.sources.items():
        entries.extend(build_entries(parsed, files_dir=None, source_kind=KIND_ORG, source_name=source))
    _entries_memo.append((layer, entries))
    del _entries_memo[:-_ENTRIES_MEMO_MAX]
    return entries


def org_descriptions(layer: Optional[OrgLayer]) -> dict[str, str]:
    """``{source: description}`` of the organisation's sources that have one."""
    if layer is None:
        return {}
    return {source: parsed.description for source, (_f, parsed) in layer.sources.items() if parsed.description}


def org_source_names(layer: Optional[OrgLayer]) -> set[str]:
    """The names of the organisation's asset sources."""
    return set(layer.sources) if layer is not None else set()


def style_html(layer: Optional[OrgLayer], name: str) -> Optional[str]:
    """The HTML of the organisation style ``name``, or None when the layer has none."""
    if layer is None or name not in layer.styles:
        return None
    return layer.files.read(layer.styles[name][0]).decode("utf-8")


def style_rows(layer: Optional[OrgLayer], *, include_html: bool) -> list[dict]:
    """``[{name, description, kind: "org"[, html]}]`` of the organisation's styles, by name."""
    if layer is None:
        return []
    rows = []
    for name in sorted(layer.styles):
        row = {"name": name, "description": layer.styles[name][1], "kind": KIND_ORG}
        if include_html:
            row["html"] = style_html(layer, name)
        rows.append(row)
    return rows


def template_key(name: str) -> str:
    """S3 key of an organisation template in the resource bucket."""
    return f"{ORG_PREFIX}templates/{name}.pptx"


def style_key(name: str) -> str:
    """S3 key of an organisation style in the resource bucket."""
    return f"{ORG_PREFIX}styles/{name}.html"


def asset_key(source: str, file: str) -> str:
    """S3 key of an organisation asset file in the resource bucket."""
    return f"{ORG_PREFIX}assets/{source}/{file}"


def list_org_templates(table: Any, layer: Optional[OrgLayer]) -> list[dict]:
    """The organisation's templates with their analysis-cache rows, by name.

    Same shape as :func:`shared.user_library.list_builtin_templates`, plus ``note`` (the
    pack's ``templates/<name>.md``). The cache row is ``ORG_TEMPLATE#{name}`` / ``META``,
    valid while its ``s3ETag`` matches the object's ETag.

    Returns:
        ``[{name, s3Key, s3ETag, note, cache, fresh}]``.
    """
    if layer is None or not layer.templates:
        return []
    names = sorted(layer.templates)
    resp = table.meta.client.batch_get_item(
        RequestItems={table.name: {"Keys": [schema.org_template_key(n) for n in names]}}
    )
    cache = {item["name"]: item for item in resp.get("Responses", {}).get(table.name, [])}
    results = []
    for name in names:
        path, note = layer.templates[name]
        etag = layer.files.etag(path)
        row = cache.get(name, {})
        results.append({
            "name": name,
            "s3Key": template_key(name),
            "s3ETag": etag,
            "note": note,
            "cache": row,
            "fresh": bool(row) and row.get("s3ETag") == etag,
        })
    return results


def org_template_cache_item(name: str, s3_key: str, etag: str, analysis: dict) -> dict:
    """The analysis-cache row written after analysing an organisation template."""
    return {
        **schema.org_template_key(name),
        "name": name,
        "s3Key": s3_key,
        "s3ETag": etag,
        "fonts": analysis.get("fonts", {}),
        "analysisJson": json.dumps(analysis, ensure_ascii=False),
    }
