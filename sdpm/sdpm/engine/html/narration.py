# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Narration and captions for HTML decks (deck.json ``"narration": true``, #881).

At build time ``narration_phrases(section)`` turns a slide's ``<aside class="notes">`` into
short phrases, each ``{"caption": …, "speech": …}``:

* blocks (``<p>``, ``<li>``, ``<div>``, ``<br>``, a blank line…) never run together;
* a line of only ``-`` (three or more) or an ``<hr>`` ends what is read: the sources the
  ``speaker-notes`` guide puts after ``---`` stay in the speaker view only;
* ruby: the caption shows the base text, the speech reads the ``<rt>`` reading; ``<rp>`` is
  dropped;
* whitespace and line breaks inside a block collapse to one space, or to nothing between
  two CJK characters;
* a sentence ends at ``。！？!?`` (closing brackets stay with it) or at ``. ``; a sentence
  longer than ``CJK_LIMIT`` (with CJK text) or ``LATIN_LIMIT`` characters is cut after the
  last ``、，,；;`` before the limit, else at the limit, so a caption fits two lines and one
  utterance stays short (Chrome stops long utterances);
* the speech leaves out ``http(s)://`` URLs; the caption keeps them.
"""

from __future__ import annotations

import re

from sdpm.engine.html.spacing import INLINE_TAGS

CJK_LIMIT = 40
LATIN_LIMIT = 120

_CJK = re.compile("[\u1100-\u11ff\u2e80-\u303f\u3040-\u30ff\u3130-\u318f\u3400-\u4dbf\u4e00-\u9fff"
                  "\uac00-\ud7af\uf900-\ufaff\uff00-\uffef]")
_DASHES = re.compile(r"^-{3,}$")
_URL = re.compile(r"https?://\S+", re.IGNORECASE)
_SENTENCE_END = frozenset("。！？!?")
_CLOSERS = frozenset("」』）)】〕］]\"'”’")
_SOFT_BREAKS = frozenset("、，,；;")
# Inline elements: text runs on through them. Everything else is a block.
_INLINE = INLINE_TAGS | {"code", "kbd", "samp", "sup", "sub", "img", "wbr"}
_SKIP = frozenset({"script", "style", "template", "rp", "rt", "noscript", "textarea"})
_BREAK = None  # block boundary marker in a unit list
_STOP = "stop"

# A unit is (caption text, speech text): one character of plain text, or one ruby pair.
Unit = tuple[str, str]


def _is_cjk(ch: str) -> bool:
    return bool(ch) and bool(_CJK.match(ch))


def _text(units: list, value: str | None) -> None:
    for ch in value or "":
        units.append((ch, ch))


def _ruby(units: list, ruby) -> None:
    """Base text paired with the ``<rt>`` that follows it (an empty ``<rt>`` reads the base)."""
    pending = ruby.text or ""
    for child in ruby:
        tag = child.tag.lower() if isinstance(child.tag, str) else ""
        if tag == "rt":
            reading = re.sub(r"\s+", "", child.text_content())
            if pending:
                units.append((pending, reading or pending))
            pending = ""
        elif tag and tag not in _SKIP:
            pending += child.text_content()
        pending += child.tail or ""
    _text(units, pending)


def _walk(units: list, el) -> bool:
    """Append ``el``'s units (not its tail); False once a stop (``<hr>``) is met."""
    tag = el.tag.lower() if isinstance(el.tag, str) else ""
    if tag == "hr":
        units.append(_STOP)
        return False
    if tag == "br":
        units.append(_BREAK)
        return True
    if not tag or tag in _SKIP:
        return True
    if tag == "ruby":
        _ruby(units, el)
        return True
    block = tag not in _INLINE
    if block:
        units.append(_BREAK)
    _text(units, el.text)
    for child in el:
        if not _walk(units, child):
            return False
        _text(units, child.tail)
    if block:
        units.append(_BREAK)
    return True


