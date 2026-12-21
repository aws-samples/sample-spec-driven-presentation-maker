# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Remote MCP server: per-user asset search and build-time resolution of user assets.

AwsStorage runs on the in-memory S3 client and DynamoDB table of
tests/user_library_fakes.py. The four build paths (generate_pptx, run_python's PPTX
refresh, refresh_html_deck, finalize_html_deck) are checked with a probe in place of
the engine call: it runs inside the build's asset scope and records what resolves.
"""

import ast
import json
import logging
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from sdpm import api as sdpm_api
from sdpm.knowledge.assets import asset_kind, assets_dir_scope, check_asset_exists, resolve_asset_path
from sdpm.knowledge.assets.validation import inspect_asset
from shared import user_assets
from storage.aws import AwsStorage
from org_pack_fakes import seed_org_pack
from test_remote_html import SLIDES, FakeStorage, _seed_html_deck, remote_server
from tools import assets as remote_assets
from tools import generate as generate_mod
from tools import html_deck, template_html_cache
from user_library_fakes import FakeS3, FakeTable

PPTX = "pptx-bucket"
RESOURCE = "resource-bucket"
_ROOT = Path(__file__).resolve().parents[1]
_TEMPLATE = _ROOT / "sdpm" / "templates" / "blank-dark.pptx"
_LOGO = b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 320 100"><rect width="320" height="100"/></svg>'
_BUILTIN_SVG = b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"><circle r="4"/></svg>'
_AWS_MANIFEST = {"description": "AWS icons", "recolorProtected": {"when": {"type": ["service"]}}, "icons": [
    {"name": "Lambda", "file": "Arch_AWS-Lambda_48.svg", "type": "service", "tags": ["compute", "logo"]},
    {"name": "S3 Bucket", "file": "Res_Bucket_48.svg", "type": "resource", "tags": ["storage"]},
]}


class _Stop(Exception):
    """Raised by the probe after it looked at the build's asset scope."""


@pytest.fixture(autouse=True)
def _isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "cfg"))
    monkeypatch.setattr(user_assets, "_catalog_cache", {})
    monkeypatch.setattr(user_assets, "_sleep", lambda s: None)


@pytest.fixture()
def cloud():
    """Built-in catalog in the resource bucket; u1 owns my-co/logo, u2 owns their-co/logo."""
    s3 = FakeS3({RESOURCE: {
        "assets/aws/manifest.json": json.dumps(_AWS_MANIFEST).encode(),
        "assets/aws/Arch_AWS-Lambda_48.svg": _BUILTIN_SVG,
        "assets/aws/Res_Bucket_48.svg": _BUILTIN_SVG,
        "templates/blank-dark.pptx": _TEMPLATE.read_bytes(),
    }, PPTX: {}})
    table = FakeTable()
    _add(s3, table, "u1", "my-co", "logo", description="Company logo", tags=["brand"])
    _add(s3, table, "u2", "their-co", "logo")
    return s3, table


def _add(s3, table, sub, source, name, data=_LOGO, filename="source.svg", upload_id=None, **meta):
    item = {"key": name, "uploadId": upload_id or (name.encode().hex() + "0" * 32)[:32],
            "tags": meta.get("tags", []), "description": meta.get("description", "")}
    record, _ = user_assets.register(s3, PPTX, table, sub, source, item, inspect_asset(data, filename), now="t")
    return record


def _storage(cloud) -> AwsStorage:
    s3, table = cloud
    return AwsStorage(table, s3, PPTX, RESOURCE)


def _body(cloud, sub, source, name) -> bytes:
    s3, table = cloud
    return s3.buckets[PPTX][user_assets.get_record(table, sub, source, name)["s3Key"]]


# --- search ---------------------------------------------------------------------


