# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""``search_response``: the one search behind ``search_assets`` on every server, on plain entries.

No disk: each entry is the dict ``manifest.build_entries`` would produce.
"""

from __future__ import annotations

import pytest

from sdpm.knowledge.assets import KINDS, MAX_QUERIES, ref_parts, search_response, source_vocabulary


def _e(key, source="aws", owner="builtin", **fields):
    entry = {"_key": key, "_source": source, "_kind": owner, "name": fields.pop("name", key),
             "tags": fields.pop("tags", []), "aliases": fields.pop("aliases", []),
             "description": fields.pop("description", "")}
    entry.update(fields)
    return entry


def _search(entries, queries, **kwargs):
    return search_response(entries, {}, queries, **kwargs)


def _refs(entries, query, **kwargs):
    [result] = _search(entries, [query], **kwargs)["results"]
    return [m["ref"] for m in result["matches"]]


# --- matching ---------------------------------------------------------------------


def test_every_word_of_a_query_must_match():
    entries = [_e("lambda", tags=["compute"]), _e("ec2", tags=["compute"]), _e("s3", tags=["storage"])]
    assert _refs(entries, "compute lambda") == ["assets:aws/lambda"]
    assert _refs(entries, "compute") == ["assets:aws/ec2", "assets:aws/lambda"]
    assert _refs(entries, "lambda storage") == []


def test_words_match_name_key_tag_alias_description_and_source():
    entries = [
        _e("k1", name="Display Name"), _e("k2", tags=["tagword"]), _e("k3", aliases=["aliasword"]),
        _e("k4", description="described here"), _e("k5", source="vendorsource"),
    ]
    assert _refs(entries, "display") == ["assets:aws/k1"]
    assert _refs(entries, "k1") == ["assets:aws/k1"]
    assert _refs(entries, "tagword") == ["assets:aws/k2"]
    assert _refs(entries, "aliasword") == ["assets:aws/k3"]
    assert _refs(entries, "described") == ["assets:aws/k4"]
    assert _refs(entries, "vendorsource") == ["assets:vendorsource/k5"]


def test_fold_ignores_width_case_kana_type_spaces_hyphens_and_underscores():
    entries = [_e("api-gateway", name="API Gateway"), _e("logo", source="acme", owner="user", tags=["ロゴ"])]
    assert _refs(entries, "ＡＰＩ") == ["assets:aws/api-gateway"]
    assert _refs(entries, "apigateway") == ["assets:aws/api-gateway"]
    assert _refs(entries, "API_Gate-way") == ["assets:aws/api-gateway"]
    assert _refs(entries, "ろご") == ["assets:acme/logo"]
    assert _refs(entries, "ﾛｺﾞ") == ["assets:acme/logo"]
    # A full-width space separates words.
    [result] = _search(entries, ["api\u3000gateway"])["results"]
    assert [m["ref"] for m in result["matches"]] == ["assets:aws/api-gateway"]


def test_a_non_ascii_tag_also_matches_a_word_that_contains_it():
    entries = [
        _e("logo", source="acme", owner="user", tags=["ロゴ", "ア"]),
        _e("svc", tags=["service"]),
    ]
    assert _refs(entries, "会社のロゴ") == ["assets:acme/logo"]
    # A one-character tag and an ASCII tag do not.
    assert _refs(entries, "アイコン") == []
    assert _refs(entries, "microservices") == []


def test_builtin_and_user_assets_match_the_same_fields():
    entries = [_e("a", description="shared words"), _e("b", source="acme", owner="user", description="shared words")]
    assert _refs(entries, "shared") == ["assets:acme/b", "assets:aws/a"]


# --- order ------------------------------------------------------------------------


def test_rank_exact_prefix_part_tag_description_source():
    entries = [
        _e("z-source", source="queue-pack"),
        _e("z-desc", description="a queue"),
        _e("z-tag", tags=["queue"]),
        _e("z-part", name="Simple Queue"),
        _e("z-prefix", name="Queue Service"),
        _e("z-exact", name="Queue"),
    ]
    assert _refs(entries, "queue") == [
        "assets:aws/z-exact", "assets:aws/z-prefix", "assets:aws/z-part", "assets:aws/z-tag",
        "assets:aws/z-desc", "assets:queue-pack/z-source"]


def test_rank_uses_the_whole_query_and_the_worst_word():
    entries = [_e("x1", name="Amazon S3", tags=["storage"]), _e("x2", name="Amazon S3 Glacier")]
    # "amazon s3" folds to the name of x1 (rank 0), a prefix of x2's (rank 1).
    assert _refs(entries, "amazon s3") == ["assets:aws/x1", "assets:aws/x2"]
    # One word only in a tag: the entry ranks as a tag match.
    entries = [_e("y1", name="Bucket", tags=["storage"]), _e("y2", name="Storage Bucket")]
    assert _refs(entries, "bucket storage") == ["assets:aws/y2", "assets:aws/y1"]


def test_ties_put_the_users_own_first_then_shorter_names():
    entries = [
        _e("mark-long", name="Mark Longer"), _e("mark-b", name="Mark B"),
        _e("mark-u", source="acme", owner="user", name="Mark Longest Name"),
        _e("mark-x", source="corp", owner="external", name="Mark Longest Name"),
    ]
    assert _refs(entries, "mark") == [
        "assets:acme/mark-u", "assets:corp/mark-x", "assets:aws/mark-b", "assets:aws/mark-long"]


# --- the match item ----------------------------------------------------------------


def test_match_items_carry_ref_and_owner_and_only_fields_that_say_something():
    entries = [
        _e("Arch_Lambda_48", name="AWS Lambda", kind="icon", _type="service", _category="Compute",
           description="Run code", aspectRatio=2, tags=["compute"]),
        _e("logo", source="acme", owner="user", kind="logo", background="dark", tags=["brand"]),
        _e("plain", source="corp", owner="external", name="plain", tags=[]),
        _e("pic", _type="", _category="", aspectRatio=1),
    ]
    result = _search(entries, ["arch", "logo", "plain", "pic"])["results"]
    assert result[0]["matches"] == [{
        "ref": "assets:aws/Arch_Lambda_48", "owner": "builtin", "name": "AWS Lambda", "kind": "icon",
        "category": "Compute", "type": "service", "description": "Run code", "size_hint": "w:100 h:50"}]
    assert result[1]["matches"] == [{
        "ref": "assets:acme/logo", "owner": "user", "kind": "logo", "background": "dark", "tags": ["brand"]}]
    assert result[2]["matches"] == [{"ref": "assets:corp/plain", "owner": "user"}]
    assert result[3]["matches"] == [{"ref": "assets:aws/pic", "owner": "builtin"}]


# --- queries -------------------------------------------------------------------------


def test_a_string_is_one_query_and_blank_queries_are_dropped():
    entries = [_e("lambda")]
    assert _search(entries, "lambda") == _search(entries, ["lambda"])
    assert [r["query"] for r in _search(entries, ["", "  ", "lambda"])["results"]] == ["lambda"]
    assert set(_search(entries, ["", " "])) == {"sources"}
    assert set(_search(entries, None)) == {"sources"}


def test_more_than_max_queries_is_an_error():
    answer = _search([_e("a")], ["a"] * (MAX_QUERIES + 1))
    assert answer == {"results": [], "error": f"queries takes at most {MAX_QUERIES} searches"}
    assert len(_search([_e("a")], ["a"] * MAX_QUERIES)["results"]) == MAX_QUERIES


def test_each_query_keeps_the_text_it_was_given():
    [result] = _search([_e("lambda")], [" Lambda "])["results"]
    assert result["query"] == " Lambda " and result["total"] == 1


# --- filters ---------------------------------------------------------------------------


def test_a_value_outside_the_allowed_ones_answers_the_allowed_values():
    entries = [_e("a"), _e("b", source="acme", owner="user"), _e("c", source="off")]
    answer = _search(entries, ["a"], source_filter="nope", kind_filter="general", theme_filter="sepia",
                     disabled_sources=["off"])
    assert answer["results"] == []
    assert answer["allowed"] == {
        "source_filter": ["acme", "aws"], "kind_filter": list(KINDS), "theme_filter": ["dark", "light"]}
    assert "source_filter 'nope'" in answer["error"] and "kind_filter 'general'" in answer["error"]
    assert "theme_filter 'sepia'" in answer["error"]
    one = _search(entries, ["a"], kind_filter="general")
    assert set(one["allowed"]) == {"kind_filter"}


def test_a_disabled_source_is_not_an_allowed_source_filter():
    entries = [_e("a"), _e("b", source="off")]
    answer = _search(entries, ["b"], source_filter="off", disabled_sources=["off"])
    assert answer["allowed"] == {"source_filter": ["aws"]}


def test_kind_filter_keeps_assets_without_a_kind():
    entries = [_e("m1", kind="icon"), _e("m2", kind="logo"), _e("m3")]
    assert _refs(entries, "m", kind_filter="icon") == ["assets:aws/m1", "assets:aws/m3"]


def test_theme_filter_keeps_both_and_unset():
    entries = [_e("t1", background="dark"), _e("t2", background="light"), _e("t3", background="both"), _e("t4")]
    assert _refs(entries, "t", theme_filter="dark") == ["assets:aws/t1", "assets:aws/t3", "assets:aws/t4"]


def test_filters_apply_to_every_query():
    entries = [_e("alpha1", kind="icon"), _e("alpha2", kind="logo"), _e("beta1", kind="logo")]
    results = _search(entries, ["alpha", "beta"], kind_filter="logo")["results"]
    assert [[m["ref"] for m in r["matches"]] for r in results] == [["assets:aws/alpha2"], ["assets:aws/beta1"]]


def test_the_listing_ignores_the_filters():
    assert set(_search([_e("a")], [], kind_filter="general")) == {"sources"}


# --- hint -------------------------------------------------------------------------------


def _hint(entries, query, **kwargs):
    [result] = _search(entries, [query], **kwargs)["results"]
    return result.get("hint")


def test_no_hint_when_every_match_is_shown():
    assert _hint([_e("lambda")], "lambda") is None


def test_hint_names_the_words_that_match_nothing():
    hint = _hint([_e("lambda")], "lambda zebra")
    assert hint == {"words": {"lambda": 1, "zebra": 0}, "next": (
        "No asset matches: zebra. An empty queries lists every source with its kinds and tags.")}


def test_hint_when_each_word_matches_but_not_together():
    hint = _hint([_e("lambda"), _e("zebra")], "lambda zebra")
    assert hint["words"] == {"lambda": 1, "zebra": 1}
    assert hint["next"] == (
        "Each word matches on its own, but no asset matches all of them: search them as separate queries.")


def test_hint_counts_matches_without_the_filters():
    hint = _hint([_e("lambda", kind="icon")], "lambda", kind_filter="logo")
    assert hint == {"words": {"lambda": 0}, "next": "No asset matches: lambda. 1 match without the filters."}


def test_hint_when_the_matches_are_cut():
    hint = _hint([_e("a1"), _e("a2"), _e("a3")], "a", limit=2)
    assert hint == {"words": {"a": 3}, "next": "Showing 2 of 3: add a word or a filter, or raise limit."}


# --- the listing ------------------------------------------------------------------------


def test_vocabulary_rows_per_source_and_owner():
    entries = [
        _e("i1", kind="icon", tags=["x"]), _e("i2", kind="icon", tags=["x", "y"]), _e("l1", kind="logo"),
        _e("u1", source="aws", owner="user", kind="photo", tags=["mine"]),
        _e("off", source="off"),
    ]
    rows = source_vocabulary(entries, {"aws": "AWS icons"}, disabled_sources=["off"])
    assert rows == [
        {"source": "aws", "owner": "builtin", "count": 3, "description": "AWS icons", "kinds": ["icon", "logo"],
         "tags": ["x", "y"]},
        {"source": "aws", "owner": "user", "count": 1, "description": "AWS icons", "kinds": ["photo"],
         "tags": ["mine"]},
    ]
    assert search_response(entries, {"aws": "AWS icons"}, [], disabled_sources=["off"]) == {"sources": rows}


def test_vocabulary_lists_at_most_twenty_tags():
    entries = [_e(f"k{i}", tags=[f"tag{i:02d}"]) for i in range(25)]
    [row] = source_vocabulary(entries, {})
    assert len(row["tags"]) == 20 and "kinds" not in row and "description" not in row


def test_ref_parts():
    assert ref_parts("assets:aws/a/b") == ("aws", "a/b")
    assert ref_parts("icons:x") is None and ref_parts("assets:x") is None


@pytest.mark.parametrize("value", ["", "   "])
def test_all_disabled_is_reported(value):
    answer = _search([_e("a")], [value], disabled_sources=["aws"])
    assert answer == {"sources": [], "all_disabled": True}
