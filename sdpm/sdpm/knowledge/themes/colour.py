# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Colour maths for themes: OKLab / OKLCH, sRGB, WCAG 2 contrast. Standard library only.

A colour is read from text by full match against a small grammar (:func:`parse`) and is
written back from its numbers (:meth:`Colour.css`): the text that was read never reaches an
output.
"""

from __future__ import annotations

import math
import re
from collections.abc import Sequence
from dataclasses import dataclass

# A number is short and plain: ASCII digits, no sign, no exponent.
_NUMBER = r"(?:[0-9]{1,3}(?:\.[0-9]{1,6})?|\.[0-9]{1,6})"
_HEX = re.compile(r"#([0-9a-fA-F]{6})([0-9a-fA-F]{2})?")
_OKLCH = re.compile(rf"oklch\( *({_NUMBER})(%?) +({_NUMBER}) +({_NUMBER}) *(?:/ *({_NUMBER})% *)?\)")

#: The most chroma a value may state. No colour a screen shows is past it.
MAX_CHROMA = 0.5


class NotAColour(ValueError):
    """The text is not one of the notations a theme may use."""


def _linear(v: float) -> float:
    return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4


def _gamma(v: float) -> float:
    return 12.92 * v if v <= 0.0031308 else 1.055 * v ** (1 / 2.4) - 0.055


def _lab_to_linear(L: float, a: float, b: float) -> tuple[float, float, float]:
    l_ = (L + 0.3963377774 * a + 0.2158037573 * b) ** 3
    m_ = (L - 0.1055613458 * a - 0.0638541728 * b) ** 3
    s_ = (L - 0.0894841775 * a - 1.2914855480 * b) ** 3
    return (
        4.0767416621 * l_ - 3.3077115913 * m_ + 0.2309699292 * s_,
        -1.2684380046 * l_ + 2.6097574011 * m_ - 0.3413193965 * s_,
        -0.0041960863 * l_ - 0.7034186147 * m_ + 1.7076147010 * s_,
    )


def _linear_to_lab(r: float, g: float, b: float) -> tuple[float, float, float]:
    l_ = math.cbrt(0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b)
    m_ = math.cbrt(0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b)
    s_ = math.cbrt(0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b)
    return (
        0.2104542553 * l_ + 0.7936177850 * m_ - 0.0040720468 * s_,
        1.9779984951 * l_ - 2.4285922050 * m_ + 0.4505937099 * s_,
        0.0259040371 * l_ + 0.7827717662 * m_ - 0.8086757660 * s_,
    )


def _number(value: float, places: int) -> str:
    text = f"{value:.{places}f}".rstrip("0").rstrip(".")
    return "0" if text in ("", "-0") else text


@dataclass(frozen=True)
class Colour:
    """A colour as OKLab with alpha. ``hexed`` is set on a colour read from ``#rrggbb`` and
    not changed since, so it is written the way it was stated."""

    L: float
    a: float
    b: float
    alpha: float = 1.0
    hexed: bool = False

    @staticmethod
    def lch(L: float, c: float, h: float, alpha: float = 1.0) -> Colour:
        return Colour(L, c * math.cos(math.radians(h)), c * math.sin(math.radians(h)), alpha)

    @staticmethod
    def srgb(r: float, g: float, b: float, alpha: float = 1.0, *, hexed: bool = False) -> Colour:
        """From gamma-encoded sRGB, each channel 0-1."""
        return Colour(*_linear_to_lab(_linear(r), _linear(g), _linear(b)), alpha, hexed)

    @property
    def c(self) -> float:
        return math.hypot(self.a, self.b)

    @property
    def h(self) -> float:
        return math.degrees(math.atan2(self.b, self.a)) % 360

    def rgb(self) -> tuple[float, float, float]:
        """Gamma-encoded sRGB, each channel clamped to 0-1 (what a browser paints for a
        colour outside sRGB)."""
        r, g, b = (_gamma(min(1.0, max(0.0, v))) for v in _lab_to_linear(self.L, self.a, self.b))
        return (min(1.0, max(0.0, r)), min(1.0, max(0.0, g)), min(1.0, max(0.0, b)))

    def in_gamut(self) -> bool:
        return all(-1e-4 <= v <= 1 + 1e-4 for v in _lab_to_linear(self.L, self.a, self.b))

    def fit(self) -> Colour:
        """This colour with its chroma reduced until it is inside sRGB."""
        if self.in_gamut():
            return self
        lo, hi = 0.0, 1.0
        for _ in range(30):
            mid = (lo + hi) / 2
            if Colour(self.L, self.a * mid, self.b * mid).in_gamut():
                lo = mid
            else:
                hi = mid
        return Colour(self.L, self.a * lo, self.b * lo, self.alpha)

    def over(self, ground: Colour) -> Colour:
        """This colour as it shows on ``ground``: composited in sRGB when translucent."""
        if self.alpha >= 1:
            return self
        fore, back = self.rgb(), ground.rgb()
        return Colour.srgb(*(fore[i] * self.alpha + back[i] * (1 - self.alpha) for i in range(3)))

    def with_alpha(self, alpha: float) -> Colour:
        return Colour(self.L, self.a, self.b, alpha)

    def with_lightness(self, L: float) -> Colour:
        """The same hue and chroma at another lightness, chroma fitted to sRGB."""
        return Colour.lch(L, self.c, self.h, self.alpha).fit()

    def luminance(self) -> float:
        """WCAG 2 relative luminance."""
        r, g, b = (_linear(v) for v in self.rgb())
        return 0.2126 * r + 0.7152 * g + 0.0722 * b

    def hex(self) -> str:
        """``#rrggbb``, alpha left out."""
        return "#" + "".join(f"{round(v * 255):02x}" for v in self.rgb())

    def css(self) -> str:
        """The value written into a stylesheet, from the numbers: ``#rrggbb[aa]`` for a colour
        stated that way, otherwise ``oklch(L C H[ / A%])``."""
        if self.hexed:
            return self.hex() + (f"{round(self.alpha * 255):02x}" if self.alpha < 1 else "")
        chroma = _number(self.c, 4)
        hue = "0" if chroma == "0" else _number(self.h % 360, 3)
        body = f"oklch({_number(self.L, 4)} {chroma} {'0' if hue == '360' else hue}"
        return body + (f" / {_number(self.alpha * 100, 2)}%)" if self.alpha < 1 else ")")

    def quantised(self) -> Colour:
        """The colour :meth:`css` writes: what a stylesheet holds, and so what is checked."""
        return parse(self.css(), alpha=True)


