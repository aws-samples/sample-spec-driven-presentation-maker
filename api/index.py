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
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from urllib.parse import quote, unquote, urlencode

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
    strip_turn_time,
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
from shared import org_pack, user_assets, user_library
from sdpm.knowledge import layers
from sdpm.knowledge.assets import entry_for_ref, ref_parts, search_response, source_overview, tag_summary
from sdpm.knowledge.assets.manifest import check_background, check_kind
from sdpm.knowledge.assets.rules import (
    ASSET_NAME_RE,
    EXTENSIONS,
    FORMATS,
    MAX_ASSET_BYTES,
    RESERVED_SOURCES,
    ROUTE_WORDS,
    SOURCE_NAME_RE,
    AssetRejected,
    check_asset_name,
    check_source_name,
    normalize_aliases,
    normalize_description,
    normalize_tags,
    rules_payload,
)
from sdpm.knowledge.assets.views import asset_view as _entry_asset_view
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
# The organisation's style rows with display HTML: (marker ETag, rows), replaced on a new pack.
_org_styles_cache: Optional[tuple] = None

# Resolve KB ID from SSM if KB_ID looks like an SSM param path
if KB_ID.startswith("/"):
    try:
        _ssm = boto3.client("ssm")
        KB_ID = _ssm.get_parameter(Name=KB_ID)["Parameter"]["Value"]
    except Exception:
        KB_ID = ""

PRESIGNED_URL_EXPIRY = 900
MAX_FILE_SIZE = 100 * 1024 * 1024
#: Seconds GET /templates spends analysing uncached templates before it answers (the HTTP
#: API gives up at 30); the templates left over are analysed by the next listing.
TEMPLATE_ANALYSIS_BUDGET = 15.0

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


def _org(strict: bool = False) -> Any:
    """The organisation's layer (:func:`shared.org_pack.current`), or None without one."""
    return org_pack.current(s3_client, RESOURCE_BUCKET, strict=strict) if RESOURCE_BUCKET else None


def _org_names(kind: str, strict: bool = False) -> set:
    """The organisation's style or template names (``kind``: ``styles`` / ``templates``)."""
    layer = _org(strict)
    if layer is None:
        return set()
    return set(layer.styles if kind == "styles" else layer.templates)


#: The answer when the pack could not be read and none was read before.
_ORG_PACK_UNAVAILABLE = ({"error": "The organisation pack could not be read; retry."}, 503)


def _reserved(name: str, kind: str) -> Optional[tuple]:
    """None when a user's ``kind`` may be named ``name``; else the 409 ``name_reserved`` answer.

    The 503 of :data:`_ORG_PACK_UNAVAILABLE` when the organisation's names cannot be known.
    """
    try:
        org_names = _org_names(kind, strict=True)
    except org_pack.OrgPackUnavailable:
        logger.error("org pack unavailable: a user %s name could not be checked", kind)
        return _ORG_PACK_UNAVAILABLE
    refused = layers.name_refusal(name, kind, org_names)
    return ({"error": refused, "code": "name_reserved"}, 409) if refused else None


def _org_style_rows(layer: Any) -> List[Dict[str, Any]]:
    """The organisation's styles with display HTML, kept until the marker changes."""
    global _org_styles_cache  # noqa: PLW0603
    if layer is None:
        return []
    etag = org_pack.marker_etag(RESOURCE_BUCKET)
    if _org_styles_cache is not None and _org_styles_cache[0] == etag:
        return _org_styles_cache[1]
    try:
        rows = _with_display_html(org_pack.style_rows(layer, include_html=True))
    except Exception as e:
        logger.warning(f"Organisation styles not read: {e}")
        return []
    _org_styles_cache = (etag, rows)
    return rows


