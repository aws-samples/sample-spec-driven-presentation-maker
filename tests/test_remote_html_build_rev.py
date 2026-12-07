# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Remote HTML artifacts follow the newest committed slides, whatever order builds finish in.

Every HTML build takes the deck's build revision (``Storage.next_build_rev``) before it
reads the workspace, keys its previews with it, and points the record at its output
only while its revision is above the recorded ``htmlRev``. These tests run the real
``refresh_html_deck`` / ``finalize_html_deck`` and the real ``AwsStorage`` record code
over dict-backed S3 and the in-memory DynamoDB table of the PPTX tests. Interleavings
are forced at chosen points: one build runs inside another's hook, or (when both must
stay open) on a thread that waits on events. No sleeps.
"""

from __future__ import annotations

import threading

import pytest
from botocore.exceptions import ReadTimeoutError
from test_remote_html import _PREVIEW_KEY, SLIDES, FakeStorage, _seed_html_deck
from test_remote_html import cache_root  # noqa: F401 - fixture
from test_remote_pptx_build_rev import _Table

from shared.artifact_keys import build_html_preview_key_map, preview_prefix
from storage.aws import AwsStorage
from tools import html_deck

_THREE = "# Remote deck\n\n## S\n" + "".join(
    f"- [{slug}] {slug}\n  - body: b\n  - visual: v\n  - evidence: e\n" for slug in ("cover", "body", "extra")
)


def _slide(title: str) -> bytes:
    return f'<section data-layout="Title Only"><h1 data-ph="title">{title}</h1><p>Point</p></section>'.encode()


class _Storage(FakeStorage):
    """test_remote_html's S3 fake; the deck record through the real AwsStorage over
    ``_Table``. ``origin[key]`` is the build (``writer``) that uploaded it; builds hand
    over at fixed points, so one attribute names the one running."""

    def __init__(self):
        self.table = _Table({"PK": "USER#user1", "SK": "DECK#d1"})
        self.aws = AwsStorage(self.table, object(), self.pptx_bucket, "res")
        self.origin: dict[str, str] = {}
        self.writer = "?"
        super().__init__()

    @property
    def record(self) -> dict:
        return self.table.item

    @record.setter
    def record(self, value: dict) -> None:
        self.table.item = {"PK": "USER#user1", "SK": "DECK#d1", **value}

    def get_deck(self, deck_id, user_id):
        return self.aws.get_deck(deck_id, user_id)

    def update_deck(self, deck_id, user_id, updates, *, rev_attr="", rev=0):
        return self.aws.update_deck(deck_id, user_id, updates, rev_attr=rev_attr, rev=rev)

    def next_build_rev(self, deck_id, user_id):
        return self.aws.next_build_rev(deck_id, user_id)

    def upload_file(self, key, data, content_type="", tagging=""):
        super().upload_file(key, data, content_type, tagging)
        self.origin[key] = self.writer

    def as_writer(self, name, fn):
        prev, self.writer = self.writer, name
        try:
            return fn()
        finally:
            self.writer = prev

    def latest_preview(self, slug: str) -> str:
        return build_html_preview_key_map(self.list_files(preview_prefix("d1"), self.pptx_bucket))[slug]


@pytest.fixture()
def rig(tmp_path, cache_root, monkeypatch):  # noqa: F811 - fixture
    storage = _Storage()
    _seed_html_deck(storage, tmp_path)
    hooks = {"after_snapshot": [], "before_publish": []}

    def hooked(name, real):
        def wrapper(*a, **k):
            if name == "before_publish":
                while hooks[name]:
                    hooks[name].pop(0)()
            out = real(*a, **k)
            if name == "after_snapshot":
                while hooks[name]:
                    hooks[name].pop(0)()
            return out
        return wrapper

    monkeypatch.setattr(html_deck, "prepare_html_workspace", hooked("after_snapshot", html_deck.prepare_html_workspace))
    monkeypatch.setattr(html_deck, "_publish", hooked("before_publish", html_deck._publish))

    def refresh(name: str, slug: str, title: str, *, outline: str | None = None) -> dict:
        """One run_python of composer ``name``: its write-back, then the HTML refresh."""
        def call():
            changed = [f"slides/{slug}.html"]
            storage.objects[f"decks/d1/slides/{slug}.html"] = _slide(title)
            if outline is not None:
                storage.objects["decks/d1/specs/outline.md"] = outline.encode()
                changed.append("specs/outline.md")
            return html_deck.refresh_html_deck("d1", "user1", storage, changed, None)
        return storage.as_writer(name, call)

    return storage, refresh, hooks


def _assert_record_is_live_and_from(storage: _Storage, name: str) -> None:
    for attr in ("htmlS3Key", "thumbnailS3Key"):
        key = storage.record[attr]
        assert key in storage.objects, f"{attr} names a deleted object"
        assert storage.origin[key] == name, attr


def test_refresh_of_an_older_snapshot_finishing_last_keeps_the_newer_preview(rig):
    """A snapshots cover "A"; B writes cover "B" and refreshes; then A lists, uploads and publishes."""
    storage, refresh, hooks = rig
    hooks["after_snapshot"].append(lambda: refresh("B", "cover", "B"))
    refresh("A", "cover", "A")

    assert storage.origin[storage.latest_preview("cover")] == "B"
    _assert_record_is_live_and_from(storage, "B")


def test_older_build_publishing_last_does_not_record_its_output_or_a_deleted_thumbnail(rig):
    """A uploads its previews; B builds and publishes before A's publish."""
    storage, refresh, hooks = rig
    hooks["before_publish"].append(lambda: refresh("B", "cover", "B"))
    refresh("A", "cover", "A")

    _assert_record_is_live_and_from(storage, "B")
    assert not [k for k, who in storage.origin.items() if who == "A" and k in storage.objects]  # A cleaned up


