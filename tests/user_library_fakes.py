# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""In-memory S3 client and DynamoDB Table doubles for the user-library tests.

Only the calls shared/user_library.py, api/index.py's style / template routes and
AwsStorage make are implemented. Reads return copies, as boto3 does, so a caller
that mutates a returned list cannot change the stored item behind the table's back.
"""

import copy
import hashlib
import io
import re
from pathlib import Path

from botocore.exceptions import ClientError


def _s3_error(code: str, status: int, op: str) -> ClientError:
    return ClientError({"Error": {"Code": code}, "ResponseMetadata": {"HTTPStatusCode": status}}, op)


def _condition_failed(op: str) -> ClientError:
    return ClientError({"Error": {"Code": "ConditionalCheckFailedException"}}, op)


def _holds(item: dict | None, expression: str | None, names: dict | None, values: dict | None) -> bool:
    """The few DynamoDB condition shapes the code under test writes, joined by OR."""
    if not expression:
        return True
    for term in expression.split(" OR "):
        term = term.strip()
        if m := re.fullmatch(r"attribute_(not_)?exists\((#?\w+)\)", term):
            attr = (names or {}).get(m[2], m[2])
            if (item is not None and attr in item) != bool(m[1]):
                return True
        elif m := re.fullmatch(r"(#?\w+) = (:\w+)", term):
            attr = (names or {}).get(m[1], m[1])
            if item is not None and item.get(attr) == values[m[2]]:
                return True
        else:
            raise AssertionError(f"condition not modelled: {term}")
    return False


class FakeS3:
    """Buckets as ``{bucket: {key: bytes}}``; ETags as ``{(bucket, key): etag}``."""

    def __init__(self, buckets: dict[str, dict[str, bytes]] | None = None, etags: dict | None = None):
        self.buckets = {name: dict(objects) for name, objects in (buckets or {}).items()}
        self.etags = dict(etags or {})
        self.downloads: list[tuple[str, str, str]] = []

    def _bucket(self, name: str) -> dict[str, bytes]:
        return self.buckets.setdefault(name, {})

    def _contents(self, bucket: str, prefix: str) -> list[dict]:
        return [
            {"Key": key, "ETag": self.etags.get((bucket, key), '"etag"')}
            for key in sorted(self._bucket(bucket))
            if key.startswith(prefix)
        ]

    def list_objects_v2(self, Bucket, Prefix):
        return {"Contents": self._contents(Bucket, Prefix)}

    def get_paginator(self, operation):
        assert operation == "list_objects_v2"
        return self

    def paginate(self, Bucket, Prefix):
        yield {"Contents": self._contents(Bucket, Prefix)}

    def _etag(self, bucket: str, key: str) -> str:
        return self.etags.get((bucket, key)) or f'"{hashlib.md5(self._bucket(bucket)[key], usedforsecurity=False).hexdigest()}"'

    def get_object(self, Bucket, Key):
        if Key not in self._bucket(Bucket):
            raise KeyError(Key)
        return {"Body": io.BytesIO(self._bucket(Bucket)[Key]), "ETag": self._etag(Bucket, Key)}

    def head_object(self, Bucket, Key, **kwargs):
        if Key not in self._bucket(Bucket):
            raise KeyError(Key)
        return {"ETag": self._etag(Bucket, Key)}

    def put_object(self, Bucket, Key, Body, IfNoneMatch=None, IfMatch=None, **kwargs):
        if IfNoneMatch == "*" and Key in self._bucket(Bucket):
            raise _s3_error("PreconditionFailed", 412, "PutObject")
        if IfMatch is not None:
            if Key not in self._bucket(Bucket):
                raise _s3_error("NoSuchKey", 404, "PutObject")
            if self._etag(Bucket, Key) != IfMatch:
                raise _s3_error("PreconditionFailed", 412, "PutObject")
        self._bucket(Bucket)[Key] = Body if isinstance(Body, bytes) else Body.encode("utf-8")
        self.etags.pop((Bucket, Key), None)
        return {"ETag": self._etag(Bucket, Key)}

    def delete_object(self, Bucket, Key, IfMatch=None):
        if IfMatch is not None:
            if Key not in self._bucket(Bucket):
                raise _s3_error("NoSuchKey", 404, "DeleteObject")
            if self._etag(Bucket, Key) != IfMatch:
                raise _s3_error("PreconditionFailed", 412, "DeleteObject")
        self._bucket(Bucket).pop(Key, None)

    def copy_object(self, Bucket, CopySource, Key):
        if CopySource["Key"] not in self._bucket(CopySource["Bucket"]):
            raise _s3_error("NoSuchKey", 404, "CopyObject")
        self._bucket(Bucket)[Key] = self._bucket(CopySource["Bucket"])[CopySource["Key"]]

    def download_file(self, Bucket, Key, Filename):
        self.downloads.append((Bucket, Key, Filename))
        Path(Filename).write_bytes(self._bucket(Bucket)[Key])

    def generate_presigned_url(self, op, Params, ExpiresIn):
        return f"https://s3.example/{Params['Bucket']}/{Params['Key']}?op={op}"


class _Meta:
    def __init__(self, table: "FakeTable"):
        self.client = self
        self._table = table

    def batch_get_item(self, RequestItems):
        self._table.batch_requests.append(copy.deepcopy(RequestItems))
        keys = RequestItems[self._table.name]["Keys"]
        found = [copy.deepcopy(self._table.items[(k["PK"], k["SK"])]) for k in keys if (k["PK"], k["SK"]) in self._table.items]
        return {"Responses": {self._table.name: found}}


class FakeTable:
    """DynamoDB Table double keyed by (PK, SK)."""

    name = "sdpm-test"

    def __init__(self, items: list[dict] | None = None):
        self.items: dict[tuple[str, str], dict] = {}
        self.batch_requests: list[dict] = []
        self.queries: list[dict] = []
        self.meta = _Meta(self)
        for item in items or []:
            self.put_item(Item=item)

    def get_item(self, Key, **kwargs):
        item = self.items.get((Key["PK"], Key["SK"]))
        return {"Item": copy.deepcopy(item)} if item is not None else {}

    def put_item(self, Item, ConditionExpression=None, ExpressionAttributeNames=None, ExpressionAttributeValues=None):
        key = (Item["PK"], Item["SK"])
        if not _holds(self.items.get(key), ConditionExpression, ExpressionAttributeNames, ExpressionAttributeValues):
            raise _condition_failed("PutItem")
        self.items[key] = copy.deepcopy(Item)

    def delete_item(self, Key, ConditionExpression=None, ReturnValues=None):
        key = (Key["PK"], Key["SK"])
        if not _holds(self.items.get(key), ConditionExpression, None, None):
            raise _condition_failed("DeleteItem")
        old = self.items.pop(key, None)
        return {"Attributes": copy.deepcopy(old)} if ReturnValues == "ALL_OLD" and old is not None else {}

    def update_item(self, Key, UpdateExpression, ExpressionAttributeValues, ExpressionAttributeNames=None,
                    ConditionExpression=None):
        key = (Key["PK"], Key["SK"])
        if not _holds(self.items.get(key), ConditionExpression, ExpressionAttributeNames, ExpressionAttributeValues):
            raise _condition_failed("UpdateItem")
        item = self.items.setdefault(key, dict(Key))  # UpdateItem upserts, as DynamoDB does
        for name, value in re.findall(r"(#?\w+) = (:\w+)", UpdateExpression):
            attr = (ExpressionAttributeNames or {}).get(name, name)
            item[attr] = ExpressionAttributeValues[value]

    def query(self, KeyConditionExpression, ExpressionAttributeValues, **kwargs):
        assert KeyConditionExpression == "PK = :pk AND begins_with(SK, :prefix)"
        self.queries.append(dict(ExpressionAttributeValues))
        pk, prefix = ExpressionAttributeValues[":pk"], ExpressionAttributeValues[":prefix"]
        return {
            "Items": [
                copy.deepcopy(item)
                for (item_pk, item_sk), item in sorted(self.items.items())
                if item_pk == pk and item_sk.startswith(prefix)
            ]
        }


def style_html(title: str) -> bytes:
    return f"<html><head><title> {title} </title></head><body></body></html>".encode()