@app.get("/styles")
def list_styles() -> Dict[str, Any]:
    """List available styles with full HTML for client-side rendering.

    Includes the user's, the organisation's and the builtin styles, one entry per name:
    user over org over builtin (``shadows`` on the winner). The organisation's policy
    leaves its hidden styles out and puts its default first (``default: true``). Styles
    the user hid are included (``hidden: true``) for the Styles page to show on request.

    Returns:
        Dict with styles list (name, description, html, kind, hidden[, shadows, default]).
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

    # One entry per name — user over org over builtin (same rule as Local and MCP)
    from sdpm.knowledge.hidden import mark_hidden

    layer = _org()
    styles = layers.apply_policy(
        layers.compose([*user_styles, *_org_style_rows(layer), *(_styles_cache or [])], layers.STYLE_ORDER),
        org_pack.policy(layer), "styles",
    )
    hidden = user_library.get_hidden_builtins(table, user_id, "styles")
    return {"styles": mark_hidden(styles, hidden)}


@app.get("/styles/<name>")
def get_style(name: str) -> Dict[str, Any]:
    """Get full HTML for a single style (user, then organisation, then builtin).

    Returns:
        Dict with name, kind, fullHtml (the stored file: Export / Copy) and html
        (the display copy with the referenced catalog icons drawn in).
    """
    if not user_library.is_valid_style_name(name):
        return {"error": "Invalid style name"}, 400

    user_id = get_user_id(app.current_event)

    # Try user style first
    user_key = user_library.user_style_key(user_id, name)
    try:
        body = s3_client.get_object(Bucket=BUCKET_NAME, Key=user_key)["Body"].read().decode("utf-8")
        return {"name": name, "fullHtml": body, "html": _display_html([body])[0], "kind": "user"}
    except Exception:
        pass

    try:
        body = org_pack.style_html(_org(), name)
    except Exception as e:
        logger.warning(f"Organisation style {name} not read: {e}")
        body = None
    if body is not None:
        return {"name": name, "fullHtml": body, "html": _display_html([body])[0], "kind": "org"}

    # Fall back to builtin
    if RESOURCE_BUCKET:
        builtin_key = user_library.builtin_style_key(name)
        try:
            body = s3_client.get_object(Bucket=RESOURCE_BUCKET, Key=builtin_key)["Body"].read().decode("utf-8")
            return {"name": name, "fullHtml": body, "html": _display_html([body])[0], "kind": "builtin"}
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
    """Every item of ``kind`` the user sees, one per name with its layer, the policy applied.

    The organisation's policy-hidden items are left out, so they cannot be hidden.
    """
    layer = _org()
    if kind == "styles":
        builtins = [{"name": st["name"], "kind": "builtin"} for st in _styles_cache or []]
        if not builtins and RESOURCE_BUCKET:
            builtins = [{"name": st["name"], "kind": "builtin"}
                        for st in user_library.list_builtin_styles(s3_client, RESOURCE_BUCKET, include_html=False)]
        org = [{"name": name, "kind": "org"} for name in sorted(layer.styles)] if layer is not None else []
        own = [{"name": st["name"], "kind": "user"}
               for st in user_library.list_user_styles(s3_client, BUCKET_NAME, user_id)]
        items = layers.compose([*own, *org, *builtins], layers.STYLE_ORDER)
    else:
        builtins = [{"name": b["name"], "kind": "builtin"}
                    for b in user_library.list_builtin_templates(s3_client, table, RESOURCE_BUCKET)] if RESOURCE_BUCKET else []
        org = [{"name": name, "kind": "org"} for name in sorted(layer.templates)] if layer is not None else []
        own = [{"name": t.get("name", ""), "kind": "user"} for t in user_library.list_user_templates(table, user_id)]
        items = layers.compose([*builtins, *org, *own], layers.TEMPLATE_ORDER)
    return layers.apply_policy(items, org_pack.policy(layer), kind)


def _set_hidden(kind: str) -> Any:
    """Hide or show one built-in or organisation item of ``kind`` for the calling user.

    Body: {"name": str, "hidden": bool}. Hiding refuses a name that is not a built-in or
    organisation item the user sees and the last item the user can still see (400);
    showing accepts any name.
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
    """Hide or show a built-in or organisation style. Body: {"name": str, "hidden": bool}."""
    return _set_hidden("styles")


@app.post("/templates/hide")
def hide_template() -> Any:
    """Hide or show a built-in or organisation template. Body: {"name": str, "hidden": bool}."""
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
    reserved = _reserved(name, "styles")
    if reserved:
        return reserved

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
    reserved = _reserved(new_name, "styles")
    if reserved:
        return reserved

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
    """List all templates (builtin + organisation + user) with metadata, one per name.

    Builtin: S3 is source of truth for existence. DDB is metadata cache.
    Organisation: the pack (shared.org_pack) is the source of truth; DDB
    ``ORG_TEMPLATE#<name>`` caches the analysis.
    User: DDB is source of truth.
    User over org over builtin for a shared name; the organisation's policy leaves its
    hidden templates out and puts its default first.
    """
    import tempfile
    from pathlib import Path

    user_id = get_user_id(app.current_event)
    templates: List[Dict[str, Any]] = []

    # --- Builtin: S3 source of truth, DDB analysis cache ---
    builtins = user_library.list_builtin_templates(s3_client, table, RESOURCE_BUCKET) if RESOURCE_BUCKET else []
    # --- Organisation: the pack, DDB analysis cache ---
    layer = _org()
    orgs = org_pack.list_org_templates(table, layer)

    # Per-user notes overlay builtin and organisation metadata without modifying shared cache rows.
    builtin_notes = user_library.list_builtin_template_notes(table, user_id) if builtins or orgs else {}

    # Build the builtin and organisation lists with lazy analysis:
    # (listing row, S3 key, ETag, cache row maker) of each template not analysed yet.
    to_analyze: List[tuple] = []
    for builtin in builtins:
        name = builtin["name"]
        if builtin["fresh"]:
            cached = builtin["cache"]
            analysis = user_library.parse_analysis(cached.get("analysisJson", ""))
            templates.append({
                "name": name,
                "kind": "builtin",
                "description": builtin_notes.get(name, cached.get("description", "")),
                "theme_colors": analysis.get("theme_colors", {}),
                "fonts": cached.get("fonts", {}),
                "layout_count": len(analysis.get("layouts", [])),
            })
        else:
            row = {
                "name": name,
                "kind": "builtin",
                "description": builtin_notes.get(name, ""),
                "theme_colors": {},
                "fonts": {},
                "layout_count": 0,
            }
            to_analyze.append((row, builtin["s3Key"], builtin["s3ETag"], user_library.builtin_template_cache_item))
            templates.append(row)

    for org in orgs:
        name = org["name"]
        row = {
            "name": name,
            "kind": "org",
            "description": layers.template_description(builtin_notes.get(name), org["note"]),
            "theme_colors": {},
            "fonts": {},
            "layout_count": 0,
        }
        if org["fresh"]:
            cached = org["cache"]
            analysis = user_library.parse_analysis(cached.get("analysisJson", ""))
            row.update(theme_colors=analysis.get("theme_colors", {}), fonts=cached.get("fonts", {}),
                       layout_count=len(analysis.get("layouts", [])))
        else:
            to_analyze.append((row, org["s3Key"], org["s3ETag"], org_pack.org_template_cache_item))
        templates.append(row)

    # Lazy analyze uncached templates (async would be better but keep simple). Each file is
    # removed once analysed (/tmp is 512 MB); once the budget is spent the rest stay
    # placeholders for the next listing, which goes on from the rows cached here.
    if to_analyze:
        from sdpm.engine.analyzer import analyze_template as _analyze

        started = time.monotonic()
        # TemporaryDirectory (not mkdtemp): warm Lambda containers keep /tmp between invocations
        with tempfile.TemporaryDirectory() as tmp:
            for row, s3_key, etag, cache_item in to_analyze:
                name = row["name"]
                tpl_path = Path(tmp) / f"{name}.pptx"
                try:
                    s3_client.download_file(RESOURCE_BUCKET, s3_key, str(tpl_path))
                    analysis = _analyze(tpl_path)
                finally:
                    tpl_path.unlink(missing_ok=True)
                table.put_item(Item=cache_item(name, s3_key, etag, analysis))
                # Fill in the placeholder in the templates list
                row["theme_colors"] = analysis.get("theme_colors", {})
                row["fonts"] = analysis.get("fonts", {})
                row["layout_count"] = len(analysis.get("layouts", []))
                if time.monotonic() - started >= TEMPLATE_ANALYSIS_BUDGET:
                    break

    # --- User templates: DDB source of truth ---
    for t in user_library.list_user_templates(table, user_id):
        analysis = user_library.parse_analysis(t.get("analysisJson", ""))
        templates.append({
            "name": t.get("name", ""),
            "kind": "user",
            "description": t.get("description", ""),
            "theme_colors": analysis.get("theme_colors", {}),
            "fonts": t.get("fonts", {}),
            "layout_count": len(analysis.get("layouts", [])),
        })

    from sdpm.knowledge.hidden import mark_hidden

    templates = layers.apply_policy(
        layers.compose(templates, layers.TEMPLATE_ORDER), org_pack.policy(layer), "templates")
    hidden = user_library.get_hidden_builtins(table, user_id, "templates")
    return {"templates": mark_hidden(templates, hidden)}


