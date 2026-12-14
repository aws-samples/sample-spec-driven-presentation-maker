# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Prompt presets saved from the Web UI — validation and S3 access for the API Lambda.

A preset is ``{"title", "description", "body"}`` stored as UTF-8 JSON at
``user-prompts/{user_id}/{id}.json``; the id lives only in the key. Pure functions
(the S3 client is passed in), like shared/user_library.py.

The limits and the id pattern are mirrored in web-ui/src/lib/promptPresets.ts (the local
routes and the page's form); tests/test_prompt_preset_limits.py fails when they drift.
"""

import json
import logging
import re
import uuid
from concurrent.futures import ThreadPoolExecutor
from typing import Any

TITLE_MAX = 100
DESCRIPTION_MAX = 300
BODY_MAX = 5000
COUNT_MAX = 50
PROMPT_ID_RE = re.compile(r"^[0-9a-f]{32}$")

_FIELDS = ("title", "description", "body")
_logger = logging.getLogger(__name__)


def new_prompt_id() -> str:
    return uuid.uuid4().hex


def is_prompt_id(value: object) -> bool:
    return isinstance(value, str) and PROMPT_ID_RE.match(value) is not None


def user_prompts_prefix(user_id: str) -> str:
    """S3 prefix of a user's prompt presets in the pptx bucket."""
    return f"user-prompts/{user_id}/"


def user_prompt_key(user_id: str, prompt_id: str) -> str:
    """S3 key of one prompt preset."""
    return f"{user_prompts_prefix(user_id)}{prompt_id}.json"


def preset_from_body(body: dict) -> tuple[dict | None, str | None]:
    """The normalized preset, or the reason the request is refused.

    A missing field counts as an empty string (so a missing description is fine and a
    missing title or body is "required"). Title and description are trimmed; the body is
    stored as sent, and refused only when it is blank. Lengths count code points, the
    same as ``[...s].length`` on the TypeScript side.
    """
    values = {field: body.get(field, "") for field in _FIELDS}
    if not all(isinstance(value, str) for value in values.values()):
        return None, "title, description and body must be strings"
    if any("\0" in value for value in values.values()):
        return None, "title, description and body must not contain NUL characters"
    title = values["title"].strip()
    description = values["description"].strip()
    text = values["body"]
    if not title:
        return None, "title is required"
    if len(title) > TITLE_MAX:
        return None, f"title is longer than {TITLE_MAX} characters"
    if len(description) > DESCRIPTION_MAX:
        return None, f"description is longer than {DESCRIPTION_MAX} characters"
    if not text.strip():
        return None, "body is required"
    if len(text) > BODY_MAX:
        return None, f"body is longer than {BODY_MAX} characters"
    return {"title": title, "description": description, "body": text}, None


def encode_preset(preset: dict) -> bytes:
    return json.dumps(preset, ensure_ascii=False).encode("utf-8")


def _prompt_keys(s3: Any, bucket: str, user_id: str) -> list[tuple[str, str]]:
    """``(key, id)`` of every stored preset of the user, in key order."""
    prefix = user_prompts_prefix(user_id)
    found: list[tuple[str, str]] = []
    for page in s3.get_paginator("list_objects_v2").paginate(Bucket=bucket, Prefix=prefix):
        for obj in page.get("Contents", []):
            key = obj["Key"]
            name = key.removeprefix(prefix)
            if name.endswith(".json") and is_prompt_id(name.removesuffix(".json")):
                found.append((key, name.removesuffix(".json")))
    return sorted(found)


def _read(s3: Any, bucket: str, key: str, prompt_id: str) -> dict | None:
    try:
        data = json.loads(s3.get_object(Bucket=bucket, Key=key)["Body"].read().decode("utf-8"))
    except Exception:  # noqa: BLE001 — an unreadable preset is left out, not fatal to the list
        _logger.warning("Skipping unreadable prompt preset %s", key)
        return None
    if not isinstance(data, dict) or not all(isinstance(data.get(field), str) for field in _FIELDS):
        _logger.warning("Skipping malformed prompt preset %s", key)
        return None
    return {"id": prompt_id, **{field: data[field] for field in _FIELDS}}


def list_user_prompts(s3: Any, bucket: str, user_id: str) -> list[dict]:
    """The user's presets as ``[{id, title, description, body}]`` in key order."""
    keys = _prompt_keys(s3, bucket, user_id)
    if not keys:
        return []
    with ThreadPoolExecutor(max_workers=8) as pool:
        read = list(pool.map(lambda entry: _read(s3, bucket, *entry), keys))
    return [preset for preset in read if preset is not None]


def count_user_prompts(s3: Any, bucket: str, user_id: str) -> int:
    """How many presets the user has stored (keys that match the id pattern)."""
    return len(_prompt_keys(s3, bucket, user_id))