def _blocks(units: list) -> list[list[Unit]]:
    """Blocks of units, up to the first stop; a dash-only line is a stop, a blank line a break."""
    blocks: list[list[Unit]] = []
    block: list[Unit] = []
    line: list[Unit] = []

    def end_line() -> bool:
        nonlocal line, block
        text = "".join(c for c, _ in line).strip()
        if _DASHES.match(text):
            return False
        if text:
            if block:
                block.append(("\n", "\n"))
            block.extend(line)
        elif block:
            blocks.append(block)
            block = []
        line = []
        return True

    for unit in units:
        if unit == _STOP:
            end_line()
            break
        if unit is _BREAK or unit == ("\n", "\n"):
            if not end_line():
                break
            if unit is _BREAK and block:
                blocks.append(block)
                block = []
            continue
        line.append(unit)
    else:
        end_line()
    if block:
        blocks.append(block)
    return blocks


def _collapse(block: list[Unit]) -> list[Unit]:
    """Whitespace runs become one space, or nothing between two CJK characters or at an end."""
    out: list[Unit] = []
    i = 0
    while i < len(block):
        c, s = block[i]
        if c.isspace() and c == s:
            j = i
            while j < len(block) and block[j][0].isspace() and block[j][0] == block[j][1]:
                j += 1
            before = out[-1][0][-1:] if out else ""
            after = block[j][0][:1] if j < len(block) else ""
            if before and after and not (_is_cjk(before) and _is_cjk(after)):
                out.append((" ", " "))
            i = j
            continue
        out.append((c, s))
        i += 1
    return out


def _sentences(block: list[Unit]) -> list[list[Unit]]:
    sentences: list[list[Unit]] = []
    current: list[Unit] = []
    i = 0
    while i < len(block):
        unit = block[i]
        current.append(unit)
        i += 1
        last = unit[0][-1:]
        ends = last in _SENTENCE_END or (last == "." and (i == len(block) or block[i][0] == " "))
        if ends:
            while i < len(block) and (block[i][0] in _CLOSERS or block[i][0] in _SENTENCE_END):
                current.append(block[i])
                i += 1
            sentences.append(current)
            current = []
            while i < len(block) and block[i][0] == " ":
                i += 1
    if current:
        sentences.append(current)
    return sentences


def _cut(sentence: list[Unit]) -> list[list[Unit]]:
    """Cut a long sentence after its last soft break before the limit, else at the limit."""
    text = "".join(c for c, _ in sentence)
    limit = CJK_LIMIT if any(_is_cjk(ch) for ch in text) else LATIN_LIMIT
    pieces: list[list[Unit]] = []
    rest = sentence
    while sum(len(c) for c, _ in rest) > limit:
        length, soft, hard = 0, None, None
        for idx, (c, _) in enumerate(rest):
            length += len(c)
            if length > limit:
                break
            hard = idx
            if c[-1:] in _SOFT_BREAKS:
                soft = idx
        at = soft if soft is not None else (hard if hard is not None else 0)
        pieces.append(rest[:at + 1])
        rest = rest[at + 1:]
        while rest and rest[0][0] == " ":
            rest = rest[1:]
    if rest:
        pieces.append(rest)
    return pieces


def _phrase(units: list[Unit]) -> dict[str, str] | None:
    caption = "".join(c for c, _ in units).strip()
    if not caption:
        return None
    speech = re.sub(r"\s{2,}", " ", _URL.sub("", "".join(s for _, s in units))).strip()
    return {"caption": caption, "speech": speech}


def _notes(section) -> list:
    """The section's notes asides in document order (not one nested in another)."""
    found = []
    for el in section.iter("aside"):
        if "notes" not in (el.get("class") or "").split():
            continue
        if any(el in list(prev.iter()) for prev in found):
            continue
        found.append(el)
    return found


def narration_phrases(section) -> list[dict[str, str]]:
    """The phrases read on a slide (``[]`` when its notes are absent or empty)."""
    units: list = []
    for aside in _notes(section):
        units.append(_BREAK)
        _text(units, aside.text)
        stopped = False
        for child in aside:
            if not _walk(units, child):
                stopped = True
                break
            _text(units, child.tail)
        if stopped:
            units.append(_STOP)
            break
        units.append(_BREAK)
    phrases = []
    for block in _blocks(units):
        for sentence in _sentences(_collapse(block)):
            for piece in _cut(sentence):
                phrase = _phrase(piece)
                if phrase:
                    phrases.append(phrase)
    return phrases


__all__ = ["CJK_LIMIT", "LATIN_LIMIT", "narration_phrases"]
