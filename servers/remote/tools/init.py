# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Presentation initialization — creates Deck + deck.json + specs/ in S3."""

# Security: AWS manages infrastructure security. You manage access control,
# data classification, and IAM policies. See SECURITY.md for details.

from collections.abc import Callable
from typing import Any

from storage import Storage
from tools.deck import create_deck

# Spec files always created on init (empty).
_SPEC_FILES_ALWAYS = ("specs/brief.md", "specs/outline.md")


def init_deck_workspace(
    name: str,
    user_id: str,
    storage: Storage,
    output_format: str = "pptx",
    mcp_session_id: str | None = None,
    guide_collection: Callable[[], dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Create a Deck, write deck.json and spec files to S3.

    Template is NOT set at init time — it is selected later during the
    design workflow and written to deck.json via run_python / analyze_template.

    Args:
        name: Presentation name (used as Deck display name).
        user_id: Owner's user ID.
        storage: Storage backend instance.
        output_format: "pptx" (default) or "html"; deck.json gets
            ``"outputFormat": "html"`` only for HTML decks.
        guide_collection: Builds the caller's merged guide collection, so a guide of their
            own named for this format wins here as it does everywhere else. Called only when
            the format has notes, because building one is an S3 listing. Omitted, the local
            collection is used.
        mcp_session_id: The MCP session that creates the deck, stored on the deck
            record (``create_deck``).

    Returns:
        Dict with deckId and workspace file list; ``format_notes`` (the orchestrator's
        notes for the format, ``sdpm.entry.format_notes``) for an HTML deck.

    Raises:
        ValueError: output_format is neither "pptx" nor "html" (nothing is created).
    """
    from sdpm.engine.schema import new_deck_json
    from sdpm.entry import format_notes

    # Validate before creating anything. Resolving the notes belongs here for the same reason
    # the format does: on this server it reads the user's guide store, so it can fail, and a
    # failure after the deck record and the spec files are written leaves a deck behind that a
    # retry would duplicate. It still costs nothing for a format with no notes.
    deck_json: dict[str, Any] = new_deck_json(output_format)
    notes = format_notes(output_format, guide_collection)

    # Create deck META in DDB
    deck = create_deck(name=name, user_id=user_id, storage=storage, mcp_session_id=mcp_session_id)
    deck_id = deck["deckId"]

    # Write the shared deck.json skeleton to S3.
    storage.put_deck_json(deck_id=deck_id, data=deck_json)

    workspace = ["deck.json"]

    # Always create brief.md and outline.md
    for spec_file in _SPEC_FILES_ALWAYS:
        key = f"decks/{deck_id}/{spec_file}"
        storage.upload_file(key=key, data=b"", content_type="text/markdown")
        workspace.append(spec_file)

    result: dict[str, Any] = {
        "deckId": deck_id,
        "name": name,
        "workspace": workspace,
    }
    if notes:
        result["format_notes"] = notes
    return result