@app.get("/templates/<name>")
def download_template(name: str) -> Any:
    """Download a template .pptx file. Searches user templates first, then organisation, then builtin."""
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

    # Try the organisation's (the pack is the source of truth)
    layer = _org()
    if layer is not None and name in layer.templates:
        url = s3_client.generate_presigned_url(
            "get_object",
            Params={
                "Bucket": RESOURCE_BUCKET,
                "Key": org_pack.template_key(name),
                "ResponseContentDisposition": disposition,
            },
            ExpiresIn=300,
        )
        return {"downloadUrl": url}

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
    """Create, update, or clear the current user's note for a builtin or organisation template.

    Body: {"description": str}. Blank descriptions clear the user overlay.
    """
    user_id = get_user_id(app.current_event)
    body = app.current_event.json_body or {}
    description_raw = body.get("description")
    if not isinstance(description_raw, str):
        return {"error": "Description must be a string"}, 400
    if not name or not re.fullmatch(r"[a-zA-Z0-9_\-\s.()]+", name):
        return {"error": "Invalid template name"}, 400

    # Notes can only target organisation templates and builtin templates that currently exist in S3.
    if name not in _org_names("templates"):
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
    reserved = _reserved(name, "templates")
    if reserved:
        return reserved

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
    reserved = _reserved(name, "templates")
    if reserved:
        return reserved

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
        reserved = _reserved(new_name, "templates")
        if reserved:
            return reserved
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
        purpose: "print" (inline, 15 min) or "download" (attachment, 15 min).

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
        return {"error": "purpose must be 'print' or 'download'"}, 400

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
        strip_turn_time(messages)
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
# Asset endpoints
# ---------------------------------------------------------------------------
#
# The user's own assets (shared.user_assets: DynamoDB records, bodies under
# user-assets/{sub}/ in the pptx bucket) next to the built-in catalog of the resource
# bucket. Every key is built from the JWT sub: no request names a user or an S3 key.
# Naming rules and the inspection of uploaded files come from sdpm.knowledge.assets.
# Logs carry codes, sources and sizes only, never file names, tags, descriptions or content.

ASSET_MAX_PER_USER = int(os.environ.get("ASSET_MAX_PER_USER", "5000"))
ASSET_UPLOAD_TAGGING = "sdpm-class=asset-source"
ASSET_PRESIGN_MAX_FILES = 50
ASSET_REGISTER_MAX_ITEMS = 20
ASSET_QUERY_MAX_LENGTH = 200
_ASSET_UPLOAD_ID_RE = re.compile(r"^[0-9a-f]{32}$")
_ASSET_KINDS = ("builtin", "org", "user")
_ASSET_REGISTER_WORKERS = 4
# Sanitizing parses an SVG twice; two at a time keeps large lxml trees inside the Lambda's memory.
# Raster checks read only headers, so they are not limited.
_ASSET_SVG_SLOTS = threading.Semaphore(2)
_USER_ASSETS_UNAVAILABLE = "Your own assets could not be loaded this time; retry to include them."


def _asset_error(code: str, status: int, message: str = "") -> tuple:
    body: Dict[str, Any] = {"error": code}
    if message:
        body["message"] = message
    return body, status


def _asset_json_body() -> Any:
    try:
        return app.current_event.json_body
    except (TypeError, ValueError):
        return None


def _asset_query_int(name: str, default: int, low: int, high: Optional[int]) -> int:
    raw = app.current_event.get_query_string_value(name, None)
    if raw is None or raw == "":
        return default
    if not isinstance(raw, str) or not re.fullmatch(r"\d{1,9}", raw):
        raise ValueError(name)
    value = int(raw)
    if value < low or (high is not None and value > high):
        raise ValueError(name)
    return value


def _asset_query_source() -> Optional[str]:
    source = app.current_event.get_query_string_value("source", None)
    if not isinstance(source, str) or not 1 <= len(source) <= ASSET_QUERY_MAX_LENGTH:
        return None
    return source


