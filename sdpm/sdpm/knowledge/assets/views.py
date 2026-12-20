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

from .manifest import SDPM_NS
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


def _format(record: dict, file: str) -> str:
    fmt = record.get("format")
    if isinstance(fmt, str) and fmt:
        return fmt
    ext = "." + file.rsplit(".", 1)[-1].lower() if "." in file else ""
    return EXTENSIONS.get(ext, ext.lstrip("."))


def asset_view(entry: dict, *, url: str) -> dict:
    """The AssetView of a catalog entry (:func:`sdpm.knowledge.assets.manifest.build_entries`).

    ``{source, key, label, aliases, ref, sourceKind, kind?, background?, file, format, tags,
    description, aspectRatio, editable, url}`` plus ``width`` / ``height`` / ``bytes`` /
    ``sanitized`` / ``createdAt`` / ``updatedAt`` when the entry's ``attrs.sdpm`` has them
    (user assets do; built-in ones usually do not). ``key`` is the reference key, ``label``
    the first alias (else the key), ``aliases`` every name people search for and
    ``sourceKind`` the kind of source (builtin / org / user / external).
    """
    source = entry["_source"]
    source_kind = entry.get("_kind")
    file = entry["file"]
    key = entry["_key"]
    attrs = entry.get("attrs")
    record = attrs.get(SDPM_NS) if isinstance(attrs, dict) else None
    record = record if isinstance(record, dict) else {}
    tags = entry.get("tags")
    aliases = entry.get("aliases")
    description = entry.get("description")
    view: dict[str, Any] = {
        "source": source,
        "key": key,
        "label": entry.get("label") if isinstance(entry.get("label"), str) else key,
        "aliases": [a for a in aliases if isinstance(a, str)] if isinstance(aliases, list) else [],
        "ref": f"assets:{source}/{key}",
        "sourceKind": source_kind,
    }
    for name in ("kind", "background"):
        if isinstance(entry.get(name), str) and entry[name]:
            view[name] = entry[name]
    view.update({
        "file": file,
        "format": _format(record, file),
        "tags": [t for t in tags if isinstance(t, str)] if isinstance(tags, list) else [],
        "description": description if isinstance(description, str) else "",
    })
    for name in ("width", "height"):
        number = plain_number(record.get(name))
        if number is not None:
            view[name] = number
    ratio = plain_number(entry.get("aspectRatio"))
    view["aspectRatio"] = ratio if ratio is not None and ratio > 0 else 1
    size = plain_number(record.get("bytes"))
    if size is not None:
        view["bytes"] = int(size)
    sanitized = record.get("sanitized")
    if isinstance(sanitized, dict):
        view["sanitized"] = {
            "changed": bool(sanitized.get("changed")),
            "visual": bool(sanitized.get("visual")),
            "removed": [r for r in sanitized.get("removed") or [] if isinstance(r, str)],
        }
    for name in ("createdAt", "updatedAt"):
        if isinstance(record.get(name), str):
            view[name] = record[name]
    view["editable"] = source_kind == "user"
    view["url"] = url
    return view
