# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""sdpm.knowledge.assets.local_library: the Local Web UI's user asset library."""

import io
import json
import os
import time
import uuid
from pathlib import Path

import pytest

from sdpm.knowledge import assets
from sdpm.knowledge.assets import local_library as lib
from sdpm.knowledge.assets.rules import AssetRejected

SVG = b'<svg xmlns="http://www.w3.org/2000/svg" width="320" height="100"><rect width="320" height="100"/></svg>'
SCRIPT_SVG = b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>'


def _png(width=4, height=2) -> bytes:
    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (width, height), "red").save(buf, format="PNG")
    return buf.getvalue()


def _manifest(directory: Path, icons, **extra) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "manifest.json").write_text(json.dumps({"icons": icons, **extra}))


@pytest.fixture
def env(monkeypatch, tmp_path):
    """XDG_CONFIG_HOME at tmp; built-in 'aws', an extra_sources 'corp', a hand-placed 'hand'."""
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "cfg"))
    monkeypatch.setenv("APPDATA", str(tmp_path / "cfg"))
    builtin = tmp_path / "skill" / "assets"
    _manifest(builtin / "aws", [{"name": "S3", "file": "s3.svg", "tags": ["storage"]}], source="aws")
    (builtin / "aws" / "s3.svg").write_bytes(SVG)
    extra_dir = tmp_path / "extra"
    _manifest(extra_dir, [{"name": "Corp", "file": "corp.svg"}], source="corp")
    files_dir = tmp_path / "extra-files"
    files_dir.mkdir()
    extra = [{"manifest": str(extra_dir / "manifest.json"), "files_dir": str(files_dir)}]
    user_root = tmp_path / "cfg" / "sdpm" / "assets"
    _manifest(user_root / "hand", [{"name": "Hand", "file": "hand.svg"}], source="hand")
    monkeypatch.setattr(assets, "ASSETS_DIR", builtin)
    monkeypatch.setattr(assets, "get_extra_sources", lambda: extra)
    monkeypatch.setattr(assets, "get_disabled_asset_sources", lambda: [])
    monkeypatch.setattr(assets, "_manifest_cache", None)
    yield {"tmp": tmp_path, "builtin": builtin, "user": user_root, "files_dir": files_dir}
    assets.invalidate_manifest_cache()


def _upload(tmp: Path, data: bytes, ext: str = ".svg") -> Path:
    path = tmp / f"upload-{uuid.uuid4().hex}{ext}"
    path.write_bytes(data)
    return path


def _item(env, name, data=SVG, ext=".svg", upload_id=None, **extra) -> dict:
    return {
        "path": str(_upload(env["tmp"], data, ext)), "uploadId": upload_id or uuid.uuid4().hex,
        "ext": ext, "name": name, **extra,
    }


def _read(env, source):
    return json.loads((env["user"] / source / "manifest.json").read_text())


# ---------------------------------------------------------------------------
# register
# ---------------------------------------------------------------------------

def test_register_creates_a_managed_source(env):
    [result] = lib.register("my-company", [_item(env, "logo", tags=["Brand", "brand"], description=" Main ")])
    assert result["status"] == "available"
    asset = result["asset"]
    assert asset["ref"] == "assets:my-company/logo"
    assert asset["kind"] == "user" and asset["editable"] is True
    assert asset["url"] == "/api/assets/file/user/my-company/logo.svg"
    assert asset["width"] == 320 and asset["height"] == 100 and asset["aspectRatio"] == 3.2
    assert asset["tags"] == ["Brand"] and asset["description"] == "Main"
    assert "uploadId" not in asset

    manifest = _read(env, "my-company")
    assert manifest["source"] == "my-company"
    assert manifest["managedBy"] == "sdpm" and manifest["recolorProtected"] is True
    [entry] = manifest["icons"]
    assert entry["file"] == "logo.svg" and entry["format"] == "svg" and entry["bytes"] > 0
    assert entry["uploadId"] and entry["createdAt"] and entry["updatedAt"]
    assert (env["user"] / "my-company" / "logo.svg").is_file()
    assert not (env["user"] / "my-company" / ".lock").exists()
    assert assets.resolve_asset_path("assets:my-company/logo") == env["user"] / "my-company" / "logo.svg"


