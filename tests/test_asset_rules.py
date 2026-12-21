# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Naming, tag, description and payload rules of sdpm.knowledge.assets.rules."""

from __future__ import annotations

import re

import pytest

from sdpm.knowledge.assets import rules
from sdpm.knowledge.assets.rules import AssetRejected


def _code(fn, *args, **kwargs) -> str:
    with pytest.raises(AssetRejected) as excinfo:
        fn(*args, **kwargs)
    return excinfo.value.code


class TestSourceName:
    @pytest.mark.parametrize("name", ["a", "7", "my-company", "a" * 32, "a-b-c", "x1"])
    def test_valid(self, name):
        rules.check_source_name(name, reserved=set())

    @pytest.mark.parametrize("name", [
        "", "a" * 33, "My-Company", "my_company", "-a", "a-", "a.b", "a/b", "a b", "ａ", "a\n", None, 3,
    ])
    def test_invalid(self, name):
        assert _code(rules.check_source_name, name, reserved=set()) == "source_invalid"

    @pytest.mark.parametrize("name", sorted(rules.RESERVED_SOURCES))
    def test_reserved_names_and_route_words(self, name):
        assert _code(rules.check_source_name, name, reserved=set()) == "source_reserved"

    def test_route_words_are_reserved(self):
        assert rules.ROUTE_WORDS == {"items", "sources", "names", "tags", "search", "upload-url", "file", "enable"}
        assert rules.ROUTE_WORDS <= rules.RESERVED_SOURCES
        assert {"aws", "material", "icons-legacy"} <= rules.RESERVED_SOURCES

    def test_environment_reserved(self):
        assert _code(rules.check_source_name, "corp", reserved={"corp"}) == "source_reserved"

    def test_taken(self):
        assert _code(rules.check_source_name, "brand", reserved=set(), taken={"brand"}) == "source_taken"


class TestBuiltinSources:
    def test_the_built_in_sources_are_reserved(self):
        assert rules.BUILTIN_SOURCES == ("aws", "material", "lucide")
        assert set(rules.BUILTIN_SOURCES) <= rules.RESERVED_SOURCES

    def test_late_rank(self):
        assert [rules.late_rank(n) for n in ("aws", "material", "lucide", "acme", "zeta", "")] == [0, 0, 2, 0, 0, 0]

    @staticmethod
    def _ordered(names):
        return sorted(names, key=lambda n: (rules.late_rank(n), n))

    def test_a_built_in_source_added_later_comes_after_the_others(self):
        before = ["acme", "aws", "corp", "material", "zeta"]
        assert self._ordered(before + ["lucide"]) == [*before, "lucide"]

    def test_every_built_in_source_appended_comes_after_the_ones_before(self, monkeypatch):
        names = ["acme", "aws", "corp", "lucide", "material", "zeta"]
        monkeypatch.setattr(rules, "BUILTIN_SOURCES", ("aws", "material", "lucide", "zeta"))
        assert self._ordered(names) == ["acme", "aws", "corp", "material", "lucide", "zeta"]
        monkeypatch.setattr(rules, "BUILTIN_SOURCES", ("aws", "material", "lucide", "zeta", "beta"))
        assert self._ordered(names + ["beta"]) == ["acme", "aws", "corp", "material", "lucide", "zeta", "beta"]

    def test_without_a_later_built_in_the_order_is_by_name(self, monkeypatch):
        monkeypatch.setattr(rules, "BUILTIN_SOURCES", ("aws", "material"))
        names = ["material", "lucide", "aws", "acme"]
        assert self._ordered(names) == sorted(names)

    def test_the_data_stack_deploys_the_built_in_sources(self):
        from pathlib import Path

        stack = (Path(__file__).resolve().parent.parent / "infra" / "lib" / "data-stack.ts").read_text()
        match = re.search(r"const BUILTIN_ASSET_SOURCES = \[([^\]]*)\]", stack)
        assert match is not None
        assert tuple(re.findall(r'"([^"]+)"', match.group(1))) == rules.BUILTIN_SOURCES


class TestAssetName:
    @pytest.mark.parametrize("name", ["a", "logo", "logo-dark", "logo_dark", "a" * 64, "0"])
    def test_valid(self, name):
        rules.check_asset_name(name)

    @pytest.mark.parametrize("name", ["", "a" * 65, "Logo", "logo.svg", "-a", "a_", "a b", "日本", None])
    def test_invalid(self, name):
        assert _code(rules.check_asset_name, name) == "name_invalid"


