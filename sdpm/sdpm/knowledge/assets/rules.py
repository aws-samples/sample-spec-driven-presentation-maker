# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

"""Naming, metadata and format rules for user assets: the one definition.

The API Lambda, the remote MCP server and the local library call these checks; the Web UI
receives :func:`rules_payload` and checks input against it instead of copying the patterns.
The name patterns apply when a source or an asset is created. Inputs that point at an
existing source are checked against the catalog instead, since operator and hand-placed
sources may use any name.
"""

from __future__ import annotations

import re
from typing import Any, Iterable

SOURCE_NAME_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,30}[a-z0-9])?$")
ASSET_NAME_RE = re.compile(r"^[a-z0-9](?:[a-z0-9_-]{0,62}[a-z0-9])?$")

#: Fixed path segments of the REST and Local routes; a source of that name would collide.
ROUTE_WORDS = frozenset({"items", "sources", "names", "tags", "search", "upload-url", "file", "enable"})
#: The official catalogs. A new one is appended, never inserted.
BUILTIN_SOURCES = ("aws", "material", "lucide")
RESERVED_SOURCES = frozenset(BUILTIN_SOURCES) | frozenset({"icons-legacy"}) | ROUTE_WORDS


def late_rank(source: str) -> int:
    """Where sources are ordered by name (the resolution of a name without a source, search ties):
    0 for every source up to the first built-in whose name sorts before one listed ahead of it in
    BUILTIN_SOURCES; that one and every built-in after it rank by their place there. Appending a
    built-in source therefore puts it after every source there before."""
    late = False
    for i, name in enumerate(BUILTIN_SOURCES):
        late = late or any(earlier > name for earlier in BUILTIN_SOURCES[:i])
        if name == source:
            return i if late else 0
    return 0

MAX_ASSET_BYTES = 5 * 1024 * 1024
#: Same value as sdpm.tools.attachment.limits.MAX_RASTER_PIXELS (knowledge does not import tools).
MAX_ASSET_PIXELS = 40_000_000
MAX_FILES_PER_IMPORT = 500
MAX_TAGS, MAX_TAG_LENGTH, MAX_DESCRIPTION_LENGTH = 20, 40, 500
#: Same values as the manifest's ``aliases`` limits.
MAX_ALIAS_LENGTH, MAX_ALIASES = 200, 50

#: format -> (content type, canonical extension)
FORMATS = {"svg": ("image/svg+xml", ".svg"), "png": ("image/png", ".png"), "jpeg": ("image/jpeg", ".jpg")}
#: Accepted file extensions (lowercase) -> format.
EXTENSIONS = {".svg": "svg", ".png": "png", ".jpg": "jpeg", ".jpeg": "jpeg"}

#: What an asset is (``kind``) and the background it is meant for (``background``: ``both`` is
#: made for either; no value is not decided).
KINDS = ("icon", "logo", "photo", "illustration", "diagram")
BACKGROUNDS = ("dark", "light", "both")

#: Every AssetRejected.code; the Web UI maps each to a message.
REJECT_CODES = (
    "unsupported_type",
    "extension_mismatch",
    "too_large",
    "image_invalid",
    "too_many_pixels",
    "svg_invalid",
    "svg_active_content",
    "svg_external_css",
    "name_invalid",
    "source_invalid",
    "source_reserved",
    "source_taken",
    "name_taken",
    "tags_invalid",
    "description_too_long",
    "quota_exceeded",
    "upload_missing",
    "storage_error",
    "busy",
    "read_only",
    "not_found",
    "invalid_request",
)

_TAG_CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f]")
_DESCRIPTION_CONTROL = re.compile(r"[\x00-\x09\x0b-\x1f\x7f-\x9f]")


