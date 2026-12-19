# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""In-memory S3 client and DynamoDB Table doubles for the user-library tests.

Only the calls shared/user_library.py, shared/user_assets.py, api/index.py's style /
template / asset routes and AwsStorage make are implemented. Reads return copies, as boto3 does, so a caller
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


class _NoSuchKey(ClientError, KeyError):
    """What boto3 raises for a missing object; also a KeyError, as these fakes raised before."""

    def __init__(self, op: str):
        ClientError.__init__(self, {"Error": {"Code": "NoSuchKey"}, "ResponseMetadata": {"HTTPStatusCode": 404}}, op)

    __str__ = ClientError.__str__


def _condition_failed(op: str) -> ClientError:
    return ClientError({"Error": {"Code": "ConditionalCheckFailedException"}}, op)


def _term_holds(item: dict | None, term: str, names: dict | None, values: dict | None) -> bool:
    if m := re.fullmatch(r"attribute_(not_)?exists\((#?\w+)\)", term):
        attr = (names or {}).get(m[2], m[2])
        return (item is not None and attr in item) != bool(m[1])
    if m := re.fullmatch(r"(#?\w+) = (:\w+)", term):
        attr = (names or {}).get(m[1], m[1])
        return item is not None and item.get(attr) == values[m[2]]
    raise AssertionError(f"condition not modelled: {term}")


def _holds(item: dict | None, expression: str | None, names: dict | None, values: dict | None) -> bool:
    """The few DynamoDB condition shapes the code under test writes, joined by OR of ANDs."""
    if not expression:
        return True
    return any(
        all(_term_holds(item, term.strip(), names, values) for term in group.split(" AND "))
        for group in expression.split(" OR ")
    )


class FakeS3:
    """Buckets as ``{bucket: {key: bytes}}``; ETags as ``{(bucket, key): etag}``."""

    def __init__(self, buckets: dict[str, dict[str, bytes]] | None = None, etags: dict | None = None):
        self.buckets = {name: dict(objects) for name, objects in (buckets or {}).items()}
        self.etags = dict(etags or {})
        self.downloads: list[tuple[str, str, str]] = []
        self.presigned: list[tuple[str, dict, int]] = []

    def _bucket(self, name: str) -> dict[str, bytes]:
        return self.buckets.setdefault(name, {})

    def _contents(self, bucket: str, prefix: str) -> list[dict]:
        return [
            {"Key": key, "ETag": self.etags.get((bucket, key), '"etag"'), "Size": len(self._bucket(bucket)[key])}
            for key in sorted(self._bucket(bucket))
            if key.startswith(prefix)
        ]

    def _listing(self, bucket: str, prefix: str, delimiter: str | None) -> dict:
        if not delimiter:
            return {"Contents": self._contents(bucket, prefix)}
        contents, prefixes = [], []
        for obj in self._contents(bucket, prefix):
            rest = obj["Key"][len(prefix):]
            if delimiter in rest:
                common = prefix + rest.split(delimiter, 1)[0] + delimiter
                if common not in prefixes:
                    prefixes.append(common)
            else:
                contents.append(obj)
        return {"Contents": contents, "CommonPrefixes": [{"Prefix": p} for p in prefixes]}

    def list_objects_v2(self, Bucket, Prefix, Delimiter=None):
        return self._listing(Bucket, Prefix, Delimiter)

    def get_paginator(self, operation):
        assert operation == "list_objects_v2"
        return self

    def paginate(self, Bucket, Prefix, Delimiter=None):
        yield self._listing(Bucket, Prefix, Delimiter)

    def _etag(self, bucket: str, key: str) -> str:
        return self.etags.get((bucket, key)) or f'"{hashlib.md5(self._bucket(bucket)[key], usedforsecurity=False).hexdigest()}"'

    def get_object(self, Bucket, Key):
        if Key not in self._bucket(Bucket):
            raise _NoSuchKey("GetObject")
        body = self._bucket(Bucket)[Key]
        return {"Body": io.BytesIO(body), "ETag": self._etag(Bucket, Key), "ContentLength": len(body)}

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
        self.presigned.append((op, dict(Params), ExpiresIn))
        return f"https://s3.example/{Params['Bucket']}/{Params['Key']}?op={op}"