def test_register_same_upload_id_twice_is_one_asset(env):
    item = _item(env, "logo")
    first = lib.register("brand", [item])
    second = lib.register("brand", [dict(item)])
    assert first[0]["status"] == second[0]["status"] == "available"
    assert len(_read(env, "brand")["icons"]) == 1
    assert sorted(p.name for p in (env["user"] / "brand").iterdir()) == ["logo.svg", "manifest.json"]


def test_register_rejects_per_item_in_input_order(env):
    png = _png()
    results = lib.register("brand", [
        _item(env, "bad", SCRIPT_SVG),
        _item(env, "fake", png, ".jpg"),
        _item(env, "ok", png, ".png"),
        _item(env, "Bad Name"),
        _item(env, "ok"),
    ])
    assert [r["status"] for r in results] == ["rejected", "rejected", "available", "rejected", "rejected"]
    assert results[0]["code"] == "svg_active_content"
    assert results[1]["code"] == "extension_mismatch"
    assert results[3]["code"] == "name_invalid"
    assert results[4]["code"] == "name_taken"
    assert results[2]["asset"]["format"] == "png" and results[2]["asset"]["width"] == 4
    assert [i["name"] for i in _read(env, "brand")["icons"]] == ["ok"]


def test_register_other_upload_id_same_name_is_name_taken(env):
    lib.register("brand", [_item(env, "logo")])
    [result] = lib.register("brand", [_item(env, "logo")])
    assert result["code"] == "name_taken"


def test_register_does_not_overwrite_a_file_missing_from_the_manifest(env):
    lib.register("brand", [_item(env, "logo")])
    stray = env["user"] / "brand" / "other.svg"
    stray.write_bytes(b"hand placed")
    [result] = lib.register("brand", [_item(env, "other")])
    assert result["code"] == "name_taken"
    assert stray.read_bytes() == b"hand placed"


@pytest.mark.parametrize("bad", [
    {"uploadId": "XYZ"},
    {"ext": ".gif"},
    {"ext": None},
])
def test_register_malformed_batch_is_invalid_request(env, bad):
    item = {**_item(env, "logo"), **bad}
    with pytest.raises(AssetRejected) as error:
        lib.register("brand", [item])
    assert error.value.code == "invalid_request"
    assert not (env["user"] / "brand").exists()


def test_register_repeated_upload_id_in_one_batch_is_invalid_request(env):
    upload_id = uuid.uuid4().hex
    with pytest.raises(AssetRejected) as error:
        lib.register("brand", [_item(env, "a", upload_id=upload_id), _item(env, "b", upload_id=upload_id)])
    assert error.value.code == "invalid_request"


def test_register_uppercase_ext_is_accepted(env):
    [result] = lib.register("brand", [_item(env, "logo", ext=".SVG")])
    assert result["status"] == "available"


@pytest.mark.parametrize("source, code", [
    ("aws", "read_only"),          # built-in
    ("corp", "read_only"),         # extra_sources
    ("hand", "read_only"),         # hand-placed user-local
    ("items", "source_reserved"),  # route word
    ("Bad_Name", "source_invalid"),
])
def test_register_source_checks(env, source, code):
    with pytest.raises(AssetRejected) as error:
        lib.register(source, [_item(env, "logo")])
    assert error.value.code == code
    assert json.loads((env["user"] / "hand" / "manifest.json").read_text())["icons"] == [
        {"name": "Hand", "file": "hand.svg"}
    ]


def test_register_into_user_source_sharing_a_builtin_name_is_source_reserved(env):
    _manifest(env["user"] / "aws", [], source="aws", managedBy="sdpm")
    with pytest.raises(AssetRejected) as error:
        lib.register("aws", [_item(env, "logo")])
    assert error.value.code == "source_reserved"


def test_inspect_runs_outside_the_lock(env, monkeypatch):
    real = lib.inspect_asset
    calls = []

    def spy(data, filename):
        calls.append(filename)
        assert not (env["user"] / "brand" / ".lock").exists()
        return real(data, filename)

    monkeypatch.setattr(lib, "inspect_asset", spy)
    lib.register("brand", [_item(env, "a"), _item(env, "b")])
    lib.register("brand", [_item(env, "c")])
    assert calls == ["source.svg"] * 3


