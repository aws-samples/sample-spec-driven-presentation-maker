# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

"""AssetView: the one shape the Web UI receives for an asset, built in one place.

Local (``local_library``) and Cloud (``shared.user_assets``) both go through
:func:`asset_view`, so numbers are JSON numbers everywhere. Storage-only keys
(``uploadId``, ``s3Key``) and internal ``_`` keys never leave here.
"""

from __future__ import annotations

import math
import numbers
from typing import Any

from .rules import EXTENSIONS


def plain_number(value: Any) -> int | float | None:
    """``value`` as an int when integral, else a float; None for anything that is not a finite number.

    Accepts int, float and any other ``numbers.Number`` such as DynamoDB's Decimal
    (converted with int() / float(), so decimal is never imported). bool is not a number.
    """
    if isinstance(value, (bool, complex)) or not isinstance(value, numbers.Number):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    if not math.isfinite(number):
        return None
    if isinstance(value, int):
        return value
    return int(number) if number.is_integer() else number


def _format(entry: dict, file: str) -> str:
    fmt = entry.get("format")
    if isinstance(fmt, str) and fmt:
        return fmt
    ext = "." + file.rsplit(".", 1)[-1].lower() if "." in file else ""
    return EXTENSIONS.get(ext, ext.lstrip("."))


def asset_view(entry: dict, *, url: str) -> dict:
    """The AssetView of a catalog entry (manifest item + ``_source`` / ``_kind``).

    ``{source, name, ref, kind, file, format, tags, description, aspectRatio, editable, url}``
    plus ``width`` / ``height`` / ``bytes`` / ``sanitized`` / ``createdAt`` / ``updatedAt``
    when the entry has them (user assets do; built-in ones usually do not).
    """
    source = entry["_source"]
    kind = entry.get("_kind")
    file = entry["file"]
    stem = file.rsplit(".", 1)[0]
    tags = entry.get("tags")
    description = entry.get("description")
    view: dict[str, Any] = {
        "source": source,
        "name": entry.get("name") if isinstance(entry.get("name"), str) else stem,
        "ref": f"assets:{source}/{stem}",
        "kind": kind,
        "file": file,
        "format": _format(entry, file),
        "tags": [t for t in tags if isinstance(t, str)] if isinstance(tags, list) else [],
        "description": description if isinstance(description, str) else "",
    }
    for key in ("width", "height"):
        number = plain_number(entry.get(key))
        if number is not None:
            view[key] = number
    ratio = plain_number(entry.get("aspectRatio"))
    view["aspectRatio"] = ratio if ratio is not None and ratio > 0 else 1
    size = plain_number(entry.get("bytes"))
    if size is not None:
        view["bytes"] = int(size)
    sanitized = entry.get("sanitized")
    if isinstance(sanitized, dict):
        view["sanitized"] = {
            "changed": bool(sanitized.get("changed")),
            "visual": bool(sanitized.get("visual")),
            "removed": [r for r in sanitized.get("removed") or [] if isinstance(r, str)],
        }
    for key in ("createdAt", "updatedAt"):
        if isinstance(entry.get(key), str):
            view[key] = entry[key]
    view["editable"] = kind == "user"
    view["url"] = url
    return view
