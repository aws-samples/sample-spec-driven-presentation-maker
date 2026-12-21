# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""The asset manifest format v2: reading v1 and v2, writing v2, and the published JSON Schema."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

from sdpm.knowledge.assets import manifest as m
from sdpm.knowledge.assets import rules
from sdpm.knowledge.assets.rules import AssetRejected

ROOT = Path(__file__).resolve().parent.parent
FIXTURES = Path(__file__).parent / "fixtures" / "assets" / "manifest-v2"
SCHEMA = json.loads(m.SCHEMA_PATH.read_text(encoding="utf-8"))
VALIDATOR = Draft202012Validator(SCHEMA)


def _fixtures(group: str) -> list[Path]:
    paths = sorted((FIXTURES / group).glob("*.json"))
    assert paths, group
    return paths


def _v2(assets, **top) -> dict:
    return {"format": m.FORMAT_V2, **top, "assets": assets}


def _parse(data, source="src") -> m.ParsedManifest:
    parsed = m.parse_manifest(data, default_source=source)
    assert parsed is not None
    return parsed


# ---------------------------------------------------------------------------
# The schema and the reader agree (one way each)
# ---------------------------------------------------------------------------


class TestSchema:
    def test_schema_is_a_valid_draft_2020_12_schema(self):
        Draft202012Validator.check_schema(SCHEMA)
        assert SCHEMA["$id"] == m.SCHEMA_URL
        assert m.SCHEMA_PATH.name == "sdpm-assets-2.schema.json"

    def test_patterns_and_enums_are_the_module_constants(self):
        assets = SCHEMA["properties"]["assets"]
        item = SCHEMA["$defs"]["asset"]["properties"]
        assert assets["propertyNames"]["pattern"] == m.KEY_RE.pattern
        assert item["attrs"]["propertyNames"]["pattern"] == m.NAMESPACE_RE.pattern
        assert SCHEMA["$defs"]["license"]["pattern"] == m._LICENSE_RE.pattern
        assert item["file"]["pattern"] == m._FILE_RE.pattern
        assert SCHEMA["$defs"]["kind"]["enum"] == list(m.KINDS) == list(rules.KINDS)
        assert SCHEMA["$defs"]["background"]["enum"] == list(m.BACKGROUNDS) == list(rules.BACKGROUNDS)
        assert SCHEMA["properties"]["format"]["const"] == m.FORMAT_V2
        assert SCHEMA["additionalProperties"] is False and SCHEMA["$defs"]["asset"]["additionalProperties"] is False

    def test_items_have_no_name_and_aliases_take_the_label(self):
        item = SCHEMA["$defs"]["asset"]["properties"]
        assert "name" not in item
        assert (item["aliases"]["maxItems"], item["aliases"]["items"]["maxLength"]) == (50, 200)
        assert (item["tags"]["maxItems"], item["tags"]["items"]["maxLength"]) == (100, 100)
        assert "label" in item["aliases"]["description"]
        assert ".category" not in item["attrs"]["description"]

    @pytest.mark.parametrize("path", _fixtures("valid"), ids=lambda p: p.stem)
    def test_valid_passes_the_schema_and_normalizes_without_problems(self, path):
        data = json.loads(path.read_text(encoding="utf-8"))
        assert list(VALIDATOR.iter_errors(data)) == []
        parsed = m.parse_manifest(data, default_source="src")
        assert parsed is not None and parsed.problems == []
        assert list(parsed.items) == list(data["assets"])

    @pytest.mark.parametrize("path", _fixtures("invalid"), ids=lambda p: p.stem)
    def test_invalid_fails_the_schema_and_the_reader_notices(self, path):
        data = json.loads(path.read_text(encoding="utf-8"))
        assert list(VALIDATOR.iter_errors(data)) != []
        parsed = m.parse_manifest(data, default_source="src")
        assert parsed is None or parsed.problems != []

    @pytest.mark.parametrize("path", _fixtures("schema-only"), ids=lambda p: p.stem)
    def test_schema_only_fails_the_schema_and_is_read_quietly(self, path):
        data = json.loads(path.read_text(encoding="utf-8"))
        assert list(VALIDATOR.iter_errors(data)) != []
        parsed = m.parse_manifest(data, default_source="src")
        assert parsed is not None and parsed.problems == []

    def test_dumped_manifest_passes_the_schema(self):
        item = m.web_item(ext=".svg", key="logo", tags=["brand"], description="", kind="logo",
                          background="dark", aspect_ratio=1.5, sdpm={"format": "svg", "uploadId": "u"})
        data = m.dump_manifest(source="brand", items={"logo": item}, managed_by="sdpm", kind="logo")
        assert list(VALIDATOR.iter_errors(data)) == []
        assert _parse(data).problems == []


