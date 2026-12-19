# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

"""Asset manifests: read v1 and v2 into one shape, write v2. The one place that knows the format.

Readers call :func:`parse_manifest`, which turns a v2 manifest (``"format": "sdpm-assets/2"``) and
the three v1 shapes (a bare list, ``{"icons": [...]}``, ``{"assets": [...]}``) into a
:class:`ParsedManifest` of normalized v2 items, then :func:`build_entries` for the entries that
resolution, search and the asset views use. Converting v1 copies only what is written: nothing is
derived from names or file names, so ``kind`` and ``background`` stay empty (not decided). Writers build every
manifest with :func:`dump_manifest`, which refuses keys and files the reader would drop.

An asset has no separate display name: its label (:func:`label_of`) is its first alias, else its
reference key. A v2 item's ``name`` is an unknown key and is ignored; a v1 item's ``name`` (else its
file stem) becomes the first alias when it differs from the key.

The format is published as a JSON Schema (``sdpm-assets-2.schema.json``, next to this module).
The engine never reads it at run time: the schema is strict, the reader lenient, and tests check
that a manifest the schema accepts normalizes without problems and that a manifest with problems
fails the schema.

Imports: the standard library and ``.rules`` only. CDK's bundling runs the importers, which import
this module, with a bare ``python3``.
"""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional, Sequence

from .rules import BACKGROUNDS, KINDS, AssetRejected

__all__ = [
    "FORMAT_V2", "SCHEMA_URL", "SCHEMA_PATH", "KINDS", "BACKGROUNDS", "KEY_RE", "NAMESPACE_RE",
    "SDPM_NS", "SDPM_FIELDS", "ParsedManifest", "parse_manifest", "unreadable_reason",
    "problem_summary", "build_entries", "dump_manifest", "web_item", "check_kind",
    "check_background", "strip_ext", "recolor_protected", "label_of",
]

FORMAT_V2 = "sdpm-assets/2"
SCHEMA_URL = (
    "https://raw.githubusercontent.com/aws-samples/sample-spec-driven-presentation-maker/main/"
    "sdpm/sdpm/knowledge/assets/sdpm-assets-2.schema.json"
)
SCHEMA_PATH = Path(__file__).with_name("sdpm-assets-2.schema.json")

#: A reference key (``assets:<source>/<key>``). The schema's ``propertyNames.pattern`` is this
#: string. It ends with ``(?![\s\S])`` rather than ``$``, which Python also matches before a
#: trailing newline. Match with ``fullmatch``.
KEY_RE = re.compile(
    r"^(?![/.\x20])(?!.*(?:^|/)\.\.(?:/|$))(?!.*/$)(?!.*\x20$)(?!.*\.(?:svg|png|gif|jpg|jpeg)$)"
    r"[^\x00-\x1f\x7f\x85\xa0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000:\\]{1,200}(?![\s\S])"
)
#: An ``attrs`` namespace.
NAMESPACE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}(?![\s\S])")
SDPM_NS = "sdpm"
#: The Web UI's record of an asset, kept under ``attrs.sdpm``.
SDPM_FIELDS = ("format", "width", "height", "bytes", "sanitized", "uploadId", "createdAt", "updatedAt")

#: ``file``: 1-512 characters relative to the manifest, no leading ``/``, no ``\\``, no ``..`` segment.
_FILE_RE = re.compile(r"^(?!/)(?![\s\S]*(?:^|/)\.\.(?:/|(?![\s\S])))[^\\]{1,512}(?![\s\S])")
#: An SPDX-style licence expression.
_LICENSE_RE = re.compile(r"^[A-Za-z0-9.+()\- ]+(?![\s\S])")
_MAX_LICENSE = 200
_KNOWN_EXTS = (".svg", ".png", ".gif", ".jpg", ".jpeg")

_MAX_SOURCE, _MAX_DESCRIPTION, _MAX_CREDIT = 200, 2000, 500
_MAX_WORD, _MAX_ALIAS = 100, 200
_MAX_TAGS, _MAX_ALIASES = 100, 50


@dataclass
class ParsedManifest:
    """A manifest normalized to v2 items."""

    version: int                    # 1 | 2
    source: str                     # the manifest's source, else default_source
    description: Optional[str]
    license: Optional[str]
    managed_by: Optional[str]
    kind: Optional[str]             # the items' default kind
    recolor: Optional[bool]         # the items' default (None = not written)
    items: dict[str, dict]          # reference key -> normalized v2 item, in input order
    problems: list[str]             # skipped items and dropped values
    attrs: dict = field(default_factory=dict)   # top-level records by namespace (v2 only)
    _skipped: int = field(default=0, repr=False, compare=False)


