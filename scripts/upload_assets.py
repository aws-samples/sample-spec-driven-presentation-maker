#!/usr/bin/env python3
# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
"""Upload assets to S3 resource bucket (encrypted at rest via SSE-S3).

Ensure the target S3 bucket has public access blocked.

Upload assets to S3 resource bucket with source-based manifest.

# Security: AWS manages infrastructure security. You manage access control,
# data classification, and IAM policies. See SECURITY.md for details.

Uploads asset files (SVG, PNG, etc.) to assets/{source}/ in S3 and a
manifest.json in the sdpm-assets/2 format
(sdpm/sdpm/knowledge/assets/sdpm-assets-2.schema.json):

    {"format": "sdpm-assets/2", "source": "my-brand",
     "assets": {"logo": {"file": "logo.svg", "tags": []}}}

An existing v2 manifest.json in --dir is checked and rewritten with --source;
a v1 manifest (a list, {"icons": [...]} or {"assets": [...]}) is converted.
Without one, the manifest is generated from the files (reference key = path
without extension). When any key or file would be dropped by the engine, the
problems are printed and nothing is uploaded (exit code 1).

The bundled catalog names (aws, material, lucide) are refused: SdpmData deploys those
prefixes and prunes them on every deploy, so an upload there would be deleted.

For assets everyone in the deployment uses, prefer an organisation pack: its
assets/<source>/ is checked on every deploy and deployed by the SdpmOrg stack
(docs/en/org-pack.md). docs/en/migration/org-pack.md moves a source uploaded with this
script into a pack under the same source name.

Usage:
    uv run python scripts/upload_assets.py \
        --dir ./my-icons/ \
        --bucket my-resource-bucket \
        --source my-brand \
        [--region us-east-1]
"""

import argparse
import json
import sys
from pathlib import Path

import boto3
from sdpm.knowledge.assets.download import SUPPORTED_SOURCES
from sdpm.knowledge.assets.manifest import dump_manifest, parse_manifest, unreadable_reason

SUPPORTED_EXTENSIONS = {".svg", ".png", ".jpg", ".jpeg", ".gif", ".webp"}


class ManifestProblems(Exception):
    """The manifest cannot be uploaded; ``problems`` holds one line per problem."""

    def __init__(self, problems: list[str]):
        super().__init__("; ".join(problems))
        self.problems = problems


def main() -> None:
    """Parse args and upload assets with source-based manifest."""
    parser = argparse.ArgumentParser(description="Upload assets to spec-driven-presentation-maker")
    parser.add_argument("--dir", required=True, help="Local directory with asset files")
    parser.add_argument("--bucket", required=True, help="S3 resource bucket name")
    parser.add_argument("--source", required=True, help="Asset source name (e.g. my-brand)")
    parser.add_argument("--region", default="us-east-1", help="AWS region")
    args = parser.parse_args()
    problem = source_problem(args.source)
    if problem:
        parser.error(problem)

    local_dir = Path(args.dir)

    if not local_dir.is_dir():
        print(f"Error: {local_dir} is not a directory")
        return

    try:
        manifest = build_manifest(local_dir, args.source)
    except ManifestProblems as e:
        print("Error: the manifest has problems; nothing was uploaded")
        for problem in e.problems:
            print(f"  {problem}")
        sys.exit(1)

    s3 = boto3.client("s3", region_name=args.region)

    # Upload asset files
    uploaded = 0
    for f in sorted(local_dir.rglob("*")):
        if f.suffix.lower() not in SUPPORTED_EXTENSIONS:
            continue
        rel = f.relative_to(local_dir)
        if ".." in rel.parts:
            print(f"  Skipping path traversal: {rel}")
            continue
        s3_key = f"assets/{args.source}/{rel.as_posix()}"
        print(f"  {rel} → s3://{args.bucket}/{s3_key}")
        s3.upload_file(str(f), args.bucket, s3_key)
        uploaded += 1

    # Upload manifest
    manifest_key = f"assets/{args.source}/manifest.json"
    s3.put_object(
        Bucket=args.bucket,
        Key=manifest_key,
        Body=json.dumps(manifest, indent=2, ensure_ascii=False).encode("utf-8"),
        ContentType="application/json",
    )

    print(f"\nDone: {uploaded} files uploaded, manifest at s3://{args.bucket}/{manifest_key}")


