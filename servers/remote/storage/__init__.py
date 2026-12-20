# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Storage abstraction — defines the interface that tools/ depend on.

Security: AWS manages infrastructure security. You manage access control,
data classification, and IAM policies. See SECURITY.md for details.

Implementation:
- AwsStorage: DynamoDB + S3 (Layer 3-4)
"""

from abc import ABC, abstractmethod
from typing import Any, Optional  # noqa: F401 — Any used by subclasses


class StaleBuildError(Exception):
    """``update_deck(rev=…)`` lost: the record already names a build with a higher
    rev (or the deck is gone). The caller's artifacts are not referenced."""


class Storage(ABC):
    """Abstract storage backend for spec-driven-presentation-maker."""

    # --- Deck META ---

    @abstractmethod
    def put_deck(self, deck_id: str, user_id: str, meta: dict) -> bool:
        """Create the deck's metadata record; False (nothing written) when it already exists."""

    @abstractmethod
    def get_deck(self, deck_id: str, user_id: str) -> Optional[dict]:
        """Get deck metadata. Returns None if not found."""

    @abstractmethod
    def update_deck(
        self, deck_id: str, user_id: str, updates: dict, *, rev_attr: str = "", rev: int = 0,
    ) -> dict:
        """Partial update of deck metadata.

        With ``rev_attr``, the update is a compare-and-swap on that attribute: it
        applies (and sets ``rev_attr`` to ``rev``) only while the recorded value is
        below ``rev``. A recorded value equal to ``rev`` means this same update already
        went through (a retried request) and counts as success. Anything else raises
        StaleBuildError.

        Returns:
            Previous values of the updated attributes (may be empty).
        """

    @abstractmethod
    def next_build_rev(self, deck_id: str, user_id: str) -> int:
        """A new build revision of the deck, higher than every earlier one.

        Take it after the call's own writes and before reading the workspace: a
        build with a higher rev then always sees them. Artifact epochs and the
        ``rev`` of ``update_deck`` use it."""

    # --- Presentation JSON (S3) ---

    @abstractmethod
    def get_presentation_json(self, deck_id: str) -> dict:
        """Read presentation.json from S3.

        Args:
            deck_id: Deck identifier.

        Returns:
            Parsed presentation dict with slides, fonts, theme.

        Raises:
            ValueError: If presentation.json not found.
        """

    @abstractmethod
    def put_presentation_json(self, deck_id: str, data: dict) -> None:
        """Write presentation.json to S3.

        Args:
            deck_id: Deck identifier.
            data: Presentation dict (Layer 1 compatible).
        """

    # --- Template ---

    @abstractmethod
    def list_templates(self) -> list[dict]:
        """List all templates."""

    # --- File I/O ---

    @abstractmethod
    def download_file(self, key: str) -> bytes:
        """Download a file from resource bucket."""

    @abstractmethod
    def download_file_from_pptx_bucket(self, key: str) -> bytes:
        """Download a file from pptx bucket (decks, includes, output).

        Args:
            key: S3 key in pptx bucket.

        Returns:
            File content as bytes.
        """

    @abstractmethod
    def upload_file(
        self, key: str, data: bytes, content_type: str = "", tagging: str = "",
    ) -> None:
        """Upload a file to pptx bucket, optionally with object tags."""

    def head_object(self, key: str) -> dict[str, Any]:
        """Read pptx-bucket object metadata without downloading it."""
        raise NotImplementedError

    def upload_file_if_absent(
        self, key: str, data: bytes, content_type: str = "", checksum_sha256: str = "",
        tagging: str = "",
    ) -> bool:
        """Conditionally create an immutable object; return False if it exists."""
        raise NotImplementedError

    def list_object_metadata(self, prefix: str, max_objects: int = 1000) -> list[dict[str, Any]]:
        """List at most max_objects from the pptx bucket with timestamps."""
        raise NotImplementedError

    def delete_object_keys(self, keys: list[str]) -> None:
        """Delete specific pptx-bucket keys."""
        raise NotImplementedError

    @abstractmethod
    def presign_url(self, key: str, expires: int = 3600) -> str:
        """Generate a presigned URL for pptx bucket."""

    # --- Listing ---

    @abstractmethod
    def list_files(self, prefix: str, bucket: str = "") -> list[str]:
        """List file keys under a prefix."""

    # --- Deletion ---

    @abstractmethod
    def delete_files(self, prefix: str, bucket: str = "") -> int:
        """Delete all objects under a prefix.

        Args:
            prefix: S3 key prefix to delete under.
            bucket: Bucket name. Defaults to pptx_bucket.

        Returns:
            Number of objects deleted.
        """

    # --- Deck JSON (split format) ---

    @abstractmethod
    def get_deck_json(self, deck_id: str) -> dict:
        """Read deck.json (metadata only) from S3.

        Args:
            deck_id: Deck identifier.

        Returns:
            Parsed deck metadata dict (template, fonts, defaultTextColor).

        Raises:
            ValueError: If deck.json not found.
        """

    @abstractmethod
    def put_deck_json(self, deck_id: str, data: dict, if_absent: bool = False) -> bool:
        """Write deck.json to S3.

        Args:
            deck_id: Deck identifier.
            data: Deck metadata dict.
            if_absent: Write only when the deck has no deck.json yet.

        Returns:
            False when ``if_absent`` is set and deck.json already exists (nothing written).
        """

    @abstractmethod
    def get_slide_json(self, deck_id: str, slug: str) -> dict:
        """Read a single slide JSON from S3.

        Args:
            deck_id: Deck identifier.
            slug: Slide slug (filename without .json).

        Returns:
            Parsed slide dict.

        Raises:
            ValueError: If slide not found.
        """

    @abstractmethod
    def put_slide_json(self, deck_id: str, slug: str, data: dict) -> None:
        """Write a single slide JSON to S3.

        Args:
            deck_id: Deck identifier.
            slug: Slide slug.
            data: Slide dict.
        """

    # --- Auth ---

    @property
    def table(self) -> Any:
        """DynamoDB Table resource for authorization queries.

        Returns:
            boto3 DynamoDB Table resource.
        """
        raise NotImplementedError("Subclass must expose DDB table for authz")

    def deck_exists(self, deck_id: str, user_id: str) -> bool:
        """Check if user owns the deck.

        Args:
            deck_id: Deck identifier.
            user_id: User identifier.

        Returns:
            True if deck exists and is owned by user.
        """
        return self.get_deck(deck_id, user_id) is not None

    # --- Hidden built-ins ---

    @abstractmethod
    def get_hidden_builtins(self, user_id: str, kind: str) -> list[str]:
        """Get the built-in names of ``kind`` ("styles" | "templates") a user has hidden.

        Args:
            user_id: User identifier.
            kind: "styles" or "templates".

        Returns:
            List of hidden built-in names.
        """

    @abstractmethod
    def list_user_styles(self, user_id: str) -> list[dict]:
        """List the user's own styles, sorted by name.

        Args:
            user_id: User identifier.

        Returns:
            List of {name, description, kind: "user"} dicts.
        """

    # --- User Templates ---

    @abstractmethod
    def get_builtin_template_notes(self, user_id: str) -> dict[str, str]:
        """Get per-user notes for builtin templates.

        Args:
            user_id: User identifier.

        Returns:
            Mapping of builtin template name to user-provided description.
        """

    @abstractmethod
    def list_user_templates(self, user_id: str) -> list[dict]:
        """List user-uploaded templates metadata from DDB.

        Args:
            user_id: User identifier.

        Returns:
            List of template metadata dicts.
        """

    @abstractmethod
    def get_user_template_metadata(self, user_id: str, name: str) -> dict | None:
        """Get metadata for a single user template.

        Args:
            user_id: User identifier.
            name: Template name (stem).

        Returns:
            Metadata dict or None if not found.
        """

    @abstractmethod
    def put_user_template(self, user_id: str, name: str, data: bytes, metadata: dict) -> None:
        """Upload a user template file and store metadata.

        Args:
            user_id: User identifier.
            name: Template name (stem).
            data: .pptx file bytes.
            metadata: Analysis metadata (description, theme_colors, fonts, etc.).
        """

    @abstractmethod
    def delete_user_template(self, user_id: str, name: str) -> None:
        """Delete a user template (file + metadata).

        Args:
            user_id: User identifier.
            name: Template name (stem).
        """

    @abstractmethod
    def download_user_template(self, user_id: str, name: str) -> bytes:
        """Download a user template .pptx file.

        Args:
            user_id: User identifier.
            name: Template name (stem).

        Returns:
            File content as bytes.
        """

    @abstractmethod
    def rename_user_template(self, user_id: str, old_name: str, new_name: str) -> None:
        """Rename a user template (file + metadata).

        Args:
            user_id: User identifier.
            old_name: Current template name.
            new_name: New template name.
        """

    @abstractmethod
    def update_user_template_metadata(self, user_id: str, name: str, updates: dict) -> None:
        """Update specific fields in user template metadata.

        Args:
            user_id: User identifier.
            name: Template name.
            updates: Fields to update (e.g. {"description": "new desc"}).
        """

    # --- Organisation pack ---

    @abstractmethod
    def org_layer(self, strict: bool = False) -> Any:
        """The organisation layer (:func:`shared.org_pack.current`), or None.

        Raises:
            shared.org_pack.OrgPackUnavailable: with ``strict``, when the pack could not be
                read and nothing was read before.
        """

    @abstractmethod
    def org_template_bytes(self, name: str) -> bytes:
        """The .pptx bytes of the organisation template ``name``."""

    @abstractmethod
    def org_asset_bytes(self, source: str, file: str) -> bytes:
        """The bytes of the file ``file`` of the organisation asset source ``source``."""

    @abstractmethod
    def list_org_templates(self) -> list[dict]:
        """The organisation's templates, by name: :meth:`list_templates`' row shape plus ``note``."""

    # --- Assets ---

    @abstractmethod
    def builtin_asset_catalog(self) -> tuple[list[dict], dict[str, str]]:
        """The built-in asset catalog of the resource bucket, then the organisation's sources.

        Returns:
            ``(entries, {source: description})``; entries are shared and read-only.
        """

    @abstractmethod
    def disabled_asset_sources(self, user_id: str) -> list[str]:
        """The asset sources the user disabled for search (read strongly consistent)."""

    @abstractmethod
    def user_asset_entries(self, user_id: str) -> list[dict]:
        """The user's own assets as catalog entries (``_kind == "user"``), never cached."""

    @abstractmethod
    def get_user_asset_records(self, user_id: str, keys: list[tuple[str, str]]) -> dict[tuple[str, str], dict]:
        """The user's asset records of ``[(source, name)]`` that exist, by ``(source, name)``."""
