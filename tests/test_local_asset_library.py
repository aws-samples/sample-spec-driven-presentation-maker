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
        "ext": ext, "key": name, **extra,
    }


def _read(env, source):
    return json.loads((env["user"] / source / "manifest.json").read_text())


def _schema_errors(manifest) -> list:
    from jsonschema import Draft202012Validator

    from sdpm.knowledge.assets.manifest import SCHEMA_PATH

    validator = Draft202012Validator(json.loads(SCHEMA_PATH.read_text(encoding="utf-8")))
    return list(validator.iter_errors(manifest))


#: A source as the Phase 1 Web UI wrote it (v1, every attribute that version stored).
PHASE1_ITEM = {
    "name": "old", "file": "old.svg", "tags": ["Brand"], "description": "Old one", "aspectRatio": 3.2,
    "format": "svg", "width": 320, "height": 100, "bytes": 99,
    "sanitized": {"changed": False, "visual": False, "removed": []},
    "uploadId": "ab" * 16, "createdAt": "2026-12-01T00:00:00Z", "updatedAt": "2026-12-01T00:00:00Z",
}


def _phase1_source(env, source="brand", items=(PHASE1_ITEM,)) -> Path:
    directory = env["user"] / source
    _manifest(directory, list(items), source=source, managedBy="sdpm", recolorProtected=True)
    for item in items:
        (directory / item["file"]).write_bytes(SVG)
    return directory


# ---------------------------------------------------------------------------
# register
# ---------------------------------------------------------------------------

def test_register_creates_a_managed_source(env):
    [result] = lib.register("my-company", [_item(env, "logo", tags=["Brand", "brand"], description=" Main ")])
    assert result["status"] == "available"
    asset = result["asset"]
    assert asset["ref"] == "assets:my-company/logo"
    assert asset["key"] == "logo" and (asset["label"], asset["aliases"]) == ("logo", [])
    assert asset["sourceKind"] == "user" and asset["editable"] is True
    assert "kind" not in asset and "background" not in asset
    assert asset["url"] == "/api/assets/file/user/my-company/logo.svg"
    assert asset["width"] == 320 and asset["height"] == 100 and asset["aspectRatio"] == 3.2
    assert asset["tags"] == ["Brand"] and asset["description"] == "Main"
    assert "uploadId" not in asset

    manifest = _read(env, "my-company")
    assert manifest["format"] == "sdpm-assets/2" and manifest["source"] == "my-company"
    assert manifest["managedBy"] == "sdpm" and manifest["recolor"] is False
    assert _schema_errors(manifest) == []
    [(key, entry)] = manifest["assets"].items()
    assert key == "logo" and "name" not in entry and "aliases" not in entry
    record = entry["attrs"]["sdpm"]
    assert entry["file"] == "logo.svg" and record["format"] == "svg" and record["bytes"] > 0
    assert record["uploadId"] and record["createdAt"] and record["updatedAt"]
    assert (env["user"] / "my-company" / "logo.svg").is_file()
    assert not (env["user"] / "my-company" / ".lock").exists()
    assert assets.resolve_asset_path("assets:my-company/logo") == env["user"] / "my-company" / "logo.svg"


def test_register_same_upload_id_twice_is_one_asset(env):
    item = _item(env, "logo")
    first = lib.register("brand", [item])
    second = lib.register("brand", [dict(item)])
    assert first[0]["status"] == second[0]["status"] == "available"
    assert len(_read(env, "brand")["assets"]) == 1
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
    assert list(_read(env, "brand")["assets"]) == ["ok"]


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
    ("aws", "source_reserved"),    # built-in: the same answer as Cloud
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


def test_register_kind_and_background(env):
    [result] = lib.register("brand", [_item(env, "logo", kind="logo", background="dark")])
    assert (result["asset"]["kind"], result["asset"]["background"]) == ("logo", "dark")
    entry = _read(env, "brand")["assets"]["logo"]
    assert (entry["kind"], entry["background"]) == ("logo", "dark")
    [plain] = lib.register("brand", [_item(env, "plain", kind="", background="")])
    assert "kind" not in plain["asset"] and "background" not in _read(env, "brand")["assets"]["plain"]
    assert _schema_errors(_read(env, "brand")) == []


