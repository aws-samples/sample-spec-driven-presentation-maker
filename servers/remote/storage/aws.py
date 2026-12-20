# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""AWS storage backend — DynamoDB + S3.

Security: AWS manages infrastructure security. You manage access control,
data classification, and IAM policies. See SECURITY.md for details.

Used by Layer 3 (mcp-server) and Layer 4 (agent + web-ui).
Deck metadata in DDB, presentation JSON + includes in S3.
"""

import json
import threading
import time
from collections.abc import Callable
from typing import Any, Optional

from botocore.exceptions import ClientError

from shared import org_pack, user_assets, user_library
from shared.schema import user_template_key, user_template_sk
from storage import StaleBuildError, Storage


class AwsStorage(Storage):
    """DynamoDB + S3 storage for production deployment.

    Args:
        table: boto3 DynamoDB Table resource.
        s3_client: boto3 S3 client.
        pptx_bucket: S3 bucket for decks, includes, PPTX output, previews.
        resource_bucket: S3 bucket for templates, assets, references.
    """

    def __init__(
        self,
        table: Any = None,
        s3_client: Any = None,
        pptx_bucket: str = "",
        resource_bucket: str = "",
        *,
        table_factory: Callable[[], Any] | None = None,
        s3_factory: Callable[[], Any] | None = None,
    ) -> None:
        if table is None and table_factory is None:
            raise ValueError("table or table_factory is required")
        if s3_client is None and s3_factory is None:
            raise ValueError("s3_client or s3_factory is required")
        self._table_obj = table
        self._s3_obj = s3_client
        self._table_factory = table_factory
        self._s3_factory = s3_factory
        self._lock = threading.Lock()
        self._pptx_bucket = pptx_bucket
        self._resource_bucket = resource_bucket

    # Clients are created on first use, not at construction time. On AgentCore
    # Runtime platform V2 the process is snapshotted right after startup and every
    # microVM is restored from that snapshot; a client built before the snapshot
    # carries a connection pool whose sockets are dead after restore, and the
    # first call on it stalled for minutes in practice (2026-09-20). Building the
    # client inside the first request keeps the snapshot free of network state.

    @property
    def _table(self) -> Any:
        if self._table_obj is None:
            with self._lock:
                if self._table_obj is None:
                    self._table_obj = self._table_factory()  # type: ignore[misc]
        return self._table_obj

    @property
    def _s3(self) -> Any:
        if self._s3_obj is None:
            with self._lock:
                if self._s3_obj is None:
                    self._s3_obj = self._s3_factory()  # type: ignore[misc]
        return self._s3_obj

    @property
    def pptx_bucket(self) -> str:
        """S3 bucket name for PPTX output and previews."""
        return self._pptx_bucket

    @property
    def table(self) -> Any:
        """DynamoDB Table resource for authorization queries."""
        return self._table

    # --- Deck META ---

    def put_deck(self, deck_id: str, user_id: str, meta: dict) -> bool:
        """Create deck metadata in DDB, only if the owner has no deck with this id."""
        from botocore.exceptions import ClientError

        item = {"PK": f"USER#{user_id}", "SK": f"DECK#{deck_id}", **meta}
        try:
            self._table.put_item(Item=item, ConditionExpression="attribute_not_exists(SK)")
        except ClientError as error:
            if error.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException":
                return False
            raise
        return True

    def get_deck(self, deck_id: str, user_id: str) -> Optional[dict]:
        """Get deck metadata from DDB. Returns None if not found."""
        resp = self._table.get_item(Key={"PK": f"USER#{user_id}", "SK": f"DECK#{deck_id}"})
        return resp.get("Item")

    def update_deck(
        self, deck_id: str, user_id: str, updates: dict, *, rev_attr: str = "", rev: int = 0,
    ) -> dict:
        """Partial update of deck metadata in DDB.

        Keys with None values are removed from the item (REMOVE expression).
        All other keys are set (SET expression).

        Args:
            deck_id: Deck identifier.
            user_id: User identifier.
            updates: Dict of attribute names to values. None means remove.
            rev_attr, rev: compare-and-swap, see ``Storage.update_deck``.

        Returns:
            Previous values of the updated attributes (UPDATED_OLD) — lets
            callers clean up superseded S3 objects (e.g. the old pptxS3Key)
            without an extra read.
        """
        set_parts = []
        remove_parts = []
        values = {}
        for k, v in updates.items():
            if v is None:
                remove_parts.append(k)
            else:
                set_parts.append(f"{k} = :{k}")
                values[f":{k}"] = v
        if rev_attr:
            set_parts.append("#rev = :rev")
            values[":rev"] = rev

        expression_parts = []
        if set_parts:
            expression_parts.append("SET " + ", ".join(set_parts))
        if remove_parts:
            expression_parts.append("REMOVE " + ", ".join(remove_parts))

        kwargs: dict = {
            "Key": {"PK": f"USER#{user_id}", "SK": f"DECK#{deck_id}"},
            "UpdateExpression": " ".join(expression_parts),
        }
        if rev_attr:
            kwargs["ConditionExpression"] = "attribute_exists(PK) AND (attribute_not_exists(#rev) OR #rev < :rev)"
            kwargs["ExpressionAttributeNames"] = {"#rev": rev_attr}
            kwargs["ReturnValuesOnConditionCheckFailure"] = "ALL_OLD"
        if values:
            kwargs["ExpressionAttributeValues"] = values
        kwargs["ReturnValues"] = "UPDATED_OLD"
        try:
            response = self._table.update_item(**kwargs)
        except ClientError as e:
            if not rev_attr or e.response.get("Error", {}).get("Code") != "ConditionalCheckFailedException":
                raise
            recorded = (e.response.get("Item") or {}).get(rev_attr)
            if isinstance(recorded, dict):  # the error's Item is not deserialized: {"N": "…"}
                recorded = recorded.get("N")
            if recorded is not None and int(recorded) == rev:
                # An earlier attempt of this same update was applied and its response
                # lost (botocore retried): it is published. Its old values are gone.
                return {}
            raise StaleBuildError(f"deck {deck_id}: {rev_attr} {recorded} is not below {rev}") from e
        return response.get("Attributes", {})

    def next_build_rev(self, deck_id: str, user_id: str) -> int:
        """Atomic counter on the deck item. It starts at the current time in ms, so it
        is above every epoch written before it (seconds or ms); a retried request
        only skips a number. A deleted deck gets none (ConditionalCheckFailed)."""
        response = self._table.update_item(
            Key={"PK": f"USER#{user_id}", "SK": f"DECK#{deck_id}"},
            UpdateExpression="SET buildRev = if_not_exists(buildRev, :now) + :one",
            ConditionExpression="attribute_exists(PK)",
            ExpressionAttributeValues={":now": int(time.time() * 1000), ":one": 1},
            ReturnValues="UPDATED_NEW",
        )
        return int(response["Attributes"]["buildRev"])

    # --- Presentation JSON (S3) ---

    def get_presentation_json(self, deck_id: str) -> dict:
        """Read presentation.json from S3 pptx bucket.

        Args:
            deck_id: Deck identifier.

        Returns:
            Parsed presentation dict.

        Raises:
            ValueError: If presentation.json not found.
        """
        key = f"decks/{deck_id}/presentation.json"
        try:
            resp = self._s3.get_object(Bucket=self._pptx_bucket, Key=key)
            return json.loads(resp["Body"].read())
        except self._s3.exceptions.NoSuchKey:
            raise ValueError(f"presentation.json not found for deck {deck_id}")

    def put_presentation_json(self, deck_id: str, data: dict) -> None:
        """Write presentation.json to S3 pptx bucket.

        Args:
            deck_id: Deck identifier.
            data: Presentation dict (Layer 1 compatible).
        """
        key = f"decks/{deck_id}/presentation.json"
        body = json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8")
        self._s3.put_object(
            Bucket=self._pptx_bucket, Key=key, Body=body,
            ContentType="application/json",
        )

    # --- Deck JSON (split format) ---

    def get_deck_json(self, deck_id: str) -> dict:
        """Read deck.json from S3 pptx bucket."""
        key = f"decks/{deck_id}/deck.json"
        try:
            resp = self._s3.get_object(Bucket=self._pptx_bucket, Key=key)
            return json.loads(resp["Body"].read())
        except self._s3.exceptions.NoSuchKey:
            raise ValueError(f"deck.json not found for deck {deck_id}")

    def put_deck_json(self, deck_id: str, data: dict, if_absent: bool = False) -> bool:
        """Write deck.json to S3 pptx bucket (If-None-Match with ``if_absent``)."""
        key = f"decks/{deck_id}/deck.json"
        body = json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8")
        if if_absent:
            return self.upload_file_if_absent(key=key, data=body, content_type="application/json")
        self._s3.put_object(
            Bucket=self._pptx_bucket, Key=key, Body=body,
            ContentType="application/json",
        )
        return True

    def get_slide_json(self, deck_id: str, slug: str) -> dict:
        """Read slides/{slug}.json from S3 pptx bucket."""
        key = f"decks/{deck_id}/slides/{slug}.json"
        try:
            resp = self._s3.get_object(Bucket=self._pptx_bucket, Key=key)
            return json.loads(resp["Body"].read())
        except self._s3.exceptions.NoSuchKey:
            raise ValueError(f"slides/{slug}.json not found for deck {deck_id}")

    def put_slide_json(self, deck_id: str, slug: str, data: dict) -> None:
        """Write slides/{slug}.json to S3 pptx bucket."""
        key = f"decks/{deck_id}/slides/{slug}.json"
        body = json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8")
        self._s3.put_object(
            Bucket=self._pptx_bucket, Key=key, Body=body,
            ContentType="application/json",
        )

    # --- Template ---

    def list_templates(self) -> list[dict]:
        """List builtin templates. S3 is source of truth for existence, DDB is metadata cache."""
        return [
            {
                "name": t["name"],
                "s3Key": t["s3Key"],
                "description": t["cache"].get("description", ""),
                "fonts": t["cache"].get("fonts", {}),
                "analysisJson": t["cache"].get("analysisJson", "{}") if t["fresh"] else "{}",
            }
            for t in user_library.list_builtin_templates(self._s3, self._table, self._resource_bucket)
        ]

    # --- Organisation pack ---

    def org_layer(self, strict: bool = False) -> Any:
        """The organisation layer of the resource bucket (marker checked every 15 seconds)."""
        return org_pack.current(self._s3, self._resource_bucket, strict=strict)

    def org_template_bytes(self, name: str) -> bytes:
        """The organisation template ``name`` from the resource bucket."""
        return self.download_file(key=org_pack.template_key(name))

    def org_asset_bytes(self, source: str, file: str) -> bytes:
        """The organisation asset file ``source/file`` from the resource bucket."""
        return self.download_file(key=org_pack.asset_key(source, file))

    def list_org_templates(self) -> list[dict]:
        """The organisation's templates with their cached analysis and fonts (``{}`` when stale)."""
        return [
            {
                "name": t["name"],
                "s3Key": t["s3Key"],
                "note": t["note"],
                "fonts": t["cache"].get("fonts", {}) if t["fresh"] else {},
                "analysisJson": t["cache"].get("analysisJson", "{}") if t["fresh"] else "{}",
            }
            for t in org_pack.list_org_templates(self._table, self.org_layer())
        ]

    # --- File I/O ---

    def download_file(self, key: str) -> bytes:
        """Download a file from resource bucket."""
        resp = self._s3.get_object(Bucket=self._resource_bucket, Key=key)
        return resp["Body"].read()

    def download_file_from_pptx_bucket(self, key: str) -> bytes:
        """Download a file from pptx bucket.

        Args:
            key: S3 key in pptx bucket.

        Returns:
            File content as bytes.
        """
        resp = self._s3.get_object(Bucket=self._pptx_bucket, Key=key)
        return resp["Body"].read()

    def upload_file(
        self, key: str, data: bytes, content_type: str = "", tagging: str = "",
    ) -> None:
        """Upload a file to pptx bucket."""
        extra = {"ContentType": content_type} if content_type else {}
        if tagging:
            extra["Tagging"] = tagging
        self._s3.put_object(
            Bucket=self._pptx_bucket, Key=key, Body=data, **extra
        )

    def head_object(self, key: str) -> dict[str, Any]:
        """Read object metadata, including checksums when available."""
        return self._s3.head_object(
            Bucket=self._pptx_bucket, Key=key, ChecksumMode="ENABLED",
        )

    def upload_file_if_absent(
        self, key: str, data: bytes, content_type: str = "", checksum_sha256: str = "",
        tagging: str = "",
    ) -> bool:
        """Create an immutable object with S3 If-None-Match semantics."""
        from botocore.exceptions import ClientError

        extra: dict[str, Any] = {"IfNoneMatch": "*"}
        if content_type:
            extra["ContentType"] = content_type
        if checksum_sha256:
            extra["ChecksumSHA256"] = checksum_sha256
        if tagging:
            extra["Tagging"] = tagging
        try:
            self._s3.put_object(
                Bucket=self._pptx_bucket, Key=key, Body=data, **extra,
            )
            return True
        except ClientError as error:
            response = error.response
            status = response.get("ResponseMetadata", {}).get("HTTPStatusCode")
            code = response.get("Error", {}).get("Code")
            if status in (409, 412) or code in ("ConditionalRequestConflict", "PreconditionFailed"):
                return False
            raise

    def presign_url(self, key: str, expires: int = 3600) -> str:
        """Generate a presigned URL for pptx bucket."""
        return self._s3.generate_presigned_url(
            "get_object",
            Params={"Bucket": self._pptx_bucket, "Key": key},
            ExpiresIn=expires,
        )

    # --- Listing ---

    def list_object_metadata(self, prefix: str, max_objects: int = 1000) -> list[dict[str, Any]]:
        """List a bounded page of pptx-bucket object metadata."""
        paginator = self._s3.get_paginator("list_objects_v2")
        objects: list[dict[str, Any]] = []
        for page in paginator.paginate(
            Bucket=self._pptx_bucket,
            Prefix=prefix,
            PaginationConfig={"MaxItems": max_objects, "PageSize": min(max_objects, 1000)},
        ):
            objects.extend(page.get("Contents", []))
            if len(objects) >= max_objects:
                break
        return objects[:max_objects]

    def delete_object_keys(self, keys: list[str]) -> None:
        """Delete specific pptx-bucket objects in bounded S3 batches."""
        for index in range(0, len(keys), 1000):
            self._s3.delete_objects(
                Bucket=self._pptx_bucket,
                Delete={"Objects": [{"Key": key} for key in keys[index:index + 1000]]},
            )

    def list_files(self, prefix: str, bucket: str = "") -> list[str]:
        """List S3 keys under prefix.

        Args:
            prefix: S3 key prefix.
            bucket: Bucket name. Defaults to resource_bucket.

        Returns:
            Sorted list of S3 keys.
        """
        target_bucket = bucket or self._resource_bucket
        keys: list[str] = []
        paginator = self._s3.get_paginator("list_objects_v2")
        for page in paginator.paginate(Bucket=target_bucket, Prefix=prefix):
            for obj in page.get("Contents", []):
                keys.append(obj["Key"])
        return sorted(keys)

    # --- Hidden built-ins ---

    def get_hidden_builtins(self, user_id: str, kind: str) -> list[str]:
        """Get hidden built-in names of ``kind`` from DDB."""
        return user_library.get_hidden_builtins(self._table, user_id, kind)

    # --- User Styles ---

    def list_user_styles(self, user_id: str) -> list[dict]:
        """List the user's styles (name, description, kind) from the pptx bucket."""
        return user_library.list_user_styles(self._s3, self._pptx_bucket, user_id)

    # --- User Templates ---

    def get_builtin_template_notes(self, user_id: str) -> dict[str, str]:
        """Get per-user notes for builtin templates from DDB."""
        return user_library.list_builtin_template_notes(self._table, user_id)

    def list_user_templates(self, user_id: str) -> list[dict]:
        """List user templates from DDB."""
        return user_library.list_user_templates(self._table, user_id)

    def get_user_template_metadata(self, user_id: str, name: str) -> dict | None:
        """Get single user template metadata."""
        resp = self._table.get_item(Key=user_template_key(user_id, name))
        return resp.get("Item")

    def put_user_template(self, user_id: str, name: str, data: bytes, metadata: dict) -> None:
        """Upload user template to S3 and metadata to DDB."""
        s3_key = user_library.user_template_s3_key(user_id, name)
        self._s3.put_object(Bucket=self._pptx_bucket, Key=s3_key, Body=data)
        self._table.put_item(Item={
            **user_template_key(user_id, name),
            "name": name,
            "s3Key": s3_key,
            **metadata,
        })

    def delete_user_template(self, user_id: str, name: str) -> None:
        """Delete user template from S3 and DDB."""
        s3_key = user_library.user_template_s3_key(user_id, name)
        self._s3.delete_object(Bucket=self._pptx_bucket, Key=s3_key)
        self._table.delete_item(Key=user_template_key(user_id, name))

    def download_user_template(self, user_id: str, name: str) -> bytes:
        """Download user template from S3."""
        s3_key = user_library.user_template_s3_key(user_id, name)
        resp = self._s3.get_object(Bucket=self._pptx_bucket, Key=s3_key)
        return resp["Body"].read()

    def rename_user_template(self, user_id: str, old_name: str, new_name: str) -> None:
        """Rename user template (copy S3 + update DDB + delete old)."""
        old_key = user_library.user_template_s3_key(user_id, old_name)
        new_key = user_library.user_template_s3_key(user_id, new_name)
        # Copy S3 object
        self._s3.copy_object(
            Bucket=self._pptx_bucket,
            CopySource={"Bucket": self._pptx_bucket, "Key": old_key},
            Key=new_key,
        )
        self._s3.delete_object(Bucket=self._pptx_bucket, Key=old_key)
        # Move DDB item
        old_item = self._table.get_item(Key=user_template_key(user_id, old_name)).get("Item", {})
        self._table.delete_item(Key=user_template_key(user_id, old_name))
        old_item["SK"] = user_template_sk(new_name)
        old_item["name"] = new_name
        old_item["s3Key"] = new_key
        self._table.put_item(Item=old_item)

    def update_user_template_metadata(self, user_id: str, name: str, updates: dict) -> None:
        """Update fields in user template DDB item."""
        expr_parts = []
        attr_values = {}
        attr_names = {}
        for i, (k, v) in enumerate(updates.items()):
            alias = f"#k{i}"
            val_alias = f":v{i}"
            expr_parts.append(f"{alias} = {val_alias}")
            attr_names[alias] = k
            attr_values[val_alias] = v
        self._table.update_item(
            Key=user_template_key(user_id, name),
            UpdateExpression="SET " + ", ".join(expr_parts),
            ExpressionAttributeNames=attr_names,
            ExpressionAttributeValues=attr_values,
        )

    # --- Assets ---

    def builtin_asset_catalog(self) -> tuple[list[dict], dict[str, str]]:
        """The built-in asset catalog of the resource bucket (cached per bucket for an hour),
        then the organisation's sources (from :meth:`org_layer` on every call)."""
        entries, descriptions = user_assets.builtin_catalog(self._s3, self._resource_bucket)
        layer = self.org_layer()
        return entries + org_pack.org_entries(layer), {**descriptions, **org_pack.org_descriptions(layer)}

    def disabled_asset_sources(self, user_id: str) -> list[str]:
        """The user's disabled asset sources from DDB."""
        return user_assets.disabled_sources(self._table, user_id)

    def user_asset_entries(self, user_id: str) -> list[dict]:
        """The user's assets from DDB, as catalog entries."""
        return user_assets.user_entries(user_assets.list_records(self._table, user_id))

    def get_user_asset_records(self, user_id: str, keys: list[tuple[str, str]]) -> dict[tuple[str, str], dict]:
        """The user's asset records of ``keys`` from DDB."""
        return user_assets.get_records(self._table, user_id, keys)

    # --- Auth ---
    # deck_exists is inherited from Storage base class

    # --- Deletion ---

    def delete_files(self, prefix: str, bucket: str = "") -> int:
        """Delete all S3 objects under prefix.

        Args:
            prefix: S3 key prefix.
            bucket: Bucket name. Defaults to pptx_bucket.

        Returns:
            Number of objects deleted.
        """
        target_bucket = bucket or self._pptx_bucket
        keys = self.list_files(prefix=prefix, bucket=target_bucket)
        if not keys:
            return 0
        # S3 delete_objects accepts max 1000 keys per call
        for i in range(0, len(keys), 1000):
            batch = [{"Key": k} for k in keys[i:i + 1000]]
            self._s3.delete_objects(Bucket=target_bucket, Delete={"Objects": batch})
        return len(keys)