# ---------------------------------------------------------------------------
# Reference keys
# ---------------------------------------------------------------------------


class TestKeyRe:
    @pytest.mark.parametrize("key", [
        "Res_Amazon-Location-Service_Map _48", "Res_Amazon-Location-Service_Track _48", "sub/x", "a  b",
        "a /b", "a" * 200, "a", "a..b", "x.svgz", "Logo.SVG", "日本語", "a.b/c",
    ])
    def test_accepts(self, key):
        assert m.KEY_RE.fullmatch(key)
        assert VALIDATOR.is_valid(_v2({key: {"file": "x.svg"}}))

    @pytest.mark.parametrize("key", [
        "logo.svg", "a.png", "a.gif", "a.jpg", "a.jpeg", "a:b", "a\\b", " a", "a ", "a\tb", "a\u3000b",
        "a\u00a0b", "../a", "a/../b", "a/..", "..", "/a", ".a", "a/", "a" * 201, "", "a\n", "a\x7f", "a\u2028b",
    ])
    def test_rejects(self, key):
        assert m.KEY_RE.fullmatch(key) is None
        assert not VALIDATOR.is_valid(_v2({key: {"file": "x.svg"}}))

    def test_trailing_newline_fails_search_too(self):
        # jsonschema matches `pattern` with re.search; `$` would accept "a\n".
        assert m.KEY_RE.search("a\n") is None
        assert m.NAMESPACE_RE.search("aws\n") is None
        assert m._LICENSE_RE.search("MIT\n") is None

    def test_uses_no_python_only_syntax(self):
        for pattern in (m.KEY_RE.pattern, m.NAMESPACE_RE.pattern, m._FILE_RE.pattern, m._LICENSE_RE.pattern):
            assert "(?P" not in pattern and "\\Z" not in pattern and "(?i" not in pattern


# ---------------------------------------------------------------------------
# Format detection
# ---------------------------------------------------------------------------


ITEM = {"name": "a", "file": "a.svg"}


