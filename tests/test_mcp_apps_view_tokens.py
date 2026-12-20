# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""The Web UI and the MCP Apps views read one palette, ``tokens.css``.

``tokens.css`` is generated from the default colour theme (``sdpm.knowledge.themes``) by
``make tokens``, once as ``sdpm/sdpm/tools/apps/views/tokens.css`` for the views and once as
``web-ui/src/app/tokens.css`` for the Web UI's build, which sees ``web-ui/`` alone; the other
themes go to ``web-ui/src/app/themes.css`` and the list of themes to
``web-ui/src/lib/themes.generated.json``. Each colour is there as ``--dark-NAME`` and
``--light-NAME``. ``globals.css`` takes one of the two by its data-theme, and ``base.css``
takes both as a ``light-dark()`` pair. These tests hold the wiring: the generated files are
what the themes give, and no value is written anywhere else. Whether the values can be read
is ``tests/test_themes.py``.
"""

from __future__ import annotations

import importlib.util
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
    "--accent": "here",
    "--bad": "danger-text",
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


def _build_theme_tokens():
    """``scripts/build_theme_tokens.py`` (``make tokens``), as a module."""
    spec = importlib.util.spec_from_file_location("build_theme_tokens", ROOT / "scripts" / "build_theme_tokens.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _generated() -> dict[Path, str]:
    """What ``make tokens`` writes, by path."""
    return _build_theme_tokens().outputs()


def test_the_generated_files_are_what_the_themes_give() -> None:
    generated = _generated()
    assert {path.relative_to(ROOT).as_posix() for path in generated} == {
        "sdpm/sdpm/tools/apps/views/tokens.css",
        "web-ui/src/app/tokens.css",
        "web-ui/src/app/themes.css",
        "web-ui/src/lib/themes.generated.json",
    }
    for path, text in generated.items():
        assert path.read_text(encoding="utf-8") == text, (
            f"{path.relative_to(ROOT).as_posix()} is not what the colour themes give: run `make tokens`")


def test_a_bundled_theme_that_fails_its_checks_stops_the_build(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    """``make tokens`` writes nothing while a bundled theme cannot be used, and says why."""
    build = _build_theme_tokens()
    themes = build.themes
    failing = themes.load(ROOT / "tests" / "fixtures" / "themes" / "pale-supporting-text.json")
    bundled = themes.builtin()
    monkeypatch.setattr(themes, "builtin", lambda: [*bundled, failing])
    monkeypatch.setattr(build, "ROOT", tmp_path)

    with pytest.raises(themes.ThemeRefused) as refused:
        build.outputs()
    assert "pale-supporting-text: dark: foreground-muted on background is 3.73:1, needs 4.5:1" in refused.value.reasons

    assert build.main() == 1
    err = capsys.readouterr().err
    assert "nothing was written" in err
    assert "  pale-supporting-text: dark: foreground-muted on background is 3.73:1, needs 4.5:1" in err
    assert list(tmp_path.rglob("*")) == []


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
    # The other themes, after the default one they override.
    assert text.index('@import "./tokens.css";') < text.index('@import "./themes.css";')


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


def _served_tokens(view: str) -> tuple[str, dict[str, str]]:
    """The rule a served view declares its tokens in, and what it declares."""
    html = apps.view_html(view, built=view == apps.DECK_VIEWER)
    assert "__SDPM_TOKENS__" not in html
    rules = re.findall(r":root\{--font-ja:[^}]*\}", html)
    assert len(rules) == 1, f"{view} declares its tokens {len(rules)} times"
    return rules[0], _declarations(rules[0][len(":root{"):-1])


@pytest.mark.parametrize("view", ["style-gallery", "deck-viewer"])
def test_a_served_view_declares_exactly_the_tokens_it_reads(view: str) -> None:
    """tokens.css holds every colour of the Web UI; a view draws with a few. It carries those
    and no other, each with the value tokens.css gives it."""
    _, declared = _served_tokens(view)
    read = set(re.findall(r"var\(\s*(--(?:dark|light)-[\w-]+)", apps.view_html(view, built=view == apps.DECK_VIEWER)))
    assert read, f"{view} reads no token"
    assert set(declared) == read | {"--font-ja"}
    assert declared == {name: TOKENS[name] for name in declared}
    # Both halves of each colour the fallbacks pair up (base.css, which the gallery is drawn with).
    if view == "style-gallery":
        assert {name[len("--dark-"):] for name in read if name.startswith("--dark-")} == set(MAPPED.values())
        assert {name[len("--light-"):] for name in read if name.startswith("--light-")} == set(MAPPED.values())


@pytest.mark.parametrize("view", ["style-gallery"])
def test_the_token_block_of_a_served_view_is_under_2_kb(view: str) -> None:
    rule, _ = _served_tokens(view)
    assert len(rule.encode("utf-8")) < 2048
    assert len(rule.encode("utf-8")) < len(TOKENS_CSS.read_bytes()) / 4


def test_a_view_that_reads_no_token_gets_the_type_alone() -> None:
    assert apps.view_tokens(TOKENS_CSS.read_text(encoding="utf-8"), "<p>no colour</p>") == (
        ":root{--font-ja:" + TOKENS["--font-ja"] + "}")
