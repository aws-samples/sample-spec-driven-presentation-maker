# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Remote PPTX artifacts follow the newest committed slides, whatever order builds finish in.

Every build takes a per-deck revision before it reads the workspace, keys its previews,
compose payloads and thumbnail with it, and points the deck record at its PPTX and
thumbnail only while its revision is above the recorded one. These tests run the real
run_python / generate_pptx / WebP job and the real ``AwsStorage`` record code over a
dict-backed S3 and a small in-memory DynamoDB table. Interleavings are forced by
running one call inside another at a chosen point (no threads, no sleeps).
"""

from __future__ import annotations

import importlib.util
import json
import os
import re
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from botocore.exceptions import ClientError, ReadTimeoutError

import fake_libreoffice

_ROOT = Path(__file__).resolve().parent.parent
_TEMPLATE = _ROOT / "sdpm" / "templates" / "blank-dark.pptx"

os.environ.setdefault("DECKS_TABLE", "test-table")
os.environ.setdefault("PPTX_BUCKET", "test-pptx")
os.environ.setdefault("RESOURCE_BUCKET", "test-resource")

_spec = importlib.util.spec_from_file_location("remote_server_build_rev", _ROOT / "servers" / "remote" / "server.py")
remote_server = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(remote_server)

import server_utils  # noqa: E402  (servers/remote, on sys.path via server.py)
import tools.generate as gen_mod  # noqa: E402
from shared.artifact_keys import COMPOSE_DEFS, build_slide_key_map, latest_compose_keys  # noqa: E402
from storage.aws import AwsStorage  # noqa: E402

OUTLINE = "# Deck\n\n- [cover] Cover\n- [body] Body\n"
SLIDES = {
    "cover": {"layout": "Title Slide", "title": "Hello", "elements": []},
    "body": {"layout": "Title Only", "title": "Body v0", "elements": []},
}
OLD_THUMB = "previews/d1/thumbnail_100.webp"


class _Table:
    """In-memory DynamoDB table for the deck item: the update shapes AwsStorage sends.

    ``intercept(pred, fn)``: the next update_item whose kwargs match ``pred`` calls
    ``fn(kwargs, apply)`` instead, so a test can apply it and then lose the response.
    """

    def __init__(self, item: dict):
        self.item: dict | None = item
        self._intercepts: list = []

    def intercept(self, pred, fn) -> None:
        self._intercepts.append((pred, fn))

    def get_item(self, Key, **_):  # noqa: N803
        return {"Item": dict(self.item)} if self.item else {}

    def update_item(self, **kw):
        for i, (pred, fn) in enumerate(self._intercepts):
            if pred(kw):
                del self._intercepts[i]
                return fn(kw, self._apply)
        return self._apply(kw)

    def _apply(self, kw: dict) -> dict:
        names = kw.get("ExpressionAttributeNames", {})
        vals = kw.get("ExpressionAttributeValues", {})
        cond = kw.get("ConditionExpression")
        if cond:
            ok = self.item is not None
            if ok and "#rev" in cond:
                cur = self.item.get(names["#rev"])
                ok = cur is None or cur < vals[":rev"]
            if not ok:
                wire = {k: ({"N": str(v)} if isinstance(v, int) else {"S": str(v)}) for k, v in (self.item or {}).items()}
                raise ClientError({"Error": {"Code": "ConditionalCheckFailedException"}, "Item": wire}, "UpdateItem")
        if self.item is None:
            self.item = dict(kw["Key"])
        expr = kw["UpdateExpression"]
        m = re.fullmatch(r"SET (\w+) = if_not_exists\(\1, :now\) \+ :one", expr)
        if m:
            self.item[m.group(1)] = self.item.get(m.group(1), vals[":now"]) + vals[":one"]
            return {"Attributes": {m.group(1): self.item[m.group(1)]}}
        set_part, _, remove_part = expr.partition("REMOVE ")
        old = {}
        for assign in filter(None, set_part.removeprefix("SET ").strip().split(", ")):
            name, val = assign.split(" = ")
            name = names.get(name, name)
            old[name] = self.item.get(name)
            self.item[name] = vals[val]
        for name in filter(None, remove_part.strip().split(", ")):
            old[name] = self.item.pop(name, None)
        return {"Attributes": {k: v for k, v in old.items() if v is not None}}


class _S3:
    def __init__(self, storage: "_Storage"):
        self.storage = storage

    def delete_object(self, Bucket, Key):  # noqa: N803
        self.storage.objects.pop(Key, None)


class _Storage:
    """S3 as dicts; the deck record through the real AwsStorage over ``_Table``.
    ``origin[key]`` is the call (``writer``) that uploaded the object."""

    pptx_bucket = "test-pptx"

    def __init__(self):
        self.objects: dict[str, bytes] = {OLD_THUMB: b"old"}
        self.origin: dict[str, str] = {}
        self.writer = "?"
        self.resource = {"templates/blank-dark.pptx": _TEMPLATE.read_bytes()}
        self.table = _Table({
            "PK": "USER#user1", "SK": "DECK#d1", "deckId": "d1", "name": "Deck",
            "pptxS3Key": "pptx/d1/old.pptx", "thumbnailS3Key": OLD_THUMB,
        })
        self.aws = AwsStorage(self.table, object(), self.pptx_bucket, "res")
        self._s3 = _S3(self)
        self.objects["decks/d1/deck.json"] = json.dumps({"template": "", "defaultTextColor": "#FFFFFF"}).encode()
        self.objects["decks/d1/specs/outline.md"] = OUTLINE.encode()
        for slug, data in SLIDES.items():
            self.objects[f"decks/d1/slides/{slug}.json"] = json.dumps(data).encode()

    @property
    def record(self) -> dict:
        return self.table.item

    def get_deck(self, deck_id, user_id):
        return self.aws.get_deck(deck_id, user_id)

    def update_deck(self, **kw):
        return self.aws.update_deck(**kw)

    def next_build_rev(self, deck_id, user_id):
        return self.aws.next_build_rev(deck_id, user_id)

    def get_deck_json(self, deck_id):
        return json.loads(self.objects[f"decks/{deck_id}/deck.json"])

    def list_files(self, prefix, bucket=""):
        source = self.objects if bucket == self.pptx_bucket else self.resource
        return sorted(k for k in source if k.startswith(prefix))

    def download_file_from_pptx_bucket(self, key):
        if key not in self.objects:
            raise FileNotFoundError(key)
        return self.objects[key]

    def download_file(self, key):
        return self.resource[key]

    def upload_file(self, key, data, content_type=""):
        self.objects[key] = data
        self.origin[key] = self.writer

    def presign_url(self, key, expires=3600):
        return f"https://example/{key}"

    def list_templates(self):
        return [{"name": "blank-dark", "s3Key": "templates/blank-dark.pptx"}]

    def get_user_template_metadata(self, user_id, name):
        return None

    def list_user_templates(self, user_id):
        return []

    # organisation pack: none
    def org_layer(self, strict=False):
        return None

    def list_org_templates(self):
        return []

    def as_writer(self, name, fn):
        prev, self.writer = self.writer, name
        try:
            return fn()
        finally:
            self.writer = prev


class _FrozenClock:
    """``time`` with ``time()`` stuck on one second (two calls in the same second)."""

    def __getattr__(self, name):
        return getattr(time, name)

    def time(self):
        return 1_800_000_000.0


@pytest.fixture()
def rig(monkeypatch):
    import sdpm.knowledge.assets as assets_mod

    for name in ("ASSETS_DIR", "ICON_DIR", "ICON_LOCAL_DIR", "_manifest_cache"):
        monkeypatch.setattr(assets_mod, name, getattr(assets_mod, name))
    fake_libreoffice.install(monkeypatch)
    storage = _Storage()
    monkeypatch.setattr(remote_server, "_storage", storage)
    monkeypatch.setattr(remote_server, "_check_deck_access", lambda *a, **k: None)
    monkeypatch.setattr(remote_server, "_get_user_id", lambda: "user1")
    monkeypatch.setattr(remote_server, "_run_in_background", lambda target, *, name: target())

    after_snapshot: list = []  # callbacks run right after the next workspace snapshot
    real_prepare = gen_mod._prepare_workspace

    def prepare(*a, **k):
        out = real_prepare(*a, **k)
        while after_snapshot:
            after_snapshot.pop(0)()
        return out

    monkeypatch.setattr(gen_mod, "_prepare_workspace", prepare)

    jobs: list = []  # WebP background jobs, run by the test when it chooses

    class _Thread:
        def __init__(self, target, args=(), kwargs=None, **_):
            self.job = (target, args, kwargs or {})

        def start(self):
            jobs.append(self.job)

    monkeypatch.setattr(server_utils, "threading", SimpleNamespace(Thread=_Thread))

    def run_python(name: str, body_title: str) -> dict:
        def fake_execute(code, storage, region, deck_id=None, persist_writes=True):
            body = {**SLIDES["body"], "title": body_title}
            storage.objects[f"decks/{deck_id}/slides/body.json"] = json.dumps(body).encode()
            return "ok", [], [], ["slides/body.json"], []

        def call():
            monkeypatch.setattr(remote_server.sandbox_mod, "execute_in_sandbox", fake_execute)
            return json.loads(remote_server.run_python(purpose="t", code="print(1)", deck_id="d1"))

        return storage.as_writer(name, call)

    def generate(name: str) -> dict:
        return storage.as_writer(name, lambda: gen_mod.generate_pptx("d1", "user1", storage))

    def run_job(name: str, job) -> None:
        target, args, kwargs = job
        storage.as_writer(name, lambda: target(*args, **kwargs))

    return storage, run_python, generate, after_snapshot, jobs, run_job


def _latest_preview_origin(storage: _Storage, slug: str) -> str:
    key = build_slide_key_map(storage.list_files("previews/d1/", storage.pptx_bucket))[slug]
    return storage.origin.get(key, "?")


def _older_run_python_records_last(rig) -> _Storage:
    """A's run_python snapshots body "A"; B commits body "B" and finishes; then A builds and records."""
    storage, run_python, _generate, after_snapshot, _jobs, _run_job = rig
    after_snapshot.append(lambda: run_python("B", "B"))
    run_python("A", "A")
    return storage


