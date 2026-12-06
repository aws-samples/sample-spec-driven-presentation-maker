# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Shared server utilities for background tasks."""

import threading
import time
import logging
import shutil
import tempfile
from pathlib import Path

from storage import Storage

logger = logging.getLogger("sdpm.mcp")


def _generate_webp_background(
    deck_id: str, pptx_path: Path, tmpdir: Path, storage: Storage, slugs: list[str],
    user_id: str = "", *, rev: int,
) -> None:
    """Background WebP preview generation → S3 upload → tmpdir cleanup.

    ``rev`` is the build's revision (``Storage.next_build_rev``, taken before its
    snapshot) and the epoch of every key written here. Only keys below it are
    deleted, and only once their replacement is in place: the newer previews of a
    run_python that committed during this build survive, and so does the recorded
    thumbnail until the deck record has moved past it."""
    from shared.artifact_keys import slide_preview_slug_epoch
    from storage import StaleBuildError
    from tools.generate import generate_previews

    try:
        preview_dir = Path(tempfile.mkdtemp())
        try:
            prefix = f"previews/{deck_id}/"
            thumb_prefix = f"{prefix}thumbnail_"
            t0 = time.monotonic()
            # Runs on its own thread — LibreOffice + pdftoppm take tens of seconds.
            webp_files = generate_previews(pptx_path, preview_dir)
            logger.info("webp previews rendered in %.1fs for deck %s", time.monotonic() - t0, deck_id)
            t1 = time.monotonic()
            uploaded: set[str] = set()
            for i, webp_path in enumerate(webp_files):
                slug = slugs[i] if i < len(slugs) else f"slide_{i + 1:02d}"
                s3_key = f"{prefix}{slug}_{rev}.webp"
                storage.upload_file(key=s3_key, data=webp_path.read_bytes(), content_type="image/webp")
                uploaded.add(slug)
            logger.info("webp upload of %d files took %.1fs for deck %s", len(webp_files), time.monotonic() - t1, deck_id)
            # Older previews of the slides rendered here and of slides no longer in the
            # deck; the thumbnails go with the thumbnail record below.
            not_rendered = set(slugs) - uploaded
            for key in storage.list_files(prefix=prefix, bucket=storage.pptx_bucket):
                se = slide_preview_slug_epoch(key)
                if key.startswith(thumb_prefix) or se is None or se[0] in not_rendered or se[1] >= rev:
                    continue
                try:
                    storage._s3.delete_object(Bucket=storage.pptx_bucket, Key=key)
                except Exception:
                    logger.warning("Failed to delete old preview key: %s", key)
            logger.info("WebP previews uploaded: %d slides for deck %s", len(webp_files), deck_id)

            # Thumbnail: resize first slide to 480px width
            if webp_files and user_id:
                from PIL import Image
                thumb_img = Image.open(webp_files[0])
                thumb_img.thumbnail((480, 270), Image.LANCZOS)
                thumb_path = preview_dir / "thumbnail.webp"
                thumb_img.save(thumb_path, "WEBP", quality=70)
                thumb_key = f"{thumb_prefix}{rev}.webp"
                storage.upload_file(key=thumb_key, data=thumb_path.read_bytes(), content_type="image/webp")
                try:
                    storage.update_deck(
                        deck_id=deck_id, user_id=user_id, updates={"thumbnailS3Key": thumb_key},
                        rev_attr="thumbRev", rev=rev,
                    )
                except StaleBuildError:
                    # A newer build's thumbnail is recorded: this one is not referenced.
                    stale = [thumb_key]
                else:
                    logger.info("Thumbnail uploaded for deck %s: %s", deck_id, thumb_key)
                    stale = [
                        k for k in storage.list_files(prefix=thumb_prefix, bucket=storage.pptx_bucket)
                        if (se := slide_preview_slug_epoch(k)) and se[1] < rev
                    ]
                for k in stale:
                    try:
                        storage._s3.delete_object(Bucket=storage.pptx_bucket, Key=k)
                    except Exception:
                        pass
        finally:
            shutil.rmtree(preview_dir, ignore_errors=True)
    except Exception as e:
        logger.warning("WebP generation failed for deck %s: %s", deck_id, e)
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


def schedule_webp_background(
    deck_id: str, pptx_path: Path, tmpdir: Path, storage: Storage, slugs: list[str],
    user_id: str = "", *, rev: int,
) -> None:
    """Run WebP preview generation on a daemon thread.

    Tools execute on worker threads (no event loop), so this must not depend
    on asyncio — an earlier ``get_event_loop().create_task`` version silently
    produced no previews and no thumbnail once tools were offloaded.
    Falls back to tmpdir cleanup if the thread cannot be started.
    """
    try:
        threading.Thread(
            target=_generate_webp_background,
            args=(deck_id, pptx_path, tmpdir, storage, slugs),
            kwargs={"user_id": user_id, "rev": rev},
            name=f"webp-{deck_id}",
            daemon=True,
        ).start()
    except Exception:
        logger.warning("could not start WebP background thread for deck %s", deck_id, exc_info=True)
        shutil.rmtree(tmpdir, ignore_errors=True)
