# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
# ruff: noqa: F811 — the imported fixtures are parameters of every test
"""Overlapping writes to the user library (styles, pins, guides, templates).

Each test runs a second request inside a step of the first, at the point where the
two used to overwrite each other, and checks that no acknowledged write is lost and
that nothing deleted comes back. The loser of a race answers 409.
"""

from test_api_html_routes import BUCKET, index  # noqa: F401 — index is a fixture
from test_api_styles_templates import _call, api  # noqa: F401 — api is a fixture
from user_library_fakes import style_html


def _once(obj, method, when, then):
    """Run ``then()`` once, just before the first call of ``obj.method`` that ``when`` accepts."""
    original = getattr(obj, method)
    fired = []

    def wrapped(*args, **kwargs):
        if not fired and when(*args, **kwargs):
            fired.append(True)
            then()
        return original(*args, **kwargs)

    setattr(obj, method, wrapped)


def _styles(api):
    return {k.removeprefix("user-styles/u1/"): v for k, v in api.s3.buckets[BUCKET].items()
            if k.startswith("user-styles/u1/")}


# --- styles ------------------------------------------------------------------


def test_a_save_during_a_rename_is_kept(api):
    _once(api.s3, "put_object", lambda **kw: kw["Key"].endswith("/renamed.html"),
          lambda: _call(api, api.save_user_style, body={"name": "mine", "html": "<title>Edited</title>"}))

    result = _call(api, api.rename_user_style, "mine", body={"newName": "renamed"})

    assert result[1] == 409
    assert _styles(api)["mine.html"] == b"<title>Edited</title>"
    assert "renamed.html" not in _styles(api)


def test_two_renames_onto_one_name_keep_both_styles(api):
    _once(api.s3, "put_object", lambda **kw: kw["Key"].endswith("/gamma.html"),
          lambda: _call(api, api.rename_user_style, "report", body={"newName": "gamma"}))

    result = _call(api, api.rename_user_style, "mine", body={"newName": "gamma"})

    assert result[1] == 409
    styles = _styles(api)
    assert styles["mine.html"] == style_html("Mine")
    assert styles["gamma.html"] == style_html("My report")


def test_two_renames_of_one_style_leave_one_copy(api):
    _once(api.s3, "put_object", lambda **kw: kw["Key"].endswith("/first.html"),
          lambda: _call(api, api.rename_user_style, "mine", body={"newName": "second"}))

    assert _call(api, api.rename_user_style, "mine", body={"newName": "first"})[1] == 409
    assert set(_styles(api)) == {"report.html", "second.html"}


def _pins(api):
    return api.ddb.items[("USER#u1", "STYLE_PINS")]["pinned_styles"]


def _on_pin_write(api, then):
    _once(api.ddb, "put_item", lambda **kw: kw["Item"]["SK"] == "STYLE_PINS", then)


def test_overlapping_pins_both_persist(api):
    _call(api, api.pin_style, body={"name": "report", "pinned": True})
    _on_pin_write(api, lambda: _call(api, api.pin_style, body={"name": "hub", "pinned": True}))

    assert _call(api, api.pin_style, body={"name": "minimal", "pinned": True})["pinned_styles"] == [
        "report", "hub", "minimal",
    ]
    assert _pins(api) == ["report", "hub", "minimal"]


def test_first_pins_of_a_user_both_persist(api):
    _on_pin_write(api, lambda: _call(api, api.pin_style, body={"name": "hub", "pinned": True}))
    _call(api, api.pin_style, body={"name": "minimal", "pinned": True})
    assert _pins(api) == ["hub", "minimal"]


def test_a_style_delete_and_a_pin_both_land(api):
    _call(api, api.pin_style, body={"name": "mine", "pinned": True})
    _on_pin_write(api, lambda: _call(api, api.pin_style, body={"name": "hub", "pinned": True}))

    assert _call(api, api.delete_user_style, "mine") == {"deleted": "mine"}
    assert _pins(api) == ["hub"]


def test_pins_give_up_with_409_when_they_keep_losing(api, monkeypatch):
    _call(api, api.pin_style, body={"name": "report", "pinned": True})
    original = api.ddb.put_item

    def always_raced(**kw):
        if kw["Item"]["SK"] == "STYLE_PINS":
            api.ddb.items[("USER#u1", "STYLE_PINS")]["version"] += 1
        return original(**kw)

    monkeypatch.setattr(api.ddb, "put_item", always_raced)
    assert _call(api, api.pin_style, body={"name": "hub", "pinned": True})[1] == 409


# --- guides ------------------------------------------------------------------


