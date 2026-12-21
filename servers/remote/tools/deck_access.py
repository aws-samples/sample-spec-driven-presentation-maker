# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""S3 storage for the deck viewer (``sdpm.tools.apps.deck.DeckAccess``).

Every operation starts with the caller's permission check (``open``): ``read`` to view a
deck, ``edit_slide`` (the deck's owner) to comment on it or to write its outline, the same
permissions the Web UI's API uses. Reviews
are written the way the cloud API route writes them (old files under ``reviews/`` deleted, the
new object created only if absent), through the shared contract in ``shared/review.py``.
The outline is written the way the cloud API's ``PUT /decks/{id}/specs/outline`` writes it:
one object at the fixed key ``decks/{deck_id}/specs/outline.md``, then the deck's ``updatedAt``.
Previews are read as they are: a host gives a view's call about 20 seconds, so nothing here
waits for a preview still being rendered. Compose payloads are read from
``decks/{deck_id}/compose/`` (newest per slug, as ``api/index.py`` picks them for the Web UI).
The art direction's stamp is the object's ETag, read with a HEAD: the viewer reads the deck
again every few seconds, and the style itself only when it shows it.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any, Callable

from sdpm.tools.apps.deck import ART_DIRECTION, DECK_FILES, OUTLINE, DeckAccess
from shared.artifact_keys import (
    BLOCK_NAME_RE,
    COMPOSE_NAME_RE,
    block_keys_of,
    block_prefix,
    build_html_png_key_map,
    build_slide_key_map,
    compose_prefix,
    latest_compose_keys,
    png_prefix,
)
from shared.review import create_review, older_review_files

logger = logging.getLogger("sdpm.deck_access")


def make(
    get_storage: Callable[[], Any], check: Callable[[str, str], None], *,
    can_write: Callable[[str], bool], user_id: Callable[[], str],
) -> DeckAccess:
    """A ``DeckAccess`` over ``get_storage()`` (read at call time) that runs ``check(deck_id, action)`` first.

    ``check`` raises (and logs) when the caller may not do ``action``. ``can_write(deck_id)``
    answers the same question for ``edit_slide`` as a bool, without logging: the viewer asks it
    on every read of a deck. ``user_id()`` is the caller, whose deck record a write touches.
    """

    def open_(deck_id: str, write: bool) -> None:
        check(deck_id, "edit_slide" if write else "read")

    def writable(deck_id: str) -> bool:
        try:
            return can_write(deck_id) is True
        except Exception:  # noqa: BLE001 - a check that cannot be made is "may not write"; open() then says why
            return False

    def write_outline(deck_id: str, data: bytes) -> None:
        # Reached only through deck.save_outline, after open_(deck_id, True): the caller owns
        # the record of this very deck_id, so the key below is under a prefix that is theirs.
        storage = get_storage()
        storage.upload_file(
            key=f"decks/{deck_id}/{OUTLINE}", data=data, content_type="text/markdown; charset=utf-8",
        )
        try:
            storage.update_deck(deck_id, user_id(), {"updatedAt": datetime.now(timezone.utc).isoformat()})
        except Exception as e:  # noqa: BLE001 - the outline is saved; only the deck list's order is stale
            logger.warning("outline saved, updatedAt not set: deck=%r error=%r", deck_id, e)
        logger.info("outline saved: deck=%r bytes=%d", deck_id, len(data))

    def read_text(deck_id: str, rel: str) -> str | None:
        if rel not in DECK_FILES:
            return None
        try:
            return get_storage().download_file_from_pptx_bucket(key=f"decks/{deck_id}/{rel}").decode("utf-8")
        except Exception:  # noqa: BLE001 - missing or unreadable is "no file"
            return None

    def art_direction(deck_id: str) -> str | None:
        try:
            etag = get_storage().head_object(key=f"decks/{deck_id}/{ART_DIRECTION}").get("ETag")
        except Exception:  # noqa: BLE001 - missing or unreadable is "no art direction"
            return None
        return etag.strip('"') or None if isinstance(etag, str) else None

    def slide_slugs(deck_id: str) -> set[str]:
        prefix = f"decks/{deck_id}/slides/"
        storage = get_storage()
        slugs = set()
        for key in storage.list_files(prefix=prefix, bucket=storage.pptx_bucket):
            name = key[len(prefix):]
            if "/" not in name and name.endswith((".json", ".html")):
                slugs.add(name.rsplit(".", 1)[0])
        return slugs

    def previews(deck_id: str, fmt: str) -> dict[str, str]:
        storage = get_storage()
        if fmt == "html":
            return build_html_png_key_map(storage.list_files(prefix=png_prefix(deck_id), bucket=storage.pptx_bucket))
        return build_slide_key_map(storage.list_files(prefix=f"previews/{deck_id}/", bucket=storage.pptx_bucket))

    def read_preview(deck_id: str, fmt: str, slug: str, stamp: str) -> bytes | None:
        # ``stamp`` is the S3 key previews() listed under this deck's prefix.
        try:
            return get_storage().download_file_from_pptx_bucket(key=stamp)
        except Exception as e:  # noqa: BLE001 - a preview that cannot be read is "no preview"
            logger.warning("preview %s of %s unreadable: %s", slug, deck_id, e)
            return None

    def compose(deck_id: str) -> dict[str, str]:
        storage = get_storage()
        prefix = compose_prefix(deck_id)
        keys = [k for k in storage.list_files(prefix=prefix, bucket=storage.pptx_bucket) if "/" not in k[len(prefix):]]
        return latest_compose_keys(keys, prefix)

    def read_compose(deck_id: str, stamp: str) -> bytes | None:
        # ``stamp`` is an S3 key compose() listed; only keys directly under this deck's prefix are read.
        prefix = compose_prefix(deck_id)
        if not stamp.startswith(prefix) or "/" in stamp[len(prefix):]:
            return None
        try:
            return get_storage().download_file_from_pptx_bucket(key=stamp)
        except Exception as e:  # noqa: BLE001 - a payload that cannot be read is "no compose"
            logger.warning("compose %s of %s unreadable: %s", stamp, deck_id, e)
            return None

    def blocks(deck_id: str, slug: str, stamp: str) -> list[str]:
        # ``stamp`` is the S3 key compose() listed for ``slug``: a slide's block documents are
        # uploaded with its payload's epoch (html/{deck_id}/block/{slug}_{epoch}_{n}.html).
        prefix = compose_prefix(deck_id)
        named = COMPOSE_NAME_RE.fullmatch(stamp[len(prefix):]) if stamp.startswith(prefix) else None
        if named is None or named.group(1) != slug:
            return []
        storage = get_storage()
        try:
            at = block_prefix(deck_id)
            keys = storage.list_files(prefix=at, bucket=storage.pptx_bucket)
        except Exception as e:  # noqa: BLE001 - blocks that cannot be listed are "no blocks"
            logger.warning("HTML blocks of %s cannot be listed: %s", deck_id, e)
            return []
        return block_keys_of(keys, at, slug, int(named.group(2)))

    def read_block(deck_id: str, name: str) -> bytes | None:
        # ``name`` is an S3 key blocks() listed; only block documents of this deck are read.
        try:
            at = block_prefix(deck_id)
            if not name.startswith(at) or not BLOCK_NAME_RE.fullmatch(name[len(at):]):
                return None
            return get_storage().download_file_from_pptx_bucket(key=name)
        except Exception as e:  # noqa: BLE001 - a document that cannot be read is "no blocks"
            logger.warning("HTML block %s of %s unreadable: %s", name, deck_id, e)
            return None

    def submit_review(deck_id: str, body: dict) -> dict:
        storage = get_storage()
        try:
            deck_json = storage.get_deck_json(deck_id)
        except Exception:  # noqa: BLE001 - the default slide size applies
            deck_json = {}
        slugs = slide_slugs(deck_id)

        def clear_older(review_id: str) -> None:
            prefix = f"decks/{deck_id}/reviews/"
            names = [k[len(prefix):] for k in storage.list_files(prefix=prefix, bucket=storage.pptx_bucket)]
            older = older_review_files(names, review_id)
            if older:
                storage.delete_object_keys([prefix + name for name in older])

        def write_new(path: str, data: bytes) -> bool:
            return storage.upload_file_if_absent(
                key=f"decks/{deck_id}/{path}", data=data, content_type="application/json; charset=utf-8",
            )

        return create_review(
            body, deck_json, lambda slug: slug in slugs, clear_older=clear_older, write_new=write_new,
        )

    return DeckAccess(
        open=open_,
        read_text=read_text,
        slide_slugs=slide_slugs,
        previews=previews,
        read_preview=read_preview,
        submit_review=submit_review,
        art_direction=art_direction,
        compose=compose,
        read_compose=read_compose,
        blocks=blocks,
        read_block=read_block,
        write_outline=write_outline,
        writable=writable,
    )
