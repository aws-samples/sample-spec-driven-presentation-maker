# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""The theme file, format 1: one JSON object of colour values and a short name.

A theme states roles (the ground, the main text, the "here" colour, and optionally more) for
the dark and the light brightness. It holds values only: every colour is read by full match
(:func:`sdpm.knowledge.themes.colour.parse`) and kept as numbers, so nothing a file says is
ever copied into a stylesheet. A colour is opaque unless it is ``line`` or, under
``overrides``, a tint or a hairline (:data:`sdpm.knowledge.themes.derive.TRANSLUCENT`). A file that is not exactly this shape is refused with every
reason found (:class:`ThemeRefused`); the one exception is a name under ``overrides`` that
this reader does not know, which is skipped and reported as a notice, so a theme written for
other token names still loads.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .colour import Colour, NotAColour, parse
from .derive import BRIGHTNESSES, TOKENS, TRANSLUCENT

#: The format this reader writes and the highest it reads. A file of a higher format is
#: refused; adding or changing a role raises it.
FORMAT = 1
MAX_BYTES = 32 * 1024
MAX_NAME = 40
KINDS = ("builtin", "org", "user")

_ID = re.compile(r"[a-z][a-z0-9-]{0,31}")
_KEYS = ("format", "id", "name", *BRIGHTNESSES)
REQUIRED = ("ground", "text", "here")
#: Roles that are one colour. ``line`` may be translucent.
COLOUR_ROLES = (*REQUIRED, "nav", "surface", "panel", "hover", "textSecondary", "textMuted", "line",
                "hereFill", "hereInk", "navHere", "comment", "error", "warning", "success", "info")
AGENTS = ("layout", "content", "visual", "data", "decorator")
CHAPTERS = 6
_ROLES = (*COLOUR_ROLES, "agents", "chapters", "overrides")


class ThemeRefused(ValueError):
    """The file is not a theme this reader accepts. ``reasons`` says why, every reason."""

    def __init__(self, reasons: list[str]) -> None:
        self.reasons = tuple(reasons)
        super().__init__("; ".join(reasons))


@dataclass(frozen=True)
class Roles:
    """What a theme states for one brightness."""

    colours: Mapping[str, Colour]
    agents: Mapping[str, Colour] = field(default_factory=dict)
    chapters: tuple[Colour, ...] = ()
    overrides: Mapping[str, Colour] = field(default_factory=dict)


@dataclass(frozen=True)
class Theme:
    id: str
    name: str
    kind: str
    format: int
    dark: Roles
    light: Roles
    #: What was skipped while reading (unknown ``overrides`` names).
    notices: tuple[str, ...] = ()

    def roles(self, brightness: str) -> Roles:
        return self.dark if brightness == "dark" else self.light


def _plain(value: object) -> str:
    """A value from the file as it goes into a reason: cut short, no control character."""
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=True, default=str)
    text = "".join(ch if ch.isprintable() else "?" for ch in text)
    return f"{text[:40]}…" if len(text) > 40 else text


def _colour(value: object, where: str, reasons: list[str], *, alpha: bool = False) -> Colour | None:
    try:
        return parse(value, alpha=alpha)
    except NotAColour as error:
        reasons.append(f'{where}: "{_plain(value)}" {error}')
        return None


