# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""From the roles a theme states to every colour token the product draws with.

The same roles always give the same tokens: the maths is OKLab / OKLCH and WCAG 2 contrast
only. What a theme does not state is derived from what it does (surfaces from the ground,
the weaker texts from the main text, the navigation's colours from its ground) or is the
product's standard colour, with its lightness moved until it can be read on the theme's
surfaces. ``overrides`` replace derived values as they are.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING

from .colour import Colour, apart_by_lightness, contrast, lightness_for, mix, parse, toward_ground

if TYPE_CHECKING:
    from .format import Theme

#: Every colour token, in the order the generated stylesheets list them. Each is in a
#: stylesheet twice, as ``--dark-NAME`` and ``--light-NAME``.
TOKENS: tuple[str, ...] = (
    "agent-layout", "agent-content", "agent-visual", "agent-data", "agent-decorator", "agent-neutral",
    "agent-content-text", "agent-data-text",
    "human", "human-ink", "human-text",
    "background", "background-raised", "background-hover", "background-panel", "deck-ground",
    "foreground", "foreground-secondary", "foreground-muted",
    "here", "here-text", "here-soft", "neutral-soft",
    "card", "card-foreground", "popover", "popover-foreground",
    "primary", "primary-foreground", "inverse", "inverse-foreground",
    "secondary", "secondary-foreground", "muted", "muted-foreground", "accent", "accent-foreground",
    "danger", "danger-text", "warning", "warning-text", "success", "success-text", "info", "info-text",
    "attention",
    "border", "border-hover", "input", "ring", "overlay", "slide-edge",
    "nav", "nav-foreground", "nav-foreground-secondary", "nav-foreground-muted", "nav-hover", "nav-border",
    "nav-here", "nav-here-soft", "nav-mark-visual", "nav-mark-content", "nav-mark-data",
    "chapter-1", "chapter-2", "chapter-3", "chapter-4", "chapter-5", "chapter-6",
    "storyboard-ink-2", "storyboard-ink-3", "hearing-option",
    "mark-visual", "mark-content", "mark-data",
)

#: The tokens that are a share of a colour, a tint or a hairline laid over whatever is under
#: it. Only these may be translucent; a ground, a word and an icon are opaque, so what the
#: checks measure is what a screen shows.
TRANSLUCENT = frozenset({
    "here-soft", "neutral-soft", "border", "border-hover", "input", "ring", "overlay", "slide-edge",
    "nav-hover", "nav-border", "nav-here-soft",
})

BRIGHTNESSES = ("dark", "light")

# Contrast a derived colour is brought to: a little over what the checks ask (checks.py), so
# that writing it with four decimals cannot take it under.
_TEXT_GOAL = 4.6
_GRAPHIC_GOAL = 3.2
# Distance a derived colour is brought to from the colours that carry a meaning: a little over
# what the checks ask (0.10), for the same reason.
_APART_GOAL = 0.105

#: The colours that carry a meaning, which the "here" colours are held apart from.
MEANING: tuple[str, ...] = (
    "human", "human-text", "agent-layout", "agent-content", "agent-visual", "agent-data", "agent-decorator",
    "danger", "danger-text", "warning", "warning-text", "success", "success-text", "info", "info-text", "attention",
)


def _pair(dark: str, light: str) -> dict[str, Colour]:
    return {"dark": parse(dark), "light": parse(light)}


# The product's standard colours, for what a theme does not state.
_AGENTS = {
    "layout": _pair("oklch(0.68 0.16 262)", "oklch(0.48 0.19 262)"),
    "content": _pair("oklch(0.74 0.13 170)", "oklch(0.47 0.14 170)"),
    "visual": _pair("oklch(0.71 0.17 300)", "oklch(0.48 0.21 300)"),
    "data": _pair("oklch(0.79 0.14 75)", "oklch(0.48 0.14 70)"),
    "decorator": _pair("oklch(0.72 0.16 330)", "oklch(0.48 0.20 330)"),
}
_COMMENT = parse("oklch(0.87 0.17 95)")
_ERROR = _pair("oklch(0.65 0.2 25)", "oklch(0.55 0.2 25)")
_DANGER_FILL = parse("oklch(0.637 0.237 25.3)")
# name -> (fill, the colour of its words in the dark, in the light)
_STATUS = {
    "warning": (parse("oklch(0.769 0.188 70.1)"), _pair("oklch(0.879 0.169 91.6)", "oklch(0.666 0.179 58.3)")),
    "success": (parse("oklch(0.723 0.219 149.6)"), _pair("oklch(0.792 0.209 151.7)", "oklch(0.792 0.209 151.7)")),
    "info": (parse("oklch(0.623 0.214 259.8)"), _pair("oklch(0.707 0.165 254.6)", "oklch(0.707 0.165 254.6)")),
}
# The SDPM mark's three hues (visual, content, data), darker on a light ground.
_MARK = {
    "dark": tuple(parse(v) for v in ("#b385fb", "#3bc59e", "#efac44")),
    "light": tuple(parse(v) for v in ("#7a3fd0", "#0a9478", "#c77a00")),
}
_MARK_PARTS = ("visual", "content", "data")
_CHAPTER_HUES = (145, 180, 210, 240, 270, 300)


# A colour drawn as small words on a tint (globals.css and the Web UI's classes): the token of
# the words and the colour they are a readable form of. A theme states the first three never
# and the status words seldom; each follows what the theme does state.
_TINT_WORDS = (
    ("agent-content-text", "agent-content"),   # inline code in prose
    ("agent-data-text", "agent-data"),         # the hearing card's "recommended" badge
    ("danger-text", "danger-text"),            # the error toast, a destructive button, a menu item
    ("warning-text", "warning-text"),          # a notice on the assets page
    ("success-text", "success-text"),          # a deck's "public" badge
    ("info-text", "info-text"),                # a pasted-text chip
    ("here-text", "here"),                     # a soft button, its badge, a text button under the pointer
)
#: The strongest tint the Web UI lays under words that have a hue of their own: by the token of
#: the words, the token the tint is a share of and that share. A weaker tint is between the
#: bare ground and this one, and so is its contrast. ``make tokens`` writes these into
#: themes.generated.json, where the Web UI's tests read them (colour-themes.test.ts).
WORD_TINTS: dict[str, dict[str, float]] = {
    # A soft button under the pointer.
    "here-text": {"here": 0.30},
    # A destructive button under the pointer (the error toast is 20%); a text button under the pointer.
    "danger-text": {"danger": 0.25, "danger-text": 0.10},
    "warning-text": {"warning": 0.10},
    "success-text": {"success": 0.10},
    "info-text": {"info": 0.10},
}
#: The strongest tint of "here" under ``here-text``.
HERE_TINT = WORD_TINTS["here-text"]["here"]


def word_grounds(tokens: Mapping[str, Colour], brightness: str) -> dict[str, dict[str, Colour]]:
    """What words are drawn on where a tint is under them, by the name a check reports it
    under: the tint as it shows over each ground it can be on.

    - ``agent-content-text``: inline code, in prose on the page's surfaces.
    - ``agent-data-text``: the badge on an option row of the hearing card; a chosen row is the
      card's ground with a tenth of "here" mixed in.
    - ``here-text``: "here" as the words of a soft button, from the bare ground to the
      strongest tint of "here" (:data:`HERE_TINT`), and on ``here-soft``, over the page's
      surfaces and over a row's ``accent`` and ``background-hover``.
    - ``danger-text``, ``warning-text``, ``success-text``, ``info-text``: a status as words on a
      tint of its own colour, from the bare surface to the strongest tint (:data:`WORD_TINTS`).
    - ``foreground``: the main text on the two soft surfaces (``here-soft``: a chosen tile;
      ``neutral-soft``: the reader's own bubble).
    - ``nav-foreground``: a navigation item under the pointer.
    """
    hearing_card = tokens["muted" if brightness == "dark" else "card"]
    words = {name: tokens[name] for name in ("background", "card", "background-panel")}
    page = {**words, "popover": tokens["popover"]}

    def laid(label: str, tint: Colour, grounds: Mapping[str, Colour]) -> dict[str, Colour]:
        return {f"{label} over {name}": tint.over(ground) for name, ground in grounds.items()}

    def tinted(name: str, grounds: Mapping[str, Colour]) -> dict[str, Colour]:
        """The bare grounds and each strongest tint under ``name`` laid over them."""
        under = dict(grounds)
        for tint, share in WORD_TINTS[name].items():
            under.update(laid(f"{tint} {share:.0%}", tokens[tint].with_alpha(share), grounds))
        return under

    rows = {**page, "accent": tokens["accent"], "background-hover": tokens["background-hover"]}
    return {
        "agent-content-text": laid("foreground 6%", tokens["foreground"].with_alpha(0.06), words),
        "agent-data-text": laid("agent-data 16%", tokens["agent-data"].with_alpha(0.16), {
            "hearing-option": tokens["hearing-option"],
            "a chosen hearing-option": mix(hearing_card, tokens["here"], 0.10),
        }),
        "here-text": {**tinted("here-text", rows), **laid("here-soft", tokens["here-soft"], rows)},
        **{name: tinted(name, page) for name in ("danger-text", "warning-text", "success-text", "info-text")},
        "foreground": {**laid("here-soft", tokens["here-soft"], page), **laid("neutral-soft", tokens["neutral-soft"], words)},
        "nav-foreground": laid("nav-hover", tokens["nav-hover"], {"nav": tokens["nav"]}),
    }


def shape_grounds(tokens: Mapping[str, Colour]) -> dict[str, dict[str, Colour]]:
    """What an icon in a "here" colour is drawn on where its soft tint is under it: a chosen
    row's mark on the page, the current item's icon in the navigation."""
    page = {name: tokens[name] for name in ("background", "card", "background-panel", "popover")}
    return {
        "here": {f"here-soft over {name}": tokens["here-soft"].over(ground) for name, ground in page.items()},
        "nav-here": {"nav-here-soft over nav": tokens["nav-here-soft"].over(tokens["nav"])},
    }


def _step(base: Colour, lightness: float, chroma: float = 1.0, *, ceiling: float = 1.0) -> Colour:
    """``base`` a step lighter or darker, its chroma scaled."""
    return Colour.lch(min(ceiling, max(0.0, base.L + lightness)), base.c * chroma, base.h).fit()


def derive(theme: Theme, brightness: str) -> dict[str, Colour]:
    """Every token of :data:`TOKENS` for one brightness (``"dark"`` or ``"light"``), each as
    the colour its stylesheet value states."""
    roles = theme.roles(brightness)
    stated = roles.colours
    dark = brightness == "dark"
    ground, text, here = stated["ground"], stated["text"], stated["here"]
    t: dict[str, Colour] = {}

    # Surfaces.
    surface = stated.get("surface") or (_step(ground, 0.045, 1.1) if dark else _step(ground, 0.02, 0.25, ceiling=0.995))
    panel = stated.get("panel") or (_step(ground, 0.035, 1.1) if dark else _step(ground, -0.03, 1.9))
    hover = stated.get("hover") or (_step(ground, 0.08, 1.2) if dark else _step(ground, -0.045, 2.5))
    t["background"] = ground
    t["background-raised"] = t["card"] = surface
    t["background-panel"] = panel
    t["background-hover"] = hover
    # The ground under the deck surface (web-ui/src/deck-surface): the page's own.
    t["deck-ground"] = ground
    t["muted"] = _step(ground, 0.04, 1.1) if dark else panel
    t["popover"] = _step(surface, 0.03) if dark else surface
    t["secondary"] = t["accent"] = _step(ground, 0.06, 1.15) if dark else _step(ground, -0.055, 2.5)
    reading = [ground, surface, panel, t["muted"], t["popover"]]
    every = [*reading, hover, t["secondary"]]
    words = [ground, surface, panel]

    # Text.
    t["foreground"] = t["card-foreground"] = t["popover-foreground"] = t["accent-foreground"] = text
    t["foreground-secondary"] = stated.get("textSecondary") or toward_ground(
        text, ground, every, min(8.0, contrast(text, ground) * 0.62))
    t["foreground-muted"] = t["muted-foreground"] = stated.get("textMuted") or toward_ground(
        text, ground, every, _TEXT_GOAL)
    t["secondary-foreground"] = mix(text, ground, 0.1)
    t["storyboard-ink-2"] = t["foreground-secondary"]
    t["storyboard-ink-3"] = t["foreground-muted"]
    t["inverse"] = text
    t["inverse-foreground"] = ground if dark else surface
    t["agent-neutral"] = toward_ground(text, ground, [ground], 3.9)

    # Lines and tints: shares of one colour.
    line = stated.get("line") or text
    t["overlay"] = line
    t["border"] = line.with_alpha(0.12)
    t["border-hover"] = line.with_alpha(0.22)
    t["input"] = line.with_alpha(0.16)
    t["neutral-soft"] = line.with_alpha(0.08 if dark else 0.07)
    t["slide-edge"] = line.with_alpha(0.16 if dark else 0.08)
    t["hearing-option"] = _step(t["muted"], 0.025) if dark else ground

    # "Here": drawn as a line, a word or an icon, and as a fill with words on it.
    t["here"] = here
    t["here-soft"] = here.with_alpha(0.16 if dark else 0.12)
    t["ring"] = here.with_alpha(0.45)
    fill = stated.get("hereFill") or here
    inks = (Colour.lch(0.22, 0.04, fill.h).fit(), Colour.lch(0.99, 0.005, fill.h).fit())
    t["primary"] = fill
    t["primary-foreground"] = stated.get("hereInk") or max(inks, key=lambda ink: contrast(ink, fill))

    # The navigation: its ground, and what is drawn on it.
    nav = stated.get("nav") or ground
    nav_is_dark = nav.L < 0.55
    if contrast(text, nav) >= 7:
        nav_text = text
    else:
        nav_text = Colour.lch(0.96, 0.01, nav.h) if nav_is_dark else Colour.lch(0.22, 0.03, nav.h)
    t["nav"] = nav
    t["nav-foreground"] = nav_text
    t["nav-foreground-secondary"] = toward_ground(nav_text, nav, [nav], min(8.0, contrast(nav_text, nav) * 0.62))
    t["nav-foreground-muted"] = toward_ground(nav_text, nav, [nav], 5.0)
    t["nav-hover"] = nav_text.with_alpha(0.10)
    t["nav-border"] = nav_text.with_alpha(0.12)
    t["nav-here"] = stated.get("navHere") or lightness_for(here, [nav], 4.7)
    t["nav-here-soft"] = t["nav-here"].with_alpha(0.20)
    for part, on_nav, on_page in zip(_MARK_PARTS, _MARK["dark" if nav_is_dark else "light"], _MARK[brightness]):
        t[f"nav-mark-{part}"] = on_nav
        t[f"mark-{part}"] = on_page

    # Colours with a meaning: the standard one or the theme's, readable on the surfaces.
    for name, standard in _AGENTS.items():
        t[f"agent-{name}"] = lightness_for(roles.agents.get(name) or standard[brightness], words, _GRAPHIC_GOAL)
    comment = stated.get("comment") or _COMMENT
    t["human"] = comment
    t["human-ink"] = Colour.lch(0.24, 0.04, comment.h)
    t["human-text"] = lightness_for(comment if dark else Colour.lch(0.55, 0.12, comment.h), words, _TEXT_GOAL)
    error = stated.get("error")
    # One red: danger is its fill and its line, danger-text its words and icons.
    t["danger"] = error or _DANGER_FILL
    t["danger-text"] = lightness_for(error or _ERROR[brightness], words, _TEXT_GOAL)
    for name, (fill_colour, word_colours) in _STATUS.items():
        own = stated.get(name)
        seed = word_colours[brightness]
        if own:
            seed = Colour.lch(seed.L, min(seed.c, own.c + 0.02), own.h)
        t[name] = own or fill_colour
        t[f"{name}-text"] = lightness_for(seed, words, _TEXT_GOAL)
    t["attention"] = t["warning-text"]
    chapters = roles.chapters or tuple(
        Colour.lch(0.80, 0.11, hue) if dark else Colour.lch(0.52, 0.14, hue) for hue in _CHAPTER_HUES)
    for number, chapter in enumerate(chapters, 1):
        t[f"chapter-{number}"] = lightness_for(chapter, [ground, surface], _TEXT_GOAL)

    t.update(roles.overrides)
    # After the overrides: a theme that overrides a ground, a tint or the colour itself and does
    # not state these words still gets words that can be read on what it stated. A tint of the
    # words themselves moves with them, so they are measured again on the tint they now make.
    for name, source in _TINT_WORDS:
        if name not in roles.overrides:
            t[name] = t[source]
            for _ in range(3):
                t[name] = lightness_for(t[name], list(word_grounds(t, brightness)[name].values()), _TEXT_GOAL)
    if not {"attention", "warning-text"} & roles.overrides.keys():
        t["attention"] = t["warning-text"]
    # "Here" as words is held apart from the meanings as "here" is: moved further the way that
    # adds contrast, when it is that close. A theme that states it is left to the check.
    if "here-text" not in roles.overrides:
        t["here-text"] = apart_by_lightness(t["here-text"], [t[name] for name in MEANING], _APART_GOAL,
                                            lighter=t["background"].L < 0.5)
    return {name: t[name].quantised() for name in TOKENS}