def test_manifest_write_failure_removes_the_body(env, monkeypatch):
    def fail(directory, manifest):
        raise OSError("disk full")

    monkeypatch.setattr(lib, "_write_manifest", fail)
    [result] = lib.register("brand", [_item(env, "logo")])
    assert result["code"] == "storage_error"
    assert not (env["user"] / "brand" / "logo.svg").exists()


# ---------------------------------------------------------------------------
# lock
# ---------------------------------------------------------------------------

def test_lock_timeout_is_busy(env, monkeypatch):
    monkeypatch.setattr(lib, "LOCK_TIMEOUT", 0.2)
    monkeypatch.setattr(lib, "LOCK_POLL_INTERVAL", 0.01)
    lib.register("brand", [_item(env, "a")])
    (env["user"] / "brand" / ".lock").mkdir()
    [result] = lib.register("brand", [_item(env, "b")])
    assert result["code"] == "busy"
    with pytest.raises(AssetRejected) as error:
        lib.delete_asset("brand", "a")
    assert error.value.code == "busy"


def test_stale_lock_is_taken_over(env, monkeypatch):
    monkeypatch.setattr(lib, "LOCK_TIMEOUT", 0.5)
    monkeypatch.setattr(lib, "LOCK_STALE_AFTER", 1.0)
    lib.register("brand", [_item(env, "a")])
    lock = env["user"] / "brand" / ".lock"
    lock.mkdir()
    old = time.time() - 5
    os.utime(lock, (old, old))
    [result] = lib.register("brand", [_item(env, "b")])
    assert result["status"] == "available"
    assert not lock.exists()


# ---------------------------------------------------------------------------
# update
# ---------------------------------------------------------------------------

def test_update_renames_and_keeps_upload_id(env):
    item = _item(env, "logo")
    lib.register("brand", [item])
    view = lib.update("brand", "logo", new_name="logo-main", tags=["a"], description="d")
    assert view["name"] == "logo-main" and view["file"] == "logo-main.svg"
    assert view["tags"] == ["a"] and view["description"] == "d"
    [entry] = _read(env, "brand")["icons"]
    assert entry["uploadId"] == item["uploadId"]
    assert (env["user"] / "brand" / "logo-main.svg").is_file()
    assert not (env["user"] / "brand" / "logo.svg").exists()


def test_update_rename_onto_existing_name_or_file_is_name_taken(env):
    lib.register("brand", [_item(env, "a"), _item(env, "b")])
    with pytest.raises(AssetRejected) as error:
        lib.update("brand", "a", new_name="b")
    assert error.value.code == "name_taken"
    (env["user"] / "brand" / "c.svg").write_bytes(b"hand placed")
    with pytest.raises(AssetRejected) as error:
        lib.update("brand", "a", new_name="c")
    assert error.value.code == "name_taken"
    assert (env["user"] / "brand" / "c.svg").read_bytes() == b"hand placed"


def test_update_rolls_the_file_back_when_the_manifest_fails(env, monkeypatch):
    lib.register("brand", [_item(env, "a")])
    monkeypatch.setattr(lib, "_write_manifest", lambda d, m: (_ for _ in ()).throw(OSError("full")))
    with pytest.raises(AssetRejected) as error:
        lib.update("brand", "a", new_name="z")
    assert error.value.code == "storage_error"
    assert (env["user"] / "brand" / "a.svg").is_file()
    assert not (env["user"] / "brand" / "z.svg").exists()


@pytest.mark.parametrize("source, name, code", [
    ("aws", "s3", "read_only"),
    ("corp", "corp", "read_only"),
    ("hand", "Hand", "read_only"),
    ("nope", "x", "not_found"),
    ("brand", "missing", "not_found"),
])
def test_update_and_delete_targets(env, source, name, code):
    lib.register("brand", [_item(env, "a")])
    for call in (
        lambda: lib.update(source, name, tags=["t"]),
        lambda: lib.delete_asset(source, name),
    ):
        with pytest.raises(AssetRejected) as error:
            call()
        assert error.value.code == code
    if code == "read_only" or source == "nope":
        with pytest.raises(AssetRejected) as error:
            lib.delete_source(source)
        assert error.value.code == code


