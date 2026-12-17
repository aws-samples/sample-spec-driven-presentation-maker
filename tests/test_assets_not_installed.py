# SPDX-License-Identifier: MIT-0
"""A missing icon catalog must never take the MCP server down.

The core raises ``AssetsNotInstalledError``; the tool contract turns it into a
structured response; the local server installs the catalogs in the background
so a clone-free setup needs no separate step.
"""

from __future__ import annotations

import json
import pytest

import sdpm.config as config
from sdpm import tools
from sdpm.knowledge import assets
from sdpm.knowledge.assets import download


@pytest.fixture
def no_assets(tmp_path, monkeypatch):
    """Point every discovery location at empty directories."""
    monkeypatch.setattr(assets, "ASSETS_DIR", tmp_path / "bundled")
    monkeypatch.setattr(assets, "get_user_config_dir", lambda: tmp_path / "user")
    monkeypatch.setattr(assets, "get_extra_sources", lambda: [])
    monkeypatch.setattr(assets, "get_disabled_asset_sources", lambda: [])
    monkeypatch.setattr(config, "ASSETS_DIR", tmp_path / "bundled")
    monkeypatch.setattr(download, "assets_install_dir", lambda: tmp_path / "user" / "assets")
    assets.invalidate_manifest_cache()
    yield tmp_path
    assets.invalidate_manifest_cache()


def test_core_raises_instead_of_exiting(no_assets):
    with pytest.raises(assets.AssetsNotInstalledError) as excinfo:
        assets.search_assets("cloud")
    assert "download_aws_icons.py" in excinfo.value.install_command
    with pytest.raises(assets.AssetsNotInstalledError):
        assets.resolve_asset_path("icons:cloud")
    assert assets.assets_installed() is False


def test_tool_reports_missing_catalog(no_assets, monkeypatch):
    monkeypatch.setattr(download, "_background", {"state": "idle", "error": None, "thread": None})
    result = tools.search_assets("cloud")
    assert result["results"] == []
    assert result["assets_installed"] is False
    assert "download_aws_icons.py" in result["error"]
    # Empty query (list sources) takes the same path.
    assert tools.search_assets("")["assets_installed"] is False


def test_tool_reports_background_install_in_progress(no_assets, monkeypatch):
    monkeypatch.setattr(download, "_background", {"state": "running", "error": None, "thread": None})
    result = tools.search_assets("cloud")
    assert result["install_status"]["state"] == "running"
    assert "retry" in result["error"]


def test_ensure_assets_installed_async_runs_once_and_reports(no_assets, monkeypatch):
    monkeypatch.setattr(download, "_background", {"state": "idle", "error": None, "thread": None})
    calls: list[list[str]] = []

    def fake_install(sources, dest=None):
        calls.append(list(sources))
        target = no_assets / "user" / "assets" / "aws"
        target.mkdir(parents=True)
        (target / "manifest.json").write_text(json.dumps({
            "source": "aws",
            "icons": [{"name": "cloud", "file": "cloud.svg", "tags": [], "category": "c", "type": "service"}],
        }))
        return {"destination": str(dest), "sources": []}

    monkeypatch.setattr(download, "install_assets", fake_install)
    assert download.ensure_assets_installed_async() is True
    download._background["thread"].join(timeout=10)
    assert download.install_status() == {"state": "done", "error": None}
    assert calls == [list(download.SUPPORTED_SOURCES)]
    # Catalog now present: a second call is a no-op.
    assert download.ensure_assets_installed_async() is False
    assert calls == [list(download.SUPPORTED_SOURCES)]


def test_ensure_assets_installed_async_failure_is_reported_not_raised(no_assets, monkeypatch):
    monkeypatch.setattr(download, "_background", {"state": "idle", "error": None, "thread": None})

    def boom(sources, dest=None):
        raise OSError("offline")

    monkeypatch.setattr(download, "install_assets", boom)
    assert download.ensure_assets_installed_async() is True
    download._background["thread"].join(timeout=10)
    assert download.install_status() == {"state": "failed", "error": "offline"}
    result = tools.search_assets("cloud")
    assert result["assets_installed"] is False
    assert result["install_status"]["state"] == "failed"