# ---------------------------------------------------------------------------
# Small rules
# ---------------------------------------------------------------------------


def label_of(key: str, aliases: Sequence[str]) -> str:
    """The label shown for an asset: its first alias, else its reference key."""
    return aliases[0] if aliases else key


def strip_ext(name: str) -> str:
    """``name`` without a known image extension (case-sensitive)."""
    for ext in _KNOWN_EXTS:
        if name.endswith(ext):
            return name[: -len(ext)]
    return name


def recolor_protected(cfg, item_type: Optional[str]) -> bool:
    """Whether a ``recolorProtected`` setting (true, or ``{"when": {"type": [...]}}``) protects ``item_type``."""
    if cfg is True:
        return True
    if isinstance(cfg, dict):
        when = cfg.get("when", {})
        types = when.get("type", [])
        if types and item_type in types:
            return True
    return False


def check_kind(value) -> Optional[str]:
    """``value`` as an asset kind: None or "" is no kind; anything outside :data:`KINDS` is rejected."""
    return _check_member(value, KINDS, "kind")


def check_background(value) -> Optional[str]:
    """``value`` as an intended background: None or "" is none; anything outside :data:`BACKGROUNDS` is rejected."""
    return _check_member(value, BACKGROUNDS, "background")


def _check_member(value, members: tuple, label: str) -> Optional[str]:
    if value is None or value == "":
        return None
    if isinstance(value, str) and value in members:
        return value
    raise AssetRejected("invalid_request", f"{label} must be one of {', '.join(members)}")


def _file_ok(value) -> bool:
    return isinstance(value, str) and _FILE_RE.fullmatch(value) is not None


def _file_reason(value) -> str:
    if not isinstance(value, str) or not value:
        return "file is missing or not a non-empty string"
    return "file must be 1-512 characters relative to the manifest, without a leading '/', '\\' or a '..' segment"


def _key_reason() -> str:
    return ("not a reference key (1-200 characters; no ':', '\\' or control characters; "
            "not starting with '/', '.' or a space; no '..' segment; not ending with '/', a space "
            "or an image extension)")


def _text(value, max_len: int, min_len: int = 0) -> bool:
    return isinstance(value, str) and min_len <= len(value) <= max_len


def _positive_number(value) -> bool:
    return (isinstance(value, (int, float)) and not isinstance(value, bool)
            and math.isfinite(value) and value > 0)


# ---------------------------------------------------------------------------
# Reading
# ---------------------------------------------------------------------------


def unreadable_reason(data) -> Optional[str]:
    """The one-line warning for a manifest :func:`parse_manifest` cannot read; None otherwise.

    A value that is neither a dict nor a list is read as empty without a warning (None).
    """
    if not isinstance(data, dict):
        return None
    if data.get("format") == FORMAT_V2:
        if "assets" in data and not isinstance(data["assets"], dict):
            return 'asset manifest "assets" is not an object'
        return None
    if "format" in data:
        return f"unsupported asset manifest format {json.dumps(data['format'], ensure_ascii=False, default=str)}; update sdpm"
    if "icons" in data:
        return None if isinstance(data["icons"], list) else 'asset manifest "icons" is not a list'
    if "assets" in data:
        if isinstance(data["assets"], dict):
            return 'manifest has an "assets" object but no "format"; add "format": "sdpm-assets/2"'
        if not isinstance(data["assets"], list):
            return 'asset manifest "assets" is not a list'
    return None


def parse_manifest(data, *, default_source: str) -> Optional[ParsedManifest]:
    """``data`` (a decoded manifest.json) normalized to v2 items, or None when it cannot be read.

    For None, :func:`unreadable_reason` gives the warning to print (if any).
    """
    if isinstance(data, list):
        return _parse_v1(data, {}, default_source)
    if not isinstance(data, dict):
        return None
    if data.get("format") == FORMAT_V2:
        if "assets" in data and not isinstance(data["assets"], dict):
            return None
        return _parse_v2(data, default_source)
    if "format" in data:
        return None
    if "icons" in data:
        return _parse_v1(data["icons"], data, default_source) if isinstance(data["icons"], list) else None
    if "assets" in data:
        return _parse_v1(data["assets"], data, default_source) if isinstance(data["assets"], list) else None
    return _parse_v1([], data, default_source)