def test_update_bad_tags(env):
    lib.register("brand", [_item(env, "a")])
    with pytest.raises(AssetRejected) as error:
        lib.update("brand", "a", tags="x")
    assert error.value.code == "tags_invalid"


# ---------------------------------------------------------------------------
# delete
# ---------------------------------------------------------------------------

def test_delete_last_asset_empties_the_source(env):
    lib.register("brand", [_item(env, "a"), _item(env, "b")])
    assert lib.delete_asset("brand", "a") == {"source_emptied": False}
    assert not (env["user"] / "brand" / "a.svg").exists()
    assert lib.delete_asset("brand", "b") == {"source_emptied": True}
    assert not (env["user"] / "brand").exists()


def test_delete_source_keeps_unlisted_files(env):
    lib.register("brand", [_item(env, "a"), _item(env, "b")])
    stray = env["user"] / "brand" / "mine.png"
    stray.write_bytes(b"x")
    assert lib.delete_source("brand") == {"count": 2, "source_emptied": True}
    assert sorted(p.name for p in (env["user"] / "brand").iterdir()) == ["mine.png"]
    assert all(r["source"] != "brand" for r in lib.overview()["sources"])


def test_delete_never_writes_state_json(env):
    lib.register("brand", [_item(env, "a")])
    lib.delete_source("brand")
    assert not (env["tmp"] / "cfg" / "sdpm" / "state.json").exists()


# ---------------------------------------------------------------------------
# reads
# ---------------------------------------------------------------------------

def test_overview_lists_every_kind(env, monkeypatch):
    lib.register("brand", [_item(env, "a")])
    monkeypatch.setattr(assets, "get_disabled_asset_sources", lambda: ["aws"])
    result = lib.overview()
    rows = {(r["source"], r["kind"]): r for r in result["sources"]}
    assert set(rows) == {("aws", "builtin"), ("brand", "user"), ("corp", "external"), ("hand", "external")}
    assert rows[("aws", "builtin")]["enabled"] is False
    assert rows[("brand", "user")]["editable"] is True
    assert result["catalog_installed"] is True
    assert {"aws", "corp", "hand", "items"} <= set(result["rules"]["reservedSources"])


def test_list_assets_and_not_found(env):
    lib.register("brand", [_item(env, "b"), _item(env, "a")])
    listing = lib.list_assets("brand", "user")
    assert listing["total"] == 2 and [a["name"] for a in listing["assets"]] == ["a", "b"]
    assert lib.list_assets("brand", "user", offset=1, limit=1)["assets"][0]["name"] == "b"
    builtin = lib.list_assets("aws", "builtin")["assets"][0]
    assert builtin["kind"] == "builtin" and builtin["editable"] is False
    assert builtin["url"] == "/api/assets/file/builtin/aws/s3.svg"
    for source, kind in (("missing", "user"), ("aws", "user"), ("brand", "builtin")):
        with pytest.raises(AssetRejected) as error:
            lib.list_assets(source, kind)
        assert error.value.code == "not_found"


def test_asset_names(env):
    lib.register("brand", [_item(env, "b"), _item(env, "a")])
    assert lib.asset_names("brand") == ["a", "b"]
    assert lib.asset_names("new-source") == []
    assert lib.asset_names("aws") == []


def test_source_dirs_include_legacy_and_extra_files_dir(env):
    legacy = env["builtin"].parent / "icons"
    _manifest(legacy, [{"name": "Old", "file": "old.svg"}])
    lib.register("brand", [_item(env, "a")])
    dirs = lib.source_dirs()
    assert dirs["builtin/aws"] == str(env["builtin"] / "aws")
    assert dirs["builtin/icons-legacy"] == str(legacy)
    assert dirs["external/corp"] == str(env["files_dir"])
    assert dirs["user/brand"] == str(env["user"] / "brand")
    assert dirs["external/hand"] == str(env["user"] / "hand")


def test_check_enable_target(env):
    lib.check_enable_target("aws")
    lib.check_enable_target("corp")
    with pytest.raises(AssetRejected) as error:
        lib.check_enable_target("missing")
    assert error.value.code == "not_found"


def test_file_url_encodes_each_segment():
    assert lib.file_url("external", "My Brand", "sub dir/a#b.svg") == \
        "/api/assets/file/external/My%20Brand/sub%20dir/a%23b.svg"
