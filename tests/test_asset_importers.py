# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""The per-vendor importers: their pinned output, atomic writes and the import boundary."""

from __future__ import annotations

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
    optimizer = assets["Arch_AWS-Compute-Optimizer_48"]
    kvs = assets["Arch_Amazon-Kinesis-Video-Streams_48"]
    assert optimizer["attrs"]["aws"]["category"] == "Management Tools" and "compute" in optimizer["tags"]
    assert kvs["attrs"]["aws"]["category"] == "Analytics" and kvs["tags"][-1] == "media services"


def test_aws_duplicate_order_follows_the_input():
    paths = [
        "Architecture-Service-Icons_01302026/Arch_Analytics/48/Arch_Amazon-Kinesis-Video-Streams_48.svg",
        "Architecture-Service-Icons_01302026/Arch_Media-Services/48/Arch_Amazon-Kinesis-Video-Streams_48.svg",
    ]
    result = aws.plan(paths)
    assert result.files["Arch_Amazon-Kinesis-Video-Streams_48.svg"] == paths[1]
    item = result.manifest["assets"]["Arch_Amazon-Kinesis-Video-Streams_48"]
    assert item["attrs"]["aws"]["category"] == "Media Services" and item["tags"][-1] == "analytics"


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


def test_aws_tags_and_aliases():
    assets = aws.plan(_lines("aws-zip-paths.txt")).manifest["assets"]
    assert assets["Arch_AWS-Lambda_48"]["tags"] == ["compute", "service", "aws", "lambda"]
    assert assets["Arch_AWS-Lambda_48"]["aliases"] == ["lambda"]
    assert assets["Arch_Amazon-Simple-Storage-Service_48"]["aliases"] == ["s3"]
    assert "s3" not in assets["Arch_Amazon-Simple-Storage-Service_48"]["tags"]


# ---------------------------------------------------------------------------
# material
# ---------------------------------------------------------------------------


def test_material_plan_matches_the_golden_manifest():
    result = material.plan(_lines("material-names.txt"))
    assert result.manifest == _golden("material-manifest.golden.json")
    assert result.skipped == []
    _check_manifest(result.manifest, "material")
    for key, item in result.manifest["assets"].items():
        assert item["file"] == key + ".svg"


def test_material_plan_skips_invalid_keys():
    result = material.plan(["a:b.svg", "cloud.svg"])
    assert result.skipped == ["a:b.svg"]
    assert list(result.manifest["assets"]) == ["cloud"]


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
