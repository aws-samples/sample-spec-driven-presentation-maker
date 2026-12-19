# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Which installed catalogs are outdated, and ``source_main --if-outdated``."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from sdpm.knowledge.assets import download
from sdpm.knowledge.assets.importers import aws, material
from sdpm.knowledge.assets.manifest import dump_manifest

VERSIONS = {"aws": aws.IMPORTER_VERSION, "material": material.IMPORTER_VERSION}


@pytest.fixture
def base(tmp_path, monkeypatch):
    """The install directory, and a recorder in place of install_assets."""
    root = tmp_path / "assets"
    monkeypatch.setattr(download, "assets_install_dir", lambda: root)
    calls: list[list[str]] = []
    monkeypatch.setattr(download, "install_assets", lambda sources, dest=None: calls.append(list(sources)))
    return SimpleNamespace(root=root, calls=calls)


def _write(base, source, data) -> None:
    target = base.root / source
    target.mkdir(parents=True, exist_ok=True)
    text = data if isinstance(data, str) else json.dumps(data)
    (target / "manifest.json").write_text(text, encoding="utf-8")


def _catalog(source, attrs=None) -> dict:
    return dump_manifest(source=source, items={"cloud": {"file": "cloud.svg"}}, attrs=attrs)


def _current(source) -> dict:
    return _catalog(source, {"sdpm": {"importer": VERSIONS[source]}})


def test_importer_versions_are_current():
    assert aws.IMPORTER_VERSION == 2 and material.IMPORTER_VERSION == 2


def test_a_v2_catalog_without_the_importer_marker_is_outdated(base):
    _write(base, "aws", _catalog("aws"))
    _write(base, "material", _current("material"))
    assert download._outdated_sources() == ["aws"]


@pytest.mark.parametrize("attrs", [
    {"sdpm": {"importer": 1}},
    {"sdpm": {"importer": "2"}},
    {"sdpm": {}},
    {"aws": {"package": "x"}},
])
def test_another_importer_version_is_outdated(base, attrs):
    _write(base, "aws", _catalog("aws", attrs))
    assert download._outdated_sources(["aws"]) == ["aws"]


def test_a_malformed_attrs_is_outdated(base):
    data = _current("aws")
    data["attrs"] = ["sdpm"]
    _write(base, "aws", data)
    assert download._outdated_sources(["aws"]) == ["aws"]


def test_a_source_without_a_manifest_is_skipped(base):
    _write(base, "material", _current("material"))
    assert download._outdated_sources() == []


def test_current_catalogs_are_not_outdated(base):
    _write(base, "aws", _current("aws"))
    _write(base, "material", _current("material"))
    assert download._outdated_sources() == []


def test_if_outdated_installs_a_missing_catalog(base):
    download.source_main("aws", ["--if-outdated"])
    assert base.calls == [["aws"]]


def test_if_outdated_leaves_a_current_catalog(base):
    _write(base, "material", _current("material"))
    download.source_main("material", ["--if-outdated"])
    assert base.calls == []


@pytest.mark.parametrize("data", [
    _catalog("aws"),
    _catalog("aws", {"sdpm": {"importer": 1}}),
    "{not json",
])
def test_if_outdated_installs_an_outdated_catalog(base, data):
    _write(base, "aws", data)
    download.source_main("aws", ["--if-outdated"])
    assert base.calls == [["aws"]]


def test_without_the_flag_it_always_installs(base):
    _write(base, "aws", _current("aws"))
    download.source_main("aws", [])
    assert base.calls == [["aws"]]