def _parse_v2(data: dict, default_source: str) -> ParsedManifest:
    problems: list[str] = []
    top = _clean_top(data, problems)
    parsed = ParsedManifest(
        version=2, source=top.get("source", default_source), description=top.get("description"),
        license=top.get("license"), managed_by=top.get("managedBy"), kind=top.get("kind"),
        recolor=top.get("recolor"), items={}, problems=problems,
    )
    if "attrs" in data:
        attrs = _clean_attrs(data["attrs"], "attrs", problems)
        if attrs is not None:
            parsed.attrs = attrs
    if "assets" not in data:
        problems.append('assets: missing; the manifest has no items')
        return parsed
    for key, raw in data["assets"].items():
        where = f"assets.{key}"
        if not isinstance(key, str) or KEY_RE.fullmatch(key) is None:
            _skip(parsed, where, _key_reason())
            continue
        if not isinstance(raw, dict):
            _skip(parsed, where, "the item is not an object")
            continue
        if not _file_ok(raw.get("file")):
            _skip(parsed, where, _file_reason(raw.get("file")))
            continue
        parsed.items[key] = _clean_item(raw, where, problems)
    return parsed


def _clean_top(data: dict, problems: list[str]) -> dict:
    out: dict[str, Any] = {}
    checks = (
        ("source", lambda v: _text(v, _MAX_SOURCE, 1), f"not a string of 1-{_MAX_SOURCE} characters"),
        ("description", lambda v: _text(v, _MAX_DESCRIPTION), f"not a string of at most {_MAX_DESCRIPTION} characters"),
        ("license", _license_ok, "not an SPDX-style licence expression of at most 200 characters"),
        ("managedBy", lambda v: v == "sdpm", 'not "sdpm"'),
        ("kind", lambda v: v in KINDS, f"not one of {', '.join(KINDS)}"),
        ("recolor", lambda v: isinstance(v, bool), "not true or false"),
    )
    for key, ok, reason in checks:
        if key not in data:
            continue
        if ok(data[key]):
            out[key] = data[key]
        else:
            problems.append(f"{key}: {reason}")
    return out


def _license_ok(value) -> bool:
    return isinstance(value, str) and len(value) <= _MAX_LICENSE and _LICENSE_RE.fullmatch(value) is not None


def _clean_item(raw: dict, where: str, problems: list[str]) -> dict:
    """The item's valid values; each invalid one is dropped and recorded. Unknown keys are ignored."""
    item: dict[str, Any] = {"file": raw["file"]}
    if "description" in raw:
        if _text(raw["description"], _MAX_DESCRIPTION):
            item["description"] = raw["description"]
        else:
            problems.append(f"{where}.description: not a string of at most {_MAX_DESCRIPTION} characters")
    for key, limit, max_len in (("tags", _MAX_TAGS, _MAX_WORD), ("aliases", _MAX_ALIASES, _MAX_ALIAS)):
        if key in raw:
            words = _clean_words(raw[key], limit, f"{where}.{key}", problems, max_len=max_len)
            if words is not None:
                item[key] = words
    rest = (
        ("kind", lambda v: v in KINDS, f"not one of {', '.join(KINDS)}"),
        ("background", lambda v: v in BACKGROUNDS, f"not one of {', '.join(BACKGROUNDS)}"),
        ("aspectRatio", _positive_number, "not a finite number greater than 0"),
        ("recolor", lambda v: isinstance(v, bool), "not true or false"),
        ("license", _license_ok, "not an SPDX-style licence expression of at most 200 characters"),
        ("creditText", lambda v: _text(v, _MAX_CREDIT), f"not a string of at most {_MAX_CREDIT} characters"),
        ("copyrightHolder", lambda v: _text(v, _MAX_CREDIT), f"not a string of at most {_MAX_CREDIT} characters"),
    )
    for key, ok, reason in rest:
        if key in raw:
            if ok(raw[key]):
                item[key] = raw[key]
            else:
                problems.append(f"{where}.{key}: {reason}")
    if "attrs" in raw:
        attrs = _clean_attrs(raw["attrs"], f"{where}.attrs", problems)
        if attrs is not None:
            item["attrs"] = attrs
    return item


