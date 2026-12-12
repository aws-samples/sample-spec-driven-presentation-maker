# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""The picture shown where a block cannot run: a PDF, a print, a phone, sdpm's own preview.

In a deck sdpm builds it is the block's first state, taken in the browser the HTML deck
check uses (``sdpm.engine.html.browser_check.shoot_document``: no network, the same guard).
It does not stay that: once someone operates a block in PowerPoint and saves, PowerPoint
puts a picture of the state the block was left in in its place (seen in PowerPoint for Mac,
2026-12-11), and that picture is what an import then brings back as the ``poster``. A
picture is kept by the hash of the document and the box it was taken at, so a build takes
one only for a block that changed. Where no picture can be had the block still goes into
the deck, over a plain picture in the slide's ground colour, and the build says so.

Taking the picture is also the one time the build sees the block run, so what it did is
reported with it: script errors, requests to the network, dialogs, frames. A document that
never reaches a first state is given up on after ``FIRST_STATE_TIMEOUT`` and not tried again
by this process until it changes: a deck is rebuilt on every edit to any of its slides, and
one such block would otherwise make each of those builds wait. That is remembered in
memory only. From outside, a script that never returns and a machine that was slow for a
moment both look like time running out, and a note on disk would leave the second without
a picture in every later build.
"""

from __future__ import annotations

import hashlib
import io
import os
from dataclasses import dataclass, field
from pathlib import Path

from sdpm.engine.html.browser_check import shoot_document
from sdpm.engine.interactive.document import frame_warning

POSTER_LONG_EDGE = 1920
# Part of the cache's folder and of every key in it. Raise it when what was kept under the
# old one should not be served again: "1" kept the white picture of a block that reloads
# itself, taken before the build knew to refuse it.
_VERSION = "2"
# Documents this process gave up on, by key, with the reason. Never written to disk.
_GIVEN_UP: dict[str, str] = {}


@dataclass
class Poster:
    png: bytes
    taken: bool  # False: the plain picture stands in
    warnings: list[str] = field(default_factory=list)


def cache_dir() -> Path:
    base = os.environ.get("XDG_CACHE_HOME", "") or str(Path.home() / ".cache")
    return Path(base) / "sdpm" / "interactive" / f"v{_VERSION}"


def _key(html: str, width: int, height: int) -> str:
    digest = hashlib.sha256(f"{_VERSION}|{width}x{height}|".encode("ascii"))
    digest.update(html.encode("utf-8"))
    return digest.hexdigest()


def plain_picture(width: int, height: int, color: str | None) -> bytes:
    """A PNG of one colour, the block's proportions."""
    from PIL import Image

    scale = 960 / max(width, height, 1)
    size = (max(int(width * scale), 1), max(int(height * scale), 1))
    try:
        image = Image.new("RGB", size, color or "#FFFFFF")
    except ValueError:
        image = Image.new("RGB", size, "#FFFFFF")
    out = io.BytesIO()
    image.save(out, "PNG")
    return out.getvalue()


def _write(path: Path, data: bytes) -> None:
    """Put *data* at *path* whole or not at all; a cache that cannot be written is not used."""
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(f".{path.name}.{os.urandom(6).hex()}.tmp")
        tmp.write_bytes(data)
        os.replace(tmp, path)
    except OSError:
        pass


def _no_picture(where: str, reason: str) -> str:
    return (f"{where}: no picture of the block was taken ({reason}), so where the block cannot run "
            "(PDF, print, iPhone, Android, this preview) it shows as an empty box. "
            "Give the element a `poster`, or build where Chrome or Edge is installed.")


def take_poster(html: str, *, width: int, height: int, where: str, background: str | None = None) -> Poster:
    """The poster of the document *html* at ``width`` x ``height`` px. Never raises.

    ``where`` names the block in warnings (``page03(latency) element[2]``).

    Two things are kept by the hash of the document and its box. A picture that was taken
    with nothing to report is kept on disk. The reason no picture could be taken, when the
    document's own time ran out or it left its page, is kept by this process only: without
    it every build of the deck, an edit to another slide included, would wait out the same
    document again, and on disk it would outlast a machine that was only slow that once.
    Both are dropped by changing the block's file, the second by a new process as well.
    """
    key = _key(html, width, height)
    path = cache_dir() / f"{key}.png"
    try:
        if path.is_file():
            return Poster(path.read_bytes(), taken=True)
    except OSError:
        pass
    if key in _GIVEN_UP:
        return Poster(plain_picture(width, height, background), taken=False, warnings=[_no_picture(
            where, f"{_GIVEN_UP[key]}; not tried again until the file changes or sdpm is started again")])
    shot = shoot_document(html, size=(width, height),
                          long_edge=min(POSTER_LONG_EDGE, 2 * max(width, height)))
    # The first line of an error is what went wrong; the rest is a stack through the
    # document the build made, whose line numbers are not the file's.
    warnings = [f"{where}: {(error['message'].splitlines() or [''])[0]}" for error in shot.get("errors", [])]
    reached = int(shot.get("blocked_requests") or 0)
    if reached:
        # A fragment's own policy refuses these before they are requests (they come back as
        # JS errors above); this is a complete document, which has no such policy.
        warnings.append(
            f"{where}: the block made {reached} request(s) to the network while its picture was taken "
            "(refused here); a block runs offline, so put what it needs in the file")
    dialogs = list(shot.get("dialogs") or [])
    if dialogs:
        warnings.append(
            f"{where}: the block opened {len(dialogs)} dialog(s) ({', '.join(sorted(set(dialogs)))}) while "
            "its picture was taken (dismissed here); a dialog stops the block until it is answered, so "
            "show the message in the block")
    if int(shot.get("frames") or 0):
        warnings.append(frame_warning(where))
    png = shot.get("png")
    if png is None:
        reason = ("no Chrome or Edge is available here" if shot["status"] == "skipped"
                  else shot.get("note") or shot["status"])
        if shot.get("stuck"):
            _GIVEN_UP[key] = reason
        warnings.append(_no_picture(where, reason))
        return Poster(plain_picture(width, height, background), taken=False, warnings=warnings)
    if not warnings and shot["status"] == "ok":  # otherwise taken again, so it is said again
        _write(path, png)
    return Poster(png, taken=True, warnings=warnings)


__all__ = ["POSTER_LONG_EDGE", "Poster", "cache_dir", "plain_picture", "take_poster"]
