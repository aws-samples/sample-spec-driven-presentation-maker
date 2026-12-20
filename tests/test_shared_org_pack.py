# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""The organisation pack read from the resource bucket (shared/org_pack.py), on the
in-memory S3 and DynamoDB of tests/user_library_fakes.py."""

import logging

import pytest
from botocore.exceptions import ClientError
from org_pack_fakes import MARKER_KEY, seed_org_pack
from test_orgpack_check import _clean_svg, _page
from user_library_fakes import FakeS3, FakeTable

from shared import org_pack, schema, user_assets, user_library

RESOURCE = "resource-bucket"


class _S3(FakeS3):
    """Counts marker checks and listings of ``org/``; ``fail_head`` / ``fail_list`` raise."""

    def __init__(self):
        super().__init__({RESOURCE: {}})
        self.heads = 0
        self.org_listings = 0
        self.fail_head: Exception | None = None
        self.fail_list: Exception | None = None

    def head_object(self, Bucket, Key, **kwargs):
        if Key == MARKER_KEY:
            self.heads += 1
            if self.fail_head is not None:
                raise self.fail_head
        return super().head_object(Bucket, Key, **kwargs)

    def paginate(self, Bucket, Prefix, Delimiter=None):
        if Prefix == org_pack.ORG_PREFIX:
            self.org_listings += 1
            if self.fail_list is not None:
                raise self.fail_list
        return super().paginate(Bucket, Prefix, Delimiter)


class _Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


@pytest.fixture()
def s3():
    return _S3()


@pytest.fixture()
def clock(monkeypatch):
    clock = _Clock()
    monkeypatch.setattr(org_pack, "_clock", clock)
    return clock


def _version(version: str) -> dict:
    return {"pack.yaml": f'format: 1\nname: Acme\nversion: "{version}"\ndescription: Acme decks\n'}


def _access_denied() -> ClientError:
    return ClientError({"Error": {"Code": "AccessDenied"}, "ResponseMetadata": {"HTTPStatusCode": 403}}, "HeadObject")


# --- current(): the marker check ------------------------------------------------------------


def test_no_marker_is_no_pack_and_is_remembered_for_15_seconds(s3, clock):
    assert org_pack.current(s3, RESOURCE) is None
    clock.now += 14.9
    assert org_pack.current(s3, RESOURCE) is None
    assert s3.heads == 1
    assert org_pack.current(s3, RESOURCE, strict=True) is None  # no pack is not a failure
    clock.now += 0.1
    org_pack.current(s3, RESOURCE)
    assert s3.heads == 2


def test_a_seeded_pack_is_read(s3, clock, tmp_path):
    etag = seed_org_pack(s3, RESOURCE, tmp_path)
    layer = org_pack.current(s3, RESOURCE)
    assert (layer.name, layer.version, layer.description) == ("Acme", "2026.12.1", "Acme decks")
    assert set(layer.styles) == {"acme-standard"}
    assert layer.styles["acme-standard"][1] == "Acme standard"
    assert set(layer.templates) == {"acme-16x9"}
    assert layer.templates["acme-16x9"][1] == "The Acme 16:9 deck."
    assert set(layer.themes) == {"acme"}
    assert set(layer.sources) == {"acme"}
    assert layer.policy.default_style == "acme-standard"
    assert layer.policy.hidden["styles"] == {"plain"}
    assert org_pack.marker_etag(RESOURCE) == etag
    # A template's pptx is not read until it is used.
    assert "org/templates/acme-16x9.pptx" not in layer.files._bodies


def test_a_changed_marker_is_seen_only_after_15_seconds(s3, clock, tmp_path):
    seed_org_pack(s3, RESOURCE, tmp_path)
    assert org_pack.current(s3, RESOURCE).version == "2026.12.1"
    seed_org_pack(s3, RESOURCE, tmp_path, _version("2026.12.2"))
    clock.now += 10
    assert org_pack.current(s3, RESOURCE).version == "2026.12.1"
    clock.now += 5
    assert org_pack.current(s3, RESOURCE).version == "2026.12.2"
    assert s3.org_listings == 2


def test_the_same_marker_is_not_read_again(s3, clock, tmp_path):
    seed_org_pack(s3, RESOURCE, tmp_path)
    layer = org_pack.current(s3, RESOURCE)
    for _ in range(3):
        clock.now += 20
        assert org_pack.current(s3, RESOURCE) is layer
    assert (s3.heads, s3.org_listings) == (4, 1)


def test_a_failed_marker_check_keeps_the_layer_and_retries_after_5_seconds(s3, clock, tmp_path, caplog):
    seed_org_pack(s3, RESOURCE, tmp_path)
    layer = org_pack.current(s3, RESOURCE)
    s3.fail_head = _access_denied()
    clock.now += 15
    with caplog.at_level(logging.WARNING, logger="shared.org_pack"):
        assert org_pack.current(s3, RESOURCE, strict=True) is layer
    assert [r.getMessage() for r in caplog.records] == ["org pack marker not read: AccessDenied"]
    clock.now += 4.9
    org_pack.current(s3, RESOURCE)
    assert s3.heads == 2
    clock.now += 0.1
    s3.fail_head = None
    assert org_pack.current(s3, RESOURCE) is layer
    assert s3.heads == 3


def test_a_failed_first_read_gives_no_layer_and_strict_raises(s3, clock, tmp_path, caplog):
    seed_org_pack(s3, RESOURCE, tmp_path)
    s3.fail_list = OSError("throttled")
    with caplog.at_level(logging.ERROR, logger="shared.org_pack"):
        assert org_pack.current(s3, RESOURCE) is None
    assert [r.getMessage() for r in caplog.records] == ["org pack unavailable: OSError"]
    with pytest.raises(org_pack.OrgPackUnavailable):
        org_pack.current(s3, RESOURCE, strict=True)
    # Tried again 5 seconds later; once it reads, strict no longer raises.
    s3.fail_list = None
    clock.now += 5
    assert org_pack.current(s3, RESOURCE, strict=True).name == "Acme"


def test_a_failed_first_marker_check_is_unavailable(s3, clock):
    s3.fail_head = _access_denied()
    with pytest.raises(org_pack.OrgPackUnavailable):
        org_pack.current(s3, RESOURCE, strict=True)


def test_a_failed_re_read_keeps_the_previous_layer(s3, clock, tmp_path, caplog):
    seed_org_pack(s3, RESOURCE, tmp_path)
    layer = org_pack.current(s3, RESOURCE)
    seed_org_pack(s3, RESOURCE, tmp_path, _version("2026.12.2"))
    s3.fail_list = OSError("throttled")
    clock.now += 15
    with caplog.at_level(logging.WARNING, logger="shared.org_pack"):
        assert org_pack.current(s3, RESOURCE, strict=True) is layer
    assert [r.levelno for r in caplog.records] == [logging.WARNING]
    s3.fail_list = None
    clock.now += 5
    assert org_pack.current(s3, RESOURCE).version == "2026.12.2"


def test_a_clock_that_went_back_checks_again(s3, clock):
    org_pack.current(s3, RESOURCE)
    clock.now -= 1
    org_pack.current(s3, RESOURCE)
    assert s3.heads == 2


def test_an_unreadable_pack_yaml_gives_no_layer_and_one_error_per_marker(s3, clock, tmp_path, caplog):
    seed_org_pack(s3, RESOURCE, tmp_path)
    objects = s3.buckets[RESOURCE]
    objects["org/pack.yaml"] = b"format: [\n"
    objects[MARKER_KEY] += b"\n"
    with caplog.at_level(logging.ERROR, logger="shared.org_pack"):
        assert org_pack.current(s3, RESOURCE) is None
        clock.now += 15
        assert org_pack.current(s3, RESOURCE) is None
    assert [r.levelno for r in caplog.records] == [logging.ERROR]
    assert "pack.yaml" in caplog.records[0].getMessage()
    assert org_pack.marker_etag(RESOURCE) is None


def test_built_in_name_notices_are_logged_once_per_marker(s3, clock, tmp_path, caplog):
    seed_org_pack(s3, RESOURCE, tmp_path, {"styles/dark.html": _page()})
    with caplog.at_level(logging.INFO, logger="shared.org_pack"):
        org_pack.current(s3, RESOURCE)
        clock.now += 15
        org_pack.current(s3, RESOURCE)
    [record] = caplog.records
    assert record.levelno == logging.INFO
    assert "'dark' is also a built-in style" in record.getMessage()


# --- what the layer holds -------------------------------------------------------------------


def test_the_empty_layer():
    assert org_pack.policy(None) is org_pack.layers.EMPTY_POLICY
    assert org_pack.org_entries(None) == []
    assert org_pack.org_descriptions(None) == {}
    assert org_pack.org_source_names(None) == set()
    assert org_pack.style_rows(None, include_html=True) == []
    assert org_pack.style_html(None, "x") is None
    assert org_pack.list_org_templates(FakeTable(), None) == []


def test_org_entries_and_source_names(s3, clock, tmp_path):
    seed_org_pack(s3, RESOURCE, tmp_path)
    layer = org_pack.current(s3, RESOURCE)
    entries = org_pack.org_entries(layer)
    assert [(e["_source"], e["_key"], e["_kind"], e["file"]) for e in entries] == [
        ("acme", "logo", "org", "logo.svg"), ("acme", "photo", "org", "photo.png")]
    assert org_pack.org_entries(layer) is entries  # kept for the layer
    assert org_pack.org_source_names(layer) == {"acme"}
    assert org_pack.asset_key("acme", "logo.svg") == "org/assets/acme/logo.svg"


def test_style_rows_and_html(s3, clock, tmp_path):
    seed_org_pack(s3, RESOURCE, tmp_path)
    layer = org_pack.current(s3, RESOURCE)
    assert org_pack.style_rows(layer, include_html=False) == [
        {"name": "acme-standard", "description": "Acme standard", "kind": "org"}]
    [row] = org_pack.style_rows(layer, include_html=True)
    assert "<title>Acme standard</title>" in row["html"]
    assert org_pack.style_html(layer, "nope") is None
    assert org_pack.style_key("acme-standard") == "org/styles/acme-standard.html"


def test_list_org_templates_fresh_and_stale(s3, clock, tmp_path):
    seed_org_pack(s3, RESOURCE, tmp_path)
    layer = org_pack.current(s3, RESOURCE)
    etag = layer.files.etag("templates/acme-16x9.pptx")
    key = org_pack.template_key("acme-16x9")
    assert key == "org/templates/acme-16x9.pptx"

    table = FakeTable()
    [row] = org_pack.list_org_templates(table, layer)
    assert row == {"name": "acme-16x9", "s3Key": key, "s3ETag": etag, "note": "The Acme 16:9 deck.",
                   "cache": {}, "fresh": False}

    table.put_item(Item=org_pack.org_template_cache_item("acme-16x9", key, etag, {"fonts": {"a": 1}}))
    assert table.items[("ORG_TEMPLATE#acme-16x9", "META")]["s3ETag"] == etag
    [row] = org_pack.list_org_templates(table, layer)
    assert row["fresh"] is True and row["cache"]["fonts"] == {"a": 1}

    table.put_item(Item=org_pack.org_template_cache_item("acme-16x9", key, '"old"', {}))
    [row] = org_pack.list_org_templates(table, layer)
    assert row["fresh"] is False
    assert schema.org_template_key("x") == {"PK": "ORG_TEMPLATE#x", "SK": "META"}


# --- style icons from the organisation's catalog --------------------------------------------


def test_load_catalog_icons_finds_an_organisation_icon_until_the_marker_changes(s3, clock, tmp_path, monkeypatch):
    monkeypatch.setattr(user_library, "_icon_cache", {})
    monkeypatch.setattr(user_assets, "_catalog_cache", {})
    first = _clean_svg()
    seed_org_pack(s3, RESOURCE, tmp_path)
    assert user_library.load_catalog_icons(s3, RESOURCE, {"acme/logo", "acme/none"}) == {"acme/logo": first}

    second = _clean_svg('<circle r="1"/>')
    seed_org_pack(s3, RESOURCE, tmp_path, {"assets/acme/logo.svg": second})
    clock.now += 15
    assert user_library.load_catalog_icons(s3, RESOURCE, {"acme/logo"}) == {"acme/logo": second}

    seed_org_pack(s3, RESOURCE, tmp_path, {"assets/acme/manifest.json": None, "assets/acme/logo.svg": None,
                                           "assets/acme/photo.png": None})
    clock.now += 15
    assert user_library.load_catalog_icons(s3, RESOURCE, {"acme/logo"}) == {}


def test_compose_items_keeps_the_listing_order():
    items = [{"name": "b", "kind": "builtin"}, {"name": "a", "kind": "builtin"}, {"name": "a", "kind": "org"},
             {"name": "c", "kind": "user"}, {"name": "d", "kind": "org"}]
    styles = user_library.compose_items(items, ("user", "org", "builtin"))
    assert [(r["name"], r["kind"], r.get("shadows")) for r in styles] == [
        ("c", "user", None), ("a", "org", ["builtin"]), ("d", "org", None), ("b", "builtin", None)]
    templates = user_library.compose_items(items, ("builtin", "org", "user"))
    assert [r["name"] for r in templates] == ["b", "a", "d", "c"]
