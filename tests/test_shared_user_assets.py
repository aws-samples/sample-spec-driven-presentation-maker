# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""shared/user_assets.py: the user's assets in S3 + DynamoDB and the built-in catalog.

The REST routes over it are covered in tests/test_api_assets.py, the remote MCP paths
in tests/test_remote_assets.py.
"""

import io
import json
import logging
import threading
from decimal import Decimal

import pytest
from botocore.exceptions import ClientError
from PIL import Image

from sdpm.knowledge.assets.validation import inspect_asset
from shared import schema, user_assets, user_library
from user_library_fakes import FakeS3, FakeTable

PPTX = "pptx-bucket"
RESOURCE = "resource-bucket"
_SVG = b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 320 100"><rect width="320" height="100"/></svg>'
NOW = "2026-12-17T00:00:00Z"


def _png() -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (4, 2)).save(out, format="PNG")
    return out.getvalue()


@pytest.fixture(autouse=True)
def _fresh_catalog_cache(monkeypatch):
    monkeypatch.setattr(user_assets, "_catalog_cache", {})
    monkeypatch.setattr(user_assets, "_sleep", lambda s: None)


def _item(key="logo", upload_id="a" * 32, **extra):
    return {"key": key, "uploadId": upload_id, "tags": ["brand"], "description": "Our logo", **extra}


def _register(s3, table, sub="u1", source="my-co", item=None, data=_SVG, filename="source.svg"):
    return user_assets.register(s3, PPTX, table, sub, source, item or _item(), inspect_asset(data, filename), now=NOW)


def _bodies(s3, sub="u1"):
    return sorted(k for k in s3.buckets.get(PPTX, {}) if k.startswith(f"user-assets/{sub}/"))


def _hidden(table, sub="u1"):
    return table.items.get((f"USER#{sub}", "HIDDEN_BUILTINS"), {}).get("disabledAssetSources", [])


def _schema():
    from sdpm.knowledge.assets.manifest import SCHEMA_PATH

    return json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))


def _schema_errors(instance, definition=None) -> list:
    from jsonschema import Draft202012Validator

    schema_doc = _schema()
    if definition is not None:
        schema_doc = {"$schema": schema_doc["$schema"], "$defs": schema_doc["$defs"],
                      "$ref": f"#/$defs/{definition}"}
    return list(Draft202012Validator(schema_doc).iter_errors(instance))


def _phase1_record(sub="u1", source="my-co", name="old"):
    """An asset record as the Phase 1 API wrote it: ``name`` is the key, no ``key``."""
    return {
        **schema.user_asset_key(sub, source, name), "source": source, "name": name, "file": f"{name}.svg",
        "s3Key": f"user-assets/{sub}/{source}/{'e' * 32}.svg", "format": "svg", "bytes": Decimal("99"),
        "aspectRatio": Decimal("3.2"), "width": Decimal("320"), "height": Decimal("100"),
        "tags": ["brand"], "description": "Old one",
        "sanitized": {"changed": True, "visual": False, "removed": ["script"]},
        "uploadId": "e" * 32, "createdAt": "t1", "updatedAt": "t2",
    }


def _record(sub="u1", source="my-co", key="old", **extra):
    """An asset record with a ``key`` (as this version and #888 write it)."""
    record = {k: v for k, v in _phase1_record(sub, source, key).items() if k != "name"}
    return {**record, "key": key, **extra}


# --- keys --------------------------------------------------------------------


def test_keys():
    assert schema.user_asset_sk("my-co", "logo") == "ASSET#my-co#logo"
    assert schema.user_asset_key("u1", "my-co", "logo") == {"PK": "USER#u1", "SK": "ASSET#my-co#logo"}
    assert user_assets.user_asset_key("u1", "my-co", "f" * 32, ".svg") == f"user-assets/u1/my-co/{'f' * 32}.svg"
    assert user_assets.asset_upload_key("u1", "a" * 32, ".png") == f"uploads/u1/{'a' * 32}/source.png"
    assert user_library.load_catalog_icons.__module__ == "shared.user_library"
    assert not hasattr(user_library, "ASSETS_PREFIX")


# --- register ----------------------------------------------------------------


def test_register_writes_body_and_record():
    s3, table = FakeS3(), FakeTable()
    record, created = _register(s3, table)
    assert created
    assert _bodies(s3) == [record["s3Key"]]
    assert s3.buckets[PPTX][record["s3Key"]].startswith(b"<?xml")
    stored = table.items[("USER#u1", "ASSET#my-co#logo")]
    assert stored["key"] == "logo" and "name" not in stored and "aliases" not in stored
    assert "kind" not in stored and "background" not in stored
    assert stored["file"] == "logo.svg" and stored["format"] == "svg" and stored["uploadId"] == "a" * 32
    assert stored["aspectRatio"] == Decimal("3.2") and stored["width"] == Decimal("320.0")
    assert stored["tags"] == ["brand"] and stored["createdAt"] == stored["updatedAt"] == NOW


def test_register_writes_kind_and_background():
    s3, table = FakeS3(), FakeTable()
    record, _ = _register(s3, table, item=_item(kind="logo", background="dark"))
    assert (record["kind"], record["background"]) == ("logo", "dark")
    view = user_assets.asset_view(record, url="u")
    assert (view["key"], view["kind"], view["background"]) == ("logo", "logo", "dark")


def test_register_writes_aliases_and_no_name():
    s3, table = FakeS3(), FakeTable()
    record, _ = _register(s3, table, item=_item("asset-1", aliases=["ロゴ最終版", "mark"]))
    stored = table.items[("USER#u1", "ASSET#my-co#asset-1")]
    assert stored["aliases"] == ["ロゴ最終版", "mark"] and stored["key"] == "asset-1" and "name" not in stored
    view = user_assets.asset_view(record, url="u")
    assert (view["label"], view["aliases"]) == ("ロゴ最終版", ["ロゴ最終版", "mark"]) and "name" not in view
    none, _ = _register(s3, table, item=_item("logo", upload_id="b" * 32, aliases=[]))
    assert "aliases" not in none and "name" not in none


def test_a_both_background_reaches_the_materialized_manifest(tmp_path):
    s3, table = FakeS3(), FakeTable()
    record, _ = _register(s3, table, item=_item(background="both"))
    assert record["background"] == "both"
    user_assets.write_user_assets([record], lambda key: b"<svg/>", tmp_path)
    manifest = json.loads((tmp_path / "user-assets" / "my-co" / "manifest.json").read_text())
    assert manifest["assets"]["logo"]["background"] == "both" and _schema_errors(manifest) == []


def test_register_name_taken_by_another_upload_leaves_one_body():
    s3, table = FakeS3(), FakeTable()
    first, _ = _register(s3, table)
    with pytest.raises(user_assets.AssetNameTaken):
        _register(s3, table, item=_item(upload_id="b" * 32))
    assert _bodies(s3) == [first["s3Key"]]
    assert table.items[("USER#u1", "ASSET#my-co#logo")]["uploadId"] == "a" * 32


def test_register_same_upload_twice_returns_the_existing_record():
    """A second Lambda processing the same item: one record, one body, both answers the record."""
    s3, table = FakeS3(), FakeTable()
    first, created = _register(s3, table)
    again, created_again = _register(s3, table)
    assert created and not created_again
    assert again["s3Key"] == first["s3Key"]
    assert _bodies(s3) == [first["s3Key"]]


def test_register_in_parallel_keeps_one_record_and_one_body():
    s3, table = FakeS3(), FakeTable()
    put = table.put_item
    lock = threading.Lock()

    def atomic_put(**kwargs):  # DynamoDB evaluates the condition and writes atomically
        with lock:
            return put(**kwargs)

    table.put_item = atomic_put
    barrier = threading.Barrier(2)
    results = []

    def run():
        barrier.wait()
        results.append(_register(s3, table))

    threads = [threading.Thread(target=run) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(created for _, created in results) == [False, True]
    assert len(table.items) == 1 and len(_bodies(s3)) == 1
    assert {r["s3Key"] for r, _ in results} == set(_bodies(s3))


def test_register_throttled_put_item_leaves_no_body():
    s3, table = FakeS3(), FakeTable()

    def throttled(**kwargs):
        raise ClientError({"Error": {"Code": "ProvisionedThroughputExceededException"}}, "PutItem")

    table.put_item = throttled
    with pytest.raises(ClientError):
        _register(s3, table)
    assert _bodies(s3) == []


def test_register_failed_cleanup_is_logged_and_the_error_kept(caplog):
    s3, table = FakeS3(), FakeTable()
    table.put_item = lambda **kw: (_ for _ in ()).throw(RuntimeError("ddb down"))
    s3.delete_object = lambda **kw: (_ for _ in ()).throw(RuntimeError("s3 down"))
    with caplog.at_level(logging.WARNING, logger="shared.user_assets"), pytest.raises(RuntimeError, match="ddb down"):
        _register(s3, table)
    assert any("left behind" in r.getMessage() for r in caplog.records)


# --- reads -------------------------------------------------------------------


def test_list_records_isolates_users_and_sources_and_pages():
    s3, table = FakeS3(), FakeTable()
    _register(s3, table, sub="u1", source="my-co", item=_item("logo"))
    _register(s3, table, sub="u1", source="my-co", item=_item("mark", "b" * 32))
    _register(s3, table, sub="u1", source="my", item=_item("x", "c" * 32))
    _register(s3, table, sub="u2", source="my-co", item=_item("theirs", "d" * 32))
    table.page_size = 1
    key = user_assets.record_key
    assert [key(r) for r in user_assets.list_records(table, "u1")] == ["x", "logo", "mark"]
    assert [key(r) for r in user_assets.list_records(table, "u1", "my-co")] == ["logo", "mark"]
    assert [key(r) for r in user_assets.list_records(table, "u2")] == ["theirs"]
    assert user_assets.list_records(table, "u1", "Not#Valid") == []
    assert user_assets.count(table, "u1") == 3
    assert user_assets.count(table, "u1", "my-co") == 2
    assert all(q.get("ConsistentRead") is True for q in table.queries)


def test_list_records_skips_records_without_a_valid_key_with_one_warning(caplog):
    s3, table = FakeS3(), FakeTable([
        _phase1_record(name="old"), _record(key="a:b"), _record(key=""), _record(key=3), _record(key="fine")])
    _register(s3, table)
    with caplog.at_level(logging.WARNING, logger="shared.user_assets"):
        records = user_assets.list_records(table, "u1")
    assert sorted(user_assets.record_key(r) for r in records) == ["fine", "logo"]
    assert [r.getMessage() for r in caplog.records] == ["skipped 4 user asset records without a valid key"]
    caplog.clear()
    with caplog.at_level(logging.WARNING, logger="shared.user_assets"):
        user_assets.list_records(table, "u1", "my-co")
    assert len(caplog.records) == 1
    # count is the number of records (the per-user cap and "is the source empty").
    assert user_assets.count(table, "u1") == 6 and user_assets.count(table, "u1", "my-co") == 6


def test_record_key_is_the_key_only_when_it_is_a_reference_key():
    assert user_assets.record_key(_record(key="logo")) == "logo"
    assert user_assets.record_key(_record(key="sub/logo mark")) == "sub/logo mark"
    for bad in (_phase1_record(), _record(key=""), _record(key="a:b"), _record(key=None), _record(key=["x"])):
        assert user_assets.record_key(bad) is None


def test_get_records_batches_retries_and_gives_up():
    s3, table = FakeS3(), FakeTable()
    _register(s3, table)
    keys = [("my-co", "logo")] + [("my-co", f"n{i}") for i in range(149)]
    found = user_assets.get_records(table, "u1", keys)
    assert list(found) == [("my-co", "logo")]
    assert [len(r[table.name]["Keys"]) for r in table.batch_requests] == [100, 50]
    assert all(r[table.name]["ConsistentRead"] is True for r in table.batch_requests)

    table.batch_requests.clear()
    table.unprocessed_rounds = 3
    assert list(user_assets.get_records(table, "u1", [("my-co", "logo")])) == [("my-co", "logo")]
    assert len(table.batch_requests) == 4

    table.unprocessed_rounds = 4
    with pytest.raises(user_assets.AssetStorageError):
        user_assets.get_records(table, "u1", [("my-co", "logo")])


def test_user_entries_and_view_turn_decimals_into_numbers():
    s3, table = FakeS3(), FakeTable()
    _register(s3, table)
    _register(s3, table, item=_item("icon", "b" * 32), data=_png(), filename="source.png")
    records = user_assets.list_records(table, "u1")
    assert isinstance(records[0]["aspectRatio"], Decimal)
    entries = {e["_key"]: e for e in user_assets.user_entries(records)}
    logo, icon = entries["logo"], entries["icon"]
    assert (logo["label"], logo["aliases"]) == ("logo", [])
    assert logo["aspectRatio"] == 3.2 and type(logo["aspectRatio"]) is float
    stored = logo["attrs"]["sdpm"]
    assert stored["width"] == 320 and type(stored["width"]) is int and type(stored["bytes"]) is int
    assert icon["aspectRatio"] == 2 and type(icon["aspectRatio"]) is int
    assert logo["_kind"] == "user" and logo["_source"] == "my-co" and logo["_recolor_protected"] is True
    assert logo["s3Key"].startswith("user-assets/u1/my-co/") and logo["uploadId"] == "a" * 32

    view = user_assets.asset_view(records[1], url="https://x")
    assert view["ref"] == "assets:my-co/logo" and view["editable"] is True and view["url"] == "https://x"
    assert (view["key"], view["label"], view["sourceKind"]) == ("logo", "logo", "user")
    assert "s3Key" not in view and "uploadId" not in view
    numbers = [view[k] for k in ("width", "height", "aspectRatio", "bytes")]
    assert all(type(n) in (int, float) for n in numbers)
    json.dumps(view)


def test_record_reads_as_a_v2_item():
    record = {**_record(), "name": "Old Name"}  # a #888 record's name is not read
    key, item = user_assets.record_item(record)
    assert key == "old" and user_assets.record_key(record) == "old"
    assert item == {
        "file": "old.svg", "tags": ["brand"], "description": "Old one", "aspectRatio": 3.2,
        "attrs": {"sdpm": {
            "format": "svg", "width": 320, "height": 100, "bytes": 99,
            "sanitized": {"changed": True, "visual": False, "removed": ["script"]},
            "uploadId": "e" * 32, "createdAt": "t1", "updatedAt": "t2",
        }},
    }
    assert _schema_errors(item, "asset") == []
    json.dumps(item)
    # Aliases are copied (strings only).
    _, named = user_assets.record_item({**record, "aliases": ["Old", 3, "Older"]})
    assert named["aliases"] == ["Old", "Older"] and list(named)[:2] == ["file", "aliases"]
    assert "aliases" not in user_assets.record_item({**record, "aliases": [3]})[1]
    assert _schema_errors(named, "asset") == []


def test_user_entry_is_build_entries_plus_storage_keys():
    from sdpm.knowledge.assets.manifest import ParsedManifest, build_entries

    record = _record(kind="logo", aliases=["Old"])
    key, item = user_assets.record_item(record)
    parsed = ParsedManifest(version=2, source="my-co", description=None, license=None, managed_by="sdpm",
                            kind=None, recolor=False, items={key: item}, problems=[])
    [expected] = build_entries(parsed, files_dir=None, source_kind="user", force_protected=True)
    entry = user_assets.user_entry(record)
    assert entry == {**expected, "s3Key": record["s3Key"], "uploadId": "e" * 32}
    assert entry["kind"] == "logo" and entry["_recolor_protected"] is True
    assert (entry["label"], entry["aliases"]) == ("Old", ["Old"])


def test_get_records_skips_records_without_a_valid_key():
    s3, table = FakeS3(), FakeTable([_phase1_record(), _record(key="kept")])
    _register(s3, table, item=_item("new"))
    found = user_assets.get_records(table, "u1", [("my-co", "old"), ("my-co", "new"), ("my-co", "kept")])
    assert sorted(found) == [("my-co", "kept"), ("my-co", "new")]


def test_disabled_sources_reads_strongly_consistent():
    table = FakeTable([{**schema.hidden_builtins_key("u1"), "disabledAssetSources": ["material"], "styles": ["x"]}])
    assert user_assets.disabled_sources(table, "u1") == ["material"]
    assert user_assets.disabled_sources(table, "u2") == []
    assert table.get_calls[0] == {"Key": schema.hidden_builtins_key("u1"), "ConsistentRead": True}


# --- built-in catalog ---------------------------------------------------------


def _catalog_s3():
    return FakeS3({RESOURCE: {
        "assets/aws/manifest.json": json.dumps({"description": "AWS icons", "recolorProtected": True, "icons": [
            {"name": "Lambda", "file": "lambda.svg", "type": "service", "tags": ["compute"]}]}).encode(),
        "assets/aws/lambda.svg": _SVG,
        "assets/listed/manifest.json": json.dumps([{"file": "one.png"}]).encode(),
        "assets/brand/manifest.json": json.dumps({"assets": [{"name": "Mark", "file": "mark.svg"}]}).encode(),
        "assets/broken/manifest.json": b"{not json",
        "assets/nomanifest/file.svg": _SVG,
    }})


def test_builtin_catalog_reads_every_manifest_shape(caplog):
    s3 = _catalog_s3()
    with caplog.at_level(logging.WARNING, logger="shared.user_assets"):
        entries, descriptions = user_assets.builtin_catalog(s3, RESOURCE)
    assert sorted((e["_source"], e["label"]) for e in entries) == [
        ("aws", "Lambda"), ("brand", "Mark"), ("listed", "one")]
    assert all(e["_kind"] == "builtin" and e["_dir"] is None for e in entries)
    assert {e["_source"]: e["_recolor_protected"] for e in entries} == {"aws": True, "brand": False, "listed": False}
    assert descriptions == {"aws": "AWS icons"}
    assert [r.getMessage() for r in caplog.records] == ["skipping asset manifest assets/broken/manifest.json: JSONDecodeError"]
    assert user_assets.reserved_sources(s3, RESOURCE) >= {"aws", "brand", "listed", "broken", "nomanifest", "material", "items"}


def test_builtin_catalog_source_is_the_prefix_and_v2_is_read(caplog):
    s3 = FakeS3({RESOURCE: {
        "assets/corp-icons/manifest.json": json.dumps({
            "format": "sdpm-assets/2", "source": "corp", "description": "Corp",
            "assets": {"a": {"file": "a.svg", "attrs": {"corp": {"type": "service"}}}, "bad:key": {"file": "b.svg"}},
        }).encode(),
        "assets/newer/manifest.json": json.dumps({"format": "sdpm-assets/3", "assets": {}}).encode(),
    }})
    with caplog.at_level(logging.WARNING, logger="shared.user_assets"):
        entries, descriptions = user_assets.builtin_catalog(s3, RESOURCE)
    assert [(e["_source"], e["_key"], e["_type"]) for e in entries] == [("corp-icons", "a", "service")]
    assert descriptions == {"corp-icons": "Corp"}
    messages = [r.getMessage() for r in caplog.records]
    assert messages[0].startswith("asset manifest assets/corp-icons/manifest.json: skipped 1 item")
    assert messages[1] == ('asset manifest assets/newer/manifest.json: '
                           'unsupported asset manifest format "sdpm-assets/3"; update sdpm')


def test_builtin_catalog_is_cached_per_bucket():
    s3 = _catalog_s3()
    first, _ = user_assets.builtin_catalog(s3, RESOURCE)
    s3.buckets[RESOURCE]["assets/new/manifest.json"] = json.dumps([{"file": "n.svg"}]).encode()
    again, _ = user_assets.builtin_catalog(s3, RESOURCE)
    assert again is first
    assert user_assets.builtin_catalog(s3, "other-bucket") == ([], {})


def test_builtin_catalog_listing_failure_raises():
    s3 = FakeS3()

    def broken(operation):
        raise RuntimeError("S3 down")

    s3.get_paginator = broken
    with pytest.raises(RuntimeError):
        user_assets.builtin_catalog(s3, RESOURCE)


# --- update, rename, delete, enable --------------------------------------------


def test_update_changes_metadata_only():
    s3, table = FakeS3(), FakeTable()
    _register(s3, table)
    record = user_assets.update(table, "u1", "my-co", "logo", tags=["new"], now="later")
    assert record["tags"] == ["new"] and record["description"] == "Our logo" and record["updatedAt"] == "later"
    with pytest.raises(user_assets.AssetNotFound):
        user_assets.update(table, "u1", "my-co", "gone", description="x")
    assert ("USER#u1", "ASSET#my-co#gone") not in table.items


def test_rename_keeps_body_and_upload_id():
    s3, table = FakeS3(), FakeTable()
    old, _ = _register(s3, table)
    _register(s3, table, item=_item("taken", "b" * 32))
    new = user_assets.rename(table, "u1", "my-co", "logo", "logo-dark", now="later")
    assert new["key"] == "logo-dark" and "name" not in new and new["file"] == "logo-dark.svg"
    assert new["uploadId"] == "a" * 32 and new["s3Key"] == old["s3Key"]
    assert ("USER#u1", "ASSET#my-co#logo") not in table.items
    with pytest.raises(user_assets.AssetNameTaken):
        user_assets.rename(table, "u1", "my-co", "logo-dark", "taken")
    with pytest.raises(user_assets.AssetNotFound):
        user_assets.rename(table, "u1", "my-co", "logo", "other")


def test_update_and_rename_of_a_record_without_a_key_are_not_found():
    table = FakeTable([_phase1_record()])
    before = dict(table.items)
    with pytest.raises(user_assets.AssetNotFound):
        user_assets.update(table, "u1", "my-co", "old", tags=["x"])
    with pytest.raises(user_assets.AssetNotFound):
        user_assets.rename(table, "u1", "my-co", "old", "renamed")
    assert table.items == before


def test_delete_removes_a_record_without_a_key():
    s3 = FakeS3({PPTX: {_phase1_record()["s3Key"]: _SVG}})
    table = FakeTable([_phase1_record()])
    assert user_assets.delete(s3, PPTX, table, "u1", "my-co", "old") is True
    assert table.items == {} and _bodies(s3) == []


def test_update_sets_and_removes_kind_and_background():
    table = FakeTable([_record()])
    before = dict(table.items[("USER#u1", "ASSET#my-co#old")])
    record = user_assets.update(table, "u1", "my-co", "old", kind="logo", background="dark", now="later")
    assert (record["kind"], record["background"], record["updatedAt"]) == ("logo", "dark", "later")
    assert {k: v for k, v in record.items() if k not in ("kind", "background", "updatedAt")} == \
        {k: v for k, v in before.items() if k != "updatedAt"}
    record = user_assets.update(table, "u1", "my-co", "old", background="", now="later")
    assert record["kind"] == "logo" and "background" not in record
    assert user_assets.asset_view(record, url="u")["kind"] == "logo"


def test_rename_keeps_the_aliases():
    table = FakeTable([_record(aliases=["Old", "old-logo"])])
    new = user_assets.rename(table, "u1", "my-co", "old", "renamed", now="later")
    assert new["key"] == "renamed" and new["aliases"] == ["Old", "old-logo"] and new["file"] == "renamed.svg"
    view = user_assets.asset_view(new, url="u")
    assert (view["key"], view["label"], view["aliases"]) == ("renamed", "Old", ["Old", "old-logo"])


def test_delete_last_asset_clears_the_disabled_entry():
    s3, table = FakeS3(), FakeTable()
    _register(s3, table)
    _register(s3, table, item=_item("mark", "b" * 32))
    assert user_assets.set_enabled(table, "u1", "my-co", False) == ["my-co"]
    assert user_assets.set_enabled(table, "u1", "material", False) == ["my-co", "material"]
    assert user_assets.delete(s3, PPTX, table, "u1", "my-co", "logo") is False
    assert _hidden(table) == ["my-co", "material"]
    assert user_assets.delete(s3, PPTX, table, "u1", "my-co", "mark") is True
    assert _hidden(table) == ["material"]
    assert _bodies(s3) == []
    with pytest.raises(user_assets.AssetNotFound):
        user_assets.delete(s3, PPTX, table, "u1", "my-co", "mark")


def test_delete_cleanup_conflict_is_logged_and_delete_succeeds(monkeypatch, caplog):
    s3, table = FakeS3(), FakeTable()
    _register(s3, table)
    calls = []

    def conflicted(*args, **kwargs):
        calls.append(args)
        raise user_library.HiddenConflict("u1")

    monkeypatch.setattr(user_library, "update_hidden_builtins", conflicted)
    with caplog.at_level(logging.WARNING, logger="shared.user_assets"):
        assert user_assets.delete(s3, PPTX, table, "u1", "my-co", "logo") is True
    assert len(calls) == 1
    assert any("not cleaned up" in r.getMessage() for r in caplog.records)
    assert table.items == {}


def test_delete_source_removes_every_asset_and_its_disabled_entry():
    s3, table = FakeS3(), FakeTable()
    _register(s3, table)
    _register(s3, table, item=_item("mark", "b" * 32))
    _register(s3, table, sub="u2", item=_item("theirs", "c" * 32))
    user_assets.set_enabled(table, "u1", "my-co", False)
    assert user_assets.delete_source(s3, PPTX, table, "u1", "my-co") == 2
    assert user_assets.list_records(table, "u1") == [] and _bodies(s3) == [] and _hidden(table) == []
    assert len(user_assets.list_records(table, "u2")) == 1 and len(_bodies(s3, "u2")) == 1
    with pytest.raises(user_assets.AssetNotFound):
        user_assets.delete_source(s3, PPTX, table, "u1", "my-co")


def test_set_enabled_round_trip():
    table = FakeTable()
    assert user_assets.set_enabled(table, "u1", "aws", True) == []
    assert user_assets.set_enabled(table, "u1", "aws", False) == ["aws"]
    assert user_assets.set_enabled(table, "u1", "aws", False) == ["aws"]
    assert user_assets.set_enabled(table, "u1", "aws", True) == []


# --- materialize --------------------------------------------------------------


def test_user_asset_refs_keep_source_and_name_refs_only():
    refs = {"my-co/logo", "my-co/logo.svg", "logo", "aws/Arch_AWS-Lambda_48", "material/hub", "Bad/x", "a/b/c"}
    assert sorted(user_assets.user_asset_refs(refs)) == [("material", "hub"), ("my-co", "logo")]


def test_materialize_writes_bodies_and_manifest(tmp_path):
    s3, table = FakeS3(), FakeTable()
    _register(s3, table)
    _register(s3, table, sub="u2", source="their-co", item=_item("logo", "b" * 32))
    user_assets.set_enabled(table, "u1", "my-co", False)  # disabled sources still resolve
    user_assets.materialize(s3, PPTX, table, "u1", {"my-co/logo", "logo", "their-co/logo"}, tmp_path)
    source_dir = tmp_path / "user-assets" / "my-co"
    assert sorted(p.name for p in source_dir.iterdir()) == ["logo.svg", "manifest.json"]
    assert not (tmp_path / "user-assets" / "their-co").exists()
    manifest = json.loads((source_dir / "manifest.json").read_text())
    assert manifest["format"] == "sdpm-assets/2" and manifest["source"] == "my-co"
    assert manifest["managedBy"] == "sdpm" and manifest["recolor"] is False
    assert _schema_errors(manifest) == []
    [(key, icon)] = manifest["assets"].items()
    assert key == "logo" and "name" not in icon and icon["file"] == "logo.svg" and icon["aspectRatio"] == 3.2
    assert "s3Key" not in json.dumps(manifest) and not any(k.startswith("_") for k in icon)


def test_write_user_assets_skips_a_source_the_format_cannot_store(tmp_path, caplog):
    good = _record()
    bad = _record(source="other", key="x", file="a\\b.svg")
    with caplog.at_level(logging.WARNING, logger="shared.user_assets"):
        user_assets.write_user_assets([good, bad], lambda key: b"<svg/>", tmp_path)
    assert (tmp_path / "user-assets" / "my-co" / "manifest.json").is_file()
    assert not (tmp_path / "user-assets" / "other").exists()
    assert any(r.getMessage().startswith("user asset source other not materialized: ") for r in caplog.records)


def test_materialize_failures_are_skipped(tmp_path, caplog):
    s3, table = FakeS3(), FakeTable()
    record, _ = _register(s3, table)
    s3.buckets[PPTX].pop(record["s3Key"])
    with caplog.at_level(logging.WARNING, logger="shared.user_assets"):
        user_assets.materialize(s3, PPTX, table, "u1", {"my-co/logo"}, tmp_path)
    assert not (tmp_path / "user-assets").exists()
    table.unprocessed_rounds = 10
    user_assets.materialize(s3, PPTX, table, "u1", {"my-co/logo"}, tmp_path)
    assert len([r for r in caplog.records if r.levelno == logging.WARNING]) == 2
