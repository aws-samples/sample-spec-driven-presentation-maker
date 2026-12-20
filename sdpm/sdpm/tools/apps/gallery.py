# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""The style gallery's previews (``app_action`` with ``action="style_previews"``), and what a
view offers to choose from (``action`` styles / templates).

Pure: the server passes in how styles and icons are read (local files, or S3 on the remote)
and how the styles and templates are listed (the functions behind ``list_styles`` and
``list_templates``, so a view offers what the model is offered).
"""

from collections.abc import Callable, Mapping
from typing import Any

from sdpm.knowledge.assets.style_icons import IconLoader, inline_style_icons_many
from sdpm.knowledge.reference import style_display_parts

# Names per call: one call's result stays small (a style is 30-60 KB of display copy).
MAX_NAMES = 6

StyleReader = Callable[[list[str]], Mapping[str, str]]
Lister = Callable[[], Any]


def _choices(listing: Any, key: str) -> dict[str, list[dict[str, str]]]:
    """``listing[key]`` as ``{key: [{"name", "description", "source"}]}``: what a view shows
    of something to choose. Nothing else of an entry is passed on; a field that is not a
    string is "", a ``source`` other than "user" is "builtin", and an entry that is not an
    object is left out."""
    entries = listing.get(key) if isinstance(listing, Mapping) else None

    def text(entry: Mapping, field: str) -> str:
        value = entry.get(field)
        return value if isinstance(value, str) else ""

    return {key: [
        {"name": text(e, "name"), "description": text(e, "description"),
         "source": "user" if e.get("source") == "user" else "builtin"}
        for e in (entries if isinstance(entries, list) else []) if isinstance(e, Mapping)
    ]}


def styles_listing(listing: Any) -> dict[str, list[dict[str, str]]]:
    """The ``list_styles`` result as ``{"styles": [{"name", "description", "source"}]}``."""
    return _choices(listing, "styles")


def templates_listing(listing: Any) -> dict[str, list[dict[str, str]]]:
    """The ``list_templates`` result as ``{"templates": [{"name", "description", "source"}]}``."""
    return _choices(listing, "templates")


def display_parts(htmls: list[str], load_icons: IconLoader | None = None) -> list[dict[str, Any]]:
    """Style documents as the parts a view draws one slide at a time (``{head, prelude,
    slides}``), with their icons drawn in. The gallery's styles and a deck's own art direction
    (``deck.art_direction``) are both cut here, so a view draws either the same way."""
    return [style_display_parts(html) for html in inline_style_icons_many(htmls, load_icons)]


def style_previews(names: Any, read_styles: StyleReader, load_icons: IconLoader | None = None) -> dict[str, Any]:
    """Display copies of styles, cut into ``{head, prelude, slides}`` with their icons drawn in.

    Returns ``{"previews": {name: parts}, "missing": [names not read]}``. A bad argument
    fails the call: ``ValueError`` for anything but a list of 1 to ``MAX_NAMES`` strings. A
    bad item only goes to ``missing``: the reader leaves out names it does not accept, so one
    odd name never costs the rest of the batch its previews.
    """
    if not isinstance(names, list) or not names or len(names) > MAX_NAMES:
        raise ValueError(f"names must be a list of 1 to {MAX_NAMES} style names")
    if not all(isinstance(n, str) for n in names):
        raise ValueError("names must be strings")
    wanted = list(dict.fromkeys(names))
    found = read_styles(wanted)
    read = [n for n in wanted if isinstance(found.get(n), str)]
    return {
        "previews": dict(zip(read, display_parts([found[n] for n in read], load_icons))),
        "missing": [n for n in wanted if n not in read],
    }
