# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Remote MCP server: the organisation pack in listings, lookups and asset search.

AwsStorage runs on the in-memory S3 client and DynamoDB table of
tests/user_library_fakes.py; tests/org_pack_fakes.py puts the test pack under ``org/`` in
the resource bucket. The four build paths are checked in tests/test_remote_assets.py.
"""

import dataclasses
import json
from pathlib import Path

import pytest
from org_pack_fakes import seed_org_pack
from storage.aws import AwsStorage
from test_orgpack_check import _BUILTIN, _POLICY, _clean_svg, _manifest, _page
from test_remote_html import remote_server
from tools import assets as remote_assets
from tools import generate as generate_mod
from tools import reference
from tools import template as template_mod
from user_library_fakes import FakeS3, FakeTable, _s3_error, style_html

from shared import schema, user_assets, user_library
from sdpm.knowledge.reference import BUNDLED_STYLES_DIR

PPTX = "pptx-bucket"
RESOURCE = "resource-bucket"
_ROOT = Path(__file__).resolve().parents[1]
_DARK = (_ROOT / "sdpm" / "templates" / "blank-dark.pptx").read_bytes()
#: The test pack's policy, also hiding the bundled style "report".
_HIDES_REPORT = _POLICY.replace("styles: [plain]", "styles: [plain, report]")
_WITH_REPORT = dataclasses.replace(_BUILTIN, styles=_BUILTIN.styles | {"report"})


@pytest.fixture(autouse=True)
def _isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "cfg"))
    monkeypatch.setattr(user_assets, "_catalog_cache", {})


@pytest.fixture()
def cloud(tmp_path):
    """The test pack (also hiding the bundled "report") in the resource bucket."""
    s3, table = FakeS3({RESOURCE: {}, PPTX: {}}), FakeTable()
    s3.buckets[RESOURCE][user_library.builtin_style_key("report")] = style_html("Report")
    seed_org_pack(s3, RESOURCE, tmp_path, {"policy.yaml": _HIDES_REPORT}, builtin=_WITH_REPORT)
    return s3, table


def _storage(cloud) -> AwsStorage:
    s3, table = cloud
    return AwsStorage(table, s3, PPTX, RESOURCE)


def _no_shadows(rows: list[dict]) -> bool:
    return all("shadows" not in row for row in rows)


# --- list_styles / list_templates -----------------------------------------------------


def test_list_styles_has_the_organisation_default_first(cloud):
    styles = reference.list_styles(_storage(cloud), "u1")["styles"]
    assert styles[0] == {"name": "acme-standard", "description": "Acme standard", "kind": "org", "default": True}
    names = [s["name"] for s in styles]
    assert "report" not in names and "plain" not in names  # hidden by the policy
    assert "typographic" in names and _no_shadows(styles)


def test_a_user_style_of_the_organisation_name_wins(cloud):
    s3, _ = cloud
    s3.buckets[PPTX][user_library.user_style_key("u1", "acme-standard")] = style_html("Mine")
    styles = reference.list_styles(_storage(cloud), "u1")["styles"]
    [row] = [s for s in styles if s["name"] == "acme-standard"]
    assert row == {"name": "acme-standard", "description": "Mine", "kind": "user", "default": True}
    assert _no_shadows(styles)


def test_list_styles_without_a_pack_is_unchanged(tmp_path):
    storage = AwsStorage(FakeTable(), FakeS3({RESOURCE: {}, PPTX: {}}), PPTX, RESOURCE)
    styles = reference.list_styles(storage, "u1")["styles"]
    assert [s["name"] for s in styles] == [s["name"] for s in reference.bundled_styles()]
    assert {s["kind"] for s in styles} == {"builtin"} and all("default" not in s for s in styles)


def test_list_templates_has_the_organisation_template_with_its_note(cloud):
    templates = template_mod.list_templates(_storage(cloud), "u1")["templates"]
    assert templates[0] == {
        "name": "acme-16x9", "kind": "org", "description": "The Acme 16:9 deck.", "fonts": {}, "layout_count": 0,
        "default": True}
    assert [t["name"] for t in templates] == ["acme-16x9", "blank-light"] and _no_shadows(templates)


def test_a_user_template_of_the_organisation_name_wins_without_shadows(cloud):
    storage = _storage(cloud)
    storage.put_user_template("u1", "acme-16x9", _DARK, {"description": "Mine"})
    templates = template_mod.list_templates(storage, "u1")["templates"]
    [row] = [t for t in templates if t["name"] == "acme-16x9"]
    assert (row["kind"], row["description"], row["default"]) == ("user", "Mine", True)
    assert _no_shadows(templates)


def test_analyze_template_analyses_the_organisation_pptx(cloud):
    analysis = template_mod.analyze_template("acme-16x9", _storage(cloud), "u1")
    assert analysis["templateName"] == "acme-16x9" and analysis["layouts"] and "slide_size" in analysis
    with pytest.raises(ValueError, match="acme-16x9"):  # the not-found message names it
        template_mod.analyze_template("nope", _storage(cloud), "u1")


def test_an_organisation_template_without_a_fresh_cache_row_has_its_own_fonts(cloud):
    _, table = cloud
    analysed = template_mod.analyze_template("acme-16x9", _storage(cloud), "u1")["fonts"]
    assert analysed
    # A row of the pack before (another ETag) gives neither its analysis nor its fonts.
    table.put_item(Item={**schema.org_template_key("acme-16x9"), "name": "acme-16x9", "s3ETag": '"old"',
                         "fonts": {"halfwidth": "Old"}, "analysisJson": "{}"})
    assert template_mod.analyze_template("acme-16x9", _storage(cloud), "u1")["fonts"] == analysed
    [row] = [t for t in template_mod.list_templates(_storage(cloud), "u1")["templates"] if t["name"] == "acme-16x9"]
    assert row["fonts"] == {}


# --- materialize_template ---------------------------------------------------------------


def _template(cloud, tmp_path, name: str) -> bytes:
    path = generate_mod.materialize_template("d1", "u1", {"template": name}, _storage(cloud), tmp_path)
    return path.read_bytes()


def test_materialize_template_user_then_org_then_builtin(cloud, tmp_path):
    s3, _ = cloud
    org = s3.buckets[RESOURCE]["org/templates/acme-16x9.pptx"]
    assert _template(cloud, tmp_path, "acme-16x9") == org
    assert _template(cloud, tmp_path, "blank-light") == s3.buckets[RESOURCE]["templates/blank-light.pptx"]
    _storage(cloud).put_user_template("u1", "acme-16x9", _DARK, {})
    assert _template(cloud, tmp_path, "acme-16x9") == _DARK


def test_materialize_template_says_when_the_pack_could_not_be_read(cloud, tmp_path):
    s3, _ = cloud
    assert "acme-16x9" in _storage(cloud).org_layer().templates
    del s3.buckets[RESOURCE]["org/templates/acme-16x9.pptx"]  # in the layer read, gone from S3
    with pytest.raises(ValueError, match="the organisation pack could not be read; retry"):
        _template(cloud, tmp_path, "acme-16x9")


def test_materialize_template_unknown_name_with_an_unreadable_pack(tmp_path, monkeypatch):
    s3 = FakeS3({RESOURCE: {}, PPTX: {}})

    def broken(**kwargs):
        raise _s3_error("InternalError", 500, "HeadObject")

    monkeypatch.setattr(s3, "head_object", broken)
    storage = AwsStorage(FakeTable(), s3, PPTX, RESOURCE)
    with pytest.raises(ValueError, match="'acme-16x9' not found; the organisation pack could not be read; retry"):
        generate_mod.materialize_template("d1", "u1", {"template": "acme-16x9"}, storage, tmp_path)


def test_materialize_template_lists_organisation_names(cloud, tmp_path):
    with pytest.raises(ValueError, match="Available: .*acme-16x9") as error:
        _template(cloud, tmp_path, "nope")
    assert "could not be read" not in str(error.value)


# --- _style_html --------------------------------------------------------------------------


def test_style_html_user_then_org_then_builtin(tmp_path, monkeypatch):
    s3, table = FakeS3({RESOURCE: {}, PPTX: {}}), FakeTable()
    org_typographic = _page().replace("<title>t</title>", "<title>Acme typographic</title>")
    seed_org_pack(s3, RESOURCE, tmp_path, {"styles/typographic.html": org_typographic})
    monkeypatch.setattr(remote_server, "_storage", AwsStorage(table, s3, PPTX, RESOURCE))
    bundled = (BUNDLED_STYLES_DIR / "report.html").read_text(encoding="utf-8")
    assert remote_server._style_html("u1", "report") == bundled
    assert remote_server._style_html("u1", "typographic") == org_typographic
    s3.buckets[PPTX][user_library.user_style_key("u1", "typographic")] = b"<title>Mine</title>"
    assert remote_server._style_html("u1", "typographic") == "<title>Mine</title>"
    assert remote_server._style_html("u1", "nope") is None
    assert remote_server._style_html("u1", "../x") is None


class _CodeInterpreter:
    """Sandbox whose style.html differs from the loaded one after the user code ran."""

    def start_code_interpreter_session(self, **kwargs):
        return {"sessionId": "ci-1"}

    def stop_code_interpreter_session(self, **kwargs):
        return {}

    def invoke_code_interpreter(self, *, name, arguments, **kwargs):
        text = "ok"
        if name == "executeCode" and "open('style.html').read()" in arguments["code"]:
            text = "<title>New</title>"
        return {"stream": [{"result": {"content": [{"type": "text", "text": text}]}}]}


def test_run_style_python_does_not_save_over_an_organisation_style(cloud, monkeypatch):
    s3, _ = cloud
    monkeypatch.setattr(remote_server, "_storage", _storage(cloud))
    monkeypatch.setattr(remote_server, "_get_user_id", lambda: "u1")
    monkeypatch.setattr(remote_server.boto3, "client", lambda *a, **k: _CodeInterpreter())
    result = json.loads(remote_server.run_style_python(purpose="edit", code="pass", style_name="acme-standard"))
    assert result["warning"] == "acme-standard is used by your organisation; save under another name"
    assert "saved" not in result and not s3.buckets[PPTX]
    result = json.loads(remote_server.run_style_python(purpose="edit", code="pass", style_name="mine"))
    assert result["saved"] == {"filename": "mine.html", "name": "mine"}
    assert list(s3.buckets[PPTX]) == [user_library.user_style_key("u1", "mine")]


def test_run_style_python_does_not_save_while_the_organisations_names_are_unknown(cloud, monkeypatch):
    s3, _ = cloud
    head_object = s3.head_object

    def broken(Bucket, Key, **kwargs):
        if Key == "org/version.json":
            raise _s3_error("InternalError", 500, "HeadObject")
        return head_object(Bucket=Bucket, Key=Key, **kwargs)

    monkeypatch.setattr(s3, "head_object", broken)
    monkeypatch.setattr(remote_server, "_storage", _storage(cloud))
    monkeypatch.setattr(remote_server, "_get_user_id", lambda: "u1")
    monkeypatch.setattr(remote_server.boto3, "client", lambda *a, **k: _CodeInterpreter())
    result = json.loads(remote_server.run_style_python(purpose="edit", code="pass", style_name="acme-standard"))
    assert result["warning"] == "acme-standard was not saved: the organisation pack could not be read; retry"
    assert "saved" not in result and not s3.buckets[PPTX]


# --- search_assets ------------------------------------------------------------------------


@pytest.fixture()
def assets_cloud(cloud):
    """Built-in sources "acme" (also in the pack) and "material" (hidden by the policy)."""
    s3, _ = cloud
    s3.buckets[RESOURCE]["assets/acme/manifest.json"] = _manifest(logo={"file": "logo.svg"})
    s3.buckets[RESOURCE]["assets/acme/logo.svg"] = _clean_svg()
    s3.buckets[RESOURCE]["assets/material/manifest.json"] = _manifest(**{"logo-mark": {"file": "logo-mark.svg"}})
    s3.buckets[RESOURCE]["assets/material/logo-mark.svg"] = _clean_svg()
    return cloud


def test_search_has_organisation_rows_once(assets_cloud):
    result = remote_assets.search_assets(["logo"], _storage(assets_cloud), "u1")
    matches = result["results"][0]["matches"]
    assert [(m["ref"], m["owner"]) for m in matches] == [("assets:acme/logo", "org")]


def test_search_leaves_a_policy_hidden_source_out(assets_cloud):
    storage = _storage(assets_cloud)
    listing = remote_assets.search_assets([], storage, "u1")
    assert [(s["source"], s["owner"]) for s in listing["sources"]] == [("acme", "org")]
    named = remote_assets.search_assets(["logo"], storage, "u1", source_filter="material")
    assert named["results"] == [] and "material" not in named["allowed"]["source_filter"]
    assert named["allowed"]["source_filter"] == ["acme"]


def test_aws_storage_catalog_adds_the_organisation_sources(assets_cloud):
    entries, descriptions = _storage(assets_cloud).builtin_asset_catalog()
    assert sorted({(e["_source"], e["_kind"]) for e in entries}) == [
        ("acme", "builtin"), ("acme", "org"), ("material", "builtin")]
    assert descriptions == {}