def test_ensure_assets_installed_async_skips_when_present(no_assets, monkeypatch):
    monkeypatch.setattr(download, "_background", {"state": "idle", "error": None, "thread": None})
    catalog = no_assets / "user" / "assets" / "aws"
    catalog.mkdir(parents=True)
    (catalog / "manifest.json").write_text(json.dumps({
        "source": "aws",
        "icons": [{"name": "cloud", "file": "cloud.svg", "tags": [], "category": "c", "type": "service"}],
    }))
    assets.invalidate_manifest_cache()
    called = []
    monkeypatch.setattr(download, "install_assets", lambda *a, **k: called.append(1))
    assert download.ensure_assets_installed_async() is False
    assert called == []


def test_write_atomic_replaces_whole_file(tmp_path):
    target = tmp_path / "manifest.json"
    target.write_text("old")
    download._write_atomic(target, "new")
    assert target.read_text() == "new"
    assert not target.with_suffix(".json.tmp").exists()


def _web_ui_asset(root, source="my-company"):
    """A source the Web UI wrote (managedBy: sdpm) with one logo."""
    src = root / "user" / "assets" / source
    src.mkdir(parents=True)
    (src / "manifest.json").write_text(json.dumps({
        "source": source, "managedBy": "sdpm", "recolorProtected": True,
        "icons": [{"name": "logo", "file": "logo.svg", "tags": ["brand"], "description": "Company logo"}],
    }))
    (src / "logo.svg").write_text("<svg/>")
    assets.invalidate_manifest_cache()


def test_tool_warns_when_only_web_ui_assets_exist(no_assets, monkeypatch):
    """User assets are searchable while the catalog is missing; the agent is told once."""
    monkeypatch.setattr(download, "_background", {"state": "idle", "error": None, "thread": None})
    _web_ui_asset(no_assets)
    result = tools.search_assets("logo")
    assert [m["ref"] for m in result["results"][0]["matches"]] == ["assets:my-company/logo"]
    assert "download_aws_icons.py" in result["warning"]
    assert "assets_installed" not in result and "error" not in result
    listing = tools.search_assets("")
    assert listing["sources"] == [{"source": "my-company", "count": 1, "description": ""}]
    assert "warning" in listing

    monkeypatch.setattr(download, "_background", {"state": "running", "error": None, "thread": None})
    assert "retry" in tools.search_assets("logo")["warning"]


def test_tool_answers_normally_with_a_catalog(no_assets, monkeypatch):
    catalog = no_assets / "user" / "assets" / "aws"
    catalog.mkdir(parents=True)
    (catalog / "manifest.json").write_text(json.dumps({
        "source": "aws",
        "icons": [{"name": "cloud", "file": "cloud.svg", "tags": [], "category": "c", "type": "service"}],
    }))
    result = tools.search_assets("cloud")
    assert set(result) == {"query", "results"}
    assert [m["ref"] for m in result["results"][0]["matches"]] == ["assets:aws/cloud"]


def test_tool_reports_all_disabled(no_assets, monkeypatch):
    _web_ui_asset(no_assets)
    monkeypatch.setattr(assets, "get_disabled_asset_sources", lambda: ["my-company"])
    result = tools.search_assets("logo")
    assert result["all_disabled"] is True
    assert result["results"] == [{"query": "logo", "matches": [], "total": 0}]


def test_ensure_assets_installed_async_starts_with_only_web_ui_assets(no_assets, monkeypatch):
    monkeypatch.setattr(download, "_background", {"state": "idle", "error": None, "thread": None})
    _web_ui_asset(no_assets)
    assert assets.assets_installed() is True and assets.catalog_installed() is False
    started = []
    monkeypatch.setattr(download, "install_assets", lambda sources, dest=None: started.append(list(sources)))
    assert download.ensure_assets_installed_async() is True
    download._background["thread"].join(timeout=10)
    assert started == [list(download.SUPPORTED_SOURCES)]


def test_ensure_assets_installed_async_does_not_start_with_only_extra_sources(no_assets, monkeypatch):
    monkeypatch.setattr(download, "_background", {"state": "idle", "error": None, "thread": None})
    extra = no_assets / "corp"
    extra.mkdir()
    (extra / "manifest.json").write_text(json.dumps({"icons": [{"name": "c", "file": "c.svg"}]}))
    monkeypatch.setattr(assets, "get_extra_sources", lambda: [{"manifest": str(extra / "manifest.json")}])
    assets.invalidate_manifest_cache()
    called = []
    monkeypatch.setattr(download, "install_assets", lambda *a, **k: called.append(1))
    assert download.ensure_assets_installed_async() is False
    assert called == []
    assert "warning" not in tools.search_assets("c")