def _clean_words(value, limit: int, where: str, problems: list[str],
                 max_len: int = _MAX_WORD) -> Optional[list[str]]:
    if not isinstance(value, list):
        problems.append(f"{where}: not a list of strings")
        return None
    words: list[str] = []
    for index, word in enumerate(value):
        if _text(word, max_len, 1):
            words.append(word)
        else:
            problems.append(f"{where}[{index}]: not a string of 1-{max_len} characters")
    if len(words) > limit:
        problems.append(f"{where}: more than {limit} entries; kept the first {limit}")
        words = words[:limit]
    return words


def _clean_attrs(value, where: str, problems: list[str]) -> Optional[dict]:
    if not isinstance(value, dict):
        problems.append(f"{where}: not an object")
        return None
    attrs: dict[str, dict] = {}
    for namespace, inner in value.items():
        if not isinstance(namespace, str) or NAMESPACE_RE.fullmatch(namespace) is None:
            problems.append(f"{where}.{namespace}: not a namespace (1-64 letters, digits, '.', '_' or '-')")
        elif not isinstance(inner, dict):
            problems.append(f"{where}.{namespace}: not an object")
        else:
            attrs[namespace] = dict(inner)
    return attrs


def _skip(parsed: ParsedManifest, where: str, reason: str) -> None:
    parsed.problems.append(f"{where}: {reason}; item skipped")
    parsed._skipped += 1


def _parse_v1(items: list, meta: dict, default_source: str) -> ParsedManifest:
    """A v1 manifest converted to v2 items: only what is written is copied.

    The v1 ``name`` (else the file stem) becomes the first alias when it differs from the key;
    ``tags`` stay tags and ``category`` / ``type`` go to ``attrs[<source>]``.
    """
    problems: list[str] = []
    source = meta.get("source")
    source = source if isinstance(source, str) and source else default_source
    description = meta.get("description") if isinstance(meta.get("description"), str) else None
    managed_by = meta.get("managedBy") if isinstance(meta.get("managedBy"), str) else None
    protected = meta.get("recolorProtected", False)
    parsed = ParsedManifest(
        version=1, source=source, description=description, license=None, managed_by=managed_by,
        kind=None, recolor=False if protected is True else None, items={}, problems=problems,
    )
    for index, raw in enumerate(items):
        where = f"icons[{index}]"
        if not isinstance(raw, dict):
            _skip(parsed, where, "the item is not an object")
            continue
        file = raw.get("file")
        if not _file_ok(file):
            _skip(parsed, where, _file_reason(file))
            continue
        key = file.rsplit(".", 1)[0]
        if not key:
            _skip(parsed, where, "the file name gives an empty reference key")
            continue
        if key in parsed.items:
            continue  # the first item of a key wins, as v1 resolution always did
        candidate = raw["name"] if isinstance(raw.get("name"), str) else Path(file).stem
        v2: dict[str, Any] = {"file": file}
        if candidate != key:
            v2["aliases"] = [candidate]
        for name in ("tags", "description", "aspectRatio"):
            if name in raw:
                v2[name] = raw[name]
        item = _clean_item(v2, f"assets.{key}", problems)
        attrs: dict[str, dict] = {}
        vendor = {name: raw[name] for name in ("category", "type") if isinstance(raw.get(name), str)}
        if vendor:
            attrs[source] = vendor
        if managed_by == "sdpm":
            record = {name: raw[name] for name in SDPM_FIELDS if name in raw}
            if record:
                attrs[SDPM_NS] = record
        if attrs:
            item["attrs"] = attrs
        if isinstance(protected, dict) and recolor_protected(protected, raw.get("type")):
            item["recolor"] = False
        parsed.items[key] = item
    return parsed


def problem_summary(label: str, parsed: ParsedManifest) -> Optional[str]:
    """One line for the log when ``parsed`` has problems: counts and the first problem."""
    if not parsed.problems:
        return None
    dropped = len(parsed.problems) - parsed._skipped
    parts = []
    if parsed._skipped:
        parts.append(f"skipped {parsed._skipped} item{'s' if parsed._skipped != 1 else ''}")
    if dropped:
        parts.append(f"dropped {dropped} value{'s' if dropped != 1 else ''}")
    return f"asset manifest {label}: {', '.join(parts)} (first: {parsed.problems[0]})"