def source_problem(source: str) -> str | None:
    """Why ``source`` cannot be uploaded, or None when it can.

    Args:
        source: Asset source name; the upload goes to assets/{source}/.

    Returns:
        An error message for a bundled catalog name or a name that is not one
        path segment, otherwise None.
    """
    if not source or source in (".", "..") or "/" in source or "\\" in source:
        return f"--source {source!r}: use a single name without '/' (e.g. my-brand)"
    if source.lower() in SUPPORTED_SOURCES:
        return (
            f"--source {source!r} is a bundled catalog name; SdpmData deploys "
            f"assets/{source.lower()}/ and replaces its contents on every deploy. "
            f"Choose another name (reserved: {', '.join(SUPPORTED_SOURCES)})"
        )
    return None


def build_manifest(local_dir: Path, source: str) -> dict:
    """The sdpm-assets/2 manifest to upload for ``local_dir``.

    Args:
        local_dir: Directory containing asset files and, optionally, a manifest.json.
        source: Asset source name; it replaces the manifest's own ``source``.

    Returns:
        The v2 manifest.

    Raises:
        ManifestProblems: when the manifest cannot be read, or a key, a file or a value
            would be dropped by the engine. Keys are never rewritten automatically.
    """
    local_manifest_path = local_dir / "manifest.json"
    if local_manifest_path.exists():
        try:
            data = json.loads(local_manifest_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as e:
            raise ManifestProblems([f"manifest.json: cannot be read ({e})"]) from e
        parsed = parse_manifest(data, default_source=source)
        if parsed is None:
            reason = unreadable_reason(data) or "not a manifest (expected an object or a list)"
            raise ManifestProblems([f"manifest.json: {reason}"])
        if parsed.problems:
            raise ManifestProblems(parsed.problems)
        items = parsed.items
        top_attrs = parsed.attrs
        if parsed.source != source:
            items = {key: _move_vendor_attrs(item, parsed.source, source) for key, item in items.items()}
            top_attrs = _move_vendor_attrs({"attrs": top_attrs}, parsed.source, source)["attrs"]
        try:
            manifest = dump_manifest(
                source=source, items=items, description=parsed.description,
                license=parsed.license, managed_by=parsed.managed_by, kind=parsed.kind,
                recolor=parsed.recolor, attrs=top_attrs or None,
            )
        except ValueError as e:
            raise ManifestProblems([str(e)]) from e
        if parsed.version == 1:
            print("converted a v1 manifest to sdpm-assets/2")
        print(f"Using existing manifest.json ({len(parsed.items)} entries)")
    else:
        try:
            items = _generate_items(local_dir)
            manifest = dump_manifest(source=source, items=items)
        except ValueError as e:
            raise ManifestProblems([str(e)]) from e
        print(f"Generated manifest from files ({len(manifest['assets'])} entries)")

    check = parse_manifest(manifest, default_source=source)
    if check is None or check.problems:
        raise ManifestProblems(check.problems if check else ["the generated manifest cannot be read"])
    return manifest


def _move_vendor_attrs(item: dict, old_source: str, source: str) -> dict:
    """``item`` with ``attrs[old_source]`` moved to ``attrs[source]``.

    The engine reads ``type`` / ``category`` from ``attrs[<manifest source>]``, so the vendor
    namespace follows the source rewrite. An existing ``attrs[source]`` is kept as it is.
    """
    attrs = item.get("attrs")
    if not isinstance(attrs, dict) or old_source not in attrs or source in attrs:
        return item
    moved = {(source if name == old_source else name): value for name, value in attrs.items()}
    return {**item, "attrs": moved}


def _generate_items(local_dir: Path) -> dict[str, dict]:
    """Auto-generate v2 items from files in directory.

    Args:
        local_dir: Directory containing asset files.

    Returns:
        Reference key (relative path without extension) -> item with file and tags (the label is the key).

    Raises:
        ValueError: when two files give the same reference key.
    """
    items: dict[str, dict] = {}
    for f in sorted(local_dir.rglob("*")):
        if f.suffix.lower() not in SUPPORTED_EXTENSIONS:
            continue
        rel = f.relative_to(local_dir)
        key = rel.with_suffix("").as_posix()
        if key in items:
            raise ValueError(f"asset key {key!r}: {items[key]['file']} and {rel.as_posix()} give the same key")
        items[key] = {
            "file": rel.as_posix(),
            "tags": [],
        }
    return items


if __name__ == "__main__":
    main()