def _asset_storage_error(user_id: str, operation: str, source: Optional[str] = None) -> None:
    logger.exception("asset_storage_error", extra={"user_id": user_id, "source": source, "operation": operation})


def _asset_mime(file: str) -> str:
    ext = "." + file.rsplit(".", 1)[-1].lower() if "." in file else ""
    fmt = EXTENSIONS.get(ext)
    return FORMATS[fmt][0] if fmt else "application/octet-stream"


def _asset_get_url(bucket: str, key: str, file: str) -> str:
    """15-minute presigned GET, typed as the asset's format and served as an attachment.

    ``attachment`` keeps a URL opened directly from rendering on the S3 origin; an
    ``<img>`` is not affected by the disposition.
    """
    return s3_client.generate_presigned_url(
        "get_object",
        Params={
            "Bucket": bucket,
            "Key": key,
            "ResponseContentType": _asset_mime(file),
            "ResponseContentDisposition": "attachment",
        },
        ExpiresIn=PRESIGNED_URL_EXPIRY,
    )


def _asset_entry_url(entry: Dict[str, Any]) -> str:
    """The presigned GET of a catalog entry: a user asset body, an organisation or a built-in catalog file."""
    if entry.get("_kind") == "user":
        return _asset_get_url(BUCKET_NAME, entry["s3Key"], entry["file"])
    if entry.get("_kind") == "org":
        return _asset_get_url(RESOURCE_BUCKET, org_pack.asset_key(entry["_source"], entry["file"]), entry["file"])
    key = f"{user_assets.ASSETS_PREFIX}{entry['_source']}/{entry['file']}"
    return _asset_get_url(RESOURCE_BUCKET, key, entry["file"])


def _user_asset_view(record: Dict[str, Any]) -> Dict[str, Any]:
    return user_assets.asset_view(
        record, url=_asset_get_url(BUCKET_NAME, str(record.get("s3Key")), str(record.get("file") or ""))
    )


def _builtin_asset_catalog() -> tuple:
    """``(entries, {source: description})`` of the built-in and the organisation's catalogs.

    The built-in part comes from the one-hour cache of :func:`shared.user_assets.builtin_catalog`;
    the organisation's is taken from :func:`shared.org_pack.current` on every call, so a new
    pack shows within seconds.
    """
    if not RESOURCE_BUCKET:
        return [], {}
    entries, descriptions = user_assets.builtin_catalog(s3_client, RESOURCE_BUCKET)
    layer = _org()
    return entries + org_pack.org_entries(layer), {**descriptions, **org_pack.org_descriptions(layer)}


def _reserved_asset_sources(strict: bool = False) -> set:
    """The source names a user cannot register: the built-in and the organisation's.

    Raises:
        shared.org_pack.OrgPackUnavailable: with ``strict``, when the organisation's
            names cannot be known.
    """
    if not RESOURCE_BUCKET:
        return set(RESERVED_SOURCES)
    return user_assets.reserved_sources(s3_client, RESOURCE_BUCKET) | org_pack.org_source_names(_org(strict))


def _asset_policy() -> layers.Policy:
    """The organisation's policy (what it hides of the built-in and organisation assets)."""
    return org_pack.policy(_org())


def _asset_target_error(user_id: str, source: str, name: Optional[str] = None) -> Optional[tuple]:
    """None when ``source`` is one of the caller's sources; else the error response.

    Judged in this order: the caller's own source, a built-in source (403 read_only), a
    name that breaks the rules (400), anything else (404).
    """
    if user_assets.count(table, user_id, source) > 0:
        return None
    if source in _reserved_asset_sources() - ROUTE_WORDS:
        return _asset_error("read_only", 403, f"Source '{source}' cannot be changed")
    if not SOURCE_NAME_RE.fullmatch(source):
        return _asset_error("source_invalid", 400, "Invalid source name")
    if name is not None and not ASSET_NAME_RE.fullmatch(name):
        return _asset_error("name_invalid", 400, "Invalid asset name")
    return _asset_error("not_found", 404, f"Source '{source}' does not exist")


@app.get("/assets/sources")
def list_asset_sources() -> Any:
    """Every source the caller sees (built-in, organisation and own, disabled ones included) and the naming rules.

    Sources the organisation's policy hides make no row; a source shadowed by a higher
    layer of the same name carries ``shadowedBy``.
    """
    user_id = get_user_id(app.current_event)
    try:
        entries, descriptions = _builtin_asset_catalog()
        records = user_assets.list_records(table, user_id)
        disabled = user_assets.disabled_sources(table, user_id)
        reserved = _reserved_asset_sources()
        policy = _asset_policy()
    except Exception:
        _asset_storage_error(user_id, "list_sources")
        return _asset_error("storage_error", 500)
    rows = source_overview(layers.drop_hidden_assets(entries + user_assets.user_entries(records), policy),
                           descriptions, disabled_sources=disabled)
    return {"sources": rows, "rules": rules_payload(reserved)}