class TestDetection:
    @pytest.mark.parametrize("data", ["x", None, 3, True])
    def test_not_a_dict_or_list_is_none_without_warning(self, data):
        assert m.parse_manifest(data, default_source="src") is None
        assert m.unreadable_reason(data) is None

    def test_list_is_v1(self):
        parsed = _parse([ITEM])
        assert parsed.version == 1 and list(parsed.items) == ["a"]

    def test_v2_ignores_icons(self):
        parsed = _parse({"format": m.FORMAT_V2, "icons": [ITEM], "assets": {}})
        assert parsed.version == 2 and parsed.items == {} and parsed.problems == []

    def test_v2_without_assets_has_no_items_and_a_problem(self):
        parsed = _parse({"format": m.FORMAT_V2})
        assert parsed.version == 2 and parsed.items == {} and parsed.problems
        assert m.unreadable_reason({"format": m.FORMAT_V2}) is None

    @pytest.mark.parametrize("assets", [[], [ITEM], "x", 3, None])
    def test_v2_assets_not_an_object_is_none(self, assets):
        data = {"format": m.FORMAT_V2, "assets": assets}
        assert m.parse_manifest(data, default_source="src") is None
        assert m.unreadable_reason(data) == 'asset manifest "assets" is not an object'

    def test_v2_item_not_an_object_is_skipped(self):
        parsed = _parse(_v2({"a": "a.svg", "b": {"file": "b.svg"}}))
        assert list(parsed.items) == ["b"] and len(parsed.problems) == 1

    def test_unknown_format_is_none(self):
        data = {"format": "sdpm-assets/3", "assets": {}}
        assert m.parse_manifest(data, default_source="src") is None
        assert m.unreadable_reason(data) == 'unsupported asset manifest format "sdpm-assets/3"; update sdpm'

    def test_icons_list_is_v1_and_assets_is_not_read(self):
        parsed = _parse({"icons": [ITEM], "assets": {"k": {"file": "k.svg"}}})
        assert parsed.version == 1 and list(parsed.items) == ["a"]

    @pytest.mark.parametrize("data", [{"icons": "x"}, {"icons": "x", "assets": [ITEM]}, {"icons": {}}])
    def test_icons_not_a_list_is_none(self, data):
        assert m.parse_manifest(data, default_source="src") is None
        assert m.unreadable_reason(data) == 'asset manifest "icons" is not a list'

    def test_assets_object_without_format_is_none(self):
        data = {"assets": {"k": {"file": "k.svg"}}}
        assert m.parse_manifest(data, default_source="src") is None
        assert m.unreadable_reason(data) == (
            'manifest has an "assets" object but no "format"; add "format": "sdpm-assets/2"')

    def test_assets_list_without_format_is_v1(self):
        parsed = _parse({"assets": [ITEM]})
        assert parsed.version == 1 and list(parsed.items) == ["a"]

    @pytest.mark.parametrize("assets", ["x", 3, None, True])
    def test_assets_neither_list_nor_object_is_none(self, assets):
        data = {"assets": assets}
        assert m.parse_manifest(data, default_source="src") is None
        assert m.unreadable_reason(data) == 'asset manifest "assets" is not a list'

    def test_dict_without_items_is_an_empty_v1(self):
        parsed = _parse({"source": "x"})
        assert parsed.version == 1 and parsed.items == {} and parsed.problems == []

    @pytest.mark.parametrize("data", [[ITEM], {"icons": [ITEM]}, {"assets": [ITEM]}, {}, _v2({})])
    def test_readable_input_has_no_reason(self, data):
        assert m.unreadable_reason(data) is None

    def test_moved_manifest_items_shapes(self):
        # The shapes tests/test_asset_catalog.py::test_manifest_items_shapes pinned on manifest_items.
        assert list(_parse([ITEM]).items) == ["a"]
        assert list(_parse({"icons": [ITEM]}).items) == ["a"]
        assert list(_parse({"assets": [ITEM]}).items) == ["a"]
        broken = _parse({"icons": [ITEM, {"name": "x"}, {"file": ""}, "junk", {"file": 3}]})
        assert list(broken.items) == ["a"] and len(broken.problems) == 4
        assert m.parse_manifest({"icons": "x"}, default_source="s") is None
        assert m.parse_manifest("x", default_source="s") is None
        assert m.parse_manifest(None, default_source="s") is None


# ---------------------------------------------------------------------------
# v2 normalization
# ---------------------------------------------------------------------------


