# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0
"""scripts/upload_assets.py writes sdpm-assets/2 and uploads nothing when the engine would drop a key."""

import importlib.util
import json
import sys
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

from sdpm.knowledge.assets import manifest as m
from sdpm.knowledge.assets.download import SUPPORTED_SOURCES

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "upload_assets.py"
VALIDATOR = Draft202012Validator(json.loads(m.SCHEMA_PATH.read_text(encoding="utf-8")))
SVG = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1 1"/>'


def _load():
    spec = importlib.util.spec_from_file_location("upload_assets", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class FakeS3:
    def __init__(self):
        self.calls = []

    def upload_file(self, path, bucket, key):
        self.calls.append(("upload_file", bucket, key))

    def put_object(self, **kwargs):
        self.calls.append(("put_object", kwargs["Bucket"], kwargs["Key"], kwargs["Body"]))


@pytest.fixture
def run(monkeypatch):
    """Run main() on a directory with a fake S3 client; returns (exit code, fake S3)."""
    module = _load()

    def _run(local_dir: Path, source: str = "my-brand"):
        s3 = FakeS3()
        monkeypatch.setattr(module.boto3, "client", lambda *a, **k: s3)
        monkeypatch.setattr(sys, "argv", ["upload_assets.py", "--dir", str(local_dir),
                                          "--bucket", "bucket", "--source", source])
        try:
            module.main()
            code = 0
        except SystemExit as e:
            code = e.code
        return code, s3

    return _run


def _uploaded_manifest(s3: FakeS3) -> dict:
    (body,) = [c[3] for c in s3.calls if c[0] == "put_object"]
    return json.loads(body)


def _entries(manifest: dict) -> list[dict]:
    parsed = m.parse_manifest(manifest, default_source="my-brand")
    assert parsed is not None and parsed.problems == []
    return m.build_entries(parsed, files_dir=None, source_kind="external")


def test_generated_manifest_is_v2_and_passes_the_schema(tmp_path, run):
    (tmp_path / "my_logo.svg").write_text(SVG)
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "team-photo.png").write_bytes(b"png")
    code, s3 = run(tmp_path)
    assert code == 0
    manifest = _uploaded_manifest(s3)
    assert list(VALIDATOR.iter_errors(manifest)) == []
    assert manifest["format"] == m.FORMAT_V2
    assert manifest["source"] == "my-brand"
    assert manifest["assets"] == {
        "my_logo": {"file": "my_logo.svg", "tags": []},
        "sub/team-photo": {"file": "sub/team-photo.png", "tags": []},
    }
    assert [e["label"] for e in _entries(manifest)] == ["my_logo", "sub/team-photo"]
    keys = sorted(c[2] for c in s3.calls if c[0] == "upload_file")
    assert keys == ["assets/my-brand/my_logo.svg", "assets/my-brand/sub/team-photo.png"]


def test_v1_manifest_is_converted(tmp_path, run, capsys):
    (tmp_path / "logo.svg").write_text(SVG)
    (tmp_path / "manifest.json").write_text(json.dumps({
        "source": "other",
        "icons": [{"name": "Company Logo", "file": "logo.svg", "tags": ["brand"], "type": "service"}],
    }))
    code, s3 = run(tmp_path)
    assert code == 0
    assert "converted a v1 manifest to sdpm-assets/2" in capsys.readouterr().out
    manifest = _uploaded_manifest(s3)
    assert list(VALIDATOR.iter_errors(manifest)) == []
    assert manifest["source"] == "my-brand"
    assert "name" not in manifest["assets"]["logo"]
    assert manifest["assets"]["logo"]["aliases"][0] == "Company Logo"
    assert manifest["assets"]["logo"]["tags"] == ["brand"]
    assert manifest["assets"]["logo"]["attrs"] == {"my-brand": {"type": "service"}}
    [entry] = _entries(manifest)
    assert (entry["_type"], entry["label"]) == ("service", "Company Logo")