def test_register_aliases(env):
    [result] = lib.register("brand", [_item(env, "asset-1", aliases=[" ロゴ最終版 ", "mark", "Mark"])])
    asset = result["asset"]
    assert (asset["key"], asset["label"], asset["aliases"]) == ("asset-1", "ロゴ最終版", ["ロゴ最終版", "mark"])
    stored = _read(env, "brand")["assets"]["asset-1"]
    assert stored["aliases"] == ["ロゴ最終版", "mark"] and "name" not in stored
    assert list(stored)[:3] == ["file", "aliases", "tags"]
    [same] = lib.register("brand", [_item(env, "logo", aliases=["logo"])])
    assert "aliases" not in _read(env, "brand")["assets"]["logo"] and same["asset"]["label"] == "logo"
    assert _schema_errors(_read(env, "brand")) == []
    refs = [m["ref"] for m in assets.search_assets("ロゴ最終版")["results"][0]["matches"]]
    assert refs == ["assets:brand/asset-1"]


@pytest.mark.parametrize("aliases", [3, "B", [3], ["x" * 201], [f"a{i}" for i in range(51)]])
def test_register_bad_aliases_rejects_that_item(env, aliases):
    bad, ok = lib.register("brand", [_item(env, "a", aliases=aliases), _item(env, "b", aliases=["B"])])
    assert bad["code"] == "invalid_request" and ok["status"] == "available"
    assert list(_read(env, "brand")["assets"]) == ["b"]


def test_register_without_a_key_is_name_invalid(env):
    item = _item(env, "a")
    del item["key"]
    [result] = lib.register("brand", [{**item, "name": "a"}])
    assert result["code"] == "name_invalid"


def test_tag_summary(env):
    lib.register("brand", [_item(env, "a", tags=["logo", "brand"]), _item(env, "b", tags=["brand"])])
    rows = lib.tag_summary("brand")
    assert [(r["tag"], r["count"]) for r in rows] == [("brand", 2), ("logo", 1)]
    assert all(r["lastUsed"] for r in rows)
    assert lib.tag_summary("missing") == [] and lib.tag_summary("corp") == []


@pytest.mark.parametrize("bad", [{"kind": "logos"}, {"background": "grey"}, {"kind": 3}])
def test_register_bad_kind_or_background_rejects_the_batch(env, bad):
    with pytest.raises(AssetRejected) as error:
        lib.register("brand", [_item(env, "ok"), _item(env, "logo", **bad)])
    assert error.value.code == "invalid_request"
    assert not (env["user"] / "brand").exists()


def test_update_sets_and_clears_kind_and_background(env):
    lib.register("brand", [_item(env, "logo")])
    view = lib.update("brand", "logo", kind="logo", background="light")
    assert (view["kind"], view["background"]) == ("logo", "light")
    assert _read(env, "brand")["assets"]["logo"]["background"] == "light"
    view = lib.update("brand", "logo", background="")
    assert view["kind"] == "logo" and "background" not in view
    assert "background" not in _read(env, "brand")["assets"]["logo"]
    view = lib.update("brand", "logo", tags=["x"])
    assert view["kind"] == "logo"
    view = lib.update("brand", "logo", background="both")
    assert view["background"] == "both" == _read(env, "brand")["assets"]["logo"]["background"]
    assert _schema_errors(_read(env, "brand")) == []
    for bad in ({"kind": "logos"}, {"background": "grey"}):
        with pytest.raises(AssetRejected) as error:
            lib.update("brand", "logo", **bad)
        assert error.value.code == "invalid_request"
    with pytest.raises(AssetRejected) as error:
        lib.update("brand", "logo")
    assert error.value.code == "invalid_request"


def test_phase1_manifest_becomes_v2_on_the_first_write(env):
    directory = _phase1_source(env)
    assert lib.list_assets("brand", "user")["assets"][0]["key"] == "old"
    # The same uploadId answers the stored asset again.
    [again] = lib.register("brand", [_item(env, "old", upload_id=PHASE1_ITEM["uploadId"])])
    assert again["status"] == "available" and again["asset"]["key"] == "old"
    assert "icons" in json.loads((directory / "manifest.json").read_text())  # nothing written yet
    [new] = lib.register("brand", [_item(env, "new")])
    assert new["status"] == "available"
    manifest = _read(env, "brand")
    assert manifest["format"] == "sdpm-assets/2" and "icons" not in manifest
    assert list(manifest["assets"]) == ["old", "new"]
    assert _schema_errors(manifest) == []
    old = manifest["assets"]["old"]
    assert "name" not in old and "aliases" not in old
    assert old["tags"] == ["Brand"] and old["description"] == "Old one"
    assert old["attrs"]["sdpm"]["uploadId"] == PHASE1_ITEM["uploadId"]
    assert old["attrs"]["sdpm"]["width"] == 320
    assert assets.resolve_asset_path("assets:brand/old") == directory / "old.svg"
    # A rename after the conversion: the label follows the new key.
    view = lib.update("brand", "old", new_key="renamed")
    assert (view["key"], view["label"]) == ("renamed", "renamed")
    assert "aliases" not in _read(env, "brand")["assets"]["renamed"]