class TestV2:
    def test_every_value_is_kept(self):
        data = json.loads((FIXTURES / "valid" / "every-field.json").read_text(encoding="utf-8"))
        parsed = _parse(data)
        assert (parsed.version, parsed.source, parsed.description, parsed.license, parsed.managed_by,
                parsed.kind, parsed.recolor) == (2, "brand", "Brand assets", "CC-BY-4.0 OR MIT", "sdpm", "logo", True)
        assert parsed.items["sub/logo mark"] == data["assets"]["sub/logo mark"]

    def test_top_level_attrs_are_read(self):
        attrs = {"sdpm": {"importer": 2}, "aws": {"package": "https://example.com/p.zip"}}
        data = _v2({"a": {"file": "a.svg"}}, attrs=attrs)
        assert list(VALIDATOR.iter_errors(data)) == []
        parsed = _parse(data)
        assert parsed.attrs == attrs and parsed.problems == []
        assert _parse(_v2({})).attrs == {}

    def test_bad_top_level_attrs_are_dropped_and_recorded(self):
        parsed = _parse(_v2({}, attrs={"sdpm": {"importer": 2}, "bad ns": {}, "x": 1}))
        assert parsed.attrs == {"sdpm": {"importer": 2}}
        assert [p.split(":")[0] for p in parsed.problems] == ["attrs.bad ns", "attrs.x"]
        assert list(VALIDATOR.iter_errors(_v2({}, attrs={"x": 1}))) != []
        not_object = _parse(_v2({}, attrs=["sdpm"]))
        assert not_object.attrs == {} and not_object.problems == ["attrs: not an object"]

    def test_v1_has_no_top_level_attrs(self):
        assert _parse({"attrs": {"sdpm": {"importer": 2}}, "icons": []}).attrs == {}

    def test_source_defaults_to_the_directory(self):
        assert _parse(_v2({}), source="dir").source == "dir"
        assert _parse(_v2({}, source="named"), source="dir").source == "named"

    def test_bad_keys_and_files_skip_the_item(self):
        parsed = _parse(_v2({
            "ok": {"file": "ok.svg"}, "a.svg": {"file": "a.svg"}, "b": {"file": "../b.svg"},
            "c": {"file": "/c.svg"}, "d": {"file": "x/../d.svg"}, "e": {"file": "e\\f.svg"}, "f": {},
            "g": {"file": "x" * 513},
        }))
        assert list(parsed.items) == ["ok"]
        assert len(parsed.problems) == 7 and all(p.endswith("item skipped") for p in parsed.problems)

    def test_bad_values_are_dropped_one_by_one(self):
        parsed = _parse(_v2({"a": {
            "file": "a.svg", "name": "A", "description": 3, "kind": "logos", "background": "black",
            "aspectRatio": -1, "recolor": "no", "license": "MIT;", "creditText": "x" * 501,
            "copyrightHolder": 5, "tags": ["ok", 3, "", "x" * 101], "aliases": "lambda",
            "attrs": {"aws": {"type": "service"}, "-bad": {}, "flat": "x"},
        }}))
        assert parsed.items["a"] == {"file": "a.svg", "tags": ["ok"], "attrs": {"aws": {"type": "service"}}}
        assert "assets.a.kind: not one of icon, logo, photo, illustration, diagram" in parsed.problems
        assert len(parsed.problems) == 14

    def test_a_name_is_ignored_and_the_label_is_the_key(self):
        data = _v2({"logo": {"file": "logo.svg", "name": "Company Logo"}})
        assert list(VALIDATOR.iter_errors(data)) != []
        parsed = _parse(data)
        assert parsed.items == {"logo": {"file": "logo.svg"}} and parsed.problems == []
        entry = m.build_entries(parsed, files_dir=None, source_kind="external")[0]
        assert (entry["label"], entry["aliases"]) == ("logo", []) and "name" not in entry

    def test_aliases_are_up_to_200_characters_and_tags_up_to_100(self):
        data = _v2({"a": {"file": "a.svg", "aliases": ["x" * 200, "y" * 201], "tags": ["t" * 100, "u" * 101]}})
        assert list(VALIDATOR.iter_errors(data)) != []
        parsed = _parse(data)
        assert parsed.items["a"]["aliases"] == ["x" * 200] and parsed.items["a"]["tags"] == ["t" * 100]
        assert parsed.problems == ["assets.a.tags[1]: not a string of 1-100 characters",
                                   "assets.a.aliases[1]: not a string of 1-200 characters"]
        assert VALIDATOR.is_valid(_v2({"a": {"file": "a.svg", "aliases": ["x" * 200]}}))

    @pytest.mark.parametrize("value", [0, -1, "1", True, float("inf"), float("nan"), None])
    def test_aspect_ratio_must_be_a_finite_positive_number(self, value):
        parsed = _parse(_v2({"a": {"file": "a.svg", "aspectRatio": value}}))
        assert "aspectRatio" not in parsed.items["a"] and parsed.problems

    def test_tag_and_alias_limits(self):
        parsed = _parse(_v2({"a": {"file": "a.svg", "tags": [f"t{i}" for i in range(101)],
                                   "aliases": [f"a{i}" for i in range(51)]}}))
        assert len(parsed.items["a"]["tags"]) == 100 and len(parsed.items["a"]["aliases"]) == 50
        assert len(parsed.problems) == 2

    def test_bad_top_level_values_are_dropped(self):
        parsed = _parse({"format": m.FORMAT_V2, "source": "", "description": 1, "license": "x;",
                         "managedBy": "other", "kind": "x", "recolor": 1, "assets": {}}, source="dir")
        assert (parsed.source, parsed.description, parsed.license, parsed.managed_by, parsed.kind,
                parsed.recolor) == ("dir", None, None, None, None, None)
        assert len(parsed.problems) == 6

    def test_unknown_keys_are_ignored(self):
        parsed = _parse({"format": m.FORMAT_V2, "extra": 1, "assets": {"a": {"file": "a.svg", "tag": "x"}}})
        assert parsed.items == {"a": {"file": "a.svg"}} and parsed.problems == []


