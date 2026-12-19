# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""What the views say, in English and Japanese: one pair per key, and nothing said twice.

Each view carries its own ``TEXT``, where a key holds both languages side by side::

    edit: ["Edit", "編集"],
    slides: [function (n) { … }, function (n) { … }],

so a key with a language missing cannot be written down and there is no parity to keep. What
is checked here is that the pairs really are pairs, that every key the view asks for exists,
that no key sits unused, and that no word was left behind in the markup where the dictionary
could not reach it.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from sdpm.tools import apps

VIEWS = sorted(p.name for p in (Path(apps.__file__).resolve().parent / "views").glob("*.html"))

# Words the markup keeps on purpose: Brief names specs/brief.md, and the view calls that
# file "brief" in Japanese too. Outline was kept here as well, while the view's own
# Japanese called it アウトライン everywhere but on its tab.
KEPT_IN_MARKUP = {"Brief (specs/brief.md)"}


def _view(name: str) -> str:
    return (Path(apps.__file__).resolve().parent / "views" / name).read_text(encoding="utf-8")


def _dictionary(source: str) -> str:
    """The body of ``var TEXT = { … };``, read by matching its braces."""
    start = source.index("var TEXT = {") + len("var TEXT = ")
    depth, quote, escape = 0, "", False
    for at in range(start, len(source)):
        char = source[at]
        if escape:
            escape = False
            continue
        if quote:
            if char == "\\":
                escape = True
            elif char == quote:
                quote = ""
            continue
        if char in "\"'":
            quote = char
        elif char in "{[(":
            depth += 1
        elif char in "}])":
            depth -= 1
            if depth == 0:
                return source[start + 1:at]
    raise AssertionError("var TEXT = { … } does not close")


def _entries(body: str) -> dict[str, list[str]]:
    """Each key in the dictionary and what it holds, split at the commas between its slots."""
    out: dict[str, list[str]] = {}
    key, at = None, 0
    depth, quote, escape, slots, slot_start = 0, "", False, [], 0
    while at < len(body):
        char = body[at]
        if escape:
            escape = False
        elif quote:
            if char == "\\":
                escape = True
            elif char == quote:
                quote = ""
        elif char in "\"'":
            quote = char
        elif key is None:
            found = re.match(r"\s*(\w+)\s*:\s*\[", body[at:])
            if found:
                key = found.group(1)
                at += found.end()
                depth, slots, slot_start = 1, [], at
                continue
        elif char in "{[(":
            depth += 1
        elif char in "}])":
            depth -= 1
            if depth == 0:
                slots.append(body[slot_start:at].strip())
                out[key] = slots
                key = None
        elif char == "," and depth == 1:
            slots.append(body[slot_start:at].strip())
            slot_start = at + 1
        at += 1
    assert key is None, f"{key} does not close"
    return out


@pytest.mark.parametrize("name", VIEWS)
def test_every_key_says_it_in_both_languages(name: str) -> None:
    """Two slots, both filled: a string or a function of what it says, in English then
    Japanese. A pair is the whole mechanism — there is no second file to keep in step."""
    entries = _entries(_dictionary(_view(name)))
    assert entries, f"{name} carries no TEXT"
    for key, slots in entries.items():
        assert len(slots) == 2, f"{name}: {key} has {len(slots)} languages, not 2"
        for slot in slots:
            assert slot, f"{name}: {key} has an empty language"
            assert slot.startswith(("\"", "function")), f"{name}: {key} holds {slot[:40]!r}"
        plain = [not slot.startswith("function") for slot in slots]
        assert len(set(plain)) == 1, \
            f"{name}: {key} is a function in one language and a plain string in the other"


@pytest.mark.parametrize("name", VIEWS)
def test_every_word_the_view_asks_for_is_in_the_dictionary(name: str) -> None:
    source = _view(name)
    entries = _entries(_dictionary(source))
    # t("key") and the ones it builds from a name: t("fit" + pair[1]) over Brief, Art and Outline.
    asked = set(re.findall(r'\bt\("(\w+)"', source))
    # t(something ? "thisWord" : "thatWord"), which the view uses for a two-state control.
    for pair in re.findall(r'\bt\([^)\n]*?\?\s*"(\w+)"\s*:\s*"(\w+)"\s*\)', source):
        asked |= set(pair)
    asked |= {stem + part for stem in re.findall(r'\bt\((?:on \? )?"(\w+?)" \+ pair\[1\]', source)
              for part in ("Brief", "Art", "Outline")}
    asked |= {stem + part for stem in re.findall(r'"(\w+?)" \+ pair\[1\]', source)
              for part in ("Brief", "Art", "Outline")}
    # Keys the view holds in a table and passes to t() later (which file cannot be opened).
    asked |= set(re.findall(r'OPEN_UNAVAILABLE = \{ file: "(\w+)"', source))
    asked |= set(re.findall(r'OPEN_UNAVAILABLE = \{ file: "\w+", folder: "(\w+)"', source))
    asked |= set(re.findall(r', "(?:text|title|label|placeholder)", "(\w+)"\]', source))
    missing = sorted(asked - set(entries))
    assert missing == [], f"{name} asks for words it does not have: {missing}"
    unused = sorted(set(entries) - asked)
    assert unused == [], f"{name} carries words it never says: {unused}"


@pytest.mark.parametrize("name", VIEWS)
def test_no_word_was_left_in_the_markup(name: str) -> None:
    """A word in the markup has only the language it was typed in. Every one the reader sees
    comes from the dictionary, which is why the markup's own attributes are empty."""
    markup = _view(name).split("<script>")[0]
    for attribute in ("title", "placeholder"):
        left = re.findall(rf'{attribute}="([^"]+)"', markup)
        assert left == [], f"{name} still says {left} in a {attribute}"
    labels = [one for one in re.findall(r'aria-label="([^"]+)"', markup)
              if one not in KEPT_IN_MARKUP]
    assert labels == [], f"{name} still says {labels} in an aria-label"


@pytest.mark.parametrize("name", VIEWS)
def test_the_reader_can_choose_the_language(name: str) -> None:
    source = _view(name)
    for hook in ('id="lang"', 'value="en"', 'value="ja"', "bridge.setLanguage",
                 "bridge.languageChoice", "applyText", "documentElement.lang"):
        assert hook in source, f"{name} is missing {hook}"


def test_the_bridge_resolves_the_language_the_views_write_in() -> None:
    """Which language "default" is: the host's if it sends one, and otherwise the browser's,
    which is the reader's own setting."""
    source = (Path(apps.__file__).resolve().parent / "views" / "bridge.js").read_text(encoding="utf-8")
    for hook in ("bridge.setLanguage", "bridge.language =", "bridge.languageChoice",
                 "hostContext.locale", "navigator.language"):
        assert hook in source, f"bridge.js is missing {hook}"
