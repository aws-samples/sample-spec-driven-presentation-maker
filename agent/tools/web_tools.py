# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Strands Agent tool for fetching web pages, PDFs, and images.

Requests go through sdpm's URL fetcher, the one the MCP attachment tools use: public
http(s) addresses only, every redirect hop checked again, and the connection pinned to
the IP that passed the check (so a DNS answer cannot change between check and connect).
"""

import io
from urllib.parse import urldefrag

import charset_normalizer
import html2text
from sdpm.tools.attachment.errors import AttachmentError, SSRFBlocked
from sdpm.tools.attachment.fetcher import fetch_url
from strands import tool

_IMAGE_FORMATS = {"image/png": "png", "image/jpeg": "jpeg", "image/gif": "gif", "image/webp": "webp"}
#: The long edge an image reaches the model at. Claude reads a larger image at this size
#: anyway, and Bedrock refuses one over 8000 px on a side, so a larger image is scaled
#: down here: the model sees the same thing, and a poster-sized figure no longer fails.
MAX_IMAGE_EDGE = 1568
_USER_AGENT = "Mozilla/5.0 (compatible; sdpm-agent/1.0)"


def _error(text: str) -> dict:
    return {"status": "error", "content": [{"text": text}]}


def _fit_image(data: bytes, fmt: str) -> tuple[bytes, str, str]:
    """Scale an image down to MAX_IMAGE_EDGE on its long edge.

    Returns the bytes and format to send and a note on the size for the tool result. An
    image within the limit, or one Pillow cannot read, is passed through unchanged.
    """
    from PIL import Image

    try:
        with Image.open(io.BytesIO(data)) as img:
            width, height = img.size
            if max(width, height) <= MAX_IMAGE_EDGE:
                return data, fmt, f"{width}x{height}"
            img.seek(0)  # an animated GIF or WebP: its first frame
            scaled = img.copy()
    except Exception:  # noqa: BLE001 — an unreadable image is the model's to judge
        return data, fmt, "size unknown"
    scaled.thumbnail((MAX_IMAGE_EDGE, MAX_IMAGE_EDGE), Image.LANCZOS)
    out = io.BytesIO()
    if fmt == "jpeg":
        scaled.convert("RGB").save(out, format="JPEG", quality=90)
    else:
        fmt = "png"
        scaled.save(out, format="PNG")
    note = f"{width}x{height}, shown scaled to {scaled.width}x{scaled.height}"
    return out.getvalue(), fmt, note


def _decode_html(data: bytes, charset: str | None) -> str:
    """Decode with the declared charset; detect it when the server sent none or Latin-1.

    Latin-1 is HTTP's default when no charset is given and turns UTF-8 pages into mojibake.
    """
    encoding = charset
    if not encoding or encoding.lower().replace("-", "") == "iso88591":
        encoding = charset_normalizer.detect(data)["encoding"] or "utf-8"
    try:
        return data.decode(encoding, errors="replace")
    except LookupError:
        return data.decode("utf-8", errors="replace")


@tool
def web_fetch(
    url: str,
    max_chars: int = 20000,
    start: int = 0,
    include_images: bool = False,
    page_start: int = 0,
) -> dict | str:
    """Fetch a web page, PDF, or image from a URL.

    - HTML pages are returned as Markdown text.
    - PDFs are returned as extracted text per page plus page images for visual analysis.
    - Images (PNG, JPEG, GIF, WebP) are returned as image content for vision analysis.

    Public http(s) URLs on ports 80 and 443 can be fetched.

    For long HTML pages, use 'start' to paginate through the content.
    For PDFs, use 'page_start' to skip pages (e.g. page_start=5 for pages 6-10).

    When include_images is True, image references (![alt](url)) are preserved in the
    Markdown output. You can then fetch individual images by calling web_fetch(url) on
    the image URLs that are relevant for the presentation.

    Args:
        url: The URL to fetch.
        max_chars: Maximum characters to return for HTML (default 20000).
        start: Character offset to start from, for HTML reading continuation.
        include_images: If True, keep image URLs in Markdown output (default False).
        page_start: Page offset for PDF pagination (default 0). Use the value from the truncation message.

    Returns:
        Markdown text for HTML, or structured ToolResult for PDF/image.
    """
    # The fragment never reaches the server; the fetcher rejects URLs that carry one.
    target, _fragment = urldefrag(url)
    try:
        fetched = fetch_url(target, user_agent=_USER_AGENT)
    except SSRFBlocked as e:
        return _error(f"Blocked {url}: {e.message}. web_fetch reaches public internet addresses only.")
    except AttachmentError as e:
        return _error(f"Could not fetch {url}: {e.message}")

    ct = (fetched.content_type or "").lower()
    data = fetched.data

    # --- Image ---
    if ct in _IMAGE_FORMATS:
        image, fmt, size = _fit_image(data, _IMAGE_FORMATS[ct])
        return {
            "status": "success",
            "content": [
                {"image": {"format": fmt, "source": {"bytes": image}}},
                {"text": f"Image fetched from {url} ({ct}, {len(data)} bytes, {size})"},
            ],
        }

    # --- PDF ---
    if ct == "application/pdf":
        return _handle_pdf(url, data, page_start=page_start)

    # --- HTML (default) ---
    h = html2text.HTML2Text()
    h.ignore_links = False
    h.ignore_images = not include_images
    h.body_width = 0
    markdown = h.handle(_decode_html(data, fetched.charset))

    total = len(markdown)
    chunk = markdown[start : start + max_chars]
    end = start + len(chunk)

    if end < total:
        chunk += f"\n\n---\n[Truncated: showing chars {start}-{end} of {total}. Use start={end} to continue.]"

    return chunk


def _handle_pdf(url: str, data: bytes, *, page_start: int = 0) -> dict:
    """Extract text, page images, and embedded images from PDF bytes.

    Safety limits to prevent oversized responses:
    - Processes up to MAX_PAGES pages per call (use page_start to paginate)
    - Renders up to MAX_PAGE_IMAGES page images for visual analysis
    - Embedded images are listed as metadata only; agent can fetch individually
    - Total response size is capped at MAX_RESPONSE_BYTES
    """
    import pymupdf

    MAX_PAGES = 5
    MAX_PAGE_IMAGES = 3
    MAX_EMBEDDED_IMAGES = 10
    MAX_RESPONSE_BYTES = 10 * 1024 * 1024  # 10 MB

    doc = pymupdf.open(stream=data, filetype="pdf")
    total_pages = doc.page_count
    page_end = min(page_start + MAX_PAGES, total_pages)
    content: list[dict] = []
    content.append({
        "text": f"PDF: {url} ({total_pages} pages, showing pages {page_start + 1}-{page_end})"
    })

    response_bytes = 0
    page_images_rendered = 0
    embedded_images_count = 0

    for i, page in enumerate(doc):
        if i < page_start:
            continue
        if i >= page_end:
            break

        # Text extraction (lightweight)
        text = page.get_text()
        if text.strip():
            content.append({"text": f"--- Page {i + 1} ---\n{text.strip()}"})

        # Render page as image (limited count)
        if page_images_rendered < MAX_PAGE_IMAGES:
            pix = page.get_pixmap(dpi=150)
            # A large page (a poster, a drawing sheet) renders past the model's limit at 150 dpi.
            img_bytes, _fmt, _size = _fit_image(pix.tobytes("png"), "png")
            if response_bytes + len(img_bytes) > MAX_RESPONSE_BYTES:
                content.append({"text": f"[Page {i + 1} image skipped: response size limit reached]"})
                break
            content.append({"image": {"format": "png", "source": {"bytes": img_bytes}}})
            response_bytes += len(img_bytes)
            page_images_rendered += 1
        else:
            content.append({"text": f"[Page {i + 1} image skipped: page image limit ({MAX_PAGE_IMAGES}) reached]"})

        # List embedded images as metadata only
        for img_info in page.get_images(full=True):
            embedded_images_count += 1
            if embedded_images_count > MAX_EMBEDDED_IMAGES:
                break
            xref = img_info[0]
            try:
                base_image = doc.extract_image(xref)
                if not base_image:
                    continue
                w = base_image.get("width", "?")
                h = base_image.get("height", "?")
                ext = base_image.get("ext", "?")
                size = len(base_image.get("image", b""))
                content.append({"text": f"[Embedded image page {i + 1}: {w}x{h} {ext}, {size} bytes, xref={xref}]"})
            except Exception:
                continue

    if page_end < total_pages:
        content.append({
            "text": f"\n[{total_pages - page_end} more pages not shown. "
            f"Call web_fetch with page_start={page_end} to continue reading.]"
        })
    if embedded_images_count > MAX_EMBEDDED_IMAGES:
        content.append({"text": f"[{embedded_images_count - MAX_EMBEDDED_IMAGES}+ more embedded images not listed]"})

    doc.close()
    return {"status": "success", "content": content}
