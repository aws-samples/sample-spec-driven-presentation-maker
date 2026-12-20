# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""sdpm.knowledge.layers: precedence, policy and reserved names over plain item lists."""

from __future__ import annotations

import copy

import pytest

from sdpm.knowledge import layers
from sdpm.knowledge.layers import EMPTY_POLICY, Policy


def _item(name: str, kind: str, **extra) -> dict:
    return {"name": name, "kind": kind, **extra}


def _policy(**kwargs) -> Policy:
    hidden = {key: frozenset() for key in ("styles", "templates", "themes", "assetSources", "assets")}
    hidden.update({k: frozenset(v) for k, v in kwargs.pop("hidden", {}).items()})
    return Policy(hidden=hidden, **kwargs)


def _entry(source: str, key: str, kind: str) -> dict:
    return {"_source": source, "_key": key, "_kind": kind, "file": f"{key}.svg"}


# --- rank -----------------------------------------------------------------------------------

def test_rank_orders_the_layers():
    assert layers.LAYERS == ("builtin", "org", "user")
    assert [layers.rank(k) for k in layers.LAYERS] == [0, 1, 2]
    assert layers.rank("external") == layers.RANK["user"]


def test_rank_of_an_unknown_kind_raises():
    with pytest.raises(ValueError):
        layers.rank("vendor")


# --- compose --------------------------------------------------------------------------------

@pytest.mark.parametrize("low, high", [("builtin", "org"), ("builtin", "user"), ("org", "user")])
def test_the_higher_kind_wins_and_shadows_the_lower(low, high):
    for items in ([_item("a", low), _item("a", high)], [_item("a", high), _item("a", low)]):
        assert layers.compose(items) == [{"name": "a", "kind": high, "shadows": [low]}]


def test_shadows_go_from_high_to_low_and_appear_only_when_something_lost():
    items = [_item("b", "builtin"), _item("a", "builtin"), _item("a", "user"), _item("a", "org")]
    assert layers.compose(items) == [
        {"name": "a", "kind": "user", "shadows": ["org", "builtin"]},
        {"name": "b", "kind": "builtin"},
    ]


def test_compose_does_not_change_its_input():
    items = [_item("a", "builtin", extra=[1]), _item("a", "org")]
    before = copy.deepcopy(items)
    [row] = layers.compose(items)
    row["kind"] = "changed"
    assert items == before


def test_compose_of_nothing_is_nothing():
    assert layers.compose([]) == []


def test_compose_groups_the_rows_by_kind_in_the_listing_order():
    items = [_item("b", "builtin"), _item("a", "builtin"), _item("a", "org"), _item("c", "user"), _item("d", "org")]
    styles = layers.compose(items, layers.STYLE_ORDER)
    assert [(r["name"], r["kind"], r.get("shadows")) for r in styles] == [
        ("c", "user", None), ("a", "org", ["builtin"]), ("d", "org", None), ("b", "builtin", None)]
    assert [r["name"] for r in layers.compose(items, layers.TEMPLATE_ORDER)] == ["b", "a", "d", "c"]


# --- apply_policy ---------------------------------------------------------------------------

@pytest.mark.parametrize("item_kind", layers.ITEM_KINDS)
def test_policy_hides_builtin_and_org_rows_but_never_a_user_row(item_kind):
    rows = [_item("a", "builtin"), _item("b", "org"), _item("c", "user"), _item("d", "builtin")]
    policy = _policy(hidden={item_kind: {"a", "b", "c"}})
    assert layers.apply_policy(rows, policy, item_kind) == [_item("c", "user"), _item("d", "builtin")]


@pytest.mark.parametrize("item_kind, field", [
    ("styles", "default_style"), ("templates", "default_template"), ("themes", "default_theme")])
def test_the_default_is_marked_and_comes_first(item_kind, field):
    rows = [_item("a", "builtin"), _item("b", "org"), _item("c", "builtin")]
    result = layers.apply_policy(rows, _policy(**{field: "b"}), item_kind)
    assert result == [_item("b", "org", default=True), _item("a", "builtin"), _item("c", "builtin")]
    assert "default" not in rows[1]


