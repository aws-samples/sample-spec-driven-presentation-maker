# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Both servers store a slide's HTML block documents beside its compose payload.

``PptxRefresh.compose`` hands over each block's document (``PptxCompose.blocks``); the
Web UI runs them over the live preview. Local writes ``compose/block/<slug>_<rev>_<n>.html``,
Remote uploads ``html/<deck>/block/<slug>_<epoch>_<n>.html`` as text/html, each before the
payload that points at them, and a newer compose of a slide removes the slide's older ones.
"""

from __future__ import annotations

import importlib.util
import os
import sys
import threading
from pathlib import Path

from sdpm.api import PptxCompose, PptxPreviews

_ROOT = Path(__file__).resolve().parent.parent
_local = str(_ROOT / "servers" / "local")
if _local not in sys.path:
    sys.path.insert(0, _local)

import sandbox_tools  # noqa: E402  (servers/local)


class _Refresh:
    """What the servers read of a PptxRefresh, with a fixed compose."""

    def __init__(self, slides: dict[str, dict], blocks: dict[str, list[str]]):
        self.compose_slugs = list(slides)
        self.render_slugs: list[str] = []
        self.render_error = None
        self._composed = PptxCompose(defs={"version": 1, "defs": ""}, slides=slides, blocks=blocks)

    def compose(self, previous=None) -> PptxCompose:
        return self._composed

    def previews(self, **_) -> PptxPreviews:
        return PptxPreviews()

    def close(self) -> None:
        pass


_BOX = {"x": 0.25, "y": 0.25, "width": 0.5, "height": 0.5}


def _payload(blocks: int) -> dict:
    payload = {"version": 1, "components": []}
    if blocks:
        payload["blocks"] = [_BOX] * blocks
    return payload


def test_local_writes_the_blocks_and_drops_the_older_ones(tmp_path):
    deck = tmp_path / "deck"
    deck.mkdir()
    block_dir = deck / "compose" / "block"

    sandbox_tools._write_compose(deck, _Refresh({"gauge": _payload(2)}, {"gauge": ["<p>a</p>", "<p>b</p>"]}), {}, 1)
    assert sorted(p.name for p in block_dir.iterdir()) == ["gauge_1_0.html", "gauge_1_1.html"]
    assert (block_dir / "gauge_1_1.html").read_text(encoding="utf-8") == "<p>b</p>"

    sandbox_tools._write_compose(deck, _Refresh({"gauge": _payload(1), "other": _payload(0)},
                                                {"gauge": ["<p>c</p>"]}), {}, 2)
    assert sorted(p.name for p in block_dir.iterdir()) == ["gauge_2_0.html"]

    sandbox_tools._write_compose(deck, _Refresh({"gauge": _payload(0)}, {}), {}, 3)  # the block went
    assert list(block_dir.iterdir()) == []
    assert (deck / "compose" / "gauge_3.json").is_file()


def test_local_keeps_the_posters_of_a_slug_outside_the_grammar(tmp_path):
    deck = tmp_path / "deck"
    deck.mkdir()
    result: dict = {}
    sandbox_tools._write_compose(deck, _Refresh({"Bad Slug": _payload(1)}, {"Bad Slug": ["<p>x</p>"]}), result, 1)
    assert not (deck / "compose" / "block").exists() or list((deck / "compose" / "block").iterdir()) == []
    assert result["compose"] == "1 slides composed"


def _remote():
    os.environ.setdefault("DECKS_TABLE", "test-table")
    os.environ.setdefault("PPTX_BUCKET", "test-pptx")
    os.environ.setdefault("RESOURCE_BUCKET", "test-resource")
    spec = importlib.util.spec_from_file_location("remote_server_blocks", _ROOT / "servers" / "remote" / "server.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class _Storage:
    pptx_bucket = "test-pptx"

    def __init__(self, objects: dict[str, bytes]):
        self.objects = dict(objects)
        self.uploads: list[tuple[str, str]] = []  # (key, content type), in order
        storage = self

        class _S3:
            def delete_object(self, Bucket, Key):  # noqa: N803
                storage.objects.pop(Key, None)

        self._s3 = _S3()

    def upload_file(self, key, data, content_type="", tagging=""):
        self.objects[key] = data
        self.uploads.append((key, content_type))

    def list_files(self, prefix, bucket=""):
        return [k for k in self.objects if k.startswith(prefix)]

    def download_file_from_pptx_bucket(self, key):
        return self.objects[key]


def test_remote_uploads_the_blocks_before_the_payload_and_drops_the_older_ones(tmp_path, monkeypatch):
    remote = _remote()
    storage = _Storage({"html/d1/block/gauge_100_0.html": b"old", "html/d1/block/gauge_100_1.html": b"old",
                        "html/d1/block/other_100_0.html": b"other slide"})
    monkeypatch.setattr(remote, "_storage", storage)
    monkeypatch.setattr(remote, "_record_unrefreshed_previews", lambda *a, **k: None)
    monkeypatch.setattr(remote, "_clear_pending_preview", lambda *a, **k: None)

    refresh = _Refresh({"gauge": _payload(1)}, {"gauge": ["<p>new</p>"]})
    remote._finish_compose_and_previews("d1", refresh, tmp_path / "work", 200, [], {}, threading.Event())

    assert storage.objects["html/d1/block/gauge_200_0.html"] == b"<p>new</p>"
    assert ("html/d1/block/gauge_200_0.html", "text/html; charset=utf-8") in storage.uploads
    keys = [k for k, _ in storage.uploads]
    assert keys.index("html/d1/block/gauge_200_0.html") < keys.index("decks/d1/compose/gauge_200.json")
    assert sorted(k for k in storage.objects if k.startswith("html/")) == [
        "html/d1/block/gauge_200_0.html", "html/d1/block/other_100_0.html"]


# --- the deck viewer (MCP Apps) reads them back ------------------------------------------
# ``slide_blocks`` finds a slide's documents by the name its compose payload was written
# under, so the writer and the reader of each server have to agree on both names.

_DOCUMENTS = ["<p>first</p>", "<p>é 日本語 🎛</p>"]


def _read_back(got: dict, stamp: str) -> None:
    import zlib

    assert got["stamp"] == stamp
    assert [b["html"] for b in got["blocks"]] == _DOCUMENTS
    assert [b["check"] for b in got["blocks"]] == [zlib.crc32(d.encode("utf-8")) for d in _DOCUMENTS]
    assert all({key: b[key] for key in _BOX} == _BOX for b in got["blocks"])


def test_the_deck_viewer_reads_back_what_local_wrote(tmp_path):
    import deck_access  # servers/local

    from sdpm.tools.apps import deck as viewer

    deck = tmp_path / "deck"
    deck.mkdir()
    (deck / "deck.json").write_text("{}", encoding="utf-8")
    sandbox_tools._write_compose(deck, _Refresh({"gauge": _payload(2)}, {"gauge": ["<p>old</p>", "<p>old</p>"]}), {}, 6)
    sandbox_tools._write_compose(deck, _Refresh({"gauge": _payload(2), "plain": _payload(0)}, {"gauge": _DOCUMENTS}), {}, 7)
    _read_back(viewer.slide_blocks(str(deck), "gauge", deck_access.ACCESS), "gauge_7.json")
    assert viewer.slide_blocks(str(deck), "plain", deck_access.ACCESS) == {
        "slug": "plain", "stamp": "plain_7.json", "blocks": []}


def test_the_deck_viewer_reads_back_what_remote_uploaded(tmp_path, monkeypatch):
    from sdpm.tools.apps import deck as viewer

    remote = _remote()
    storage = _Storage({"decks/d1/deck.json": b"{}", "html/d1/block/gauge_100_0.html": b"old",
                        "html/d2/block/gauge_200_0.html": b"another deck's"})
    monkeypatch.setattr(remote, "_storage", storage)
    monkeypatch.setattr(remote, "_record_unrefreshed_previews", lambda *a, **k: None)
    monkeypatch.setattr(remote, "_clear_pending_preview", lambda *a, **k: None)
    refresh = _Refresh({"gauge": _payload(2), "plain": _payload(0)}, {"gauge": _DOCUMENTS})
    remote._finish_compose_and_previews("d1", refresh, tmp_path / "work", 200, [], {}, threading.Event())

    access = remote._deck_access.make(
        lambda: storage, lambda deck_id, action: None, can_write=lambda deck_id: True, user_id=lambda: "u1")
    _read_back(viewer.slide_blocks("d1", "gauge", access), "decks/d1/compose/gauge_200.json")
    assert viewer.slide_blocks("d1", "plain", access) == {
        "slug": "plain", "stamp": "decks/d1/compose/plain_200.json", "blocks": []}