class AssetRejected(Exception):
    """An asset or its metadata breaks a rule. ``code`` is one of :data:`REJECT_CODES`."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def check_source_name(name: Any, *, reserved: Iterable[str], taken: Iterable[str] = frozenset()) -> None:
    """A new source name: the pattern, not reserved (:data:`RESERVED_SOURCES` or ``reserved``), not ``taken``."""
    if not isinstance(name, str) or not SOURCE_NAME_RE.fullmatch(name):
        raise AssetRejected(
            "source_invalid",
            "Source names are 1-32 lowercase letters, digits or '-', starting and ending with a letter or digit",
        )
    if name in RESERVED_SOURCES or name in set(reserved):
        raise AssetRejected("source_reserved", f"Source name '{name}' is reserved")
    if name in set(taken):
        raise AssetRejected("source_taken", f"Source name '{name}' is already used by another source")


def check_asset_name(name: Any) -> None:
    """A new asset name: 1-64 lowercase letters, digits, '-' or '_' (the reference key)."""
    if not isinstance(name, str) or not ASSET_NAME_RE.fullmatch(name):
        raise AssetRejected(
            "name_invalid",
            "Asset names are 1-64 lowercase letters, digits, '-' or '_', starting and ending with a letter or digit",
        )


def normalize_tags(value: Any) -> list[str]:
    """Trimmed tags, case-insensitively deduplicated (first spelling kept); ``None`` is no tags."""
    if value is None:
        return []
    if not isinstance(value, list):
        raise AssetRejected("tags_invalid", "Tags must be a list of strings")
    tags: list[str] = []
    seen: set[str] = set()
    for raw in value:
        if not isinstance(raw, str):
            raise AssetRejected("tags_invalid", "Tags must be a list of strings")
        tag = raw.strip()
        if not tag or len(tag) > MAX_TAG_LENGTH or _TAG_CONTROL.search(tag):
            raise AssetRejected(
                "tags_invalid", f"Each tag is 1-{MAX_TAG_LENGTH} characters without control characters"
            )
        key = tag.casefold()
        if key in seen:
            continue
        seen.add(key)
        tags.append(tag)
    if len(tags) > MAX_TAGS:
        raise AssetRejected("tags_invalid", f"At most {MAX_TAGS} tags")
    return tags


def normalize_description(value: Any) -> str:
    """The description without control characters other than newline, trimmed; ``None`` is empty."""
    if value is None:
        return ""
    if not isinstance(value, str):
        raise AssetRejected("invalid_request", "The description must be a string")
    text = _DESCRIPTION_CONTROL.sub("", value).strip()
    if len(text) > MAX_DESCRIPTION_LENGTH:
        raise AssetRejected("description_too_long", f"The description is at most {MAX_DESCRIPTION_LENGTH} characters")
    return text


def normalize_aliases(value: Any, *, key: str) -> list[str]:
    """Aliases without control characters, trimmed, empty ones dropped, case-insensitively
    deduplicated (first spelling kept); ``None`` is no aliases.

    The first alias is the label. Later aliases equal to ``key`` are dropped, and ``[key]`` alone
    becomes ``[]``: the label stays the same either way.
    """
    if value is None:
        return []
    if not isinstance(value, list):
        raise AssetRejected("invalid_request", "Aliases must be a list of strings")
    aliases: list[str] = []
    seen: set[str] = set()
    for raw in value:
        if not isinstance(raw, str):
            raise AssetRejected("invalid_request", "Aliases must be a list of strings")
        alias = _TAG_CONTROL.sub("", raw).strip()
        if not alias:
            continue
        if len(alias) > MAX_ALIAS_LENGTH:
            raise AssetRejected("invalid_request", f"Each alias is at most {MAX_ALIAS_LENGTH} characters")
        folded = alias.casefold()
        if folded in seen:
            continue
        seen.add(folded)
        aliases.append(alias)
    aliases = aliases[:1] + [a for a in aliases[1:] if a != key]
    if aliases == [key]:
        aliases = []
    if len(aliases) > MAX_ALIASES:
        raise AssetRejected("invalid_request", f"At most {MAX_ALIASES} aliases")
    return aliases


def rules_payload(reserved: Iterable[str]) -> dict:
    """The rules for the Web UI's input checks: patterns, limits, formats and reserved names."""
    return {
        "sourceNamePattern": SOURCE_NAME_RE.pattern,
        "assetNamePattern": ASSET_NAME_RE.pattern,
        "reservedSources": sorted(RESERVED_SOURCES | set(reserved)),
        "maxAssetBytes": MAX_ASSET_BYTES,
        "maxFilesPerImport": MAX_FILES_PER_IMPORT,
        "maxTags": MAX_TAGS,
        "maxTagLength": MAX_TAG_LENGTH,
        "maxDescriptionLength": MAX_DESCRIPTION_LENGTH,
        "maxAliasLength": MAX_ALIAS_LENGTH,
        "maxAliases": MAX_ALIASES,
        "formats": {fmt: {"contentType": ctype, "ext": ext} for fmt, (ctype, ext) in FORMATS.items()},
        "extensions": sorted(EXTENSIONS),
        "kinds": list(KINDS),
        "backgrounds": list(BACKGROUNDS),
    }
