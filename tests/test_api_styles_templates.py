# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Route-level tests for the style and template endpoints of api/index.py.

Same harness as tests/test_api_html_routes.py (its ``index`` fixture imports the
module with a stand-in for aws_lambda_powertools); routes are called directly with
the in-memory S3 client and DynamoDB table from tests/user_library_fakes.py.
"""

import json
import os
from pathlib import Path

import pytest

from org_pack_fakes import seed_org_pack
from test_api_html_routes import BUCKET, _Event, index  # noqa: F401 — index is a fixture
from user_library_fakes import FakeS3, FakeTable, _s3_error, style_html

RESOURCE = "sdpm-resource-test"
_TEMPLATE = Path(__file__).resolve().parents[1] / "sdpm" / "templates" / "blank-dark.pptx"
_HUB_SVG = b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 -960 960 960"><path d="M1 1"/></svg>'
_HUB_STYLE = (b'<html><head><title>Hub</title></head><body>\n'
              b'<div class="slide"><svg class="icon"><use href="#material/hub"/></svg></div></body></html>')
_HUB_SYMBOL = '<symbol id="material/hub" viewBox="0 -960 960 960"><path d="M1 1"/></symbol>'


class _JsonEvent(_Event):
    def __init__(self, user_id: str, body: dict | None = None):
        super().__init__(user_id)
        self.json_body = body or {}


@pytest.fixture()
def api(index, monkeypatch):  # noqa: F811
    s3 = FakeS3({
        BUCKET: {
            "user-styles/u1/report.html": style_html("My report"),
            "user-styles/u1/mine.html": style_html("Mine"),
            "user-styles/u2/theirs.html": style_html("Theirs"),
        },
        RESOURCE: {
            "references/examples/styles/report.html": style_html("Bundled report"),
            "references/examples/styles/minimal.html": style_html("Minimal"),
            "references/examples/styles/hub.html": _HUB_STYLE,
            "templates/blank-dark.pptx": _TEMPLATE.read_bytes(),
            "assets/material/hub.svg": _HUB_SVG,
        },
    }, etags={(RESOURCE, "templates/blank-dark.pptx"): '"e1"'})
    table = FakeTable()
    monkeypatch.setattr(index, "s3_client", s3)
    monkeypatch.setattr(index, "table", table)
    monkeypatch.setattr(index, "RESOURCE_BUCKET", RESOURCE)
    monkeypatch.setattr(index, "_styles_cache", None)
    monkeypatch.setattr(index, "_org_styles_cache", None)
    monkeypatch.setattr(index.user_library, "_icon_cache", {})
    index.app.current_event = _JsonEvent("u1")
    index.s3, index.ddb = s3, table
    return index


def _call(api, fn, *args, user="u1", body=None):
    api.app.current_event = _JsonEvent(user, body)
    return fn(*args)


# --- GET /styles -------------------------------------------------------------


def test_list_styles_one_entry_per_name_user_first(api):
    styles = _call(api, api.list_styles)["styles"]
    assert [(s["name"], s["kind"]) for s in styles] == [
        ("mine", "user"), ("report", "user"), ("hub", "builtin"), ("minimal", "builtin"),
    ]
    report = styles[1]
    assert report == {
        "name": "report", "description": "My report", "html": style_html("My report").decode(),
        "kind": "user", "hidden": False, "shadows": ["builtin"],
    }


def test_list_styles_without_user_styles_lists_bundled(api):
    styles = _call(api, api.list_styles, user="u3")["styles"]
    assert [(s["name"], s["description"], s["kind"]) for s in styles] == [
        ("hub", "Hub", "builtin"), ("minimal", "Minimal", "builtin"), ("report", "Bundled report", "builtin"),
    ]


def test_list_styles_user_listing_failure_still_lists_bundled(api, monkeypatch):
    def broken(*a, **k):
        raise OSError("S3 down")

    monkeypatch.setattr(api.user_library, "list_user_styles", broken)
    styles = _call(api, api.list_styles)["styles"]
    assert {s["kind"] for s in styles} == {"builtin"}


def test_list_styles_caches_bundled_styles_only(api):
    _call(api, api.list_styles)
    api.s3.buckets[RESOURCE].pop("references/examples/styles/minimal.html")
    api.s3.buckets[BUCKET]["user-styles/u1/new.html"] = style_html("New")
    names = [s["name"] for s in _call(api, api.list_styles)["styles"]]
    assert "minimal" in names and "new" in names


def _hidden(api, kind="styles", user="u1"):
    return api.ddb.items.get((f"USER#{user}", "HIDDEN_BUILTINS"), {}).get(kind, [])


def test_hide_persists_and_marks_listing(api):
    assert _call(api, api.hide_style, body={"name": "minimal", "hidden": True}) == {"ok": True, "hidden": ["minimal"]}
    assert _hidden(api) == ["minimal"]
    marked = {s["name"]: s["hidden"] for s in _call(api, api.list_styles)["styles"]}
    assert marked == {"mine": False, "report": False, "hub": False, "minimal": True}
    # Hidden built-ins are per user
    assert not any(s["hidden"] for s in _call(api, api.list_styles, user="u2")["styles"])

    assert _call(api, api.hide_style, body={"name": "minimal", "hidden": False}) == {"ok": True, "hidden": []}
    assert not any(s["hidden"] for s in _call(api, api.list_styles)["styles"])


def test_hide_refuses_an_own_style_and_an_unknown_name(api):
    # "report" is the user's own here: it shadows the bundled one.
    for name in ("report", "mine", "nope"):
        assert _call(api, api.hide_style, body={"name": name, "hidden": True}) == (
            {"error": "Only a built-in or organisation item can be hidden"}, 400,
        )
    assert api.ddb.items == {}


def test_hide_refuses_the_last_visible_style(api):
    # u3 has no styles of its own: hub, minimal and report are all it sees.
    assert _call(api, api.hide_style, user="u3", body={"name": "hub", "hidden": True})["hidden"] == ["hub"]
    assert _call(api, api.hide_style, user="u3", body={"name": "minimal", "hidden": True})["hidden"] == ["hub", "minimal"]
    assert _call(api, api.hide_style, user="u3", body={"name": "report", "hidden": True}) == (
        {"error": "The last visible one cannot be hidden"}, 400,
    )
    assert _hidden(api, user="u3") == ["hub", "minimal"]


@pytest.mark.parametrize("body", [{}, {"name": "", "hidden": True}, {"name": "hub"}, {"name": 3, "hidden": True},
                                  {"name": "hub", "hidden": "yes"}])
def test_hide_rejects_a_malformed_body(api, body):
    assert _call(api, api.hide_style, body=body) == ({"error": "name and hidden are required"}, 400)
    assert api.ddb.items == {}


def test_hide_and_show_a_builtin_template(api):
    assert _call(api, api.hide_template, body={"name": "blank-dark", "hidden": True}) == (
        {"error": "The last visible one cannot be hidden"}, 400,
    )
    api.ddb.put_item(Item={"PK": "USER#u1", "SK": "TEMPLATE#mine", "name": "mine", "analysisJson": "{}"})
    assert _call(api, api.hide_template, body={"name": "blank-dark", "hidden": True}) == {
        "ok": True, "hidden": ["blank-dark"],
    }
    listed = {t["name"]: t["hidden"] for t in _call(api, api.list_templates)["templates"]}
    assert listed == {"blank-dark": True, "mine": False}
    assert _call(api, api.hide_template, body={"name": "mine", "hidden": True})[1] == 400
    assert _call(api, api.hide_template, body={"name": "blank-dark", "hidden": False})["hidden"] == []


def test_get_style_user_first_then_builtin(api):
    assert _call(api, api.get_style, "report")["kind"] == "user"
    assert _call(api, api.get_style, "minimal") == {
        "name": "minimal", "fullHtml": style_html("Minimal").decode(), "html": style_html("Minimal").decode(),
        "kind": "builtin",
    }
    assert _call(api, api.get_style, "nope")[1] == 404
    assert _call(api, api.get_style, "../x") == ({"error": "Invalid style name"}, 400)


def test_list_styles_draws_referenced_catalog_icons(api):
    hub = next(s for s in _call(api, api.list_styles)["styles"] if s["name"] == "hub")
    assert _HUB_SYMBOL in hub["html"]
    assert hub["html"].endswith(_HUB_STYLE.decode().split("<body>", 1)[1])


def test_user_style_html_is_drawn_too(api):
    api.s3.buckets[BUCKET]["user-styles/u1/mine.html"] = _HUB_STYLE
    mine = next(s for s in _call(api, api.list_styles)["styles"] if s["name"] == "mine")
    assert _HUB_SYMBOL in mine["html"]


def test_get_style_keeps_the_source_and_returns_a_display_copy(api):
    got = _call(api, api.get_style, "hub")
    assert got["fullHtml"] == _HUB_STYLE.decode()
    assert _HUB_SYMBOL in got["html"]


def test_style_icons_fail_open(api, monkeypatch):
    def broken(*a, **k):
        raise OSError("S3 down")

    monkeypatch.setattr(api.user_library, "load_catalog_icons", broken)
    got = _call(api, api.get_style, "hub")
    assert got["html"] == got["fullHtml"] == _HUB_STYLE.decode()


def test_deck_art_direction_is_drawn(api):
    api.s3.buckets[BUCKET]["decks/d1/specs/art-direction.html"] = _HUB_STYLE
    assert _HUB_SYMBOL in api._read_specs("d1")["artDirection"]
    api.s3.buckets[BUCKET]["decks/d2/specs/art-direction.md"] = b'<use href="#material/hub"/>'
    assert api._read_specs("d2")["artDirection"] == '<use href="#material/hub"/>'


def test_save_rename_delete_user_style(api):
    assert _call(api, api.save_user_style, body={"name": "fresh", "html": "<title>F</title>"}) == {"saved": "fresh"}
    assert api.s3.buckets[BUCKET]["user-styles/u1/fresh.html"] == b"<title>F</title>"

    assert _call(api, api.rename_user_style, "fresh", body={"newName": "renamed"}) == {
        "renamed": {"from": "fresh", "to": "renamed"},
    }
    assert "user-styles/u1/fresh.html" not in api.s3.buckets[BUCKET]
    assert _call(api, api.rename_user_style, "renamed", body={"newName": "mine"})[1] == 409

    assert _call(api, api.delete_user_style, "renamed") == {"deleted": "renamed"}
    assert "user-styles/u1/renamed.html" not in api.s3.buckets[BUCKET]


@pytest.mark.parametrize("call", [
    lambda api: _call(api, api.save_user_style, body={"name": "a/b", "html": "x"}),
    lambda api: _call(api, api.delete_user_style, "a b"),
    lambda api: _call(api, api.rename_user_style, "..", body={"newName": "ok"}),
])
def test_style_writes_reject_invalid_names(api, call):
    assert call(api) == ({"error": "Invalid style name"}, 400)


def test_rename_rejects_invalid_new_name(api):
    assert _call(api, api.rename_user_style, "mine", body={"newName": "a.b"}) == ({"error": "Invalid new name"}, 400)


# --- GET /templates ----------------------------------------------------------


def test_list_templates_analyzes_uncached_builtin_once_and_cleans_up(api, monkeypatch):
    first = _call(api, api.list_templates)["templates"]
    assert len(first) == 1
    builtin = first[0]
    assert builtin["name"] == "blank-dark" and builtin["kind"] == "builtin"
    assert builtin["layout_count"] > 0 and builtin["theme_colors"] and builtin["fonts"]

    row = api.ddb.items[("TEMPLATE#blank-dark", "META")]
    assert row["s3ETag"] == '"e1"' and row["s3Key"] == "templates/blank-dark.pptx"
    # The download went to a temporary directory that no longer exists
    (_, _, filename), = api.s3.downloads
    assert not os.path.exists(os.path.dirname(filename))

    # Second call is served from the cache (no new download), same payload
    assert _call(api, api.list_templates)["templates"] == first
    assert len(api.s3.downloads) == 1


def test_list_templates_reanalyzes_when_etag_changes(api):
    _call(api, api.list_templates)
    api.s3.etags[(RESOURCE, "templates/blank-dark.pptx")] = '"e2"'
    _call(api, api.list_templates)
    assert len(api.s3.downloads) == 2
    assert api.ddb.items[("TEMPLATE#blank-dark", "META")]["s3ETag"] == '"e2"'


def test_list_templates_cached_row_note_and_user_templates(api):
    api.ddb.put_item(Item={
        "PK": "TEMPLATE#blank-dark", "SK": "META", "name": "blank-dark", "s3ETag": '"e1"',
        "description": "Shared", "fonts": {"halfwidth": "Arial"},
        "analysisJson": json.dumps({"layouts": [1, 2, 3], "theme_colors": {"accent1": "#fff"}}),
    })
    api.ddb.put_item(Item={"PK": "USER#u1", "SK": "BUILTIN_NOTE#blank-dark", "name": "blank-dark", "description": "My note"})
    api.ddb.put_item(Item={
        "PK": "USER#u1", "SK": "TEMPLATE#Mine", "name": "Mine", "description": "d",
        "fonts": {"halfwidth": "Meiryo"}, "analysisJson": json.dumps({"layouts": [1], "theme_colors": {"dk1": "#000"}}),
    })
    api.ddb.put_item(Item={"PK": "USER#u2", "SK": "TEMPLATE#Theirs", "name": "Theirs"})

    assert _call(api, api.list_templates) == {"templates": [
        {"name": "blank-dark", "kind": "builtin", "description": "My note",
         "theme_colors": {"accent1": "#fff"}, "fonts": {"halfwidth": "Arial"}, "layout_count": 3, "hidden": False},
        {"name": "Mine", "kind": "user", "description": "d",
         "theme_colors": {"dk1": "#000"}, "fonts": {"halfwidth": "Meiryo"}, "layout_count": 1, "hidden": False},
    ]}
    assert api.s3.downloads == []
    # Without a note the shared description shows
    assert _call(api, api.list_templates, user="u2")["templates"][0]["description"] == "Shared"


def test_list_templates_without_resource_bucket_lists_user_templates_only(api, monkeypatch):
    monkeypatch.setattr(api, "RESOURCE_BUCKET", "")
    api.ddb.put_item(Item={"PK": "USER#u1", "SK": "TEMPLATE#Mine", "name": "Mine"})
    assert [t["name"] for t in _call(api, api.list_templates)["templates"]] == ["Mine"]


# --- user templates ----------------------------------------------------------


def test_upload_user_template_analyzes_in_a_temporary_directory(api):
    api.s3.buckets[BUCKET]["user-templates/u1/Brand deck.pptx"] = _TEMPLATE.read_bytes()
    assert _call(api, api.upload_user_template, body={"name": "Brand deck", "description": "ours"}) == {
        "uploaded": "Brand deck",
    }
    item = api.ddb.items[("USER#u1", "TEMPLATE#Brand deck")]
    assert item["s3Key"] == "user-templates/u1/Brand deck.pptx" and item["description"] == "ours"
    assert json.loads(item["analysisJson"])["layouts"]
    (_, _, filename), = api.s3.downloads
    assert not os.path.exists(os.path.dirname(filename))

    listed = [t for t in _call(api, api.list_templates)["templates"] if t["kind"] == "user"]
    assert [t["name"] for t in listed] == ["Brand deck"] and listed[0]["layout_count"] > 0


def test_upload_user_template_requires_the_object(api):
    assert _call(api, api.upload_user_template, body={"name": "Missing"})[1] == 400
    assert api.ddb.items == {}


def test_presign_rejects_duplicates(api):
    api.ddb.put_item(Item={"PK": "USER#u1", "SK": "TEMPLATE#Mine", "name": "Mine"})
    assert _call(api, api.presign_template_upload, body={"name": "Mine"})[1] == 409
    ok = _call(api, api.presign_template_upload, body={"name": "Other"})
    assert ok["s3Key"] == "user-templates/u1/Other.pptx"


def test_rename_describe_delete_user_template(api):
    api.s3.buckets[BUCKET]["user-templates/u1/Mine.pptx"] = b"pptx"
    api.ddb.put_item(Item={"PK": "USER#u1", "SK": "TEMPLATE#Mine", "name": "Mine", "s3Key": "user-templates/u1/Mine.pptx"})

    assert _call(api, api.patch_user_template, "Mine", body={"newName": "Ours"}) == {"renamed": {"from": "Mine", "to": "Ours"}}
    assert ("USER#u1", "TEMPLATE#Mine") not in api.ddb.items
    assert api.ddb.items[("USER#u1", "TEMPLATE#Ours")]["s3Key"] == "user-templates/u1/Ours.pptx"
    assert api.s3.buckets[BUCKET]["user-templates/u1/Ours.pptx"] == b"pptx"

    assert _call(api, api.patch_user_template, "Ours", body={"description": "new"}) == {"updated": "Ours", "description": "new"}
    assert api.ddb.items[("USER#u1", "TEMPLATE#Ours")]["description"] == "new"

    assert _call(api, api.delete_user_template, "Ours") == {"deleted": "Ours"}
    assert ("USER#u1", "TEMPLATE#Ours") not in api.ddb.items
    assert "user-templates/u1/Ours.pptx" not in api.s3.buckets[BUCKET]
    assert _call(api, api.delete_user_template, "Ours")[1] == 404


def test_builtin_note_set_and_clear(api):
    assert _call(api, api.patch_builtin_template_note, "blank-dark", body={"description": " Mine "}) == {
        "updated": "blank-dark", "description": "Mine",
    }
    assert api.ddb.items[("USER#u1", "BUILTIN_NOTE#blank-dark")]["description"] == "Mine"
    _call(api, api.patch_builtin_template_note, "blank-dark", body={"description": ""})
    assert ("USER#u1", "BUILTIN_NOTE#blank-dark") not in api.ddb.items
    assert _call(api, api.patch_builtin_template_note, "nope", body={"description": "x"})[1] == 404


def test_download_template_user_first_then_builtin(api):
    api.s3.buckets[BUCKET]["user-templates/u1/blank-dark.pptx"] = b"mine"
    assert f"/{BUCKET}/user-templates/u1/blank-dark.pptx" in _call(api, api.download_template, "blank-dark")["downloadUrl"]
    assert f"/{RESOURCE}/templates/blank-dark.pptx" in _call(api, api.download_template, "blank-dark", user="u2")["downloadUrl"]
    assert _call(api, api.download_template, "nope")[1] == 404


# --- the organisation's styles and templates ----------------------------------


_ORG_STYLE_KEY = "org/styles/acme-standard.html"
_ORG_TEMPLATE_KEY = "org/templates/acme-16x9.pptx"


@pytest.fixture()
def org(api, tmp_path, monkeypatch):
    """The api fixture with the test organisation pack in the resource bucket.

    The pack hides the built-in style ``plain`` and names ``acme-standard`` / ``acme-16x9``
    its defaults; seeding also puts the built-ins ``plain``, ``dark`` and ``blank-light`` there.
    """
    monkeypatch.setattr(api.user_assets, "_catalog_cache", {})
    api.s3.etags[(RESOURCE, _ORG_TEMPLATE_KEY)] = '"o1"'
    seed_org_pack(api.s3, RESOURCE, tmp_path)
    return api


def test_org_styles_sit_between_user_and_builtin_with_the_policy_applied(org):
    styles = _call(org, org.list_styles)["styles"]
    assert [(s["name"], s["kind"]) for s in styles] == [
        ("acme-standard", "org"), ("mine", "user"), ("report", "user"),
        ("dark", "builtin"), ("hub", "builtin"), ("minimal", "builtin"),
    ]
    acme = styles[0]
    assert acme == {
        "name": "acme-standard", "description": "Acme standard", "kind": "org", "default": True, "hidden": False,
        "html": org.s3.buckets[RESOURCE][_ORG_STYLE_KEY].decode(),
    }
    assert all("default" not in s for s in styles[1:])


def test_a_user_style_of_an_org_name_wins(org):
    org.s3.buckets[BUCKET]["user-styles/u1/acme-standard.html"] = style_html("My Acme")
    styles = _call(org, org.list_styles)["styles"]
    [acme] = [s for s in styles if s["name"] == "acme-standard"]
    assert (acme["kind"], acme["description"], acme["shadows"], acme["default"]) == ("user", "My Acme", ["org"], True)


def test_get_style_finds_the_org_style_after_the_users(org):
    got = _call(org, org.get_style, "acme-standard")
    assert got["kind"] == "org" and got["fullHtml"] == got["html"] == org.s3.buckets[RESOURCE][_ORG_STYLE_KEY].decode()
    org.s3.buckets[BUCKET]["user-styles/u1/acme-standard.html"] = style_html("My Acme")
    assert _call(org, org.get_style, "acme-standard")["kind"] == "user"


def test_a_user_style_cannot_take_an_org_name(org):
    refused = ({"error": "acme-standard is used by your organisation", "code": "name_reserved"}, 409)
    assert _call(org, org.save_user_style, body={"name": "acme-standard", "html": "<title>A</title>"}) == refused
    assert _call(org, org.rename_user_style, "mine", body={"newName": "acme-standard"}) == refused
    assert "user-styles/u1/acme-standard.html" not in org.s3.buckets[BUCKET]
    assert "user-styles/u1/mine.html" in org.s3.buckets[BUCKET]


def test_an_org_style_can_be_hidden_and_a_policy_hidden_one_cannot(org):
    assert _call(org, org.hide_style, body={"name": "acme-standard", "hidden": True}) == {
        "ok": True, "hidden": ["acme-standard"],
    }
    [acme] = [s for s in _call(org, org.list_styles)["styles"] if s["name"] == "acme-standard"]
    assert acme["hidden"] is True
    assert _call(org, org.hide_style, body={"name": "plain", "hidden": True}) == (
        {"error": "Only a built-in or organisation item can be hidden"}, 400,
    )


def test_org_templates_are_listed_and_their_analysis_cached(org):
    first = _call(org, org.list_templates)["templates"]
    assert [(t["name"], t["kind"]) for t in first] == [
        ("acme-16x9", "org"), ("blank-dark", "builtin"), ("blank-light", "builtin"),
    ]
    acme = first[0]
    assert (acme["description"], acme["default"]) == ("The Acme 16:9 deck.", True)
    assert acme["layout_count"] > 0 and acme["theme_colors"] and acme["fonts"]
    row = org.ddb.items[("ORG_TEMPLATE#acme-16x9", "META")]
    assert (row["s3Key"], row["s3ETag"]) == (_ORG_TEMPLATE_KEY, '"o1"')
    assert (RESOURCE, _ORG_TEMPLATE_KEY) in [(b, k) for b, k, _ in org.s3.downloads]

    downloads = len(org.s3.downloads)
    assert _call(org, org.list_templates)["templates"] == first
    assert len(org.s3.downloads) == downloads


def test_a_users_note_wins_over_the_packs_description(org):
    assert _call(org, org.patch_builtin_template_note, "acme-16x9", body={"description": "Mine"}) == {
        "updated": "acme-16x9", "description": "Mine",
    }
    assert org.ddb.items[("USER#u1", "BUILTIN_NOTE#acme-16x9")]["description"] == "Mine"
    descriptions = {t["name"]: t["description"] for t in _call(org, org.list_templates)["templates"]}
    assert descriptions["acme-16x9"] == "Mine"
    other = {t["name"]: t["description"] for t in _call(org, org.list_templates, user="u2")["templates"]}
    assert other["acme-16x9"] == "The Acme 16:9 deck."


def test_download_template_presigns_the_org_template(org):
    assert f"/{RESOURCE}/{_ORG_TEMPLATE_KEY}" in _call(org, org.download_template, "acme-16x9")["downloadUrl"]


def test_a_user_template_cannot_take_an_org_name(org):
    refused = ({"error": "acme-16x9 is used by your organisation", "code": "name_reserved"}, 409)
    org.s3.buckets[BUCKET]["user-templates/u1/acme-16x9.pptx"] = _TEMPLATE.read_bytes()
    assert _call(org, org.presign_template_upload, body={"name": "acme-16x9"}) == refused
    assert _call(org, org.upload_user_template, body={"name": "acme-16x9"}) == refused
    org.ddb.put_item(Item={"PK": "USER#u1", "SK": "TEMPLATE#Mine", "name": "Mine", "s3Key": "user-templates/u1/Mine.pptx"})
    assert _call(org, org.patch_user_template, "Mine", body={"newName": "acme-16x9"}) == refused
    assert ("USER#u1", "TEMPLATE#acme-16x9") not in org.ddb.items and ("USER#u1", "TEMPLATE#Mine") in org.ddb.items
    assert org.s3.downloads == []


def test_an_org_template_can_be_hidden(org):
    assert _call(org, org.hide_template, body={"name": "acme-16x9", "hidden": True})["hidden"] == ["acme-16x9"]
    [acme] = [t for t in _call(org, org.list_templates)["templates"] if t["name"] == "acme-16x9"]
    assert acme["hidden"] is True


def test_uncached_templates_are_analysed_one_file_at_a_time_within_a_budget(api, tmp_path, monkeypatch):
    pptx = _TEMPLATE.read_bytes()
    seed_org_pack(api.s3, RESOURCE, tmp_path, {"templates/acme-a.pptx": pptx, "templates/acme-b.pptx": pptx})
    from sdpm.engine import analyzer

    real, on_disk = analyzer.analyze_template, []

    def analyse(path):
        on_disk.append(sorted(p.name for p in Path(path).parent.iterdir()))
        return real(path)

    monkeypatch.setattr(analyzer, "analyze_template", analyse)
    # Every uncached template is analysed, each file removed before the next is downloaded.
    names = [t["name"] for t in _call(api, api.list_templates)["templates"] if t["layout_count"] > 0]
    assert len(names) == len(on_disk) == 5
    assert all(len(files) == 1 for files in on_disk)

    # With the budget spent after one analysis, each listing analyses one more.
    for key in [k for k in api.ddb.items if k[0].startswith(("TEMPLATE#", "ORG_TEMPLATE#"))]:
        del api.ddb.items[key]
    monkeypatch.setattr(api, "TEMPLATE_ANALYSIS_BUDGET", 0.0)
    counts = [sum(t["layout_count"] > 0 for t in _call(api, api.list_templates)["templates"]) for _ in range(5)]
    assert counts == [1, 2, 3, 4, 5]


@pytest.fixture()
def unreadable(api, tmp_path, monkeypatch):
    """The test pack in the resource bucket, its marker unreadable in this container."""
    seed_org_pack(api.s3, RESOURCE, tmp_path)
    head_object = api.s3.head_object

    def broken(Bucket, Key, **kwargs):
        if Key == "org/version.json":
            raise _s3_error("InternalError", 500, "HeadObject")
        return head_object(Bucket=Bucket, Key=Key, **kwargs)

    monkeypatch.setattr(api.s3, "head_object", broken)
    return api


def test_a_user_item_is_not_named_while_the_organisations_names_are_unknown(unreadable):
    api = unreadable
    unavailable = ({"error": "The organisation pack could not be read; retry."}, 503)
    assert _call(api, api.save_user_style, body={"name": "acme-standard", "html": "<title>A</title>"}) == unavailable
    assert _call(api, api.rename_user_style, "mine", body={"newName": "acme-standard"}) == unavailable
    assert _call(api, api.presign_template_upload, body={"name": "acme-16x9"}) == unavailable
    assert "user-styles/u1/acme-standard.html" not in api.s3.buckets[BUCKET]
    # Listings go on without the organisation's layer.
    assert "acme-standard" not in [s["name"] for s in _call(api, api.list_styles)["styles"]]