def test_search_includes_the_callers_assets_only(cloud):
    storage = _storage(cloud)
    result = remote_assets.search_assets(["logo"], storage, "u1")
    assert set(result) == {"results"}
    [group] = result["results"]
    assert set(group) == {"query", "matches", "total"}
    # Tags are not matched: the built-in Lambda tagged "logo" is not found by the word.
    assert [m["ref"] for m in group["matches"]] == ["assets:my-co/logo"]
    assert group["matches"][0] == {
        "ref": "assets:my-co/logo", "owner": "user", "description": "Company logo", "size_hint": "w:100 h:31",
        "tags": ["brand"]}
    [builtin] = remote_assets.search_assets(["lambda"], storage, "u1")["results"][0]["matches"]
    assert builtin == {
        "ref": "assets:aws/Arch_AWS-Lambda_48", "owner": "builtin", "label": "Lambda", "type": "service",
        "tags": ["compute", "logo"]}
    their = remote_assets.search_assets(["logo"], storage, "u2")["results"][0]["matches"]
    assert [m["ref"] for m in their] == ["assets:their-co/logo"]


def test_search_kind_filter_keeps_assets_without_a_kind_and_matches_description(cloud):
    storage = _storage(cloud)
    found = remote_assets.search_assets(["company"], storage, "u1", kind_filter="logo")["results"][0]["matches"]
    assert [m["ref"] for m in found] == ["assets:my-co/logo"]
    wrong = remote_assets.search_assets(["company"], storage, "u1", kind_filter="general")
    assert wrong["results"] == [] and wrong["allowed"] == {"kind_filter": ["icon", "logo", "photo", "illustration", "diagram"]}


def test_search_empty_query_lists_sources(cloud):
    result = remote_assets.search_assets([], _storage(cloud), "u1")
    assert result == {"sources": [
        {"source": "aws", "owner": "builtin", "count": 2, "description": "AWS icons",
         "tags": ["compute", "logo", "storage"]},
        {"source": "my-co", "owner": "user", "count": 1, "tags": ["brand"]},
    ]}


def test_search_leaves_disabled_sources_out(cloud):
    s3, table = cloud
    user_assets.set_enabled(table, "u1", "my-co", False)
    storage = _storage(cloud)
    assert remote_assets.search_assets(["logo"], storage, "u1")["results"][0]["matches"] == []
    listing = remote_assets.search_assets([], storage, "u1", tag_filter="logo")["listing"]
    assert [i["ref"] for i in listing["items"]] == ["assets:aws/Arch_AWS-Lambda_48"]
    named = remote_assets.search_assets(["logo"], storage, "u1", source_filter="my-co")
    assert named["results"] == [] and named["allowed"] == {"source_filter": ["aws"]}
    # A tag only a disabled source has is not a known tag.
    tagged = remote_assets.search_assets([], storage, "u1", tag_filter="brand")
    assert tagged["results"] == [] and "tag_filter 'brand'" in tagged["error"]
    user_assets.set_enabled(table, "u1", "aws", False)
    assert remote_assets.search_assets([], storage, "u1") == {"sources": [], "all_disabled": True}
    # Disabling is per user.
    assert len(remote_assets.search_assets(["logo"], storage, "u2")["results"][0]["matches"]) == 1
    assert len(remote_assets.search_assets(["lambda"], storage, "u2")["results"][0]["matches"]) == 1


@pytest.mark.parametrize("broken", ["builtin_asset_catalog", "disabled_asset_sources"])
def test_search_without_catalog_or_disabled_list_is_an_error(cloud, monkeypatch, broken):
    storage = _storage(cloud)
    monkeypatch.setattr(storage, broken, MagicMock(side_effect=RuntimeError("down")))
    result = remote_assets.search_assets(["logo"], storage, "u1")
    assert result["results"] == [] and result["sources"] == [] and result["error"]
    assert "query" not in result


