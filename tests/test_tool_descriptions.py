# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Tool descriptions are the one text every MCP client sends the model on every turn.

Contract: a description says when to call the tool (and names the guide that has the
details); the meaning of each argument lives on the argument itself (schema property
description); formats, examples and internal structures live in guides or role documents.
"""

import asyncio
import inspect
import json
import re
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[1]
_LOCAL = _ROOT / "servers" / "local"

# Per-tool ceiling on the description text. run_python carries its helper list because
# a composer calls it on nearly every turn and must not pay a round trip to learn it.
# search_assets says the user's own assets are named and tagged in the user's language;
# without that sentence agents searched only English words for Japanese-tagged assets.
_DESC_MAX = {"run_python": 700, "read_guides": 700, "hearing": 600, "search_assets": 580}
_DESC_MAX_DEFAULT = 560
_TOTAL_MAX = 16_000  # description + schema, all tools, characters (~4K tokens); ACP adds hearing


_REMOTE = _ROOT / "servers" / "remote"


def _load(name: str, path: Path, extra_paths: list[Path]):
    # Load under a private module name: servers/local/server.py and
    # servers/remote/server.py share the name ``server``.
    import importlib.util

    added = [str(p) for p in extra_paths if str(p) not in sys.path]
    for p in reversed(added):
        sys.path.insert(0, p)
    try:
        spec = importlib.util.spec_from_file_location(name, path)
        module = importlib.util.module_from_spec(spec)
        assert spec.loader is not None
        sys.modules[name] = module
        spec.loader.exec_module(module)
        return module
    finally:
        for p in added:
            sys.path.remove(p)


def _tools(module) -> dict:
    return {t.name: t for t in asyncio.run(module.mcp.list_tools())}


@pytest.fixture(scope="module")
def local_server():
    return _load("sdpm_local_server_desc_test", _LOCAL / "server.py", [_LOCAL, _ROOT / "sdpm"])


@pytest.fixture(scope="module")
def local_tools(local_server):
    return _tools(local_server)


@pytest.fixture(scope="module")
def acp_tools():
    return _tools(_load("sdpm_acp_server_desc_test", _LOCAL / "server_acp.py", [_LOCAL, _ROOT / "sdpm"]))


@pytest.fixture(scope="module")
def remote_tools():
    from unittest.mock import MagicMock, patch

    pytest.importorskip("boto3")
    env = {
        "DECKS_TABLE": "decks-test", "PPTX_BUCKET": "pptx-test", "RESOURCE_BUCKET": "resource-test",
        "KB_SSM_PARAM": "/sdpm/kb-id", "VECTOR_BUCKET_NAME": "vectors-test",
        "VECTOR_INDEX_NAME": "index-test", "AWS_DEFAULT_REGION": "ap-northeast-1",
    }
    with patch.dict("os.environ", env), patch("boto3.client", lambda *a, **k: MagicMock()):
        try:
            module = _load("sdpm_remote_server_desc_test", _REMOTE / "server.py", [_ROOT, _REMOTE, _ROOT / "sdpm"])
        except Exception as e:  # pragma: no cover - environment-dependent
            pytest.skip(f"servers/remote/server.py not importable here: {e}")
    return _tools(module)


@pytest.fixture(scope="module", params=["local", "acp", "remote"])
def any_server_tools(request, local_tools, acp_tools, remote_tools):
    return {"local": local_tools, "acp": acp_tools, "remote": remote_tools}[request.param]


def test_every_argument_carries_a_description(any_server_tools):
    missing = []
    for name, tool in any_server_tools.items():
        for prop, schema in tool.input_schema.get("properties", {}).items():
            if not schema.get("description"):
                missing.append(f"{name}.{prop}")
    assert not missing, missing


def test_descriptions_do_not_restate_arguments_or_returns(any_server_tools):
    offenders = [n for n, t in any_server_tools.items() if re.search(r"^\s*(Args|Returns):", t.description or "", re.M)]
    assert not offenders, offenders


def test_description_budget(any_server_tools):
    over = {
        n: len(t.description or "")
        for n, t in any_server_tools.items()
        if len(t.description or "") > _DESC_MAX.get(n, _DESC_MAX_DEFAULT)
    }
    assert not over, over
    sizes = {n: len(t.description or "") + len(json.dumps(t.input_schema, ensure_ascii=False)) for n, t in any_server_tools.items()}
    assert sum(sizes.values()) <= _TOTAL_MAX, (sum(sizes.values()), sorted(sizes.items(), key=lambda kv: -kv[1]))


def test_guide_pointers_name_existing_guides(any_server_tools):
    guides = {p.stem for p in (_ROOT / "sdpm" / "references" / "guides").glob("*.md")}
    for name, tool in any_server_tools.items():
        for ref in re.findall(r'read_guides\(\[([^\]]*)\]\)', tool.description or ""):
            for g in re.findall(r'"([a-z-]+)"', ref):
                assert g in guides, f"{name} points at unknown guide {g}"


def test_hearing_matches_the_cloud_tool(acp_tools):
    """The local ACP hearing and the cloud Strands hearing take the same questions."""
    import importlib.util

    pytest.importorskip("strands")
    # Loaded by path: agent/tools would shadow servers/remote's top-level tools package.
    spec = importlib.util.spec_from_file_location("agent_hearing_tool", _ROOT / "agent" / "tools" / "hearing_tool.py")
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)

    cloud = module.hearing.tool_spec["inputSchema"]["json"]
    local = acp_tools["hearing"].input_schema
    for schema in (cloud, local):
        assert set(schema["properties"]) == {"q0", "q1", "q2", "q3"}
        assert schema["required"] == ["q0"]
        q0 = schema["properties"]["q0"]["description"]
        for key in ("header", "label", "description", "recommended"):
            assert key in q0, key
        assert "inference" not in json.dumps(schema)


def test_the_catalogue_is_list_guides_not_a_description(local_tools):
    # A description fixed at import time could never carry a user's own guides.
    doc = local_tools["read_guides"].description
    for g in (p.stem for p in (_ROOT / "sdpm" / "references" / "guides").glob("*.md")):
        assert g not in doc, g
    assert "list_guides" in doc
    assert "Which guides exist" in local_tools["list_guides"].description


def test_entry_tools_are_the_only_ones_that_start_a_request(any_server_tools):
    starters = {n for n, t in any_server_tools.items() if re.search(r"\b[Cc]all (it|this) (first|before)|[Cc]all first|Start here", t.description or "")}
    entries = {"start_presentation", "start_composing", "start_style"}
    assert starters <= entries and "start_presentation" in starters, starters


def test_list_styles_takes_no_arguments(any_server_tools):
    """The orchestrator gets the styles from list_styles alone; start_presentation returns templates.

    list_styles lists every style the user has not hidden; there is nothing to widen.
    start_presentation may route to start_style, but does not describe the style listing."""
    tool = any_server_tools["list_styles"]
    assert "start_presentation" not in tool.description
    assert not tool.input_schema.get("properties")
    entry = any_server_tools["start_presentation"].description
    assert "list_styles" not in entry and "pinned" not in entry


def test_contract_functions_are_annotated_not_docstring_args():
    from sdpm import tools

    for name, fn in inspect.getmembers(tools, inspect.isfunction):
        if fn.__module__ != tools.__name__ or name.startswith("_"):
            continue
        for p in inspect.signature(fn).parameters.values():
            assert "Field(" in str(p.annotation) or "Annotated" in str(p.annotation), f"{name}.{p.name}"


def _public_functions(module) -> set[str]:
    return {n for n, f in inspect.getmembers(module, inspect.isfunction)
            if f.__module__ == module.__name__ and not n.startswith("_")}


# The tools each server implements for its own transport (a local process or the
# AgentCore Code Interpreter), and the documented Layer 3 differences
# (docs/en/architecture.md): the remote's preview and optional KB search. Since #829 the
# remote binds every contract tool.
_SANDBOX_TOOLS = {"run_python", "run_style_python"}
_REMOTE_ONLY = {"get_preview", "search_slides"}
_REMOTE_UNBOUND: set[str] = set()


def test_both_servers_expose_the_tool_contract_and_nothing_else(local_tools, remote_tools):
    """Every tool is defined once in sdpm.tools; a server-only tool (as fence_turn was)
    cannot appear on either server without being added to the lists above."""
    from sdpm import tools
    from sdpm.tools.attachment import contracts

    contract = _public_functions(tools) | _public_functions(contracts)

    assert set(local_tools) == contract | _SANDBOX_TOOLS
    assert set(remote_tools) == (contract - _REMOTE_UNBOUND) | _SANDBOX_TOOLS | _REMOTE_ONLY


def test_search_assets_takes_the_same_arguments_on_both_servers(local_tools, remote_tools):
    assert local_tools["search_assets"].input_schema == remote_tools["search_assets"].input_schema


_ARRAYS = {"queries": 10, "source_filter": 50, "kind_filter": 50, "theme_filter": 50, "tag_filter": 50}


def test_search_assets_arrays_are_plain_bounded_arrays(local_tools):
    schema = local_tools["search_assets"].input_schema
    assert set(schema["properties"]) == {*_ARRAYS, "limit"}
    for arg, most in _ARRAYS.items():
        prop = schema["properties"][arg]
        assert (prop["type"], prop["items"], prop["maxItems"], prop["default"]) == (
            "array", {"type": "string"}, most, []), arg
    text = json.dumps(schema)
    assert not any(k in text for k in ('"anyOf"', '"oneOf"', '"allOf"')), text
    limit = schema["properties"]["limit"]
    assert (limit["type"], limit["minimum"], limit["maximum"], limit["default"]) == ("integer", 1, 100, 20)


def _one_entry(monkeypatch):
    from sdpm.knowledge import assets

    entry = {"_key": "lambda", "_source": "aws", "_kind": "builtin", "label": "lambda", "tags": ["Compute"],
             "aliases": [], "description": "", "kind": "icon", "background": "dark"}
    monkeypatch.setattr(assets, "_load_manifests", lambda: [entry])
    monkeypatch.setattr(assets, "source_descriptions", lambda: {})
    monkeypatch.setattr(assets, "get_disabled_asset_sources", lambda: [])
    monkeypatch.setattr(assets, "catalog_installed", lambda: True)


def _call(local_server, arguments):
    result = asyncio.run(local_server.mcp.call_tool("search_assets", arguments))
    assert not result.is_error, result
    return result.structured_content or json.loads(result.content[0].text)


def test_search_assets_accepts_a_string_through_mcp(local_server, monkeypatch):
    _one_entry(monkeypatch)
    for queries in ("lambda", ["lambda"]):
        answer = _call(local_server, {"queries": queries})
        assert [m["ref"] for m in answer["results"][0]["matches"]] == ["assets:aws/lambda"]


@pytest.mark.parametrize("arg,value", [
    ("source_filter", "aws"), ("kind_filter", "icon"), ("theme_filter", "dark"), ("tag_filter", "compute")])
def test_each_filter_accepts_a_string_through_mcp(local_server, monkeypatch, arg, value):
    _one_entry(monkeypatch)
    for given in (value, [value]):
        answer = _call(local_server, {arg: given})
        assert [i["ref"] for i in answer["listing"]["items"]] == ["assets:aws/lambda"], answer


@pytest.mark.parametrize("arguments", [{"limit": 0}, {"limit": 101}, {"tag_filter": ["x"] * 51}])
def test_search_assets_bounds_are_checked_by_mcp(local_server, monkeypatch, arguments):
    from pydantic import ValidationError

    _one_entry(monkeypatch)
    with pytest.raises(Exception) as caught:
        asyncio.run(local_server.mcp.call_tool("search_assets", arguments))
    assert isinstance(caught.value, ValidationError) or isinstance(caught.value.__cause__, ValidationError)
