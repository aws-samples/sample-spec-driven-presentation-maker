# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Remote-specific style listing — the user's styles on S3, the organisation's, the bundled ones.

Reference documents (workflows / guides / examples) are served by the shared
tool contract (:mod:`sdpm.tools`) from bundled data baked into the image.
Only user and organisation styles are infrastructure-dependent (S3 + DynamoDB pins).
"""

import functools
from typing import Any

from shared import org_pack, user_library
from storage import Storage

from sdpm.knowledge import layers

#: The order the listing groups styles by kind.
_STYLE_ORDER = ("user", "org", "builtin")


@functools.lru_cache(maxsize=1)
def bundled_styles() -> tuple[dict[str, str], ...]:
    """The bundled styles (references/examples/styles/), read once.

    They are baked into the image and cannot change while the process runs;
    server.py reads them at startup, so the platform V2 snapshot holds them.
    """
    from sdpm.knowledge.reference import BUNDLED_STYLES_DIR, list_styles as _list_bundled_styles

    return tuple({**s, "kind": "builtin"} for s in _list_bundled_styles(BUNDLED_STYLES_DIR))


def list_styles(storage: Storage, user_id: str = "") -> dict[str, Any]:
    """List the design styles the user has not hidden, with kind metadata.

    Combines user styles (user-styles/{user_id}/ on S3), the organisation's (the
    resource bucket's org/, read per call) and bundled styles (references/examples/styles/,
    baked into the image), one entry per name: user over org over builtin
    (:func:`sdpm.knowledge.layers.compose`). The organisation's policy hides built-in or
    organisation styles and puts its default first; Engine build_styles_listing() leaves
    out the ones the user hid. Agents never see ``shadows``.

    Args:
        storage: Storage backend instance.
        user_id: User ID for fetching user styles and hidden built-ins. Empty = no user styles.

    Returns:
        Dict with styles list (name, description, kind, default when it is the policy's).
    """
    from sdpm.knowledge.reference import build_styles_listing

    # 1. Builtin styles from bundled data (copies: the cached entries stay as read)
    builtin_styles = [dict(s) for s in bundled_styles()]

    # 2. User styles and hidden built-ins (pptx bucket + DDB)
    user_styles: list[dict] = []
    hidden: list[str] = []
    if user_id:
        user_styles = storage.list_user_styles(user_id)
        hidden = storage.get_hidden_builtins(user_id, "styles")

    # 3. Organisation styles (resource bucket org/)
    layer = storage.org_layer()
    rows = [*user_styles, *org_pack.style_rows(layer, include_html=False), *builtin_styles]

    # 4. Compose, apply the policy, drop hidden ones via Engine
    styles = layers.apply_policy(user_library.compose_items(rows, _STYLE_ORDER), org_pack.policy(layer), "styles")
    listing = build_styles_listing(styles, hidden)
    listing["styles"] = [{k: v for k, v in s.items() if k != "shadows"} for s in listing["styles"]]
    return listing