def test_refresh_of_an_older_snapshot_keeps_the_preview_of_a_slide_created_meanwhile(rig):
    storage, refresh, hooks = rig
    hooks["after_snapshot"].append(lambda: refresh("B", "extra", "New", outline=_THREE))
    refresh("A", "body", "A")

    assert storage.origin[storage.latest_preview("extra")] == "B"
    assert storage.record["slideCount"] == 3


def test_older_build_publishing_first_keeps_the_preview_of_a_slide_a_newer_build_uploaded(rig):
    """A snapshots; B creates extra, takes a higher rev and uploads its previews; A finishes
    (lists B's previews, publishes, cleans up); then B publishes."""
    storage, refresh, hooks = rig
    b_uploaded, a_done = threading.Event(), threading.Event()
    errors: list = []

    def b_waits_before_publish():
        b_uploaded.set()
        assert a_done.wait(30)
        storage.writer = "B"

    def run_b():
        try:
            hooks["before_publish"].append(b_waits_before_publish)
            refresh("B", "extra", "New", outline=_THREE)
        except Exception as e:  # surfaced below
            errors.append(e)
            b_uploaded.set()

    b = threading.Thread(target=run_b)

    def start_b():
        b.start()
        assert b_uploaded.wait(30)
        storage.writer = "A"

    hooks["after_snapshot"].append(start_b)
    refresh("A", "body", "A")
    a_done.set()
    b.join(30)

    assert not errors and not b.is_alive()
    assert storage.origin[storage.latest_preview("extra")] == "B"
    _assert_record_is_live_and_from(storage, "B")


def test_thumbnail_follows_a_new_slide_1_when_the_old_one_is_removed(rig):
    """The storyboard removed cover (slide 1); the next run_python changes another slide."""
    storage, refresh, _hooks = rig
    storage.objects["decks/d1/slides/extra.html"] = SLIDES["body"].encode()
    for slug in ("cover", "body", "extra"):
        storage.objects[f"html/d1/preview/{slug}_100.html"] = b"x"
    storage.record = {**storage.record, "thumbnailS3Key": "html/d1/preview/cover_100.html"}
    del storage.objects["decks/d1/slides/cover.html"]
    outline = _THREE.replace("- [cover] cover\n  - body: b\n  - visual: v\n  - evidence: e\n", "")
    storage.objects["decks/d1/specs/outline.md"] = outline.encode()

    out = refresh("A", "extra", "Changed")

    assert "html_error" not in out, out
    thumb = storage.record["thumbnailS3Key"]
    assert thumb in storage.objects
    assert _PREVIEW_KEY.match(thumb).group(1) == "body"


def _applied_then_timed_out(storage: _Storage) -> None:
    def time_out(kw, apply):
        apply(kw)
        raise ReadTimeoutError(endpoint_url="https://dynamodb")

    storage.table.intercept(lambda kw: ":htmlS3Key" in kw.get("ExpressionAttributeValues", {}), time_out)


def test_refresh_whose_record_update_applied_but_raised_keeps_what_the_record_names(rig):
    storage, refresh, _hooks = rig
    _applied_then_timed_out(storage)
    out = refresh("A", "cover", "A")

    assert "html_error" in out
    _assert_record_is_live_and_from(storage, "A")


def test_finalize_whose_record_update_applied_but_raised_keeps_what_the_record_names(rig):
    storage, _refresh, _hooks = rig
    _applied_then_timed_out(storage)
    with pytest.raises(ReadTimeoutError):
        storage.as_writer("G", lambda: html_deck.finalize_html_deck("d1", "user1", storage))

    _assert_record_is_live_and_from(storage, "G")


def test_finalize_of_an_older_snapshot_publishing_last_keeps_the_newer_build(rig):
    storage, refresh, hooks = rig
    hooks["before_publish"].append(lambda: refresh("B", "cover", "B"))
    storage.as_writer("G", lambda: html_deck.finalize_html_deck("d1", "user1", storage))

    assert storage.origin[storage.latest_preview("cover")] == "B"
    _assert_record_is_live_and_from(storage, "B")
