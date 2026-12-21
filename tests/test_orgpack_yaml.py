# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""sdpm.knowledge.orgpack.yaml_reader: plain values only, and one-line refusals."""

import pytest

from sdpm.knowledge.orgpack.yaml_reader import YamlRefused, load_yaml


def _load(text: str, max_bytes: int = 1024):
    return load_yaml(text.encode("utf-8"), "pack.yaml", max_bytes)


def _refused(data, max_bytes: int = 1024) -> str:
    raw = data.encode("utf-8") if isinstance(data, str) else data
    with pytest.raises(YamlRefused) as info:
        load_yaml(raw, "pack.yaml", max_bytes)
    assert str(info.value) == info.value.reason
    return info.value.reason


def test_scalars_stay_strings():
    doc = _load("date: 2026-12-18\nno: no\nyes: yes\nfloat: 1.0\nnull: ~\nlist: [1, 2]\n")
    assert doc == {"date": "2026-12-18", "no": "no", "yes": "yes", "float": "1.0", "null": "~",
                   "list": ["1", "2"]}


def test_a_top_level_list_and_string_come_back():
    assert _load("- a\n- b\n") == ["a", "b"]
    assert _load("just text\n") == "just text"


def test_anchor_is_refused():
    assert _refused("a: &x 1\n") == "pack.yaml: line 1: anchors, aliases and tags are not accepted"


def test_alias_is_refused():
    assert _refused("a: 1\nb: *x\n") == "pack.yaml: line 2: anchors, aliases and tags are not accepted"


def test_tag_is_refused():
    reason = _refused("name: ok\nx: !!python/object:os.system ls\n")
    assert reason == "pack.yaml: line 2: anchors, aliases and tags are not accepted"


def test_duplicate_key_is_refused_with_its_line():
    assert _refused("name: a\nversion: '1'\nname: b\n") == "pack.yaml: line 3: key 'name' appears twice"


def test_duplicate_key_in_a_nested_mapping_is_refused():
    assert _refused("hide:\n  styles: [a]\n  styles: [b]\n") == "pack.yaml: line 3: key 'styles' appears twice"


def test_larger_than_the_limit_is_not_parsed():
    assert _refused("a: " + "x" * 2048, max_bytes=2048) == "pack.yaml: larger than 2 KiB"


def test_exactly_the_limit_is_read():
    text = "a: " + "x" * (2048 - 3)
    assert _load(text, max_bytes=2048) == {"a": "x" * 2045}


def test_invalid_utf8_is_refused():
    assert _refused(b"name: \xff\xfe\n") == "pack.yaml: is not UTF-8 text"


def test_two_documents_are_refused():
    reason = _refused("a: 1\n---\nb: 2\n")
    assert reason.startswith("pack.yaml: line 2: ")


def test_a_syntax_error_names_the_line():
    reason = _refused("a: 1\nb: [unclosed\n")
    assert reason.startswith("pack.yaml: line ")
    assert "\n" not in reason


def test_nesting_deeper_than_the_limit_is_refused():
    reason = _refused("format: 1\nhide: " + "[" * 500 + "]" * 500, max_bytes=2048)
    assert reason == "pack.yaml: line 2: lists and mappings nested more than 32 deep"


def test_block_nesting_deeper_than_the_limit_is_refused():
    text = "".join("  " * i + "k:\n" for i in range(40)) + "  " * 40 + "v\n"
    assert _refused(text, max_bytes=4096) == "pack.yaml: line 33: lists and mappings nested more than 32 deep"


def test_nesting_up_to_the_limit_is_read():
    # The top-level mapping is the first level, so 31 lists inside it make 32.
    value: list = []
    for _ in range(30):
        value = [value]
    assert _load("a: " + "[" * 31 + "]" * 31) == {"a": value}
