# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""A rebuild drops the search entries of slides removed or renamed since the last sync.

KB sync names a vector after the slide id. Deleting only the current slides' keys left
the vectors of a removed or renamed slide in the index, so search kept finding it. The
vectors are written by the real KBSync into an in-memory index; no AWS call is made.
"""

from test_kb_search_access import OWNER, _kb, _Vectors


class _QueryableVectors(_Vectors):
    """Adds QueryVectors with an ``$eq`` metadata filter, two results per page."""

    PAGE = 2

    def __init__(self):
        super().__init__()
        self.queries = 0

    def query_vectors(self, vectorBucketName, indexName, topK, queryVector, filter, nextToken=None):
        assert len(queryVector["float32"]) == 1024
        self.queries += 1
        ((field, cond),) = filter.items()
        hits = sorted(k for k, m in self.items.items() if m.get(field) == cond["$eq"])[:topK]
        start = int(nextToken or 0)
        page = hits[start:start + self.PAGE]
        more = start + self.PAGE < len(hits)
        return {"vectors": [{"key": k} for k in page], **({"nextToken": str(start + self.PAGE)} if more else {})}


def _slides(*ids):
    return [{"id": i, "title": f"Title {i}", "notes": f"notes {i}", "design_description": f"design {i}"} for i in ids]


def _sync(kb, deck_id, slides):
    kb.sync_deck(deck_id=deck_id, user_id=OWNER, deck_name="Plan", visibility="private", slides=slides)


def _found(kb):
    return {(r["deckId"], r["slideId"]) for r in kb.search(query="plan", user_id=OWNER)}


def test_rebuild_drops_removed_and_renamed_slides():
    vectors = _QueryableVectors()
    kb = _kb(vectors)
    _sync(kb, "d1", _slides("cover", "agenda", "old-name"))
    _sync(kb, "d10", _slides("cover", "agenda"))  # another deck; its id shares a prefix
    assert ("d1", "agenda") in _found(kb)

    # "agenda" removed, "old-name" renamed to "new-name"
    _sync(kb, "d1", _slides("cover", "new-name"))

    found = _found(kb)
    assert ("d1", "agenda") not in found
    assert ("d1", "old-name") not in found
    assert {("d1", "cover"), ("d1", "new-name")} <= found
    assert vectors.queries >= 3  # six old vectors, two per page: pagination was followed
    assert {k for k in vectors.items if k.startswith("d1/")} == {
        "d1/cover", "d1/cover_design", "d1/new-name", "d1/new-name_design",
    }
    # the other deck is untouched
    assert {k for k in vectors.items if k.startswith("d10/")} == {
        "d10/cover", "d10/cover_design", "d10/agenda", "d10/agenda_design",
    }


def test_failed_query_still_replaces_the_current_slides():
    vectors = _QueryableVectors()
    kb = _kb(vectors)
    _sync(kb, "d1", _slides("cover"))

    def broken(**kwargs):
        raise RuntimeError("query down")

    vectors.query_vectors = broken
    _sync(kb, "d1", _slides("cover"))
    assert set(vectors.items) == {"d1/cover", "d1/cover_design"}