@app.get("/assets")
def list_assets() -> Any:
    """One source's assets, sorted by reference key (user) or name (built-in, organisation).

    Query: source, kind (builtin | org | user), offset, limit. A shadowed or disabled
    source still opens; one the organisation's policy hides does not exist here.
    """
    user_id = get_user_id(app.current_event)
    source = _asset_query_source()
    kind = app.current_event.get_query_string_value("kind", None) or "user"
    try:
        offset = _asset_query_int("offset", 0, 0, None)
        limit = _asset_query_int("limit", 100, 1, 200)
    except ValueError:
        return _asset_error("invalid_request", 400, "offset must be >= 0 and limit 1-200")
    if source is None or kind not in _ASSET_KINDS:
        return _asset_error("invalid_request", 400, "source (1-200 characters) and kind (builtin | org | user) are required")
    try:
        if kind == "user":
            matching = user_assets.list_records(table, user_id, source)
        else:
            entries, _ = _builtin_asset_catalog()
            matching = layers.drop_hidden_assets(
                [e for e in entries if e.get("_kind") == kind and e.get("_source") == source], _asset_policy())
    except Exception:
        _asset_storage_error(user_id, "list", source)
        return _asset_error("storage_error", 500)
    if not matching:
        return _asset_error("not_found", 404, f"Source '{source}' ({kind}) does not exist")
    if kind == "user":
        matching.sort(key=lambda r: (user_assets.record_key(r), str(r.get("file") or "")))
    else:
        matching.sort(key=lambda e: (str(e.get("label") or ""), str(e.get("file") or "")))
    page = matching[offset:offset + limit]
    if kind == "user":
        views = [_user_asset_view(r) for r in page]
    else:
        views = [_entry_asset_view(e, url=_asset_entry_url(e)) for e in page]
    return {"assets": views, "total": len(matching)}


@app.get("/assets/names")
def list_asset_names() -> Any:
    """The reference keys of one of the caller's sources ([] when it does not exist yet)."""
    user_id = get_user_id(app.current_event)
    source = _asset_query_source()
    if source is None:
        return _asset_error("invalid_request", 400, "source (1-200 characters) is required")
    try:
        records = user_assets.list_records(table, user_id, source)
    except Exception:
        _asset_storage_error(user_id, "names", source)
        return _asset_error("storage_error", 500)
    return {"names": sorted({user_assets.record_key(r) for r in records})}


@app.get("/assets/tags")
def list_asset_tags() -> Any:
    """``{tags: [{tag, count, lastUsed}]}`` over one of the caller's sources ([] when it does not exist yet)."""
    user_id = get_user_id(app.current_event)
    source = _asset_query_source()
    if source is None:
        return _asset_error("invalid_request", 400, "source (1-200 characters) is required")
    try:
        records = user_assets.list_records(table, user_id, source)
    except Exception:
        _asset_storage_error(user_id, "tags", source)
        return _asset_error("storage_error", 500)
    return {"tags": tag_summary(user_assets.user_entries(records))}


@app.get("/assets/search")
def search_assets_api() -> Any:
    """``search_assets`` over the built-in and organisation catalogs and the caller's assets.

    Each match carries ``sourceKind`` and ``url``. Of a source name present in several
    layers only the highest is searched; what the organisation's policy hides is left out.
    The disabled list and the catalog must be read (503 otherwise: a result without the
    disabled list would show sources the user turned off); the user's own assets may
    fail, which adds ``warning``.
    """
    user_id = get_user_id(app.current_event)
    query = app.current_event.get_query_string_value("q", None) or ""
    try:
        limit = _asset_query_int("limit", 20, 1, 50)
    except ValueError:
        return _asset_error("invalid_request", 400, "limit must be 1-50")
    if not isinstance(query, str) or len(query) > ASSET_QUERY_MAX_LENGTH:
        return _asset_error("invalid_request", 400, "q is at most 200 characters")
    try:
        entries, descriptions = _builtin_asset_catalog()
        disabled = user_assets.disabled_sources(table, user_id)
        policy = _asset_policy()
    except Exception:
        _asset_storage_error(user_id, "search")
        return _asset_error("storage_error", 503)
    warning = None
    try:
        entries = entries + user_assets.user_entries(user_assets.list_records(table, user_id))
    except Exception:
        _asset_storage_error(user_id, "search_user_assets")
        warning = _USER_ASSETS_UNAVAILABLE
    entries = layers.drop_hidden_assets(layers.winning_sources(entries), policy)
    result = search_response(
        entries, descriptions, [query] if query.strip() else [], limit=limit, disabled_sources=disabled,
    )
    by_source: Dict[Any, List[Dict[str, Any]]] = {}
    for entry in entries:
        by_source.setdefault(entry.get("_source"), []).append(entry)
    for group in result.get("results", []):
        for match in group["matches"]:
            parts = ref_parts(match["ref"])
            entry = entry_for_ref(by_source.get(parts[0], []), match["ref"]) if parts else None
            if entry is not None:
                match["sourceKind"] = entry.get("_kind")
                match["url"] = _asset_entry_url(entry)
    if warning:
        result["warning"] = warning
    return result