def test_search_user_assets_failure_returns_builtins_with_a_warning(cloud, monkeypatch):
    s3, table = cloud
    user_assets.set_enabled(table, "u1", "aws", False)
    storage = _storage(cloud)
    monkeypatch.setattr(storage, "user_asset_entries", MagicMock(side_effect=RuntimeError("down")))
    result = remote_assets.search_assets([], storage, "u1")
    assert result["warning"] and result["sources"] == []
    monkeypatch.setattr(storage, "disabled_asset_sources", lambda user_id: [])
    result = remote_assets.search_assets(["lambda"], storage, "u1")
    assert [m["ref"] for m in result["results"][0]["matches"]] == ["assets:aws/Arch_AWS-Lambda_48"]
    assert result["warning"]
    # A tag of the unreadable user assets is unknown: the error carries the warning too.
    result = remote_assets.search_assets([], storage, "u1", tag_filter="brand")
    assert result["results"] == [] and "tag_filter 'brand'" in result["error"] and result["hint"]
    assert result["warning"]


def test_server_tool_passes_the_caller(cloud, monkeypatch):
    monkeypatch.setattr(remote_server, "_storage", _storage(cloud))
    monkeypatch.setattr(remote_server, "_get_user_id", lambda: "u2")
    result = json.loads(remote_server.search_assets(queries=["logo"]))
    assert "assets:their-co/logo" in [m["ref"] for m in result["results"][0]["matches"]]
    _add(*cloud, "u2", "their-co", "ロゴ", tags=["ロゴ"])
    raw = remote_server.search_assets(queries=["ロゴ"])
    assert "ロゴ" in raw  # ensure_ascii=False: Japanese is sent as is
    from sdpm import tools as contract

    assert " ".join(remote_server.search_assets.__doc__.split()) == " ".join(contract.search_assets.__doc__.split())


def test_aws_storage_asset_methods(cloud):
    s3, table = cloud
    storage = _storage(cloud)
    entries, descriptions = storage.builtin_asset_catalog()
    assert {e["_source"] for e in entries} == {"aws"} and descriptions == {"aws": "AWS icons"}
    assert storage.disabled_asset_sources("u1") == []
    [entry] = storage.user_asset_entries("u1")
    assert (entry["_source"], entry["_kind"], type(entry["aspectRatio"])) == ("my-co", "user", float)
    assert list(storage.get_user_asset_records("u1", [("my-co", "logo"), ("their-co", "logo")])) == [("my-co", "logo")]


# --- parity with the local contract ----------------------------------------------------


@pytest.mark.parametrize("queries,kwargs", [
    (["logo"], {}), ([], {}), (["lambda storage"], {}), (["lambda", "storage"], {}), (["logo"], {"kind_filter": "logo"}),
    (["logo"], {"source_filter": "my-co"}), (["logo"], {"source_filter": "other-co"}), (["bucket"], {"theme_filter": "dark"}),
    (["会社 ロゴ"], {}), (["compute logo"], {}), ("logo", {}),
    (["logo"], {"tag_filter": "logo"}), (["logo"], {"tag_filter": ["ロゴ", "brand"]}), ([], {"tag_filter": "compute"}),
    (["logo"], {"tag_filter": ["brand", "nope"]}), ([], {"tag_filter": "nope"}),
    (["logo"], {"source_filter": ["my-co", "aws"]}), (["logo"], {"kind_filter": ["logo", "icon"]}),
    ([], {"source_filter": ["my-co", "aws"]}), ([], {"kind_filter": "logo", "limit": 1}),
    ([], {"theme_filter": ["dark", "light"], "tag_filter": "storage"}),
])
def test_local_contract_and_remote_answer_the_same(cloud, tmp_path, queries, kwargs):
    from sdpm import tools as contract

    s3, table = cloud
    _add(s3, table, "u1", "other-co", "mark", data=_LOGO, tags=["logo"])
    _add(s3, table, "u1", "my-co", "jp-logo", data=_LOGO, tags=["ロゴ", "会社"], description="会社のロゴ")
    user_assets.set_enabled(table, "u1", "other-co", False)
    # The same catalog on disk: the built-in manifests and the user's assets as a build writes them.
    builtin = tmp_path / "assets"
    for key, data in s3.buckets[RESOURCE].items():
        if key.startswith("assets/"):
            (tmp_path / key).parent.mkdir(parents=True, exist_ok=True)
            (tmp_path / key).write_bytes(data)
    user_assets.write_user_assets(
        user_assets.list_records(table, "u1"), lambda key: s3.buckets[PPTX][key], tmp_path
    )
    state = tmp_path / "cfg" / "sdpm" / "state.json"
    state.parent.mkdir(parents=True)
    state.write_text(json.dumps({"disabled_asset_sources": ["other-co"]}))

    with assets_dir_scope(builtin, user_dir=tmp_path / "user-assets"):
        local = contract.search_assets(queries=queries, **kwargs)
    remote = remote_assets.search_assets(queries, _storage(cloud), "u1", **kwargs)
    assert remote == local