def test_rename_keeps_the_aliases(env):
    lib.register("brand", [_item(env, "a", aliases=["Bee"])])
    view = lib.update("brand", "a", new_key="a2")
    assert (view["label"], view["aliases"]) == ("Bee", ["Bee"])
    assert _read(env, "brand")["assets"]["a2"]["aliases"] == ["Bee"]


def test_a_write_drops_the_name_of_a_manifest_that_has_one(env):
    directory = env["user"] / "brand"
    directory.mkdir(parents=True)
    (directory / "a.svg").write_bytes(SVG)
    (directory / "manifest.json").write_text(json.dumps({
        "format": "sdpm-assets/2", "source": "brand", "managedBy": "sdpm",
        "assets": {"a": {"file": "a.svg", "name": "Bee", "tags": []}}}))
    assert lib.list_assets("brand", "user")["assets"][0]["label"] == "a"
    lib.register("brand", [_item(env, "b")])
    manifest = _read(env, "brand")
    assert manifest["assets"]["a"] == {"file": "a.svg", "tags": []}
    assert _schema_errors(manifest) == []


def test_top_level_description_license_kind_and_attrs_survive_a_write(env):
    directory = env["user"] / "brand"
    directory.mkdir(parents=True)
    (directory / "manifest.json").write_text(json.dumps({
        "format": "sdpm-assets/2", "source": "brand", "description": "Our marks", "license": "CC-BY-4.0",
        "managedBy": "sdpm", "kind": "logo", "attrs": {"brand": {"origin": "hand"}}, "assets": {}}))
    [result] = lib.register("brand", [_item(env, "mark")])
    assert result["asset"]["kind"] == "logo"
    manifest = _read(env, "brand")
    assert (manifest["description"], manifest["license"], manifest["kind"]) == ("Our marks", "CC-BY-4.0", "logo")
    assert manifest["attrs"] == {"brand": {"origin": "hand"}}
    assert list(manifest["assets"]) == ["mark"]


@pytest.mark.parametrize("data", [
    {"format": "sdpm-assets/3", "source": "brand", "managedBy": "sdpm", "assets": {"a": {"file": "a.svg"}}},
    {"source": "brand", "managedBy": "sdpm", "assets": {"a": {"file": "a.svg"}}},
    {"format": "sdpm-assets/2", "source": "brand", "managedBy": "sdpm", "assets": [{"file": "a.svg"}]},
    {"source": "brand", "managedBy": "sdpm", "icons": "a.svg"},
])
def test_managed_manifest_this_version_cannot_read_is_never_written(env, data):
    directory = env["user"] / "brand"
    directory.mkdir(parents=True)
    (directory / "a.svg").write_bytes(SVG)
    raw = json.dumps(data).encode()
    (directory / "manifest.json").write_bytes(raw)
    [result] = lib.register("brand", [_item(env, "b")])
    assert result["code"] == "read_only" and "cannot change" in result["message"]
    for call in (lambda: lib.update("brand", "a", tags=["t"]), lambda: lib.delete_asset("brand", "a"),
                 lambda: lib.delete_source("brand")):
        with pytest.raises(AssetRejected) as error:
            call()
        assert error.value.code == "read_only"
    assert (directory / "manifest.json").read_bytes() == raw
    assert sorted(p.name for p in directory.iterdir()) == ["a.svg", "manifest.json"]


def test_phase1_manifest_with_a_key_v2_cannot_store_is_read_only(env):
    bad = {**PHASE1_ITEM, "name": "a:b", "file": "a:b.svg", "uploadId": "cd" * 16}
    directory = _phase1_source(env, items=(PHASE1_ITEM, bad))
    raw = (directory / "manifest.json").read_bytes()
    [result] = lib.register("brand", [_item(env, "new")])
    assert result["code"] == "read_only" and "fix the manifest by hand" in result["message"]
    with pytest.raises(AssetRejected) as error:
        lib.update("brand", "old", tags=["t"])
    assert error.value.code == "read_only"
    assert (directory / "manifest.json").read_bytes() == raw
    assert not (directory / "new.svg").exists()