def parse(text: object, *, alpha: bool = False) -> Colour:
    """The colour ``text`` states, or :class:`NotAColour`.

    The whole string has to be ``#rrggbb`` or ``oklch(L C H)`` (L as a number or a
    percentage); with ``alpha``, also ``#rrggbbaa`` and ``oklch(L C H / A%)``. Anything else
    (a ``var()``, a ``url()``, a second declaration, a line break) does not match.
    """
    if not isinstance(text, str):
        raise NotAColour("is not a string")
    found = _HEX.fullmatch(text)
    if found:
        if found.group(2) and not alpha:
            raise NotAColour("may not be translucent")
        r, g, b = (int(found.group(1)[i:i + 2], 16) / 255 for i in (0, 2, 4))
        return Colour.srgb(r, g, b, int(found.group(2), 16) / 255 if found.group(2) else 1.0, hexed=True)
    found = _OKLCH.fullmatch(text)
    if not found:
        raise NotAColour("is not #rrggbb or oklch(L C H)")
    lightness = float(found.group(1)) / (100 if found.group(2) else 1)
    chroma, hue = float(found.group(3)), float(found.group(4))
    opacity = float(found.group(5)) / 100 if found.group(5) else 1.0
    if found.group(5) and not alpha:
        raise NotAColour("may not be translucent")
    if lightness > 1 or chroma > MAX_CHROMA or hue > 360 or opacity > 1:
        raise NotAColour("is outside the range of oklch()")
    return Colour.lch(lightness, chroma, hue, opacity)


def contrast(fore: Colour, back: Colour) -> float:
    """WCAG 2 contrast of ``fore`` on the opaque ``back``; a translucent ``fore`` is laid over
    it first."""
    hi, lo = sorted((fore.over(back).luminance(), back.luminance()), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def distance(a: Colour, b: Colour) -> float:
    """Euclidean distance in OKLab."""
    return math.dist((a.L, a.a, a.b), (b.L, b.a, b.b))


def mix(a: Colour, b: Colour, share: float) -> Colour:
    """The colour ``share`` of the way from ``a`` to ``b`` in OKLab."""
    return Colour(a.L + (b.L - a.L) * share, a.a + (b.a - a.a) * share, a.b + (b.b - a.b) * share)


def _worst(colour: Colour, grounds: Sequence[Colour]) -> float:
    return min(contrast(colour, ground) for ground in grounds)


def lightness_for(colour: Colour, grounds: Sequence[Colour], target: float) -> Colour:
    """``colour`` with its lightness moved the least that makes it ``target``:1 on every
    ground, hue and chroma kept (chroma fitted to sRGB). Unchanged when it already is."""
    if _worst(colour, grounds) >= target:
        return colour
    on_dark = sum(ground.L for ground in grounds) / len(grounds) < 0.5
    lo, hi = colour.L, 1.0 if on_dark else 0.0
    for _ in range(40):
        mid = (lo + hi) / 2
        if _worst(colour.with_lightness(mid), grounds) >= target:
            hi = mid
        else:
            lo = mid
    return colour.with_lightness(hi)


def apart_by_lightness(colour: Colour, others: Sequence[Colour], target: float, *, lighter: bool) -> Colour:
    """``colour`` with its lightness moved the least, lighter or darker as asked, that puts it
    ``target`` or more from each of ``others`` in OKLab, hue and chroma kept (chroma fitted to
    sRGB). Unchanged when it already is, and when no lightness that way does."""
    def apart(candidate: Colour) -> bool:
        return min(distance(candidate, other) for other in others) >= target

    if apart(colour):
        return colour
    end = 1.0 if lighter else 0.0
    for step in range(1, 401):
        candidate = colour.with_lightness(colour.L + (end - colour.L) * step / 400)
        if apart(candidate):
            return candidate
    return colour


def toward_ground(text: Colour, ground: Colour, grounds: Sequence[Colour], target: float) -> Colour:
    """The colour on the OKLab line from ``text`` to ``ground`` whose lowest contrast over
    ``grounds`` is ``target``; ``text`` itself when it is no stronger than that."""
    if _worst(text, grounds) <= target:
        return text
    lo, hi = 0.0, 1.0
    for _ in range(40):
        mid = (lo + hi) / 2
        if _worst(mix(text, ground, mid), grounds) >= target:
            lo = mid
        else:
            hi = mid
    return mix(text, ground, lo)
