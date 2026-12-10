# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Which of the fonts a deck names this machine does not have.

A preview, and every size measured from it, is laid out with the fonts LibreOffice finds
here. fontconfig answers a request for a font that is not installed with another font, and
says nothing: ``fc-match "Ember Modern Text"`` returns Amazon Ember, with exit code 0. The
substitute has other advance widths and line heights, so every wrap position and overflow
judgment is taken against metrics the deck will not have where the font exists. Nothing in
the render shows it.

The deck says which fonts it wants, so the build can say which of them this machine will
not give it: ``check_fonts`` compares each name with the family fontconfig returns for it.

The comparison runs ``fc-match``, which is there wherever fontconfig is: Linux, and macOS or
Windows when it is installed. Where it is not, the check says it did not run rather than
passing in silence. ``SDPM_FONT_CHECK=none`` turns the check off.

On Linux fontconfig is what LibreOffice finds its fonts through. On macOS and Windows
LibreOffice asks the system instead, so there fontconfig is a second opinion on the same
font folders: it can miss a font the system serves from somewhere else.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from typing import Any, Callable

from lxml import etree
from pptx.opc.constants import RELATIONSHIP_TYPE as RT

from sdpm.utils import xml_safe

_A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
_FACES = {"latin": f"{_A}latin", "ea": f"{_A}ea"}

#: One family name per line, every name the matched font goes by (メイリオ and Meiryo).
_FAMILIES_FORMAT = "%{[]family{%{family}\n}}"


def _face(parent, kind: str) -> str | None:
    """The family ``parent`` names for ``kind``; None when it names none itself: no element,
    an empty typeface, or a reference to the theme's font (``+mn-lt``)."""
    el = parent.find(_FACES[kind]) if parent is not None else None
    name = (el.get("typeface") or "").strip() if el is not None else ""
    return name if name and not name.startswith("+") else None


def named_fonts(prs) -> list[str]:
    """The font families ``prs`` asks for its Latin and East Asian text, sorted.

    Every family a run on a slide names. The families of the layouts, masters and themes in
    use are added only for a face some run leaves to them: a deck whose every run names its
    Latin font does not ask for the theme's, however the theme is written. Symbol and bullet
    fonts, complex-script fonts, chart parts and speaker notes are not read.
    """
    names: set[str] = set()
    inherited = {"latin": False, "ea": False}
    layouts: dict[str, Any] = {}
    for slide in prs.slides:
        layout = slide.slide_layout
        layouts.setdefault(str(layout.part.partname), layout)
        for run in slide._element.iter(f"{_A}r", f"{_A}fld"):
            text = run.find(f"{_A}t")
            if text is None or not (text.text or "").strip():
                continue
            props = run.find(f"{_A}rPr")
            for kind in _FACES:
                name = _face(props, kind)
                if name:
                    names.add(name)
                else:
                    inherited[kind] = True

    kinds = [kind for kind, left in inherited.items() if left]
    if not kinds:
        return sorted(names)
    masters: dict[str, Any] = {}
    for layout in layouts.values():
        masters.setdefault(str(layout.slide_master.part.partname), layout.slide_master)
    for owner in (*layouts.values(), *masters.values()):
        for kind in kinds:
            for el in owner._element.iter(_FACES[kind]):
                name = (el.get("typeface") or "").strip()
                if name and not name.startswith("+"):
                    names.add(name)
    for master in masters.values():
        try:
            theme = xml_safe.fromstring(master.part.part_related_by(RT.THEME).blob)
        except (KeyError, etree.XMLSyntaxError):  # no theme part, or one that does not parse
            continue
        for fonts in theme.iter(f"{_A}majorFont", f"{_A}minorFont"):
            for kind in kinds:
                name = _face(fonts, kind)
                if name:
                    names.add(name)
    return sorted(names)


def _pattern(name: str) -> str:
    """``name`` as a fontconfig pattern: ``\\``, ``-``, ``:`` and ``,`` separate the parts of
    one, so in a family name each is escaped."""
    return "".join("\\" + ch if ch in "\\-:," else ch for ch in name)


def fc_match(name: str) -> list[str] | None:
    """Every family name of the font fontconfig gives for ``name``; None when ``fc-match``
    is not on this machine or did not answer."""
    exe = shutil.which("fc-match")
    if exe is None:
        return None
    try:
        done = subprocess.run(  # nosec B603 # nosemgrep: python.lang.security.audit.dangerous-subprocess-use-audit
            # "--": the name comes from the deck or its template, and is never an option.
            [exe, "-f", _FAMILIES_FORMAT, "--", _pattern(name)],
            capture_output=True, encoding="utf-8", errors="replace",
            stdin=subprocess.DEVNULL, timeout=10, check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if done.returncode != 0:
        return None
    return [line.strip() for line in done.stdout.splitlines() if line.strip()]


def check_fonts(names: list[str], match: Callable[[str], list[str] | None] | None = None) -> dict[str, Any]:
    """Whether this machine has each font in ``names``, asked through ``match``
    (``fc_match`` by default).

    ``{"status", "named", "missing"}``: ``status`` is ``"ok"`` (every one is installed),
    ``"missing"``, ``"unchecked"`` (no fontconfig to ask) or ``"off"``
    (``SDPM_FONT_CHECK=none``); ``missing`` is ``[{"font", "substitute"}]``, the family
    fontconfig returns for the name of each font it does not have (None when it returns
    nothing).

    A font is installed when the font fontconfig returns for it goes by that name, compared
    without case. A metric-compatible alias (Liberation Sans for Arial) is still another
    family, and is reported: the name says nothing about its metrics.
    """
    result: dict[str, Any] = {"status": "ok", "named": list(names), "missing": []}
    if os.environ.get("SDPM_FONT_CHECK", "").strip().lower() == "none":
        result["status"] = "off"
        return result
    match = match or fc_match
    for name in names:
        families = match(name)
        if families is None:
            return {"status": "unchecked", "named": list(names), "missing": []}
        if name.casefold() not in {family.casefold() for family in families}:
            result["missing"].append({"font": name, "substitute": families[0] if families else None})
    if result["missing"]:
        result["status"] = "missing"
    return result


def missing_fonts(check: dict[str, Any]) -> list[str]:
    """The fonts ``check`` found this machine does not have, by name."""
    return [entry["font"] for entry in check["missing"]]


def quoted(names: list[str]) -> str:
    """``"A", "B"``: font names as a report lists them."""
    return ", ".join(f'"{name}"' for name in names)


def font_warnings(check: dict[str, Any]) -> list[str]:
    """What a build reports for ``check``: one line naming the fonts this machine does not
    have, or one line saying the check did not run. Nothing otherwise.

    The line does not say which font is used instead. ``substitute`` is fontconfig's answer
    for the bare name, and a renderer need not use that font: on a machine without Meiryo UI
    the answer was Cantarell, which has no Japanese glyphs to set the text in.
    """
    if check["status"] == "unchecked":
        if not check["named"]:
            return []
        return ["fonts not checked: fc-match (fontconfig) is not on this machine, so nothing "
                f"says whether it has the fonts this deck names ({quoted(check['named'])})"]
    missing = missing_fonts(check)
    if not missing:
        return []
    return [f"fonts not found on this machine: {quoted(missing)} (asked through fontconfig). "
            "Previews and measured sizes are laid out in substitutes, so text wraps and "
            "overflows differently than where the fonts are installed"]
