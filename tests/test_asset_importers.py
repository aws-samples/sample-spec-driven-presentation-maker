# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""The per-vendor importers: their pinned output, atomic writes and the import boundary."""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

from sdpm.knowledge.assets import importers, manifest
from sdpm.knowledge.assets.importers import aws, material

ROOT = Path(__file__).resolve().parent.parent
FIXTURES = Path(__file__).parent / "fixtures" / "assets" / "importers"
VALIDATOR = Draft202012Validator(json.loads(manifest.SCHEMA_PATH.read_text(encoding="utf-8")))
ANALYTICS_KVS = "Architecture-Service-Icons_01302026/Arch_Analytics/48/Arch_Amazon-Kinesis-Video-Streams_48.svg"
MANAGEMENT_OPTIMIZER = (
    "Architecture-Service-Icons_01302026/Arch_Management-Tools/48/Arch_AWS-Compute-Optimizer_48.svg")


def _lines(name: str) -> list[str]:
    return (FIXTURES / name).read_text(encoding="utf-8").splitlines()


def _golden(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def _check_manifest(data: dict, source: str) -> None:
    VALIDATOR.validate(data)
    parsed = manifest.parse_manifest(data, default_source=source)
    assert parsed is not None and parsed.problems == []


# ---------------------------------------------------------------------------
# aws
# ---------------------------------------------------------------------------


def test_aws_plan_matches_the_golden_manifest():
    result = aws.plan(_lines("aws-zip-paths.txt"))
    assert result.manifest == _golden("aws-manifest.golden.json")
    _check_manifest(result.manifest, "aws")
    # The reference key is the file's stem (spaces included), so existing references resolve.
    for key, item in result.manifest["assets"].items():
        assert item["file"] == key + ".svg"
    assert "Res_Amazon-Location-Service_Map _48" in result.manifest["assets"]


def test_aws_plan_skips_invalid_keys_macos_metadata_and_other_sizes():
    paths = _lines("aws-zip-paths.txt")
    result = aws.plan(paths)
    assert result.skipped == ["Architecture-Service-Icons_01302026/Arch_Compute/48/a:b_48.svg"]
    files = set(result.files)
    assert not any(name.startswith("._") for name in files)
    assert "Arch_AWS-Lambda_32.svg" not in files and "Arch_AWS-Lambda_48.png" not in files
    assert set(result.files.values()) <= set(paths)


def test_aws_duplicates_keep_the_last_member_in_zip_order():
    result = aws.plan(_lines("aws-zip-paths.txt"))
    assets = result.manifest["assets"]
    assert result.files["Arch_AWS-Compute-Optimizer_48.svg"] == MANAGEMENT_OPTIMIZER
    assert result.files["Arch_Amazon-Kinesis-Video-Streams_48.svg"] == ANALYTICS_KVS
    # The chosen member's category comes first, the others follow in ZIP order.
    assert assets["Arch_AWS-Compute-Optimizer_48"]["tags"] == ["Management Tools", "Compute"]
    assert assets["Arch_Amazon-Kinesis-Video-Streams_48"]["tags"] == ["Analytics", "Media Services"]


def test_aws_duplicate_order_follows_the_input():
    paths = [
        "Architecture-Service-Icons_01302026/Arch_Analytics/48/Arch_Amazon-Kinesis-Video-Streams_48.svg",
        "Architecture-Service-Icons_01302026/Arch_Media-Services/48/Arch_Amazon-Kinesis-Video-Streams_48.svg",
    ]
    result = aws.plan(paths)
    assert result.files["Arch_Amazon-Kinesis-Video-Streams_48.svg"] == paths[1]
    item = result.manifest["assets"]["Arch_Amazon-Kinesis-Video-Streams_48"]
    assert item["tags"] == ["Media Services", "Analytics"]


def test_aws_background_comes_from_whole_segments_only():
    assets = aws.plan(_lines("aws-zip-paths.txt")).manifest["assets"]
    assert assets["Res_Server_48_Dark"]["background"] == "dark"
    assert assets["Arch_AWS-Marketplace_Light_48"]["background"] == "light"
    # An icon without a dark / light pair is made for both backgrounds.
    assert assets["Res_AWS-IoT_Thing_Lightbulb_48"]["background"] == "both"
    assert assets["Arch_AWS-Lambda_48"]["background"] == "both"
    # A group icon next to its _Dark variant is the light-background one.
    assert assets["AWS-Cloud_32"]["background"] == "light"
    assert assets["AWS-Cloud-logo_32"]["background"] == "light"
    lone = aws.plan(["Architecture-Group-Icons_01302026/Region_32.svg"]).manifest["assets"]
    assert lone["Region_32"]["background"] == "both"
    assert all(item["background"] in ("dark", "light", "both") for item in assets.values())


def test_aws_tags_are_category_folders_and_the_label_is_the_first_alias():
    assets = aws.plan(_lines("aws-zip-paths.txt")).manifest["assets"]
    lam = assets["Arch_AWS-Lambda_48"]
    assert (lam["aliases"], lam["tags"], lam["attrs"]) == (["AWS Lambda", "lambda"], ["Compute"],
                                                          {"aws": {"type": "service"}})
    assert "name" not in lam
    s3 = assets["Arch_Amazon-Simple-Storage-Service_48"]
    assert (s3["aliases"], s3["tags"]) == (["Amazon Simple Storage Service", "s3"], ["Storage"])
    # A resource of a service gets the service's aliases.
    function = assets["Res_AWS-Lambda_Lambda-Function_48"]
    assert (function["aliases"], function["tags"]) == (["AWS Lambda Lambda Function", "lambda"], ["Compute"])
    assert assets["Res_Amazon-Location-Service_Map _48"]["aliases"] == ["Amazon Location Service Map"]
    # Group and category icons sit in no category folder: no tags.
    cloud = assets["AWS-Cloud_32"]
    assert (cloud["aliases"], cloud["attrs"]) == (["AWS Cloud"], {"aws": {"type": "group"}})
    assert "tags" not in cloud
    category = assets["Arch-Category_Compute_48"]
    assert (category["aliases"], category["attrs"]) == (["Arch Category Compute"], {"aws": {"type": "category"}})
    assert "tags" not in category
    # Size and Dark / Light parts are not in the label; background carries them.
    dark = assets["AWS-Cloud_32_Dark"]
    assert (dark["aliases"], dark["background"]) == (["AWS Cloud"], "dark")
    assert assets["Res_Server_48_Dark"]["aliases"] == ["Server"]
    assert assets["Res_Server_48_Dark"]["tags"] == ["General Icons"]
    assert assets["Arch_AWS-Marketplace_Light_48"]["aliases"] == ["AWS Marketplace"]


def test_aws_aliases_need_the_service_name_at_the_start():
    assert aws._aliases("AWS CloudFormation") == ["cfn"]
    assert aws._aliases("AWS CloudFormation Stack") == ["cfn"]
    assert aws._aliases("AWS Cloud") == []   # cfn / cdk belong to services whose names contain it
    assert aws._aliases("AWS Backup AWS Backup for AWS CloudFormation") == []
    assert aws._aliases("amazon dynamodb") == ["ddb", "dynamodb"]


@pytest.mark.parametrize("filename,label", [
    ("AWS-Cloud_32_Dark.svg", "AWS Cloud"),
    ("Res_Amazon-EC2_Instance_48.svg", "Amazon EC2 Instance"),
    ("Arch_Amazon-EC2_48.svg", "Amazon EC2"),
    ("Res_AWS-Management-Console_48_Dark.svg", "AWS Management Console"),
    ("Arch-Category_Compute_48.svg", "Arch Category Compute"),
    ("Res_AWS-IoT_Thing_Lightbulb_48.svg", "AWS IoT Thing Lightbulb"),
])
def test_aws_label_from_the_file_name(filename, label):
    assert aws._name_from_filename(filename) == label


def test_aws_category_is_none_outside_a_category_folder():
    assert aws._extract_category("Architecture-Group-Icons_01302026/AWS-Cloud_32.svg") is None
    assert aws._extract_category("Category-Icons_01302026/Arch-Category_48/Arch-Category_Compute_48.svg") is None
    assert aws._extract_category(
        "Architecture-Service-Icons_01302026/Arch_Networking-Content-Delivery/48/Arch_Amazon-VPC_48.svg",
    ) == "Networking Content Delivery"


def test_aws_top_level_attrs_record_the_importer_and_the_package():
    data = aws.plan(_lines("aws-zip-paths.txt")).manifest
    assert data["attrs"] == {"sdpm": {"importer": aws.IMPORTER_VERSION}, "aws": {"package": aws.ASSET_PACKAGE_URL}}
    assert aws.IMPORTER_VERSION == 2


# ---------------------------------------------------------------------------
# material
# ---------------------------------------------------------------------------


MATERIAL_RECORD = {
    "svg": {"repo": material.MATERIAL_REPO_URL, "commit": "0" * 40},
    "categories": {"url": material.METADATA_URL, "fetchedAt": "2026-12-19T00:00:00Z", "sha256": "0" * 64,
                   "icons": 9, "maxVersion": 478, "skipped": 2},
}


def _metadata() -> bytes:
    return (FIXTURES / "material-metadata.txt").read_bytes()


def _material_plan() -> material.MaterialPlan:
    return material.plan(_lines("material-names.txt"), material.parse_metadata(_metadata())[0], MATERIAL_RECORD)


def test_material_plan_matches_the_golden_manifest():
    result = _material_plan()
    assert result.manifest == _golden("material-manifest.golden.json")
    assert result.skipped == []
    _check_manifest(result.manifest, "material")
    for key, item in result.manifest["assets"].items():
        assert item["file"] == key + ".svg"
        assert "name" not in item and "aliases" not in item
        assert item["attrs"] == {"material": {"type": "outlined"}}
    assert result.manifest["attrs"] == {"sdpm": {"importer": material.IMPORTER_VERSION}, "material": MATERIAL_RECORD}
    assert material.IMPORTER_VERSION == 2


def test_material_tags_are_google_categories():
    assets = _material_plan().manifest["assets"]
    assert assets["search"]["tags"] == ["Actions"]          # the Symbols entry, not the Icons one
    assert assets["lock-fill"]["tags"] == ["Actions"]       # looked up without "-fill"
    assert assets["warning"]["tags"] == ["Actions"]         # stripped; the 101-character value dropped
    assert assets["arrow_back"]["tags"] == ["UI actions"]
    assert "tags" not in assets["zoom_in"]


def test_material_uncategorized_lists_keys_missing_from_the_metadata():
    assert _material_plan().uncategorized == ["zoom_in"]


def test_material_plan_skips_invalid_keys():
    result = material.plan(["a:b.svg", "cloud.svg"], {"cloud": ["Business"]}, {})
    assert result.skipped == ["a:b.svg"]
    assert list(result.manifest["assets"]) == ["cloud"]


def test_material_plan_without_categories_has_no_tags():
    result = material.plan(_lines("material-names.txt"), None, {"categories": {"error": "x"}})
    assert all("tags" not in item for item in result.manifest["assets"].values())
    assert result.uncategorized == []
    _check_manifest(result.manifest, "material")


def test_parse_metadata_uses_the_symbols_family_and_counts_what_it_drops():
    table, skipped, max_version = material.parse_metadata(_metadata())
    assert table["search"] == ["Actions"] and table["lock"] == ["Actions"]
    assert table["warning"] == ["Actions"]
    assert "broken" not in table and len(table) == 9
    assert skipped == 2   # the malformed entry and the 101-character category value
    assert max_version == 478   # integer versions of used entries only


def test_parse_metadata_without_the_prefix_and_without_integer_versions():
    body = json.dumps({"icons": [{"name": "a", "version": "3", "categories": ["Home"],
                                  "unsupported_families": []}]}).encode()
    assert material.parse_metadata(body) == ({"a": ["Home"]}, 0, None)


@pytest.mark.parametrize("body", [b")]}'\n{not json", b")]}'\n[]", b")]}'\n{\"host\": 1}",
                                  b")]}'\n{\"icons\": {}}"])
def test_parse_metadata_refuses_the_wrong_shape(body):
    with pytest.raises(ValueError):
        material.parse_metadata(body)


class _Response:
    def __init__(self, body: bytes):
        self.body = body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def read(self, size=-1):
        return self.body if size < 0 else self.body[:size]


def _serve(monkeypatch, body=None, error=None):
    def fake_urlopen(url, timeout=None):
        assert url == material.METADATA_URL and timeout == 60
        if error is not None:
            raise error
        return _Response(body)

    monkeypatch.setattr(material, "urlopen", fake_urlopen)


def test_load_categories_records_the_fetch(monkeypatch):
    _serve(monkeypatch, _metadata())
    table, record = material._load_categories()
    assert table == material.parse_metadata(_metadata())[0]
    assert record["url"] == material.METADATA_URL and record["fetchedAt"].endswith("Z")
    assert record["sha256"] == hashlib.sha256(_metadata()).hexdigest()
    assert (record["icons"], record["maxVersion"], record["skipped"]) == (9, 478, 2)
    assert "error" not in record


@pytest.mark.parametrize("kind", ["network", "too large", "not json", "no icons"])
def test_load_categories_failure_imports_without_categories(monkeypatch, capsys, kind):
    if kind == "network":
        _serve(monkeypatch, error=OSError("offline"))
    elif kind == "too large":
        monkeypatch.setattr(material, "MAX_METADATA_BYTES", 10)
        _serve(monkeypatch, _metadata())
    elif kind == "not json":
        _serve(monkeypatch, b"<html>")
    else:
        _serve(monkeypatch, b")]}'\n{\"families\": []}")
    table, record = material._load_categories()
    assert table is None
    assert set(record) == {"url", "fetchedAt", "error"}
    error_type = {"network": "OSError", "too large": "ValueError", "not json": "JSONDecodeError",
                  "no icons": "ValueError"}[kind]
    assert record["error"].startswith(f"{error_type}: ")
    assert f"WARNING: Material Symbols categories unavailable ({error_type}: " in capsys.readouterr().err
    result = material.plan(_lines("material-names.txt"), table, {"categories": record})
    assert all("tags" not in item for item in result.manifest["assets"].values())
    assert result.manifest["attrs"]["material"]["categories"]["error"] == record["error"]


def test_the_default_full_size_limit_is_50_mb():
    assert material.MAX_METADATA_BYTES == 50 * 1024 * 1024


# ---------------------------------------------------------------------------
# Atomic writes
# ---------------------------------------------------------------------------


def _leftovers(directory: Path) -> list[str]:
    return sorted(p.name for p in directory.iterdir() if p.name.startswith("."))


def test_write_catalog_replaces_the_whole_manifest_and_leaves_no_temp_file(tmp_path):
    target = tmp_path / "manifest.json"
    target.write_text("old")
    importers.write_catalog(tmp_path, {"format": "x", "name": "é"})
    importers.write_catalog(tmp_path, {"format": "y", "name": "é"})
    assert json.loads(target.read_text(encoding="utf-8")) == {"format": "y", "name": "é"}
    assert "é" in target.read_text(encoding="utf-8")  # ensure_ascii=False
    assert _leftovers(tmp_path) == []


def test_write_file_leaves_no_temp_file_on_failure(tmp_path, monkeypatch):
    importers.write_file(tmp_path, "a.svg", b"<svg/>")
    importers.write_file(tmp_path, "a.svg", b"<svg>2</svg>")
    assert (tmp_path / "a.svg").read_bytes() == b"<svg>2</svg>"

    def boom(src, dst):
        raise OSError("disk full")

    monkeypatch.setattr(importers.os, "replace", boom)
    with pytest.raises(OSError, match="disk full"):
        importers.write_file(tmp_path, "a.svg", b"new")
    with pytest.raises(OSError, match="disk full"):
        importers.write_catalog(tmp_path, {"format": "z"})
    assert (tmp_path / "a.svg").read_bytes() == b"<svg>2</svg>"
    assert _leftovers(tmp_path) == []


# ---------------------------------------------------------------------------
# The import boundary
# ---------------------------------------------------------------------------


def test_the_generic_asset_package_does_not_import_the_importers():
    result = subprocess.run(
        [sys.executable, "-c",
         "import sys; import sdpm.knowledge.assets; "
         "print('sdpm.knowledge.assets.importers' in sys.modules)"],
        cwd=ROOT / "sdpm", capture_output=True, text=True,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "False"


def test_importers_use_the_standard_library_only():
    # CDK's bundling runs the importers with a bare python3: no site-packages.
    result = subprocess.run(
        [sys.executable, "-S", "-I", "-c",
         "import sys; sys.path.insert(0, 'sdpm'); import sdpm.knowledge.assets.importers.aws, "
         "sdpm.knowledge.assets.importers.material, sdpm.knowledge.assets.manifest"],
        cwd=ROOT, capture_output=True, text=True,
    )
    assert result.returncode == 0, result.stderr