# --- build-time materialization ----------------------------------------------------------


def _resolved(dest: Path, refs: list[str]) -> dict:
    out = {}
    with assets_dir_scope(dest / "assets", user_dir=dest / "user-assets"):
        for ref in refs:
            found = check_asset_exists(ref)
            out[ref] = (asset_kind(ref), resolve_asset_path(ref).read_bytes()) if found else None
    return out


def test_materialize_writes_user_assets_with_numbers(cloud, tmp_path):
    generate_mod.materialize_assets({"my-co/logo"}, _storage(cloud), tmp_path, "u1")
    manifest = json.loads((tmp_path / "user-assets" / "my-co" / "manifest.json").read_text())
    assert manifest["format"] == "sdpm-assets/2" and manifest["managedBy"] == "sdpm"
    logo = manifest["assets"]["logo"]
    assert logo["aspectRatio"] == 3.2 and logo["attrs"]["sdpm"]["width"] == 320
    assert _resolved(tmp_path, ["assets:my-co/logo"]) == {"assets:my-co/logo": ("user", _body(cloud, "u1", "my-co", "logo"))}


def test_materialize_resolves_disabled_sources(cloud, tmp_path):
    user_assets.set_enabled(cloud[1], "u1", "my-co", False)
    generate_mod.materialize_assets({"my-co/logo"}, _storage(cloud), tmp_path, "u1")
    assert _resolved(tmp_path, ["assets:my-co/logo"])["assets:my-co/logo"][0] == "user"


def test_materialize_never_fetches_another_users_asset(cloud, tmp_path):
    generate_mod.materialize_assets({"their-co/logo"}, _storage(cloud), tmp_path, "u1")
    assert not (tmp_path / "user-assets").exists()
    assert _resolved(tmp_path, ["assets:their-co/logo"]) == {"assets:their-co/logo": None}


def test_materialize_bare_names_do_not_fetch_user_assets(cloud, tmp_path):
    storage = _storage(cloud)
    spy = MagicMock(wraps=storage.get_user_asset_records)
    storage.get_user_asset_records = spy
    generate_mod.materialize_assets({"logo", "logo.svg"}, storage, tmp_path, "u1")
    spy.assert_not_called()
    assert _resolved(tmp_path, ["assets:logo", "icons:logo", "logo"]) == {
        "assets:logo": None, "icons:logo": None, "logo": None}


def test_materialize_retries_unprocessed_keys_then_skips(cloud, tmp_path, caplog):
    s3, table = cloud
    table.unprocessed_rounds = 2
    generate_mod.materialize_assets({"my-co/logo"}, _storage(cloud), tmp_path / "a", "u1")
    assert _resolved(tmp_path / "a", ["assets:my-co/logo"])["assets:my-co/logo"] is not None
    table.unprocessed_rounds = 10
    with caplog.at_level(logging.WARNING, logger="sdpm.generate"):
        generate_mod.materialize_assets({"my-co/logo"}, _storage(cloud), tmp_path / "b", "u1")
    assert _resolved(tmp_path / "b", ["assets:my-co/logo"]) == {"assets:my-co/logo": None}
    assert any("not materialized" in r.getMessage() for r in caplog.records)