# ---------------------------------------------------------------------------
# v1 conversion
# ---------------------------------------------------------------------------


class TestV1:
    def test_written_values_are_copied_and_nothing_is_inferred(self):
        parsed = _parse({"source": "aws", "description": "AWS", "icons": [
            {"name": "Server Dark", "file": "Res_Server_48_Dark.svg", "tags": ["dark"], "description": "d",
             "aspectRatio": 2, "category": "General Icons", "type": "resource", "theme": "dark", "extra": 1},
        ]})
        assert (parsed.version, parsed.source, parsed.description, parsed.kind, parsed.recolor) == (
            1, "aws", "AWS", None, None)
        assert parsed.items == {"Res_Server_48_Dark": {
            "file": "Res_Server_48_Dark.svg", "description": "d", "tags": ["dark"], "aliases": ["Server Dark"],
            "aspectRatio": 2, "attrs": {"aws": {"category": "General Icons", "type": "resource"}},
        }}
        entry = m.build_entries(parsed, files_dir=None, source_kind="builtin")[0]
        assert (entry["label"], entry["aliases"], entry["tags"]) == ("Server Dark", ["Server Dark"], ["dark"])

    def test_vendor_attrs_use_the_directory_name_without_a_source(self):
        parsed = _parse([{"file": "a.svg", "type": "service"}], source="dir")
        assert parsed.items["a"]["attrs"] == {"dir": {"type": "service"}}

    def test_non_string_category_and_type_are_not_copied(self):
        parsed = _parse([{"file": "a.svg", "type": 1, "category": ["x"]}])
        assert "attrs" not in parsed.items["a"]

    def test_key_is_the_file_without_extension_and_first_wins(self):
        parsed = _parse([{"file": "sub/x.svg", "name": "first"}, {"file": "sub/x.png", "name": "second"},
                         {"file": "My Logo.svg"}])
        assert list(parsed.items) == ["sub/x", "My Logo"]
        assert parsed.items["sub/x"]["aliases"] == ["first"] and parsed.problems == []

    def test_a_name_differing_from_the_key_is_the_first_alias(self):
        parsed = _parse([{"name": "logo", "file": "logo.svg"}, {"file": "plain.svg"}, {"file": "sub/x.svg"},
                         {"name": "Pretty", "file": "p.svg", "tags": ["brand", "mark"]}, {"name": 3, "file": "q.svg"}])
        items = parsed.items
        assert all("aliases" not in items[k] and "name" not in items[k] for k in ("logo", "plain", "q"))
        assert items["sub/x"]["aliases"] == ["x"] and items["p"]["aliases"] == ["Pretty"]
        assert items["p"]["tags"] == ["brand", "mark"]
        entries = m.build_entries(parsed, files_dir=None, source_kind="external")
        assert [e["label"] for e in entries] == ["logo", "plain", "x", "Pretty", "q"]

    def test_a_name_longer_than_an_alias_is_a_problem(self):
        parsed = _parse([{"name": "n" * 201, "file": "a.svg"}])
        assert parsed.items["a"]["aliases"] == []
        assert parsed.problems == ["assets.a.aliases[0]: not a string of 1-200 characters"]

    def test_v1_keys_are_not_checked_against_key_re(self):
        parsed = _parse([{"file": "a:b.svg"}, {"file": " lead.svg"}])
        assert list(parsed.items) == ["a:b", " lead"] and parsed.problems == []

    def test_v1_files_follow_the_file_rule(self):
        parsed = _parse([{"file": "../x.svg"}, {"file": "/abs.svg"}, {"file": "a\\b.svg"}, {"file": "ok.svg"}])
        assert list(parsed.items) == ["ok"] and len(parsed.problems) == 3

    def test_recolor_protected_true_is_source_recolor_false(self):
        parsed = _parse({"recolorProtected": True, "icons": [{"file": "a.svg"}]})
        assert parsed.recolor is False and "recolor" not in parsed.items["a"]
        assert m.build_entries(parsed, files_dir=None, source_kind="builtin")[0]["_recolor_protected"] is True

    def test_recolor_protected_when_type_marks_matching_items(self):
        parsed = _parse({"recolorProtected": {"when": {"type": ["service"]}}, "icons": [
            {"file": "s.svg", "type": "service"}, {"file": "r.svg", "type": "resource"}, {"file": "n.svg"}]})
        assert parsed.recolor is None
        assert parsed.items["s"]["recolor"] is False
        assert "recolor" not in parsed.items["r"] and "recolor" not in parsed.items["n"]
        protected = {e["_key"]: e["_recolor_protected"]
                     for e in m.build_entries(parsed, files_dir=None, source_kind="builtin")}
        assert protected == {"s": True, "r": False, "n": False}

    def test_managed_record_goes_to_attrs_sdpm(self):
        record = {"format": "svg", "width": 10, "height": 5, "bytes": 99, "sanitized": True, "uploadId": "u1",
                  "createdAt": "c", "updatedAt": "u"}
        parsed = _parse({"source": "brand", "managedBy": "sdpm", "icons": [
            {"name": "logo", "file": "logo.svg", "tags": [], "description": "", "aspectRatio": 2, **record}]})
        assert parsed.managed_by == "sdpm"
        assert parsed.items["logo"] == {"file": "logo.svg", "description": "", "tags": [], "aspectRatio": 2,
                                        "attrs": {"sdpm": record}}

    def test_record_fields_are_not_copied_without_managed_by(self):
        parsed = _parse([{"file": "a.svg", "width": 10, "uploadId": "u"}])
        assert "attrs" not in parsed.items["a"]

    def test_kind_and_background_stay_empty(self):
        parsed = _parse([{"file": "logo_dark.svg", "kind": "logo", "background": "dark", "name": "Dark Mode"}])
        assert "kind" not in parsed.items["logo_dark"] and "background" not in parsed.items["logo_dark"]

    def test_bad_v1_values_are_dropped(self):
        parsed = _parse([{"file": "a.svg", "tags": "x", "aspectRatio": 0}])
        assert parsed.items["a"] == {"file": "a.svg"} and len(parsed.problems) == 2