@app.post("/assets/upload-url")
def presign_asset_uploads() -> Any:
    """Presign one staging PUT per file. Body: ``{"files": [{"ext", "size", "contentType"}]}`` (1-50).

    The answer lists the files in input order: ``{uploadId, ext, presignedUrl,
    requiredHeaders}`` or ``{error: unsupported_type | too_large}``. The signature
    covers the declared size and type, If-None-Match and the tag, so S3 refuses any other
    upload. 429 when the uploads would exceed the raw attachment quota.
    """
    user_id = get_user_id(app.current_event)
    body = _asset_json_body()
    files = body.get("files") if isinstance(body, dict) else None
    if not isinstance(files, list) or not 1 <= len(files) <= ASSET_PRESIGN_MAX_FILES:
        return _asset_error("invalid_request", 400, f"files must list 1-{ASSET_PRESIGN_MAX_FILES} files")
    for file in files:
        if (not isinstance(file, dict) or not isinstance(file.get("ext"), str)
                or not isinstance(file.get("contentType"), str)
                or isinstance(file.get("size"), bool) or not isinstance(file.get("size"), int)):
            return _asset_error("invalid_request", 400, "Each file needs ext, size and contentType")

    uploads: List[Optional[Dict[str, Any]]] = []
    valid: List[tuple] = []
    for index, file in enumerate(files):
        ext = file["ext"].lower()
        fmt = EXTENSIONS.get(ext)
        content_type = FORMATS[fmt][0] if fmt else ""
        if fmt is None or file["contentType"].strip().lower() != content_type:
            uploads.append({"error": "unsupported_type"})
        elif not 1 <= file["size"] <= MAX_ASSET_BYTES:
            uploads.append({"error": "too_large"})
        else:
            uploads.append(None)
            valid.append((index, ext, file["size"], content_type))

    if valid:
        object_count, stored_bytes = _raw_attachment_usage(user_id)
        if (object_count + len(valid) > CLOUD_RAW_MAX_OBJECTS
                or stored_bytes + sum(size for _, _, size, _ in valid) > CLOUD_RAW_MAX_BYTES):
            logger.info("asset_upload_quota_exceeded", extra={"user_id": user_id})
            return _asset_error("quota_exceeded", 429)
    for index, ext, size, content_type in valid:
        upload_id = uuid.uuid4().hex
        url = s3_client.generate_presigned_url(
            "put_object",
            Params={
                "Bucket": BUCKET_NAME,
                "Key": user_assets.asset_upload_key(user_id, upload_id, ext),
                "ContentType": content_type,
                "ContentLength": size,
                "IfNoneMatch": "*",
                "Tagging": ASSET_UPLOAD_TAGGING,
            },
            ExpiresIn=PRESIGNED_URL_EXPIRY,
        )
        uploads[index] = {
            "uploadId": upload_id,
            "ext": ext,
            "presignedUrl": url,
            "requiredHeaders": {
                "Content-Type": content_type,
                "If-None-Match": "*",
                "x-amz-tagging": ASSET_UPLOAD_TAGGING,
            },
        }
    return {"uploads": uploads}


def _asset_available(index: int, record: Dict[str, Any]) -> Dict[str, Any]:
    return {"index": index, "status": "available", "asset": _user_asset_view(record)}


def _asset_rejected(index: int, user_id: str, code: str, message: str, fmt: Optional[str] = None) -> Dict[str, Any]:
    extra: Dict[str, Any] = {"user_id": user_id, "code": code}
    if fmt:
        extra["format"] = fmt
    if code == "storage_error":
        logger.error("asset_rejected", extra=extra)
    else:
        logger.info("asset_rejected", extra=extra)
    return {"index": index, "status": "rejected", "code": code, "message": message}


def _delete_asset_staging(user_id: str, upload_id: str, ext: str) -> None:
    try:
        s3_client.delete_object(Bucket=BUCKET_NAME, Key=user_assets.asset_upload_key(user_id, upload_id, ext))
    except Exception:  # noqa: BLE001 — the uploads/ lifecycle rule removes it later
        logger.warning("asset staging object not deleted", extra={"user_id": user_id})


def _register_asset_item(user_id: str, source: str, index: int, item: Dict[str, Any]) -> Dict[str, Any]:
    """Steps 4.1-4.4 of one new item: read the staged file, inspect it, store it, drop the staging object."""
    from sdpm.knowledge.assets.validation import inspect_asset

    fmt: Optional[str] = None
    try:
        try:
            staged = s3_client.get_object(
                Bucket=BUCKET_NAME, Key=user_assets.asset_upload_key(user_id, item["uploadId"], item["ext"])
            )
        except Exception as error:
            if not user_assets.is_missing(error):
                raise
            # An earlier request for the same item may have finished and removed its staging object.
            record = user_assets.get_record(table, user_id, source, item["key"])
            if record is not None and record.get("uploadId") == item["uploadId"]:
                return _asset_available(index, record)
            return _asset_rejected(index, user_id, "upload_missing", "The uploaded file was not found; upload it again")
        if int(staged.get("ContentLength") or 0) > MAX_ASSET_BYTES:
            return _asset_rejected(index, user_id, "too_large", "The file is larger than 5 MiB")
        data = staged["Body"].read()
        if item["ext"] == ".svg":
            with _ASSET_SVG_SLOTS:
                inspected = inspect_asset(data, f"source{item['ext']}")
        else:
            inspected = inspect_asset(data, f"source{item['ext']}")
        fmt = inspected.format
        record, created = user_assets.register(
            s3_client, BUCKET_NAME, table, user_id, source, item, inspected, now=now_iso()
        )
        if created:
            logger.info("asset_registered", extra={
                "user_id": user_id, "source": source, "format": inspected.format, "bytes": len(inspected.data),
                "sanitized_changed": bool(inspected.sanitized.get("changed")),
                "sanitized_visual": bool(inspected.sanitized.get("visual")),
            })
        return _asset_available(index, record)
    except AssetRejected as rejected:
        return _asset_rejected(index, user_id, rejected.code, rejected.message, fmt)
    except user_assets.AssetNameTaken:
        return _asset_rejected(index, user_id, "name_taken", f"'{source}/{item['key']}' already exists", fmt)
    except Exception:
        _asset_storage_error(user_id, "register", source)
        return _asset_rejected(index, user_id, "storage_error", "The asset could not be stored; try again", fmt)
    finally:
        _delete_asset_staging(user_id, item["uploadId"], item["ext"])


