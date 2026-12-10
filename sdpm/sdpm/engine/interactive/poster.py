# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""The picture shown where a block cannot run: a PDF, a print, a phone, sdpm's own preview.

It is the block's first state, taken in the browser the HTML deck check uses
(``sdpm.engine.html.browser_check.shoot_document``: no network, the same guard). A picture
is kept by the hash of the document and the box it was taken at, so a build takes one only
for a block that changed. Where no browser can be had the block still goes into the deck,
over a plain picture in the slide's ground colour, and the build says so.
"""

from __future__ import annotations

import hashlib
import io
import os
from dataclasses import dataclass, field
from pathlib import Path

from sdpm.engine.html.browser_check import shoot_document

POSTER_LONG_EDGE = 1920
_VERSION = "1"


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


def take_poster(html: str, *, width: int, height: int, where: str, background: str | None = None) -> Poster:
    """The poster of the document *html* at ``width`` x ``height`` px. Never raises.

    ``where`` names the block in warnings (``page03(latency) element[2]``).
    """
    path = cache_dir() / f"{_key(html, width, height)}.png"
    try:
        if path.is_file():
            return Poster(path.read_bytes(), taken=True)
    except OSError:
        pass
    shot = shoot_document(html, size=(width, height),
                          long_edge=min(POSTER_LONG_EDGE, 2 * max(width, height)))
    warnings = [f"{where}: {error['message']}" for error in shot.get("errors", [])]
    reached = int(shot.get("blocked_requests") or 0)
    if reached:
        # A fragment's own policy refuses these before they are requests (they come back as
        # JS errors above); this is a complete document, which has no such policy.
        warnings.append(
            f"{where}: the block made {reached} request(s) to the network while its picture was taken "
            "(refused here); a block runs offline, so put what it needs in the file")
    png = shot.get("png")
    if png is None:
        reason = ("no Chrome or Edge is available here" if shot["status"] == "skipped"
                  else shot.get("note") or shot["status"])
        warnings.append(
            f"{where}: no picture of the block was taken ({reason}), so where the block cannot run "
            "(PDF, print, iPhone, Android, this preview) it shows as an empty box. "
            "Give the element a `poster`, or build where Chrome or Edge is installed.")
        return Poster(plain_picture(width, height, background), taken=False, warnings=warnings)
    if shot["status"] == "ok" and not reached:  # otherwise taken again, so it is said again
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_name(f".{path.name}.{os.urandom(6).hex()}.tmp")
            tmp.write_bytes(png)
            os.replace(tmp, path)
        except OSError:
            pass
    return Poster(png, taken=True, warnings=warnings)


__all__ = ["POSTER_LONG_EDGE", "Poster", "cache_dir", "plain_picture", "take_poster"]
