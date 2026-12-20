# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""DynamoDB key schema constants.

Security: AWS manages infrastructure security. You manage access control,
data classification, and IAM policies. See SECURITY.md for details.

Single source of truth for PK/SK patterns and GSI configuration.
All DDB access in api/ and servers/remote/ should use these helpers
instead of hardcoding key strings.
"""


# ---------------------------------------------------------------------------
# Primary key helpers
# ---------------------------------------------------------------------------


def user_pk(user_id: str) -> str:
    """Partition key for everything a user owns (decks, pins, templates, notes).

    Args:
        user_id: User identifier (JWT sub).

    Returns:
        PK string in format USER#{user_id}.
    """
    return f"USER#{user_id}"


def deck_pk(user_id: str) -> str:
    """Partition key for a user's deck records.

    Args:
        user_id: User identifier (JWT sub).

    Returns:
        PK string in format USER#{user_id}.
    """
    return user_pk(user_id)


def deck_sk(deck_id: str) -> str:
    """Sort key for a specific deck.

    Args:
        deck_id: Deck identifier.

    Returns:
        SK string in format DECK#{deck_id}.
    """
    return f"DECK#{deck_id}"


def fav_sk(deck_id: str) -> str:
    """Sort key for a favorite record.

    Args:
        deck_id: Deck identifier.

    Returns:
        SK string in format FAV#{deck_id}.
    """
    return f"FAV#{deck_id}"


# ---------------------------------------------------------------------------
# User library keys (style pins, templates, builtin-template notes)
# ---------------------------------------------------------------------------

HIDDEN_BUILTINS_SK = "HIDDEN_BUILTINS"
USER_TEMPLATE_SK_PREFIX = "TEMPLATE#"
USER_ASSET_SK_PREFIX = "ASSET#"
BUILTIN_NOTE_SK_PREFIX = "BUILTIN_NOTE#"
BUILTIN_TEMPLATE_SK = "META"
ORG_TEMPLATE_PK_PREFIX = "ORG_TEMPLATE#"


def hidden_builtins_key(user_id: str) -> dict[str, str]:
    """Primary key of the user's hidden built-ins (attributes ``styles`` and ``templates``).

    Replaces the pinned-style list (``SK=STYLE_PINS``), whose items are left in place unread.
    """
    return {"PK": user_pk(user_id), "SK": HIDDEN_BUILTINS_SK}


def user_template_sk(name: str) -> str:
    """Sort key of a user template record: TEMPLATE#{name}."""
    return f"{USER_TEMPLATE_SK_PREFIX}{name}"


def user_template_key(user_id: str, name: str) -> dict[str, str]:
    """Primary key of a user template record."""
    return {"PK": user_pk(user_id), "SK": user_template_sk(name)}


def user_asset_sk(source: str, name: str) -> str:
    """Sort key of a user asset record: ASSET#{source}#{name} (neither name can hold ``#``)."""
    return f"{USER_ASSET_SK_PREFIX}{source}#{name}"


def user_asset_key(user_id: str, source: str, name: str) -> dict[str, str]:
    """Primary key of a user asset record."""
    return {"PK": user_pk(user_id), "SK": user_asset_sk(source, name)}


def builtin_note_key(user_id: str, name: str) -> dict[str, str]:
    """Primary key of the user's note on a builtin template: BUILTIN_NOTE#{name}."""
    return {"PK": user_pk(user_id), "SK": f"{BUILTIN_NOTE_SK_PREFIX}{name}"}


def builtin_template_key(name: str) -> dict[str, str]:
    """Primary key of the shared analysis-cache row of a builtin template."""
    return {"PK": f"TEMPLATE#{name}", "SK": BUILTIN_TEMPLATE_SK}


def org_template_key(name: str) -> dict[str, str]:
    """Analysis-cache row of an organisation template: ORG_TEMPLATE#{name} / META."""
    return {"PK": f"{ORG_TEMPLATE_PK_PREFIX}{name}", "SK": BUILTIN_TEMPLATE_SK}


# ---------------------------------------------------------------------------
# Key prefix constants (for begins_with queries)
# ---------------------------------------------------------------------------

DECK_SK_PREFIX = "DECK#"
FAV_SK_PREFIX = "FAV#"


# ---------------------------------------------------------------------------
# GSI constants
# ---------------------------------------------------------------------------

GSI_PUBLIC_DECKS = "PublicDecks"
GSI1PK = "GSI1PK"
GSI1SK = "GSI1SK"


def public_gsi1pk() -> str:
    """GSI1PK value for public decks.

    Returns:
        GSI1PK string VISIBILITY#public.
    """
    return "VISIBILITY#public"


# ---------------------------------------------------------------------------
# Extraction helpers
# ---------------------------------------------------------------------------


def extract_deck_id(sk: str) -> str:
    """Extract deck_id from a DECK# sort key.

    Args:
        sk: Sort key string (e.g. DECK#abc123).

    Returns:
        The deck_id portion.
    """
    return sk.replace(DECK_SK_PREFIX, "")


def extract_fav_id(sk: str) -> str:
    """Extract deck_id from a FAV# sort key.

    Args:
        sk: Sort key string (e.g. FAV#abc123).

    Returns:
        The deck_id portion.
    """
    return sk.replace(FAV_SK_PREFIX, "")


# ---------------------------------------------------------------------------
# Item builders
# ---------------------------------------------------------------------------


def theme_hints_ddb_item(theme_hints: dict | None) -> dict:
    """Build the DynamoDB ``themeHints`` attribute from a ConversionResult.

    Tolerates ``theme_hints=None`` (sdpm.tools.attachment.ingest continues
    with a warning when theme extraction fails) so a successful conversion is never
    reported as failed. DynamoDB rejects native floats, so
    ``backgroundLuminance`` is round-tripped via ``str(Decimal)``.

    Args:
        theme_hints: ``ConversionResult.theme_hints`` — may be None.

    Returns:
        Dict with backgroundLuminance (Decimal | None), accentColors, fonts.
    """
    from decimal import Decimal

    hints = theme_hints or {}
    bg_lum = hints.get("backgroundLuminance")
    return {
        "backgroundLuminance": Decimal(str(bg_lum)) if bg_lum is not None else None,
        "accentColors": hints.get("accentColors", []),
        "fonts": hints.get("fonts", {}),
    }


# ---------------------------------------------------------------------------
# Spec files written from the Web UI
# ---------------------------------------------------------------------------

OUTLINE_MAX_BYTES = 256 * 1024
"""Upper bound for a user-edited outline.md. Real outlines are a few KB; this only stops abuse."""


def validate_outline_content(content: object) -> str | None:
    """Validate an outline.md body sent from the Web UI editor.

    Returns an error message, or None when the content is acceptable. The outline format
    itself is not enforced here — the agent reads whatever the user wrote, and the Web UI
    parser preserves unknown lines — so this only guards type, size and NUL bytes.
    """
    if not isinstance(content, str):
        return "content must be a string"
    if "\x00" in content:
        return "content must not contain NUL bytes"
    if len(content.encode("utf-8")) > OUTLINE_MAX_BYTES:
        return f"content exceeds {OUTLINE_MAX_BYTES} bytes"
    return None
