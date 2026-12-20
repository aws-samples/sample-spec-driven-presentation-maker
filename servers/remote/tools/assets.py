# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Asset search for the remote MCP server: the built-in and organisation catalogs plus the
caller's own assets.

The answer has the same shape as the local ``search_assets`` contract
(:func:`sdpm.knowledge.assets.search_response`). Within one source name only the highest
layer's entries are searched, and the organisation's policy hides sources and assets. The
three reads fail separately: without
the catalog or the disabled list there is no answer (a result without the disabled list
would show sources the user turned off); without the user's own assets the built-in
result comes back with a ``warning``.
"""

import logging
from typing import Any

from shared import org_pack
from storage import Storage

from sdpm.knowledge import layers
from sdpm.knowledge.assets import search_response

logger = logging.getLogger(__name__)

_UNAVAILABLE = "Asset search is unavailable right now; retry."
_USER_ASSETS_UNAVAILABLE = "Your own assets could not be loaded this time; retry to include them."


def search_assets(
    queries: Any,
    storage: Storage,
    user_id: str,
    source_filter: Any = (),
    limit: int = 20,
    kind_filter: Any = (),
    theme_filter: Any = (),
    tag_filter: Any = (),
) -> dict[str, Any]:
    """Search the built-in and organisation catalogs and ``user_id``'s assets.

    Returns:
        :func:`search_response`'s answer (``{results}``, ``{listing}`` or ``{sources}``);
        plus ``warning`` when the user's assets could not be read, or
        ``{results: [], sources: [], error}`` when the catalog or the disabled list could
        not be read.
    """
    try:
        entries, descriptions = storage.builtin_asset_catalog()
        disabled = storage.disabled_asset_sources(user_id)
    except Exception:
        logger.exception("search_assets: catalog or disabled sources unavailable")
        return {"results": [], "sources": [], "error": _UNAVAILABLE}
    warning = None
    try:
        entries = entries + storage.user_asset_entries(user_id)
    except Exception:
        logger.exception("search_assets: user assets unavailable")
        warning = _USER_ASSETS_UNAVAILABLE
    entries = layers.drop_hidden_assets(layers.winning_sources(entries), org_pack.policy(storage.org_layer()))
    result = search_response(
        entries, descriptions, queries, limit=limit, source_filter=source_filter,
        kind_filter=kind_filter, theme_filter=theme_filter, tag_filter=tag_filter, disabled_sources=disabled,
    )
    if warning:
        result["warning"] = warning
    return result
