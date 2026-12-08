# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""A repeated random id never replaces what another deck or review already wrote.

The id generators are forced to repeat, and the fakes honour the same conditions as
DynamoDB (``attribute_not_exists``) and S3 (``If-None-Match: *``), so nothing reaches AWS.
"""

from __future__ import annotations

import json
import types
import uuid

import pytest
from botocore.exceptions import ClientError

from shared.review import older_review_files
from storage.aws import AwsStorage
from tools import deck as deck_mod
from tools import init as init_mod

_TAKEN = uuid.UUID("aaaaaaaa-0000-4000-8000-000000000000")
_FRESH = uuid.UUID("bbbbbbbb-0000-4000-8000-000000000000")


class _Table:
    """DynamoDB table stand-in for put_item with ``attribute_not_exists(SK)``."""

    def __init__(self) -> None:
        self.items: dict[tuple[str, str], dict] = {}

    def put_item(self, Item: dict, ConditionExpression: str = "") -> None:
        key = (Item["PK"], Item["SK"])
        if ConditionExpression == "attribute_not_exists(SK)" and key in self.items:
            raise ClientError({"Error": {"Code": "ConditionalCheckFailedException"}}, "PutItem")
        assert ConditionExpression in ("", "attribute_not_exists(SK)")
        self.items[key] = dict(Item)


class _S3:
    """S3 stand-in for put_object with ``IfNoneMatch="*"``."""

    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}

    def put_object(self, Bucket: str, Key: str, Body: bytes, IfNoneMatch: str = "", **_: object) -> None:
        if IfNoneMatch == "*" and Key in self.objects:
            raise ClientError(
                {"Error": {"Code": "PreconditionFailed"}, "ResponseMetadata": {"HTTPStatusCode": 412}}, "PutObject",
            )
        self.objects[Key] = Body

    def delete_objects(self, Bucket: str, Delete: dict) -> None:
        for obj in Delete["Objects"]:
            self.objects.pop(obj["Key"], None)


def _ids(monkeypatch, *values: uuid.UUID) -> None:
    drawn = iter(values)
    monkeypatch.setattr(deck_mod, "uuid", types.SimpleNamespace(uuid4=lambda: next(drawn)))


@pytest.fixture()
def aws():
    table, s3 = _Table(), _S3()
    return table, s3, AwsStorage(table, s3, "pptx", "resource")


def _init(storage: AwsStorage, user: str) -> str:
    return init_mod.init_deck_workspace(name=f"{user}'s deck", user_id=user, storage=storage)["deckId"]


def test_repeated_id_for_the_same_owner_keeps_the_first_deck(monkeypatch, aws):
    table, _, storage = aws
    _ids(monkeypatch, _TAKEN, _TAKEN, _FRESH)
    first = _init(storage, "u1")
    second = _init(storage, "u1")
    assert (first, second) == ("aaaaaaaa", "bbbbbbbb")
    assert table.items[("USER#u1", "DECK#aaaaaaaa")]["name"] == "u1's deck"
    assert len(table.items) == 2


def test_repeated_id_for_another_owner_does_not_share_the_files(monkeypatch, aws):
    table, s3, storage = aws
    _ids(monkeypatch, _TAKEN, _TAKEN, _FRESH)
    assert _init(storage, "u1") == "aaaaaaaa"
    s3.objects["decks/aaaaaaaa/deck.json"] = b'{"theirs": true}'
    assert _init(storage, "u2") == "bbbbbbbb"
    assert s3.objects["decks/aaaaaaaa/deck.json"] == b'{"theirs": true}'
    assert ("USER#u2", "DECK#aaaaaaaa") not in table.items
    assert "decks/bbbbbbbb/deck.json" in s3.objects


def test_owner_record_without_deck_json_takes_back_the_claim(monkeypatch, aws):
    table, s3, storage = aws
    table.items[("USER#u1", "DECK#aaaaaaaa")] = {"PK": "USER#u1", "SK": "DECK#aaaaaaaa", "name": "old"}
    _ids(monkeypatch, _TAKEN, _FRESH)
    assert _init(storage, "u1") == "bbbbbbbb"
    assert table.items[("USER#u1", "DECK#aaaaaaaa")]["name"] == "old"
    assert "decks/aaaaaaaa/deck.json" not in s3.objects


def test_create_deck_gives_up_when_every_id_is_taken(monkeypatch, aws):
    table, _, storage = aws
    _ids(monkeypatch, *[_TAKEN] * (deck_mod.DECK_ID_ATTEMPTS + 1))
    _init(storage, "u1")
    with pytest.raises(RuntimeError):
        _init(storage, "u1")
    assert len(table.items) == 1


def test_put_deck_json_overwrites_unless_if_absent(aws):
    _, s3, storage = aws
    assert storage.put_deck_json("d1", {"a": 1}) is True
    assert storage.put_deck_json("d1", {"a": 2}) is True
    assert storage.put_deck_json("d1", {"a": 3}, if_absent=True) is False
    assert json.loads(s3.objects["decks/d1/deck.json"]) == {"a": 2}


def test_older_review_files_keeps_newer_ids_only():
    names = [
        "20261101-100000-ffff.json",  # older second
        "20261101-102000-aaaa.json",  # same second, sorts before
        "20261101-102000-cccc.json",  # self
        "20261101-102000-dddd.json",  # same second, sorts after
        "20261101-110000-0000.json",  # newer second
        "notes.txt",
        "20261101-120000-0000.txt",
    ]
    assert older_review_files(names, "20261101-102000-cccc") == [
        "20261101-100000-ffff.json", "20261101-102000-aaaa.json", "notes.txt", "20261101-120000-0000.txt",
    ]
