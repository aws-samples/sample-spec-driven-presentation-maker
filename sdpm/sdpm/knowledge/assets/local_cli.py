# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

"""JSON entry point the Local Web UI spawns for asset operations.

Reads one JSON object ``{"op": ..., ...}`` from stdin and writes one JSON value to
stdout. Exit 0 when an answer was written: a rejected operation answers
``{"error": {"code", "message"}}``. Anything unexpected prints a traceback on stderr and
exits 1. Does not import ``sdpm.tools`` (dependencies point inward).
"""

from __future__ import annotations

import json
import sys
import traceback
from typing import Any, Callable

from sdpm.knowledge import assets as catalog

from . import local_library as library
from .rules import AssetRejected


def _search(request: dict) -> dict:
    catalog.invalidate_manifest_cache()
    entries = catalog.searchable_entries(catalog._load_manifests())
    query = request.get("q", "")
    limit = request.get("limit", 20)
    if not isinstance(query, str) or isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
        raise AssetRejected("invalid_request", "q must be a string and limit a positive integer")
    response = catalog.search_response(
        entries, catalog.source_descriptions(), [query], limit=limit,
        disabled_sources=catalog.get_disabled_asset_sources(),
    )
    for result in response.get("results", []):
        for match in result["matches"]:
            entry = catalog.entry_for_ref(entries, match["ref"])
            if entry is not None:
                match["sourceKind"] = entry.get("_kind") or catalog.KIND_EXTERNAL
                match["url"] = library.entry_url(entry)
    return response


def _enable_target(request: dict) -> dict:
    library.check_enable_target(request.get("source"))
    return {"ok": True}


_OPS: dict[str, Callable[[dict], Any]] = {
    "overview": lambda r: library.overview(),
    "list": lambda r: library.list_assets(
        r.get("source"), r.get("kind", catalog.KIND_USER), r.get("offset", 0), r.get("limit", 100)
    ),
    "names": lambda r: {"names": library.asset_names(r.get("source"))},
    "tags": lambda r: {"tags": library.tag_summary(r.get("source"))},
    "source_dirs": lambda r: library.source_dirs(),
    "search": _search,
    "register": lambda r: {"results": library.register(r.get("source"), r.get("items"))},
    "update": lambda r: {"asset": library.update(
        r.get("source"), r.get("key"),
        new_key=r.get("new_key"), tags=r.get("tags"), description=r.get("description"),
        kind=r.get("kind"), background=r.get("background"),
    )},
    "delete_asset": lambda r: library.delete_asset(r.get("source"), r.get("key")),
    "delete_source": lambda r: library.delete_source(r.get("source")),
    "check_enable_target": _enable_target,
}


def handle(request: Any) -> Any:
    """The answer to one request; raises AssetRejected for a rejected one."""
    if not isinstance(request, dict) or request.get("op") not in _OPS:
        raise AssetRejected("invalid_request", f"op must be one of {', '.join(sorted(_OPS))}")
    return _OPS[request["op"]](request)


def main() -> None:
    try:
        try:
            request = json.loads(sys.stdin.read())
        except json.JSONDecodeError as error:
            raise AssetRejected("invalid_request", f"The request is not JSON: {error}")
        answer = handle(request)
    except AssetRejected as error:
        answer = {"error": {"code": error.code, "message": error.message}}
    except Exception:  # noqa: BLE001 - the caller reports any other failure as a 500
        traceback.print_exc(file=sys.stderr)
        sys.exit(1)
    sys.stdout.write(json.dumps(answer))
    sys.stdout.flush()
    sys.exit(0)
