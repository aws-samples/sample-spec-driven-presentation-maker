# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Local storage for the deck viewer (``sdpm.tools.apps.deck.DeckAccess``): the deck directory.

Slide previews come from ``compose/<slug>_<epoch>.json`` (newest per slug, as the Web UI's
Local deck route picks them) and ``preview/<slug>.png``. The art direction's stamp is the
file's time and size, so the viewer's repeated read of the deck does not read the style.

``deck_id`` is the deck directory, as for every local deck tool. Reviews are written the way
the Web UI's Local review route writes them (old files under ``reviews/`` removed, the new
file created only if absent), through the shared contract in ``shared/review.py``.

The viewer's ``open`` opens a deck folder that sits directly in the deck root, or its built
``output.pptx`` / ``output.html``, with the OS default app (``_launch``): the path is resolved
here from ``deck_id``, and the app is started from an argv list, without a shell.

The outline is written (``_write_outline``) at ``specs/outline.md`` of the deck and nowhere
else, the way the Web UI's Local outline route writes it: a ``specs`` or an ``outline.md``
that is a link is refused, and the bytes go to a temporary file that then replaces the
outline. Text is read as the bytes say (``_read_text``), so a CRLF outline keeps its line ends
on the way to a view and back.

This server serves the one MCP client that started it, over stdio, with the user's own
rights, and ``deck_id`` is a folder the client names, as for every local deck tool. A deck
is a folder that holds a ``deck.json``; that is the only test ``_open`` and ``_writable`` make.
"""

from __future__ import annotations

import json
import os
import shutil
import stat
import subprocess  # nosec B404 - _launch starts the OS opener from a fixed argv
import sys
import time
from pathlib import Path

from sdpm.api import _get_output_base_dir
from sdpm.engine.schema import SLUG_RE, read_deck_format
from sdpm.tools.apps.deck import ART_DIRECTION, DECK_FILES, OUTLINE, DeckAccess
from shared.artifact_keys import BLOCK_NAME_RE, COMPOSE_NAME_RE, block_keys_of, latest_compose_keys
from shared.review import create_review, older_review_files


def _deck(deck_id: str) -> Path:
    return Path(deck_id).expanduser()


def _writable(deck_id: str) -> bool:
    return (_deck(deck_id) / "deck.json").is_file()


def similar_decks(deck_id: str, limit: int = 5) -> list[str]:
    """Deck folders in the output directory named ``<name>`` or ``…-<name>`` (deck folders are
    ``YYYYMMDD-HHMM-<name>``), where ``<name>`` is the last part of *deck_id*; newest first."""
    name = Path(deck_id).name if deck_id else ""
    if not name:
        return []
    try:
        root = _get_output_base_dir()
        found = [p for p in root.iterdir() if p.is_dir() and (p.name == name or p.name.endswith(f"-{name}"))]
    except OSError:
        return []
    return [str(p) for p in sorted(found, key=lambda p: p.name, reverse=True)[:limit]]


def _open(deck_id: str, write: bool) -> None:
    if not _writable(deck_id):
        # Said the way run_python says it: a name alone is not looked up, the deck folders
        # that carry it are listed for the next call.
        message = f"No deck at {deck_id}: pass the output_dir returned by init_deck_workspace."
        similar = similar_decks(deck_id)
        if similar:
            message += " Decks with that name: " + ", ".join(similar)
        raise ValueError(message)


def _read_text(deck_id: str, rel: str) -> str | None:
    if rel not in DECK_FILES:
        return None
    try:
        # The bytes decoded, not read_text(): that turns CRLF into LF, and a view that saves
        # the outline it read would rewrite every line of a CRLF file. The remote reads the same way.
        return (_deck(deck_id) / rel).read_bytes().decode("utf-8")
    except (OSError, UnicodeDecodeError):
        return None


def _slide_slugs(deck_id: str) -> set[str]:
    slides = _deck(deck_id) / "slides"
    if not slides.is_dir():
        return set()
    return {p.stem for p in slides.iterdir() if p.suffix in (".json", ".html") and p.is_file()}


def _preview_dir(deck_id: str, fmt: str) -> Path:
    preview = _deck(deck_id) / "preview"
    return preview / "png" if fmt == "html" else preview


def _previews(deck_id: str, fmt: str) -> dict[str, str]:
    folder = _preview_dir(deck_id, fmt)
    if not folder.is_dir():
        return {}
    stamps: dict[str, str] = {}
    for p in folder.glob("*.png"):
        if SLUG_RE.fullmatch(p.stem) and p.is_file():
            st = p.stat()
            stamps[p.stem] = f"{st.st_mtime_ns}-{st.st_size}"
    return stamps


def _read_preview(deck_id: str, fmt: str, slug: str, stamp: str) -> bytes | None:
    if not SLUG_RE.fullmatch(slug):
        return None
    try:
        return (_preview_dir(deck_id, fmt) / f"{slug}.png").read_bytes()
    except OSError:
        return None


def _compose(deck_id: str) -> dict[str, str]:
    folder = _deck(deck_id) / "compose"
    if not folder.is_dir():
        return {}
    return latest_compose_keys(p.name for p in folder.iterdir() if p.is_file())


def _read_compose(deck_id: str, name: str) -> bytes | None:
    # ``name`` is a file name _compose() listed; nothing else under the deck is read.
    if not COMPOSE_NAME_RE.fullmatch(name) or Path(name).name != name or "\\" in name:
        return None
    try:
        return (_deck(deck_id) / "compose" / name).read_bytes()
    except OSError:
        return None


def _submit_review(deck_id: str, body: dict) -> dict:
    deck = _deck(deck_id)
    try:
        deck_json = json.loads((deck / "deck.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        deck_json = {}
    reviews = deck / "reviews"

    def slug_exists(slug: str) -> bool:
        return any((deck / "slides" / f"{slug}{ext}").is_file() for ext in (".json", ".html"))

    def clear_older(review_id: str) -> None:
        names = [p.name for p in reviews.iterdir() if not p.is_dir()]
        for name in older_review_files(names, review_id):
            (reviews / name).unlink(missing_ok=True)

    def write_new(path: str, data: bytes) -> bool:
        reviews.mkdir(exist_ok=True)
        try:
            with open(deck / path, "xb") as f:
                f.write(data)
        except FileExistsError:
            return False
        return True

    return create_review(body, deck_json, slug_exists, clear_older=clear_older, write_new=write_new)


def _preview_environment(fmt: str) -> dict | None:
    if fmt == "html":
        from sdpm.engine.html.browser import SKIPPED_NOTE, find_browser

        if find_browser() is None:
            return {"status": "unavailable", "missing": ["chrome"], "install": "", "note": SKIPPED_NOTE}
        return None
    from sdpm.engine.preview.environment import preview_unavailable

    return preview_unavailable()


def _art_direction(deck_id: str) -> str | None:
    path = _deck(deck_id) / ART_DIRECTION
    try:
        if not path.is_file():
            return None
        st = path.stat()
    except OSError:
        return None
    return f"{st.st_mtime_ns}-{st.st_size}"


def _same_dir(a: Path, b: Path) -> bool:
    return os.path.normcase(os.path.realpath(a)) == os.path.normcase(os.path.realpath(b))


def _is_itself(path: str) -> bool:
    """Whether ``path`` (under a resolved folder) is where it resolves to: no link at it."""
    return os.path.normcase(os.path.realpath(path)) == os.path.normcase(path)


def _write_outline(deck_id: str, data: bytes) -> None:
    """Put ``data`` at ``specs/outline.md`` of the deck (``_open`` has found its deck.json).

    The file's place is fixed here; nothing of it comes from the caller. ``specs`` is made
    when missing. A ``specs`` or an ``outline.md`` that is a link (to anywhere, a dangling one
    included), or an ``outline.md`` that is not a regular file, is refused before anything is
    written: ``ValueError("the outline cannot be written here")``. The bytes go to a new
    temporary file in ``specs`` that then replaces the outline, so a build reading the outline
    sees the old one or the new one, and a link put at ``outline.md`` is replaced, not followed.
    An outline that exists keeps its permission bits (the temporary file gets them before the
    replace); a new one gets the default. An ``OSError`` on the way (no permission, no space, the file open elsewhere on Windows)
    removes the temporary file and becomes a ``ValueError`` with the system's reason.
    """
    folder, name = OUTLINE.split("/")
    specs = os.path.join(os.path.realpath(_deck(deck_id)), folder)
    target = os.path.join(specs, name)
    tmp = os.path.join(specs, f".{name}.{os.getpid()}.{time.time_ns()}.tmp")
    refused = ValueError("the outline cannot be written here")
    made = False
    try:
        if not os.path.lexists(specs):
            os.mkdir(specs)  # never through a link: mkdir fails on a name that exists
        if not _is_itself(specs) or not os.path.isdir(specs):
            raise refused
        if os.path.lexists(target) and not (_is_itself(target) and os.path.isfile(target)):
            raise refused
        mode = stat.S_IMODE(os.stat(target).st_mode) if os.path.lexists(target) else None
        with open(tmp, "xb") as f:
            made = True
            f.write(data)
        if mode is not None:
            os.chmod(tmp, mode)
        os.replace(tmp, target)
    except OSError as e:
        if made:
            try:
                os.unlink(tmp)
            except OSError:
                pass
        raise ValueError(f"the outline could not be written: {e.strerror or type(e).__name__}") from e


def _deck_in_root(deck_id: str) -> Path | None:
    """The deck folder, resolved, when it sits directly in the deck root; None otherwise."""
    try:
        deck = _deck(deck_id).resolve(strict=True)
    except (OSError, RuntimeError):
        return None
    if not deck.is_dir() or not _same_dir(deck.parent, _get_output_base_dir().expanduser()):
        return None
    return deck


def _locate(deck_id: str, target: str) -> Path | None:
    deck = _deck_in_root(deck_id)
    if deck is None or target == "folder":
        return deck
    try:
        fmt = read_deck_format(deck)
    except ValueError:  # a bad outputFormat: deck_view's check names it; the folder still opens
        return None
    output = deck / ("output.html" if fmt == "html" else "output.pptx")
    real = Path(os.path.realpath(output))
    return real if real.is_file() and _same_dir(real.parent, deck) else None


def _launch(path: Path) -> None:
    """Open ``path`` (absolute, from ``_locate``) with the OS default app; returns once it is started."""
    if os.name == "nt":
        os.startfile(str(path))  # type: ignore[attr-defined]  # nosec B606 - a path _locate resolved
        return
    opener = "/usr/bin/open" if sys.platform == "darwin" else shutil.which("xdg-open")
    if not opener:
        raise ValueError("xdg-open is not installed, so files cannot be opened from here")
    # stdout stays the MCP stream's: the opener gets none of it.
    subprocess.Popen(  # nosec B603 # nosemgrep: python.lang.security.audit.dangerous-subprocess-use-audit
        [opener, str(path)], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        start_new_session=True,
    )


def _blocks(deck_id: str, slug: str, stamp: str) -> list[str]:
    # ``stamp`` is the compose file name _compose() listed for ``slug``: a slide's block
    # documents are written with its payload's epoch (compose/block/<slug>_<epoch>_<n>.html).
    named = COMPOSE_NAME_RE.fullmatch(stamp)
    folder = _deck(deck_id) / "compose" / "block"
    if named is None or named.group(1) != slug or not folder.is_dir():
        return []
    return block_keys_of((p.name for p in folder.iterdir() if p.is_file()), "", slug, int(named.group(2)))


def _read_block(deck_id: str, name: str) -> bytes | None:
    # ``name`` is a file name _blocks() listed; nothing else under the deck is read.
    if not BLOCK_NAME_RE.fullmatch(name):
        return None
    try:
        return (_deck(deck_id) / "compose" / "block" / name).read_bytes()
    except OSError:
        return None


ACCESS = DeckAccess(
    open=_open,
    read_text=_read_text,
    slide_slugs=_slide_slugs,
    previews=_previews,
    read_preview=_read_preview,
    submit_review=_submit_review,
    preview_environment=_preview_environment,
    art_direction=_art_direction,
    compose=_compose,
    read_compose=_read_compose,
    blocks=_blocks,
    read_block=_read_block,
    locate=_locate,
    launch=_launch,
    write_outline=_write_outline,
    writable=_writable,
)
