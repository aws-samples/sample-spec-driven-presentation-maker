# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""The views' fallback palette is the Web UI's.

``base.css`` spells each colour out as a ``light-dark(LIGHT, DARK)`` pair, because the views
cannot load the Web UI's stylesheet. This reads both files and fails when a pair drifts from
the Web UI token it stands for: dark from ``:root`` in ``globals.css``, light from
``[data-theme="light"]`` over it.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
BASE_CSS = ROOT / "sdpm" / "sdpm" / "tools" / "apps" / "views" / "base.css"
GLOBALS_CSS = ROOT / "web-ui" / "src" / "app" / "globals.css"

# view token -> Web UI token (design §3.4).
MAPPED = {
    "--bg": "--background",
    "--surface": "--card",
    "--thumb": "--muted",
    "--fg": "--foreground",
    "--muted": "--foreground-muted",
    "--line": "--border",
    "--fill": "--primary",
    "--on-fill": "--primary-foreground",
    "--accent": "--agent-layout",
    "--bad": "--state-error",
    "--good": "--agent-content",
    "--human": "--human",
    "--human-ink": "--human-ink",
}


def _strip_comments(css: str) -> str:
    return re.sub(r"/\*.*?\*/", "", css, flags=re.S)


def _split_top(text: str, sep: str) -> list[str]:
    """``text`` split at every ``sep`` outside parentheses."""
    parts, depth, start = [], 0, 0
    for i, ch in enumerate(text):
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        elif ch == sep and depth == 0:
            parts.append(text[start:i])
            start = i + 1
    parts.append(text[start:])
    return [p.strip() for p in parts if p.strip()]


def _blocks(css: str) -> list[tuple[str, str]]:
    """``(prelude, body)`` of every top-level rule, nested rules left inside their body."""
    out, depth, start, open_at = [], 0, 0, 0
    for i, ch in enumerate(css):
        if ch == "{":
            if depth == 0:
                open_at = i
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                out.append((css[start:open_at].strip(), css[open_at + 1:i]))
                start = i + 1
    return out


def _declarations(body: str) -> dict[str, str]:
    """The custom properties declared directly in ``body`` (nested rules skipped)."""
    out = {}
    for decl in _split_top(_without_nested(body), ";"):
        name, _, value = decl.partition(":")
        if name.strip().startswith("--"):
            out[name.strip()] = " ".join(value.split())
    return out


def _without_nested(body: str) -> str:
    out, depth = [], 0
    for ch in body:
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
        elif depth == 0:
            out.append(ch)
    return "".join(out)


def _web_ui() -> tuple[dict[str, str], dict[str, str]]:
    dark: dict[str, str] = {}
    light_only: dict[str, str] = {}
    for prelude, body in _blocks(_strip_comments(GLOBALS_CSS.read_text(encoding="utf-8"))):
        if prelude == ":root":
            dark.update(_declarations(body))
        elif prelude == '[data-theme="light"]':
            light_only.update(_declarations(body))
    return dark, {**dark, **light_only}


def _fallback(value: str) -> str:
    """What a ``var(--host, FALLBACK)`` falls back to, or the value itself."""
    match = re.fullmatch(r"var\(\s*--[\w-]+\s*,(.*)\)", value)
    return match.group(1).strip() if match else value


def _base() -> tuple[dict[str, str], dict[str, tuple[str, str]]]:
    """The old-engine line's values and the ``light-dark()`` pairs, by view token."""
    plain: dict[str, str] = {}
    pairs: dict[str, tuple[str, str]] = {}
    for prelude, body in _blocks(_strip_comments(BASE_CSS.read_text(encoding="utf-8"))):
        if prelude == ":root":
            plain.update({k: _fallback(v) for k, v in _declarations(body).items()})
        elif prelude.startswith("@supports") and "light-dark" in prelude:
            for inner_prelude, inner in _blocks(body):
                if inner_prelude != ":root":
                    continue
                for name, value in _declarations(inner).items():
                    match = re.fullmatch(r"light-dark\((.*)\)", _fallback(value))
                    if match:
                        light, dark = _split_top(match.group(1), ",")
                        pairs[name] = (light, dark)
    return plain, pairs


WEB_DARK, WEB_LIGHT = _web_ui()
BASE_PLAIN, BASE_PAIRS = _base()


@pytest.mark.parametrize(("view", "web"), MAPPED.items())
def test_the_dark_and_light_fallbacks_are_the_web_uis(view: str, web: str) -> None:
    assert view in BASE_PAIRS, f"{view} has no light-dark() fallback in base.css"
    assert web in WEB_DARK, f"{web} is not in globals.css :root"
    assert BASE_PAIRS[view] == (WEB_LIGHT[web], WEB_DARK[web])


@pytest.mark.parametrize(("view", "web"), MAPPED.items())
def test_an_engine_without_light_dark_gets_the_light_half(view: str, web: str) -> None:
    assert BASE_PLAIN.get(view) == WEB_LIGHT[web]

