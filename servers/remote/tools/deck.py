# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Deck CRUD operations via Storage ABC.

Access control is enforced at the storage layer — users can only access their own decks
or public decks. See shared/authz.py for authorization logic.

# Security: AWS manages infrastructure security. You manage access control,
# data classification, and IAM policies. See SECURITY.md for details.

After S3 JSON migration, only deck META operations remain.
Slide data lives in S3 presentation.json, edited by the agent directly.
"""

import uuid
from datetime import datetime, timezone

from storage import Storage

# Ids are 8 hex digits, so two decks can draw the same one; a taken id is drawn again.
DECK_ID_ATTEMPTS = 5


def _new_deck_id() -> str:
    return str(uuid.uuid4())[:8]


def _now_iso() -> str:
    """Return current UTC time in ISO 8601 format."""
    return datetime.now(timezone.utc).isoformat()


def create_deck(
    name: str,
    user_id: str,
    storage: Storage,
    tags: list[str] | None = None,
    mcp_session_id: str | None = None,
    deck_json: dict | None = None,
) -> dict:
    """Create a new empty Deck (META, and deck.json when given).

    The id is new for every owner: deck.json (under the deck's S3 prefix, shared by all
    owners) and the record are both created only where nothing exists yet, and a taken id
    is replaced by a new one.

    Args:
        name: Display name for the deck (1-200 characters).
        user_id: Owner's user ID (from Runtime header).
        storage: Storage backend instance.
        tags: Optional list of tags for categorization (max 10, each max 50 chars).
        mcp_session_id: The ``Mcp-Session-Id`` of the request that creates the
            deck, stored as ``createdInMcpSession``. Omitted when None.
        deck_json: The deck's deck.json, written before the record.

    Returns:
        Dict with deckId and name.

    Raises:
        ValueError: If name is empty or too long, or tags are invalid.
        RuntimeError: If every id drawn was taken.
    """
    if not name or not name.strip():
        raise ValueError("Deck name cannot be empty.")
    if len(name) > 200:
        raise ValueError("Deck name cannot exceed 200 characters.")
    if tags:
        if len(tags) > 10:
            raise ValueError("Maximum 10 tags allowed.")
        for tag in tags:
            if len(tag) > 50:
                raise ValueError(f"Tag '{tag[:20]}...' exceeds 50 characters.")
    now = _now_iso()

    meta = {
        "name": name,
        "tags": tags or [],
        "createdBy": user_id,
        "createdAt": now,
        "updatedAt": now,
    }
    if mcp_session_id:
        meta["createdInMcpSession"] = mcp_session_id
    for _ in range(DECK_ID_ATTEMPTS):
        deck_id = _new_deck_id()
        if deck_json is not None and not storage.put_deck_json(deck_id=deck_id, data=deck_json, if_absent=True):
            continue  # another deck, of any owner, has files under this id
        if storage.put_deck(deck_id=deck_id, user_id=user_id, meta=meta):
            return {"deckId": deck_id, "name": name}
        if deck_json is not None:
            # The owner has a deck with this id but no deck.json: take back the one just written.
            storage.delete_object_keys([f"decks/{deck_id}/deck.json"])
    raise RuntimeError("Could not allocate a deck id")
