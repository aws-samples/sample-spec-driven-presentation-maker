# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Whether a theme can be used: its words can be read and its meanings can be told apart.

The checks run on the derived tokens (:func:`sdpm.knowledge.themes.derive.derive`), the
values a stylesheet gets, for both brightnesses. A bundled theme and a loaded one go through
the same function. One pair short is a failure of the whole theme, and every pair that is
short is reported with what was measured and what is needed.

- Contrast is WCAG 2: 4.5:1 for words, 3:1 for shapes and large words. Every surface that is
  measured on is opaque: a theme may state only tints and hairlines as translucent
  (:data:`sdpm.knowledge.themes.derive.TRANSLUCENT`), a tint is measured as the ground it
  makes, laid over each surface it can be on, and a hairline is laid over the surface under it. Words and icons drawn on a tint are measured on
  it (:func:`sdpm.knowledge.themes.derive.word_grounds`,
  :func:`sdpm.knowledge.themes.derive.shape_grounds`): the main text on the two soft surfaces
  and on the navigation's hover, an icon in "here" on its soft tint. Where the Web UI draws a
  colour with a hue as small words on a tint, the words have a token of their own
  (``agent-*-text`` for inline code and the hearing card's "recommended" badge, ``here-text``
  for a soft button), measured as words on that tint. A status's words (``danger-text``,
  ``warning-text``, ``success-text``, ``info-text``) are measured on the strongest tint of its
  own colour the Web UI lays under them (:data:`sdpm.knowledge.themes.derive.WORD_TINTS`).
- Two colours are apart when their distance in OKLab is 0.10 or more. The "here" colours
  (``here-text`` among them) are held apart from every colour that carries a meaning, and the
  chapter colours from "here", the error red and the comment yellow.
- The hairlines (``border``, ``border-hover``, ``input``, ``ring``, ``slide-edge``,
  ``nav-border``) are measured laid over the surfaces under them, at 1.10:1: a floor that only
  catches a line that disappears.

Not checked: ``human`` (a frame drawn over a slide; its words are ``human-text``), the fills
``danger`` / ``warning`` / ``success`` / ``info`` (their words are ``-text``), ``overlay``, the
mark, and the distance between two meaning colours.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from .colour import contrast, distance
from .derive import BRIGHTNESSES, MEANING, derive, shape_grounds, word_grounds
from .format import Theme

TEXT = 4.5
GRAPHIC = 3.0
APART = 0.10
HAIRLINE = 1.10

_WORDS = ("background", "card", "background-panel")
_READING = (*_WORDS, "background-raised", "muted", "popover")
_EVERY = (*_READING, "background-hover", "secondary")
_CHAPTERS = tuple(f"chapter-{n}" for n in range(1, 7))

# (what is drawn, the surfaces it is drawn on, the least contrast)
_CONTRAST: tuple[tuple[tuple[str, ...], tuple[str, ...], float], ...] = (
    (("foreground", "foreground-secondary"), _EVERY, TEXT),
    (("foreground-muted", "muted-foreground"), _READING, TEXT),
    (("card-foreground",), ("card",), TEXT),
    (("popover-foreground",), ("popover",), TEXT),
    (("accent-foreground",), ("accent",), TEXT),
    (("secondary-foreground",), ("secondary",), TEXT),
    (("here",), _WORDS, TEXT),
    (("primary-foreground",), ("primary",), TEXT),
    (("inverse-foreground",), ("inverse",), TEXT),
    (("human-ink",), ("human",), TEXT),
    (("nav-foreground", "nav-foreground-secondary", "nav-foreground-muted", "nav-here"), ("nav",), TEXT),
    (("human-text", "danger-text", "warning-text", "success-text", "info-text", "attention"), _WORDS, TEXT),
    (_CHAPTERS, ("background", "card"), TEXT),
    (("storyboard-ink-2", "storyboard-ink-3"), ("card",), TEXT),
    (("agent-layout", "agent-content", "agent-visual", "agent-data", "agent-decorator", "agent-neutral"),
     _WORDS, GRAPHIC),
)
# (the hairlines, the surfaces they are laid over), each at HAIRLINE
_HAIRLINES: tuple[tuple[tuple[str, ...], tuple[str, ...]], ...] = (
    (("border",), ("background", "card", "background-panel")),
    (("border-hover", "input", "slide-edge"), ("background", "card")),
    (("ring",), ("background",)),
    (("nav-border",), ("nav",)),
)
# (these, each apart from each of those)
_APART: tuple[tuple[tuple[str, ...], tuple[str, ...]], ...] = (
    (("here", "nav-here", "primary", "here-text"), MEANING),
    (_CHAPTERS, ("here", "danger-text", "human")),
)


@dataclass(frozen=True)
class Row:
    """One thing measured. ``kind`` is ``"contrast"`` (``token`` drawn on ``against``, a
    ratio) or ``"apart"`` (the OKLab distance of ``token`` from ``against``)."""

    brightness: str
    kind: str
    token: str
    against: str
    measured: float
    required: float

    @property
    def ok(self) -> bool:
        return self.measured >= self.required

    def sentence(self) -> str:
        """The row as a reason. The measured value is cut, not rounded, so a value just under
        the bar never reads as the bar."""
        if self.kind == "contrast":
            return (f"{self.brightness}: {self.token} on {self.against} is "
                    f"{math.floor(self.measured * 100) / 100:.2f}:1, needs {self.required}:1")
        return (f"{self.brightness}: {self.token} is too close to {self.against}: OKLab distance "
                f"{math.floor(self.measured * 1000) / 1000:.3f}, needs {self.required:.2f}")


@dataclass(frozen=True)
class Report:
    rows: tuple[Row, ...]
    #: What was skipped while reading the theme; not a failure.
    notices: tuple[str, ...] = ()

    @property
    def failures(self) -> tuple[str, ...]:
        return tuple(row.sentence() for row in self.rows if not row.ok)

    @property
    def ok(self) -> bool:
        return all(row.ok for row in self.rows)


def check(theme: Theme) -> Report:
    """Every pair measured for ``theme``, in both brightnesses."""
    rows: list[Row] = []
    for brightness in BRIGHTNESSES:
        tokens = derive(theme, brightness)
        for fores, backs, least in _CONTRAST:
            for fore in fores:
                for back in backs:
                    rows.append(Row(brightness, "contrast", fore, back, contrast(tokens[fore], tokens[back]), least))
        for least, laid in ((TEXT, word_grounds(tokens, brightness)), (GRAPHIC, shape_grounds(tokens))):
            for fore, grounds in laid.items():
                for label, ground in grounds.items():
                    rows.append(Row(brightness, "contrast", fore, label, contrast(tokens[fore], ground), least))
        for lines, surfaces in _HAIRLINES:
            for line in lines:
                for surface in surfaces:
                    rows.append(Row(brightness, "contrast", line, surface,
                                    contrast(tokens[line], tokens[surface]), HAIRLINE))
        for these, those in _APART:
            for this in these:
                for that in those:
                    rows.append(Row(brightness, "apart", this, that, distance(tokens[this], tokens[that]), APART))
    return Report(tuple(rows), theme.notices)
