# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Route-level tests for the /assets endpoints of api/index.py.

Same harness as tests/test_api_styles_templates.py: the module is imported with a
stand-in for aws_lambda_powertools and the routes are called directly with the
in-memory S3 client and DynamoDB table of tests/user_library_fakes.py. Route matching
itself is checked against the real Powertools resolver, and response bodies are
encoded with the real Powertools JSON encoder, which writes Decimal as a string.
"""

import io
import json

import pytest
from aws_lambda_powertools.event_handler import APIGatewayHttpResolver as RealResolver
from aws_lambda_powertools.shared.json_encoder import Encoder
from PIL import Image

import test_api_html_routes
from org_pack_fakes import seed_org_pack
from shared import org_pack, schema, user_library
from test_api_html_routes import BUCKET, _Event, index  # noqa: F401 — index is a fixture
from test_orgpack_check import _clean_svg, _manifest
from user_library_fakes import FakeS3, FakeTable, _s3_error

RESOURCE = "sdpm-resource-test"
_SVG = b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 320 100"><rect width="320" height="100"/></svg>'
_SCRIPT_SVG = b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>'
_AWS_MANIFEST = {"description": "AWS icons", "icons": [
    {"name": "Lambda", "file": "lambda.svg", "type": "service", "tags": ["compute"]},
    {"name": "Bucket", "file": "bucket.svg", "type": "resource", "tags": ["storage"]},
]}


def _raster(fmt: str) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (40, 20)).save(out, format=fmt)
    return out.getvalue()


class _AssetEvent(_Event):
    def __init__(self, user_id: str, body=None, query=None):
        super().__init__(user_id, query)
        self.json_body = body


@pytest.fixture()
def routes(monkeypatch):
    """Every (method, path, function) the module registers, recorded at import time."""
    recorded = []

    def recorder(method):
        def route(self, path, *args, **kwargs):
            def register(fn):
                recorded.append((method, path, fn.__name__))
                return fn
            return register
        return route

    for method in ("get", "post", "put", "patch", "delete"):
        monkeypatch.setattr(test_api_html_routes._Resolver, method, recorder(method.upper()))
    return recorded


@pytest.fixture()
def api(routes, index, monkeypatch):  # noqa: F811
    s3 = FakeS3({BUCKET: {}, RESOURCE: {
        "assets/aws/manifest.json": json.dumps(_AWS_MANIFEST).encode(),
        "assets/aws/lambda.svg": _SVG,
        "assets/aws/bucket.svg": _SVG,
        "assets/My_Brand/manifest.json": json.dumps([{"name": "Mark", "file": "mark.png"}]).encode(),
        "assets/My_Brand/mark.png": _raster("PNG"),
    }})
    table = FakeTable()
    monkeypatch.setattr(index, "s3_client", s3)
    monkeypatch.setattr(index, "table", table)
    monkeypatch.setattr(index, "RESOURCE_BUCKET", RESOURCE)
    monkeypatch.setattr(index.user_assets, "_catalog_cache", {})
    monkeypatch.setattr(index.user_assets, "_sleep", lambda s: None)
    index.s3, index.ddb, index.routes = s3, table, routes
    return index


def _call(api, fn, *args, user="u1", body=None, query=None):
    api.app.current_event = _AssetEvent(user, body, query)
    return fn(*args)


def _wire(body):
    """The body as the browser receives it (Powertools' encoder)."""
    return json.loads(json.dumps(body, cls=Encoder))


def _presign(api, files, user="u1"):
    return _call(api, api.presign_asset_uploads, user=user, body={"files": files})


def _upload(api, data: bytes, ext: str, user="u1") -> dict:
    """Presign one file and PUT it where the browser would."""
    content_type = {".svg": "image/svg+xml", ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg"}
    [upload] = _presign(api, [{"ext": ext, "size": len(data), "contentType": content_type[ext.lower()]}], user)["uploads"]
    key = api.s3.presigned[-1][1]["Key"]
    api.s3.buckets[BUCKET][key] = data
    return upload


def _register(api, source, items, user="u1"):
    return _call(api, api.register_assets, user=user, body={"source": source, "items": items})


def _item(upload, name, **extra):
    return {"uploadId": upload["uploadId"], "ext": upload["ext"], "key": name, **extra}


def _save(api, name="logo", source="my-co", data=_SVG, ext=".svg", user="u1", **extra):
    upload = _upload(api, data, ext, user)
    [result] = _register(api, source, [_item(upload, name, **extra)], user)["results"]
    return result


def _staged(api, user="u1"):
    return sorted(k for k in api.s3.buckets[BUCKET] if k.startswith(f"uploads/{user}/"))


def _records(api, user="u1"):
    return sorted(sk for pk, sk in api.ddb.items if pk == f"USER#{user}" and sk.startswith("ASSET#"))


def _numbers_are_numbers(view):
    for key in ("width", "height", "aspectRatio", "bytes"):
        assert type(view[key]) in (int, float), (key, view[key])


# --- routing -------------------------------------------------------------------


def test_asset_routes_are_the_designed_set(api):
    assets = sorted(r for r in api.routes if r[1].startswith("/assets"))
    assert assets == sorted([
        ("GET", "/assets/sources", "list_asset_sources"),
        ("GET", "/assets", "list_assets"),
        ("GET", "/assets/names", "list_asset_names"),
        ("GET", "/assets/tags", "list_asset_tags"),
        ("GET", "/assets/search", "search_assets_api"),
        ("POST", "/assets/upload-url", "presign_asset_uploads"),
        ("POST", "/assets", "register_assets"),
        ("PATCH", "/assets/items/<source>/<key>", "patch_asset"),
        ("DELETE", "/assets/items/<source>/<key>", "delete_asset"),
        ("DELETE", "/assets/sources/<source>", "delete_asset_source"),
        ("POST", "/assets/sources/enable", "enable_asset_source"),
    ])


@pytest.mark.parametrize("method,path,expected", [
    ("DELETE", "/assets/sources/logo", "delete_asset_source"),
    ("DELETE", "/assets/items/sources/logo", "delete_asset"),
    ("PATCH", "/assets/items/sources/logo", "patch_asset"),
    ("POST", "/assets/sources/enable", "enable_asset_source"),
    ("GET", "/assets/sources", "list_asset_sources"),
])
def test_item_and_source_paths_reach_different_routes(api, method, path, expected):
    real = RealResolver()
    for m, p, name in api.routes:
        if p.startswith("/assets"):
            real.route(p, m)(lambda _fn=name, **params: {"fn": _fn})
    event = {"version": "2.0", "routeKey": "$default", "rawPath": path, "rawQueryString": "", "headers": {},
             "requestContext": {"http": {"method": method, "path": path}, "stage": "$default"},
             "isBase64Encoded": False}
    assert json.loads(real.resolve(event, None)["body"]) == {"fn": expected}


# --- POST /assets/upload-url -------------------------------------------------------


@pytest.mark.parametrize("body", [
    None, [], {"files": []}, {"files": "x"},
    {"files": [{"ext": ".png", "size": 1, "contentType": "image/png"}] * 51},
    {"files": [{"ext": ".png", "size": "10", "contentType": "image/png"}]},
    {"files": [{"ext": ".png", "size": True, "contentType": "image/png"}]},
    {"files": [{"ext": ".png", "size": 10}]},
    {"files": ["x"]},
])
def test_upload_url_malformed_batch_is_400(api, body):
    result, status = _call(api, api.presign_asset_uploads, body=body)
    assert (status, result["error"]) == (400, "invalid_request")
    assert api.s3.presigned == []


def test_upload_url_judges_each_file(api):
    files = [
        {"ext": ".PNG", "size": 10, "contentType": "image/png", "fileName": "日本語のとても長いファイル名" * 8 + ".png"},
        {"ext": ".gif", "size": 10, "contentType": "image/gif"},
        {"ext": ".svg", "size": 10, "contentType": "image/png"},
        {"ext": ".jpg", "size": 0, "contentType": "image/jpeg"},
        {"ext": ".jpeg", "size": 5 * 1024 * 1024 + 1, "contentType": "image/jpeg"},
        {"ext": ".svg", "size": 5 * 1024 * 1024, "contentType": "image/svg+xml"},
    ]
    uploads = _presign(api, files)["uploads"]
    assert uploads[1:5] == [{"error": "unsupported_type"}, {"error": "unsupported_type"},
                            {"error": "too_large"}, {"error": "too_large"}]
    png, svg = uploads[0], uploads[5]
    assert png["ext"] == ".png" and svg["ext"] == ".svg"
    assert len(png["uploadId"]) == 32 and png["uploadId"] != svg["uploadId"]
    assert png["requiredHeaders"] == {"Content-Type": "image/png", "If-None-Match": "*",
                                      "x-amz-tagging": "sdpm-class=asset-source"}
    [(op, params, expires), _] = api.s3.presigned
    assert op == "put_object" and expires == 900
    assert params == {"Bucket": BUCKET, "Key": f"uploads/u1/{png['uploadId']}/source.png", "ContentType": "image/png",
                      "ContentLength": 10, "IfNoneMatch": "*", "Tagging": "sdpm-class=asset-source"}


def test_upload_url_quota_counts_objects_and_bytes(api, monkeypatch):
    monkeypatch.setattr(api, "CLOUD_RAW_MAX_OBJECTS", 3)
    monkeypatch.setattr(api, "CLOUD_RAW_MAX_BYTES", 100)
    api.s3.buckets[BUCKET]["uploads/u1/x/a.pdf"] = b"x" * 50
    png = {"ext": ".png", "size": 10, "contentType": "image/png"}
    assert _presign(api, [png, png])["uploads"][1]["ext"] == ".png"          # 1 + 2 objects
    api.s3.presigned.clear()
    assert _presign(api, [png, png, png]) == ({"error": "quota_exceeded"}, 429)  # 1 + 3 objects
    assert _presign(api, [{**png, "size": 51}]) == ({"error": "quota_exceeded"}, 429)  # 50 + 51 bytes
    assert api.s3.presigned == []
    # Rejected files do not count.
    assert _presign(api, [png, {**png, "ext": ".gif"}, {**png, "ext": ".gif"}])["uploads"][0]["ext"] == ".png"


# --- POST /assets --------------------------------------------------------------------


def test_register_stores_inspected_asset_and_drops_staging(api):
    result = _save(api, tags=["Brand", "brand"], description="  Our logo  ")
    assert result["status"] == "available" and result["index"] == 0
    asset = _wire(result)["asset"]
    assert asset["ref"] == "assets:my-co/logo" and asset["sourceKind"] == "user" and asset["editable"] is True
    assert (asset["key"], asset["label"], asset["aliases"]) == ("logo", "logo", []) and "kind" not in asset
    assert "name" not in asset
    assert asset["tags"] == ["Brand"] and asset["description"] == "Our logo"
    assert asset["aspectRatio"] == 3.2 and asset["width"] == 320 and asset["format"] == "svg"
    _numbers_are_numbers(asset)
    assert _staged(api) == []
    [record] = [v for k, v in api.ddb.items.items() if k[1] == "ASSET#my-co#logo"]
    body_key = record["s3Key"]
    assert body_key.startswith("user-assets/u1/my-co/") and api.s3.buckets[BUCKET][body_key].startswith(b"<?xml")
    op, params, expires = api.s3.presigned[-1]
    assert op == "get_object" and expires == 900
    assert params == {"Bucket": BUCKET, "Key": body_key, "ResponseContentType": "image/svg+xml",
                      "ResponseContentDisposition": "attachment"}


def test_register_kind_and_background(api):
    result = _wire(_save(api, kind="logo", background="light"))
    assert (result["asset"]["kind"], result["asset"]["background"]) == ("logo", "light")
    record = api.ddb.items[("USER#u1", "ASSET#my-co#logo")]
    assert (record["key"], record["kind"], record["background"]) == ("logo", "logo", "light")
    assert "name" not in record
    plain = _wire(_save(api, "plain", kind="", background=""))["asset"]
    assert "kind" not in plain and "background" not in plain
    assert "kind" not in api.ddb.items[("USER#u1", "ASSET#my-co#plain")]


def test_register_aliases(api):
    view = _wire(_save(api, "asset-1", aliases=[" ロゴ最終版 ", "mark", "MARK"]))["asset"]
    assert (view["key"], view["label"], view["aliases"]) == ("asset-1", "ロゴ最終版", ["ロゴ最終版", "mark"])
    record = api.ddb.items[("USER#u1", "ASSET#my-co#asset-1")]
    assert record["aliases"] == ["ロゴ最終版", "mark"] and "name" not in record
    found = _call(api, api.search_assets_api, query={"q": "ロゴ最終版"})
    assert [m["ref"] for m in found["results"][0]["matches"]] == ["assets:my-co/asset-1"]
    _save(api, "logo", aliases=["logo"])
    assert "aliases" not in api.ddb.items[("USER#u1", "ASSET#my-co#logo")]
    for bad_aliases in (7, "x", [7], ["x" * 201], [f"a{i}" for i in range(51)]):
        bad = _save(api, "bad", aliases=bad_aliases)
        assert (bad["status"], bad["code"]) == ("rejected", "invalid_request")
    assert ("USER#u1", "ASSET#my-co#bad") not in api.ddb.items


def test_register_item_without_a_key_is_name_invalid(api):
    upload = _upload(api, _SVG, ".svg")
    item = {"uploadId": upload["uploadId"], "ext": upload["ext"], "name": "logo", "displayName": "Logo"}
    [result] = _register(api, "my-co", [item])["results"]
    assert (result["status"], result["code"]) == ("rejected", "name_invalid")
    assert _records(api) == []


@pytest.mark.parametrize("bad", [{"kind": "logos"}, {"background": "grey"}, {"kind": 1}])
def test_register_bad_kind_or_background_is_400_for_the_batch(api, bad):
    upload = _upload(api, _SVG, ".svg")
    other = _upload(api, _SVG, ".svg")
    body, status = _register(api, "my-co", [_item(other, "ok"), _item(upload, "logo", **bad)])
    assert (status, body["error"]) == (400, "invalid_request")
    assert _records(api) == []


def test_register_rejects_script_svg_and_spoofed_extension(api):
    svg = _upload(api, _SCRIPT_SVG, ".svg")
    jpeg_as_png = _upload(api, _raster("JPEG"), ".png")
    results = _register(api, "my-co", [_item(svg, "bad"), _item(jpeg_as_png, "photo")])["results"]
    assert [(r["status"], r.get("code")) for r in results] == [
        ("rejected", "svg_active_content"), ("rejected", "extension_mismatch")]
    assert _records(api) == [] and _staged(api) == []
    assert not any(k.startswith("user-assets/") for k in api.s3.buckets[BUCKET])


def test_register_resend_answers_available_without_duplicates(api):
    upload = _upload(api, _SVG, ".svg")
    first = _register(api, "my-co", [_item(upload, "logo")])
    second = _register(api, "my-co", [_item(upload, "logo")])  # staging object already gone
    assert first["results"][0]["status"] == second["results"][0]["status"] == "available"
    assert _records(api) == ["ASSET#my-co#logo"]
    assert len([k for k in api.s3.buckets[BUCKET] if k.startswith("user-assets/")]) == 1


def test_register_record_written_after_the_lookup_is_available(api, monkeypatch):
    """Step 4.1: the staging object is gone because an earlier request finished meanwhile."""
    upload = _upload(api, _SVG, ".svg")
    _register(api, "my-co", [_item(upload, "logo")])
    monkeypatch.setattr(api.user_assets, "get_records", lambda *a, **k: {})
    [result] = _register(api, "my-co", [_item(upload, "logo")])["results"]
    assert result["status"] == "available" and _records(api) == ["ASSET#my-co#logo"]


def test_register_missing_upload(api):
    [result] = _register(api, "my-co", [{"uploadId": "c" * 32, "ext": ".png", "key": "x"}])["results"]
    assert (result["status"], result["code"]) == ("rejected", "upload_missing")


def test_register_name_taken_by_another_upload(api):
    _save(api)
    result = _save(api)
    assert (result["status"], result["code"]) == ("rejected", "name_taken")
    assert _staged(api) == []


@pytest.mark.parametrize("bad", [
    {"uploadId": "C" * 32}, {"uploadId": "c" * 31}, {"uploadId": 1}, {"ext": ".gif"}, {"ext": None},
])
def test_register_malformed_item_is_400_for_the_batch(api, bad):
    upload = _upload(api, _SVG, ".svg")
    body, status = _register(api, "my-co", [_item(upload, "ok"), {**_item(upload, "x"), "uploadId": "d" * 32, **bad}])
    assert (status, body["error"]) == (400, "invalid_request")
    assert _records(api) == [] and len(_staged(api)) == 1


def test_register_repeated_upload_id_is_400_and_touches_no_staging(api):
    first, second = _upload(api, _SVG, ".svg"), _upload(api, _SVG, ".svg")
    body, status = _register(api, "my-co", [
        _item(first, "a"), _item(second, "b"), {**_item(first, "c")}])
    assert (status, body["error"]) == (400, "invalid_request")
    assert len(_staged(api)) == 2 and _records(api) == []


@pytest.mark.parametrize("items", [[], [{}] * 21, "x"])
def test_register_item_count(api, items):
    assert _register(api, "my-co", items)[1] == 400


@pytest.mark.parametrize("source,code", [
    ("My-Co", "source_invalid"), ("", "source_invalid"), (None, "source_invalid"),
    ("aws", "source_reserved"), ("items", "source_reserved"), ("my_brand", "source_invalid"),
])
def test_register_source_rules(api, source, code):
    upload = _upload(api, _SVG, ".svg")
    body, status = _register(api, source, [_item(upload, "logo")])
    assert (status, body["error"]) == (400, code)


def test_register_reserves_every_builtin_source(api):
    api.s3.buckets[RESOURCE]["assets/acme/manifest.json"] = b"[]"
    upload = _upload(api, _SVG, ".svg")
    assert _register(api, "acme", [_item(upload, "logo")])[0]["error"] == "source_reserved"


def test_register_per_item_metadata_and_repeated_name(api):
    uploads = [_upload(api, _SVG, ".svg") for _ in range(4)]
    results = _register(api, "my-co", [
        _item(uploads[0], "logo"), _item(uploads[1], "logo"), _item(uploads[2], "Bad Name"),
        _item(uploads[3], "tagged", tags=["x" * 41]),
    ])["results"]
    assert [(r["index"], r["status"], r.get("code")) for r in results] == [
        (0, "available", None), (1, "rejected", "name_taken"), (2, "rejected", "name_invalid"),
        (3, "rejected", "tags_invalid")]
    assert _staged(api) == []


def test_register_cap_counts_new_items_only(api, monkeypatch):
    monkeypatch.setattr(api, "ASSET_MAX_PER_USER", 2)
    _save(api, "one")
    kept = _upload(api, _SVG, ".svg")
    over = _upload(api, _SVG, ".svg")
    results = _register(api, "my-co", [_item(kept, "two"), _item(over, "three")])["results"]
    assert [(r["status"], r.get("code")) for r in results] == [("available", None), ("rejected", "quota_exceeded")]
    assert _staged(api) == []
    # A resend at the cap is not a new item.
    assert _register(api, "my-co", [_item(kept, "two")])["results"][0]["status"] == "available"


def test_register_lookup_failure_is_storage_error_for_every_item(api, monkeypatch):
    def broken(*a, **k):
        raise api.user_assets.AssetStorageError("unprocessed")

    monkeypatch.setattr(api.user_assets, "get_records", broken)
    upload = _upload(api, _SVG, ".svg")
    [result] = _register(api, "my-co", [_item(upload, "logo")])["results"]
    assert (result["status"], result["code"]) == ("rejected", "storage_error")
    assert _records(api) == []


def test_register_unexpected_item_failure_keeps_the_others(api, monkeypatch):
    real = api.user_assets.register

    def flaky(s3, bucket, table, sub, source, item, inspected, *, now):
        if item["key"] == "bad":
            raise RuntimeError("boom")
        return real(s3, bucket, table, sub, source, item, inspected, now=now)

    monkeypatch.setattr(api.user_assets, "register", flaky)
    a, b = _upload(api, _SVG, ".svg"), _upload(api, _raster("PNG"), ".png")
    results = _register(api, "my-co", [_item(a, "bad"), _item(b, "good")])["results"]
    assert [(r["status"], r.get("code")) for r in results] == [("rejected", "storage_error"), ("available", None)]
    assert _wire(results[1])["asset"]["format"] == "png"
    _numbers_are_numbers(_wire(results[1])["asset"])


# --- reads -----------------------------------------------------------------------------


def test_sources_overview_and_rules(api):
    _save(api)
    _call(api, api.enable_asset_source, body={"source": "aws", "enabled": False})
    body = _call(api, api.list_asset_sources)
    assert [(r["source"], r["kind"], r["count"], r["enabled"], r["editable"]) for r in body["sources"]] == [
        ("My_Brand", "builtin", 1, True, False), ("aws", "builtin", 2, False, False),
        ("my-co", "user", 1, True, True)]
    assert body["sources"][1]["description"] == "AWS icons"
    assert {"aws", "My_Brand", "items", "material"} <= set(body["rules"]["reservedSources"])
    assert body["rules"]["kinds"] == ["icon", "logo", "photo", "illustration", "diagram"]
    assert body["rules"]["backgrounds"] == ["dark", "light", "both"]
    assert _call(api, api.list_asset_sources, user="u2")["sources"][-1]["source"] == "aws"


def test_sources_conflict_with_a_later_builtin(api):
    _save(api, source="acme")
    api.s3.buckets[RESOURCE]["assets/acme/manifest.json"] = json.dumps([{"file": "x.svg"}]).encode()
    api.user_assets._catalog_cache.clear()
    rows = [r for r in _call(api, api.list_asset_sources)["sources"] if r["source"] == "acme"]
    assert [(r["kind"], r["conflict"]) for r in rows] == [("builtin", False), ("user", True)]


def test_sources_storage_failure_is_500(api, monkeypatch):
    monkeypatch.setattr(api.user_assets, "list_records", lambda *a, **k: (_ for _ in ()).throw(RuntimeError()))
    assert _call(api, api.list_asset_sources) == ({"error": "storage_error"}, 500)


def test_list_user_and_builtin_assets(api):
    _save(api, "b-logo")
    _save(api, "a-logo", data=_raster("PNG"), ext=".png")
    body = _wire(_call(api, api.list_assets, query={"source": "my-co"}))
    assert body["total"] == 2 and [a["key"] for a in body["assets"]] == ["a-logo", "b-logo"]
    for asset in body["assets"]:
        _numbers_are_numbers(asset)
    page = _call(api, api.list_assets, query={"source": "my-co", "offset": "1", "limit": "1"})
    assert [a["key"] for a in page["assets"]] == ["b-logo"] and page["total"] == 2

    brand = _call(api, api.list_assets, query={"source": "My_Brand", "kind": "builtin"})
    [mark] = brand["assets"]
    assert (mark["sourceKind"], mark["editable"], mark["ref"], mark["format"]) == (
        "builtin", False, "assets:My_Brand/mark", "png")
    assert (mark["key"], mark["label"], mark["aliases"]) == ("mark", "Mark", ["Mark"])
    assert api.s3.presigned[-1][1] == {"Bucket": RESOURCE, "Key": "assets/My_Brand/mark.png",
                                       "ResponseContentType": "image/png", "ResponseContentDisposition": "attachment"}


def test_records_without_a_key_are_left_out_everywhere(api):
    _save(api, "b-new", aliases=["Bee"])
    _save(api, "d-new")
    for name in ("a-old", "c-old"):
        api.ddb.items[("USER#u1", f"ASSET#my-co#{name}")] = {
            **schema.user_asset_key("u1", "my-co", name), "source": "my-co", "name": name, "file": f"{name}.svg",
            "s3Key": f"user-assets/u1/my-co/{name}.svg", "format": "svg", "aspectRatio": 1, "tags": [],
            "description": "", "uploadId": "f" * 32, "createdAt": "t", "updatedAt": "t",
        }
    body = _wire(_call(api, api.list_assets, query={"source": "my-co"}))
    assert body["total"] == 2
    assert [(a["key"], a["label"], a["aliases"]) for a in body["assets"]] == [
        ("b-new", "Bee", ["Bee"]), ("d-new", "d-new", [])]
    assert _call(api, api.list_asset_names, query={"source": "my-co"}) == {"names": ["b-new", "d-new"]}
    rows = [r for r in _call(api, api.list_asset_sources)["sources"] if r["source"] == "my-co"]
    assert [r["count"] for r in rows] == [2]
    found = _call(api, api.search_assets_api, query={"q": "old"})
    assert [m["ref"] for m in found["results"][0]["matches"] if m["ref"].startswith("assets:my-co/")] == []
    # A record without a key is not found by PATCH.
    body, status = _call(api, api.patch_asset, "my-co", "a-old", body={"kind": "logo"})
    assert status == 404
    assert "kind" not in api.ddb.items[("USER#u1", "ASSET#my-co#a-old")]


@pytest.mark.parametrize("query,status", [
    ({}, 400), ({"source": "x" * 201}, 400), ({"source": "my-co", "kind": "external"}, 400),
    ({"source": "my-co", "offset": "-1"}, 400), ({"source": "my-co", "limit": "0"}, 400),
    ({"source": "my-co", "limit": "201"}, 400), ({"source": "my-co", "limit": "x"}, 400),
    ({"source": "nope"}, 404), ({"source": "aws", "kind": "user"}, 404), ({"source": "my-co", "kind": "builtin"}, 404),
])
def test_list_assets_validation(api, query, status):
    _save(api)
    assert _call(api, api.list_assets, query=query)[1] == status


def test_names(api):
    _save(api, "logo")
    _save(api, "mark")
    assert _call(api, api.list_asset_names, query={"source": "my-co"}) == {"names": ["logo", "mark"]}
    assert _call(api, api.list_asset_names, query={"source": "new-one"}) == {"names": []}
    assert _call(api, api.list_asset_names, query={"source": "aws"}) == {"names": []}
    assert _call(api, api.list_asset_names, query={})[1] == 400


def test_tags(api):
    _save(api, "logo", tags=["brand", "logo"])
    _save(api, "mark", tags=["brand"])
    rows = _wire(_call(api, api.list_asset_tags, query={"source": "my-co"}))["tags"]
    assert [(r["tag"], r["count"]) for r in rows] == [("brand", 2), ("logo", 1)]
    assert all(r["lastUsed"] for r in rows)
    assert _call(api, api.list_asset_tags, query={"source": "new-one"}) == {"tags": []}
    assert _call(api, api.list_asset_tags, user="u2", query={"source": "my-co"}) == {"tags": []}
    assert _call(api, api.list_asset_tags, query={})[1] == 400


def test_other_users_assets_are_invisible(api):
    _save(api, "secret-logo", source="u1-co", description="u1 only")
    assert [r["source"] for r in _call(api, api.list_asset_sources, user="u2")["sources"]] == ["My_Brand", "aws"]
    assert _call(api, api.list_assets, user="u2", query={"source": "u1-co"})[1] == 404
    assert _call(api, api.list_asset_names, user="u2", query={"source": "u1-co"}) == {"names": []}
    found = _call(api, api.search_assets_api, user="u2", query={"q": "secret"})
    assert found["results"][0]["matches"] == []
    assert _call(api, api.delete_asset, "u1-co", "secret-logo", user="u2")[1] == 404
    assert _call(api, api.patch_asset, "u1-co", "secret-logo", user="u2", body={"tags": []})[1] == 404
    assert _call(api, api.delete_asset_source, "u1-co", user="u2")[1] == 404
    assert _records(api) == ["ASSET#u1-co#secret-logo"]


# --- search ------------------------------------------------------------------------------


def test_search_matches_search_response_plus_source_kind_and_url(api):
    from sdpm.knowledge.assets import search_response

    _save(api, "logo", description="Company logo", tags=["brand"])
    entries, descriptions = api.user_assets.builtin_catalog(api.s3, RESOURCE)
    entries = entries + api.user_assets.user_entries(api.user_assets.list_records(api.ddb, "u1"))
    found = {}
    for q in ("logo", "lambda"):
        body = _wire(_call(api, api.search_assets_api, query={"q": q, "limit": "5"}))
        expected = search_response(entries, descriptions, [q], limit=5)
        stripped = {**body, "results": [
            {**g, "matches": [{k: v for k, v in m.items() if k not in ("sourceKind", "url")} for m in g["matches"]]}
            for g in body["results"]]}
        assert stripped == expected
        [group] = body["results"]
        found[q] = group["matches"]
    [logo] = found["logo"]
    [lam] = found["lambda"]
    assert (logo["ref"], logo["sourceKind"]) == ("assets:my-co/logo", "user")
    assert (lam["ref"], lam["sourceKind"]) == ("assets:aws/lambda", "builtin")
    assert (logo["owner"], lam["owner"]) == ("user", "builtin")
    # The label when it differs from the key, and every asset's tags; no name or category.
    assert (lam["label"], lam["tags"], logo["tags"]) == ("Lambda", ["compute"], ["brand"])
    assert "label" not in logo and not {"name", "category"} & (set(logo) | set(lam))
    assert "source" not in logo and "source" not in lam
    assert logo["url"].startswith("https://s3.example/") and "user-assets/u1/my-co/" in logo["url"]


def test_search_empty_query_lists_sources(api):
    _save(api)
    body = _call(api, api.search_assets_api, query={"q": ""})
    assert "query" not in body and [s["source"] for s in body["sources"]] == ["My_Brand", "aws", "my-co"]


def test_search_leaves_disabled_sources_out(api):
    _save(api, "lambda-logo")
    assert _call(api, api.enable_asset_source, body={"source": "my-co", "enabled": False}) == {"disabled": ["my-co"]}
    refs = [m["ref"] for m in _call(api, api.search_assets_api, query={"q": "lambda"})["results"][0]["matches"]]
    assert refs == ["assets:aws/lambda"]
    assert _call(api, api.enable_asset_source, body={"source": "my-co", "enabled": True}) == {"disabled": []}


def test_search_without_the_disabled_list_is_503(api, monkeypatch):
    monkeypatch.setattr(api.user_assets, "disabled_sources", lambda *a: (_ for _ in ()).throw(RuntimeError()))
    assert _call(api, api.search_assets_api, query={"q": "lambda"}) == ({"error": "storage_error"}, 503)


def test_search_user_assets_failure_adds_warning(api, monkeypatch):
    _save(api, "lambda-logo")
    _call(api, api.enable_asset_source, body={"source": "My_Brand", "enabled": False})
    monkeypatch.setattr(api.user_assets, "list_records", lambda *a, **k: (_ for _ in ()).throw(RuntimeError()))
    body = _call(api, api.search_assets_api, query={"q": "lambda"})
    assert body["warning"]
    assert {m["ref"].split(":", 1)[1].split("/", 1)[0] for m in body["results"][0]["matches"]} == {"aws"}


@pytest.mark.parametrize("query", [{"q": "x" * 201}, {"q": "x", "limit": "51"}, {"q": "x", "limit": "0"}])
def test_search_validation(api, query):
    assert _call(api, api.search_assets_api, query=query)[1] == 400


# --- PATCH / DELETE / enable ----------------------------------------------------------------


def test_patch_renames_and_updates(api):
    _save(api, tags=["a"])
    body = _wire(_call(api, api.patch_asset, "my-co", "logo", body={"key": "logo-dark", "tags": ["b"]}))
    asset = body["asset"]
    assert (asset["key"], asset["label"], asset["ref"], asset["tags"]) == (
        "logo-dark", "logo-dark", "assets:my-co/logo-dark", ["b"])
    _numbers_are_numbers(asset)
    assert _records(api) == ["ASSET#my-co#logo-dark"]
    assert _call(api, api.patch_asset, "my-co", "logo-dark", body={"description": "dark"})["asset"]["description"] == "dark"
    record = api.ddb.items[("USER#u1", "ASSET#my-co#logo-dark")]
    assert record["key"] == "logo-dark" and "name" not in record


def test_patch_kind_and_background(api):
    _save(api)
    asset = _call(api, api.patch_asset, "my-co", "logo", body={"kind": "logo", "background": "dark"})["asset"]
    assert (asset["kind"], asset["background"]) == ("logo", "dark")
    asset = _call(api, api.patch_asset, "my-co", "logo", body={"background": ""})["asset"]
    assert asset["kind"] == "logo" and "background" not in asset
    assert "background" not in api.ddb.items[("USER#u1", "ASSET#my-co#logo")]
    asset = _call(api, api.patch_asset, "my-co", "logo", body={"background": "both"})["asset"]
    assert asset["background"] == "both" == api.ddb.items[("USER#u1", "ASSET#my-co#logo")]["background"]
    asset = _call(api, api.patch_asset, "my-co", "logo", body={"key": "mark", "kind": "icon"})["asset"]
    assert (asset["key"], asset["kind"]) == ("mark", "icon")
    for bad in ({"kind": "logos"}, {"background": "grey"}, {"kind": 3}):
        result, status = _call(api, api.patch_asset, "my-co", "mark", body=bad)
        assert (status, result["error"]) == (400, "invalid_request")


def test_patch_errors(api):
    _save(api, "logo")
    _save(api, "mark")
    assert _call(api, api.patch_asset, "my-co", "logo", body={"key": "mark"})[0]["error"] == "name_taken"
    assert _call(api, api.patch_asset, "my-co", "logo", body={"key": "Bad"})[0]["error"] == "name_invalid"
    assert _call(api, api.patch_asset, "my-co", "logo", body={})[0]["error"] == "invalid_request"
    assert _call(api, api.patch_asset, "my-co", "logo", body={"name": "x"})[0]["error"] == "invalid_request"
    assert _call(api, api.patch_asset, "my-co", "gone", body={"tags": []})[1] == 404
    assert _call(api, api.patch_asset, "aws", "lambda", body={"tags": []}) == (
        {"error": "read_only", "message": "Source 'aws' cannot be changed"}, 403)
    assert _call(api, api.patch_asset, "My_Brand", "mark", body={"tags": []})[1] == 403
    assert _call(api, api.patch_asset, "Bad Source", "x", body={"tags": []})[1] == 400
    assert _call(api, api.patch_asset, "other", "x", body={"tags": []})[1] == 404


def test_delete_asset_and_source_emptied(api):
    _save(api, "logo")
    _save(api, "mark")
    assert _call(api, api.delete_asset, "my-co", "logo") == {"deleted": "my-co/logo", "sourceEmptied": False}
    assert _call(api, api.delete_asset, "my-co", "mark") == {"deleted": "my-co/mark", "sourceEmptied": True}
    assert not any(k.startswith("user-assets/") for k in api.s3.buckets[BUCKET])
    assert _call(api, api.delete_asset, "my-co", "mark")[1] == 404
    assert _call(api, api.delete_asset, "aws", "lambda")[1] == 403


def test_delete_url_encoded_segments(api):
    _save(api, "logo")
    assert _call(api, api.delete_asset, "my%2Dco", "logo")["deleted"] == "my-co/logo"
    assert _call(api, api.delete_asset_source, "My%5FBrand")[1] == 403


def test_delete_source_and_disabled_cleanup(api):
    _save(api, "logo")
    _save(api, "mark")
    _call(api, api.enable_asset_source, body={"source": "my-co", "enabled": False})
    assert _call(api, api.delete_asset_source, "my-co") == {"deleted": "my-co", "count": 2}
    assert api.ddb.items[("USER#u1", "HIDDEN_BUILTINS")]["disabledAssetSources"] == []
    assert _call(api, api.delete_asset_source, "my-co")[1] == 404
    assert _call(api, api.delete_asset_source, "aws")[1] == 403
    assert _call(api, api.delete_asset_source, "sources")[1] == 404


def test_a_user_source_named_like_a_later_builtin_stays_editable(api):
    _save(api, source="acme")
    api.s3.buckets[RESOURCE]["assets/acme/manifest.json"] = b"[]"
    api.user_assets._catalog_cache.clear()
    assert _call(api, api.patch_asset, "acme", "logo", body={"tags": ["x"]})["asset"]["tags"] == ["x"]
    assert _call(api, api.delete_asset_source, "acme") == {"deleted": "acme", "count": 1}


def test_enable(api, monkeypatch):
    assert _call(api, api.enable_asset_source, body={"source": "aws", "enabled": False}) == {"disabled": ["aws"]}
    assert api.ddb.items[("USER#u1", "HIDDEN_BUILTINS")]["disabledAssetSources"] == ["aws"]
    assert _call(api, api.enable_asset_source, body={"source": "nope", "enabled": False})[1] == 404
    assert _call(api, api.enable_asset_source, body={"source": "aws", "enabled": "no"})[1] == 400
    assert _call(api, api.enable_asset_source, user="u2", body={"source": "aws", "enabled": True}) == {"disabled": []}

    def conflict(*a, **k):
        raise user_library.HiddenConflict("u1")

    monkeypatch.setattr(user_library, "update_hidden_builtins", conflict)
    assert _call(api, api.enable_asset_source, body={"source": "aws", "enabled": True})[1] == 409


def test_hidden_builtins_other_kinds_are_kept(api):
    api.ddb.put_item(Item={**schema.hidden_builtins_key("u1"), "styles": ["minimal"], "version": 1})
    _call(api, api.enable_asset_source, body={"source": "aws", "enabled": False})
    item = api.ddb.items[("USER#u1", "HIDDEN_BUILTINS")]
    assert item["styles"] == ["minimal"] and item["disabledAssetSources"] == ["aws"]


# --- the organisation's assets ----------------------------------------------------------------


@pytest.fixture()
def org(api, tmp_path, monkeypatch):
    """The api fixture with the test organisation pack: source ``acme`` (logo, photo); the
    policy hides the source ``material``. ``org.now`` is the clock shared.org_pack reads."""
    now = [1000.0]
    monkeypatch.setattr(org_pack, "_clock", lambda: now[0])
    seed_org_pack(api.s3, RESOURCE, tmp_path)
    api.now = now
    return api


def _refs(body):
    return [(m["ref"], m["sourceKind"]) for g in body["results"] for m in g["matches"]]


def test_org_sources_are_listed_read_only(org):
    rows = [r for r in _call(org, org.list_asset_sources)["sources"] if r["source"] == "acme"]
    assert [(r["kind"], r["count"], r["editable"], r["conflict"]) for r in rows] == [("org", 2, False, False)]
    assert "acme" in _call(org, org.list_asset_sources)["rules"]["reservedSources"]


def test_the_org_source_wins_over_a_builtin_of_the_same_name(org):
    org.s3.buckets[RESOURCE]["assets/acme/manifest.json"] = json.dumps([{"name": "logo", "file": "logo.svg"}]).encode()
    org.s3.buckets[RESOURCE]["assets/acme/logo.svg"] = _SVG
    rows = {r["kind"]: r for r in _call(org, org.list_asset_sources)["sources"] if r["source"] == "acme"}
    assert rows["builtin"]["shadowedBy"] == "org" and "shadowedBy" not in rows["org"]
    body = _call(org, org.search_assets_api, query={"q": "logo"})
    assert _refs(body) == [("assets:acme/logo", "org")]
    assert "/org/assets/acme/logo.svg" in body["results"][0]["matches"][0]["url"]

    # Each layer's source still opens on its own.
    mine = _call(org, org.list_assets, query={"source": "acme", "kind": "org"})
    assert mine["total"] == 2 and [a["key"] for a in mine["assets"]] == ["logo", "photo"]
    assert {p["Key"] for _, p, _ in org.s3.presigned} == {"org/assets/acme/logo.svg", "org/assets/acme/photo.png"}
    builtin = _call(org, org.list_assets, query={"source": "acme", "kind": "builtin"})
    assert builtin["total"] == 1 and org.s3.presigned[-1][1]["Key"] == "assets/acme/logo.svg"


def test_a_policy_hidden_source_is_left_out(org):
    org.s3.buckets[RESOURCE]["assets/material/manifest.json"] = json.dumps([{"name": "Hub", "file": "hub.svg"}]).encode()
    org.s3.buckets[RESOURCE]["assets/material/hub.svg"] = _SVG
    assert "material" not in [r["source"] for r in _call(org, org.list_asset_sources)["sources"]]
    assert _call(org, org.list_assets, query={"source": "material", "kind": "builtin"})[1] == 404
    assert [ref for ref, _ in _refs(_call(org, org.search_assets_api, query={"q": "hub"}))
            if ref.startswith("assets:material/")] == []


def test_a_policy_hidden_source_cannot_be_enabled_or_disabled(org):
    org.s3.buckets[RESOURCE]["assets/material/manifest.json"] = json.dumps([{"name": "Hub", "file": "hub.svg"}]).encode()
    org.s3.buckets[RESOURCE]["assets/material/hub.svg"] = _SVG
    assert _call(org, org.enable_asset_source, body={"source": "material", "enabled": False}) == (
        {"error": "not_found", "message": "Source 'material' does not exist"}, 404)
    assert ("USER#u1", "HIDDEN_BUILTINS") not in org.ddb.items


def test_a_source_is_not_registered_while_the_organisations_names_are_unknown(org, monkeypatch):
    head_object = org.s3.head_object

    def broken(Bucket, Key, **kwargs):
        if Key == "org/version.json":
            raise _s3_error("InternalError", 500, "HeadObject")
        return head_object(Bucket=Bucket, Key=Key, **kwargs)

    monkeypatch.setattr(org.s3, "head_object", broken)
    upload = _upload(org, _SVG, ".svg")
    assert _register(org, "acme", [_item(upload, "logo")]) == ({"error": "storage_error"}, 503)


def test_a_disabled_org_source_still_opens(org):
    assert _call(org, org.enable_asset_source, body={"source": "acme", "enabled": False}) == {"disabled": ["acme"]}
    assert _call(org, org.list_assets, query={"source": "acme", "kind": "org"})["total"] == 2
    assert _refs(_call(org, org.search_assets_api, query={"q": "logo"})) == []


def test_org_sources_cannot_be_written(org):
    upload = _upload(org, _SVG, ".svg")
    assert _register(org, "acme", [_item(upload, "logo")])[0]["error"] == "source_reserved"
    assert _call(org, org.patch_asset, "acme", "logo", body={"tags": []}) == (
        {"error": "read_only", "message": "Source 'acme' cannot be changed"}, 403)
    assert _call(org, org.delete_asset_source, "acme")[1] == 403


def test_a_new_pack_shows_within_15_seconds_while_the_builtin_cache_is_warm(org, tmp_path):
    assert "beta" not in [r["source"] for r in _call(org, org.list_asset_sources)["sources"]]
    warm = org.user_assets._catalog_cache[RESOURCE]
    seed_org_pack(org.s3, RESOURCE, tmp_path, {
        "assets/beta/manifest.json": _manifest(mark={"file": "mark.svg"}),
        "assets/beta/mark.svg": _clean_svg(),
    })
    org.now[0] += 5
    assert "beta" not in [r["source"] for r in _call(org, org.list_asset_sources)["sources"]]
    org.now[0] += 10
    assert ("beta", "org") in [(r["source"], r["kind"]) for r in _call(org, org.list_asset_sources)["sources"]]
    assert ("assets:beta/mark", "org") in _refs(_call(org, org.search_assets_api, query={"q": "mark"}))
    # The built-in part came from the one-hour cache all along.
    assert org.user_assets._catalog_cache[RESOURCE] is warm
