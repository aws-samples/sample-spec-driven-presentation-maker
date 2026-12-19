# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""sdpm.knowledge.assets.local_cli: the JSON process the Local Web UI spawns."""

import json
import os
import subprocess
import sys
import uuid
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
SDPM_ROOT = REPO / "sdpm"
BOOT = "import sys; sys.path.insert(0, sys.argv[1]); from sdpm.knowledge.assets.local_cli import main; main()"
SVG = b'<svg xmlns="http://www.w3.org/2000/svg" width="20" height="10"><rect width="20" height="10"/></svg>'
SCRIPT_SVG = b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>'


@pytest.fixture
def cfg(tmp_path, monkeypatch):
    """A config home with an extra_sources catalog (so no catalog warning) and no Web UI sources."""
    home = tmp_path / "cfg"
    extra = tmp_path / "extra"
    extra.mkdir(parents=True)
    (extra / "manifest.json").write_text(json.dumps({
        "source": "corp", "icons": [{"name": "Logo Mark", "file": "logo-mark.svg", "tags": ["logo"]}],
    }))
    (extra / "logo-mark.svg").write_bytes(SVG)
    (home / "sdpm").mkdir(parents=True)
    (home / "sdpm" / "config.json").write_text(json.dumps({"extra_sources": [{"manifest": str(extra / "manifest.json")}]}))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(home))
    monkeypatch.setenv("APPDATA", str(home))
    from sdpm.knowledge.assets import invalidate_manifest_cache
    invalidate_manifest_cache()
    yield home
    invalidate_manifest_cache()


def _env(home: Path) -> dict:
    return {**os.environ, "XDG_CONFIG_HOME": str(home), "APPDATA": str(home)}


def _run(home: Path, request, *, code: str = BOOT):
    proc = subprocess.run(
        [sys.executable, "-c", code, str(SDPM_ROOT)],
        input=json.dumps(request) if not isinstance(request, str) else request,
        capture_output=True, text=True, env=_env(home), cwd=str(REPO), timeout=120,
    )
    return proc


def _ok(home: Path, request):
    proc = _run(home, request)
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout)


def test_uv_run_entry_overview(cfg):
    """The exact way the Web UI spawns it: `uv run python -c BOOT <sdpm root>`."""
    proc = subprocess.run(
        ["uv", "run", "python", "-c", BOOT, str(SDPM_ROOT)],
        input=json.dumps({"op": "overview"}), capture_output=True, text=True,
        env=_env(cfg), cwd=str(REPO), timeout=300,
    )
    assert proc.returncode == 0, proc.stderr
    answer = json.loads(proc.stdout)
    assert {"sources", "rules", "catalog_installed"} <= set(answer)
    assert any(r["source"] == "corp" and r["kind"] == "external" for r in answer["sources"])


def test_register_then_search(cfg, tmp_path):
    upload = tmp_path / "up.svg"
    upload.write_bytes(SVG)
    bad = tmp_path / "bad.svg"
    bad.write_bytes(SCRIPT_SVG)
    answer = _ok(cfg, {"op": "register", "source": "my-company", "items": [
        {"path": str(upload), "uploadId": uuid.uuid4().hex, "ext": ".svg", "key": "logo",
         "aliases": ["Company Logo"], "tags": ["brand"], "description": "Company logo"},
        {"path": str(bad), "uploadId": uuid.uuid4().hex, "ext": ".svg", "key": "bad"},
    ]})
    ok, rejected = answer["results"]
    assert ok["status"] == "available" and ok["asset"]["ref"] == "assets:my-company/logo"
    assert (ok["asset"]["label"], ok["asset"]["aliases"]) == ("Company Logo", ["Company Logo"])
    assert rejected == {"status": "rejected", "code": "svg_active_content", "message": rejected["message"]}

    names = _ok(cfg, {"op": "names", "source": "my-company"})
    assert names == {"names": ["logo"]}
    tags = _ok(cfg, {"op": "tags", "source": "my-company"})
    assert [(t["tag"], t["count"]) for t in tags["tags"]] == [("brand", 1)]
    assert _ok(cfg, {"op": "tags", "source": "missing"}) == {"tags": []}

    search = _ok(cfg, {"op": "search", "q": "logo"})
    matches = {m["ref"]: m for m in search["results"][0]["matches"]}
    assert matches["assets:my-company/logo"]["sourceKind"] == "user"
    assert matches["assets:my-company/logo"]["url"] == "/api/assets/file/user/my-company/logo.svg"
    assert matches["assets:corp/logo-mark"]["sourceKind"] == "external"

    from sdpm.tools import search_assets
    for query in ("logo", ""):
        cli = _ok(cfg, {"op": "search", "q": query})
        for result in cli.get("results", []):
            for match in result["matches"]:
                match.pop("sourceKind")
                match.pop("url")
        assert cli == search_assets(queries=[query] if query else [])