def test_older_run_python_build_does_not_replace_or_delete_the_newer_pptx(rig):
    storage = _older_run_python_records_last(rig)
    pptx_key = storage.record["pptxS3Key"]
    assert storage.origin.get(pptx_key) == "B"
    assert pptx_key in storage.objects
    assert not [k for k in storage.objects if storage.origin.get(k) == "A" and k.endswith(".pptx")]  # A cleaned up


def test_same_second_run_python_previews_and_compose_follow_the_newer_snapshot(rig, monkeypatch):
    monkeypatch.setattr(remote_server, "time", _FrozenClock())
    storage = _older_run_python_records_last(rig)
    assert _latest_preview_origin(storage, "body") == "B"
    compose = latest_compose_keys(storage.list_files("decks/d1/compose/", storage.pptx_bucket), "decks/d1/compose/")
    assert storage.origin[compose["body"]] == "B"
    assert storage.origin[compose[COMPOSE_DEFS]] == "B"


def test_webp_job_of_an_older_snapshot_keeps_the_newer_run_python_preview(rig):
    storage, run_python, generate, after_snapshot, jobs, run_job = rig
    after_snapshot.append(lambda: run_python("B", "B"))  # commits and renders during G's build
    generate("G")
    run_job("G", jobs.pop())
    assert _latest_preview_origin(storage, "body") == "B"
    assert storage.origin.get(storage.record["pptxS3Key"]) == "B"


