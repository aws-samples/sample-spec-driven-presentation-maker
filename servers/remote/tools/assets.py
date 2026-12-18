# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Asset search for the remote MCP server: the built-in catalog plus the caller's own assets.

The answer has the same shape as the local ``search_assets`` contract
(:func:`sdpm.knowledge.assets.search_response`). The three reads fail separately: without
the catalog or the disabled list there is no answer (a result without the disabled list
would show sources the user turned off); without the user's own assets the built-in
result comes back with a ``warning``.
"""

import logging
from typing import Any

from sdpm.knowledge.assets import search_response
from storage import Storage

logger = logging.getLogger(__name__)

_UNAVAILABLE = "Asset search is unavailable right now; retry."
_USER_ASSETS_UNAVAILABLE = "Your own assets could not be loaded this time; retry to include them."


def search_assets(
    query: str,
    storage: Storage,
    user_id: str,
    source_filter: str = "",
    limit: int = 20,
    type_filter: str = "",
    theme_filter: str = "",
) -> dict[str, Any]:
    """Search the built-in catalog and ``user_id``'s assets.

    Returns:
        ``{query: "", sources}`` for an empty query, else ``{query, results}``; plus
        ``warning`` when the user's assets could not be read, ``all_disabled`` when every
        source is disabled, or ``{query, results: [], sources: [], error}`` when the
        catalog or the disabled list could not be read.
    """
    try:
        entries, descriptions = storage.builtin_asset_catalog()
        disabled = storage.disabled_asset_sources(user_id)
    except Exception:
        logger.exception("search_assets: catalog or disabled sources unavailable")
        return {"query": query, "results": [], "sources": [], "error": _UNAVAILABLE}
    warning = None
    try:
        entries = entries + storage.user_asset_entries(user_id)
    except Exception:
        logger.exception("search_assets: user assets unavailable")
        warning = _USER_ASSETS_UNAVAILABLE
    result = search_response(
        entries, descriptions, query, limit=limit, source_filter=source_filter,
        type_filter=type_filter, theme_filter=theme_filter, disabled_sources=disabled,
    )
    if warning:
        result["warning"] = warning
    return result