class TestTags:
    def test_trim_and_case_insensitive_dedupe_keeps_first(self):
        assert rules.normalize_tags([" Logo ", "logo", "Dark", "LOGO", "dark"]) == ["Logo", "Dark"]

    def test_none_is_empty(self):
        assert rules.normalize_tags(None) == []

    def test_limits(self):
        assert len(rules.normalize_tags([f"t{i}" for i in range(20)])) == 20
        assert _code(rules.normalize_tags, [f"t{i}" for i in range(21)]) == "tags_invalid"
        # duplicates do not count towards the limit
        assert len(rules.normalize_tags([f"t{i}" for i in range(20)] + ["T0"])) == 20
        assert rules.normalize_tags(["x" * 40]) == ["x" * 40]
        assert _code(rules.normalize_tags, ["x" * 41]) == "tags_invalid"

    @pytest.mark.parametrize("value", ["logo", [1], ["   "], ["a\x00b"], ["a\tb"], ["a\nb"], {"a": 1}])
    def test_invalid(self, value):
        assert _code(rules.normalize_tags, value) == "tags_invalid"


class TestDescription:
    def test_control_characters_removed_but_newline_kept(self):
        assert rules.normalize_description("  a\x00b\tc\nd\x7f  ") == "abc\nd"

    def test_none_is_empty(self):
        assert rules.normalize_description(None) == ""

    def test_limits(self):
        assert rules.normalize_description("x" * 500) == "x" * 500
        assert _code(rules.normalize_description, "x" * 501) == "description_too_long"
        # trimming happens before the length check
        assert rules.normalize_description(" " + "x" * 500 + " ") == "x" * 500

    def test_not_a_string(self):
        assert _code(rules.normalize_description, 5) == "invalid_request"


def test_rules_payload():
    payload = rules.rules_payload({"corp"})
    assert payload["sourceNamePattern"] == rules.SOURCE_NAME_RE.pattern
    assert payload["assetNamePattern"] == rules.ASSET_NAME_RE.pattern
    assert "corp" in payload["reservedSources"] and "items" in payload["reservedSources"]
    assert payload["reservedSources"] == sorted(payload["reservedSources"])
    assert (payload["maxAssetBytes"], payload["maxFilesPerImport"]) == (5 * 1024 * 1024, 500)
    assert (payload["maxTags"], payload["maxTagLength"], payload["maxDescriptionLength"]) == (20, 40, 500)
    assert (payload["maxAliasLength"], payload["maxAliases"]) == (200, 50)
    assert not any("DisplayName" in key for key in payload)
    assert "tags" in payload["reservedSources"]
    assert payload["formats"]["jpeg"] == {"contentType": "image/jpeg", "ext": ".jpg"}
    assert payload["extensions"] == [".jpeg", ".jpg", ".png", ".svg"]
    assert payload["kinds"] == ["icon", "logo", "photo", "illustration", "diagram"]
    assert payload["backgrounds"] == ["dark", "light", "both"]
    # The patterns work as JavaScript regular expressions too (no Python-only syntax).
    for pattern in (payload["sourceNamePattern"], payload["assetNamePattern"]):
        assert "(?P" not in pattern and "\\Z" not in pattern
        re.compile(pattern)


@pytest.mark.parametrize("value,expected", [
    (None, []), ([], []), (["", "  "], []), ([" ロゴ最終版 "], ["ロゴ最終版"]), (["a\x00b\nc\x7f"], ["abc"]),
    (["x" * 200], ["x" * 200]), (["Logo", "logo", "LOGO", "Mark"], ["Logo", "Mark"]),
    (["a"] * 60, ["a"]), ([f"a{i}" for i in range(50)], [f"a{i}" for i in range(50)]),
    # The label (the first alias, else the key) stays the same.
    (["logo"], []), (["logo", "foo"], ["logo", "foo"]), (["foo", "logo"], ["foo"]),
    (["foo", "logo", "logo"], ["foo"]), (["Logo"], ["Logo"]), (["foo", "Logo"], ["foo", "Logo"]),
])
def test_normalize_aliases(value, expected):
    assert rules.normalize_aliases(value, key="logo") == expected


@pytest.mark.parametrize("value,message", [
    ("Logo", "Aliases must be a list of strings"),
    ({"a": 1}, "Aliases must be a list of strings"),
    (["a", 3], "Aliases must be a list of strings"),
    (["a", None], "Aliases must be a list of strings"),
    (["x" * 201], "Each alias is at most 200 characters"),
    ([f"a{i}" for i in range(51)], "At most 50 aliases"),
])
def test_normalize_aliases_rejects(value, message):
    with pytest.raises(rules.AssetRejected) as error:
        rules.normalize_aliases(value, key="logo")
    assert (error.value.code, error.value.message) == ("invalid_request", message)


def test_reject_codes_cover_the_table():
    assert len(set(rules.REJECT_CODES)) == len(rules.REJECT_CODES)
    assert {"unsupported_type", "svg_active_content", "svg_external_css", "invalid_request",
            "read_only", "busy"} <= set(rules.REJECT_CODES)


def test_pixel_cap_matches_attachments():
    from sdpm.tools.attachment.limits import MAX_RASTER_PIXELS

    assert rules.MAX_ASSET_PIXELS == MAX_RASTER_PIXELS
