# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""The text of the generated files, from themes.

``scripts/build_theme_tokens.py`` (``make tokens``) writes what these return. Every colour
is written from its numbers (:meth:`sdpm.knowledge.themes.colour.Colour.css`), and a theme's
id goes into a selector only after :mod:`.format` matched it against its pattern.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from .derive import BRIGHTNESSES, TOKENS, WORD_TINTS, derive
from .format import FORMAT, Theme

FONT_JA = '"Hiragino Sans", "Hiragino Kaku Gothic ProN", "Noto Sans JP", "Yu Gothic UI", Meiryo'

_TOKENS_HEADER = """\
/* The colours and the type that the Web UI and sdpm's MCP Apps views are drawn with: one
   definition, read by both. Each colour is here twice, as it is in the dark scheme (--dark-*)
   and in the light one (--light-*). The Web UI takes one of the two by its data-theme
   (globals.css); a view takes both, as a light-dark() pair resolved against its colour scheme
   (base.css), because its scheme is the host's or the system's and is known only where the
   colour is used. These are the colours globals.css hands Tailwind (@theme inline). The values
   of the storyboard, the hearing card and the SDPM mark are in this file too; globals.css
   composes them, and the shadows and the gradients stay there. --font-ja is the Japanese
   fallback after each one's Latin face.

   Generated: do not edit. The values are the default colour theme "{id}", derived from
   sdpm/sdpm/knowledge/themes/builtin/{id}.json by `make tokens`
   (scripts/build_theme_tokens.py). This file is written twice. One is
   sdpm/sdpm/tools/apps/views/tokens.css, in the sdpm package, where a view finds it in every
   install, one with no Node and no web-ui included. The other is web-ui/src/app/tokens.css:
   the Web UI's build sees web-ui/ alone (the AWS stack bundles that directory by itself). The
   other themes are in web-ui/src/app/themes.css. Edit the theme and run `make tokens`; the
   tests fail while a generated file differs from what the themes give. */
"""

_THEMES_HEADER = """\
/* The colour themes other than the default one: the same names as tokens.css, set while
   <html data-color-theme="ID"> names the theme. The default theme is tokens.css itself and
   needs no attribute.

   Generated: do not edit. Each block is derived from sdpm/sdpm/knowledge/themes/builtin/ID.json
   by `make tokens` (scripts/build_theme_tokens.py); the tests fail while this file differs
   from what the themes give. */
"""

# A note above the token it explains (tokens.css only).
_NOTES = {
    "agent-neutral": "An agent with no hue of its own.",
    "agent-content-text": "An agent colour as small words on a tint (inline code, the hearing card's badge), as\n"
                          "     human-text is to human.",
    "here": 'What marks where the reader is: the current tab, the selection, focus. here is a line, a\n'
            '     word or an icon; here-text is the word on a tint of here (a soft button); primary is the\n'
            '     same idea as a fill, with primary-foreground on it.',
    "neutral-soft": "A soft surface with no hue (the reader's own bubble, the tile of a plain icon).",
    "inverse": "The strongest neutral (slide numbers, tooltips); primary is the main button.",
    "danger": "Status roles. The bare name is the fill and the line; -text is the colour of words and\n"
              "     icons on the ground (as human / human-text). attention draws the eye (a favourite's\n"
              "     star, a warning's icon).",
    "overlay": "What a translucent tint or hairline is a share of (globals.css mixes it with transparent).",
    "slide-edge": "The hairline around a slide and a thumbnail.",
    "nav": "The navigation: its ground and what is drawn on it.",
    "chapter-1": "Chapters of an outline.",
    "storyboard-ink-2": "Storyboard: the second and third strengths of text on the paper.",
    "hearing-option": "Hearing card: the ground of an option row.",
    "mark-visual": "SDPM mark: the app icon's three hues, darker on a light ground.",
}


def _pairs(theme: Theme) -> list[tuple[str, str, str]]:
    """``(token, dark value, light value)`` for every token."""
    dark, light = (derive(theme, brightness) for brightness in BRIGHTNESSES)
    return [(name, dark[name].css(), light[name].css()) for name in TOKENS]


def tokens_css(theme: Theme) -> str:
    """``tokens.css``: every token of ``theme`` (the default one) in ``:root``."""
    lines = [_TOKENS_HEADER.format(id=theme.id) + ":root {", f"  --font-ja: {FONT_JA};"]
    for name, dark, light in _pairs(theme):
        if name in _NOTES:
            lines.append(f"  /* {_NOTES[name]} */")
        lines += [f"  --dark-{name}: {dark};", f"  --light-{name}: {light};"]
    return "\n".join([*lines, "}"]) + "\n"


def themes_css(themes: Iterable[Theme]) -> str:
    """``themes.css``: one ``:root[data-color-theme="<id>"]`` block per theme, every token in
    each, literal values only."""
    blocks = []
    for theme in themes:
        lines = [f':root[data-color-theme="{theme.id}"] {{']
        for name, dark, light in _pairs(theme):
            lines += [f"  --dark-{name}: {dark};", f"  --light-{name}: {light};"]
        blocks.append("\n".join([*lines, "}"]))
    return _THEMES_HEADER + "\n\n".join(blocks) + "\n"


def token_table(theme: Theme) -> dict[str, dict[str, str]]:
    """Every token of ``theme`` per brightness, ``{"dark": {name: value}, "light": {...}}``, the
    values written as the stylesheets write them."""
    dark, light = {}, {}
    for name, dark_value, light_value in _pairs(theme):
        dark[name], light[name] = dark_value, light_value
    return {"dark": dark, "light": light}


def manifest_entry(theme: Theme) -> dict[str, Any]:
    """One theme as :func:`manifest` lists it: id, name, kind, the browser chrome colour (the
    navigation's ground) and five swatches, per brightness, each ``#rrggbb``."""
    chrome, swatch = {}, {}
    for brightness in BRIGHTNESSES:
        tokens = derive(theme, brightness)
        ground = tokens["background"]
        chrome[brightness] = tokens["nav"].over(ground).hex()
        swatch[brightness] = {
            part: tokens[token].over(ground).hex()
            for part, token in (("ground", "background"), ("nav", "nav"), ("surface", "card"),
                                ("text", "foreground"), ("here", "here"))
        }
    return {"id": theme.id, "name": theme.name, "kind": theme.kind, "chrome": chrome, "swatch": swatch}


def manifest(themes: Iterable[Theme], default: str) -> dict[str, Any]:
    """The list of themes a client offers (``themes.generated.json``): each theme as
    :func:`manifest_entry` gives it. Besides, ``tokens``: every token name, the names a browser
    checks a received token table against; and ``wordTints``: the strongest tint the checks
    measure under words with a hue of their own (:data:`.derive.WORD_TINTS`, in percent), for the
    Web UI's tests."""
    listed = [manifest_entry(theme) for theme in themes]
    tints = {words: {tint: round(share * 100) for tint, share in under.items()} for words, under in WORD_TINTS.items()}
    return {"format": FORMAT, "default": default, "themes": listed, "tokens": list(TOKENS), "wordTints": tints}
