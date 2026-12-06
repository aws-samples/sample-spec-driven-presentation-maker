# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Slide search returns only decks the caller may read now.

The KB vectors carry ``author`` and ``visibility`` copied at sync time. A deck made
private, or deleted, keeps those vectors (the split-format delete finds no
presentation.json, and PATCH never touches vectors). Both search paths, the REST
``/slides/search`` and the MCP ``search_slides``, must check the deck record instead.

The vectors are written by the real KBSync into an in-memory index; the fake
Retrieve applies the same metadata filter Bedrock does. No AWS call is made.
"""

import json

import pytest

from test_api_html_routes import _Event, _FakeS3, index  # noqa: F401 — index is a fixture
from test_kb_id_lazy_resolution import server_mod  # noqa: F401 — fixture
from tools.kb_sync import KBSync

OWNER = "u-owner"
VIEWER = "u-viewer"
SLIDES = [{"id": "cover", "title": "Secret plan", "notes": "launch date"}]


class _Vectors:
    """S3 Vectors put/delete plus a Retrieve that honours equals/orAll/andAll filters."""

    def __init__(self):
        self.items: dict[str, dict] = {}
        self.data: dict[str, dict] = {}

    def put_vectors(self, vectorBucketName, indexName, vectors):
        for v in vectors:
            self.items[v["key"]] = v["metadata"]
            self.data[v["key"]] = v["data"]

    def get_vectors(self, vectorBucketName, indexName, keys, returnData, returnMetadata):
        assert len(keys) <= 100 and returnData and returnMetadata
        return {"vectors": [{"key": k, "data": self.data[k], "metadata": dict(self.items[k])}
                            for k in keys if k in self.items]}

    def delete_vectors(self, vectorBucketName, indexName, keys):
        for k in keys:
            self.items.pop(k, None)
            self.data.pop(k, None)

    @classmethod
    def _match(cls, f, meta):
        if "equals" in f:
            return meta.get(f["equals"]["key"]) == f["equals"]["value"]
        if "orAll" in f:
            return any(cls._match(x, meta) for x in f["orAll"])
        if "andAll" in f:
            return all(cls._match(x, meta) for x in f["andAll"])
        raise AssertionError(f"filter not modelled: {f}")

    def retrieve(self, knowledgeBaseId, retrievalQuery, retrievalConfiguration):
        f = retrievalConfiguration["vectorSearchConfiguration"]["filter"]
        return {"retrievalResults": [
            {"metadata": m, "score": 0.9, "content": {"text": m["AMAZON_BEDROCK_TEXT"]}}
            for m in self.items.values() if self._match(f, m)
        ]}


class _Table:
    """The deck records; get_item, the public GSI query, and the soft-delete update."""

    def __init__(self, items):
        self.items = items

    def get_item(self, Key):
        for item in self.items:
            if item["PK"] == Key["PK"] and item["SK"] == Key["SK"]:
                return {"Item": item}
        return {}

    def query(self, IndexName=None, ExpressionAttributeValues=None, **kwargs):
        sk = (ExpressionAttributeValues or {}).get(":sk")
        return {"Items": [i for i in self.items
                          if i.get("GSI1PK") and "deletedAt" not in i and (sk is None or i["SK"] == sk)]}

    def update_item(self, Key, UpdateExpression, ExpressionAttributeValues, ExpressionAttributeNames=None, **kwargs):
        item = self.get_item(Key)["Item"]
        if "deletedAt" in UpdateExpression:  # the soft delete
            item["deletedAt"] = ExpressionAttributeValues[":now"]
            return
        names = ExpressionAttributeNames or {}  # PATCH /decks/{id}: "SET #a = :a, ... REMOVE #b, ..."
        set_part, _, remove_part = UpdateExpression.removeprefix("SET ").partition(" REMOVE ")
        for assignment in set_part.split(", "):
            name, value = assignment.split(" = ")
            item[names[name]] = ExpressionAttributeValues[value]
        for name in filter(None, remove_part.split(", ")):
            item.pop(names[name], None)


def _kb(vectors: _Vectors) -> KBSync:
    kb = KBSync.__new__(KBSync)
    kb._kb_id, kb._vector_bucket_name, kb._vector_index_name = "kb", "vb", "vi"
    kb._s3vectors = kb._bedrock_agent = vectors
    kb._embed = lambda text: [0.0]
    return kb


def _public_deck(schema) -> dict:
    return {
        "PK": schema.deck_pk(OWNER), "SK": schema.deck_sk("d1"), "name": "Plan",
        "visibility": "public", "GSI1PK": schema.public_gsi1pk(), "GSI1SK": "t",
    }


def _make_private(record: dict) -> None:
    """What PATCH /decks/d1 {"visibility": "private"} writes to the record."""
    record["visibility"] = "private"
    record.pop("GSI1PK")
    record.pop("GSI1SK")


@pytest.fixture()
def api(monkeypatch, index):  # noqa: F811
    vectors = _Vectors()
    record = _public_deck(index)
    _kb(vectors).sync_deck(deck_id="d1", user_id=OWNER, deck_name="Plan", visibility="public", slides=SLIDES)
    monkeypatch.setattr(index, "table", _Table([record]))
    # split format: deck.json and slides/, no presentation.json
    monkeypatch.setattr(index, "s3_client", _FakeS3({"decks/d1/deck.json": b"{}", "decks/d1/slides/cover.json": b"{}"}))
    for name, value in {"KB_ID": "kb", "VECTOR_BUCKET_NAME": "vb", "VECTOR_INDEX_NAME": "vi",
                        "_bedrock_agent_client": vectors, "_s3vectors_client": vectors}.items():
        monkeypatch.setattr(index, name, value, raising=False)

    def search(user):
        index.app.current_event = _Event(user, {"q": "plan"})
        return [r["deckId"] for r in index.search_slides_api()["results"]]

    return index, record, search


def test_api_public_deck_is_found_by_another_user(api):
    _index, _record, search = api
    assert search(VIEWER) == ["d1"]


def test_api_deck_made_private_is_not_found_by_another_user(api):
    _index, record, search = api
    _make_private(record)
    assert search(VIEWER) == []
    assert search(OWNER) == ["d1"]


def test_api_deleted_split_format_deck_is_not_found(api):
    mod, _record, search = api
    mod.app.current_event = _Event(OWNER)
    assert mod.delete_deck("d1") == {"deckId": "d1", "deleted": True}
    assert search(VIEWER) == []
    assert search(OWNER) == []


def test_api_delete_removes_a_split_format_decks_vectors(api):
    mod, _record, _search = api
    vectors = mod._s3vectors_client
    assert "d1/cover" in vectors.items
    mod.app.current_event = _Event(OWNER)
    mod.delete_deck("d1")
    assert vectors.items == {}


class _PatchEvent(_Event):
    def __init__(self, user_id: str, body: dict):
        super().__init__(user_id)
        self.json_body = body


def _patch_visibility(mod, visibility: str) -> None:
    mod.app.current_event = _PatchEvent(OWNER, {"visibility": visibility})
    assert mod.patch_deck("d1") == {"deckId": "d1", "updated": ["visibility"]}


def test_api_visibility_change_rewrites_the_vectors(api):
    mod, _record, search = api
    vectors = mod._s3vectors_client
    data = dict(vectors.data)
    _patch_visibility(mod, "private")
    assert {m["visibility"] for m in vectors.items.values()} == {"private"}
    assert vectors.data == data  # the embeddings are put back unchanged
    assert search(OWNER) == ["d1"]
    _patch_visibility(mod, "public")
    assert {m["visibility"] for m in vectors.items.values()} == {"public"}
    assert search(VIEWER) == ["d1"]


@pytest.fixture()
def mcp(monkeypatch, server_mod):  # noqa: F811
    from shared import schema

    server, _calls, _ssm = server_mod
    vectors = _Vectors()
    record = _public_deck(schema)
    kb = _kb(vectors)
    kb.sync_deck(deck_id="d1", user_id=OWNER, deck_name="Plan", visibility="public", slides=SLIDES)
    monkeypatch.setattr(server, "_storage", type("S", (), {"table": _Table([record])})())
    monkeypatch.setattr(server, "_get_kb_sync", lambda: kb)

    def search(user):
        monkeypatch.setattr(server, "_get_user_id", lambda: user)
        out = json.loads(server.search_slides(query="plan", scope="all"))
        return [r["deckId"] for r in out["results"]]

    return record, search


def test_mcp_public_deck_is_found_by_another_user(mcp):
    _record, search = mcp
    assert search(VIEWER) == ["d1"]


def test_mcp_deck_made_private_is_not_found_by_another_user(mcp):
    record, search = mcp
    _make_private(record)
    assert search(VIEWER) == []
    assert search(OWNER) == ["d1"]


def test_mcp_deleted_deck_is_not_found(mcp):
    record, search = mcp
    record["deletedAt"] = "2026-12-06T00:00:00Z"
    assert search(VIEWER) == []
    assert search(OWNER) == []
