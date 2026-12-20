# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""sdpm.knowledge.orgpack.meta: the shape rules of pack.yaml and policy.yaml."""

import pytest

from sdpm.knowledge.orgpack import limits
from sdpm.knowledge.orgpack.meta import PackMeta, PolicyDoc, read_pack_yaml, read_policy_yaml

_PACK = 'format: 1\nname: Acme\nversion: "2026.12.1"\n'


def _pack(text: str):
    return read_pack_yaml(text.encode("utf-8"))


def _policy(text: str):
    return read_policy_yaml(text.encode("utf-8"))


def _pack_problems(text: str) -> list[str]:
    meta, problems = _pack(text)
    assert meta is None
    return problems


def _policy_problems(text: str) -> list[str]:
    doc, problems = _policy(text)
    assert doc is None
    return problems


# --- pack.yaml -------------------------------------------------------------------------


def test_a_valid_pack_yaml():
    meta, problems = _pack(_PACK + "description: |\n  Acme's standard decks\n  for everyone\n")
    assert problems == []
    assert meta == PackMeta(format=1, name="Acme", version="2026.12.1",
                            description="Acme's standard decks\nfor everyone\n")


def test_description_is_optional():
    meta, problems = _pack(_PACK)
    assert problems == [] and meta.description == ""


def test_pack_yaml_top_level_must_be_a_mapping():
    assert _pack_problems("- a\n") == ["pack.yaml: the top level must be a mapping"]


def test_pack_yaml_refused_by_the_yaml_reader():
    assert _pack_problems("name: &a Acme\n") == ["pack.yaml: line 1: anchors, aliases and tags are not accepted"]


def test_pack_yaml_size_limit():
    assert _pack_problems(_PACK + "description: " + "x" * limits.MAX_PACK_YAML_BYTES) == [
        "pack.yaml: larger than 16 KiB"]


def test_format_is_required():
    assert _pack_problems('name: Acme\nversion: "1"\n') == ["pack.yaml: format is required"]


@pytest.mark.parametrize("value", ["0", "1.0", "one", "[1]", "-1"])
def test_format_must_be_1(value):
    assert _pack_problems(f'format: {value}\nname: Acme\nversion: "1"\n') == ["pack.yaml: format must be 1"]


def test_a_newer_format_is_the_only_problem():
    assert _pack_problems("format: 2\nhomepage: x\n") == [
        "pack.yaml: format 2 is newer than this version reads (1); update sdpm"]


def test_unknown_key_is_refused():
    assert _pack_problems(_PACK + "homepage: https://example.com\n") == [
        "pack.yaml: homepage: is not a key of format 1"]


def test_name_is_required():
    assert _pack_problems('format: 1\nversion: "1"\n') == ["pack.yaml: name is required"]


@pytest.mark.parametrize("value", ['""', "x" * 61, "[a]"])
def test_name_length_and_type(value):
    assert _pack_problems(f'format: 1\nname: {value}\nversion: "1"\n') == [
        "pack.yaml: name must be 1 to 60 characters"]


def test_name_of_60_characters_is_accepted():
    assert _pack(f'format: 1\nname: {"x" * 60}\nversion: "1"\n')[1] == []


def test_name_with_a_control_character_is_refused():
    assert _pack_problems('format: 1\nname: "Ac\\tme"\nversion: "1"\n') == [
        "pack.yaml: name must not hold control characters"]


def test_version_is_required():
    assert _pack_problems("format: 1\nname: Acme\n") == ["pack.yaml: version is required"]


@pytest.mark.parametrize("value", ['"1 0"', '"v1/2"', '""', "x" * 33])
def test_version_pattern(value):
    problems = _pack_problems(f"format: 1\nname: Acme\nversion: {value}\n")
    assert len(problems) == 1 and problems[0].startswith("pack.yaml: version must be 1 to 32 characters")


def test_description_length():
    problems = _pack_problems(_PACK + f"description: {'x' * 501}\n")
    assert problems == ["pack.yaml: description must be text of at most 500 characters"]


def test_description_with_a_control_character_other_than_a_line_break_is_refused():
    assert _pack_problems(_PACK + 'description: "a\\tb"\n') == [
        "pack.yaml: description must not hold control characters other than line breaks"]


def test_every_pack_problem_is_collected():
    problems = _pack_problems("format: 1\nhomepage: x\n")
    assert problems == ["pack.yaml: homepage: is not a key of format 1", "pack.yaml: name is required",
                        "pack.yaml: version is required"]


# --- policy.yaml -----------------------------------------------------------------------


_POLICY = """format: 1
hide:
  styles: [aws-dark, racing]
  templates: [blank-light]
  themes: [gruvbox]
  assetSources: [material]
  assets: ["aws/Arch_Amazon-Lightsail", "acme/logos/main"]
defaultStyle: acme-standard
defaultTemplate: acme-16x9
defaultTheme: acme
"""