def test_failed_thumbnail_record_keeps_the_recorded_thumbnail(rig):
    storage, _run_python, generate, _after, jobs, run_job = rig

    def fail(kw, apply):
        raise RuntimeError("DynamoDB down")

    storage.table.intercept(lambda kw: ":thumbnailS3Key" in kw.get("ExpressionAttributeValues", {}), fail)
    generate("G")
    run_job("G", jobs.pop())
    assert storage.record["thumbnailS3Key"] == OLD_THUMB
    assert OLD_THUMB in storage.objects


def test_older_webp_job_finishing_last_keeps_the_newer_thumbnail(rig):
    storage, _run_python, generate, _after, jobs, run_job = rig
    generate("G1")
    generate("G2")
    job1, job2 = jobs
    run_job("G2", job2)
    run_job("G1", job1)
    thumb = storage.record["thumbnailS3Key"]
    assert storage.origin.get(thumb) == "G2"
    assert thumb in storage.objects
    assert OLD_THUMB not in storage.objects


def _pptx_update(kw: dict) -> bool:
    return ":pptxS3Key" in kw.get("ExpressionAttributeValues", {})


def test_retried_pptx_record_after_a_newer_build_does_not_point_at_a_deleted_build(rig):
    """A's update is applied but its response is lost; B builds and records; botocore re-sends A's update."""
    storage, run_python, *_ = rig

    def lose_response(kw, apply):
        apply(kw)
        run_python("B", "B")
        return apply(kw)  # the retry

    storage.table.intercept(_pptx_update, lose_response)
    run_python("A", "A")
    pptx_key = storage.record["pptxS3Key"]
    assert pptx_key in storage.objects
    assert storage.origin[pptx_key] == "B"


def test_retried_pptx_record_alone_counts_as_published(rig):
    storage, run_python, *_ = rig

    def lose_response(kw, apply):
        apply(kw)
        return apply(kw)

    storage.table.intercept(_pptx_update, lose_response)
    out = run_python("A", "A")
    assert "pptx_error" not in out
    assert storage.origin[storage.record["pptxS3Key"]] == "A"
    assert storage.record["pptxS3Key"] in storage.objects


def test_applied_pptx_record_with_a_timed_out_response_keeps_the_build(rig):
    storage, run_python, *_ = rig

    def time_out(kw, apply):
        apply(kw)
        raise ReadTimeoutError(endpoint_url="https://dynamodb")

    storage.table.intercept(_pptx_update, time_out)
    out = run_python("A", "A")
    assert "pptx_error" in out
    assert storage.record["pptxS3Key"] in storage.objects
