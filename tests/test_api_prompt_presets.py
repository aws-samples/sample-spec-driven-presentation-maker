# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Route-level tests for the prompt preset endpoints of api/index.py.

Same harness as tests/test_api_guides.py: routes are called directly with the in-memory
S3 client from tests/user_library_fakes.py. A preset is one JSON object under
user-prompts/{user_id}/{id}.json, the id a server-made uuid4 hex.
"""

import json
import re

import pytest

from test_api_html_routes import BUCKET, _Event, index  # noqa: F401 — index is a fixture
from user_library_fakes import FakeS3, FakeTable

MINE = "a" * 32
THEIRS = "b" * 32


def _stored(title: str, body: str = "Body", description: str = "") -> bytes:
    return json.dumps({"title": title, "description": description, "body": body}, ensure_ascii=False).encode()


class _JsonEvent(_Event):
    def __init__(self, user_id: str, body=None):
        super().__init__(user_id)
        self.json_body = {} if body is None else body


@pytest.fixture()
def api(index, monkeypatch):  # noqa: F811
    s3 = FakeS3({BUCKET: {
        f"user-prompts/u1/{MINE}.json": _stored("Weekly report", "Ten slides."),
        f"user-prompts/u2/{THEIRS}.json": _stored("Theirs"),
    }})
    monkeypatch.setattr(index, "s3_client", s3)
    monkeypatch.setattr(index, "table", FakeTable())
    index.app.current_event = _JsonEvent("u1")
    index.s3 = s3
    return index


def call(api, fn, *args, user="u1", body=None):
    api.app.current_event = _JsonEvent(user, body)
    return fn(*args)


def preset(**fields) -> dict:
    return {"title": "Board update", "description": "For the board", "body": "Five slides.", **fields}


def _objects(api, user="u1") -> dict[str, bytes]:
    prefix = f"user-prompts/{user}/"
    return {k.removeprefix(prefix): v for k, v in api.s3.buckets[BUCKET].items() if k.startswith(prefix)}


class TestList:
    def test_only_the_callers_own_presets_are_listed(self, api):
        assert call(api, api.list_prompt_presets) == {"prompts": [
            {"id": MINE, "title": "Weekly report", "description": "", "body": "Ten slides."},
        ]}

    def test_unreadable_and_misnamed_objects_are_left_out(self, api):
        bucket = api.s3.buckets[BUCKET]
        bucket[f"user-prompts/u1/{'c' * 32}.json"] = b"not json"
        bucket[f"user-prompts/u1/{'d' * 32}.json"] = b'["a list"]'
        bucket[f"user-prompts/u1/{'e' * 32}.json"] = b'{"title": "T", "description": "", "body": 3}'
        bucket["user-prompts/u1/notes.json"] = _stored("Misnamed")
        bucket[f"user-prompts/u1/{'F' * 32}.json"] = _stored("Uppercase")
        bucket[f"user-prompts/u1/{'0' * 32}.txt"] = _stored("Wrong suffix")
        assert [p["id"] for p in call(api, api.list_prompt_presets)["prompts"]] == [MINE]

    def test_presets_come_back_in_key_order(self, api):
        api.s3.buckets[BUCKET][f"user-prompts/u1/{'0' * 32}.json"] = _stored("Zeta")
        assert [p["title"] for p in call(api, api.list_prompt_presets)["prompts"]] == ["Zeta", "Weekly report"]


class TestCreate:
    def test_a_preset_is_written_as_json_without_its_id(self, api):
        result = call(api, api.create_prompt_preset, body=preset(title="週次報告", body="結論を先に。"))
        prompt_id = result["prompt"]["id"]
        assert re.fullmatch(r"[0-9a-f]{32}", prompt_id)
        assert result == {"prompt": {"id": prompt_id, "title": "週次報告", "description": "For the board",
                                     "body": "結論を先に。"}}
        raw = _objects(api)[f"{prompt_id}.json"]
        assert "週次報告".encode() in raw  # UTF-8, not \\u escapes
        assert json.loads(raw.decode("utf-8")) == {"title": "週次報告", "description": "For the board",
                                                   "body": "結論を先に。"}

    def test_title_and_description_are_trimmed_and_the_body_kept(self, api):
        result = call(api, api.create_prompt_preset, body=preset(title="  Board  ", description=" d ", body=" b \n"))
        assert result["prompt"]["title"] == "Board"
        assert result["prompt"]["description"] == "d"
        assert result["prompt"]["body"] == " b \n"

    def test_a_missing_description_counts_as_empty(self, api):
        result = call(api, api.create_prompt_preset, body={"title": "T", "body": "B"})
        assert result["prompt"]["description"] == ""

    def test_the_fiftieth_is_accepted_and_the_fifty_first_refused(self, api):
        for n in range(1, 49):
            api.s3.buckets[BUCKET][f"user-prompts/u1/{n:032x}.json"] = _stored(f"P{n}")
        assert "prompt" in call(api, api.create_prompt_preset, body=preset())
        assert call(api, api.create_prompt_preset, body=preset()) == ({"error": "You can save up to 50 prompts"}, 400)
        assert len(_objects(api)) == 50

    def test_an_id_collision_is_409(self, api, monkeypatch):
        monkeypatch.setattr(api.prompt_presets, "new_prompt_id", lambda: MINE)
        assert call(api, api.create_prompt_preset, body=preset()) == ({"error": "Could not allocate a prompt id"}, 409)
        assert json.loads(_objects(api)[f"{MINE}.json"])["title"] == "Weekly report"


_INVALID = [
    pytest.param(["not", "an", "object"], "body must be an object", id="non-object"),
    pytest.param(preset(title=3), "must be strings", id="non-string-title"),
    pytest.param(preset(description=None), "must be strings", id="non-string-description"),
    pytest.param(preset(title="   "), "title is required", id="empty-title"),
    pytest.param({"body": "B"}, "title is required", id="missing-title"),
    pytest.param(preset(body=" \n\t "), "body is required", id="blank-body"),
    pytest.param(preset(title="あ" * 100 + "😀"), "title is longer than 100 characters", id="title-101"),
    pytest.param(preset(description="説" * 300 + "😀"), "description is longer than 300 characters",
                 id="description-301"),
    pytest.param(preset(body="本" * 5000 + "😀"), "body is longer than 5000 characters", id="body-5001"),
    pytest.param(preset(body="a\0b"), "must not contain NUL characters", id="nul-body"),
    pytest.param(preset(title="a\0"), "must not contain NUL characters", id="nul-title"),
]


class TestValidation:
    @pytest.mark.parametrize("body, message", _INVALID)
    def test_create_refuses(self, api, body, message):
        result = call(api, api.create_prompt_preset, body=body)
        assert result[1] == 400 and message in result[0]["error"]
        assert list(_objects(api)) == [f"{MINE}.json"]

    @pytest.mark.parametrize("body, message", _INVALID)
    def test_update_refuses(self, api, body, message):
        result = call(api, api.update_prompt_preset, MINE, body=body)
        assert result[1] == 400 and message in result[0]["error"]
        assert json.loads(_objects(api)[f"{MINE}.json"])["title"] == "Weekly report"

    def test_each_limit_is_inclusive_with_emoji_as_one_character(self, api):
        body = preset(title="😀" * 100, description="😀" * 300, body="😀" * 5000)
        assert call(api, api.create_prompt_preset, body=body)["prompt"]["title"] == "😀" * 100


class TestUpdate:
    def test_a_rename_keeps_the_key(self, api):
        result = call(api, api.update_prompt_preset, MINE, body=preset(title=" Monthly report "))
        assert result == {"prompt": {"id": MINE, "title": "Monthly report", "description": "For the board",
                                     "body": "Five slides."}}
        assert list(_objects(api)) == [f"{MINE}.json"]
        assert json.loads(_objects(api)[f"{MINE}.json"])["title"] == "Monthly report"

    def test_a_missing_preset_is_404_and_not_created(self, api):
        result = call(api, api.update_prompt_preset, "c" * 32, body=preset())
        assert result == ({"error": f"Prompt not found: {'c' * 32}"}, 404)
        assert f"{'c' * 32}.json" not in _objects(api)

    def test_another_users_preset_is_404(self, api):
        assert call(api, api.update_prompt_preset, THEIRS, body=preset())[1] == 404
        assert json.loads(_objects(api, "u2")[f"{THEIRS}.json"])["title"] == "Theirs"


_BAD_IDS = ["../x", "a" * 31, "A" * 32, "a" * 33, f"{'a' * 31}/"]


class TestIds:
    @pytest.mark.parametrize("prompt_id", _BAD_IDS)
    def test_update_with_a_bad_id_is_400(self, api, prompt_id):
        assert call(api, api.update_prompt_preset, prompt_id, body=preset()) == (
            {"error": f"Invalid prompt id: {prompt_id}"}, 400)

    @pytest.mark.parametrize("prompt_id", _BAD_IDS)
    def test_delete_with_a_bad_id_is_400(self, api, prompt_id):
        assert call(api, api.delete_prompt_preset, prompt_id) == ({"error": f"Invalid prompt id: {prompt_id}"}, 400)


class TestDelete:
    def test_a_preset_is_deleted(self, api):
        assert call(api, api.delete_prompt_preset, MINE) == {"deleted": MINE}
        assert _objects(api) == {}

    def test_a_missing_preset_is_404(self, api):
        assert call(api, api.delete_prompt_preset, "c" * 32) == ({"error": f"Prompt not found: {'c' * 32}"}, 404)

    def test_another_users_preset_is_404_and_kept(self, api):
        assert call(api, api.delete_prompt_preset, THEIRS)[1] == 404
        assert f"{THEIRS}.json" in _objects(api, "u2")