@app.post("/assets")
def register_assets() -> Any:
    """Register staged uploads into one of the caller's sources (created when missing).

    Body: ``{"source", "items": [{"uploadId", "ext", "key", "aliases"?, "tags", "description",
    "kind"?, "background"?}]}`` (1-20 items). An item's ``key`` is the reference key (the AssetView's
    ``key``); ``aliases`` are the names people search for, the first being the label shown;
    ``kind`` / ``background`` are optional (``""`` is none). A malformed batch
    (uploadId, ext, a repeated uploadId, a kind or background outside the rules) or a source
    name that cannot be created is a 400 for the whole batch. Otherwise 200 with one result per
    item in input order: ``{index, status: "available", asset}`` or ``{index, status:
    "rejected", code, message}``. The same uploadId with the same source and key creates
    at most one asset: a resend of a batch an earlier request already stored answers
    ``available`` again.
    """
    user_id = get_user_id(app.current_event)
    body = _asset_json_body()
    items = body.get("items") if isinstance(body, dict) else None
    if not isinstance(items, list) or not 1 <= len(items) <= ASSET_REGISTER_MAX_ITEMS:
        return _asset_error("invalid_request", 400, f"items must list 1-{ASSET_REGISTER_MAX_ITEMS} items")
    upload_ids: set = set()
    for item in items:
        if not isinstance(item, dict):
            return _asset_error("invalid_request", 400, "Each item must be an object")
        upload_id, ext = item.get("uploadId"), item.get("ext")
        if not isinstance(upload_id, str) or not _ASSET_UPLOAD_ID_RE.fullmatch(upload_id):
            return _asset_error("invalid_request", 400, "uploadId must be 32 lowercase hex digits")
        if not isinstance(ext, str) or ext.lower() not in EXTENSIONS:
            return _asset_error("invalid_request", 400, "ext must be .svg, .png, .jpg or .jpeg")
        if upload_id in upload_ids:
            return _asset_error("invalid_request", 400, "An uploadId appears twice in one batch")
        upload_ids.add(upload_id)
        try:
            check_kind(item.get("kind"))
            check_background(item.get("background"))
        except AssetRejected as rejected:
            return _asset_error(rejected.code, 400, rejected.message)
    source = body.get("source")
    try:
        reserved = _reserved_asset_sources(strict=True)
    except Exception:
        _asset_storage_error(user_id, "register_reserved")
        return _asset_error("storage_error", 503)
    try:
        check_source_name(source, reserved=reserved)
    except AssetRejected as rejected:
        return _asset_error(rejected.code, 400, rejected.message)

    results: List[Optional[Dict[str, Any]]] = [None] * len(items)
    # 1. Names and metadata, checked before they are used in a key.
    checked: List[tuple] = []
    names: set = set()
    for index, item in enumerate(items):
        try:
            key = item.get("key")
            check_asset_name(key)
            if key in names:
                raise AssetRejected("name_taken", f"'{key}' appears twice in this import")
            names.add(key)
            checked.append((index, {
                "key": key,
                "aliases": normalize_aliases(item.get("aliases"), key=key),
                "uploadId": item["uploadId"],
                "ext": item["ext"].lower(),
                "tags": normalize_tags(item.get("tags")),
                "description": normalize_description(item.get("description")),
                "kind": check_kind(item.get("kind")),
                "background": check_background(item.get("background")),
            }))
        except AssetRejected as rejected:
            results[index] = _asset_rejected(index, user_id, rejected.code, rejected.message)

    # 2. Items an earlier request already stored (same uploadId) answer available again.
    fresh: List[tuple] = []
    if checked:
        try:
            existing = user_assets.get_records(table, user_id, [(source, i["key"]) for _, i in checked])
        except Exception:
            _asset_storage_error(user_id, "register_lookup", source)
            existing = None
        for index, item in checked:
            if existing is None:
                results[index] = _asset_rejected(index, user_id, "storage_error", "The assets could not be checked; try again")
                continue
            record = existing.get((source, item["key"]))
            if record is None:
                fresh.append((index, item))
            elif record.get("uploadId") == item["uploadId"]:
                results[index] = _asset_available(index, record)
            else:
                results[index] = _asset_rejected(index, user_id, "name_taken", f"'{source}/{item['key']}' already exists")

    # 3. The per-user cap counts new items only, so a resend near the cap still succeeds.
    if fresh:
        try:
            room = max(ASSET_MAX_PER_USER - user_assets.count(table, user_id), 0)
        except Exception:
            _asset_storage_error(user_id, "register_count", source)
            room = None
        if room is None:
            for index, _ in fresh:
                results[index] = _asset_rejected(index, user_id, "storage_error", "The assets could not be counted; try again")
            fresh = []
        else:
            for index, _ in fresh[room:]:
                results[index] = _asset_rejected(
                    index, user_id, "quota_exceeded", f"At most {ASSET_MAX_PER_USER} assets per user")
            fresh = fresh[:room]

    # 4. Inspect and store the new items.
    if fresh:
        with ThreadPoolExecutor(max_workers=_ASSET_REGISTER_WORKERS) as pool:
            done = list(pool.map(lambda pair: _register_asset_item(user_id, source, *pair), fresh))
        for (index, _), result in zip(fresh, done):
            results[index] = result

    # Staging objects of items rejected before step 4 go only now, after the pool has
    # finished. Items answered available in step 2 are left to the request that stored them.
    processed = {index for index, _ in fresh}
    for index, item in enumerate(items):
        result = results[index]
        if index not in processed and result is not None and result["status"] == "rejected":
            _delete_asset_staging(user_id, item["uploadId"], item["ext"].lower())
    return {"results": results}