def test_materialize_list_shaped_builtin_manifest_resolves(cloud, tmp_path):
    s3, _ = cloud
    s3.buckets[RESOURCE]["assets/brand/manifest.json"] = json.dumps([{"name": "Mark", "file": "mark.svg"}]).encode()
    s3.buckets[RESOURCE]["assets/brand/mark.svg"] = _BUILTIN_SVG
    s3.buckets[RESOURCE]["assets/broken/manifest.json"] = b"{not json"
    generate_mod.materialize_assets({"brand/mark", "aws/Arch_AWS-Lambda_48"}, _storage(cloud), tmp_path, "u1")
    for source in ("brand", "aws"):
        key = f"assets/{source}/manifest.json"
        assert (tmp_path / key).read_bytes() == s3.buckets[RESOURCE][key]  # written unchanged
    assert not (tmp_path / "assets" / "broken").exists()  # not JSON: skipped, as before
    assert _resolved(tmp_path, ["assets:brand/mark", "assets:aws/Arch_AWS-Lambda_48"]) == {
        "assets:brand/mark": ("builtin", _BUILTIN_SVG), "assets:aws/Arch_AWS-Lambda_48": ("builtin", _BUILTIN_SVG)}


def _downloaded(tmp_path: Path) -> list[str]:
    root = tmp_path / "assets"
    return sorted(str(p.relative_to(root)) for p in root.rglob("*") if p.is_file() and p.name != "manifest.json")


def test_materialize_picks_files_by_reference_key(cloud, tmp_path):
    s3, _ = cloud
    s3.buckets[RESOURCE]["assets/brand/manifest.json"] = json.dumps({
        "format": "sdpm-assets/2", "source": "brand",
        "assets": {"mark": {"file": "files/m1.svg"}, "mark-wide": {"file": "files/m2.svg"}},
    }).encode()
    s3.buckets[RESOURCE]["assets/brand/files/m1.svg"] = _BUILTIN_SVG
    s3.buckets[RESOURCE]["assets/brand/files/m2.svg"] = b"<svg id='wide'/>"
    generate_mod.materialize_assets({"brand/mark", "aws/Lambda", "Arch"}, _storage(cloud), tmp_path, "u1")
    # No substring matches: "aws/Lambda" and "Arch" name no reference key.
    assert _downloaded(tmp_path) == ["brand/files/m1.svg"]
    assert _resolved(tmp_path, ["assets:brand/mark"]) == {"assets:brand/mark": ("builtin", _BUILTIN_SVG)}

    generate_mod.materialize_assets({"Res_Bucket_48", "aws/Arch_AWS-Lambda_48.svg"}, _storage(cloud),
                                    tmp_path / "b", "u1")
    assert _downloaded(tmp_path / "b") == ["aws/Arch_AWS-Lambda_48.svg", "aws/Res_Bucket_48.svg"]


def test_materialize_v1_manifest_with_an_operator_key_resolves_and_is_protected(cloud, tmp_path):
    s3, _ = cloud
    s3.buckets[RESOURCE]["assets/ops/manifest.json"] = json.dumps({
        "source": "operators", "recolorProtected": True, "icons": [{"name": "My Logo", "file": "My Logo.svg"}],
    }).encode()
    s3.buckets[RESOURCE]["assets/ops/My Logo.svg"] = _BUILTIN_SVG
    generate_mod.materialize_assets({"ops/My Logo"}, _storage(cloud), tmp_path, "u1")
    assert (tmp_path / "assets" / "ops" / "manifest.json").read_bytes() == s3.buckets[RESOURCE]["assets/ops/manifest.json"]
    from sdpm.knowledge.assets import is_recolor_protected

    with assets_dir_scope(tmp_path / "assets", user_dir=tmp_path / "user-assets"):
        # The build's source name is the S3 prefix, not the manifest's own "source".
        assert resolve_asset_path("assets:ops/My Logo").read_bytes() == _BUILTIN_SVG
        assert is_recolor_protected("assets:ops/My Logo") is True
        assert check_asset_exists("assets:operators/My Logo") is False