def test_a_default_on_a_user_row_that_shadows_an_org_row_is_marked():
    rows = layers.compose([_item("brand", "org"), _item("brand", "user"), _item("plain", "builtin")])
    result = layers.apply_policy(rows, _policy(default_style="brand"), "styles")
    assert result[0] == {"name": "brand", "kind": "user", "shadows": ["org"], "default": True}


def test_an_unknown_default_marks_nothing_and_keeps_the_order():
    rows = [_item("b", "builtin"), _item("a", "org")]
    assert layers.apply_policy(rows, _policy(default_theme="missing"), "themes") == rows


def test_the_default_of_another_item_kind_does_not_apply():
    rows = [_item("b", "builtin"), _item("a", "org")]
    assert layers.apply_policy(rows, _policy(default_template="a"), "styles") == rows


def test_the_empty_policy_changes_nothing():
    rows = [_item("b", "builtin"), _item("a", "org")]
    for item_kind in layers.ITEM_KINDS:
        assert layers.apply_policy(rows, EMPTY_POLICY, item_kind) == rows
    assert all(not names for names in EMPTY_POLICY.hidden.values())
    assert set(EMPTY_POLICY.hidden) == {"styles", "templates", "themes", "assetSources", "assets"}
    assert (EMPTY_POLICY.default_style, EMPTY_POLICY.default_template, EMPTY_POLICY.default_theme) == (
        None, None, None)


def test_apply_policy_rejects_an_unknown_item_kind():
    with pytest.raises(ValueError):
        layers.apply_policy([], EMPTY_POLICY, "fonts")


# --- reserved names -------------------------------------------------------------------------

def test_reserved_names_are_the_organisation_names():
    assert layers.reserved_names(["brand", "deck"], "styles") == frozenset({"brand", "deck"})
    assert layers.reserved_names([], "themes") == frozenset()


def test_name_refusal():
    assert layers.name_refusal("brand", "templates", ["brand"]) == "brand is used by your organisation"
    assert layers.name_refusal("mine", "templates", ["brand"]) is None
    assert layers.name_refusal("Brand", "styles", ["brand"]) == "Brand is used by your organisation"


# --- asset entries --------------------------------------------------------------------------

def test_winning_sources_user_over_org():
    entries = [_entry("acme", "a", "org"), _entry("acme", "b", "user"), _entry("aws", "c", "builtin")]
    assert layers.winning_sources(entries) == [_entry("acme", "b", "user"), _entry("aws", "c", "builtin")]


def test_winning_sources_org_over_builtin():
    entries = [_entry("aws", "a", "builtin"), _entry("aws", "b", "org"), _entry("aws", "c", "org")]
    assert layers.winning_sources(entries) == [_entry("aws", "b", "org"), _entry("aws", "c", "org")]


def test_winning_sources_keeps_user_and_external_of_one_source():
    entries = [_entry("corp", "a", "external"), _entry("corp", "b", "builtin"), _entry("corp", "c", "user")]
    assert layers.winning_sources(entries) == [_entry("corp", "a", "external"), _entry("corp", "c", "user")]


def test_drop_hidden_assets_by_source_and_by_asset():
    entries = [
        _entry("aws", "lambda", "builtin"), _entry("aws", "s3", "builtin"),
        _entry("acme", "logo", "org"), _entry("acme", "mark", "org"),
        _entry("aws", "mine", "user"), _entry("acme", "logo", "external"),
    ]
    policy = _policy(hidden={"assetSources": {"aws"}, "assets": {"acme/logo"}})
    assert layers.drop_hidden_assets(entries, policy) == [
        _entry("acme", "mark", "org"), _entry("aws", "mine", "user"), _entry("acme", "logo", "external")]
    assert layers.drop_hidden_assets(entries, EMPTY_POLICY) == entries


# --- template_description -------------------------------------------------------------------

def test_template_description():
    assert layers.template_description("Use for sales", "Acme templates") == "Use for sales"
    assert layers.template_description("  \n", "Acme templates") == "Acme templates"
    assert layers.template_description(None, "Acme templates") == "Acme templates"
    assert layers.template_description(None, None) == ""
    assert layers.template_description("", "") == ""
