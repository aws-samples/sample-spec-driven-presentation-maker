# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""GET /org-pack of api/index.py: the organisation pack, its defaults and its themes.

Same harness as tests/test_api_assets.py: the routes are called directly with the
in-memory S3 client of tests/user_library_fakes.py; the pack is seeded by
tests/org_pack_fakes.py.
"""

import logging

import pytest

from org_pack_fakes import seed_org_pack
from test_api_assets import routes  # noqa: F401 — a fixture
from test_api_html_routes import _Event, index  # noqa: F401 — index is a fixture
from user_library_fakes import FakeS3, FakeTable, _s3_error

RESOURCE = "sdpm-resource-test"
_NO_PACK = {"pack": None, "defaults": {"style": None, "template": None, "theme": None},
            "themes": {"hidden": [], "items": []}}


@pytest.fixture()
def api(routes, index, monkeypatch):  # noqa: F811
    s3 = FakeS3({RESOURCE: {}})
    monkeypatch.setattr(index, "s3_client", s3)
    monkeypatch.setattr(index, "table", FakeTable())
    monkeypatch.setattr(index, "RESOURCE_BUCKET", RESOURCE)
    index.s3, index.routes = s3, routes
    return index


def _get(api, user="u1"):
    api.app.current_event = _Event(user)
    return api.get_org_pack()


def test_the_route_is_registered(api):
    assert ("GET", "/org-pack", "get_org_pack") in api.routes


def test_no_pack(api):
    assert _get(api) == _NO_PACK


def test_no_resource_bucket(api, monkeypatch):
    monkeypatch.setattr(api, "RESOURCE_BUCKET", "")
    assert _get(api) == _NO_PACK


def test_the_seeded_pack(api, tmp_path):
    seed_org_pack(api.s3, RESOURCE, tmp_path)
    body = _get(api)
    assert body["pack"] == {"name": "Acme", "version": "2026.12.1", "description": "Acme decks"}
    assert body["defaults"] == {"style": "acme-standard", "template": "acme-16x9", "theme": "acme"}
    assert body["themes"]["hidden"] == []
    [theme] = body["themes"]["items"]
    assert (theme["id"], theme["kind"]) == ("acme", "org")
    assert set(theme["tokens"]) == {"dark", "light"}
    assert "local" not in body
    assert _get(api, user="u2") == body


def test_an_unreadable_marker_with_nothing_read_before_is_503(api, monkeypatch, caplog):
    def denied(**kwargs):
        raise _s3_error("AccessDenied", 403, "HeadObject")

    monkeypatch.setattr(api.s3, "head_object", denied)
    with caplog.at_level(logging.ERROR):
        assert _get(api) == ({"error": "The organisation pack could not be read; retry."}, 503)
    assert any(r.levelno == logging.ERROR for r in caplog.records)


def test_a_caller_without_claims_is_refused(api):
    event = _Event("u1")
    event.raw_event = {"requestContext": {}}
    api.app.current_event = event
    with pytest.raises(ValueError):
        api.get_org_pack()