def test_valid_v2_manifest_is_rewritten_with_the_source(tmp_path, run):
    (tmp_path / "logo.svg").write_text(SVG)
    (tmp_path / "mark.svg").write_text(SVG)
    (tmp_path / "manifest.json").write_text(json.dumps({
        "format": m.FORMAT_V2, "source": "other", "kind": "logo",
        "assets": {
            "logo": {"file": "logo.svg", "background": "dark",
                     "attrs": {"other": {"type": "service", "category": "Brand"}, "x": {"k": "v"}}},
            "mark": {"file": "mark.svg", "background": "both"},
        },
    }))
    code, s3 = run(tmp_path)
    assert code == 0
    manifest = _uploaded_manifest(s3)
    assert list(VALIDATOR.iter_errors(manifest)) == []
    assert manifest["source"] == "my-brand"
    assert manifest["kind"] == "logo"
    assert manifest["assets"] == {"logo": {
        "file": "logo.svg", "background": "dark",
        "attrs": {"my-brand": {"type": "service", "category": "Brand"}, "x": {"k": "v"}},
    }, "mark": {"file": "mark.svg", "background": "both"}}
    entry, mark = _entries(manifest)
    assert entry["_type"] == "service" and "_category" not in entry
    assert mark["background"] == "both"


@pytest.mark.parametrize("source,expected", [
    ("other", {"other": {"package": "p"}, "sdpm": {"importer": 2}}),
    ("my-brand", {"my-brand": {"package": "p"}, "sdpm": {"importer": 2}}),
])
def test_top_level_attrs_are_kept_and_follow_the_source(tmp_path, run, source, expected):
    (tmp_path / "logo.svg").write_text(SVG)
    (tmp_path / "manifest.json").write_text(json.dumps({
        "format": m.FORMAT_V2, "source": "other",
        "attrs": {"other": {"package": "p"}, "sdpm": {"importer": 2}},
        "assets": {"logo": {"file": "logo.svg"}},
    }))
    code, s3 = run(tmp_path, source)
    assert code == 0
    manifest = _uploaded_manifest(s3)
    assert list(VALIDATOR.iter_errors(manifest)) == []
    assert manifest["attrs"] == expected


@pytest.mark.parametrize("manifest", [
    {"format": m.FORMAT_V2, "assets": {"logo": {"file": "logo.svg", "kind": "banner"}}},
    {"format": m.FORMAT_V2, "assets": {"a:b": {"file": "logo.svg"}}},
    {"format": m.FORMAT_V2, "assets": []},
    {"assets": {"logo": {"file": "logo.svg"}}},
    {"icons": [{"name": "x", "file": "My Logo:1.svg"}]},
])
def test_broken_manifest_exits_1_and_uploads_nothing(tmp_path, run, capsys, manifest):
    (tmp_path / "logo.svg").write_text(SVG)
    (tmp_path / "manifest.json").write_text(json.dumps(manifest))
    code, s3 = run(tmp_path)
    assert code == 1
    assert s3.calls == []
    assert "nothing was uploaded" in capsys.readouterr().out


@pytest.mark.parametrize("file_name", ["a:b.svg", "logo.png.svg"])
def test_generated_key_the_engine_drops_exits_1_and_uploads_nothing(tmp_path, run, capsys, file_name):
    (tmp_path / "fine.svg").write_text(SVG)
    (tmp_path / file_name).write_text(SVG)
    code, s3 = run(tmp_path)
    assert code == 1
    assert s3.calls == []
    assert repr(Path(file_name).stem) in capsys.readouterr().out


# --- Reserved and nested source names (from the per-catalog deploy fix) ---

@pytest.mark.parametrize("source", [*SUPPORTED_SOURCES, "AWS", "Material", "aws/extra", "../aws", "", ".."])
def test_a_reserved_or_nested_source_is_refused_before_any_s3_call(
    source: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    upload_assets = _load()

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
    assert _load().source_problem(source) is None
