# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Whether a theme can be used: its words can be read and its meanings can be told apart.

The checks run on the derived tokens (:func:`sdpm.knowledge.themes.derive.derive`), the
values a stylesheet gets, for both brightnesses. A bundled theme and a loaded one go through
the same function. One pair short is a failure of the whole theme, and every pair that is
short is reported with what was measured and what is needed.

- Contrast is WCAG 2: 4.5:1 for words, 3:1 for shapes and large words. Every colour that is
  measured is opaque: a theme may state only tints and hairlines as translucent
  (:data:`sdpm.knowledge.themes.derive.TRANSLUCENT`), and none of those is measured. Where
  the Web UI draws an agent colour as small words (inline code, the hearing card's
  "recommended" badge) the words have a token of their own, ``agent-*-text``, measured as words
  on the tint that is under them (:func:`sdpm.knowledge.themes.derive.word_grounds`).
- Two colours are apart when their distance in OKLab is 0.10 or more. The "here" colours are
  held apart from every colour that carries a meaning, and the chapter colours from "here",
  the error red and the comment yellow.

Not checked: ``human`` (a frame drawn over a slide; its words are ``human-text``), the fills
``danger`` / ``warning`` / ``success`` / ``info`` (their words are ``-text``), hairlines, the
mark, and the distance between two meaning colours.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from .colour import contrast, distance
from .derive import BRIGHTNESSES, derive, word_grounds
from .format import Theme

TEXT = 4.5
GRAPHIC = 3.0
APART = 0.10

_WORDS = ("background", "card", "background-panel")
_READING = (*_WORDS, "muted", "popover")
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
    (("agent-layout", "agent-content", "agent-visual", "agent-data", "agent-decorator", "agent-neutral",
      "attachment-file"), _WORDS, GRAPHIC),
)
_MEANING = (
    "human", "human-text", "agent-layout", "agent-content", "agent-visual", "agent-data", "agent-decorator",
    "danger", "danger-text", "warning", "warning-text", "success", "success-text", "info", "info-text", "attention",
)
# (these, each apart from each of those)
_APART: tuple[tuple[tuple[str, ...], tuple[str, ...]], ...] = (
    (("here", "nav-here", "primary"), _MEANING),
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
        for fore, grounds in word_grounds(tokens, brightness).items():
            for label, ground in grounds.items():
                rows.append(Row(brightness, "contrast", fore, label, contrast(tokens[fore], ground), TEXT))
        for these, those in _APART:
            for this in these:
                for that in those:
                    rows.append(Row(brightness, "apart", this, that, distance(tokens[this], tokens[that]), APART))
    return Report(tuple(rows), theme.notices)