def build_entries(parsed: ParsedManifest, *, files_dir: Optional[Path], source_kind: str,
                  source_name: Optional[str] = None, recolor_override=None,
                  force_protected: bool = False) -> list[dict]:
    """The entries resolution, search and the asset views read, one per item in manifest order.

    ``source_kind`` is the kind of source (builtin / user / external), not the asset's ``kind``.
    A truthy ``recolor_override`` (an extra source's ``recolorProtected``) replaces the manifest's
    ``recolor`` settings; ``force_protected`` protects every entry (user assets in a build scope).
    """
    entries = []
    for key, item in parsed.items.items():
        attrs = item.get("attrs", {})
        vendor = attrs.get(parsed.source, {})
        item_type = vendor.get("type") if isinstance(vendor.get("type"), str) else ""
        if recolor_override:
            protected = force_protected or recolor_protected(recolor_override, item_type)
        else:
            recolor = item.get("recolor")
            if recolor is None:
                recolor = parsed.recolor
            protected = force_protected or not (True if recolor is None else recolor)
        aliases = list(item.get("aliases", []))
        entry: dict[str, Any] = {
            "_key": key,
            "file": item["file"],
            "label": label_of(key, aliases),
            "description": item.get("description", ""),
            "tags": list(item.get("tags", [])),
            "aliases": aliases,
        }
        kind = item.get("kind", parsed.kind)
        if kind:
            entry["kind"] = kind
        if item.get("background"):
            entry["background"] = item["background"]
        entry["aspectRatio"] = item.get("aspectRatio", 1)
        license_ = item.get("license", parsed.license)
        if license_:
            entry["license"] = license_
        for name in ("creditText", "copyrightHolder"):
            if item.get(name):
                entry[name] = item[name]
        entry.update({
            "attrs": attrs,
            "_type": item_type,
            "_source": source_name or parsed.source,
            "_dir": files_dir,
            "_kind": source_kind,
            "_recolor_protected": protected,
        })
        entries.append(entry)
    return entries


# ---------------------------------------------------------------------------
# Writing
# ---------------------------------------------------------------------------


def dump_manifest(*, source: str, items: dict[str, dict], description=None, license=None,
                  managed_by=None, kind=None, recolor=None, attrs: Optional[dict] = None) -> dict:
    """A v2 manifest; the only way writers build one.

    Keys are written in a fixed order and None values are left out; ``items`` keep the caller's
    order. ``attrs`` is the top-level record by namespace. Raises ValueError (naming the key and
    the reason) when a key, a file or an ``attrs`` namespace would be dropped by :func:`parse_manifest`.
    """
    for namespace, inner in (attrs or {}).items():
        if not isinstance(namespace, str) or NAMESPACE_RE.fullmatch(namespace) is None:
            raise ValueError(f"attrs namespace {namespace!r}: not a namespace (1-64 letters, digits, '.', '_' or '-')")
        if not isinstance(inner, dict):
            raise ValueError(f"attrs namespace {namespace!r}: not an object")
    for key, item in items.items():
        if not isinstance(key, str) or KEY_RE.fullmatch(key) is None:
            raise ValueError(f"asset key {key!r}: {_key_reason()}")
        if not isinstance(item, dict):
            raise ValueError(f"asset key {key!r}: the item is not an object")
        if not _file_ok(item.get("file")):
            raise ValueError(f"asset key {key!r}: {_file_reason(item.get('file'))}")
    out: dict[str, Any] = {"$schema": SCHEMA_URL, "format": FORMAT_V2, "source": source}
    for name, value in (("description", description), ("license", license), ("managedBy", managed_by),
                        ("kind", kind), ("recolor", recolor), ("attrs", attrs)):
        if value is not None:
            out[name] = value
    out["assets"] = dict(items)
    return out


def web_item(*, ext: str, key: str, tags: list[str], description: str, kind: Optional[str],
             background: Optional[str], aspect_ratio: float, sdpm: dict, aliases: Sequence[str] = ()) -> dict:
    """An item the Web UI writes. ``aliases`` (the first is the label) are written only when there are any."""
    item: dict[str, Any] = {"file": f"{key}{ext}"}
    if aliases:
        item["aliases"] = list(aliases)
    item["tags"] = list(tags)
    item["description"] = description
    if kind:
        item["kind"] = kind
    if background:
        item["background"] = background
    item["aspectRatio"] = aspect_ratio
    item["attrs"] = {SDPM_NS: dict(sdpm)}
    return item
