# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

"""Inspect an uploaded asset file: the only gate before a user asset is stored.

Order: size, format from the leading bytes, extension match, then the per-format check
(Pillow for PNG / JPEG, :mod:`.svg_sanitize` for SVG). Raster bytes are stored as they
came; an SVG is stored sanitized.
"""

from __future__ import annotations

import io
import re
import warnings
from dataclasses import dataclass
from pathlib import PurePath

from .rules import EXTENSIONS, FORMATS, MAX_ASSET_BYTES, MAX_ASSET_PIXELS, AssetRejected
from .svg_sanitize import sanitize_svg_sized

_PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
_JPEG_MAGIC = b"\xff\xd8\xff"
_XML_PROLOG_ITEM = re.compile(r"\s*(?:<\?.*?\?>|<!--.*?-->)", re.DOTALL)
_DOCTYPE_START = re.compile(r"\s*<!DOCTYPE\b", re.IGNORECASE)


@dataclass(frozen=True)
class InspectedAsset:
    format: str            # "svg" | "png" | "jpeg"
    ext: str               # ".svg" | ".png" | ".jpg"
    content_type: str
    data: bytes            # the bytes to store (sanitized SVG, raster unchanged)
    width: float | None
    height: float | None
    aspect_ratio: float    # 1.0 when unknown
    sanitized: dict        # {"changed": bool, "visual": bool, "removed": [str]}


def _skip_doctype(text: str, pos: int) -> int:
    """The index after a DOCTYPE starting at ``pos`` (its internal subset included)."""
    close = text.find(">", pos)
    bracket = text.find("[", pos)
    if bracket != -1 and (close == -1 or bracket < close):
        end = text.find("]", bracket)
        close = text.find(">", end) if end != -1 else -1
    return close + 1 if close != -1 else len(text)


def _looks_like_svg(data: bytes) -> bool:
    """UTF-8 without NUL whose first element, after the prolog, is ``<svg``."""
    if b"\x00" in data:
        return False
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return False
    text = text.removeprefix("\ufeff")
    pos = 0
    while True:
        match = _XML_PROLOG_ITEM.match(text, pos)
        if match:
            pos = match.end()
            continue
        match = _DOCTYPE_START.match(text, pos)
        if match:
            pos = _skip_doctype(text, match.end())
            continue
        break
    head = text[pos:].lstrip()
    return head.startswith("<svg") and head[4:5] in (" ", "\t", "\r", "\n", ">", "/")


def _detect(data: bytes) -> str | None:
    if data.startswith(_PNG_MAGIC):
        return "png"
    if data.startswith(_JPEG_MAGIC):
        return "jpeg"
    if _looks_like_svg(data):
        return "svg"
    return None


def _ratio(width: float | None, height: float | None) -> float:
    if width and height and width > 0 and height > 0:
        return round(width / height, 4)
    return 1.0


def _inspect_raster(data: bytes) -> tuple[int, int]:
    from PIL import Image

    with warnings.catch_warnings():
        warnings.simplefilter("error", Image.DecompressionBombWarning)
        try:
            image = Image.open(io.BytesIO(data))
        except (Image.DecompressionBombWarning, Image.DecompressionBombError):
            raise AssetRejected("too_many_pixels", f"The image has more than {MAX_ASSET_PIXELS} pixels")
        except Exception as error:  # noqa: BLE001 - any decoder failure is an invalid image
            raise AssetRejected("image_invalid", f"The image cannot be opened: {error}")
        width, height = image.size
        if width * height > MAX_ASSET_PIXELS:
            raise AssetRejected("too_many_pixels", f"The image has more than {MAX_ASSET_PIXELS} pixels")
        try:
            image.verify()
        except Exception as error:  # noqa: BLE001 - verify() raises decoder-specific errors
            raise AssetRejected("image_invalid", f"The image is damaged: {error}")
    return width, height


def inspect_asset(data: bytes, filename: str) -> InspectedAsset:
    """Check ``data`` (named ``filename``) and return what to store; raises AssetRejected."""
    if not data or len(data) > MAX_ASSET_BYTES:
        raise AssetRejected("too_large", f"Files are 1 byte to {MAX_ASSET_BYTES} bytes")
    fmt = _detect(data)
    if fmt is None:
        raise AssetRejected("unsupported_type", "Only SVG, PNG and JPEG files are accepted")
    declared = EXTENSIONS.get(PurePath(filename).suffix.lower())
    if declared is None:
        raise AssetRejected("unsupported_type", "Only .svg, .png, .jpg and .jpeg files are accepted")
    if declared != fmt:
        raise AssetRejected("extension_mismatch", f"The file extension does not match its content ({fmt})")
    content_type, ext = FORMATS[fmt]

    if fmt == "svg":
        stored, report, (width, height) = sanitize_svg_sized(data)
    else:
        width, height = _inspect_raster(data)
        stored, report = data, {"changed": False, "visual": False, "removed": []}
    return InspectedAsset(
        format=fmt,
        ext=ext,
        content_type=content_type,
        data=stored,
        width=width,
        height=height,
        aspect_ratio=_ratio(width, height),
        sanitized=report,
    )