def test_a_user_source_wins_over_a_built_in_one_of_the_same_name(cloud, tmp_path):
    s3, table = cloud
    _add(s3, table, "u1", "acme", "logo")
    _add(s3, table, "u1", "acme", "other")
    s3.buckets[RESOURCE]["assets/acme/manifest.json"] = json.dumps({"icons": [{"name": "logo", "file": "logo.svg"}]}).encode()
    s3.buckets[RESOURCE]["assets/acme/logo.svg"] = _BUILTIN_SVG
    generate_mod.materialize_assets({"acme/logo", "acme/other"}, _storage(cloud), tmp_path, "u1")
    resolved = _resolved(tmp_path, ["assets:acme/logo", "assets:acme/other"])
    assert resolved["assets:acme/logo"] == ("user", _body(cloud, "u1", "acme", "logo"))
    assert resolved["assets:acme/other"] == ("user", _body(cloud, "u1", "acme", "other"))


# --- the four build paths ------------------------------------------------------------------


_REFS = ["assets:my-co/logo", "assets:their-co/logo", "assets:acme/logo"]


def _probe(seen: dict):
    def probe(*args, **kwargs):
        for ref in _REFS:
            found = check_asset_exists(ref)
            seen[ref] = (asset_kind(ref), resolve_asset_path(ref).read_bytes()) if found else None
        raise _Stop("probe")
    return probe


def _pptx_storage(cloud):
    """A PPTX deck whose slide names a user asset; deck record methods stubbed."""
    s3, table = cloud
    slide = {"layout": "blank", "elements": [
        {"type": "image", "src": ref, "x": 100, "y": 100, "w": 300, "h": 100} for ref in _REFS]}
    s3.buckets[PPTX]["decks/d1/specs/outline.md"] = b"- [intro] Opening slide\n"
    s3.buckets[PPTX]["decks/d1/slides/intro.json"] = json.dumps(slide).encode()
    aws = AwsStorage(table, s3, PPTX, RESOURCE)
    storage = MagicMock()
    storage.pptx_bucket = PPTX
    storage.get_deck.return_value = {"deckId": "d1", "name": "Test"}
    storage.get_deck_json.return_value = {"template": "", "fonts": {"fullwidth": "", "halfwidth": ""}}
    storage.get_user_template_metadata.return_value = None
    storage.list_user_templates.return_value = []
    storage.list_templates.return_value = []
    storage.next_build_rev.return_value = 1
    for name in ("list_files", "download_file", "download_file_from_pptx_bucket", "get_user_asset_records",
                 "org_layer", "org_asset_bytes"):
        setattr(storage, name, getattr(aws, name))
    return storage


class _HtmlStorage(FakeStorage):
    """test_remote_html's deck storage plus the user's asset records."""

    def __init__(self, cloud):
        super().__init__()
        s3, table = cloud
        self._aws = AwsStorage(table, s3, PPTX, RESOURCE)
        self.objects.update(s3.buckets[PPTX])  # user asset bodies live in the pptx bucket

    def get_user_asset_records(self, user_id, keys):
        return self._aws.get_user_asset_records(user_id, keys)

    def org_layer(self, strict=False):
        return self._aws.org_layer(strict=strict)

    def org_asset_bytes(self, source, file):
        return self._aws.org_asset_bytes(source, file)


def _html_storage(cloud, tmp_path):
    storage = _HtmlStorage(cloud)
    imgs = "".join(f'<img src="{ref}" alt="">' for ref in _REFS)
    _seed_html_deck(storage, tmp_path, slides={
        "cover": SLIDES["cover"],
        "body": f'<section data-layout="Title Only"><h1 data-ph="title">Claim</h1>{imgs}</section>',
    })
    return storage


