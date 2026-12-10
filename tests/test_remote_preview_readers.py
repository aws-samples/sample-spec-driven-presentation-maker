# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Readers of a deck's previews and builds, while a build replaces them.

get_preview lists the preview keys and then downloads them; a newer build's job can
delete a listed key in between. run_python hands its previews to a background job
that get_preview waits for. The Web UI's no-notes download reads the recorded build.
The remote cases run the real run_python and get_preview over the dict-backed S3 of
``test_remote_pptx_build_rev``; interleavings are forced inline (no threads, no sleeps).
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from botocore.exceptions import ClientError

from shared.artifact_keys import build_slide_key_map
from shared.authz import AccessDecision
from test_api_html_routes import PPTX_KEY, _FakeS3, _pptx_with_notes, _setup, index  # noqa: F401 - index is a fixture
from test_remote_pptx_build_rev import remote_server, rig  # noqa: F401 - rig is a fixture


@pytest.fixture(autouse=True)
def _fresh_preview_state(monkeypatch):
    monkeypatch.setattr(remote_server, "_unrefreshed_previews", {})
    monkeypatch.setattr(remote_server, "_pending_previews", {})


class NoSuchKey(ClientError):
    def __init__(self, key: str):
        super().__init__({"Error": {"Code": "NoSuchKey", "Message": key}}, "GetObject")


def _with_s3_errors(storage) -> None:
    """Missing objects raise S3's NoSuchKey, as AwsStorage's client does."""
    storage._s3.exceptions = SimpleNamespace(NoSuchKey=NoSuchKey)
    objects = storage.objects

    def download(key):
        if key not in objects:
            raise NoSuchKey(key)
        return objects[key]

    storage.download_file_from_pptx_bucket = download


def _body_preview(storage) -> str:
    return build_slide_key_map(storage.list_files("previews/d1/", storage.pptx_bucket))["body"]


def _texts(out: list) -> list[str]:
    return [item for item in out if isinstance(item, str)]


def test_get_preview_reads_the_newer_preview_when_a_build_deletes_the_listed_one(rig):  # noqa: F811
    storage, run_python, *_ = rig
    _with_s3_errors(storage)
    run_python("A", "A")
    listed = _body_preview(storage)
    real_download = storage.download_file_from_pptx_bucket

    def download(key):
        if key == listed:  # a newer build's job uploads its preview and deletes this one
            storage.download_file_from_pptx_bucket = real_download
            newer = listed.replace("_", "_9", 1)
            storage.objects[newer] = storage.objects.pop(listed)
        return real_download(key)

    storage.download_file_from_pptx_bucket = download
    out = remote_server.get_preview(deck_id="d1", slugs=["body"])
    assert _texts(out) == ["Slide body"]


def test_get_preview_warns_when_the_last_run_python_could_not_refresh_a_preview(rig):  # noqa: F811
    storage, run_python, *_ = rig
    _with_s3_errors(storage)
    run_python("A", "A")
    old = _body_preview(storage)
    real_upload = storage.upload_file

    def upload(key, data, content_type=""):
        if key.startswith("previews/d1/body_"):
            raise RuntimeError("S3 unavailable")
        return real_upload(key, data, content_type)

    storage.upload_file = upload
    run_python("B", "B")
    storage.upload_file = real_upload
    assert _body_preview(storage) == old  # still A's image
    texts = _texts(remote_server.get_preview(deck_id="d1", slugs=["body"]))
    assert "Slide body" in texts
    assert any("body" in t and "earlier build" in t for t in texts if t != "Slide body")

    run_python("C", "C")  # the next build refreshes it: no warning
    assert _texts(remote_server.get_preview(deck_id="d1", slugs=["body"])) == ["Slide body"]


def test_failed_preview_thread_start_leaves_nothing_to_wait_for(rig, monkeypatch):  # noqa: F811
    storage, run_python, *_ = rig
    import tools.generate as gen_mod

    workspaces: list = []
    real_prepare = gen_mod._prepare_workspace

    def prepare(*a, **k):
        out = real_prepare(*a, **k)
        workspaces.append(out[0])
        return out

    def refuse(target, *, name):
        raise RuntimeError("can't start new thread")

    monkeypatch.setattr(gen_mod, "_prepare_workspace", prepare)
    monkeypatch.setattr(remote_server, "_run_in_background", refuse)
    run_python("A", "A")
    assert "d1" not in remote_server._pending_previews
    assert workspaces and not any(w.exists() for w in workspaces)


# --- api/index.py ------------------------------------------------------------


class _PagedS3:
    """S3 that answers 1000 keys per ListObjectsV2 call, as S3 does."""

    def __init__(self, keys: list[str]):
        self.keys = sorted(keys)

    def _page(self, prefix: str, start: int) -> dict:
        match = [k for k in self.keys if k.startswith(prefix)]
        page = {"Contents": [{"Key": k} for k in match[start:start + 1000]]}
        page["IsTruncated"] = len(match) > start + 1000
        return page

    def list_objects_v2(self, Bucket, Prefix, **_):  # noqa: N803
        return self._page(Prefix, 0)

    def get_paginator(self, op):
        assert op == "list_objects_v2"
        s3 = self

        class _P:
            def paginate(self, Bucket, Prefix):  # noqa: N803
                start = 0
                while True:
                    page = s3._page(Prefix, start)
                    yield page
                    if not page["IsTruncated"]:
                        return
                    start += 1000

        return _P()


def test_api_lists_every_key_past_one_page(monkeypatch, index):  # noqa: F811
    # 1200 older previews of other slides, then the newest of "zz" past the first page
    keys = [f"previews/d1/s{i:04d}_100.webp" for i in range(1200)] + ["previews/d1/zz_200.webp"]
    keys += [f"decks/d1/slides/s{i:04d}.json" for i in range(1200)]
    monkeypatch.setattr(index, "s3_client", _PagedS3(keys))
    assert "previews/d1/zz_200.webp" in index._list_preview_keys("d1")
    assert len(index._slide_slugs("d1")) == 1200
    assert len(index._kb_vector_keys("d1")) == 2400


class _S3Errors(_FakeS3):
    """Missing objects raise S3's NoSuchKey, as boto3 does."""

    def get_object(self, Bucket, Key):  # noqa: N803
        if Key not in self.objects:
            raise NoSuchKey(Key)
        return super().get_object(Bucket, Key)


def test_no_notes_download_follows_a_rebuild_that_deleted_the_read_build(monkeypatch, index):  # noqa: F811
    newer = "pptx/d1/1c1e6c3e-7f6b-4c4c-9a39-1d0f8f5f0a12.pptx"
    _setup(monkeypatch, index, query={"notes": "without"})
    s3 = _S3Errors({newer: _pptx_with_notes()})
    monkeypatch.setattr(index, "s3_client", s3)
    reads = iter([PPTX_KEY])  # the first read is before the rebuild recorded its build

    def authorize(user_id, deck_id, action, table):
        key = next(reads, newer)
        return AccessDecision(allowed=True, role="owner", deck={"deckId": "d1", "name": "Q", "pptxS3Key": key})

    monkeypatch.setattr(index, "authorize", authorize)
    result = index.get_deck_pptx("d1")
    assert result["url"] == f"https://app-origin.example/{newer[:-5]}.nonotes.pptx"