@app.patch("/assets/items/<source>/<key>")
def patch_asset(source: str, key: str) -> Any:
    """Change an asset of the caller's source: its reference key, tags, description, kind, background.

    Body: ``{"key"?, "tags"?, "description"?, "kind"?, "background"?}`` (at least one; ``""``
    removes ``kind`` / ``background``). Answers ``{"asset": AssetView}``.
    """
    user_id = get_user_id(app.current_event)
    source, key = unquote(source), unquote(key)
    body = _asset_json_body()
    fields = ("key", "tags", "description", "kind", "background")
    if not isinstance(body, dict) or not any(body.get(k) is not None for k in fields):
        return _asset_error("invalid_request", 400, "Give key, tags, description, kind or background")
    try:
        refused = _asset_target_error(user_id, source, key)
        if refused is not None:
            return refused
    except Exception:
        _asset_storage_error(user_id, "patch_lookup", source)
        return _asset_error("storage_error", 500)
    try:
        new_key = body.get("key")
        if new_key is not None:
            check_asset_name(new_key)
        tags = normalize_tags(body["tags"]) if body.get("tags") is not None else None
        description = normalize_description(body["description"]) if body.get("description") is not None else None
        kind = body.get("kind")
        background = body.get("background")
        if kind is not None:
            kind = check_kind(kind) or ""
        if background is not None:
            background = check_background(background) or ""
    except AssetRejected as rejected:
        return _asset_error(rejected.code, 400, rejected.message)
    try:
        current, record = key, None
        if new_key is not None and new_key != key:
            record = user_assets.rename(table, user_id, source, key, new_key, now=now_iso())
            current = new_key
        if record is None or any(v is not None for v in (tags, description, kind, background)):
            record = user_assets.update(table, user_id, source, current, tags=tags, description=description,
                                        kind=kind, background=background, now=now_iso())
    except user_assets.AssetNotFound:
        return _asset_error("not_found", 404, f"'{source}/{key}' does not exist")
    except user_assets.AssetNameTaken:
        return _asset_error("name_taken", 409, f"'{source}/{new_key}' already exists")
    except Exception:
        _asset_storage_error(user_id, "patch", source)
        return _asset_error("storage_error", 500)
    return {"asset": _user_asset_view(record)}


@app.delete("/assets/items/<source>/<key>")
def delete_asset(source: str, key: str) -> Any:
    """Delete one asset of the caller's source: ``{deleted: "source/key", sourceEmptied}``."""
    user_id = get_user_id(app.current_event)
    source, key = unquote(source), unquote(key)
    try:
        refused = _asset_target_error(user_id, source, key)
        if refused is not None:
            return refused
        emptied = user_assets.delete(s3_client, BUCKET_NAME, table, user_id, source, key)
    except user_assets.AssetNotFound:
        return _asset_error("not_found", 404, f"'{source}/{key}' does not exist")
    except Exception:
        _asset_storage_error(user_id, "delete", source)
        return _asset_error("storage_error", 500)
    logger.info("asset_deleted", extra={"user_id": user_id, "source": source, "count": 1})
    return {"deleted": f"{source}/{key}", "sourceEmptied": emptied}


@app.delete("/assets/sources/<source>")
def delete_asset_source(source: str) -> Any:
    """Delete one of the caller's sources with every asset in it: ``{deleted: source, count}``."""
    user_id = get_user_id(app.current_event)
    source = unquote(source)
    try:
        refused = _asset_target_error(user_id, source)
        if refused is not None:
            return refused
        deleted = user_assets.delete_source(s3_client, BUCKET_NAME, table, user_id, source)
    except user_assets.AssetNotFound:
        return _asset_error("not_found", 404, f"Source '{source}' does not exist")
    except Exception:
        _asset_storage_error(user_id, "delete_source", source)
        return _asset_error("storage_error", 500)
    logger.info("asset_source_deleted", extra={"user_id": user_id, "source": source, "count": deleted})
    return {"deleted": source, "count": deleted}


@app.post("/assets/sources/enable")
def enable_asset_source() -> Any:
    """Enable or disable a source (built-in or own) for search. Body: ``{"source", "enabled": bool}``."""
    user_id = get_user_id(app.current_event)
    body = _asset_json_body()
    source = body.get("source") if isinstance(body, dict) else None
    enabled = body.get("enabled") if isinstance(body, dict) else None
    if not isinstance(source, str) or not 1 <= len(source) <= ASSET_QUERY_MAX_LENGTH or not isinstance(enabled, bool):
        return _asset_error("invalid_request", 400, "source and enabled are required")
    try:
        entries, _ = _builtin_asset_catalog()
        entries = layers.drop_hidden_assets(entries, _asset_policy())
        exists = any(e.get("_source") == source for e in entries) or user_assets.count(table, user_id, source) > 0
    except Exception:
        _asset_storage_error(user_id, "enable_lookup", source)
        return _asset_error("storage_error", 500)
    if not exists:
        return _asset_error("not_found", 404, f"Source '{source}' does not exist")
    try:
        disabled = user_assets.set_enabled(table, user_id, source, enabled)
    except user_library.HiddenConflict:
        return _asset_error("busy", 409, "The disabled sources changed at the same time; try again")
    except Exception:
        _asset_storage_error(user_id, "enable", source)
        return _asset_error("storage_error", 500)
    return {"disabled": disabled}


# ---------------------------------------------------------------------------
# Organisation pack
# ---------------------------------------------------------------------------


@app.get("/org-pack")
def get_org_pack() -> Any:
    """The organisation pack: ``{pack, defaults, themes}`` (the same for every signed-in user).

    ``pack`` is None when no pack is deployed; 503 when the pack could not be read and
    none was read before.
    """
    from sdpm.knowledge.orgpack.view import org_view

    get_user_id(app.current_event)
    if not RESOURCE_BUCKET:
        return org_view(None)
    try:
        layer = org_pack.current(s3_client, RESOURCE_BUCKET, strict=True)
    except org_pack.OrgPackUnavailable:
        logger.error("org pack unavailable for GET /org-pack")
        return _ORG_PACK_UNAVAILABLE
    return org_view(layer)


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
