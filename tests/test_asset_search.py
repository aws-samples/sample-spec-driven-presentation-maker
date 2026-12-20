# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""``search_response``: the one search behind ``search_assets`` on every server, on plain entries.

No disk: each entry is the dict ``manifest.build_entries`` would produce.
"""

from __future__ import annotations

import pytest

import sdpm.knowledge.assets as assets
from sdpm.knowledge import layers
from sdpm.knowledge.assets import (
    KINDS,
    MAX_FILTER_VALUES,
    MAX_LIMIT,
    MAX_QUERIES,
    VOCABULARY_TAGS,
    ref_parts,
    search_response,
    source_vocabulary,
)


def _e(key, source="aws", owner="builtin", **fields):
    """An entry as ``build_entries`` makes it: ``name`` is the first alias, and the label."""
    aliases = fields.pop("aliases", [])
    if "name" in fields:
        aliases = [fields.pop("name"), *aliases]
    entry = {"_key": key, "_source": source, "_kind": owner, "label": aliases[0] if aliases else key,
             "tags": fields.pop("tags", []), "aliases": aliases, "description": fields.pop("description", "")}
    entry.update(fields)
    return entry


def _search(entries, queries, **kwargs):
    return search_response(entries, {}, queries, **kwargs)


def _refs(entries, query, **kwargs):
    [result] = _search(entries, [query], **kwargs)["results"]
    return [m["ref"] for m in result["matches"]]


# --- matching ---------------------------------------------------------------------


def test_every_word_of_a_query_must_match():
    entries = [_e("lambda", description="compute"), _e("ec2", description="compute"), _e("s3", description="storage")]
    assert _refs(entries, "compute lambda") == ["assets:aws/lambda"]
    assert _refs(entries, "compute") == ["assets:aws/ec2", "assets:aws/lambda"]
    assert _refs(entries, "lambda storage") == []


def test_words_match_key_alias_and_description_not_tags_or_the_source():
    entries = [
        _e("k1", name="Display Name"), _e("k2", tags=["tagword"]), _e("k3", aliases=["aliasword"]),
        _e("k4", description="described here"), _e("k5", source="vendorsource"),
    ]
    assert _refs(entries, "display") == ["assets:aws/k1"]
    assert _refs(entries, "k1") == ["assets:aws/k1"]
    assert _refs(entries, "tagword") == []
    assert _refs(entries, "aliasword") == ["assets:aws/k3"]
    assert _refs(entries, "described") == ["assets:aws/k4"]
    assert _refs(entries, "vendorsource") == []


def test_the_label_matches_only_as_an_alias():
    # An entry whose label is not among its aliases (not something build_entries makes) is not found by it.
    entry = _e("k1")
    entry["label"] = "Only A Label"
    assert _refs([entry], "label") == []


def test_a_word_matches_from_the_start_of_a_word_only():
    entries = [
        _e("Arch_Amazon-Simple-Storage-Service_48", name="Amazon Simple Storage Service", aliases=["s3"]),
        _e("Server-contents_32", name="Server contents"), _e("looks_3", name="Looks 3"),
        _e("d", name="Desc", description="glass3 and Servers"),
    ]
    assert _refs(entries, "s3") == ["assets:aws/Arch_Amazon-Simple-Storage-Service_48"]
    assert _refs(entries, "stor") == ["assets:aws/Arch_Amazon-Simple-Storage-Service_48"]
    assert _refs(entries, "ass3") == []
    assert _refs(entries, "torage") == []
    # The description matches from a word's start too.
    assert _refs(entries, "serv") == [
        "assets:aws/Server-contents_32", "assets:aws/Arch_Amazon-Simple-Storage-Service_48", "assets:aws/d"]
    # A query word may run on into the following words.
    assert _refs(entries, "simplestorage") == ["assets:aws/Arch_Amazon-Simple-Storage-Service_48"]
    assert _refs(entries, "storageserv") == ["assets:aws/Arch_Amazon-Simple-Storage-Service_48"]


def test_words_split_at_anything_but_letters_and_digits_and_fold_width_case_and_kana():
    entries = [_e("api-gateway", name="API Gateway"), _e("logo", source="acme", owner="user", aliases=["ロゴ"])]
    assert _refs(entries, "ＡＰＩ") == ["assets:aws/api-gateway"]
    assert _refs(entries, "apigateway") == ["assets:aws/api-gateway"]
    # A query splits the same way: "way" does not start a word.
    assert _refs(entries, "API_Gate-way") == []
    assert _refs(entries, "api-gate") == ["assets:aws/api-gateway"]
    assert _refs(entries, "ろご") == ["assets:acme/logo"]
    assert _refs(entries, "ﾛｺﾞ") == ["assets:acme/logo"]
    # A full-width space separates words.
    [result] = _search(entries, ["api\u3000gateway"])["results"]
    assert [m["ref"] for m in result["matches"]] == ["assets:aws/api-gateway"]


def test_a_non_ascii_word_matches_inside_a_field_or_when_it_contains_one_of_two_characters():
    entries = [
        _e("logo", source="acme", owner="user", name="アクメ ロゴ", aliases=["ロゴ"]),
        _e("office", source="acme", owner="user", name="本社オフィス外観"),
        _e("svc", aliases=["service"]),
        _e("mark", source="acme", owner="user", aliases=["ア"]),
        _e("bucket", name="Amazon S3 Bucket", aliases=["s3"]),
    ]
    assert _refs(entries, "オフィス") == ["assets:acme/office"]
    assert _refs(entries, "クメロ") == ["assets:acme/logo"]
    assert _refs(entries, "会社のロゴ") == ["assets:acme/logo"]
    # A field of 2 or more characters in any script inside the word counts: an ASCII alias.
    assert _refs(entries, "S3バケット") == ["assets:aws/bucket"]
    # A one-character alias does not: it matches only a word it starts or equals.
    assert _refs(entries, "アイコン") == []
    assert _refs(entries, "ア") == ["assets:acme/mark", "assets:acme/logo"]
    # An ASCII word does neither.
    assert _refs(entries, "microservices") == []
    assert _refs(entries, "ervice") == []


def test_builtin_and_user_assets_match_the_same_fields():
    entries = [_e("a", description="shared words"), _e("b", source="acme", owner="user", description="shared words")]
    assert _refs(entries, "shared") == ["assets:aws/a", "assets:acme/b"]


# --- order ------------------------------------------------------------------------


def test_order_whole_words_then_word_starts_then_the_description_only():
    entries = [
        _e("z-desc", description="a queue"),
        _e("z-start", name="Queueing"),
        _e("z-part", name="Simple Queue Service"),
        _e("z-alias", name="Second", aliases=["queue"]),
        _e("z-exact", name="Queue"),
    ]
    assert _refs(entries, "queue") == [
        "assets:aws/z-exact", "assets:aws/z-alias", "assets:aws/z-part", "assets:aws/z-start", "assets:aws/z-desc"]


def test_order_needs_every_word_whole_and_a_name_match_lifts_a_description_word():
    entries = [
        _e("x1", name="Amazon S3 Glacier"), _e("x2", name="Amazon S3G"),
        _e("y1", name="Bucket", description="for storage"), _e("y2", name="Description only", description="bucket storage"),
    ]
    # Every word whole beats one word as a word start, whatever the length.
    assert _refs(entries, "amazon s3") == ["assets:aws/x1", "assets:aws/x2"]
    # A word only in the description with another in the name ranks above every word in the description.
    assert _refs(entries, "bucket storage") == ["assets:aws/y1", "assets:aws/y2"]


def test_ties_put_a_key_or_alias_equal_to_the_query_first_then_shorter_names():
    entries = [
        _e("mark-long", name="Mark Longer"), _e("mark-b", name="Mark B"),
        _e("mark-u", source="acme", owner="user", name="Mark Longest Name"),
        _e("mark-x", source="corp", owner="external", name="Mark Longest Name"),
        _e("mark", name="Mark Pen With The Longest Name"), _e("Arch_Mark_48", name="MARK"),
    ]
    assert _refs(entries, "mark") == [
        "assets:aws/Arch_Mark_48", "assets:aws/mark",
        "assets:aws/mark-b", "assets:acme/mark-u", "assets:corp/mark-x", "assets:aws/mark-long"]


def test_an_alias_equal_to_the_query_comes_first():
    entries = [
        _e("Res_Amazon-VPC_Router_48", name="Amazon VPC Router"),
        _e("Arch_Amazon-Virtual-Private-Cloud_48", name="Amazon Virtual Private Cloud", aliases=["vpc"]),
        _e("Res_Amazon-VPC_NAT-Gateway_48", name="Amazon VPC NAT Gateway"),
    ]
    assert _refs(entries, "vpc") == [
        "assets:aws/Arch_Amazon-Virtual-Private-Cloud_48", "assets:aws/Res_Amazon-VPC_Router_48",
        "assets:aws/Res_Amazon-VPC_NAT-Gateway_48"]


def test_the_users_own_and_bundled_ones_are_ordered_alike():
    entries = [
        _e("s3-logo", source="acme", owner="user", name="Our storage", aliases=["s3"]),
        _e("Arch_Amazon-Simple-Storage-Service_48", name="Amazon Simple Storage Service", aliases=["s3"]),
        _e("s3x", source="acme", owner="user", name="S3 export"),
    ]
    # Both exact on the alias "s3" (length 2): the label decides; then the user's s3x, not exact.
    assert _refs(entries, "s3") == [
        "assets:aws/Arch_Amazon-Simple-Storage-Service_48", "assets:acme/s3-logo", "assets:acme/s3x"]


def test_a_built_in_source_added_later_comes_last_among_equal_matches():
    entries = [
        _e("camera", source="lucide", tags=["Photography"]),
        _e("camera", source="material", tags=["Photography"]),
        _e("camera", source="media-library", owner="user", tags=["Photography"]),
        _e("camera", source="acme", owner="user", tags=["Photography"]),
    ]
    # The user's own and the earlier built-ins keep the ref order; lucide, built in later, comes after them.
    expected = ["assets:acme/camera", "assets:material/camera", "assets:media-library/camera", "assets:lucide/camera"]
    assert _refs(entries, "camera") == expected
    listing = _search(entries, [], tag_filter="Photography")["listing"]
    assert [item["ref"] for item in listing["items"]] == expected


def test_ties_then_go_by_the_shortest_key_or_alias_a_word_matched():
    entries = [
        _e("Res_Long-Resource-Name_48", name="Amazon Thing Resource With A Long Name", aliases=["thing"]),
        _e("Arch_Thing_48", name="Amazon Thing Service", aliases=["thingservice"]),
    ]
    # Both match "thing" whole; the first one's shortest matched name is the alias "thing" (5).
    assert _refs(entries, "thing") == ["assets:aws/Res_Long-Resource-Name_48", "assets:aws/Arch_Thing_48"]
    # Matched only in the description: the label's length decides, then the label.
    entries = [_e("long", name="A Longer Label", description="widget"), _e("short", name="Short", description="widget")]
    assert _refs(entries, "widget") == ["assets:aws/short", "assets:aws/long"]


# --- the match item ----------------------------------------------------------------


def test_match_items_carry_ref_and_owner_and_only_fields_that_say_something():
    entries = [
        _e("Arch_Lambda_48", name="AWS Lambda", kind="icon", _type="service", _category="Compute",
           description="Run code", aspectRatio=2, tags=["Compute"]),
        _e("logo", source="acme", owner="user", kind="logo", background="dark", tags=["brand"]),
        _e("plain", source="corp", owner="external", name="plain", tags=[]),
        _e("pic", _type="", aspectRatio=1, tags=["", 3]),
    ]
    result = _search(entries, ["arch", "logo", "plain", "pic"])["results"]
    assert result[0]["matches"] == [{
        "ref": "assets:aws/Arch_Lambda_48", "owner": "builtin", "label": "AWS Lambda", "kind": "icon",
        "type": "service", "description": "Run code", "size_hint": "w:100 h:50", "tags": ["Compute"]}]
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


@pytest.mark.parametrize("limit", [0, -1, MAX_LIMIT + 1, "5", 2.0, True, None])
def test_limit_outside_one_to_a_hundred_is_an_error(limit):
    for queries in (["a"], []):
        assert _search([_e("a")], queries, limit=limit) == {
            "results": [], "error": "limit must be an integer from 1 to 100"}


def test_limit_of_one_and_a_hundred():
    entries = [_e(f"a{i:03d}") for i in range(120)]
    assert len(_search(entries, ["a"], limit=MAX_LIMIT)["results"][0]["matches"]) == 100
    assert len(_search(entries, ["a"], limit=1)["results"][0]["matches"]) == 1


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
    assert "hint" not in answer
    one = _search(entries, ["a"], kind_filter="general")
    assert set(one["allowed"]) == {"kind_filter"}


def test_one_unknown_value_among_known_ones_is_an_error():
    entries = [_e("a"), _e("b", source="acme")]
    answer = _search(entries, ["a"], source_filter=["aws", "nope", "gone"], kind_filter=["icon", "shape"])
    assert answer == {
        "results": [],
        "error": "source_filter 'nope' is not one of the allowed values. source_filter 'gone' is not one of the "
                 "allowed values. kind_filter 'shape' is not one of the allowed values.",
        "allowed": {"source_filter": ["acme", "aws"], "kind_filter": list(KINDS)},
    }


def test_a_disabled_source_is_not_an_allowed_source_filter():
    entries = [_e("a"), _e("b", source="off")]
    answer = _search(entries, ["b"], source_filter="off", disabled_sources=["off"])
    assert answer["allowed"] == {"source_filter": ["aws"]}


@pytest.mark.parametrize("arg", ["source_filter", "kind_filter", "theme_filter", "tag_filter"])
@pytest.mark.parametrize("value", [3, {"a": 1}, ["aws", 3], [None], ["x"] * (MAX_FILTER_VALUES + 1)])
def test_a_filter_of_the_wrong_shape_is_an_error(arg, value):
    for queries in (["a"], []):
        assert _search([_e("a", kind="icon", tags=["x"])], queries, **{arg: value}) == {
            "results": [], "error": f"{arg} takes up to 50 strings"}


def test_filter_values_are_stripped_blank_ones_dropped_and_repeats_kept_once():
    entries = [_e("a1", kind="icon"), _e("a2", kind="logo")]
    assert _refs(entries, "a", kind_filter=[" icon ", "", "icon"]) == ["assets:aws/a1"]
    assert _refs(entries, "a", kind_filter=["icon"] * MAX_FILTER_VALUES) == ["assets:aws/a1"]
    # Only blank values: no filter.
    assert _refs(entries, "a", kind_filter=["", " "]) == ["assets:aws/a1", "assets:aws/a2"]
    assert set(_search(entries, [], kind_filter=" ")) == {"sources"}


def test_every_problem_is_one_error():
    answer = _search([_e("a", tags=["x"])], ["a"] * 11, limit=0, kind_filter=3, theme_filter="sepia",
                     tag_filter="nope")
    assert answer["error"] == (
        "queries takes at most 10 searches limit must be an integer from 1 to 100 kind_filter takes up to 50 "
        "strings theme_filter 'sepia' is not one of the allowed values. tag_filter 'nope' is not a tag of any "
        "enabled source.")
    assert answer["allowed"] == {"theme_filter": ["dark", "light"]}
    assert answer["hint"] == {"next": "Empty queries with no filters list every source with its tags."}


def test_source_filter_takes_any_of_its_values():
    entries = [_e("a1"), _e("a2", source="material"), _e("a3", source="acme", owner="user")]
    assert _refs(entries, "a", source_filter=["aws", "acme"]) == ["assets:aws/a1", "assets:acme/a3"]


def test_kind_filter_takes_any_of_its_values_and_keeps_assets_without_a_kind():
    entries = [_e("m1", kind="icon"), _e("m2", kind="logo"), _e("m3"), _e("m4", kind="photo")]
    assert _refs(entries, "m", kind_filter="icon") == ["assets:aws/m1", "assets:aws/m3"]
    assert _refs(entries, "m", kind_filter=["icon", "photo"]) == ["assets:aws/m1", "assets:aws/m3", "assets:aws/m4"]


def test_theme_filter_keeps_both_and_unset():
    entries = [_e("t1", background="dark"), _e("t2", background="light"), _e("t3", background="both"), _e("t4")]
    assert _refs(entries, "t", theme_filter="dark") == ["assets:aws/t1", "assets:aws/t3", "assets:aws/t4"]
    assert _refs(entries, "t", theme_filter=["dark", "light"]) == [
        "assets:aws/t1", "assets:aws/t2", "assets:aws/t3", "assets:aws/t4"]


def test_tag_filter_takes_any_of_its_tags_and_leaves_untagged_assets_out():
    entries = [_e("c1", tags=["Compute"]), _e("c2", tags=["Storage", "Compute"]), _e("c3", tags=["Storage"]),
               _e("c4"), _e("c5", tags=["Analytics"])]
    assert _refs(entries, "c", tag_filter="Compute") == ["assets:aws/c1", "assets:aws/c2"]
    assert _refs(entries, "c", tag_filter=["Compute", "Storage"]) == ["assets:aws/c1", "assets:aws/c2", "assets:aws/c3"]


def test_tag_filter_ignores_case_width_and_outer_spaces():
    entries = [_e("c1", tags=["Compute"]), _e("c2", tags=["ＣＯＭＰＵＴＥ"]), _e("c3", tags=["Storage"])]
    assert _refs(entries, "c", tag_filter=" compute ") == ["assets:aws/c1", "assets:aws/c2"]
    assert _refs(entries, "c", tag_filter="ｃｏｍｐｕｔｅ") == ["assets:aws/c1", "assets:aws/c2"]


def test_tag_filter_selects_the_same_tag_in_every_source():
    entries = [_e("c1", tags=["Compute"]), _e("c2", source="acme", owner="user", tags=["compute"])]
    assert _refs(entries, "c", tag_filter="Compute") == ["assets:aws/c1", "assets:acme/c2"]
    assert _refs(entries, "c", tag_filter="Compute", source_filter="aws") == ["assets:aws/c1"]


def test_filters_apply_together_and_to_every_query():
    entries = [_e("alpha1", kind="icon", tags=["x"]), _e("alpha2", kind="logo", tags=["x"]),
               _e("alpha3", kind="logo", tags=["y"]), _e("beta1", kind="logo", tags=["x"], source="acme"),
               _e("beta2", kind="logo", tags=["x"])]
    results = _search(entries, ["alpha", "beta"], kind_filter="logo", tag_filter="x", source_filter="aws")["results"]
    assert [[m["ref"] for m in r["matches"]] for r in results] == [["assets:aws/alpha2"], ["assets:aws/beta2"]]


def test_an_unknown_tag_is_an_error_with_a_hint():
    entries = [_e("a", tags=["Compute"]), _e("b", source="off", tags=["Hidden"])]
    for queries in (["a"], []):
        answer = _search(entries, queries, tag_filter=["compute", "Hidden", "Nope"], disabled_sources=["off"])
        assert answer == {
            "results": [],
            "error": "tag_filter 'Hidden' is not a tag of any enabled source. "
                     "tag_filter 'Nope' is not a tag of any enabled source.",
            "hint": {"next": "Empty queries with no filters list every source with its tags."},
        }


def test_a_tag_of_another_source_is_known_and_selects_nothing_here():
    entries = [_e("a", tags=["Compute"]), _e("b", source="acme", tags=["Brand"])]
    [result] = _search(entries, ["a"], tag_filter="Brand", source_filter="aws")["results"]
    assert result["total"] == 0
    assert result["hint"]["next"] == "No asset matches: a. 1 match without the filters."
    assert _search(entries, [], tag_filter="Brand", source_filter="aws")["listing"]["total"] == 0


# --- the three answers ------------------------------------------------------------------


def test_searches_answer_results_a_filter_alone_answers_a_listing_nothing_answers_the_sources():
    entries = [_e("a", kind="icon")]
    assert set(_search(entries, ["a"], kind_filter="icon")) == {"results"}
    assert set(_search(entries, [], kind_filter="icon")) == {"listing"}
    assert set(_search(entries, ["  "], tag_filter=[], kind_filter="icon")) == {"listing"}
    assert set(_search(entries, [])) == {"sources"}


@pytest.mark.parametrize("arg,value", [("source_filter", "aws"), ("kind_filter", "icon"), ("theme_filter", "dark"),
                                       ("tag_filter", "x")])
def test_any_filter_makes_a_listing(arg, value):
    assert "listing" in _search([_e("a", kind="icon", tags=["x"])], [], **{arg: value})


def test_the_listing_lists_the_selected_assets_by_label():
    entries = [
        _e("Arch_Beta_48", name="beta", kind="icon", background="both", tags=["x"]),
        _e("alpha", kind="icon", tags=["x"]),
        _e("zeta", source="acme", owner="user", kind="logo", background="dark", tags=["x"]),
        _e("Arch_Gamma_48", name="Gamma", tags=["x"]),
        _e("untagged", kind="icon"),
        _e("off", source="off", tags=["x"]),
    ]
    answer = _search(entries, [], tag_filter="x", disabled_sources=["off"])
    assert answer == {"listing": {"total": 4, "items": [
        {"ref": "assets:aws/alpha", "label": "alpha", "kind": "icon"},
        {"ref": "assets:aws/Arch_Beta_48", "label": "beta", "kind": "icon", "background": "both"},
        {"ref": "assets:aws/Arch_Gamma_48", "label": "Gamma"},
        {"ref": "assets:acme/zeta", "label": "zeta", "kind": "logo", "background": "dark"},
    ]}}


def test_the_listing_stops_at_limit_and_says_so():
    entries = [_e(f"a{i}", kind="icon") for i in range(5)]
    listing = _search(entries, [], kind_filter="icon", limit=2)["listing"]
    assert listing["total"] == 5 and [i["ref"] for i in listing["items"]] == ["assets:aws/a0", "assets:aws/a1"]
    assert listing["hint"] == {"next": "Showing 2 of 5: add queries or a filter, or raise limit."}
    assert "hint" not in _search(entries, [], kind_filter="icon", limit=5)["listing"]


def test_an_empty_listing_says_the_filters_select_nothing_together():
    entries = [_e("a", kind="icon", tags=["x"]), _e("b", source="acme", tags=["y"])]
    assert _search(entries, [], tag_filter="y", source_filter="aws") == {"listing": {"total": 0, "items": [], "hint": {
        "next": "No asset passes these filters together. "
                "Empty queries with no filters list every source with its kinds and tags."}}}


# --- hint -------------------------------------------------------------------------------


def _hint(entries, query, **kwargs):
    [result] = _search(entries, [query], **kwargs)["results"]
    return result.get("hint")


def test_no_hint_when_every_match_is_shown():
    assert _hint([_e("lambda")], "lambda") is None


def test_hint_names_the_words_that_match_nothing():
    hint = _hint([_e("lambda")], "lambda zebra")
    assert hint == {"words": {"lambda": 1, "zebra": 0}, "next": (
        "No asset matches: zebra. Empty queries with no filters list every source with its kinds and tags.")}


def test_hint_when_each_word_matches_but_not_together():
    hint = _hint([_e("lambda"), _e("zebra")], "lambda zebra")
    assert hint["words"] == {"lambda": 1, "zebra": 1}
    assert hint["next"] == (
        "Each word matches on its own, but no asset matches all of them: search them as separate queries.")


@pytest.mark.parametrize("arg,value", [("kind_filter", "logo"), ("source_filter", "acme"), ("theme_filter", "dark"),
                                       ("tag_filter", "y")])
def test_hint_counts_matches_without_any_of_the_filters(arg, value):
    entries = [_e("lambda", kind="icon", background="light", tags=["x"]),
               _e("other", source="acme", kind="logo", background="dark", tags=["y"])]
    hint = _hint(entries, "lambda", **{arg: value})
    assert hint == {"words": {"lambda": 0}, "next": "No asset matches: lambda. 1 match without the filters."}


def test_hint_when_the_matches_are_cut():
    hint = _hint([_e("a1"), _e("a2"), _e("a3")], "a", limit=2)
    assert hint == {"words": {"a": 3}, "next": "Showing 2 of 3: add a word or a filter, or raise limit."}


# --- the source listing -----------------------------------------------------------------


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


def test_vocabulary_lists_at_most_fifty_tags_and_counts_the_rest():
    entries = [_e(f"k{i}", tags=[f"tag{i:02d}"]) for i in range(VOCABULARY_TAGS + 7)]
    [row] = source_vocabulary(entries, {})
    assert len(row["tags"]) == 50 and row["more_tags"] == 7
    assert "kinds" not in row and "description" not in row
    [row] = source_vocabulary(entries[:VOCABULARY_TAGS], {})
    assert len(row["tags"]) == 50 and "more_tags" not in row


def test_ref_parts():
    assert ref_parts("assets:aws/a/b") == ("aws", "a/b")
    assert ref_parts("icons:x") is None and ref_parts("assets:x") is None


@pytest.mark.parametrize("value", ["", "   "])
def test_all_disabled_is_reported(value):
    answer = _search([_e("a")], [value], disabled_sources=["aws"])
    assert answer == {"sources": [], "all_disabled": True}


# --- the organisation's layer and policy (searchable_entries) ---------------------


def _policy(sources=(), keys=()):
    hidden = {**layers.EMPTY_POLICY.hidden, "assetSources": frozenset(sources), "assets": frozenset(keys)}
    return layers.Policy(hidden=hidden)


def _searchable(monkeypatch, entries, policy=layers.EMPTY_POLICY):
    monkeypatch.setattr(assets, "org_policy", lambda: policy)
    return assets.searchable_entries(entries)


def test_organisation_entries_are_owner_org(monkeypatch):
    entries = _searchable(monkeypatch, [_e("logo", source="acme", owner="org", kind="logo")])
    [result] = _search(entries, ["logo"])["results"]
    assert result["matches"] == [{"ref": "assets:acme/logo", "owner": "org", "kind": "logo"}]
    assert [(r["source"], r["owner"]) for r in _search(entries, [])["sources"]] == [("acme", "org")]


def test_what_the_policy_hides_is_in_no_result_listing_or_source_filter(monkeypatch):
    entries = _searchable(monkeypatch, [
        _e("lambda", kind="icon"), _e("arrow", kind="icon"), _e("person", source="material", kind="icon"),
        _e("logo", source="acme", owner="org", kind="icon"), _e("old", source="acme", owner="org", kind="icon"),
        _e("mine", source="brand", owner="user", kind="icon"),
    ], _policy(sources=["material", "brand"], keys=["aws/arrow", "acme/old"]))
    assert [e["_key"] for e in entries] == ["lambda", "logo", "mine"]  # a user's own entry is never hidden
    assert _refs(entries, "person") == [] and _refs(entries, "arrow") == [] and _refs(entries, "old") == []
    listing = _search(entries, [], kind_filter="icon")["listing"]
    assert [i["ref"] for i in listing["items"]] == ["assets:aws/lambda", "assets:acme/logo", "assets:brand/mine"]
    answer = _search(entries, [], source_filter="material")
    assert answer["allowed"] == {"source_filter": ["acme", "aws", "brand"]}
    assert [r["source"] for r in _search(entries, [])["sources"]] == ["acme", "aws", "brand"]


def test_a_source_name_in_two_layers_gives_the_rows_of_the_higher_one(monkeypatch):
    entries = _searchable(monkeypatch, [
        _e("logo", source="acme", owner="org"), _e("mark", source="acme", owner="org"),
        _e("logo", source="acme", owner="user"),
        _e("lambda", source="aws", owner="builtin"), _e("lambda", source="aws", owner="org"),
    ])
    assert [(e["_source"], e["_key"], e["_kind"]) for e in entries] == [
        ("acme", "logo", "user"), ("aws", "lambda", "org")]
    assert [m["owner"] for m in _search(entries, ["logo"])["results"][0]["matches"]] == ["user"]
    assert _refs(entries, "mark") == []
    assert [(r["source"], r["owner"]) for r in _search(entries, [])["sources"]] == [("acme", "user"), ("aws", "org")]