def test_managed_manifest_with_skipped_items_or_values_is_never_written(env):
    directory = env["user"] / "brand"
    directory.mkdir(parents=True)
    for name in ("a.svg", "b.svg"):
        (directory / name).write_bytes(SVG)
    raw = json.dumps({
        "format": "sdpm-assets/2", "source": "brand", "managedBy": "sdpm",
        "assets": {"a": {"file": "a.svg", "kind": "banner"}, "b:c": {"file": "b.svg"}},
    }).encode()
    (directory / "manifest.json").write_bytes(raw)
    [result] = lib.register("brand", [_item(env, "new")])
    assert result["code"] == "read_only" and "fix the manifest by hand" in result["message"]
    for call in (lambda: lib.update("brand", "a", tags=["t"]), lambda: lib.delete_asset("brand", "a")):
        with pytest.raises(AssetRejected) as error:
            call()
        assert error.value.code == "read_only"
    assert (directory / "manifest.json").read_bytes() == raw
    assert sorted(p.name for p in directory.iterdir()) == ["a.svg", "b.svg", "manifest.json"]


def test_folder_without_manifest_holding_files_is_read_only(env):
    plain = env["user"] / "plain"
    plain.mkdir(parents=True)
    (plain / "thing.png").write_bytes(b"png")
    with pytest.raises(AssetRejected) as error:
        lib.register("plain", [_item(env, "logo")])
    assert error.value.code == "read_only"
    assert sorted(p.name for p in plain.iterdir()) == ["thing.png"]
    assert "plain" in lib.overview()["rules"]["reservedSources"]


@pytest.mark.parametrize("leftovers", [
    [], [".lock"], [".DS_Store"], [".manifest.x.tmp"], ["logo.svg.tmp-" + "0f" * 16],
])
def test_folder_without_manifest_holding_no_content_can_be_registered(env, leftovers):
    folder = env["user"] / "fresh"
    folder.mkdir(parents=True)
    for name in leftovers:
        if name == ".lock":
            (folder / name).mkdir()  # a lock left by a process that went away
            old = time.time() - 2 * lib.LOCK_STALE_AFTER
            os.utime(folder / name, (old, old))
        else:
            (folder / name).write_bytes(b"x")
    assert lib._holds_content(folder) is False
    assert "fresh" not in lib.overview()["rules"]["reservedSources"]
    [result] = lib.register("fresh", [_item(env, "mark")])
    assert result["status"] == "available"


def test_dot_names_in_the_builtin_directory_are_not_reserved(env):
    (env["builtin"] / ".install.lock").mkdir()
    reserved = lib.overview()["rules"]["reservedSources"]
    assert ".install.lock" not in reserved and "aws" in reserved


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
    view = lib.update("brand", "logo", new_key="logo-main", tags=["a"], description="d")
    assert view["key"] == view["label"] == "logo-main" and view["file"] == "logo-main.svg"
    assert view["tags"] == ["a"] and view["description"] == "d"
    [(key, entry)] = _read(env, "brand")["assets"].items()
    assert key == "logo-main" and entry["attrs"]["sdpm"]["uploadId"] == item["uploadId"]
    assert (env["user"] / "brand" / "logo-main.svg").is_file()
    assert not (env["user"] / "brand" / "logo.svg").exists()


def test_update_rename_onto_existing_name_or_file_is_name_taken(env):
    lib.register("brand", [_item(env, "a"), _item(env, "b")])
    with pytest.raises(AssetRejected) as error:
        lib.update("brand", "a", new_key="b")
    assert error.value.code == "name_taken"
    (env["user"] / "brand" / "c.svg").write_bytes(b"hand placed")
    with pytest.raises(AssetRejected) as error:
        lib.update("brand", "a", new_key="c")
    assert error.value.code == "name_taken"
    assert (env["user"] / "brand" / "c.svg").read_bytes() == b"hand placed"


def test_update_rolls_the_file_back_when_the_manifest_fails(env, monkeypatch):
    lib.register("brand", [_item(env, "a")])
    monkeypatch.setattr(lib, "_write_manifest", lambda d, m: (_ for _ in ()).throw(OSError("full")))
    with pytest.raises(AssetRejected) as error:
        lib.update("brand", "a", new_key="z")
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
    assert listing["total"] == 2 and [a["key"] for a in listing["assets"]] == ["a", "b"]
    assert lib.list_assets("brand", "user", offset=1, limit=1)["assets"][0]["key"] == "b"
    lib.register("brand", [_item(env, "c", aliases=["Alpha"]), _item(env, "d", aliases=["a"])])
    # By label, then key: "Alpha" < "a" (d's label) == "a" (a's key) < "b".
    assert [a["key"] for a in lib.list_assets("brand", "user")["assets"]] == ["c", "a", "d", "b"]
    builtin = lib.list_assets("aws", "builtin")["assets"][0]
    assert builtin["sourceKind"] == "builtin" and builtin["editable"] is False
    assert builtin["url"] == "/api/assets/file/builtin/aws/s3.svg"
    for source, kind in (("missing", "user"), ("aws", "user"), ("brand", "builtin")):
        with pytest.raises(AssetRejected) as error:
            lib.list_assets(source, kind)
        assert error.value.code == "not_found"


