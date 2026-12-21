# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""The Local style runner refuses to save a style under an organisation style's name."""

import json
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

_local = str(Path(__file__).resolve().parents[1] / "servers" / "local")
if _local not in sys.path:
    sys.path.insert(0, _local)

from sandbox import make_style_runner  # noqa: E402  (servers/local)


def _run(tmp_path: Path, code: str, *reserved_arg: str) -> subprocess.CompletedProcess:
    user = tmp_path / "styles"
    return subprocess.run(
        [sys.executable, "-c", make_style_runner(), str(user), json.dumps([str(user)]), *reserved_arg],
        input=code, capture_output=True, text=True, timeout=60,
    )


def test_an_organisation_name_is_refused_and_nothing_is_written(tmp_path):
    for name in ("acme-standard", "acme-standard.html"):
        proc = _run(tmp_path, f"write_style({name!r}, '<html></html>')", json.dumps(["acme-standard"]))
        assert proc.returncode != 0
        assert "PermissionError: acme-standard is used by your organisation; save under another name" in proc.stderr
        assert "__STYLE_SAVED__" not in proc.stderr
        assert not (tmp_path / "styles").exists()


def test_a_case_variant_of_an_organisation_name_is_refused(tmp_path):
    proc = _run(tmp_path, "write_style('Acme-Standard', '<html></html>')", json.dumps(["acme-standard"]))
    assert "PermissionError: Acme-Standard is used by your organisation; save under another name" in proc.stderr
    assert not (tmp_path / "styles").exists()


def test_read_style_finds_only_the_organisations_kept_styles_in_its_folder(tmp_path):
    org, bundled = tmp_path / "org", tmp_path / "bundled"
    for folder, names in ((org, ("acme-standard", "racing", "rogue")), (bundled, ("racing",))):
        folder.mkdir()
        for name in names:
            (folder / f"{name}.html").write_text(f"{folder.name} {name}", encoding="utf-8")
    code = ("print(read_style('acme-standard')); print(read_style('racing'))\n"
            "try:\n    read_style('rogue')\nexcept FileNotFoundError as e:\n    print(e)")
    proc = subprocess.run(
        [sys.executable, "-c", make_style_runner(), str(tmp_path / "styles"),
         json.dumps([str(org), str(bundled)]), json.dumps(["acme-standard"]), str(org)],
        input=code, capture_output=True, text=True, timeout=60,
    )
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.splitlines() == [
        "org acme-standard", "bundled racing", "Style not found: rogue. Available: ['acme-standard', 'racing']"]


def test_another_name_saves(tmp_path):
    proc = _run(tmp_path, "write_style('mine', '<html><title>Mine</title></html>')", json.dumps(["acme-standard"]))
    assert proc.returncode == 0, proc.stderr
    assert (tmp_path / "styles" / "mine.html").read_text(encoding="utf-8") == "<html><title>Mine</title></html>"
    saved = json.loads(proc.stderr.split("__STYLE_SAVED__", 1)[1].splitlines()[0])
    assert (saved["title"], saved["filename"]) == ("Mine", "mine.html")


def test_without_the_reserved_argument_nothing_is_reserved(tmp_path):
    proc = _run(tmp_path, "write_style('acme-standard', '<html></html>')")
    assert proc.returncode == 0, proc.stderr
    assert (tmp_path / "styles" / "acme-standard.html").exists()


def test_run_style_python_passes_the_organisation_style_names(tmp_path, monkeypatch):
    import sandbox_tools
    from sdpm import api, config

    monkeypatch.setattr(api, "local_org", lambda: (None, SimpleNamespace(styles={"acme-standard": ("s", "t")})))
    out = json.loads(sandbox_tools.run_style_python("save", "write_style('acme-standard', '<html></html>')"))
    assert "is used by your organisation" in out["output"]
    assert not (config.get_user_config_dir() / "styles" / "acme-standard.html").exists()


def test_run_style_python_passes_the_organisations_styles_folder(tmp_path, monkeypatch):
    import sandbox_tools
    from sdpm import api

    org, bundled = tmp_path / "org-styles", tmp_path / "bundled"
    for folder in (org, bundled):
        folder.mkdir()
        (folder / "racing.html").write_text(folder.name, encoding="utf-8")
    monkeypatch.setattr(api, "get_style_layers", lambda: [("org", org), ("builtin", bundled)])
    monkeypatch.setattr(api, "local_org", lambda: (None, SimpleNamespace(styles={})))
    out = json.loads(sandbox_tools.run_style_python("read", "print(read_style('racing'))"))
    assert out["output"] == "bundled"
