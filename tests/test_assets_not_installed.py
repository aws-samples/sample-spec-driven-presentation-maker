# SPDX-License-Identifier: MIT-0
"""A missing icon catalog must never take the MCP server down.

The core raises ``AssetsNotInstalledError``; the tool contract turns it into a
structured response; the local server installs the catalogs in the background
so a clone-free setup needs no separate step.
"""

from __future__ import annotations

import json
import os
import pathlib
import threading
import time

import pytest

import sdpm.config as config
from sdpm import tools
from sdpm.knowledge import assets
from sdpm.knowledge.assets import download, local_library
from sdpm.knowledge.assets.importers import aws as aws_importer
from sdpm.knowledge.assets.importers import lucide as lucide_importer
from sdpm.knowledge.assets.importers import material as material_importer
from sdpm.knowledge.assets.manifest import dump_manifest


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
    assert "query" not in result
    # Empty queries (list sources) take the same path.
    assert tools.search_assets([])["assets_installed"] is False
    assert tools.search_assets("")["assets_installed"] is False


def test_tool_reports_background_install_in_progress(no_assets, monkeypatch):
    monkeypatch.setattr(download, "_background", {"state": "running", "error": None, "thread": None})
    result = tools.search_assets("cloud")
    assert result["install_status"]["state"] == "running"
    assert "retry" in result["error"]


_IMPORTER_VERSIONS = {"aws": aws_importer.IMPORTER_VERSION, "material": material_importer.IMPORTER_VERSION,
                      "lucide": lucide_importer.IMPORTER_VERSION}


def _v2_catalog(root, source, description="cloud"):
    """An installed ``sdpm-assets/2`` catalog with one icon, written by the current importer."""
    target = root / "user" / "assets" / source
    target.mkdir(parents=True, exist_ok=True)
    (target / "cloud.svg").write_text("<svg/>")
    (target / "manifest.json").write_text(json.dumps(dump_manifest(
        source=source, description=description, items={"cloud": {"file": "cloud.svg"}},
        attrs={"sdpm": {"importer": _IMPORTER_VERSIONS[source]}},
    ), ensure_ascii=False), encoding="utf-8")


def _v1_catalog(root, source):
    target = root / "user" / "assets" / source
    target.mkdir(parents=True, exist_ok=True)
    (target / "manifest.json").write_text(json.dumps({
        "source": source,
        "icons": [{"name": "cloud", "file": "cloud.svg", "tags": [], "category": "c", "type": "service"}],
    }))


def test_ensure_assets_installed_async_runs_once_and_reports(no_assets, monkeypatch):
    monkeypatch.setattr(download, "_background", {"state": "idle", "error": None, "thread": None})
    calls: list[list[str]] = []

    def fake_install(sources, dest=None):
        calls.append(list(sources))
        for source in sources:
            _v2_catalog(no_assets, source)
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


def test_ensure_assets_installed_async_installs_the_missing_built_ins(no_assets, background, monkeypatch):
    _v2_catalog(no_assets, "aws")
    assets.invalidate_manifest_cache()
    calls: list[list[str]] = []
    monkeypatch.setattr(download, "install_assets", _recording_install(calls))
    assert download.ensure_assets_installed_async() is True
    background["thread"].join(timeout=10)
    assert calls == [["material", "lucide"]]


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
    assert listing["sources"] == [{"source": "my-company", "owner": "user", "count": 1, "tags": ["brand"]}]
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
    result = tools.search_assets(["cloud"])
    assert set(result) == {"results"}
    assert [m["ref"] for m in result["results"][0]["matches"]] == ["assets:aws/cloud"]


def test_tool_reports_all_disabled(no_assets, monkeypatch):
    _web_ui_asset(no_assets)
    monkeypatch.setattr(assets, "get_disabled_asset_sources", lambda: ["my-company"])
    result = tools.search_assets("logo")
    assert result["all_disabled"] is True
    [only] = result["results"]
    assert (only["query"], only["total"], only["matches"]) == ("logo", 0, [])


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


# ---------------------------------------------------------------------------
# Re-installing outdated catalogs and the cross-process install lock
# ---------------------------------------------------------------------------