def test_two_guide_renames_onto_one_name_keep_both(api):
    api.s3.buckets[BUCKET]["user-guides/u1/a.md"] = b"A"
    api.s3.buckets[BUCKET]["user-guides/u1/b.md"] = b"B"
    _once(api.s3, "put_object", lambda **kw: kw["Key"].endswith("/c.md"),
          lambda: _call(api, api.rename_user_guide, "b", body={"newName": "c"}))

    assert _call(api, api.rename_user_guide, "a", body={"newName": "c"})[1] == 409
    assert api.s3.buckets[BUCKET]["user-guides/u1/a.md"] == b"A"
    assert api.s3.buckets[BUCKET]["user-guides/u1/c.md"] == b"B"


# --- templates ---------------------------------------------------------------


def _template(api, name, description="d"):
    api.s3.buckets[BUCKET][f"user-templates/u1/{name}.pptx"] = name.encode()
    api.ddb.put_item(Item={"PK": "USER#u1", "SK": f"TEMPLATE#{name}", "name": name,
                           "s3Key": f"user-templates/u1/{name}.pptx", "description": description})


def _templates(api):
    items = {sk.removeprefix("TEMPLATE#"): item for (pk, sk), item in api.ddb.items.items()
             if pk == "USER#u1" and sk.startswith("TEMPLATE#")}
    objects = {k.removeprefix("user-templates/u1/") for k in api.s3.buckets[BUCKET] if k.startswith("user-templates/u1/")}
    return items, objects


def _on_copy(api, then):
    _once(api.s3, "copy_object", lambda **kw: True, then)


def test_two_renames_of_one_template_leave_one(api):
    _template(api, "Alpha")
    _on_copy(api, lambda: _call(api, api.patch_user_template, "Alpha", body={"newName": "Charlie"}))

    assert _call(api, api.patch_user_template, "Alpha", body={"newName": "Bravo"})[1] == 409
    items, objects = _templates(api)
    assert set(items) == {"Charlie"} and objects == {"Charlie.pptx"}
    assert items["Charlie"]["s3Key"] == "user-templates/u1/Charlie.pptx"


def test_a_description_during_a_rename_moves_with_it(api):
    _template(api, "Brand", "old")
    _on_copy(api, lambda: _call(api, api.patch_user_template, "Brand", body={"description": "new"}))

    assert _call(api, api.patch_user_template, "Brand", body={"newName": "Brand2"}) == {
        "renamed": {"from": "Brand", "to": "Brand2"},
    }
    items, _ = _templates(api)
    assert set(items) == {"Brand2"} and items["Brand2"]["description"] == "new"


def test_a_description_after_a_rename_does_not_bring_the_old_name_back(api):
    _template(api, "A")
    original = api.ddb.update_item

    def rename_first(**kw):
        api.ddb.update_item = original
        _call(api, api.patch_user_template, "A", body={"newName": "B"})
        return original(**kw)

    api.ddb.update_item = rename_first
    assert _call(api, api.patch_user_template, "A", body={"description": "late"})[1] == 404
    items, _ = _templates(api)
    assert set(items) == {"B"} and items["B"]["description"] == "d"


def test_template_records_go_before_their_files(api):
    """A build that finds the record also finds the file."""
    _template(api, "Mine")
    _template(api, "Gone")
    seen = []
    original = api.s3.delete_object

    def delete(**kw):
        name = kw["Key"].removeprefix("user-templates/u1/").removesuffix(".pptx")
        seen.append((name, ("USER#u1", f"TEMPLATE#{name}") in api.ddb.items))
        return original(**kw)

    api.s3.delete_object = delete
    _call(api, api.patch_user_template, "Mine", body={"newName": "Ours"})
    _call(api, api.delete_user_template, "Gone")
    assert seen == [("Mine", False), ("Gone", False)]


def test_a_template_deleted_during_its_rename_stays_deleted(api):
    _template(api, "Alpha")
    _on_copy(api, lambda: _call(api, api.delete_user_template, "Alpha"))

    assert _call(api, api.patch_user_template, "Alpha", body={"newName": "Bravo"})[1] == 409
    assert _templates(api) == ({}, set())


def test_a_rename_onto_a_name_taken_meanwhile_is_refused(api):
    _template(api, "Alpha")
    _once(api.ddb, "put_item", lambda **kw: kw["Item"]["SK"] == "TEMPLATE#Bravo",
          lambda: _template(api, "Bravo", "theirs"))

    assert _call(api, api.patch_user_template, "Alpha", body={"newName": "Bravo"})[1] == 409
    items, objects = _templates(api)
    assert items["Bravo"]["description"] == "theirs" and objects == {"Alpha.pptx", "Bravo.pptx"}
    assert api.s3.buckets[BUCKET]["user-templates/u1/Bravo.pptx"] == b"Bravo"