# ---------------------------------------------------------------------------
# Entries
# ---------------------------------------------------------------------------


class TestEntries:
    def test_entry_shape_and_defaults(self, tmp_path):
        parsed = _parse(_v2({
            "Arch_AWS-Lambda_48": {"file": "Arch_AWS-Lambda_48.svg", "tags": ["compute"],
                                   "aliases": ["AWS Lambda", "lambda"], "attrs": {"aws": {"type": "service"}}},
            "plain": {"file": "plain.png", "kind": "photo", "background": "light", "aspectRatio": 2,
                      "license": "MIT", "creditText": "c", "copyrightHolder": "h"},
        }, source="aws", kind="icon", license="Apache-2.0", recolor=False))
        lam, plain = m.build_entries(parsed, files_dir=tmp_path, source_kind="builtin")
        assert lam == {
            "_key": "Arch_AWS-Lambda_48", "file": "Arch_AWS-Lambda_48.svg", "label": "AWS Lambda",
            "description": "", "tags": ["compute"], "aliases": ["AWS Lambda", "lambda"], "kind": "icon",
            "aspectRatio": 1, "license": "Apache-2.0", "attrs": {"aws": {"type": "service"}},
            "_type": "service", "_source": "aws", "_dir": tmp_path, "_kind": "builtin",
            "_recolor_protected": True,
        }
        assert (plain["label"], plain["aliases"], plain["kind"], plain["background"], plain["aspectRatio"],
                plain["license"], plain["creditText"], plain["copyrightHolder"], plain["_type"]) == (
            "plain", [], "photo", "light", 2, "MIT", "c", "h", "")

    def test_entry_aliases_are_a_copy(self):
        parsed = _parse(_v2({"a": {"file": "a.svg", "aliases": ["A"]}}))
        entry = m.build_entries(parsed, files_dir=None, source_kind="user")[0]
        entry["aliases"].append("B")
        assert parsed.items["a"]["aliases"] == ["A"]

    def test_label_of(self):
        assert m.label_of("logo", []) == "logo"
        assert m.label_of("logo", ()) == "logo"
        assert m.label_of("logo", ["Company Logo", "mark"]) == "Company Logo"
        assert m.label_of("logo", ["logo", "mark"]) == "logo"
        assert "label_of" in m.__all__

    def test_no_kind_no_background_no_license_are_left_out(self):
        entry = m.build_entries(_parse(_v2({"a": {"file": "a.svg"}})), files_dir=None, source_kind="user")[0]
        assert not {"kind", "background", "license", "creditText", "copyrightHolder"} & set(entry)

    def test_type_comes_from_the_manifest_source_namespace(self):
        parsed = _parse(_v2({"a": {"file": "a.svg", "attrs": {"other": {"type": "service"},
                                                             "aws": {"type": 3}}}}, source="aws"))
        entry = m.build_entries(parsed, files_dir=None, source_kind="external", source_name="renamed")[0]
        assert (entry["_type"], entry["_source"]) == ("", "renamed") and "_category" not in entry

    def test_recolor_defaults(self):
        def protected(top, item):
            assets = {"a": {"file": "a.svg", **({} if item is None else {"recolor": item})}}
            data = _v2(assets, **({} if top is None else {"recolor": top}))
            return m.build_entries(_parse(data), files_dir=None, source_kind="external")[0]["_recolor_protected"]

        assert protected(None, None) is False
        assert protected(False, None) is True
        assert protected(False, True) is False
        assert protected(True, False) is True

    def test_force_protected(self):
        parsed = _parse(_v2({"a": {"file": "a.svg", "recolor": True}}))
        assert m.build_entries(parsed, files_dir=None, source_kind="user", force_protected=True)[0][
            "_recolor_protected"] is True

    def test_recolor_override_replaces_the_manifest_setting(self):
        parsed = _parse({"source": "aws", "recolorProtected": True, "icons": [
            {"file": "r.svg", "type": "resource"}, {"file": "s.svg", "type": "service"}]})
        entries = m.build_entries(parsed, files_dir=None, source_kind="external",
                                  recolor_override={"when": {"type": ["resource"]}})
        assert {e["_key"]: e["_recolor_protected"] for e in entries} == {"r": True, "s": False}
        all_protected = m.build_entries(_parse(_v2({"a": {"file": "a.svg", "recolor": True}})), files_dir=None,
                                        source_kind="external", recolor_override=True)
        assert all_protected[0]["_recolor_protected"] is True


