# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""The Web UI and the MCP Apps views read one palette, ``tokens.css``.

The source is ``sdpm/sdpm/tools/apps/views/tokens.css``; ``web-ui/src/app/tokens.css`` is the
copy ``make tokens`` writes for the Web UI's build, which sees ``web-ui/`` alone. Each colour is
there as ``--dark-NAME`` and ``--light-NAME``. ``globals.css`` takes one of the two by its
data-theme, and ``base.css`` takes both as a ``light-dark()`` pair. These tests hold the
wiring: no value is written anywhere but ``tokens.css``.
"""

from __future__ import annotations

import math
import re
from pathlib import Path

import pytest

from sdpm.tools import apps

ROOT = Path(__file__).resolve().parents[1]
VIEWS = ROOT / "sdpm" / "sdpm" / "tools" / "apps" / "views"
TOKENS_CSS = VIEWS / "tokens.css"
BASE_CSS = VIEWS / "base.css"
WEB_UI_TOKENS_CSS = ROOT / "web-ui" / "src" / "app" / "tokens.css"
GLOBALS_CSS = ROOT / "web-ui" / "src" / "app" / "globals.css"
THEME_NAMES_CSS = ROOT / "web-ui" / "src" / "app" / "theme-names.css"

# view token -> the tokens.css colour it falls back to (design §3.4).
MAPPED = {
    "--bg": "background",
    "--surface": "card",
    "--thumb": "muted",
    "--fg": "foreground",
    "--muted": "foreground-muted",
    "--line": "border",
    "--fill": "primary",
    "--on-fill": "primary-foreground",
    "--accent": "agent-layout",
    "--bad": "destructive",
    "--good": "agent-content",
    "--human": "human",
    "--human-ink": "human-ink",
    "--human-text": "human-text",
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


def _declarations(body: str) -> dict[str, str]:
    """The custom properties declared directly in ``body`` (nested rules skipped)."""
    out = {}
    for decl in _split_top(_without_nested(body), ";"):
        name, _, value = decl.partition(":")
        if name.strip().startswith("--"):
            out[name.strip()] = " ".join(value.split())
    return out


def _rule(path: Path, prelude: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for found, body in _blocks(_strip_comments(path.read_text(encoding="utf-8"))):
        if found == prelude:
            out.update(_declarations(body))
    return out


TOKENS = _rule(TOKENS_CSS, ":root")
COLOURS = sorted(name[len("--dark-"):] for name in TOKENS if name.startswith("--dark-"))
WEB_DARK = _rule(GLOBALS_CSS, ":root")
WEB_LIGHT = _rule(GLOBALS_CSS, '[data-theme="light"]')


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


BASE_PLAIN, BASE_PAIRS = _base()


def test_the_web_uis_copy_is_the_source() -> None:
    assert WEB_UI_TOKENS_CSS.read_bytes() == TOKENS_CSS.read_bytes(), (
        "web-ui/src/app/tokens.css differs from sdpm/sdpm/tools/apps/views/tokens.css: run `make tokens`"
    )


def test_every_colour_has_both_halves() -> None:
    assert COLOURS
    for name in COLOURS:
        assert f"--light-{name}" in TOKENS, name
    assert all(n.startswith(("--dark-", "--light-")) or n == "--font-ja" for n in TOKENS)


def test_globals_css_imports_the_copy() -> None:
    text = _strip_comments(GLOBALS_CSS.read_text(encoding="utf-8"))
    assert '@import "./tokens.css";' in text


@pytest.mark.parametrize("name", COLOURS)
def test_the_web_ui_reads_each_colour_from_tokens_css(name: str) -> None:
    assert WEB_DARK.get(f"--{name}") == f"var(--dark-{name})"
    assert WEB_LIGHT.get(f"--{name}") == f"var(--light-{name})"


def test_every_colour_the_web_ui_hands_tailwind_is_in_tokens_css() -> None:
    # The names are in a file of their own, which globals.css imports.
    assert '@import "./theme-names.css";' in _strip_comments(GLOBALS_CSS.read_text(encoding="utf-8"))
    theme = next(body for prelude, body in _blocks(_strip_comments(THEME_NAMES_CSS.read_text(encoding="utf-8")))
                 if prelude.endswith("@theme inline"))
    read = {m.group(1) for m in re.finditer(r"--color-[\w-]+:\s*var\(--([\w-]+)\)", theme)}
    assert read == set(COLOURS)


def test_the_web_uis_fonts_read_the_japanese_stack() -> None:
    for name in ("--font-ui", "--font-display"):
        assert WEB_DARK[name] == "var(--font-geist), var(--font-ja), sans-serif"
    assert "var(--font-ja)" in BASE_CSS.read_text(encoding="utf-8")


@pytest.mark.parametrize(("view", "token"), MAPPED.items())
def test_a_views_fallback_is_the_tokens_light_dark_pair(view: str, token: str) -> None:
    assert token in COLOURS, f"{token} is not in tokens.css"
    assert BASE_PAIRS.get(view) == (f"var(--light-{token})", f"var(--dark-{token})")


@pytest.mark.parametrize(("view", "token"), MAPPED.items())
def test_an_engine_without_light_dark_gets_the_light_half(view: str, token: str) -> None:
    assert BASE_PLAIN.get(view) == f"var(--light-{token})"


@pytest.mark.parametrize("view", ["style-gallery", "deck-viewer"])
def test_a_served_view_carries_tokens_css(view: str) -> None:
    html = apps.view_html(view)
    assert "__SDPM_TOKENS__" not in html
    assert TOKENS_CSS.read_text(encoding="utf-8") in html


# --- text colours are readable on both grounds ---------------------------------------------


def _luminance(value: str) -> float:
    """WCAG relative luminance of an opaque ``oklch(L C H)``."""
    match = re.fullmatch(r"oklch\(\s*([\d.]+)\s+([\d.]+)\s+([\d.]+)\s*\)", value)
    assert match, value
    lightness, chroma, hue = (float(g) for g in match.groups())
    a, b = chroma * math.cos(math.radians(hue)), chroma * math.sin(math.radians(hue))
    l_ = (lightness + 0.3963377774 * a + 0.2158037573 * b) ** 3
    m_ = (lightness - 0.1055613458 * a - 0.0638541728 * b) ** 3
    s_ = (lightness - 0.0894841775 * a - 1.2914855480 * b) ** 3
    rgb = (
        4.0767416621 * l_ - 3.3077115913 * m_ + 0.2309699292 * s_,
        -1.2684380046 * l_ + 2.6097574011 * m_ - 0.3413193965 * s_,
        -0.0041960863 * l_ - 0.7034186147 * m_ + 1.7076147010 * s_,
    )
    r, g, b_ = (min(1.0, max(0.0, c)) for c in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b_


def _contrast(fore: str, back: str) -> float:
    hi, lo = sorted((_luminance(fore), _luminance(back)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


# The view's 12-14 px words in an error's colour and in the human's (a callout's marker, a
# check's warning, a comment's author): WCAG AA asks 4.5:1 of text that size. --human is a
# fill and not among them: it is 1.38:1 on the light ground.
@pytest.mark.parametrize("scheme", ["dark", "light"])
@pytest.mark.parametrize("view", ["--bad", "--human-text"])
@pytest.mark.parametrize("ground", ["--bg", "--surface"])
def test_text_in_a_state_colour_is_readable_on_the_fallback_ground(scheme: str, view: str, ground: str) -> None:
    fore = TOKENS[f"--{scheme}-{MAPPED[view]}"]
    back = TOKENS[f"--{scheme}-{MAPPED[ground]}"]
    assert _contrast(fore, back) >= 4.5