class _Meta:
    def __init__(self, table: "FakeTable"):
        self.client = self
        self._table = table

    def batch_get_item(self, RequestItems):
        self._table.batch_requests.append(copy.deepcopy(RequestItems))
        keys = RequestItems[self._table.name]["Keys"]
        if self._table.unprocessed_rounds > 0:
            # Throttled: DynamoDB hands every key back unprocessed.
            self._table.unprocessed_rounds -= 1
            return {"Responses": {self._table.name: []},
                    "UnprocessedKeys": {self._table.name: {"Keys": copy.deepcopy(keys)}}}
        found = [copy.deepcopy(self._table.items[(k["PK"], k["SK"])]) for k in keys if (k["PK"], k["SK"]) in self._table.items]
        return {"Responses": {self._table.name: found}}


class FakeTable:
    """DynamoDB Table double keyed by (PK, SK)."""

    name = "sdpm-test"

    def __init__(self, items: list[dict] | None = None):
        self.items: dict[tuple[str, str], dict] = {}
        self.batch_requests: list[dict] = []
        self.queries: list[dict] = []
        self.get_calls: list[dict] = []
        #: Items per query page (None: one page), to exercise LastEvaluatedKey paging.
        self.page_size: int | None = None
        #: How many batch_get_item calls hand every key back as UnprocessedKeys.
        self.unprocessed_rounds = 0
        self.meta = _Meta(self)
        for item in items or []:
            self.put_item(Item=item)

    def get_item(self, Key, **kwargs):
        self.get_calls.append({"Key": dict(Key), **kwargs})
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
                    ConditionExpression=None, ReturnValues=None):
        key = (Key["PK"], Key["SK"])
        if not _holds(self.items.get(key), ConditionExpression, ExpressionAttributeNames, ExpressionAttributeValues):
            raise _condition_failed("UpdateItem")
        item = self.items.setdefault(key, dict(Key))  # UpdateItem upserts, as DynamoDB does
        sets, _, removes = UpdateExpression.partition(" REMOVE ")
        for name, value in re.findall(r"(#?\w+) = (:\w+)", sets):
            attr = (ExpressionAttributeNames or {}).get(name, name)
            item[attr] = copy.deepcopy(ExpressionAttributeValues[value])
        for name in filter(None, (n.strip() for n in removes.split(","))):
            item.pop((ExpressionAttributeNames or {}).get(name, name), None)
        return {"Attributes": copy.deepcopy(item)} if ReturnValues == "ALL_NEW" else {}

    def query(self, KeyConditionExpression, ExpressionAttributeValues, Select=None, ExclusiveStartKey=None,
              **kwargs):
        assert KeyConditionExpression == "PK = :pk AND begins_with(SK, :prefix)"
        self.queries.append({**ExpressionAttributeValues, **({"Select": Select} if Select else {}), **kwargs})
        pk, prefix = ExpressionAttributeValues[":pk"], ExpressionAttributeValues[":prefix"]
        matching = [
            item
            for (item_pk, item_sk), item in sorted(self.items.items())
            if item_pk == pk and item_sk.startswith(prefix)
        ]
        if ExclusiveStartKey is not None:
            matching = [i for i in matching if i["SK"] > ExclusiveStartKey["SK"]]
        page, last = matching, None
        if self.page_size is not None and len(matching) > self.page_size:
            page = matching[:self.page_size]
            last = {"PK": page[-1]["PK"], "SK": page[-1]["SK"]}
        resp: dict = {"Count": len(page)} if Select == "COUNT" else {"Items": [copy.deepcopy(i) for i in page]}
        if last is not None:
            resp["LastEvaluatedKey"] = last
        return resp


def style_html(title: str) -> bytes:
    return f"<html><head><title> {title} </title></head><body></body></html>".encode()