def test_list_assets_of_the_organisation_inside_a_build_scope(env, monkeypatch):
    org = env["tmp"] / "org-assets"
    _manifest(org / "acme", [{"name": "Logo", "file": "logo.svg"}, {"name": "Mark", "file": "mark.svg"}],
              source="acme")
    _manifest(org / "aws", [{"name": "Lambda", "file": "lambda.svg"}], source="aws")
    for f in ("acme/logo.svg", "acme/mark.svg", "aws/lambda.svg"):
        (org / f).write_bytes(SVG)
    monkeypatch.setattr(assets, "get_disabled_asset_sources", lambda: ["acme"])
    with assets.assets_dir_scope(env["builtin"], user_dir=env["user"], org_dir=org):
        listing = lib.list_assets("acme", "org")
        assert listing["total"] == 2
        assert [a["url"] for a in listing["assets"]] == [
            "/api/assets/file/org/acme/logo.svg", "/api/assets/file/org/acme/mark.svg"]
        assert {a["sourceKind"] for a in listing["assets"]} == {"org"}
        assert [a["key"] for a in lib.list_assets("aws", "builtin")["assets"]] == ["s3"]
        assert [a["key"] for a in lib.list_assets("aws", "org")["assets"]] == ["lambda"]


@pytest.fixture
def org(env, monkeypatch):
    """The organisation's sources outside a scope: acme (logo, mark), aws (lambda), secret.

    The policy hides the source secret and the asset acme/mark.
    """
    from sdpm.knowledge import layers
    from sdpm.knowledge.assets.manifest import parse_manifest

    root = env["tmp"] / "org" / "assets"
    _manifest(root / "acme", [{"name": "Logo", "file": "logo.svg"}, {"name": "Mark", "file": "mark.svg"}],
              source="acme")
    _manifest(root / "aws", [{"name": "Lambda", "file": "lambda.svg"}], source="aws")
    _manifest(root / "secret", [{"name": "Plan", "file": "plan.svg"}], source="secret")
    for f in ("acme/logo.svg", "acme/mark.svg", "aws/lambda.svg", "secret/plan.svg"):
        (root / f).write_bytes(SVG)
    sources = [
        (d.name, d, parse_manifest(json.loads((d / "manifest.json").read_text()), default_source=d.name))
        for d in sorted(root.iterdir())
    ]
    hidden = {**layers.EMPTY_POLICY.hidden, "assetSources": frozenset({"secret"}), "assets": frozenset({"acme/mark"})}
    monkeypatch.setattr(assets, "_local_org_sources", lambda: (("test",), sources))
    monkeypatch.setattr(assets, "org_policy", lambda: layers.Policy(hidden=hidden))
    return root


def test_list_assets_of_the_organisation_outside_a_scope(env, org, monkeypatch):
    monkeypatch.setattr(assets, "get_disabled_asset_sources", lambda: ["acme"])
    listing = lib.list_assets("acme", "org")  # disabled: it still opens
    assert [a["key"] for a in listing["assets"]] == ["logo"]  # the hidden asset is absent
    assert listing["assets"][0]["url"] == "/api/assets/file/org/acme/logo.svg"
    assert [a["key"] for a in lib.list_assets("aws", "builtin")["assets"]] == ["s3"]  # shadowed by org
    assert [a["key"] for a in lib.list_assets("aws", "org")["assets"]] == ["lambda"]
    with pytest.raises(AssetRejected) as error:
        lib.list_assets("secret", "org")
    assert error.value.code == "not_found"


def test_overview_with_the_organisation(env, org):
    result = lib.overview()
    rows = {(r["source"], r["kind"]): r for r in result["sources"]}
    assert ("secret", "org") not in rows
    assert rows[("aws", "builtin")]["shadowedBy"] == "org"
    assert "shadowedBy" not in rows[("aws", "org")] and "shadowedBy" not in rows[("acme", "org")]
    assert {"acme", "aws", "secret"} <= set(result["rules"]["reservedSources"])


@pytest.mark.parametrize("source", ["acme", "secret"])
def test_register_into_an_organisation_source_name_is_source_reserved(env, org, source):
    with pytest.raises(AssetRejected) as error:
        lib.register(source, [_item(env, "logo")])
    assert error.value.code == "source_reserved"
    assert not (env["user"] / source).exists()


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