@pytest.fixture
def background(no_assets, monkeypatch):
    """A fresh background state, a fast heartbeat, and no waiter left running afterwards."""
    state = {"state": "idle", "error": None, "thread": None, "waiter": None}
    monkeypatch.setattr(download, "_background", state)
    monkeypatch.setattr(download, "INSTALL_LOCK_HEARTBEAT", 0.01)
    yield state
    for name in ("waiter", "thread"):
        thread = state.get(name)
        if thread is not None:
            thread.join(timeout=10)
            assert not thread.is_alive(), f"{name} still running"


def _lock(root):
    return root / "user" / "assets" / ".install.lock"


def _fresh_lock(root, age=0.0):
    lock = _lock(root)
    lock.mkdir(parents=True)
    then = time.time() - age
    os.utime(lock, (then, then))
    return lock


def _recording_install(calls):
    def fake_install(sources, dest=None):
        calls.append(list(sources))
        return {"destination": str(dest), "sources": []}
    return fake_install


def _wait_until(predicate, timeout=5.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if predicate():
            return True
        time.sleep(0.01)
    return predicate()


def test_an_outdated_catalog_is_reinstalled_in_the_background(no_assets, background, monkeypatch):
    _v1_catalog(no_assets, "aws")
    _v2_catalog(no_assets, "material")
    calls: list[list[str]] = []
    monkeypatch.setattr(download, "install_assets", _recording_install(calls))
    assert download.ensure_assets_installed_async() is True
    background["thread"].join(timeout=10)
    assert calls == [["aws", "lucide"]]
    assert download.install_status() == {"state": "done", "error": None}
    assert not _lock(no_assets).exists()


def test_v2_catalogs_are_not_reinstalled(no_assets, background, monkeypatch):
    _v2_catalog(no_assets, "aws")
    _v2_catalog(no_assets, "material")
    calls: list[list[str]] = []
    monkeypatch.setattr(download, "install_assets", _recording_install(calls))
    assert download.ensure_assets_installed_async() is True
    background["thread"].join(timeout=10)
    assert calls == [["lucide"]]


def test_every_built_in_v2_catalog_installed_starts_nothing(no_assets, background, monkeypatch):
    for source in ("aws", "material", "lucide"):
        _v2_catalog(no_assets, source)
    calls: list[list[str]] = []
    monkeypatch.setattr(download, "install_assets", _recording_install(calls))
    assert download.ensure_assets_installed_async() is False
    assert calls == [] and background["waiter"] is None


@pytest.mark.parametrize("text", ["{not json", "[1, 2]", json.dumps({"format": "sdpm-assets/3", "assets": {}})])
def test_an_unreadable_or_unknown_manifest_is_reinstalled(no_assets, background, monkeypatch, text):
    _v2_catalog(no_assets, "material")
    target = no_assets / "user" / "assets" / "aws"
    target.mkdir(parents=True)
    (target / "manifest.json").write_text(text)
    calls: list[list[str]] = []
    monkeypatch.setattr(download, "install_assets", _recording_install(calls))
    assert download.ensure_assets_installed_async() is True
    background["thread"].join(timeout=10)
    assert calls == [["aws", "lucide"]]


def test_outdated_sources_reads_manifests_as_utf_8(no_assets, monkeypatch):
    _v2_catalog(no_assets, "aws", description="AWS — アイコン")
    _v2_catalog(no_assets, "material", description="Material — 記号")
    real = pathlib.Path.read_text

    def strict(self, *args, **kwargs):
        if kwargs.get("encoding") != "utf-8":
            raise UnicodeDecodeError("cp932", b"\x80", 0, 1, "locale encoding")
        return real(self, *args, **kwargs)

    monkeypatch.setattr(pathlib.Path, "read_text", strict)
    assert download._outdated_sources() == []


def test_a_fresh_lock_starts_nothing_and_reports_running(no_assets, background, monkeypatch):
    lock = _fresh_lock(no_assets)
    calls: list[list[str]] = []
    monkeypatch.setattr(download, "install_assets", _recording_install(calls))
    assert download.ensure_assets_installed_async() is False
    assert calls == []
    assert download.install_status() == {"state": "running", "error": None}
    waiter = background["waiter"]
    assert waiter is not None and waiter.is_alive()
    # One waiter per process.
    assert download.ensure_assets_installed_async() is False
    assert background["waiter"] is waiter
    # The owner finishes with aws and material: the waiter installs the missing lucide.
    _v2_catalog(no_assets, "aws")
    _v2_catalog(no_assets, "material")
    lock.rmdir()
    waiter.join(timeout=10)
    assert not waiter.is_alive()
    assert _wait_until(lambda: background["thread"] is not None)
    background["thread"].join(timeout=10)
    assert calls == [["lucide"]]


def test_the_waiter_starts_the_install_once_the_lock_goes_stale(no_assets, background, monkeypatch):
    lock = _fresh_lock(no_assets)
    calls: list[list[str]] = []
    monkeypatch.setattr(download, "install_assets", _recording_install(calls))
    assert download.ensure_assets_installed_async() is False
    then = time.time() - download.INSTALL_LOCK_STALE_AFTER - 1
    os.utime(lock, (then, then))  # the owner ended without removing it
    background["waiter"].join(timeout=10)
    assert _wait_until(lambda: background["thread"] is not None)
    background["thread"].join(timeout=10)
    assert calls == [list(download.SUPPORTED_SOURCES)]
    assert not lock.exists()


def test_a_stale_lock_is_taken_over(no_assets, background, monkeypatch):
    lock = _fresh_lock(no_assets, age=121)
    assert download.install_status() == {"state": "idle", "error": None}
    calls: list[list[str]] = []
    monkeypatch.setattr(download, "install_assets", _recording_install(calls))
    assert download.ensure_assets_installed_async() is True
    background["thread"].join(timeout=10)
    assert calls == [list(download.SUPPORTED_SOURCES)]
    assert download.install_status() == {"state": "done", "error": None}
    assert not lock.exists()


def test_the_heartbeat_keeps_the_lock_fresh(no_assets, background, monkeypatch):
    release = threading.Event()

    def slow_install(sources, dest=None):
        assert release.wait(10)
        return {}

    monkeypatch.setattr(download, "install_assets", slow_install)
    assert download.ensure_assets_installed_async() is True
    lock = _lock(no_assets)
    os.utime(lock, (1000, 1000))
    assert _wait_until(lambda: lock.stat().st_mtime > 1000)
    release.set()
    background["thread"].join(timeout=10)
    assert not lock.exists()


def test_a_heartbeat_error_stops_only_the_heartbeat(no_assets, background, monkeypatch, capsys):
    touched = []
    release = threading.Event()

    def failing_utime(path, *args, **kwargs):
        touched.append(path)
        release.set()
        raise OSError("lock taken")

    def slow_install(sources, dest=None):
        assert release.wait(10)
        time.sleep(0.1)  # several heartbeats would have passed
        return {}

    monkeypatch.setattr(download.os, "utime", failing_utime)
    monkeypatch.setattr(download, "install_assets", slow_install)
    assert download.ensure_assets_installed_async() is True
    background["thread"].join(timeout=10)
    assert download.install_status() == {"state": "done", "error": None}
    assert len(touched) == 1
    assert capsys.readouterr().err.count("WARNING: asset install lock: lock taken") == 1
    assert not _lock(no_assets).exists()


def test_the_lock_is_removed_after_a_failure(no_assets, background, monkeypatch):
    def boom(sources, dest=None):
        raise OSError("offline")

    monkeypatch.setattr(download, "install_assets", boom)
    assert download.ensure_assets_installed_async() is True
    background["thread"].join(timeout=10)
    assert download.install_status() == {"state": "failed", "error": "offline"}
    assert not _lock(no_assets).exists()


def test_a_lock_error_starts_nothing_and_the_waiter_retries(no_assets, background, monkeypatch, capsys):
    real_mkdir = os.mkdir
    failed = []

    def denied_once(path, *args, **kwargs):
        if str(path).endswith(".install.lock") and not failed:
            failed.append(path)
            raise PermissionError("denied")
        return real_mkdir(path, *args, **kwargs)

    monkeypatch.setattr(download.os, "mkdir", denied_once)
    calls: list[list[str]] = []
    monkeypatch.setattr(download, "install_assets", _recording_install(calls))
    assert download.ensure_assets_installed_async() is False
    assert calls == []
    assert "WARNING: asset install lock: denied" in capsys.readouterr().err
    background["waiter"].join(timeout=10)
    assert _wait_until(lambda: background["thread"] is not None)
    background["thread"].join(timeout=10)
    assert calls == [list(download.SUPPORTED_SOURCES)]


def test_the_install_lock_is_not_a_reserved_source_name(no_assets):
    bundled = no_assets / "bundled"
    (bundled / ".install.lock").mkdir(parents=True)
    (bundled / "aws").mkdir()
    builtin, _external, _org = local_library._readonly_names([])
    assert "aws" in builtin and ".install.lock" not in builtin
