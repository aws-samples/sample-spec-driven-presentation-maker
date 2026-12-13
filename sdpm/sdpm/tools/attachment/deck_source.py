# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""An sdpm deck as the source of ``import_attachment``: the deck copied into another one.

This is how an edit keeps the original: a new deck (``init_deck_workspace``), then
``import_attachment(source=<the deck>, deck_id=<the new deck>)``, then the edit in the new
deck (a translation, for example). Going through the source's built ``output.pptx`` instead
loses ``specs/``, the art direction, the icon references and the slide JSON as written, so
the copy takes the deck's own files: ``COPIED_DECK_PATHS``.

The target has to be a deck with nothing in it yet (what ``init_deck_workspace`` makes):
the source's ``deck.json`` and ``specs/`` replace the empty ones, and a target that already
holds slides, includes, attachments or a written spec is refused rather than overwritten.

Local here: the source is a deck directory. The AWS stack copies the same paths between S3
prefixes (``servers/remote/tools/attachment.py``).
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

from sdpm.engine.schema import COPIED_DECK_PATHS


def is_deck_dir(path: Path) -> bool:
    """True when ``path`` is a directory holding a ``deck.json``."""
    return path.is_dir() and (path / "deck.json").is_file()


def occupied(deck_dir: Path) -> list[str]:
    """What the target deck already holds that a deck import would overwrite.

    Empty for a deck as ``init_deck_workspace`` makes it: ``deck.json`` (the skeleton, which
    the source's replaces), an empty ``slides/`` and empty spec files.
    """
    found: list[str] = []
    for place in COPIED_DECK_PATHS:
        if place == "deck.json":
            continue
        path = deck_dir / place.rstrip("/")
        if not (path.exists() or path.is_symlink()):
            continue
        if not place.endswith("/") or path.is_symlink() or not path.is_dir():
            found.append(place.rstrip("/"))
            continue
        for entry in sorted(path.rglob("*")):
            if entry.is_symlink() or (entry.is_file() and (place != "specs/" or entry.stat().st_size)):
                found.append(entry.relative_to(deck_dir).as_posix())
    return found


def _copy_entry(src: Path, dst: Path) -> None:
    # Symlinks stay symlinks, as the translate copy has kept them since #822: copying what
    # they point at would put a file from outside the deck into the copy.
    if src.is_dir() and not src.is_symlink():
        shutil.copytree(src, dst, symlinks=True, dirs_exist_ok=True)
        return
    # What is in the way is the target's skeleton (its deck.json, an empty slides/ or
    # specs/), which `occupied` has already found holds nothing.
    if dst.is_dir() and not dst.is_symlink():
        shutil.rmtree(dst)
    elif dst.exists() or dst.is_symlink():
        dst.unlink()
    shutil.copy2(src, dst, follow_symlinks=False)


def _files(root: Path, place: str) -> list[str]:
    path = root / place.rstrip("/")
    if path.is_dir() and not path.is_symlink():
        return sorted(p.relative_to(root).as_posix() for p in path.rglob("*") if p.is_file() or p.is_symlink())
    return [place] if path.is_file() or path.is_symlink() else []


def import_deck(source: Path, deck_dir: Path) -> dict[str, Any]:
    """Copy the deck at ``source`` into the empty deck ``deck_dir``.

    Returns ``{"kind": "deck", "source", "files", "slides", "deckJson"}``, or the tool
    contract's ``{"error": {"code", "message"}}``: ``NOT_A_DECK`` (no deck.json),
    ``SAME_DECK`` (also when one is inside the other), ``DECK_NOT_EMPTY`` (with the paths in
    the way).
    """
    if not is_deck_dir(source):
        return {"error": {"code": "NOT_A_DECK", "message": f"Not an sdpm deck (deck.json missing): {source}"}}
    src, dst = source.resolve(), deck_dir.resolve()
    # A target inside the source would copy the source into its own subtree without end.
    if src == dst or dst.is_relative_to(src) or src.is_relative_to(dst):
        return {"error": {
            "code": "SAME_DECK",
            "message": "The source deck is the deck being imported into, or one is inside the other",
        }}
    in_the_way = occupied(deck_dir)
    if in_the_way:
        listed = ", ".join(in_the_way[:10]) + (f" and {len(in_the_way) - 10} more" if len(in_the_way) > 10 else "")
        return {"error": {
            "code": "DECK_NOT_EMPTY",
            "message": (
                "A deck is imported into a new, empty deck (init_deck_workspace); this one already "
                f"holds {listed}"
            ),
        }}

    copied: list[str] = []
    for place in COPIED_DECK_PATHS:
        src = source / place.rstrip("/")
        if not (src.exists() or src.is_symlink()):
            continue
        _copy_entry(src, deck_dir / place.rstrip("/"))
        copied.extend(_files(deck_dir, place))

    slides_dir = deck_dir / "slides"
    slides = sorted(p.stem for p in slides_dir.glob("*.json")) if slides_dir.is_dir() else []
    if slides_dir.is_dir():
        slides += sorted(p.stem for p in slides_dir.glob("*.html"))
    deck_json_path = deck_dir / "deck.json"
    try:
        deck_json = None if deck_json_path.is_symlink() else json.loads(deck_json_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        deck_json = None
    return {
        "kind": "deck",
        "source": str(source),
        "files": copied,
        "slides": slides,
        "deckJson": deck_json,
    }
