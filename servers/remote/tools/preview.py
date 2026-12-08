# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Slide preview retrieval as multimodal image content for agent visual review."""

import io
import logging

from mcp.server.mcpserver import Image
from PIL import Image as PILImage

from storage import Storage

logger = logging.getLogger("sdpm.preview")

# Long-edge pixel limits per quality level.
_MAX_LONG_EDGE: dict[str, int] = {"low": 800, "high": 1280}

# JPEG quality for preview images (80 = good visual quality, ~6x smaller than PNG).
_JPEG_QUALITY: int = 80


def _resize_to_jpeg(data: bytes, quality: str) -> bytes:
    """Resize a PNG image and convert to JPEG for compact transfer.

    PNG previews are large (1-3 MB) and become enormous as base64 text.
    JPEG at quality 80 reduces size ~6x while preserving visual clarity
    sufficient for agent review.

    Args:
        data: Raw PNG bytes from S3.
        quality: "low" (800px) or "high" (1280px) long-edge limit.

    Returns:
        JPEG bytes.
    """
    max_edge = _MAX_LONG_EDGE[quality]
    img = PILImage.open(io.BytesIO(data))
    w, h = img.size
    if max(w, h) > max_edge:
        scale = max_edge / max(w, h)
        img = img.resize((int(w * scale), int(h * scale)), PILImage.LANCZOS)
    img = img.convert("RGB")
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=_JPEG_QUALITY)
    return buf.getvalue()


def get_preview(
    deck_id: str,
    slugs: list[str],
    storage: Storage,
    quality: str = "high",
    not_refreshed: dict[str, int] | None = None,
) -> list:
    """Fetch slide previews from S3, resize, convert to JPEG, and return as Image list.

    Resolves each slug to the latest epoch-keyed webp in S3.

    Args:
        deck_id: The deck ID.
        slugs: List of slide slugs to preview.
        storage: Storage backend instance.
        quality: "low" (800px long edge) or "high" (1280px long edge).
        not_refreshed: slug → epoch of a build whose preview of that slug failed. A
            preview older than that epoch is served with a line saying so.

    Returns:
        List of str and Image objects for MCP content serialization.
    """
    from shared.artifact_keys import build_slide_key_map, slide_preview_slug_epoch

    def latest() -> dict[str, str]:
        return build_slide_key_map(storage.list_files(prefix=f"previews/{deck_id}/", bucket=storage.pptx_bucket))

    key_map = latest()
    result: list = []
    for slug in slugs:
        key = key_map.get(slug)
        if not key:
            raise Exception(f"NoSuchKey: preview not found for slide '{slug}'")
        try:
            data = storage.download_file_from_pptx_bucket(key=key)
        except Exception:
            # A newer build's job deletes the previews it replaces: read its listing once.
            key_map = latest()
            newer = key_map.get(slug)
            if not newer or newer == key:
                raise
            key = newer
            data = storage.download_file_from_pptx_bucket(key=key)
        jpeg_data = _resize_to_jpeg(data=data, quality=quality)
        result.append(f"Slide {slug}")
        failed = (not_refreshed or {}).get(slug)
        if failed is not None and slide_preview_slug_epoch(key)[1] < failed:
            result.append(f"The last build could not refresh the preview of {slug}: "
                          "this image is from an earlier build.")
        result.append(Image(data=jpeg_data, format="jpeg"))
    return result


def get_html_preview(
    deck_id: str,
    slugs: list[str],
    storage: Storage,
    quality: str = "high",
) -> list:
    """The browser-check PNGs of an HTML deck's slides, as ``get_preview`` returns them.

    Resolves each slug to its latest ``html/{deck}/png/{slug}_{epoch}.png``. A slug
    without one (never checked, or its check did not finish) gets a text line instead.

    Returns:
        List of str and Image objects for MCP content serialization.
    """
    from shared.artifact_keys import build_html_png_key_map, png_prefix

    key_map = build_html_png_key_map(storage.list_files(prefix=png_prefix(deck_id), bucket=storage.pptx_bucket))
    result: list = []
    for slug in slugs:
        key = key_map.get(slug)
        data = None
        if key:
            try:
                data = storage.download_file_from_pptx_bucket(key=key)
            except Exception:  # superseded or removed between the listing and the download
                logger.info("HTML PNG %s vanished before download", key, exc_info=True)
        if data is None:
            result.append(f'No PNG for {slug} yet: run run_python with measure_slides=["{slug}"]')
            continue
        result.append(f"Slide {slug}")
        result.append(Image(data=_resize_to_jpeg(data=data, quality=quality), format="jpeg"))
    return result
