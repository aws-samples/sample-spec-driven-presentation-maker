# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""The shape of ``pack.yaml`` and ``policy.yaml``.

``pack.yaml`` names the pack (``format``, ``name``, ``version``, ``description``).
``policy.yaml`` hides items and names the default style, template and theme. This module
checks every rule that holds for the file alone: types, lengths, unknown keys, duplicate
names and the form of ``hide.assets`` entries. Whether a hidden or default name exists is
checked by the caller, which knows the pack's items and the built-ins.

Both readers return every problem, one line each (``pack.yaml: homepage: is not a key of
format 1``), and no document when there is any problem.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Optional

from sdpm.knowledge.assets.manifest import KEY_RE
from sdpm.knowledge.assets.rules import SOURCE_NAME_RE

from . import limits
from .yaml_reader import YamlRefused, load_yaml

#: The format this version reads.
FORMAT = 1

_PACK_KEYS = ("format", "name", "version", "description")
_POLICY_KEYS = ("format", "hide", "defaultStyle", "defaultTemplate", "defaultTheme")
#: ``hide`` keys, in the order of :data:`limits.MAX_HIDDEN`.
HIDE_KEYS = ("styles", "templates", "themes", "assetSources", "assets")
_DIGITS = re.compile(r"[0-9]+")


@dataclass(frozen=True)
class PackMeta:
    """``pack.yaml``: what the pack is called and which version it is."""

    format: int
    name: str
    version: str
    description: str = ""


@dataclass(frozen=True)
class PolicyDoc:
    """``policy.yaml``: the names it hides (every key of :data:`HIDE_KEYS`) and its defaults."""

    hide: dict[str, tuple[str, ...]]
    default_style: Optional[str] = None
    default_template: Optional[str] = None
    default_theme: Optional[str] = None


def _has_control(text: str, allowed: str = "") -> bool:
    return any(unicodedata.category(ch) == "Cc" and ch not in allowed for ch in text)


def _load(data: bytes, label: str, max_bytes: int) -> tuple[Optional[dict], list[str]]:
    """The top-level mapping and its format problem, or ``None`` and the problems."""
    try:
        doc = load_yaml(data, label, max_bytes)
    except YamlRefused as refused:
        return None, [refused.reason]
    if not isinstance(doc, dict):
        return None, [f"{label}: the top level must be a mapping"]
    if "format" not in doc:
        return doc, [f"{label}: format is required"]
    value = doc["format"]
    if isinstance(value, str) and _DIGITS.fullmatch(value):
        number = int(value)
        if number > FORMAT:
            return None, [f"{label}: format {number} is newer than this version reads ({FORMAT}); update sdpm"]
        if number == FORMAT:
            return doc, []
    return doc, [f"{label}: format must be {FORMAT}"]


def _unknown(doc: dict, label: str, keys: tuple[str, ...], prefix: str = "") -> list[str]:
    return [f"{label}: {prefix}{key}: is not a key of format {FORMAT}" for key in doc if key not in keys]


def read_pack_yaml(data: bytes) -> tuple[Optional[PackMeta], list[str]]:
    """``pack.yaml`` read from ``data``, and every problem with it.

    A format newer than :data:`FORMAT` is the only problem reported: its keys may differ.
    """
    label = "pack.yaml"
    doc, problems = _load(data, label, limits.MAX_PACK_YAML_BYTES)
    if doc is None:
        return None, problems
    problems += _unknown(doc, label, _PACK_KEYS)

    name = doc.get("name")
    if name is None:
        problems.append(f"{label}: name is required")
    elif not isinstance(name, str) or not 1 <= len(name) <= limits.MAX_NAME:
        problems.append(f"{label}: name must be 1 to {limits.MAX_NAME} characters")
    elif _has_control(name):
        problems.append(f"{label}: name must not hold control characters")

    version = doc.get("version")
    if version is None:
        problems.append(f"{label}: version is required")
    elif not isinstance(version, str) or not limits.VERSION_RE.fullmatch(version):
        problems.append(f"{label}: version must be 1 to 32 characters of 0-9, A-Z, a-z, '.', '+' and '-'")

    description = doc.get("description", "")
    if not isinstance(description, str) or len(description) > limits.MAX_DESCRIPTION:
        problems.append(f"{label}: description must be text of at most {limits.MAX_DESCRIPTION} characters")
    elif _has_control(description, allowed="\n"):
        problems.append(f"{label}: description must not hold control characters other than line breaks")

    if problems:
        return None, problems
    return PackMeta(format=FORMAT, name=name, version=version, description=description), []


def _hidden_asset_problems(label: str, item: str) -> list[str]:
    source, slash, key = item.partition("/")
    if not slash:
        return [f"{label}: hide.assets: '{item}' is not <source>/<key>"]
    problems = []
    if not SOURCE_NAME_RE.fullmatch(source):
        problems.append(f"{label}: hide.assets: '{item}': '{source}' is not an asset source name")
    if not KEY_RE.fullmatch(key):
        problems.append(f"{label}: hide.assets: '{item}': '{key}' is not an asset key")
    return problems


def _hide(doc: dict, label: str) -> tuple[dict[str, tuple[str, ...]], list[str]]:
    hide: dict[str, tuple[str, ...]] = {key: () for key in HIDE_KEYS}
    if "hide" not in doc:
        return hide, []
    section = doc["hide"]
    if not isinstance(section, dict):
        return hide, [f"{label}: hide must be a mapping"]
    problems = _unknown(section, label, HIDE_KEYS, prefix="hide.")
    for key in HIDE_KEYS:
        if key not in section:
            continue
        names = section[key]
        if not isinstance(names, list) or not all(isinstance(name, str) for name in names):
            problems.append(f"{label}: hide.{key} must be a list of names")
            continue
        if len(names) > limits.MAX_HIDDEN[key]:
            problems.append(f"{label}: hide.{key} lists more than {limits.MAX_HIDDEN[key]} names")
        seen: set[str] = set()
        for name in names:
            if name in seen:
                problems.append(f"{label}: hide.{key}: '{name}' is listed twice")
            seen.add(name)
            if key == "assets":
                problems += _hidden_asset_problems(label, name)
        hide[key] = tuple(names)
    return hide, problems


def read_policy_yaml(data: bytes) -> tuple[Optional[PolicyDoc], list[str]]:
    """``policy.yaml`` read from ``data``, and every problem with it.

    A format newer than :data:`FORMAT` is the only problem reported: its keys may differ.
    """
    label = "policy.yaml"
    doc, problems = _load(data, label, limits.MAX_POLICY_YAML_BYTES)
    if doc is None:
        return None, problems
    problems += _unknown(doc, label, _POLICY_KEYS)
    hide, hide_problems = _hide(doc, label)
    problems += hide_problems
    defaults = {}
    for key in ("defaultStyle", "defaultTemplate", "defaultTheme"):
        value = doc.get(key)
        if value is not None and not isinstance(value, str):
            problems.append(f"{label}: {key} must be a name")
        defaults[key] = value
    if problems:
        return None, problems
    return PolicyDoc(hide=hide, default_style=defaults["defaultStyle"],
                     default_template=defaults["defaultTemplate"], default_theme=defaults["defaultTheme"]), []