def test_a_valid_policy_yaml():
    doc, problems = _policy(_POLICY)
    assert problems == []
    assert doc == PolicyDoc(
        hide={"styles": ("aws-dark", "racing"), "templates": ("blank-light",), "themes": ("gruvbox",),
              "assetSources": ("material",), "assets": ("aws/Arch_Amazon-Lightsail", "acme/logos/main")},
        default_style="acme-standard", default_template="acme-16x9", default_theme="acme")


def test_a_policy_with_only_format_hides_nothing():
    doc, problems = _policy("format: 1\n")
    assert problems == []
    assert doc.hide == {"styles": (), "templates": (), "themes": (), "assetSources": (), "assets": ()}
    assert (doc.default_style, doc.default_template, doc.default_theme) == (None, None, None)


def test_policy_yaml_top_level_must_be_a_mapping():
    assert _policy_problems("text\n") == ["policy.yaml: the top level must be a mapping"]


def test_policy_yaml_size_limit():
    assert _policy_problems("format: 1\n#" + "x" * limits.MAX_POLICY_YAML_BYTES) == [
        "policy.yaml: larger than 64 KiB"]


def test_policy_format_is_required():
    assert _policy_problems("hide: {}\n") == ["policy.yaml: format is required"]


def test_policy_format_must_be_1():
    assert _policy_problems("format: x\n") == ["policy.yaml: format must be 1"]


def test_policy_newer_format():
    assert _policy_problems("format: 3\n") == [
        "policy.yaml: format 3 is newer than this version reads (1); update sdpm"]


def test_policy_unknown_key():
    assert _policy_problems("format: 1\ndefaultFont: x\n") == ["policy.yaml: defaultFont: is not a key of format 1"]


def test_policy_unknown_hide_key():
    assert _policy_problems("format: 1\nhide:\n  fonts: [a]\n") == [
        "policy.yaml: hide.fonts: is not a key of format 1"]


def test_hide_must_be_a_mapping():
    assert _policy_problems("format: 1\nhide: [a]\n") == ["policy.yaml: hide must be a mapping"]


@pytest.mark.parametrize("value", ["aws-dark", "[[a]]", "{a: b}"])
def test_hide_values_are_lists_of_names(value):
    assert _policy_problems(f"format: 1\nhide:\n  styles: {value}\n") == [
        "policy.yaml: hide.styles must be a list of names"]


@pytest.mark.parametrize("key", ["styles", "templates", "themes", "assetSources", "assets"])
def test_hide_list_limits(key, monkeypatch):
    monkeypatch.setitem(limits.MAX_HIDDEN, key, 2)
    names = ["aws/a", "aws/b", "aws/c"]
    problems = _policy_problems(f"format: 1\nhide:\n  {key}: [{', '.join(names)}]\n")
    assert problems == [f"policy.yaml: hide.{key} lists more than 2 names"]


def test_hide_list_limits_are_the_design_numbers():
    assert limits.MAX_HIDDEN == {"styles": 200, "templates": 200, "themes": 200, "assetSources": 50, "assets": 2000}


def test_a_name_listed_twice_is_refused():
    assert _policy_problems("format: 1\nhide:\n  styles: [x, y, x]\n") == [
        "policy.yaml: hide.styles: 'x' is listed twice"]


def test_hidden_asset_needs_a_source_and_a_key():
    assert _policy_problems("format: 1\nhide:\n  assets: [lightsail]\n") == [
        "policy.yaml: hide.assets: 'lightsail' is not <source>/<key>"]


def test_hidden_asset_source_must_be_a_source_name():
    assert _policy_problems("format: 1\nhide:\n  assets: [AWS/x]\n") == [
        "policy.yaml: hide.assets: 'AWS/x': 'AWS' is not an asset source name"]


@pytest.mark.parametrize("key", ["../x", "x.svg", ".hidden", "a:b"])
def test_hidden_asset_key_must_be_a_reference_key(key):
    assert _policy_problems(f'format: 1\nhide:\n  assets: ["aws/{key}"]\n') == [
        f"policy.yaml: hide.assets: 'aws/{key}': '{key}' is not an asset key"]


def test_hidden_asset_splits_at_the_first_slash():
    doc, problems = _policy("format: 1\nhide:\n  assets: [acme/logos/main]\n")
    assert problems == [] and doc.hide["assets"] == ("acme/logos/main",)


@pytest.mark.parametrize("key", ["defaultStyle", "defaultTemplate", "defaultTheme"])
def test_defaults_are_names(key):
    assert _policy_problems(f"format: 1\n{key}: [a]\n") == [f"policy.yaml: {key} must be a name"]


def test_every_policy_problem_is_collected():
    problems = _policy_problems("format: 1\nextra: 1\nhide:\n  styles: [a, a]\ndefaultTheme: {a: b}\n")
    assert problems == ["policy.yaml: extra: is not a key of format 1", "policy.yaml: hide.styles: 'a' is listed twice",
                        "policy.yaml: defaultTheme must be a name"]