def _generate_pptx(cloud, tmp_path, monkeypatch, seen):
    monkeypatch.setattr(sdpm_api, "generate", _probe(seen))
    with pytest.raises(_Stop):
        generate_mod.generate_pptx(deck_id="d1", user_id="u1", storage=_pptx_storage(cloud))


def _refresh_pptx(cloud, tmp_path, monkeypatch, seen):
    monkeypatch.setattr(sdpm_api, "refresh_pptx", _probe(seen))
    monkeypatch.setattr(remote_server, "_storage", _pptx_storage(cloud))
    monkeypatch.setattr(remote_server, "_get_user_id", lambda: "u1")
    result: dict = {}
    remote_server._refresh_pptx_deck(
        "d1", ["slides/intro.json"], None, {"build": True, "artifact": True, "verify": False}, result)
    assert "probe" in result["pptx_error"]


def _refresh_html(cloud, tmp_path, monkeypatch, seen):
    monkeypatch.setattr(sdpm_api, "refresh_html", _probe(seen))
    result = html_deck.refresh_html_deck(
        "d1", "u1", _html_storage(cloud, tmp_path), ["slides/body.html"], None, cache_root=tmp_path / "cache")
    assert "probe" in result["html_error"]


def _finalize_html(cloud, tmp_path, monkeypatch, seen):
    monkeypatch.setattr(sdpm_api, "generate_html", _probe(seen))
    with pytest.raises(_Stop):
        html_deck.finalize_html_deck("d1", "u1", _html_storage(cloud, tmp_path), cache_root=tmp_path / "cache")


@pytest.mark.parametrize("build", [_generate_pptx, _refresh_pptx, _refresh_html, _finalize_html])
def test_every_build_path_resolves_the_callers_asset_only(cloud, tmp_path, monkeypatch, build):
    monkeypatch.setattr(template_html_cache, "CACHE_ROOT", tmp_path / "cache")
    user_assets.set_enabled(cloud[1], "u1", "my-co", False)  # disabled sources still resolve
    seen: dict = {}
    build(cloud, tmp_path, monkeypatch, seen)
    assert seen == {
        "assets:my-co/logo": ("user", _body(cloud, "u1", "my-co", "logo")),
        "assets:their-co/logo": None,
        "assets:acme/logo": None,  # no organisation pack
    }


@pytest.mark.parametrize("build", [_generate_pptx, _refresh_pptx, _refresh_html, _finalize_html])
def test_every_build_path_resolves_an_organisation_asset(cloud, tmp_path, monkeypatch, build):
    monkeypatch.setattr(template_html_cache, "CACHE_ROOT", tmp_path / "cache")
    seed_org_pack(cloud[0], RESOURCE, tmp_path)
    seen: dict = {}
    build(cloud, tmp_path, monkeypatch, seen)
    assert seen["assets:acme/logo"] == ("org", cloud[0].buckets[RESOURCE]["org/assets/acme/logo.svg"])
    assert seen["assets:my-co/logo"][0] == "user"


def _scope_calls(node) -> int:
    return sum(
        isinstance(n, ast.Call) and getattr(n.func, "id", getattr(n.func, "attr", "")) == "assets_dir_scope"
        for n in ast.walk(node)
    )


def test_one_scope_entry_point():
    """Every build enters its asset scope through generate.build_scope, the one call."""
    calls = {}
    for path in sorted((_ROOT / "servers" / "remote").rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        if _scope_calls(tree):
            calls[path.relative_to(_ROOT).as_posix()] = tree
    assert list(calls) == ["servers/remote/tools/generate.py"]
    tree = calls["servers/remote/tools/generate.py"]
    [build_scope] = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "build_scope"]
    assert _scope_calls(tree) == _scope_calls(build_scope) == 1