# ---------------------------------------------------------------------------
# Writing and small rules
# ---------------------------------------------------------------------------


class TestWriting:
    def test_dump_manifest_key_order_and_none_left_out(self):
        items = {"b": {"file": "b.svg"}, "a": {"file": "a.svg"}}
        data = m.dump_manifest(source="s", items=items, description="d", license="MIT", managed_by="sdpm",
                               kind="icon", recolor=False)
        assert list(data) == ["$schema", "format", "source", "description", "license", "managedBy", "kind",
                              "recolor", "assets"]
        assert data["$schema"] == m.SCHEMA_URL and data["format"] == m.FORMAT_V2
        assert list(data["assets"]) == ["b", "a"]
        assert list(m.dump_manifest(source="s", items={})) == ["$schema", "format", "source", "assets"]

    def test_dump_manifest_writes_attrs_after_recolor(self):
        attrs = {"sdpm": {"importer": 2}}
        data = m.dump_manifest(source="s", items={}, recolor=False, attrs=attrs)
        assert list(data) == ["$schema", "format", "source", "recolor", "attrs", "assets"]
        assert data["attrs"] == attrs
        assert _parse(data).attrs == attrs

    @pytest.mark.parametrize("attrs,needle", [
        ({"bad ns": {}}, "'bad ns'"),
        ({"": {}}, "''"),
        ({"sdpm": 2}, "not an object"),
    ])
    def test_dump_manifest_refuses_bad_attrs(self, attrs, needle):
        with pytest.raises(ValueError) as excinfo:
            m.dump_manifest(source="s", items={}, attrs=attrs)
        assert needle in str(excinfo.value)

    @pytest.mark.parametrize("key,item,needle", [
        ("a.svg", {"file": "a.svg"}, "'a.svg'"),
        ("a\n", {"file": "a.svg"}, "'a\\n'"),
        ("a", {"file": "../a.svg"}, "'a'"),
        ("a", {"file": "/a.svg"}, "'a'"),
        ("a", {}, "file"),
        ("a", "a.svg", "not an object"),
    ])
    def test_dump_manifest_refuses_what_the_reader_drops(self, key, item, needle):
        with pytest.raises(ValueError) as excinfo:
            m.dump_manifest(source="s", items={"ok": {"file": "ok.svg"}, key: item})
        assert needle in str(excinfo.value)

    def test_web_item(self):
        item = m.web_item(ext=".png", key="logo", tags=["a"], description="d", kind="logo", background=None,
                          aspect_ratio=2.0, sdpm={"format": "png"})
        assert item == {"file": "logo.png", "tags": ["a"], "description": "d", "kind": "logo", "aspectRatio": 2.0,
                        "attrs": {"sdpm": {"format": "png"}}}
        assert list(item) == ["file", "tags", "description", "kind", "aspectRatio", "attrs"]
        bare = m.web_item(ext=".svg", key="x", tags=[], description="", kind=None, background="dark",
                          aspect_ratio=1, sdpm={})
        assert "kind" not in bare and bare["background"] == "dark" and "aliases" not in bare
        named = m.web_item(ext=".png", key="asset-1", tags=["a"], description="", kind=None, background=None,
                           aspect_ratio=1, sdpm={}, aliases=("ロゴ最終版", "logo"))
        assert list(named)[:3] == ["file", "aliases", "tags"] and named["aliases"] == ["ロゴ最終版", "logo"]
        assert "name" not in named

    @pytest.mark.parametrize("fn,members", [(m.check_kind, m.KINDS), (m.check_background, m.BACKGROUNDS)])
    def test_check_kind_and_background(self, fn, members):
        assert fn(None) is None and fn("") is None
        for value in members:
            assert fn(value) == value
        for bad in ("Icon", "logos", 3, ["icon"], "black"):
            with pytest.raises(AssetRejected) as excinfo:
                fn(bad)
            assert excinfo.value.code == "invalid_request"

    def test_strip_ext(self):
        assert [m.strip_ext(n) for n in ("a.svg", "a.png", "a.gif", "a.jpg", "a.jpeg", "a.SVG", "a.webp", "a")] == [
            "a", "a", "a", "a", "a", "a.SVG", "a.webp", "a"]

    def test_recolor_protected(self):
        assert m.recolor_protected(True, None) is True
        assert m.recolor_protected(False, "service") is False
        assert m.recolor_protected({"when": {}}, "service") is False
        assert m.recolor_protected({"when": {"type": ["service"]}}, "service") is True
        assert m.recolor_protected({"when": {"type": ["service"]}}, "resource") is False
        assert m.recolor_protected(None, "service") is False

    def test_kinds_are_re_exported_from_rules(self):
        assert m.KINDS is rules.KINDS and m.BACKGROUNDS is rules.BACKGROUNDS
        assert m.SDPM_NS == "sdpm"
        assert m.SDPM_FIELDS == ("format", "width", "height", "bytes", "sanitized", "uploadId", "createdAt",
                                 "updatedAt")