def test_update_and_delete_take_key_new_key_kind_and_background(cfg, tmp_path):
    upload = tmp_path / "up.svg"
    upload.write_bytes(SVG)
    [result] = _ok(cfg, {"op": "register", "source": "brand", "items": [
        {"path": str(upload), "uploadId": uuid.uuid4().hex, "ext": ".svg", "key": "logo",
         "kind": "logo", "background": "dark"},
    ]})["results"]
    assert (result["asset"]["kind"], result["asset"]["background"]) == ("logo", "dark")
    asset = _ok(cfg, {"op": "update", "source": "brand", "key": "logo", "new_key": "mark",
                      "kind": "icon", "background": ""})["asset"]
    assert (asset["key"], asset["kind"]) == ("mark", "icon") and "background" not in asset
    assert _ok(cfg, {"op": "update", "source": "brand", "key": "mark", "kind": "logos"})["error"]["code"] == \
        "invalid_request"
    assert _ok(cfg, {"op": "delete_asset", "source": "brand", "key": "mark"}) == {"source_emptied": True}


def test_rejected_operation_answers_error_with_exit_0(cfg):
    assert _ok(cfg, {"op": "list", "source": "missing", "kind": "user"}) == {
        "error": {"code": "not_found", "message": "Source 'missing' (user) does not exist"}
    }
    assert _ok(cfg, {"op": "delete_source", "source": "corp"})["error"]["code"] == "read_only"
    assert _ok(cfg, {"op": "nope"})["error"]["code"] == "invalid_request"
    assert _ok(cfg, "not json")["error"]["code"] == "invalid_request"
    assert _ok(cfg, {"op": "check_enable_target", "source": "corp"}) == {"ok": True}


def test_unexpected_failure_exits_1_with_traceback(cfg, tmp_path):
    code = (
        "import sys; sys.path.insert(0, sys.argv[1]);"
        "from sdpm.knowledge.assets import local_library;"
        "local_library.overview = lambda: 1 / 0;"
        "from sdpm.knowledge.assets.local_cli import main; main()"
    )
    proc = _run(cfg, {"op": "overview"}, code=code)
    assert proc.returncode == 1
    assert "ZeroDivisionError" in proc.stderr
    assert proc.stdout == ""


def test_search_does_not_import_sdpm_tools(cfg):
    code = (
        "import sys, io, json; sys.path.insert(0, sys.argv[1]);"
        "from sdpm.knowledge.assets.local_cli import main;"
        "out = io.StringIO(); real = sys.stdout; sys.stdout = out\n"
        "try:\n    main()\nexcept SystemExit:\n    pass\n"
        "sys.stdout = real;"
        "print(json.dumps(sorted(m for m in sys.modules if m == 'sdpm.tools' or m.startswith('sdpm.tools.'))))"
    )
    proc = _run(cfg, {"op": "search", "q": "logo"}, code=code)
    assert proc.returncode == 0, proc.stderr
    assert json.loads(proc.stdout) == []
