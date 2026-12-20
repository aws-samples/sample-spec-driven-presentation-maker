# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Read ``pack.yaml`` and ``policy.yaml``: plain YAML values, nothing else.

The loader is a :class:`yaml.BaseLoader`, so every scalar comes back as a string:
``2026-12-18`` stays a string instead of becoming a date, and ``no`` stays a string instead
of becoming ``False``. Callers convert the values they need (such as ``format``).

Anchors, aliases and tags are refused before anything is loaded: aliases can expand a small
file into a very large value, and tags name the type to build. A key written twice in one
mapping is refused, so the file means exactly one thing. A file larger than its limit is
not parsed, and lists and mappings nested deeper than :data:`.limits.MAX_YAML_DEPTH` are
refused before the loader, which recurses once per level, reaches them. Every refusal is one line, ``<label>: line N: <what>``.
"""

from __future__ import annotations

import yaml
from yaml.constructor import ConstructorError

from .limits import MAX_YAML_DEPTH


class YamlRefused(ValueError):
    """The YAML could not be read; ``reason`` is one line naming the file and the line."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


class _Loader(yaml.BaseLoader):
    """A :class:`yaml.BaseLoader` that refuses a key written twice in one mapping."""

    def construct_mapping(self, node, deep=False):
        seen = set()
        for key_node, _value in node.value:
            key = self.construct_object(key_node, deep=deep)
            try:
                duplicate = key in seen
            except TypeError:
                raise ConstructorError("while constructing a mapping", node.start_mark,
                                       "found unhashable key", key_node.start_mark) from None
            if duplicate:
                raise ConstructorError(None, None, f"key '{key}' appears twice", key_node.start_mark)
            seen.add(key)
        return super().construct_mapping(node, deep=deep)


_REFUSED_TOKENS = (yaml.AnchorToken, yaml.AliasToken, yaml.TagToken)
_OPEN_TOKENS = (yaml.FlowSequenceStartToken, yaml.FlowMappingStartToken,
                yaml.BlockSequenceStartToken, yaml.BlockMappingStartToken)
_CLOSE_TOKENS = (yaml.FlowSequenceEndToken, yaml.FlowMappingEndToken, yaml.BlockEndToken)


def _reason(label: str, error: yaml.YAMLError) -> str:
    """One line for ``error``: ``<label>: line N: <problem>``, or ``<label>: <problem>``."""
    mark = getattr(error, "problem_mark", None)
    problem = getattr(error, "problem", None) or str(error)
    if mark is None:
        return f"{label}: {problem}"
    return f"{label}: line {mark.line + 1}: {problem}"


def load_yaml(data: bytes, label: str, max_bytes: int) -> str | list | dict | None:
    """The value of the single YAML document in ``data``; every scalar is a ``str``.

    ``label`` names the file in the reason (``pack.yaml``). An empty document is ``None``.

    Raises:
        YamlRefused: ``data`` is larger than ``max_bytes``, is not UTF-8, holds an anchor,
            alias or tag, nests lists and mappings too deeply, writes a key twice in one
            mapping, holds more than one document, or is not YAML.
    """
    if len(data) > max_bytes:
        raise YamlRefused(f"{label}: larger than {max_bytes // 1024} KiB")
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        raise YamlRefused(f"{label}: is not UTF-8 text") from None
    depth = 0
    try:
        for token in yaml.scan(text, Loader=_Loader):
            if isinstance(token, _REFUSED_TOKENS):
                raise YamlRefused(
                    f"{label}: line {token.start_mark.line + 1}: anchors, aliases and tags are not accepted")
            if isinstance(token, _OPEN_TOKENS):
                depth += 1
                if depth > MAX_YAML_DEPTH:
                    raise YamlRefused(f"{label}: line {token.start_mark.line + 1}: "
                                      f"lists and mappings nested more than {MAX_YAML_DEPTH} deep")
            elif isinstance(token, _CLOSE_TOKENS):
                depth -= 1
        # _Loader is a BaseLoader: it builds strings, lists and dicts only.
        return yaml.load(  # nosec B506 # nosemgrep: python.lang.security.deserialization.avoid-pyyaml-load.avoid-pyyaml-load
            text, Loader=_Loader)
    except yaml.YAMLError as error:
        raise YamlRefused(_reason(label, error)) from None
    except RecursionError:
        raise YamlRefused(f"{label}: lists and mappings nested too deeply") from None
