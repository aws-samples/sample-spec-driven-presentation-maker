# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""The deck viewer's operations (``app_action`` with ``action`` deck / art_direction /
slide_preview / slide_blocks / submit_review / outline_edit / save_outline / open).

Pure: the server passes in a ``DeckAccess`` that reads its own storage (the deck directory on
the Local server, S3 with the caller's permission check on the remote). Arguments from the
view are checked here; a bad one raises ``ValueError``. ``outline_edit`` writes nothing: the
user's edit comes back as a message for the agent to apply. ``save_outline`` writes the
outline: the view passes the deck and the text and never a path, and the server's
``write_outline`` puts the text at ``specs/outline.md``. Opening the deck's file or folder
on the user's machine is the server's ``locate`` and ``launch`` (the Local server only); this
module only calls them.

Slide previews are the compose SVG (``sdpm.engine.preview.compose``) where the deck has it, so
text and shapes reach the view as vector markup: a host may redact long base64 strings in a
view's call results (Kiro Crew's credential detector does), which would break a JPEG preview.

A PPTX slide's HTML blocks (``htmlBlock``) run in the view over that preview: the preview
says where they are, and ``slide_blocks`` hands over the documents the build put into the
PPTX, which the servers store beside the compose payload for the Web UI's slide view.

The deck's art direction (``specs/art-direction.html``, the style ``apply_style`` wrote) is
shown as its sample slides. It is 30-60 KB, and the viewer reads ``deck`` again every few
seconds while the deck is being made, so ``deck`` carries only a stamp of it and
``art_direction`` returns the slides, cut the way the style gallery's are.
"""

from __future__ import annotations

import base64
import difflib
import io
import json
import math
import re
import zlib
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from sdpm.engine.schema import OUTLINE_SLUG_RE, SLUG_RE, deck_output_format, parse_outline_entries, validate_specs
from sdpm.knowledge.assets.style_icons import IconLoader
from sdpm.tools.apps.gallery import display_parts

ART_DIRECTION = "specs/art-direction.html"
DECK_FILES = ("deck.json", "specs/brief.md", "specs/outline.md", ART_DIRECTION)
MAX_TEXT = 200_000
# The outline ``save_outline`` writes, as UTF-8: the Web UI's own limit for the same file
# (``shared.schema.OUTLINE_MAX_BYTES``; the core does not import ``shared``, so the number is
# written here and tests/test_mcp_apps_outline_save.py holds the two equal).
MAX_OUTLINE_BYTES = 256 * 1024
MAX_DECK_ID = 1024
PREVIEW_EDGE = 1280
OUTLINE = "specs/outline.md"
_DEFAULT_SLIDE_SIZE = (1920, 1080)
# The deck's defs in the compose listing (``shared.artifact_keys.COMPOSE_DEFS``).
COMPOSE_DEFS = "defs"
COMPOSE_VERSION = 1
# A compose file larger than this is not read; an SVG payload larger than this falls back to
# the JPEG. Slides are 10-60 KB of SVG; the style gallery sends up to 6 × 60 KB per call.
MAX_COMPOSE_BYTES = 2_000_000
MAX_SVG_CHARS = 300_000
# The documents of one slide's HTML blocks are sent only while they are no larger than this
# together; past it the slide keeps the pictures of its blocks. A block with the bundled
# echarts in it is about 1.1 MB, one with d3 about 280 KB.
MAX_BLOCK_BYTES = 4_000_000
# What ``open`` opens: the deck's built file (the .pptx, or output.html of an HTML deck), or its folder.
OPEN_TARGETS = ("file", "folder")


def _no_environment(fmt: str) -> dict | None:
    return None


def _no_art_direction(deck_id: str) -> str | None:
    return None


def _no_compose(deck_id: str) -> dict[str, str]:
    return {}


def _no_compose_file(deck_id: str, stamp: str) -> bytes | None:
    return None


def _no_blocks(deck_id: str, slug: str, stamp: str) -> list[str]:
    return []


def _no_block(deck_id: str, name: str) -> bytes | None:
    return None


@dataclass(frozen=True)
class DeckAccess:
    """How a server reads and writes a deck for the viewer. ``deck_id`` is the id the deck tools take.

    - ``open(deck_id, write)``: raises ValueError when the deck is unknown or the caller may
      not read it (``write=False``) or write to it (``write=True``: comments and the outline)
    - ``read_text(deck_id, rel)``: the UTF-8 text of ``rel`` (one of ``DECK_FILES``), or None
    - ``slide_slugs(deck_id)``: slugs that have a ``slides/<slug>.json|html``
    - ``previews(deck_id, fmt)``: ``{slug: stamp}`` of the slide preview images; a stamp
      changes whenever the image does
    - ``read_preview(deck_id, fmt, slug, stamp)``: that image's bytes, or None
    - ``submit_review(deck_id, body)``: write ``reviews/<id>.json`` through
      ``shared.review.create_review``, return ``{"id", "message"}``
    - ``preview_environment(fmt)``: what the server lacks to make previews
      (``preview_unavailable()``'s shape), or None
    - ``art_direction(deck_id)``: a stamp of ``specs/art-direction.html`` that changes whenever
      the file does, read without reading the file; None when the deck has none
    - ``compose(deck_id)``: ``{slug: stamp}`` of the newest ``compose/<slug>_<epoch>.json`` per
      slug (``COMPOSE_DEFS`` is the deck's defs), the Web UI's live-preview payloads
    - ``read_compose(deck_id, stamp)``: that file's bytes, or None
    - ``blocks(deck_id, slug, stamp)``: the names of the documents of the HTML blocks of
      ``slug`` that were stored with its compose payload ``stamp``, in block order
    - ``read_block(deck_id, name)``: that document's bytes, or None
    - ``locate(deck_id, target)`` (a server that runs on the user's machine): the path of the
      deck's built file (``target`` "file") or its folder ("folder"); None when it does not
      exist or the server does not open it
    - ``launch(path)``: open ``path`` with the OS default app. Given both, the viewer offers
      ``open``; a server without them leaves both None
    - ``write_outline(deck_id, data)``: put ``data`` at the deck's ``specs/outline.md``, as the
      bytes given. It takes no path: where the file is belongs to the server. ``save_outline``
      calls it only after ``open(deck_id, True)``; a server that does not save leaves it None
    - ``writable(deck_id)``: whether the caller may write to the deck (which includes reading
      it), without raising and without logging for a deck they may not: the viewer asks on
      every read of the deck. None on a server that does not say, where a deck that opens for
      reading counts as writable
    """

    open: Callable[[str, bool], None]
    read_text: Callable[[str, str], str | None]
    slide_slugs: Callable[[str], set[str]]
    previews: Callable[[str, str], dict[str, str]]
    read_preview: Callable[[str, str, str, str], bytes | None]
    submit_review: Callable[[str, dict], dict]
    preview_environment: Callable[[str], dict | None] = field(default=_no_environment)
    art_direction: Callable[[str], str | None] = field(default=_no_art_direction)
    compose: Callable[[str], dict[str, str]] = field(default=_no_compose)
    read_compose: Callable[[str, str], bytes | None] = field(default=_no_compose_file)
    blocks: Callable[[str, str, str], list[str]] = field(default=_no_blocks)
    read_block: Callable[[str, str], bytes | None] = field(default=_no_block)
    locate: Callable[[str, str], Path | None] | None = None
    launch: Callable[[Path], None] | None = None
    write_outline: Callable[[str, bytes], None] | None = None
    writable: Callable[[str], bool] | None = None

    @property
    def opens(self) -> bool:
        """Whether this server opens a deck's file or folder for the user (``open``)."""
        return self.locate is not None and self.launch is not None


def _deck_id(value: Any) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > MAX_DECK_ID or "\x00" in value:
        raise ValueError(f"deck_id must be a deck id of 1 to {MAX_DECK_ID} characters")
    return value


def _slide_size(deck_json: Any) -> tuple[int, int]:
    """deck.json ``slideSize`` in whole px, 1920 × 1080 when missing or invalid (as shared.review)."""
    size = deck_json.get("slideSize") if isinstance(deck_json, dict) else None
    if not isinstance(size, dict):
        return _DEFAULT_SLIDE_SIZE
    out = []
    for dim, default in zip(("width", "height"), _DEFAULT_SLIDE_SIZE):
        value = size.get(dim)
        ok = isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and value >= 1
        out.append(int(value) if ok else default)
    return out[0], out[1]


def _declares_slide_size(deck_json: Any) -> bool:
    """Whether deck.json states both dimensions of ``slideSize``, so 1920 × 1080 is not a guess."""
    size = deck_json.get("slideSize") if isinstance(deck_json, dict) else None
    if not isinstance(size, dict):
        return False
    return all(
        isinstance(value, (int, float)) and not isinstance(value, bool)
        and math.isfinite(value) and value >= 1
        for value in (size.get("width"), size.get("height"))
    )


def _drawn_ratio(deck_id: str, fmt: str, access: DeckAccess) -> float | None:
    """Width over height of what ``slide_preview`` draws for this deck, or None if nothing does.

    The compose payload's ``viewBox`` is asked first, because that is the box the SVG preview is
    drawn in; a deck with no compose payload has only its preview images, so the pixels of one
    are read instead. Either way this is the shape on screen, not a shape inferred from a file
    the viewer cannot open.
    """
    compose = _compose_stamps(deck_id, fmt, access)
    for slug in sorted(compose):
        parts = _json_file(access.read_compose(deck_id, compose[slug]))
        box = str((parts or {}).get("viewBox") or "").split()
        if len(box) != 4:
            continue
        try:
            width, height = float(box[2]), float(box[3])
        except ValueError:
            continue
        if width > 0 and height > 0:
            return width / height
    for slug, stamp in sorted(access.previews(deck_id, fmt).items()):
        data = access.read_preview(deck_id, fmt, slug, stamp)
        if not data:
            continue
        from PIL import Image

        try:
            with Image.open(io.BytesIO(data)) as img:
                width, height = img.size
        except Exception:  # noqa: BLE001 - an unreadable preview measures nothing
            continue
        if width > 0 and height > 0:
            return width / height
    return None


def _failed(error: str) -> dict:
    return {"ok": False, "errors": [error], "warnings": [], "slugs": []}


def _parse_deck(deck_text: str | None) -> tuple[Any, dict | None]:
    """(deck.json, None) or (None, the check_specs result for an unusable deck.json)."""
    if deck_text is None:
        return None, None
    try:
        deck_json = json.loads(deck_text)
    except json.JSONDecodeError:
        return None, _failed("deck.json is invalid JSON")
    if not isinstance(deck_json, dict):
        return None, _failed("deck.json must contain an object")
    return deck_json, None


def _check(deck_text: str | None, deck_json: Any, failed: dict | None, outline_text: str | None) -> dict:
    """The check_specs result for these files (the same messages as ``sdpm.api.check_specs``)."""
    missing = [m for m, text in (("deck.json is missing", deck_text), ("specs/outline.md is missing", outline_text))
               if text is None]
    if missing:
        return {"ok": False, "errors": missing, "warnings": [], "slugs": []}
    if failed:
        return failed
    return validate_specs(deck_json, outline_text)


def _format(deck_json: Any) -> str:
    try:
        return deck_output_format(deck_json)
    except ValueError:  # the check names the bad outputFormat
        return "pptx"


def _compose_stamps(deck_id: str, fmt: str, access: DeckAccess) -> dict[str, str]:
    """Compose stamps of the slides (the defs left out); a PPTX deck only, as in the Web UI."""
    if fmt != "pptx":
        return {}
    return {slug: stamp for slug, stamp in access.compose(deck_id).items() if slug != COMPOSE_DEFS}


def deck_view(deck_id: Any, access: DeckAccess) -> dict[str, Any]:
    """Everything the viewer's tabs show, without images (a few KB; the refresh button reloads it).

    ``slides`` are the outline's slide lines with a valid slug, in order: ``built`` when the
    slide file exists, ``preview`` the stamp of what ``slide_preview`` returns (the compose
    payload when there is one, else the image; None without either). ``preview_environment``
    is set only when a built slide has no preview and the server cannot make previews.

    ``slide_size`` is deck.json's, the px a review's rectangles are counted in — the same number
    ``shared.review`` writes into the review file, so the two cannot disagree. ``slide_shape`` is
    the shape a preview actually draws, in those same units, and is set only where deck.json
    declares no ``slideSize`` and 1920 × 1080 is therefore a guess: a deck whose template is not
    16:9 is drawn at its own shape instead of inside a 16:9 box. None when nothing was measured.
    ``open`` is ``{"file": bool, "folder": bool}``, which of the two the ``open`` action can open
    now, on a server that offers it; None on one that does not.
    ``template`` is deck.json's template name (None without one), shown beside the art direction.
    ``art_direction`` is the stamp of ``specs/art-direction.html`` (None without one): the viewer
    asks for the slides (``art_direction``) when it shows them and when the stamp has changed.
    ``name`` is deck.json's ``name`` (None without one). ``writable`` is whether the caller may
    write to the deck (comments and the outline): a view hides what would be refused, and the
    refusal itself is ``submit_review``'s and ``save_outline``'s own check.
    """
    deck_id = _deck_id(deck_id)
    # One permission check for a caller who may write (which includes reading); a caller who
    # may not is checked for reading, and refused here when that fails too.
    writable = access.writable is not None and access.writable(deck_id)
    if not writable:
        access.open(deck_id, False)
        writable = access.writable is None
    deck_text = access.read_text(deck_id, "deck.json")
    brief = access.read_text(deck_id, "specs/brief.md")
    outline_text = access.read_text(deck_id, OUTLINE)
    deck_json, failed = _parse_deck(deck_text)
    fmt = _format(deck_json)
    built = access.slide_slugs(deck_id)
    stamps = {**access.previews(deck_id, fmt), **_compose_stamps(deck_id, fmt, access)}
    entries = parse_outline_entries(outline_text or "")
    slides: list[dict] = []
    seen: set[str] = set()
    for e in entries:
        slug = e["slug"] if e["type"] == "slide" else None
        if slug is None or slug in seen or not OUTLINE_SLUG_RE.fullmatch(slug):
            continue
        seen.add(slug)
        slides.append({"slug": slug, "message": e["message"], "built": slug in built, "preview": stamps.get(slug)})
    lacking = any(s["built"] and s["preview"] is None for s in slides)
    width, height = _slide_size(deck_json)
    ratio = None if _declares_slide_size(deck_json) else _drawn_ratio(deck_id, fmt, access)
    return {
        "deck_id": deck_id,
        "name": _name(deck_json),
        "writable": writable,
        "format": fmt,
        "slide_size": [width, height],
        "slide_shape": [width, max(1, round(width / ratio))] if ratio else None,
        "brief": brief,
        "outline_text": outline_text,
        "outline": entries,
        "slides": slides,
        "check": _check(deck_text, deck_json, failed, outline_text),
        "art_direction": access.art_direction(deck_id),
        "template": _template(deck_json),
        "preview_environment": access.preview_environment(fmt) if lacking else None,
        "open": {t: access.locate(deck_id, t) is not None for t in OPEN_TARGETS} if access.opens else None,
    }


def _template(deck_json: Any) -> str | None:
    """deck.json's ``template``, the name the Art direction tab shows; None without one."""
    name = deck_json.get("template") if isinstance(deck_json, dict) else None
    return name if isinstance(name, str) and name and len(name) <= MAX_DECK_ID else None


def _name(deck_json: Any) -> str | None:
    """deck.json's ``name``, the deck's title; None without one."""
    name = deck_json.get("name") if isinstance(deck_json, dict) else None
    return name if isinstance(name, str) and name and len(name) <= MAX_DECK_ID else None


def art_direction(deck_id: Any, access: DeckAccess, load_icons: IconLoader | None = None) -> dict[str, Any]:
    """The deck's art direction as its sample slides, or ``{"available": False, "stamp": None}``.

    ``specs/art-direction.html`` is the style the deck is drawn in. It comes cut into ``head``,
    ``prelude`` and ``slides`` with its icons drawn in (``gallery.display_parts``, what
    ``style_previews`` returns for a style), so the viewer draws it as the gallery draws a
    style's slides. ``stamp`` is the one ``deck_view`` lists, read before the file: a file
    that changed in between is drawn under the older stamp and fetched again.
    """
    deck_id = _deck_id(deck_id)
    access.open(deck_id, False)
    stamp = access.art_direction(deck_id)
    html = access.read_text(deck_id, ART_DIRECTION) if stamp is not None else None
    if html is None:
        return {"available": False, "stamp": None}
    return {"available": True, "stamp": stamp, **display_parts([html], load_icons)[0]}


def _jpeg(data: bytes) -> str | None:
    """The image as a base64 JPEG whose long edge is at most ``PREVIEW_EDGE``; None if unreadable."""
    from PIL import Image

    try:
        with Image.open(io.BytesIO(data)) as img:
            img.load()
            if img.mode in ("RGBA", "LA", "P"):
                rgba = img.convert("RGBA")
                flat = Image.new("RGB", rgba.size, (255, 255, 255))
                flat.paste(rgba, mask=rgba.getchannel("A"))
            else:
                flat = img.convert("RGB")
        flat.thumbnail((PREVIEW_EDGE, PREVIEW_EDGE))
        out = io.BytesIO()
        flat.save(out, format="JPEG", quality=80)
    except Exception:  # noqa: BLE001 - any undecodable image is "no preview"
        return None
    return base64.b64encode(out.getvalue()).decode("ascii")


def _json_file(data: bytes | None) -> Any:
    if not data or len(data) > MAX_COMPOSE_BYTES:
        return None
    try:
        return json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return None


def _compose_parts(compose: Any, defs: Any) -> dict[str, Any] | None:
    """A compose payload (and the deck's defs payload) as the parts the viewer draws, or None
    when the payload is not one (the shape the Web UI's ``useDeckSurfacePorts`` accepts)."""
    if not isinstance(compose, dict) or compose.get("version") != COMPOSE_VERSION:
        return None
    view_box, bg_fill, bg_svg = compose.get("viewBox"), compose.get("bgFill"), compose.get("bgSvg")
    components = compose.get("components")
    if not (isinstance(view_box, str) and isinstance(bg_fill, str) and (bg_svg is None or isinstance(bg_svg, str))
            and isinstance(components, list)):
        return None
    svgs = [c.get("svg") for c in components if isinstance(c, dict)]
    if len(svgs) != len(components) or not all(isinstance(s, str) for s in svgs) or not (bg_svg or svgs):
        return None
    deck_defs = defs.get("defs") if isinstance(defs, dict) and defs.get("version") == COMPOSE_VERSION else None
    if isinstance(deck_defs, str):
        from sdpm.engine.preview.compose import referenced_defs

        used = referenced_defs(deck_defs, [bg_svg or "", *svgs])
    else:
        used = ""
    parts = {"viewBox": view_box, "bgFill": bg_fill, "bgSvg": bg_svg, "components": svgs, "defs": used}
    if len(view_box) + len(bg_fill) + len(bg_svg or "") + len(used) + sum(map(len, svgs)) > MAX_SVG_CHARS:
        return None
    detail = _component_detail(components)
    if detail is not None:
        parts["detail"] = detail
    return parts


def _component_detail(components: list[dict]) -> list[dict[str, Any]] | None:
    """What a view needs to draw the components in turn, one entry per component in the same
    order: its ``class``, its ``bbox`` (``{x, y, w, h}`` in viewBox units, or None), whether
    it ``changed`` since the build before, and ``chars``, the length of its text (the text
    itself is in the SVG). None when any component is not of that shape: the slide is then
    drawn whole, as it is without ``detail``."""
    detail = []
    for component in components:
        cls, bbox, changed, text = (component.get(key) for key in ("class", "bbox", "changed", "text"))
        if not isinstance(cls, str) or not isinstance(changed, bool) or not isinstance(text, str):
            return None
        if bbox is not None:
            if not isinstance(bbox, dict):
                return None
            bbox = {key: bbox.get(key) for key in ("x", "y", "w", "h")}
            try:
                if not all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)
                           for v in bbox.values()):
                    return None
            except OverflowError:  # an integer too large for a float (JSON has no limit on digits)
                return None
        detail.append({"class": cls, "bbox": bbox, "changed": changed, "chars": len(text)})
    return detail


def _block_boxes(compose: Any) -> list[dict[str, float]]:
    """The boxes of a compose payload's HTML blocks, as fractions of the slide. A list that is
    absent or is not one of boxes is no blocks (``parseBlockBoxes`` in the Web UI)."""
    blocks = compose.get("blocks") if isinstance(compose, dict) else None
    if not isinstance(blocks, list):
        return []
    boxes = []
    for block in blocks:
        if not isinstance(block, dict):
            return []
        box = {key: block.get(key) for key in ("x", "y", "width", "height")}
        if not all(isinstance(v, (int, float)) and not isinstance(v, bool) and 0 <= v <= 1 for v in box.values()):
            return []
        boxes.append(box)
    return boxes


def _svg_preview(deck_id: str, slug: str, fmt: str, access: DeckAccess) -> dict[str, Any] | None:
    if fmt != "pptx" or slug == COMPOSE_DEFS:
        return None
    stamps = access.compose(deck_id)
    stamp = stamps.get(slug)
    if stamp is None:
        return None
    defs_stamp = stamps.get(COMPOSE_DEFS)
    defs = _json_file(access.read_compose(deck_id, defs_stamp)) if defs_stamp is not None else None
    compose = _json_file(access.read_compose(deck_id, stamp))
    parts = _compose_parts(compose, defs)
    if parts is None:
        return None
    preview = {"slug": slug, "available": True, "kind": "svg", "stamp": stamp, **parts}
    boxes = _block_boxes(compose)
    if boxes:
        preview["blocks"] = boxes
    return preview


def slide_preview(deck_id: Any, slug: Any, access: DeckAccess) -> dict[str, Any]:
    """One slide's preview, or ``{"slug", "available": False}``.

    A PPTX slide with a compose payload comes as SVG parts (``kind`` "svg": ``viewBox``,
    ``bgFill``, ``bgSvg``, ``components`` (SVG strings) and the ``defs`` they reference), the
    final state the Web UI's live preview draws. Text and shapes stay vector; only embedded
    images are base64. Otherwise it is the preview image as a JPEG (``kind`` "image",
    ``mimeType``, ``data``). ``stamp`` is the one ``deck_view`` lists for the slide.

    A slide with HTML blocks also has ``blocks``: each block's box as fractions of the slide
    (``x``, ``y``, ``width``, ``height``), in drawing order. The SVG draws the picture of
    each block there; ``slide_blocks`` returns the documents to run over them.

    An SVG preview whose components all say so also has ``detail``, one entry per component
    in the order of ``components``: ``{"class", "bbox", "changed", "chars"}``
    (``_component_detail``), for a view that draws the slide a component at a time.
    """
    deck_id = _deck_id(deck_id)
    if not isinstance(slug, str) or not SLUG_RE.fullmatch(slug):
        raise ValueError("slug must be a slide slug")
    access.open(deck_id, False)
    deck_json, _ = _parse_deck(access.read_text(deck_id, "deck.json"))
    fmt = _format(deck_json)
    svg = _svg_preview(deck_id, slug, fmt, access)
    if svg is not None:
        return svg
    stamp = access.previews(deck_id, fmt).get(slug)
    data = access.read_preview(deck_id, fmt, slug, stamp) if stamp is not None else None
    encoded = _jpeg(data) if data else None
    if encoded is None:
        return {"slug": slug, "available": False}
    return {"slug": slug, "available": True, "kind": "image", "mimeType": "image/jpeg", "data": encoded, "stamp": stamp}


def slide_blocks(deck_id: Any, slug: Any, access: DeckAccess) -> dict[str, Any]:
    """The HTML blocks of one PPTX slide, for the viewer to run over the slide's preview.

    ``blocks`` holds, in drawing order, each block's box as fractions of the slide (``x``,
    ``y``, ``width``, ``height``), ``html``, the document the build put into the PPTX, and
    ``check``, the CRC-32 of that document as UTF-8. A host may change the strings of a
    view's call results on their way (Kiro Crew redacts what looks like a credential), and
    the viewer does not run a document that arrives changed. ``stamp`` is the compose
    payload the blocks were stored with, the one ``slide_preview`` returns for the slide.

    ``blocks`` is empty for a slide without blocks. It is also empty when the documents are
    not that payload's (there is another number of them than of boxes), cannot be read, or
    are larger than ``MAX_BLOCK_BYTES`` together: the slide then keeps its blocks' pictures.
    """
    deck_id = _deck_id(deck_id)
    if not isinstance(slug, str) or not SLUG_RE.fullmatch(slug):
        raise ValueError("slug must be a slide slug")
    access.open(deck_id, False)
    deck_json, _ = _parse_deck(access.read_text(deck_id, "deck.json"))
    stamp = None
    if _format(deck_json) == "pptx" and slug != COMPOSE_DEFS:
        stamp = access.compose(deck_id).get(slug)
    out: dict[str, Any] = {"slug": slug, "stamp": stamp, "blocks": []}
    if stamp is None:
        return out
    boxes = _block_boxes(_json_file(access.read_compose(deck_id, stamp)))
    names = access.blocks(deck_id, slug, stamp) if boxes else []
    # Box i and document i are one block only when both lists come from the same build.
    if len(names) != len(boxes):
        return out
    blocks, room = [], MAX_BLOCK_BYTES
    for box, name in zip(boxes, names):
        data = access.read_block(deck_id, name)
        if not data or len(data) > room:
            return out
        try:
            html = data.decode("utf-8")
        except UnicodeDecodeError:
            return out
        room -= len(data)
        blocks.append({**box, "html": html, "check": zlib.crc32(data)})
    out["blocks"] = blocks
    return out


def _fence(text: str) -> str:
    longest = max((len(m) for m in re.findall(r"`+", text)), default=0)
    return "`" * max(3, longest + 1)


def _block(lang: str, text: str) -> str:
    fence = _fence(text)
    return f"{fence}{lang}\n{text}{'' if text.endswith(chr(10)) else chr(10)}{fence}"


def outline_edit(deck_id: Any, base: Any, text: Any, access: DeckAccess) -> dict[str, Any]:
    """The user's outline edit as a message for the agent: a unified diff of ``base`` (the text
    the viewer loaded) to ``text``, or the whole text when that is shorter than the diff.
    Nothing is written. Returns ``{"message", "added", "deleted"}``.
    """
    deck_id = _deck_id(deck_id)
    for name, value in (("base", base), ("text", text)):
        if not isinstance(value, str) or len(value) > MAX_TEXT:
            raise ValueError(f"{name} must be the outline text, at most {MAX_TEXT} characters")
    old, new = base.splitlines(), text.splitlines()
    if old == new:
        raise ValueError("no changes to send")
    access.open(deck_id, False)
    current = access.read_text(deck_id, OUTLINE) or ""
    diff = list(difflib.unified_diff(old, new, f"a/{OUTLINE}", f"b/{OUTLINE}", lineterm=""))
    added = sum(1 for line in diff[2:] if line.startswith("+"))
    deleted = sum(1 for line in diff[2:] if line.startswith("-"))
    if len(diff) <= len(new):
        message = (f"I edited {OUTLINE} in the deck viewer. Apply this diff to {OUTLINE}, then check it with "
                   f"check_specs.\n\n{_block('diff', chr(10).join(diff))}")
        stale = f"{OUTLINE} changed after the viewer loaded it; the diff is against the version I saw."
    else:
        message = (f"I edited {OUTLINE} in the deck viewer. Write this text to {OUTLINE} as it is, then check "
                   f"it with check_specs.\n\n{_block('markdown', text)}")
        stale = f"{OUTLINE} changed after the viewer loaded it; my text replaces the version I saw."
    if current != base:
        message = f"{message}\n\n{stale}"
    return {"message": message, "added": added, "deleted": deleted}


def _outline_bytes(name: str, value: Any) -> bytes:
    """``value`` (the argument ``name`` of ``save_outline``) as the UTF-8 bytes of an outline;
    ValueError for anything but text of at most ``MAX_OUTLINE_BYTES`` bytes. The messages name
    the argument and never repeat its content."""
    if not isinstance(value, str):
        raise ValueError(f"{name} must be a string")
    too_long = ValueError(f"{name} exceeds {MAX_OUTLINE_BYTES} bytes")
    if len(value) > MAX_OUTLINE_BYTES:  # a character is at least a byte: not encoded to be counted
        raise too_long
    try:
        data = value.encode("utf-8")
    except UnicodeEncodeError:  # a lone surrogate: JSON can carry one, UTF-8 cannot
        raise ValueError(f"{name} must be text that UTF-8 can encode") from None
    if len(data) > MAX_OUTLINE_BYTES:
        raise too_long
    return data


def save_outline(deck_id: Any, base: Any, text: Any, access: DeckAccess) -> dict[str, Any]:
    """Write the user's outline to ``specs/outline.md``: ``text`` as it is, in UTF-8, with
    its line ends untouched. Returns ``{"bytes", "replaced"}``: the bytes written, and whether
    the file was no longer ``base`` (the text the view loaded; "" when there was no file).

    The file is overwritten either way, as the Web UI's own outline write does: the view
    tells the agent what changed in the same turn, and says so when ``replaced``. The view
    passes no path: the server's ``write_outline`` knows where the outline is.

    Refused with ``ValueError``, in this order and before anything is read or written: a bad
    ``deck_id``; a ``text`` that is not a string, is empty (``app_action`` gives an argument
    left out the empty string, and a call without ``text`` must not empty the file), holds a
    NUL or is over ``MAX_OUTLINE_BYTES`` in UTF-8 (the Web UI's rule for the same file,
    ``shared.schema.validate_outline_content``); a ``base`` that is not a string of that
    size; a caller who may not write to the deck (``access.open(deck_id, True)``); a server
    that does not save the outline. The outline's format is not checked here: ``deck`` reports
    it (``check``) on the next read.
    """
    deck_id = _deck_id(deck_id)
    data = _outline_bytes("text", text)
    if not data:
        raise ValueError("text must not be empty")
    if "\x00" in text:
        raise ValueError("text must not contain NUL bytes")
    _outline_bytes("base", base)
    access.open(deck_id, True)
    if access.write_outline is None:
        raise ValueError("this server does not save the outline")
    replaced = (access.read_text(deck_id, OUTLINE) or "") != base
    access.write_outline(deck_id, data)
    return {"bytes": len(data), "replaced": replaced}


def submit_review(deck_id: Any, review: Any, access: DeckAccess) -> dict[str, Any]:
    """Save the user's slide comments as ``reviews/<id>.json``; returns ``{"id", "message"}``,
    the message being the Web UI's review message for ``ui/message``."""
    deck_id = _deck_id(deck_id)
    if not isinstance(review, dict) or not review:
        raise ValueError("review must be an object {note, comments}")
    access.open(deck_id, True)
    return access.submit_review(deck_id, review)


def open_target(deck_id: Any, target: Any, access: DeckAccess) -> dict[str, Any]:
    """Open the deck's built file (``target`` "file") or its folder ("folder") with the OS
    default app, through the server's ``locate`` and ``launch``; the path comes from the
    server, never from the view. Returns ``{"target", "name"}`` (the opened file or folder name).
    """
    deck_id = _deck_id(deck_id)
    if target not in OPEN_TARGETS:
        raise ValueError(f"target must be one of {', '.join(OPEN_TARGETS)}")
    if not access.opens:
        raise ValueError("this server does not open files")
    access.open(deck_id, False)
    path = access.locate(deck_id, target)
    if path is None:
        raise ValueError("the deck has no built file yet" if target == "file" else "only a deck folder in the deck root opens from here")
    access.launch(path)
    return {"target": target, "name": path.name}