class TestProblemSummary:
    def test_none_without_problems(self):
        assert m.problem_summary("x", _parse(_v2({}))) is None

    def test_one_line_with_counts_and_the_first_problem(self):
        parsed = _parse(_v2({"a.svg": {"file": "a.svg"}, "b": "x", "c": {"file": "c.svg", "kind": "logos"}}))
        summary = m.problem_summary("/p/manifest.json", parsed)
        assert summary.startswith("asset manifest /p/manifest.json: skipped 2 items, dropped 1 value (first: assets.a.svg: ")
        assert "\n" not in summary

    def test_singular_and_values_only(self):
        parsed = _parse(_v2({"c": {"file": "c.svg", "kind": "logos", "background": "x"}}))
        assert m.problem_summary("l", parsed) == (
            "asset manifest l: dropped 2 values (first: assets.c.kind: not one of icon, logo, photo, "
            "illustration, diagram)")
        one = _parse(_v2({"b": "x"}))
        assert m.problem_summary("l", one).startswith("asset manifest l: skipped 1 item (first: ")


def test_manifest_imports_with_the_standard_library_only():
    # CDK's bundling imports this module with a bare python3: no site-packages.
    result = subprocess.run(
        [sys.executable, "-S", "-I", "-c",
         "import sys; sys.path.insert(0, 'sdpm'); import sdpm.knowledge.assets.manifest"],
        cwd=ROOT, capture_output=True, text=True,
    )
    assert result.returncode == 0, result.stderr
