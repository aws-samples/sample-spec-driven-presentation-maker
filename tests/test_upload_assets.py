# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""`scripts/upload_assets.py` refuses the source names SdpmData deploys and prunes."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

from sdpm.knowledge.assets.download import SUPPORTED_SOURCES

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("upload_assets", ROOT / "scripts" / "upload_assets.py")
upload_assets = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(upload_assets)


@pytest.mark.parametrize("source", [*SUPPORTED_SOURCES, "AWS", "Material", "aws/extra", "../aws", "", ".."])
def test_a_reserved_or_nested_source_is_refused_before_any_s3_call(
    source: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def no_s3(*_args, **_kwargs):
        raise AssertionError("boto3.client was called")

    monkeypatch.setattr(upload_assets.boto3, "client", no_s3)
    monkeypatch.setattr(
        sys, "argv", ["upload_assets.py", "--dir", str(tmp_path), "--bucket", "b", "--source", source]
    )
    with pytest.raises(SystemExit) as exc:
        upload_assets.main()
    assert exc.value.code == 2
    assert "--source" in capsys.readouterr().err


@pytest.mark.parametrize("source", ["my-brand", "aws-partner", "materials"])
def test_an_organization_source_name_is_accepted(source: str) -> None:
    assert upload_assets.source_problem(source) is None
