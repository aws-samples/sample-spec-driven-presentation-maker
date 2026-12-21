# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""An organisation pack in the in-memory S3 of tests/user_library_fakes.py.

:func:`seed_org_pack` builds test_orgpack_check's valid pack and puts it where the SdpmOrg
stack syncs it: every file of the built pack under ``org/`` in the resource bucket, the
marker ``org/version.json`` last.
"""

import tempfile
from pathlib import Path

from test_orgpack_check import _BUILTIN, _TEMPLATES, _pack

from sdpm.knowledge import orgpack

MARKER_KEY = "org/version.json"


def seed_builtins(s3, bucket: str) -> None:
    """The built-in styles and template the test pack's policy names, in the resource bucket."""
    objects = s3.buckets.setdefault(bucket, {})
    for name in ("plain", "dark"):
        objects[f"references/examples/styles/{name}.html"] = (
            f"<html><head><title>{name}</title></head><body></body></html>".encode())
    objects["templates/blank-light.pptx"] = (_TEMPLATES / "blank-light.pptx").read_bytes()


def seed_org_pack(s3, bucket: str, tmp_path: Path, changes: dict | None = None, builtin=_BUILTIN) -> str:
    """Build the test pack (with ``changes``) and put it under ``org/``; return the marker ETag.

    What was under ``org/`` before is removed first, as the stack's sync does.
    """
    work = Path(tempfile.mkdtemp(dir=tmp_path, prefix="org-pack-"))
    src, out = _pack(work / "src", changes), work / "out"
    orgpack.build(src, out, builtin)
    seed_builtins(s3, bucket)
    objects = s3.buckets.setdefault(bucket, {})
    for key in [k for k in objects if k.startswith("org/")]:
        del objects[key]
    files = sorted(p for p in out.rglob("*") if p.is_file())
    for path in [p for p in files if p.name != "version.json"] + [out / "version.json"]:
        objects["org/" + path.relative_to(out).as_posix()] = path.read_bytes()
    return s3._etag(bucket, MARKER_KEY)  # not head_object: tests count the marker checks