def _roles(data: object, brightness: str, reasons: list[str], notices: list[str]) -> Roles:
    if not isinstance(data, Mapping):
        reasons.append(f"{brightness}: is missing or not an object")
        return Roles({})
    for role in data:
        if role not in _ROLES:
            reasons.append(f"{brightness}.{_plain(role)}: is not a role of format {FORMAT}")
    for role in REQUIRED:
        if role not in data:
            reasons.append(f"{brightness}.{role}: is required")
    colours = {}
    for role in COLOUR_ROLES:
        if role in data:
            colour = _colour(data[role], f"{brightness}.{role}", reasons, alpha=role == "line")
            if colour is not None:
                colours[role] = colour

    agents: dict[str, Colour] = {}
    stated = data.get("agents", {})
    if not isinstance(stated, Mapping):
        reasons.append(f"{brightness}.agents: is not an object")
        stated = {}
    for name, value in stated.items():
        if name not in AGENTS:
            reasons.append(f"{brightness}.agents.{_plain(name)}: is not an agent ({', '.join(AGENTS)})")
            continue
        colour = _colour(value, f"{brightness}.agents.{name}", reasons)
        if colour is not None:
            agents[name] = colour

    chapters: list[Colour] = []
    if "chapters" in data:
        stated = data["chapters"]
        if not isinstance(stated, list) or len(stated) != CHAPTERS:
            reasons.append(f"{brightness}.chapters: is not a list of {CHAPTERS} colours")
        else:
            found = [_colour(value, f"{brightness}.chapters[{i}]", reasons) for i, value in enumerate(stated)]
            chapters = [colour for colour in found if colour is not None]

    overrides: dict[str, Colour] = {}
    stated = data.get("overrides", {})
    if not isinstance(stated, Mapping):
        reasons.append(f"{brightness}.overrides: is not an object")
        stated = {}
    for name, value in stated.items():
        if name not in TOKENS:
            notices.append(f"{brightness}.overrides.{_plain(name)}: is not a token this version draws with; skipped")
            continue
        colour = _colour(value, f"{brightness}.overrides.{name}", reasons, alpha=name in TRANSLUCENT)
        if colour is not None:
            overrides[name] = colour
    return Roles(colours, agents, tuple(chapters), overrides)


def _read(source: Path) -> bytes:
    try:
        if source.stat().st_size > MAX_BYTES:
            raise ThemeRefused([f"the file is larger than {MAX_BYTES // 1024} KB"])
        return source.read_bytes()
    except OSError as error:
        raise ThemeRefused([f"cannot read {source.name}: {error.strerror or error}"]) from None


def load(source: Mapping[str, Any] | str | bytes | Path, kind: str = "builtin") -> Theme:
    """The theme in ``source``: a file (``Path``), JSON text, or the object already parsed.

    ``kind`` says where the theme comes from (``builtin``, ``org``, ``user``); it is not in
    the file. Raises :class:`ThemeRefused` with every reason when the file is not a theme.
    """
    if kind not in KINDS:
        raise ValueError(f"kind is one of {', '.join(KINDS)}")
    if isinstance(source, Path):
        source = _read(source)
    if isinstance(source, (str, bytes)):
        if len(source.encode("utf-8") if isinstance(source, str) else source) > MAX_BYTES:
            raise ThemeRefused([f"the file is larger than {MAX_BYTES // 1024} KB"])
        try:
            source = json.loads(source)
        except (ValueError, RecursionError):
            raise ThemeRefused(["the file is not JSON"]) from None
    if not isinstance(source, Mapping):
        raise ThemeRefused(["the file is not a JSON object"])
    data = source

    version = data.get("format")
    if isinstance(version, bool) or not isinstance(version, int) or version < 1:
        raise ThemeRefused(["format: is not a whole number from 1"])
    if version > FORMAT:
        raise ThemeRefused([f"format: this version reads format {FORMAT} and earlier; the file is format {version}"])

    reasons: list[str] = []
    notices: list[str] = []
    for key in data:
        if key not in _KEYS:
            reasons.append(f"{_plain(key)}: is not a key of format {FORMAT}")
    theme_id, name = data.get("id"), data.get("name")
    if not isinstance(theme_id, str) or not _ID.fullmatch(theme_id):
        reasons.append("id: is not a lower-case letter followed by up to 31 of a-z, 0-9 and -")
    if not isinstance(name, str) or not name.strip():
        reasons.append("name: is missing")
    elif len(name) > MAX_NAME or not name.isprintable():
        reasons.append(f"name: is longer than {MAX_NAME} characters or holds a control character")
    dark = _roles(data.get("dark"), "dark", reasons, notices)
    light = _roles(data.get("light"), "light", reasons, notices)
    if reasons:
        raise ThemeRefused(reasons)
    return Theme(str(theme_id), str(name), kind, version, dark, light, tuple(notices))
