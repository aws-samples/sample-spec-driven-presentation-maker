# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Unified API Lambda — protected by Cognito authorizer with least-privilege IAM.

IAM roles follow least-privilege: Lambda has scoped access to DynamoDB and S3 only.
Cognito JWT claims are used for user identity and authorization.

Unified API Lambda — deck, upload, chat endpoints.

# Security: AWS manages infrastructure security. You manage access control,
# data classification, and IAM policies. See SECURITY.md for details.

Single Lambda with Powertools APIGatewayHttpResolver.
Ported from spec-driven-presentation-maker-web deck-api, upload-api.
"""

import functools
import io
import json
import os
import re
import time
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from urllib.parse import quote, urlencode

import boto3
from aws_lambda_powertools import Logger, Metrics
from aws_lambda_powertools.event_handler import APIGatewayHttpResolver, CORSConfig
from aws_lambda_powertools.utilities.typing import LambdaContext
from boto3.dynamodb.conditions import Key
from botocore.config import Config as BotoConfig
from botocore.exceptions import ClientError
from authz import authorize
from shared.authz import readable_deck_ids
import prompt_presets
from chat_history import (
    cap_messages_size,
    strip_tool_result_content,
    truncate_tool_inputs,
)
from common import get_user_id, now_iso, presigned_url
from html_presign import (
    PURPOSES as HTML_PURPOSES,
    html_presign_client,
    html_slide_slugs,
    attachment_disposition,
    is_html_deck,
    presigned_html_url,
    slide_size,
)
from shared.artifact_keys import build_html_preview_key_map, no_notes_pptx_key, preview_prefix as html_preview_prefix
from shared.review import (
    MAX_BODY_BYTES as REVIEW_MAX_BODY_BYTES,
    build_review_file,
    build_review_message,
    new_review_id,
    older_review_files,
    review_path,
    slide_size_of,
    validate_review_submission,
)
from shared import user_library
from shared.session_owner import belongs_to
from shared.schema import (
    deck_pk, deck_sk, fav_sk,
    DECK_SK_PREFIX, FAV_SK_PREFIX,
    extract_deck_id, extract_fav_id,
    GSI_PUBLIC_DECKS, public_gsi1pk,
    builtin_note_key, user_template_key, user_template_sk,
    validate_outline_content,
)

# Environment variables
TABLE_NAME = os.environ["TABLE_NAME"]
BUCKET_NAME = os.environ["PPTX_BUCKET"]
CORS_ALLOWED_ORIGINS = os.environ.get("CORS_ALLOWED_ORIGINS", "*")
KB_ID = os.environ.get("KB_ID", "")
VECTOR_BUCKET_NAME = os.environ.get("VECTOR_BUCKET_NAME", "")
VECTOR_INDEX_NAME = os.environ.get("VECTOR_INDEX_NAME", "")
RESOURCE_BUCKET = os.environ.get("RESOURCE_BUCKET", "")
CF_DOMAIN = os.environ.get("CF_DOMAIN", "")
CF_KEY_PAIR_ID = os.environ.get("CF_KEY_PAIR_ID", "")
CF_PRIVATE_KEY_PARAM = os.environ.get("CF_PRIVATE_KEY_PARAM", "")

# Module-level cache for styles (references are static, deployed once).
_styles_cache: Optional[List[Dict[str, str]]] = None

# Resolve KB ID from SSM if KB_ID looks like an SSM param path
if KB_ID.startswith("/"):
    try:
        _ssm = boto3.client("ssm")
        KB_ID = _ssm.get_parameter(Name=KB_ID)["Parameter"]["Value"]
    except Exception:
        KB_ID = ""

PRESIGNED_URL_EXPIRY = 900
MAX_FILE_SIZE = 100 * 1024 * 1024

# --- CloudFront preview URL helper ---
_cf_private_key: Optional[str] = None


def _get_cf_private_key() -> str:
    """Load CloudFront signing private key from SSM (cached)."""
    global _cf_private_key
    if _cf_private_key is None:
        ssm = boto3.client("ssm")
        _cf_private_key = ssm.get_parameter(
            Name=CF_PRIVATE_KEY_PARAM, WithDecryption=True,
        )["Parameter"]["Value"]
    return _cf_private_key


@functools.lru_cache(maxsize=2)
def _cf_signing_key(pem: str) -> Any:
    """The CloudFront private key, parsed once per key text (a deck list signs hundreds of URLs)."""
    from cryptography.hazmat.primitives.serialization import load_pem_private_key

    return load_pem_private_key(pem.encode(), password=None)


def _cf_expiry(expires_in: int, now: Optional[float] = None) -> int:
    """The epoch second a URL signed now stops working: the end of the next whole
    ``expires_in`` window, so it is valid for between one and two windows.

    Every URL signed within one window carries the same expiry, hence the same policy and
    signature: the same key gets the same URL, and a browser that reloads the deck list
    finds its thumbnails in its cache. With ``now + expires_in`` each call made a new URL.
    """
    moment = time.time() if now is None else now
    return (int(moment) // expires_in + 2) * expires_in


def preview_url(s3_key: str) -> Optional[str]:
    """Return CloudFront signed URL for a preview S3 key, or presigned S3 URL fallback."""
    return _cf_signed_url(s3_key) or presigned_url(s3_client, BUCKET_NAME, s3_key)


cors_origins = [o.strip() for o in CORS_ALLOWED_ORIGINS.split(",") if o.strip()]
cors_config = CORSConfig(
    allow_origin=cors_origins[0],
    extra_origins=cors_origins[1:] if len(cors_origins) > 1 else None,
    allow_headers=["Content-Type", "Authorization"],
)

logger = Logger()
metrics = Metrics()
dynamodb = boto3.resource("dynamodb")
table = dynamodb.Table(TABLE_NAME)
s3_client = boto3.client("s3", config=BotoConfig(signature_version="s3v4"))
# HTML decks run scripts, so they are served only from the S3 regional
# endpoint (a different origin from the Web UI): the Web UI CloudFront
# distribution serves previews/*, decks/*/* and pptx/* on the app origin.
# HTML keys are signed with this client only — never preview_url() /
# _cf_signed_url().
REGION = os.environ.get("AWS_REGION") or boto3.session.Session().region_name or "us-east-1"
html_s3_client = html_presign_client(REGION)
app = APIGatewayHttpResolver(cors=cors_config)

# --- KB (optional) ---
_kb_sync = None
if KB_ID and VECTOR_BUCKET_NAME and VECTOR_INDEX_NAME:
    _s3vectors_client = boto3.client("s3vectors")
    _bedrock_agent_client = boto3.client("bedrock-agent-runtime")


def _kb_vector_keys(deck_id: str) -> list:
    """The KB vector keys of a deck's current slides (``{deck}/{slide}`` and ``_design``).

    KB sync names a vector after the slide id: the slug for a split-format deck
    (``slides/{slug}.json``), the ``id`` in ``presentation.json`` for a legacy one.
    Both are read, so either format finds its vectors. Slides removed from the deck
    before its last sync are not listed (their vectors are not known here).
    """
    slide_ids: list = []
    prefix = f"decks/{deck_id}/slides/"
    for key in _list_keys(prefix):
        name = key[len(prefix):]
        if name.endswith(".json") and "/" not in name:
            slide_ids.append(name[: -len(".json")])
    try:
        resp = s3_client.get_object(Bucket=BUCKET_NAME, Key=f"decks/{deck_id}/presentation.json")
        for i, slide in enumerate(json.loads(resp["Body"].read()).get("slides", [])):
            slide_ids.append(slide.get("id", f"slide_{i + 1:02d}"))
    except Exception:  # no presentation.json: a split-format deck
        pass
    keys: list = []
    for sid in dict.fromkeys(slide_ids):
        keys.extend((f"{deck_id}/{sid}", f"{deck_id}/{sid}_design"))
    return keys


def _delete_kb_vectors(deck_id: str, user_id: str) -> None:
    """Delete KB vectors for a deck (best-effort, no-op if KB not configured).

    Args:
        deck_id: Deck identifier.
        user_id: User identifier (unused; kept for the call sites).
    """
    if not KB_ID or not VECTOR_BUCKET_NAME:
        return
    try:
        keys = _kb_vector_keys(deck_id)
        for batch_start in range(0, len(keys), 500):
            _s3vectors_client.delete_vectors(
                vectorBucketName=VECTOR_BUCKET_NAME,
                indexName=VECTOR_INDEX_NAME,
                keys=keys[batch_start:batch_start + 500],
            )
    except Exception as e:
        logger.warning(f"KB vector cleanup failed for {deck_id}: {e}")


def _set_kb_visibility(deck_id: str, visibility: str) -> None:
    """Rewrite the ``visibility`` metadata of a deck's KB vectors (best-effort).

    Search filters on the visibility copied at sync time, so a visibility change
    rewrites it: each vector is read back with its data and put again with the new
    value. Keys with no vector are skipped.
    """
    if not KB_ID or not VECTOR_BUCKET_NAME:
        return
    try:
        keys = _kb_vector_keys(deck_id)
        for batch_start in range(0, len(keys), 100):  # GetVectors takes up to 100 keys
            found = _s3vectors_client.get_vectors(
                vectorBucketName=VECTOR_BUCKET_NAME,
                indexName=VECTOR_INDEX_NAME,
                keys=keys[batch_start:batch_start + 100],
                returnData=True,
                returnMetadata=True,
            ).get("vectors", [])
            vectors = [
                {"key": v["key"], "data": v["data"], "metadata": {**v.get("metadata", {}), "visibility": visibility}}
                for v in found
                if (v.get("metadata") or {}).get("visibility") != visibility
            ]
            if vectors:
                _s3vectors_client.put_vectors(
                    vectorBucketName=VECTOR_BUCKET_NAME, indexName=VECTOR_INDEX_NAME, vectors=vectors,
                )
    except Exception as e:
        logger.warning(f"KB visibility update failed for {deck_id}: {e}")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _query_all(**query: Any) -> List[Dict[str, Any]]:
    """Every item of a table query. One ``query`` call stops after reading 1 MB, so a user
    with more decks than that got a list with the rest left out, and nothing said so."""
    items: List[Dict[str, Any]] = []
    while True:
        resp = table.query(**query)
        items.extend(resp.get("Items", []))
        last = resp.get("LastEvaluatedKey")
        if not last:
            return items
        query["ExclusiveStartKey"] = last


def _list_keys(prefix: str) -> List[str]:
    """Every key under ``prefix`` in the bucket (all ListObjectsV2 pages)."""
    paginator = s3_client.get_paginator("list_objects_v2")
    return [obj["Key"] for page in paginator.paginate(Bucket=BUCKET_NAME, Prefix=prefix)
            for obj in page.get("Contents", [])]


def _list_preview_keys(deck_id: str) -> set:
    """All preview keys for a deck: the S3 keys under previews/{deck_id}/."""
    return set(_list_keys(f"previews/{deck_id}/"))


def _html_presigned(key: str, purpose: str = "view", deck_name: str = "") -> Optional[str]:
    """Presigned S3 URL for an HTML artifact (regional S3 origin, never CloudFront).

    Returns None when the key is not an ``html/**.html`` key.
    """
    try:
        return presigned_html_url(html_s3_client, BUCKET_NAME, key, purpose, deck_name)[0]
    except ValueError:
        return None


PPTX_CONTENT_TYPE = "application/vnd.openxmlformats-officedocument.presentationml.presentation"


def _is_pptx_key(key: object) -> bool:
    """A key under ``pptx/`` ending in ``.pptx``, without ``..``."""
    return isinstance(key, str) and key.startswith("pptx/") and key.endswith(".pptx") and ".." not in key


def _pptx_download_url(key: str, deck_name: str = "") -> Optional[str]:
    """Signed URL that downloads a built PPTX as ``<deck title>.pptx``.

    CloudFront (the ``pptx/*`` behaviour, inside the distribution's WAF), with
    ``response-content-disposition`` in the signed URL: the behaviour's cache policy
    forwards that parameter to S3, which answers with it as Content-Disposition.
    Without CloudFront configured, an S3 presign on the API's client (as before).
    None for a key outside ``pptx/**.pptx``.
    """
    if not _is_pptx_key(key):
        return None
    disposition = attachment_disposition(deck_name, ".pptx")
    return _cf_signed_url(key, query={"response-content-disposition": disposition}) or s3_client.generate_presigned_url(
        "get_object",
        Params={"Bucket": BUCKET_NAME, "Key": key, "ResponseContentDisposition": disposition},
        ExpiresIn=PRESIGNED_URL_EXPIRY,
    )


def _list_html_preview_map(deck_id: str) -> Dict[str, str]:
    """slug → latest HTML preview key under html/{deck_id}/preview/."""
    return build_html_preview_key_map(_list_keys(html_preview_prefix(deck_id)))


def _resolve_preview_url(deck_id: str, slug: str, preview_keys: set) -> Optional[str]:
    """Resolve the best preview URL for a slide from cached keys.

    Uses build_slide_key_map to pick the latest epoch key for the given slug.

    Args:
        deck_id: Deck identifier.
        slug: Slide slug (e.g. "intro").
        preview_keys: Set of S3 keys from _list_preview_keys.

    Returns:
        Presigned/signed URL or None.
    """
    from shared.artifact_keys import build_slide_key_map

    key_map = build_slide_key_map(preview_keys)
    key = key_map.get(slug)
    if not key:
        return None
    return preview_url(key)


def _get_deck_extras(deck_items: List[Dict]) -> Dict[str, Dict]:
    """Get thumbnail URLs for deck items (DDB-only, no S3 fallback).

    Returns thumbnailUrl from DDB thumbnailS3Key. Decks without a stored key
    return null so the UI can show a gradient placeholder immediately.

    Args:
        deck_items: List of DDB deck records.

    Returns:
        Dict mapping deckId to {"thumbnailUrl": str|None}.
    """
    extras: Dict[str, Dict] = {}
    for deck in deck_items:
        deck_id = extract_deck_id(deck["SK"])
        key = deck.get("thumbnailS3Key")
        if key and key.endswith(".html"):
            extras[deck_id] = {"thumbnailUrl": _html_presigned(key)}
            continue
        extras[deck_id] = {"thumbnailUrl": preview_url(key) if key else None}
    return extras


def _speaker_notes(record: Dict) -> str:
    """How the stored PPTX holds its speaker notes: ``"markdown"`` when the last build
    wrote them to a separate file (``notesS3Key``, deck.json ``speakerNotes``
    ``"markdown"``), so there is no download with notes; ``"pptx"`` otherwise."""
    return "markdown" if record.get("notesS3Key") else "pptx"


def _deck_summary(item: Dict, extras: Dict[str, Dict], owner: bool = False) -> Dict[str, Any]:
    """Build a consistent deck summary dict from a DDB item.

    Args:
        item: DDB deck record.
        extras: Output of _get_deck_extras.
        owner: The caller owns the deck; adds its ``chatSessionId`` (None when the
            deck has no chat link), so a client can find the deck its session created.

    Returns:
        Deck summary dict with all standard fields.
    """
    deck_id = extract_deck_id(item["SK"])
    ex = extras.get(deck_id, {})
    summary = {
        "deckId": deck_id,
        "name": item.get("name", "Untitled"),
        "slideCount": item.get("slideCount", 0),
        "updatedAt": item.get("updatedAt", ""),
        "thumbnailUrl": ex.get("thumbnailUrl"),
        "visibility": item.get("visibility", "private"),
        # A built PPTX exists (GET /decks/{id}/pptx signs it on demand; the list stays URL-free).
        "hasPptx": bool(item.get("pptxS3Key")),
        "speakerNotes": _speaker_notes(item),
    }
    if owner:
        summary["chatSessionId"] = _chat_session_id(item)
    return summary


# ---------------------------------------------------------------------------
# Style endpoints
# ---------------------------------------------------------------------------


def _display_html(htmls: List[str]) -> List[str]:
    """Display copies of style HTML: the catalog icons the styles reference, drawn in.

    The style files hold icon references only (what agents read); every response the
    Web UI renders goes through here. On any failure the HTML is returned as stored.
    """
    if not RESOURCE_BUCKET or not htmls:
        return htmls
    from sdpm.knowledge.assets.style_icons import inline_style_icons_many

    try:
        return inline_style_icons_many(
            htmls, load=lambda ids: user_library.load_catalog_icons(s3_client, RESOURCE_BUCKET, ids))
    except Exception as e:
        logger.warning(f"Style icons not drawn: {e}")
        return htmls


def _with_display_html(styles: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Listing entries with their ``html`` replaced by the display copy."""
    shown = _display_html([style.get("html", "") for style in styles])
    return [{**style, "html": html} if "html" in style else style for style, html in zip(styles, shown)]


@app.get("/styles")
def list_styles() -> Dict[str, Any]:
    """List available styles with full HTML for client-side rendering.

    Includes builtin styles and user styles with source/hidden metadata, one entry
    per name: a user style replaces the builtin style of the same name. Hidden
    builtins are included (``hidden: true``) for the Styles page to show on request.

    Returns:
        Dict with styles list (name, description, html, hidden, source).
    """
    user_id = get_user_id(app.current_event)

    # Bundled styles (cached: references are static, deployed once)
    global _styles_cache  # noqa: PLW0603
    if _styles_cache is None and RESOURCE_BUCKET:
        _styles_cache = _with_display_html(user_library.list_builtin_styles(s3_client, RESOURCE_BUCKET))

    user_styles: List[Dict[str, Any]] = []
    try:
        user_styles = user_library.list_user_styles(s3_client, BUCKET_NAME, user_id, include_html=True)
    except Exception:
        pass
    user_styles = _with_display_html(user_styles)

    # One entry per name — a user style replaces the bundled one (same rule as Local and MCP)
    from sdpm.knowledge.hidden import mark_hidden

    styles = user_library.merge_styles(user_styles, _styles_cache or [])
    hidden = user_library.get_hidden_builtins(table, user_id, "styles")
    return {"styles": mark_hidden(styles, hidden)}


@app.get("/styles/<name>")
def get_style(name: str) -> Dict[str, Any]:
    """Get full HTML for a single style (user or builtin).

    Returns:
        Dict with name, source, fullHtml (the stored file: Export / Copy) and html
        (the display copy with the referenced catalog icons drawn in).
    """
    if not user_library.is_valid_style_name(name):
        return {"error": "Invalid style name"}, 400

    user_id = get_user_id(app.current_event)

    # Try user style first
    user_key = user_library.user_style_key(user_id, name)
    try:
        body = s3_client.get_object(Bucket=BUCKET_NAME, Key=user_key)["Body"].read().decode("utf-8")
        return {"name": name, "fullHtml": body, "html": _display_html([body])[0], "source": "user"}
    except Exception:
        pass

    # Fall back to builtin
    if RESOURCE_BUCKET:
        builtin_key = user_library.builtin_style_key(name)
        try:
            body = s3_client.get_object(Bucket=RESOURCE_BUCKET, Key=builtin_key)["Body"].read().decode("utf-8")
            return {"name": name, "fullHtml": body, "html": _display_html([body])[0], "source": "builtin"}
        except Exception:
            pass

    return {"error": f"Style not found: {name}"}, 404


def _s3_conflict(error: ClientError, *, missing: bool = False) -> bool:
    """A conditional S3 write lost to another write (412 / 409); with *missing*, also no such object."""
    status = error.response.get("ResponseMetadata", {}).get("HTTPStatusCode")
    code = error.response.get("Error", {}).get("Code")
    return (status in (409, 412) or code in ("ConditionalRequestConflict", "PreconditionFailed")
            or (missing and code == "NoSuchKey"))


def _ddb_conflict(error: ClientError) -> bool:
    return error.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException"


def _move_object(old_key: str, new_key: str, content_type: str) -> Optional[str]:
    """Move an S3 object onto a key nobody holds. None when moved, else why not.

    The new object is created only if the key is free (If-None-Match), and the old one
    is deleted only if it is still the copy that was read (If-Match). When something
    else wrote or removed the old object in between, the copy is taken back, so a
    concurrent save is kept and a concurrent delete stays deleted.

    Returns:
        None, ``"missing"`` (no old object), ``"exists"`` (the new key is taken) or
        ``"changed"`` (the old object changed meanwhile; nothing moved).
    """
    try:
        old = s3_client.get_object(Bucket=BUCKET_NAME, Key=old_key)
    except Exception:
        return "missing"
    try:
        new = s3_client.put_object(Bucket=BUCKET_NAME, Key=new_key, Body=old["Body"].read(),
                                   ContentType=content_type, IfNoneMatch="*")
    except ClientError as error:
        if _s3_conflict(error):
            return "exists"
        raise
    try:
        s3_client.delete_object(Bucket=BUCKET_NAME, Key=old_key, IfMatch=old["ETag"])
    except ClientError as error:
        if not _s3_conflict(error, missing=True):
            raise
        try:
            s3_client.delete_object(Bucket=BUCKET_NAME, Key=new_key, IfMatch=new["ETag"])
        except ClientError as undo_error:
            if not _s3_conflict(undo_error, missing=True):
                raise
        return "changed"
    return None


def _changed_during_rename(kind: str, name: str) -> tuple:
    return {"error": f"{kind} {name} changed while it was being renamed. Reload and try again."}, 409


class _HideRefused(Exception):
    """A hide request that would break a rule of :func:`sdpm.knowledge.hidden.hide_error`."""


def _hideable_items(kind: str, user_id: str) -> List[Dict[str, Any]]:
    """Every item of ``kind`` the user has, by name and source (built-in and own)."""
    if kind == "styles":
        builtins = [{"name": st["name"], "source": "builtin"} for st in _styles_cache or []]
        if not builtins and RESOURCE_BUCKET:
            builtins = [{"name": st["name"], "source": "builtin"}
                        for st in user_library.list_builtin_styles(s3_client, RESOURCE_BUCKET, include_html=False)]
        own = [{"name": st["name"], "source": "user"}
               for st in user_library.list_user_styles(s3_client, BUCKET_NAME, user_id)]
        return user_library.merge_styles(own, builtins)
    builtins = [{"name": b["name"], "source": "builtin"}
                for b in user_library.list_builtin_templates(s3_client, table, RESOURCE_BUCKET)] if RESOURCE_BUCKET else []
    own = [{"name": t.get("name", ""), "source": "user"} for t in user_library.list_user_templates(table, user_id)]
    return [*builtins, *own]


def _set_hidden(kind: str) -> Any:
    """Hide or show one built-in of ``kind`` for the calling user.

    Body: {"name": str, "hidden": bool}. Hiding refuses a name that is not a built-in
    and the last item the user can still see (400); showing accepts any name.
    """
    from sdpm.knowledge.hidden import hide_error, updated_hidden

    body = app.current_event.json_body or {}
    name = body.get("name")
    hidden = body.get("hidden")
    if not isinstance(name, str) or not name or not isinstance(hidden, bool):
        return {"error": "name and hidden are required"}, 400

    user_id = get_user_id(app.current_event)
    items = _hideable_items(kind, user_id) if hidden else []

    def change(names: List[str]) -> List[str]:
        if hidden:
            refused = hide_error(items, names, name)
            if refused:
                raise _HideRefused(refused)
        return updated_hidden(names, name, hidden)

    try:
        names = user_library.update_hidden_builtins(table, user_id, kind, change)
    except _HideRefused as refused:
        return {"error": str(refused)}, 400
    except user_library.HiddenConflict:
        return {"error": "Hidden items changed at the same time. Reload and try again."}, 409
    return {"ok": True, "hidden": names}


@app.post("/styles/hide")
def hide_style() -> Any:
    """Hide or show a built-in style. Body: {"name": str, "hidden": bool}."""
    return _set_hidden("styles")


@app.post("/templates/hide")
def hide_template() -> Any:
    """Hide or show a built-in template. Body: {"name": str, "hidden": bool}."""
    return _set_hidden("templates")


@app.post("/styles/user")
def save_user_style() -> Dict[str, Any]:
    """Save a user style (import or copy).

    Body: {"name": str, "html": str}
    """
    body = app.current_event.json_body
    name = body.get("name", "")
    html = body.get("html", "")

    if not name or not user_library.is_valid_style_name(name):
        return {"error": "Invalid style name"}, 400
    if not html:
        return {"error": "html is required"}, 400

    user_id = get_user_id(app.current_event)
    key = user_library.user_style_key(user_id, name)
    s3_client.put_object(Bucket=BUCKET_NAME, Key=key, Body=html.encode("utf-8"), ContentType="text/html")
    return {"saved": name}


@app.delete("/styles/user/<style_name>")
def delete_user_style(style_name: str) -> Dict[str, Any]:
    """Delete a user style."""
    if not user_library.is_valid_style_name(style_name):
        return {"error": "Invalid style name"}, 400

    user_id = get_user_id(app.current_event)
    key = user_library.user_style_key(user_id, style_name)

    try:
        s3_client.delete_object(Bucket=BUCKET_NAME, Key=key)
    except Exception:
        return {"error": f"Style not found: {style_name}"}, 404

    return {"deleted": style_name}


@app.patch("/styles/user/<style_name>")
def rename_user_style(style_name: str) -> Dict[str, Any]:
    """Rename a user style.

    Body: {"newName": str}
    """
    body = app.current_event.json_body
    new_name = body.get("newName", "")

    if not user_library.is_valid_style_name(style_name):
        return {"error": "Invalid style name"}, 400
    if not new_name or not user_library.is_valid_style_name(new_name):
        return {"error": "Invalid new name"}, 400

    user_id = get_user_id(app.current_event)
    old_key = user_library.user_style_key(user_id, style_name)
    new_key = user_library.user_style_key(user_id, new_name)

    failed = _move_object(old_key, new_key, "text/html")
    if failed == "missing":
        return {"error": f"Style not found: {style_name}"}, 404
    if failed == "exists":
        return {"error": f"Style already exists: {new_name}"}, 409
    if failed == "changed":
        return _changed_during_rename("Style", style_name)

    return {"renamed": {"from": style_name, "to": new_name}}


# ---------------------------------------------------------------------------
# Guide endpoints
# ---------------------------------------------------------------------------
#
# Same four shapes as the style endpoints, minus the pin: guides have no pins and no
# default. A guide is validated at write time, not only at read time — a style that fails
# to parse degrades one deck's look, while a guide that fails to parse is left out of every
# hand-over, so the author has to learn about it here rather than from a listing later.


def _guide_collection(user_id: str) -> Dict[str, Any]:
    """The caller's own guides over the ones bundled in this deployment."""
    from sdpm.entry import bundled_guide_entries
    from sdpm.knowledge.reference import build_collection

    return build_collection([
        ("user", user_library.list_user_guides(s3_client, BUCKET_NAME, user_id)),
        ("builtin", bundled_guide_entries()),
    ])


def _rejected_guide(name: str, text: str) -> Optional[Dict[str, Any]]:
    """The reason a write must be refused, or None.

    One call covers the name, the frontmatter and the size cap, in the order the engine
    defines, so a guide breaking several is reported by its first cause.

    A reserved name is refused here as well as in the collection: stored, it would be
    listed as invalid on every later call, which tells the author nothing at the moment
    they could still choose another name.
    """
    from sdpm.knowledge.reference import RESERVED_GUIDES, guide_meta

    if not isinstance(name, str) or not isinstance(text, str):
        return {"error": "name and text must be strings"}
    if not text:
        return {"error": "text is required"}
    if name in RESERVED_GUIDES:
        return {"error": f"{name} is the deck or slide format, or the checks — "
                         f"a guide of your own cannot take its name. Reserved: "
                         f"{', '.join(RESERVED_GUIDES)}"}
    meta = guide_meta(name, text)
    if "category" in meta:
        return {"error": f"Invalid guide ({meta['category']}): {name}"}
    return None


@app.get("/guides")
def list_guides() -> Dict[str, Any]:
    """The caller's guides merged over the bundled ones, with any invalid entry named.

    ``?role=<tag>`` narrows the list to one role; an unknown role is an error, not an
    empty list.
    """
    from sdpm.knowledge.reference import guides_listing

    role = app.current_event.get_query_string_value("role") or ""
    return guides_listing(_guide_collection(get_user_id(app.current_event)), role)


@app.post("/guides/user")
def save_user_guide() -> Dict[str, Any]:
    """Create or replace one of the caller's guides.

    Body: {"name": str, "text": str}
    """
    body = app.current_event.json_body
    if not isinstance(body, dict):
        return {"error": 'body must be an object: {"name": str, "text": str}'}, 400
    name = body.get("name", "")
    text = body.get("text", "")

    rejected = _rejected_guide(name, text)
    if rejected is not None:
        return rejected, 400

    user_id = get_user_id(app.current_event)
    key = user_library.user_guide_key(user_id, name)
    s3_client.put_object(Bucket=BUCKET_NAME, Key=key, Body=text.encode("utf-8"), ContentType="text/markdown")
    return {"saved": name}


@app.delete("/guides/user/<guide_name>")
def delete_user_guide(guide_name: str) -> Dict[str, Any]:
    """Delete one of the caller's guides."""
    from sdpm.knowledge.reference import is_guide_name

    if not is_guide_name(guide_name):
        return {"error": f"Invalid guide name: {guide_name}"}, 400

    user_id = get_user_id(app.current_event)
    key = user_library.user_guide_key(user_id, guide_name)
    try:
        s3_client.head_object(Bucket=BUCKET_NAME, Key=key)
    except Exception:
        return {"error": f"Guide not found: {guide_name}"}, 404
    s3_client.delete_object(Bucket=BUCKET_NAME, Key=key)
    return {"deleted": guide_name}


@app.patch("/guides/user/<guide_name>")
def rename_user_guide(guide_name: str) -> Dict[str, Any]:
    """Rename one of the caller's guides.

    Body: {"newName": str}
    """
    from sdpm.knowledge.reference import RESERVED_GUIDES, is_guide_name

    new_name = app.current_event.json_body.get("newName", "")
    if not is_guide_name(guide_name):
        return {"error": f"Invalid guide name: {guide_name}"}, 400
    if not is_guide_name(new_name):
        return {"error": f"Invalid new name: {new_name}"}, 400
    # Without this a rename lands a guide on a reserved name: the write reports success, the
    # usable old key is deleted, and what is left is reported `reserved-name` for ever.
    if new_name in RESERVED_GUIDES:
        return {"error": f"{new_name} is the deck or slide format, or the checks — "
                         f"a guide of your own cannot take its name. Reserved: "
                         f"{', '.join(RESERVED_GUIDES)}"}, 400

    user_id = get_user_id(app.current_event)
    old_key = user_library.user_guide_key(user_id, guide_name)
    new_key = user_library.user_guide_key(user_id, new_name)

    failed = _move_object(old_key, new_key, "text/markdown")
    if failed == "missing":
        return {"error": f"Guide not found: {guide_name}"}, 404
    if failed == "exists":
        return {"error": f"Guide already exists: {new_name}"}, 409
    if failed == "changed":
        return _changed_during_rename("Guide", guide_name)
    return {"renamed": {"from": guide_name, "to": new_name}}


# ---------------------------------------------------------------------------
# Prompt preset endpoints
# ---------------------------------------------------------------------------
#
# Instructions a user saves on the Web UI's Prompts page and inserts from the chat's /
# picker. Each is one JSON object under user-prompts/{user_id}/{id}.json; the id is a
# server-made uuid4 hex, so the routes never build a key from a name.


@app.get("/prompts")
def list_prompt_presets() -> Dict[str, Any]:
    """The caller's prompt presets, in key order (the page sorts them)."""
    user_id = get_user_id(app.current_event)
    return {"prompts": prompt_presets.list_user_prompts(s3_client, BUCKET_NAME, user_id)}


@app.post("/prompts")
def create_prompt_preset() -> Dict[str, Any]:
    """Create a prompt preset.

    Body: {"title": str, "description": str, "body": str}
    """
    body = app.current_event.json_body
    if not isinstance(body, dict):
        return {"error": 'body must be an object: {"title": str, "description": str, "body": str}'}, 400
    preset, error = prompt_presets.preset_from_body(body)
    if error is not None:
        return {"error": error}, 400

    user_id = get_user_id(app.current_event)
    if prompt_presets.count_user_prompts(s3_client, BUCKET_NAME, user_id) >= prompt_presets.COUNT_MAX:
        return {"error": f"You can save up to {prompt_presets.COUNT_MAX} prompts"}, 400
    prompt_id = prompt_presets.new_prompt_id()
    key = prompt_presets.user_prompt_key(user_id, prompt_id)
    if not _put_new_object(key, prompt_presets.encode_preset(preset), "application/json"):
        return {"error": "Could not allocate a prompt id"}, 409
    return {"prompt": {"id": prompt_id, **preset}}


@app.put("/prompts/<prompt_id>")
def update_prompt_preset(prompt_id: str) -> Dict[str, Any]:
    """Replace one of the caller's prompt presets; never creates one.

    Body: {"title": str, "description": str, "body": str}
    """
    if not prompt_presets.is_prompt_id(prompt_id):
        return {"error": f"Invalid prompt id: {prompt_id}"}, 400
    body = app.current_event.json_body
    if not isinstance(body, dict):
        return {"error": 'body must be an object: {"title": str, "description": str, "body": str}'}, 400
    preset, error = prompt_presets.preset_from_body(body)
    if error is not None:
        return {"error": error}, 400

    user_id = get_user_id(app.current_event)
    key = prompt_presets.user_prompt_key(user_id, prompt_id)
    try:
        current = s3_client.head_object(Bucket=BUCKET_NAME, Key=key)  # only the ETag is needed
    except Exception:
        return {"error": f"Prompt not found: {prompt_id}"}, 404
    # IfMatch keeps a preset deleted (or rewritten) since the read from coming back.
    try:
        s3_client.put_object(Bucket=BUCKET_NAME, Key=key, Body=prompt_presets.encode_preset(preset),
                             ContentType="application/json", IfMatch=current["ETag"])
    except ClientError as error:
        if error.response.get("Error", {}).get("Code") == "NoSuchKey":
            return {"error": f"Prompt not found: {prompt_id}"}, 404
        if _s3_conflict(error):
            return {"error": f"Prompt {prompt_id} changed while it was being saved. Reload and try again."}, 409
        raise
    return {"prompt": {"id": prompt_id, **preset}}


@app.delete("/prompts/<prompt_id>")
def delete_prompt_preset(prompt_id: str) -> Dict[str, Any]:
    """Delete one of the caller's prompt presets."""
    if not prompt_presets.is_prompt_id(prompt_id):
        return {"error": f"Invalid prompt id: {prompt_id}"}, 400

    user_id = get_user_id(app.current_event)
    key = prompt_presets.user_prompt_key(user_id, prompt_id)
    try:
        s3_client.head_object(Bucket=BUCKET_NAME, Key=key)
    except Exception:
        return {"error": f"Prompt not found: {prompt_id}"}, 404
    s3_client.delete_object(Bucket=BUCKET_NAME, Key=key)
    return {"deleted": prompt_id}


# ---------------------------------------------------------------------------
# Template endpoints
# ---------------------------------------------------------------------------


@app.get("/templates")
def list_templates() -> Dict[str, Any]:
    """List all templates (builtin + user) with metadata.

    Builtin: S3 is source of truth for existence. DDB is metadata cache.
    User: DDB is source of truth.
    """
    import tempfile
    from pathlib import Path

    user_id = get_user_id(app.current_event)
    templates: List[Dict[str, Any]] = []

    # --- Builtin: S3 source of truth, DDB analysis cache ---
    builtins = user_library.list_builtin_templates(s3_client, table, RESOURCE_BUCKET) if RESOURCE_BUCKET else []

    # Per-user notes overlay builtin metadata without modifying shared cache rows.
    builtin_notes = user_library.list_builtin_template_notes(table, user_id) if builtins else {}

    # Build builtin list with lazy analysis
    to_analyze: List[Dict[str, Any]] = []
    for builtin in builtins:
        name = builtin["name"]
        if builtin["fresh"]:
            cached = builtin["cache"]
            analysis = user_library.parse_analysis(cached.get("analysisJson", ""))
            templates.append({
                "name": name,
                "source": "builtin",
                "description": builtin_notes.get(name, cached.get("description", "")),
                "theme_colors": analysis.get("theme_colors", {}),
                "fonts": cached.get("fonts", {}),
                "layout_count": len(analysis.get("layouts", [])),
            })
        else:
            to_analyze.append(builtin)
            templates.append({
                "name": name,
                "source": "builtin",
                "description": builtin_notes.get(name, ""),
                "theme_colors": {},
                "fonts": {},
                "layout_count": 0,
            })

    # Lazy analyze uncached builtins (async would be better but keep simple)
    if to_analyze:
        from sdpm.engine.analyzer import analyze_template as _analyze

        # TemporaryDirectory (not mkdtemp): warm Lambda containers keep /tmp between invocations
        with tempfile.TemporaryDirectory() as tmp:
            for builtin in to_analyze:
                name = builtin["name"]
                tpl_path = Path(tmp) / f"{name}.pptx"
                s3_client.download_file(RESOURCE_BUCKET, builtin["s3Key"], str(tpl_path))
                analysis = _analyze(tpl_path)
                table.put_item(Item=user_library.builtin_template_cache_item(
                    name, builtin["s3Key"], builtin["s3ETag"], analysis,
                ))
                # Update the placeholder in templates list
                for t in templates:
                    if t["name"] == name and t["source"] == "builtin":
                        t["theme_colors"] = analysis.get("theme_colors", {})
                        t["fonts"] = analysis.get("fonts", {})
                        t["layout_count"] = len(analysis.get("layouts", []))
                        break

    # --- User templates: DDB source of truth ---
    for t in user_library.list_user_templates(table, user_id):
        analysis = user_library.parse_analysis(t.get("analysisJson", ""))
        templates.append({
            "name": t.get("name", ""),
            "source": "user",
            "description": t.get("description", ""),
            "theme_colors": analysis.get("theme_colors", {}),
            "fonts": t.get("fonts", {}),
            "layout_count": len(analysis.get("layouts", [])),
        })

    from sdpm.knowledge.hidden import mark_hidden

    hidden = user_library.get_hidden_builtins(table, user_id, "templates")
    return {"templates": mark_hidden(templates, hidden)}


@app.get("/templates/<name>")
def download_template(name: str) -> Any:
    """Download a template .pptx file. Searches user templates first, then builtin."""
    user_id = get_user_id(app.current_event)

    disposition = f'attachment; filename="{name}.pptx"'

    # Try user template
    user_key = user_library.user_template_s3_key(user_id, name)
    try:
        s3_client.head_object(Bucket=BUCKET_NAME, Key=user_key)
        url = s3_client.generate_presigned_url(
            "get_object",
            Params={
                "Bucket": BUCKET_NAME,
                "Key": user_key,
                "ResponseContentDisposition": disposition,
            },
            ExpiresIn=300,
        )
        return {"downloadUrl": url}
    except Exception:
        pass

    # Try builtin (S3 source of truth)
    builtin_key = user_library.builtin_template_s3_key(name)
    try:
        s3_client.head_object(Bucket=RESOURCE_BUCKET, Key=builtin_key)
        url = s3_client.generate_presigned_url(
            "get_object",
            Params={
                "Bucket": RESOURCE_BUCKET,
                "Key": builtin_key,
                "ResponseContentDisposition": disposition,
            },
            ExpiresIn=300,
        )
        return {"downloadUrl": url}
    except Exception:
        return {"error": "Template not found"}, 404


@app.patch("/templates/builtin/<name>")
def patch_builtin_template_note(name: str) -> Dict[str, Any]:
    """Create, update, or clear the current user's note for a builtin template.

    Body: {"description": str}. Blank descriptions clear the user overlay.
    """
    user_id = get_user_id(app.current_event)
    body = app.current_event.json_body or {}
    description_raw = body.get("description")
    if not isinstance(description_raw, str):
        return {"error": "Description must be a string"}, 400
    if not name or not re.fullmatch(r"[a-zA-Z0-9_\-\s.()]+", name):
        return {"error": "Invalid template name"}, 400

    # Notes can only target builtin templates that currently exist in S3.
    try:
        s3_client.head_object(Bucket=RESOURCE_BUCKET, Key=user_library.builtin_template_s3_key(name))
    except Exception:
        return {"error": "Template not found"}, 404

    key = builtin_note_key(user_id, name)
    description = description_raw.strip()
    if not description:
        table.delete_item(Key=key)
    else:
        table.put_item(Item={
            **key,
            "name": name,
            "description": description,
            "updatedAt": now_iso(),
        })
    return {"updated": name, "description": description}


@app.post("/templates/user/upload-url")
def presign_template_upload() -> Dict[str, Any]:
    """Generate a presigned PUT URL for template upload to S3."""
    user_id = get_user_id(app.current_event)
    body = app.current_event.json_body

    name: str = body.get("name", "").strip()
    if not name or not re.fullmatch(r"[a-zA-Z0-9_\-\s.()]+", name):
        return {"error": "Invalid template name"}, 400

    # Duplicate check
    existing = table.get_item(Key=user_template_key(user_id, name))
    if existing.get("Item"):
        return {"error": f'Template "{name}" already exists'}, 409

    s3_key = user_library.user_template_s3_key(user_id, name)
    url = s3_client.generate_presigned_url(
        "put_object",
        Params={
            "Bucket": BUCKET_NAME,
            "Key": s3_key,
            "ContentType": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
        },
        ExpiresIn=PRESIGNED_URL_EXPIRY,
    )
    return {"presignedUrl": url, "s3Key": s3_key}


@app.post("/templates/user")
def upload_user_template() -> Dict[str, Any]:
    """Register a user template after S3 upload. Analyzes and stores metadata.

    Expects JSON body: {name, description}.
    The .pptx must already be uploaded to S3 via presigned URL.
    """
    import tempfile
    from pathlib import Path

    user_id = get_user_id(app.current_event)
    body = app.current_event.json_body

    name: str = body.get("name", "").strip()
    description: str = body.get("description", "")

    if not name or not re.fullmatch(r"[a-zA-Z0-9_\-\s.()]+", name):
        return {"error": "Invalid template name"}, 400

    s3_key = user_library.user_template_s3_key(user_id, name)

    # Verify file exists in S3
    try:
        s3_client.head_object(Bucket=BUCKET_NAME, Key=s3_key)
    except Exception:
        return {"error": "File not found in S3. Upload via presigned URL first."}, 400

    from sdpm.engine.analyzer import analyze_template as _analyze

    # Download and analyze. TemporaryDirectory (not mkdtemp): warm Lambda
    # containers keep /tmp between invocations.
    with tempfile.TemporaryDirectory() as tmp:
        tpl_path = Path(tmp) / f"{name}.pptx"
        s3_client.download_file(BUCKET_NAME, s3_key, str(tpl_path))
        analysis = _analyze(tpl_path)
    metadata = {
        "description": description,
        "fonts": analysis.get("fonts", {}),
        "analysisJson": json.dumps(analysis, ensure_ascii=False),
    }

    # Store in DDB
    table.put_item(Item={
        **user_template_key(user_id, name),
        "name": name,
        "s3Key": s3_key,
        **metadata,
    })

    return {"uploaded": name}


@app.delete("/templates/user/<name>")
def delete_user_template(name: str) -> Dict[str, Any]:
    """Delete a user template."""
    user_id = get_user_id(app.current_event)

    # Check exists
    resp = table.get_item(Key=user_template_key(user_id, name))
    if not resp.get("Item"):
        return {"error": "Template not found"}, 404

    # The record goes first: a build that still finds it also finds the file.
    try:
        table.delete_item(Key=user_template_key(user_id, name), ConditionExpression="attribute_exists(PK)")
    except ClientError as error:
        if _ddb_conflict(error):
            return {"error": "Template not found"}, 404
        raise
    s3_client.delete_object(Bucket=BUCKET_NAME, Key=user_library.user_template_s3_key(user_id, name))

    return {"deleted": name}


@app.patch("/templates/user/<name>")
def patch_user_template(name: str) -> Dict[str, Any]:
    """Rename or update description of a user template.

    Body: {"newName": str} or {"description": str}
    """
    user_id = get_user_id(app.current_event)
    body = app.current_event.json_body

    resp = table.get_item(Key=user_template_key(user_id, name))
    item = resp.get("Item")
    if not item:
        return {"error": "Template not found"}, 404

    # Rename
    new_name = body.get("newName", "").strip()
    if new_name:
        if not re.fullmatch(r"[a-zA-Z0-9_-]+", new_name):
            return {"error": "Letters, numbers, hyphens, underscores only"}, 400
        # Check duplicate
        dup = table.get_item(Key=user_template_key(user_id, new_name))
        if dup.get("Item"):
            return {"error": "Name already exists"}, 409
        old_key = user_library.user_template_s3_key(user_id, name)
        new_key = user_library.user_template_s3_key(user_id, new_name)
        new_ref = user_template_key(user_id, new_name)
        # 1. Take the new name: only one request can create its record.
        try:
            table.put_item(Item={**item, "SK": user_template_sk(new_name), "name": new_name, "s3Key": new_key},
                           ConditionExpression="attribute_not_exists(PK)")
        except ClientError as error:
            if _ddb_conflict(error):
                return {"error": "Name already exists"}, 409
            raise
        # 2. Copy the file, then remove the old record only if it is still there.
        copied = False
        try:
            s3_client.copy_object(
                Bucket=BUCKET_NAME,
                CopySource={"Bucket": BUCKET_NAME, "Key": old_key},
                Key=new_key,
            )
            copied = True
            old = table.delete_item(Key=user_template_key(user_id, name),
                                    ConditionExpression="attribute_exists(PK)", ReturnValues="ALL_OLD")
        except ClientError as error:
            # Renamed or deleted by another request meanwhile: give the new name back.
            table.delete_item(Key=new_ref)
            if copied:
                s3_client.delete_object(Bucket=BUCKET_NAME, Key=new_key)
            if _s3_conflict(error, missing=True) or _ddb_conflict(error):
                return _changed_during_rename("Template", name)
            raise
        # 3. A description saved on the old record after step 1 moves with it.
        latest = old.get("Attributes", {}).get("description")
        if latest != item.get("description"):
            try:
                table.update_item(Key=new_ref, UpdateExpression="SET description = :d",
                                  ExpressionAttributeValues={":d": latest},
                                  ConditionExpression="attribute_exists(PK)")
            except ClientError as error:
                if not _ddb_conflict(error):
                    raise
        # 4. The old file goes last: a build that still finds the old record finds its file.
        s3_client.delete_object(Bucket=BUCKET_NAME, Key=old_key)
        return {"renamed": {"from": name, "to": new_name}}

    # Update description
    description = body.get("description")
    if description is not None:
        # Conditioned: after a concurrent rename or delete, an update would recreate the old name.
        try:
            table.update_item(
                Key=user_template_key(user_id, name),
                UpdateExpression="SET description = :d",
                ExpressionAttributeValues={":d": description},
                ConditionExpression="attribute_exists(PK)",
            )
        except ClientError as error:
            if _ddb_conflict(error):
                return {"error": "Template not found"}, 404
            raise
        return {"updated": name, "description": description}

    return {"error": "No action specified"}, 400


# ---------------------------------------------------------------------------
# Deck endpoints
# ---------------------------------------------------------------------------


@app.get("/decks")
def list_decks() -> Dict[str, Any]:
    """List all decks for the authenticated user."""
    user_id = get_user_id(app.current_event)

    items = _query_all(
        KeyConditionExpression=Key("PK").eq(deck_pk(user_id)) & Key("SK").begins_with(DECK_SK_PREFIX),
        FilterExpression="attribute_not_exists(deletedAt)",
    )
    extras = _get_deck_extras(items)

    favorites = _query_all(
        KeyConditionExpression=Key("PK").eq(deck_pk(user_id)) & Key("SK").begins_with(FAV_SK_PREFIX),
        ProjectionExpression="SK",
    )
    favorite_ids = [extract_fav_id(item["SK"]) for item in favorites]

    decks = [_deck_summary(item, extras, owner=True) for item in items]
    decks.sort(key=lambda d: d["updatedAt"], reverse=True)
    return {"decks": decks, "favoriteIds": favorite_ids}


@app.get("/decks/favorites")
def list_favorites() -> Dict[str, Any]:
    """List user's favorite decks."""
    user_id = get_user_id(app.current_event)
    favorites = _query_all(
        KeyConditionExpression=Key("PK").eq(deck_pk(user_id)) & Key("SK").begins_with(FAV_SK_PREFIX),
    )
    # Resolve each favorite
    decks = []
    for fav in favorites:
        deck_id = extract_fav_id(fav["SK"])
        resp = table.get_item(Key={"PK": deck_pk(user_id), "SK": deck_sk(deck_id)})
        item = resp.get("Item")
        if item and "deletedAt" not in item:
            decks.append(item)

    extras = _get_deck_extras(decks)
    result = [_deck_summary(item, extras) for item in decks]
    result.sort(key=lambda d: d["updatedAt"], reverse=True)
    return {"decks": result}


@app.get("/decks/public")
def list_public() -> Dict[str, Any]:
    """List public decks via PublicDecks GSI."""
    get_user_id(app.current_event)

    items = _query_all(
        IndexName=GSI_PUBLIC_DECKS,
        KeyConditionExpression=Key("GSI1PK").eq(public_gsi1pk()),
        ScanIndexForward=False,
        FilterExpression="attribute_not_exists(deletedAt)",
    )
    extras = _get_deck_extras(items)
    decks = [_deck_summary(item, extras) for item in items]
    return {"decks": decks}


def _read_deck_json(deck_id: str) -> Dict[str, Any]:
    """deck.json as a dict ({} when missing, unreadable or not an object)."""
    try:
        dj_resp = s3_client.get_object(Bucket=BUCKET_NAME, Key=f"decks/{deck_id}/deck.json")
        data = json.loads(dj_resp["Body"].read())
    except Exception:
        return {}
    return data if isinstance(data, dict) else {}


def _read_outline_slugs(deck_id: str) -> List[str]:
    """Slugs from specs/outline.md in order ([] when missing), as the build reads them."""
    from sdpm.engine.schema import parse_outline_text

    try:
        outline_resp = s3_client.get_object(Bucket=BUCKET_NAME, Key=f"decks/{deck_id}/specs/outline.md")
        return parse_outline_text(outline_resp["Body"].read().decode("utf-8"))
    except Exception:
        return []


def _read_specs(deck_id: str) -> Dict[str, Any]:
    """Read spec files from S3 (brief.md, outline.md, art-direction.html/.md)."""
    specs: Dict[str, Any] = {}

    # brief and outline — always .md
    for spec_name in ("brief", "outline"):
        spec_key = f"decks/{deck_id}/specs/{spec_name}.md"
        try:
            spec_resp = s3_client.get_object(Bucket=BUCKET_NAME, Key=spec_key)
            content = spec_resp["Body"].read().decode("utf-8")
            specs[spec_name] = content if content.strip() else None
        except Exception:
            specs[spec_name] = None

    # art-direction — try .html first, fall back to .md
    art_direction_content = None
    for ext in (".html", ".md"):
        art_key = f"decks/{deck_id}/specs/art-direction{ext}"
        try:
            art_resp = s3_client.get_object(Bucket=BUCKET_NAME, Key=art_key)
            content = art_resp["Body"].read().decode("utf-8")
            if content.strip():
                # the Web UI shows the deck's style copy: draw its referenced icons
                art_direction_content = _display_html([content])[0] if ext == ".html" else content
                break
        except Exception:
            pass
    specs["artDirection"] = art_direction_content
    return specs


_SCRIPT_WARNING_KINDS = frozenset({"navigation", "popup", "external-url", "webrtc"})
_SCRIPT_WARNINGS_MAX = 200


def _script_warnings(raw: Any) -> List[Dict[str, Any]]:
    """The record's htmlScriptExternal as ``[{slug, kinds}]``: at most 200 entries with a
    slide slug and known kinds; anything else is dropped."""
    from sdpm.engine.schema import SLUG_RE

    out: List[Dict[str, Any]] = []
    for entry in raw if isinstance(raw, list) else []:
        if len(out) >= _SCRIPT_WARNINGS_MAX:
            break
        if not isinstance(entry, dict):
            continue
        slug, kinds = entry.get("slug"), entry.get("kinds")
        if not isinstance(slug, str) or not SLUG_RE.fullmatch(slug):
            continue
        if not isinstance(kinds, list) or not all(isinstance(k, str) and k in _SCRIPT_WARNING_KINDS for k in kinds):
            continue
        out.append({"slug": slug, "kinds": list(kinds)})
    return out


def _chat_session_id(deck: Dict[str, Any]) -> Optional[str]:
    """The Web UI chat session a deck belongs to, or None.

    ``chatSessionId`` is the link the browser PATCHes once the deck appears. When
    that never arrived (tab closed, failed request, no browser), the MCP server's
    record of the creating session stands in: the agent sends the chat's runtime
    session id as ``Mcp-Session-Id`` unchanged when it already belongs to the user
    (``owned_mcp_session_id`` in agent/mcp_clients.py), and ``init_deck_workspace``
    is an orchestrator tool, so it never carries a composer group suffix. Ids that
    are not the owner's own (another client's MCP session) are not chat sessions.
    """
    linked = deck.get("chatSessionId")
    if linked:
        return linked
    created_in = deck.get("createdInMcpSession")
    if created_in and belongs_to(created_in, deck.get("createdBy", "")):
        return created_in
    return None


def _owner_chat_session_id(decision: Any) -> Optional[str]:
    """The deck's chat session id for its owner; None for anyone else."""
    return _chat_session_id(decision.deck) if decision.role == "owner" else None


def _get_html_deck(deck_id: str, decision: Any, deck_json: Dict[str, Any]) -> Dict[str, Any]:
    """get_deck response for an HTML deck (outputFormat "html").

    Slides are the outline slugs whose slides/{slug}.html exists; previews are
    the static per-slide HTML thumbnails. Every HTML URL is an S3 presign.
    scriptWarnings lists the slides whose script can reach outside the deck.
    """
    deck = decision.deck
    slide_keys = _list_keys(f"decks/{deck_id}/slides/")
    slugs = html_slide_slugs(_read_outline_slugs(deck_id), slide_keys, deck_id)

    preview_map = _list_html_preview_map(deck_id)
    slides = []
    for slug in slugs:
        key = preview_map.get(slug)
        slides.append({"slug": slug, "previewUrl": _html_presigned(key) if key else None})

    html_key = deck.get("htmlS3Key")
    return {
        "deckId": deck_id,
        "name": deck.get("name", "Untitled"),
        "slideCount": len(slides),
        "slides": slides,
        "specs": _read_specs(deck_id),
        "template": deck_json.get("template") or None,
        "defsUrl": None,
        "pptxUrl": None,
        "outputFormat": "html",
        "htmlUrl": _html_presigned(html_key) if html_key else None,
        "scriptWarnings": _script_warnings(deck.get("htmlScriptExternal")),
        "slideSize": slide_size(deck_json),
        "updatedAt": deck.get("updatedAt", ""),
        "chatSessionId": _owner_chat_session_id(decision),
        "isOwner": decision.role == "owner",
        "role": decision.role,
        "visibility": deck.get("visibility", "private"),
    }


@app.get("/decks/<deck_id>/html")
def get_deck_html(deck_id: str) -> Any:
    """Presigned S3 URL of the built HTML deck.

    Query params:
        purpose: "present" (inline, 4 h) or "download" (attachment, 15 min).

    Same read permission as get_deck (owner, or viewer of a public deck). The URL is on the S3 regional endpoint, never CloudFront.

    Returns:
        Dict with url and expiresIn (seconds).
    """
    user_id = get_user_id(app.current_event)

    decision = authorize(user_id, deck_id, "read", table)
    if not decision.allowed:
        return {"error": decision.reason}, 403

    purpose = app.current_event.get_query_string_value("purpose") or ""
    if purpose not in HTML_PURPOSES:
        return {"error": "purpose must be 'present' or 'download'"}, 400

    deck = decision.deck
    html_key = deck.get("htmlS3Key")
    if not html_key:
        return {"error": "HTML not built yet"}, 404

    try:
        url, expires = presigned_html_url(
            html_s3_client, BUCKET_NAME, html_key, purpose, deck.get("name", ""),
        )
    except ValueError:
        logger.warning(f"Deck {deck_id} has a non-HTML htmlS3Key")
        return {"error": "HTML not built yet"}, 404
    return {"url": url, "expiresIn": expires}



@app.get("/decks/<deck_id>/pptx")
def get_deck_pptx(deck_id: str) -> Any:
    """Signed URL that downloads the built PPTX as ``<deck title>.pptx`` (15 min).

    Same read permission as get_deck (owner, or viewer of a public deck); 404 when no
    PPTX is built or the deck is an HTML deck (get_deck gives those no pptxUrl either).

    Query parameters:
        notes: ``without`` signs a copy without speaker notes, made from the stored
            PPTX on the first such request and kept beside it
            (``pptx/<deck>/<build>.nonotes.pptx``; a rebuild has a new build id, so the
            copy always matches the stored PPTX). Any other value, or none, signs the
            stored PPTX.

    Returns:
        Dict with url and expiresIn (seconds).
    """
    user_id = get_user_id(app.current_event)

    decision = authorize(user_id, deck_id, "read", table)
    if not decision.allowed:
        return {"error": decision.reason}, 403

    deck = decision.deck
    pptx_key = deck.get("pptxS3Key")
    if not _is_pptx_key(pptx_key) or is_html_deck(_read_deck_json(deck_id)):
        return {"error": "PPTX not built yet"}, 404
    if app.current_event.get_query_string_value("notes") == "without":
        try:
            pptx_key = _no_notes_copy(pptx_key)
        except ClientError as error:
            # A rebuild recorded a new build and deleted this one after the record was read.
            if error.response.get("Error", {}).get("Code") not in ("NoSuchKey", "404"):
                raise
            fresh = authorize(user_id, deck_id, "read", table)
            newer = fresh.deck.get("pptxS3Key") if fresh.allowed else None
            if not _is_pptx_key(newer) or newer == pptx_key:
                raise
            deck, pptx_key = fresh.deck, _no_notes_copy(newer)
    url = _pptx_download_url(pptx_key, deck.get("name", ""))
    return {"url": url, "expiresIn": PRESIGNED_URL_EXPIRY}


def _no_notes_copy(pptx_key: str) -> str:
    """Key of the copy of ``pptx_key`` without speaker notes, made on first use.

    The copy is ``sdpm.engine.notes.strip_speaker_notes`` of the stored PPTX (no
    rebuild); a read error or a broken PPTX propagates (500).
    """
    from sdpm.engine.notes import strip_speaker_notes

    key = no_notes_pptx_key(pptx_key)
    if key is None:
        raise ValueError(f"not a stored PPTX key: {pptx_key!r}")
    try:
        s3_client.head_object(Bucket=BUCKET_NAME, Key=key)
        exists = True
    except Exception:
        exists = False
    if exists:
        return key
    body = s3_client.get_object(Bucket=BUCKET_NAME, Key=pptx_key)["Body"].read()
    out = io.BytesIO()
    removed = strip_speaker_notes(io.BytesIO(body), out)
    s3_client.put_object(Bucket=BUCKET_NAME, Key=key, Body=out.getvalue(), ContentType=PPTX_CONTENT_TYPE)
    logger.info(f"Made {key} ({removed} notes slides removed)")
    return key


@app.get("/decks/<deck_id>")
def get_deck(deck_id: str) -> Dict[str, Any]:
    """Get deck details with presigned URLs. Reads slides from S3 (deck.json + slides/*.json)."""
    user_id = get_user_id(app.current_event)

    decision = authorize(user_id, deck_id, "read", table)
    if not decision.allowed:
        return {"error": decision.reason}, 403

    deck = decision.deck
    deck_json = _read_deck_json(deck_id)
    if is_html_deck(deck_json):
        return _get_html_deck(deck_id, decision, deck_json)

    pptx_key = deck.get("pptxS3Key")

    # Read slides from S3 (deck.json + slides/*.json format)
    slides = []

    # Live-preview payloads: slug → latest compose/{slug}_{epoch}.json (defs included)
    from shared.artifact_keys import COMPOSE_DEFS, compose_prefix, latest_compose_keys

    compose_keys: List[str] = []
    try:
        compose_keys = _list_keys(compose_prefix(deck_id))
    except Exception:
        pass
    latest_compose = latest_compose_keys(compose_keys, compose_prefix(deck_id))

    defs_key = latest_compose.get(COMPOSE_DEFS)
    has_defs = defs_key is not None

    # HTML block documents beside the payloads: html/{deck}/block/{slug}_{epoch}_{n}.html,
    # presigned on the bucket's own origin like an HTML deck (they run scripts).
    from shared.artifact_keys import block_keys_of, block_prefix, compose_slug_epoch

    block_keys: List[str] = []
    if latest_compose:
        try:
            block_keys = _list_keys(block_prefix(deck_id))
        except Exception as e:  # the slides keep their posters
            logger.warning(f"HTML blocks of deck {deck_id} not listed: {e}")

    # outline.md for slug order, then slides/*.json
    slugs = _read_outline_slugs(deck_id)

    # If no outline slugs, list slides/ directory
    if not slugs:
        prefix = f"decks/{deck_id}/slides/"
        for key in _list_keys(prefix):
            name = key.rsplit("/", 1)[-1]
            if name.endswith(".json"):
                slugs.append(name[:-5])

    # Legacy fallback: presentation.json (pre-slug era, numbered slides)
    legacy_slides: Optional[list] = None
    if not slugs:
        try:
            pres_resp = s3_client.get_object(Bucket=BUCKET_NAME, Key=f"decks/{deck_id}/presentation.json")
            presentation = json.loads(pres_resp["Body"].read())
            legacy_slides = presentation.get("slides", [])
            slugs = [f"slide_{i + 1:02d}" for i in range(len(legacy_slides))]
        except Exception:
            pass

    preview_keys = _list_preview_keys(deck_id)
    # Speaker notes stay with the owner: they are often the presenter's private script, and a
    # deck that is not built yet, or edited since the last build, has them in no download.
    share_notes = decision.role == "owner"
    for i, slug in enumerate(slugs):
        slide_json: Any = None
        if legacy_slides is None:
            # A slug whose slides/{slug}.json is missing or unreadable is not listed.
            try:
                slide_resp = s3_client.get_object(Bucket=BUCKET_NAME, Key=f"decks/{deck_id}/slides/{slug}.json")
                slide_json = json.loads(slide_resp["Body"].read())
            except Exception:
                continue
        else:
            slide_json = legacy_slides[i]
        slide_preview = _resolve_preview_url(deck_id, slug, preview_keys)
        slide_entry: Dict[str, Any] = {"slug": slug, "previewUrl": slide_preview}
        notes = slide_json.get("notes") if isinstance(slide_json, dict) else None
        if share_notes and isinstance(notes, str) and notes.strip():
            slide_entry["notes"] = notes
        compose_key = latest_compose.get(slug) or latest_compose.get(f"slide_{i + 1}")
        if compose_key:
            slide_entry["composeUrl"] = preview_url(compose_key)
            se = compose_slug_epoch(compose_key, compose_prefix(deck_id))
            blocks = block_keys_of(block_keys, block_prefix(deck_id), *se) if se and block_keys else []
            if blocks:
                slide_entry["blockUrls"] = [_html_presigned(k) for k in blocks]
        slides.append(slide_entry)

    specs = _read_specs(deck_id)

    # Confirmed template name from deck.json (written by the agent at Art Direction)
    template = deck_json.get("template") or None

    return {
        "deckId": deck_id,
        "name": deck.get("name", "Untitled"),
        "slideCount": len(slides),
        "slides": slides,
        "specs": specs,
        "template": template,
        "defsUrl": preview_url(defs_key) if has_defs else None,
        "pptxUrl": _pptx_download_url(pptx_key, deck.get("name", "")) if pptx_key else None,
        "speakerNotes": _speaker_notes(deck),
        "slideSize": slide_size(deck_json),
        "updatedAt": deck.get("updatedAt", ""),
        "chatSessionId": _owner_chat_session_id(decision),
        "isOwner": decision.role == "owner",
        "role": decision.role,
        "visibility": deck.get("visibility", "private"),
    }


PATCH_ALLOWED_FIELDS = {"chatSessionId", "visibility"}


@app.patch("/decks/<deck_id>")
def patch_deck(deck_id: str) -> Dict[str, Any]:
    """Update allowed fields on a deck.

    Only fields in PATCH_ALLOWED_FIELDS can be updated.
    Visibility changes require 'change_visibility' permission (owner only).
    Setting visibility to 'public' adds GSI keys; 'private' removes them.

    Args:
        deck_id: Deck identifier.

    Returns:
        Dict confirming the update.
    """
    user_id = get_user_id(app.current_event)
    body = app.current_event.json_body or {}

    # Visibility changes require elevated permission
    action = "change_visibility" if "visibility" in body else "update"
    decision = authorize(user_id, deck_id, action, table)
    if not decision.allowed:
        return {"error": decision.reason}, 403

    updates = {k: v for k, v in body.items() if k in PATCH_ALLOWED_FIELDS}
    if not updates:
        return {"error": "No valid fields to update"}, 400

    # Validate visibility value
    if "visibility" in updates and updates["visibility"] not in ("public", "private"):
        return {"error": "visibility must be 'public' or 'private'"}, 400

    updates["updatedAt"] = now_iso()

    # Build SET and REMOVE expressions
    expr_names: Dict[str, str] = {}
    expr_values: Dict[str, Any] = {}
    set_parts: list[str] = []
    remove_parts: list[str] = []

    for i, (k, v) in enumerate(updates.items()):
        attr = f"#f{i}"
        val = f":v{i}"
        expr_names[attr] = k
        expr_values[val] = v
        set_parts.append(f"{attr} = {val}")

    # Handle GSI keys for visibility changes
    if updates.get("visibility") == "public":
        expr_names["#gsi1pk"] = "GSI1PK"
        expr_names["#gsi1sk"] = "GSI1SK"
        expr_values[":gsi1pk"] = public_gsi1pk()
        expr_values[":gsi1sk"] = updates["updatedAt"]
        set_parts.append("#gsi1pk = :gsi1pk")
        set_parts.append("#gsi1sk = :gsi1sk")
    elif updates.get("visibility") == "private":
        expr_names["#gsi1pk"] = "GSI1PK"
        expr_names["#gsi1sk"] = "GSI1SK"
        remove_parts.append("#gsi1pk")
        remove_parts.append("#gsi1sk")

    expression = "SET " + ", ".join(set_parts)
    if remove_parts:
        expression += " REMOVE " + ", ".join(remove_parts)

    table.update_item(
        Key={"PK": deck_pk(user_id), "SK": deck_sk(deck_id)},
        UpdateExpression=expression,
        ExpressionAttributeNames=expr_names,
        ExpressionAttributeValues=expr_values,
    )
    if "visibility" in updates:
        _set_kb_visibility(deck_id, updates["visibility"])  # best effort; search checks the record too
    return {"deckId": deck_id, "updated": list(body.keys())}


@app.put("/decks/<deck_id>/specs/outline")
def put_outline(deck_id: str) -> Dict[str, Any]:
    """Write `specs/outline.md` from the Web UI storyboard editor.

    Unconditional overwrite by design: the editor tells the agent what changed in the same
    turn (a user message carrying the diff), so the agent — not the API — reconciles its own
    context. Only the owner may write (same permission as editing slides).

    Args:
        deck_id: Deck identifier.

    Returns:
        Dict with the number of bytes written.
    """
    user_id = get_user_id(app.current_event)
    decision = authorize(user_id, deck_id, "edit_slide", table)
    if not decision.allowed:
        return {"error": decision.reason}, 403

    body = app.current_event.json_body or {}
    content = body.get("content")
    error = validate_outline_content(content)
    if error:
        return {"error": error}, 400

    data = content.encode("utf-8")
    s3_client.put_object(
        Bucket=BUCKET_NAME,
        Key=f"decks/{deck_id}/specs/outline.md",
        Body=data,
        ContentType="text/markdown; charset=utf-8",
    )
    if decision.deck:
        table.update_item(
            Key={"PK": decision.deck["PK"], "SK": decision.deck["SK"]},
            UpdateExpression="SET updatedAt = :t",
            ExpressionAttributeValues={":t": now_iso()},
        )
    return {"bytes": len(data)}


def _review_key(deck_id: str, review_id: str) -> str:
    """S3 key of a review file; ``review_id`` comes from ``new_review_id``."""
    return f"decks/{deck_id}/{review_path(review_id)}"


def _slide_slugs(deck_id: str) -> set:
    """Slugs that have a slides/<slug>.json or slides/<slug>.html object."""
    prefix = f"decks/{deck_id}/slides/"
    slugs = set()
    for key in _list_keys(prefix):
        name = key[len(prefix):]
        for ext in (".json", ".html"):
            if name.endswith(ext) and "/" not in name:
                slugs.add(name[: -len(ext)])
    return slugs


def _delete_older_reviews(deck_id: str, review_id: str) -> None:
    """Delete the objects under the deck's reviews/ that review ``review_id`` replaces."""
    prefix = f"decks/{deck_id}/reviews/"
    paginator = s3_client.get_paginator("list_objects_v2")
    names = [
        obj["Key"][len(prefix):]
        for page in paginator.paginate(Bucket=BUCKET_NAME, Prefix=prefix)
        for obj in page.get("Contents", [])
    ]
    for name in older_review_files(names, review_id):
        s3_client.delete_object(Bucket=BUCKET_NAME, Key=prefix + name)


def _put_new_object(key: str, body: bytes, content_type: str) -> bool:
    """Create ``key`` only if nothing is there (S3 If-None-Match); False when taken."""
    try:
        s3_client.put_object(Bucket=BUCKET_NAME, Key=key, Body=body, ContentType=content_type, IfNoneMatch="*")
    except ClientError as error:
        status = error.response.get("ResponseMetadata", {}).get("HTTPStatusCode")
        code = error.response.get("Error", {}).get("Code")
        if status in (409, 412) or code in ("ConditionalRequestConflict", "PreconditionFailed"):
            return False
        raise
    return True


@app.post("/decks/<deck_id>/reviews")
def create_review(deck_id: str) -> Any:
    """Create a change request from the Web UI comment tool.

    Replaces the deck's review file: writes ``reviews/<id>.json`` only where nothing is (what
    was sent plus the composers' guide; nobody rewrites it), then deletes the older files
    under ``reviews/`` (the file is a disposable hand-off; ``older_review_files``), and
    returns the chat message the Web UI sends to the orchestrator. The server picks the
    id and takes slide_size from deck.json; the client sends only
    ``{note, comments: [{name, slide, rect, text}]}``. Only the owner may write (same
    permission as editing slides).

    Args:
        deck_id: Deck identifier.

    Returns:
        ``{"id": review id, "message": chat message}``.
    """
    user_id = get_user_id(app.current_event)
    decision = authorize(user_id, deck_id, "edit_slide", table)
    if not decision.allowed:
        return {"error": decision.reason}, 403

    raw = app.current_event.body or ""
    if len(raw.encode("utf-8")) > REVIEW_MAX_BODY_BYTES:
        return {"error": f"body exceeds {REVIEW_MAX_BODY_BYTES} bytes"}, 413
    try:
        body = app.current_event.json_body
    except Exception:
        return {"error": "Invalid JSON"}, 400

    size = slide_size_of(_read_deck_json(deck_id))
    slugs = _slide_slugs(deck_id)
    normalized, error = validate_review_submission(body, size, lambda slug: slug in slugs)
    if error:
        return {"error": error}, 400

    for _ in range(3):
        review_id = new_review_id(datetime.now(timezone.utc))
        review = build_review_file(review_id, size, normalized)
        body_bytes = json.dumps(review, ensure_ascii=False, indent=2).encode("utf-8")
        if _put_new_object(_review_key(deck_id, review_id), body_bytes, "application/json; charset=utf-8"):
            break
    else:
        return {"error": "Could not allocate a review id"}, 409

    _delete_older_reviews(deck_id, review_id)
    return {"id": review_id, "message": build_review_message(review_id, normalized)}


@app.delete("/decks/<deck_id>")
def delete_deck(deck_id: str) -> Dict[str, Any]:
    """Soft-delete a deck and clean up KB vectors if enabled."""
    user_id = get_user_id(app.current_event)
    decision = authorize(user_id, deck_id, "delete_deck", table)
    if not decision.allowed:
        return {"error": decision.reason}, 403

    now = now_iso()
    ttl_value = int(__import__("time").time()) + (30 * 24 * 60 * 60)
    table.update_item(
        Key={"PK": deck_pk(user_id), "SK": deck_sk(deck_id)},
        UpdateExpression="SET deletedAt = :now, #t = :ttl",
        ExpressionAttributeNames={"#t": "ttl"},
        ExpressionAttributeValues={":now": now, ":ttl": ttl_value},
        ConditionExpression="attribute_exists(PK)",
    )

    # Clean up KB vectors (best-effort)
    _delete_kb_vectors(deck_id, user_id)

    return {"deckId": deck_id, "deleted": True}


@app.post("/decks/<deck_id>/favorite")
def toggle_favorite(deck_id: str) -> Dict[str, Any]:
    """Add or remove a deck from favorites."""
    user_id = get_user_id(app.current_event)
    body = app.current_event.json_body or {}
    action: str = body.get("action", "")
    if action not in ("add", "remove"):
        return {"error": "action must be 'add' or 'remove'"}, 400

    if action == "add":
        table.put_item(Item={"PK": deck_pk(user_id), "SK": fav_sk(deck_id), "createdAt": now_iso()})
    else:
        table.delete_item(Key={"PK": deck_pk(user_id), "SK": fav_sk(deck_id)})
    return {"favorited": action == "add"}


# ---------------------------------------------------------------------------
# Slide search endpoint (optional, requires KB)
# ---------------------------------------------------------------------------


@app.get("/slides/search")
def search_slides_api() -> Dict[str, Any]:
    """Search slides via Amazon Bedrock Knowledge Base.

    Query params:
        q: Search query string (required).

    Returns:
        Dict with results list.
    """
    if not KB_ID:
        return {"results": [], "error": "Knowledge Base not configured"}

    query = app.current_event.get_query_string_value("q", "")
    if not query or len(query) < 2:
        return {"results": [], "error": "Query must be at least 2 characters"}
    if len(query) > 500:
        return {"results": [], "error": "Query too long"}

    user_id = get_user_id(app.current_event)

    # scope: own slides OR public slides
    retrieval_filter: Dict = {
        "orAll": [
            {"equals": {"key": "author", "value": user_id}},
            {"equals": {"key": "visibility", "value": "public"}},
        ],
    }

    response = _bedrock_agent_client.retrieve(
        knowledgeBaseId=KB_ID,
        retrievalQuery={"text": query},
        retrievalConfiguration={
            "vectorSearchConfiguration": {
                "numberOfResults": 20,
                "filter": retrieval_filter,
            },
        },
    )

    raw = response.get("retrievalResults", [])
    readable = readable_deck_ids(user_id, (r.get("metadata", {}).get("deckId", "") for r in raw), table)
    results: List[Dict] = []
    seen: set = set()
    seen_decks: Dict[str, set] = {}
    seen_html_decks: Dict[str, Dict[str, str]] = {}
    for r in raw:
        meta = r.get("metadata", {})
        deck_id = meta.get("deckId", "")
        slide_id = meta.get("slideId", "")
        dedup_key = (deck_id, slide_id)
        if dedup_key in seen or deck_id not in readable:
            continue
        seen.add(dedup_key)

        # Generate preview URL — slideId matches preview filename
        slide_preview_url = ""
        if deck_id and slide_id:
            # Lazy-load preview keys per deck
            if deck_id not in seen_decks:
                seen_decks[deck_id] = _list_preview_keys(deck_id)
            slide_preview_url = _resolve_preview_url(deck_id, slide_id, seen_decks[deck_id])
            if not slide_preview_url:
                # HTML decks keep static per-slide previews under html/{deck}/preview/
                if deck_id not in seen_html_decks:
                    try:
                        seen_html_decks[deck_id] = _list_html_preview_map(deck_id)
                    except Exception:
                        seen_html_decks[deck_id] = {}
                html_key = seen_html_decks[deck_id].get(slide_id)
                slide_preview_url = _html_presigned(html_key) if html_key else None
            slide_preview_url = slide_preview_url or ""

        results.append({
            "deckId": deck_id,
            "deckName": meta.get("deckName", ""),
            "slideId": slide_id,
            "pageNumber": int(meta.get("pageNumber", 0)),
            "score": r.get("score", 0),
            "excerpt": r.get("content", {}).get("text", "")[:200],
            "previewUrl": slide_preview_url,
        })

    return {"results": results}


# ---------------------------------------------------------------------------
# Chat endpoint
# ---------------------------------------------------------------------------


@app.get("/chat/<session_id>")
def get_chat(session_id: str) -> Dict[str, Any]:
    """Get chat history for a session from Amazon Bedrock AgentCore Memory.

    Verifies the session belongs to a deck owned by the requesting user
    before reading from Amazon Bedrock AgentCore Memory.

    Args:
        session_id: Conversation session ID linked to a deck.

    Returns:
        Dict with messages array in Converse API format.
    """
    user_id = get_user_id(app.current_event)
    memory_id = os.environ.get("MEMORY_ID", "")
    if not memory_id:
        return {"messages": []}

    # Verify session_id belongs to a deck owned by this user
    from boto3.dynamodb.conditions import Key, Attr

    linked = _query_all(
        KeyConditionExpression=Key("PK").eq(deck_pk(user_id)) & Key("SK").begins_with(DECK_SK_PREFIX),
        FilterExpression=Attr("chatSessionId").eq(session_id) | Attr("createdInMcpSession").eq(session_id),
        ProjectionExpression="chatSessionId, createdInMcpSession, createdBy",
    )
    if not any(_chat_session_id(item) == session_id for item in linked):
        return {"messages": []}
    memory_id = os.environ.get("MEMORY_ID", "")
    if not memory_id:
        return {"messages": []}

    agentcore_client = boto3.client("bedrock-agentcore")
    messages: List[Dict] = []

    try:
        # Strands SDK uses actor_id = user_id (JWT sub)
        paginator_token = None
        while True:
            params: Dict[str, Any] = {
                "memoryId": memory_id,
                "actorId": user_id,
                "sessionId": session_id,
                "includePayloads": True,
            }
            if paginator_token:
                params["nextToken"] = paginator_token

            resp = agentcore_client.list_events(**params)

            for event in resp.get("events", []):
                for payload_item in event.get("payload", []):
                    msg = _parse_memory_payload(payload_item)
                    if msg:
                        messages.append(msg)

            paginator_token = resp.get("nextToken")
            if not paginator_token:
                break

        # Strands stores events in reverse chronological order
        messages.reverse()

        # Keep the response under Lambda's 6MB limit (see chat_history.py):
        # toolResult bodies and giant toolUse inputs are UI-irrelevant; the
        # agent reads AgentCore Memory directly, not via this API.
        strip_tool_result_content(messages)
        truncate_tool_inputs(messages)
        messages, truncated = cap_messages_size(messages)
        if truncated:
            logger.warning(
                "Chat history for session %s exceeded size budget — oldest messages dropped",
                session_id,
            )
            return {"messages": messages, "truncated": True}
    except Exception as e:
        logger.warning("Failed to read chat history from AgentCore Memory: %s", e)

    return {"messages": messages}


def _parse_memory_payload(payload_item: Dict) -> Dict | None:
    """Parse a single Amazon Bedrock AgentCore Memory event payload into a Converse API message.

    Strands SDK stores SessionMessage.to_dict() as JSON in the text field.
    The dict has a "message" key containing the Converse API message.

    Args:
        payload_item: Single payload entry from list_events response.

    Returns:
        Converse API message dict, or None if unparseable.
    """
    try:
        if "conversational" in payload_item:
            text = payload_item["conversational"]["content"]["text"]
            session_msg = json.loads(text)
            return session_msg.get("message", session_msg)
        if "blob" in payload_item:
            blob_data = json.loads(payload_item["blob"])
            if isinstance(blob_data, (list, tuple)) and len(blob_data) == 2:
                session_msg = json.loads(blob_data[0])
                return session_msg.get("message", session_msg)
    except (json.JSONDecodeError, KeyError, TypeError, IndexError, UnicodeDecodeError):
        pass
    return None


# ---------------------------------------------------------------------------
# CloudFront signed URL helper
# ---------------------------------------------------------------------------


def _cf_signed_url(s3_key: str, expires_in: int = 900, query: Optional[Dict[str, str]] = None) -> Optional[str]:
    """Generate a CloudFront signed URL for an S3 key.

    Signed in this process with the key parsed once (``_cf_signing_key``). It used to write
    the key to a temp file and start ``openssl`` for every URL, about 26 ms each, which made
    a list of 499 decks take 13 s.

    Args:
        s3_key: S3 object key (e.g. previews/deck_id/slide_01.webp).
        expires_in: URL validity in seconds, at least (default 15 min; see ``_cf_expiry``).
        query: Query parameters for the origin (e.g. response-content-disposition).
            Percent-encoded once and part of the signed policy's Resource, so they
            cannot be changed or dropped without breaking the signature.

    Returns:
        Signed URL string, or None if CloudFront is not configured.
    """
    if not CF_DOMAIN or not CF_KEY_PAIR_ID or not CF_PRIVATE_KEY_PARAM:
        return None

    import base64

    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import padding

    expires = _cf_expiry(expires_in)
    url = f"https://{CF_DOMAIN}/{s3_key}"
    if query:
        url = f"{url}?{urlencode(query, quote_via=quote, safe='')}"

    policy = json.dumps({
        "Statement": [{
            "Resource": url,
            "Condition": {"DateLessThan": {"AWS:EpochTime": expires}},
        }],
    }, separators=(",", ":"))

    # RSA-SHA1 with PKCS#1 v1.5 is the signature CloudFront verifies for an RSA key (what
    # `openssl dgst -sha1 -sign` wrote here before), so the hash is not ours to choose. The
    # signed text is the policy this function builds; caller-supplied parts of it (a deck's
    # name in a download URL) are percent-encoded first.
    digest = hashes.SHA1()  # nosec B303 # nosemgrep: python.cryptography.security.insecure-hash-algorithms.insecure-hash-algorithm-sha1
    sig_raw = _cf_signing_key(_get_cf_private_key()).sign(policy.encode(), padding.PKCS1v15(), digest)

    def _b64(data: bytes) -> str:
        return base64.b64encode(data).decode().replace("+", "-").replace("=", "_").replace("/", "~")

    sep = "&" if query else "?"
    return f"{url}{sep}Policy={_b64(policy.encode())}&Signature={_b64(sig_raw)}&Key-Pair-Id={CF_KEY_PAIR_ID}"


# ---------------------------------------------------------------------------
# Attachment raw-upload endpoint
# ---------------------------------------------------------------------------

ALLOWED_CONTENT_TYPES = {
    "text/plain", "text/markdown", "text/csv", "text/html", "application/json",
    "application/pdf",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "image/png", "image/jpeg", "image/webp", "image/gif", "image/svg+xml",
}
# Per-user raw attachment caps. These are safety valves against runaway
# automation and leaked-token cost exposure — not usage discipline for
# legitimate users. Defaults are deliberately generous for an internal /
# team deployment (PPTX sources can be ~100MB each); override via Lambda
# environment variables if your deployment needs tighter or looser bounds.
CLOUD_RAW_MAX_OBJECTS = int(os.environ.get("ATTACHMENT_MAX_OBJECTS", "1000"))
CLOUD_RAW_MAX_BYTES = int(os.environ.get("ATTACHMENT_MAX_BYTES", str(50 * 1024 * 1024 * 1024)))


def _raw_attachment_usage(user_id: str) -> tuple[int, int]:
    """Return current raw-object count and bytes for one user."""
    count = 0
    total_bytes = 0
    paginator = s3_client.get_paginator("list_objects_v2")
    for page in paginator.paginate(Bucket=BUCKET_NAME, Prefix=f"uploads/{user_id}/"):
        objects = page.get("Contents", [])
        count += len(objects)
        total_bytes += sum(int(obj.get("Size", 0)) for obj in objects)
        if count >= CLOUD_RAW_MAX_OBJECTS or total_bytes >= CLOUD_RAW_MAX_BYTES:
            break
    return count, total_bytes


def _sanitize_attachment_filename(name: str) -> str:
    """Return a single safe UTF-8 filename for an attachment source key."""
    name = name.replace("/", "_").replace("\\", "_").replace("..", "_")
    name = "".join(c for c in name if ord(c) >= 0x20 and ord(c) != 0x7F).lstrip(".")
    encoded = name.encode("utf-8")[:255]
    name = encoded.decode("utf-8", errors="ignore")
    if not name or name.startswith("[Attached:"):
        raise ValueError("Invalid fileName")
    return name


@app.post("/attachments/presign")
def presign_attachment() -> Dict[str, Any]:
    """Presign one immutable raw attachment PUT; no processing state is created."""
    user_id = get_user_id(app.current_event)
    body = app.current_event.json_body or {}

    try:
        file_name = _sanitize_attachment_filename(str(body.get("fileName", "")))
        file_size = int(body.get("fileSize", 0))
    except (TypeError, ValueError):
        return {"error": "Valid fileName and fileSize are required"}, 400

    content_type = str(body.get("contentType", "")).split(";", 1)[0].strip().lower()
    if content_type not in ALLOWED_CONTENT_TYPES:
        return {"error": f"Unsupported file type: {content_type or 'unknown'}"}, 400
    if file_size < 0 or file_size > MAX_FILE_SIZE:
        return {"error": f"fileSize must be between 0 and {MAX_FILE_SIZE} bytes"}, 400

    object_count, stored_bytes = _raw_attachment_usage(user_id)
    if object_count >= CLOUD_RAW_MAX_OBJECTS or stored_bytes + file_size > CLOUD_RAW_MAX_BYTES:
        return {"error": "Raw attachment quota exceeded"}, 429

    # The S3 key is per user; the browser and the agent get the handle without the
    # user id, which the MCP server resolves back to this key for the same caller.
    upload_id = uuid.uuid4()
    key = f"uploads/{user_id}/{upload_id}/{file_name}"
    presigned_url = s3_client.generate_presigned_url(
        "put_object",
        Params={
            "Bucket": BUCKET_NAME,
            "Key": key,
            "ContentType": content_type,
            "IfNoneMatch": "*",
            "Tagging": "sdpm-class=attachment-source",
        },
        ExpiresIn=PRESIGNED_URL_EXPIRY,
    )
    return {
        "source": f"uploads/{upload_id}/{file_name}",
        "presignedUrl": presigned_url,
        "requiredHeaders": {
            "Content-Type": content_type,
            "If-None-Match": "*",
            "x-amz-tagging": "sdpm-class=attachment-source",
        },
    }


# ---------------------------------------------------------------------------
# Handler
# ---------------------------------------------------------------------------


@metrics.log_metrics(capture_cold_start_metric=True)
def handler(event: dict, context: LambdaContext) -> dict:
    """AWS Lambda handler — unified API.

    Args:
        event: Amazon API Gateway event.
        context: Lambda context.

    Returns:
        Amazon API Gateway response.
    """
    return app.resolve(event, context)
