# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Building an organisation pack, cleaning a pack folder, and the command."""

import hashlib
import json
import os
import stat
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

from sdpm.knowledge.assets.validation import inspect_asset
from sdpm.knowledge.orgpack import CheckResult, PackRefused, build, builder, check, clean
from sdpm.knowledge.orgpack import __main__ as command
from test_orgpack_check import _BUILTIN, _changed_svg, _page, _pack

_REPO = Path(__file__).resolve().parents[1]


def _files(root: Path) -> dict[str, bytes]:
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()}


def _zip(folder: Path, path: Path, wrap: str = "") -> Path:
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, data in _files(folder).items():
            zf.writestr(wrap + name, data)
        zf.writestr("__MACOSX/._pack.yaml", b"\0")
    return path


def test_a_build_writes_the_files_sdpm_reads(tmp_path):
    _pack(tmp_path / "src")
    result = build(tmp_path / "src", tmp_path / "out", _BUILTIN)
    assert result.problems == [] and result.notices == []
    files = _files(tmp_path / "out")
    assert list(files) == [
        "assets/acme/logo.svg", "assets/acme/manifest.json", "assets/acme/photo.png", "pack.yaml", "policy.yaml",
        "styles/acme-standard.html", "templates/acme-16x9.md", "templates/acme-16x9.pptx", "themes/acme.json",
        "version.json"]
    src = _files(tmp_path / "src")
    assert all(files[path] == src[path] for path in files if path != "version.json")


def test_version_json_holds_the_digest_of_every_written_file(tmp_path):
    _pack(tmp_path / "src")
    build(tmp_path / "src", tmp_path / "out", _BUILTIN)
    files = _files(tmp_path / "out")
    version = files.pop("version.json")
    lines = "".join(f"{path}\t{hashlib.sha256(data).hexdigest()}\n" for path, data in sorted(files.items()))
    assert json.loads(version) == {"format": 1, "name": "Acme", "version": "2026.12.1",
                                   "digest": "sha256:" + hashlib.sha256(lines.encode()).hexdigest()}
    assert version.endswith(b"}\n")


def test_the_same_folder_builds_to_the_same_bytes(tmp_path):
    _pack(tmp_path / "src")
    build(tmp_path / "src", tmp_path / "one", _BUILTIN)
    build(tmp_path / "src", tmp_path / "two", _BUILTIN)
    assert _files(tmp_path / "one") == _files(tmp_path / "two")


def test_a_zip_builds_to_the_same_bytes_as_its_folder(tmp_path):
    _pack(tmp_path / "src")
    build(tmp_path / "src", tmp_path / "folder", _BUILTIN)
    archive = _zip(tmp_path / "src", tmp_path / "acme.zip", wrap="acme-pack-main/")
    build(archive, tmp_path / "zipped", _BUILTIN)
    assert _files(tmp_path / "folder") == _files(tmp_path / "zipped")


def test_a_changed_svg_is_written_sanitised(tmp_path):
    _pack(tmp_path / "src", {"assets/acme/logo.svg": _changed_svg()})
    result = build(tmp_path / "src", tmp_path / "out", _BUILTIN)
    assert (tmp_path / "out" / "assets" / "acme" / "logo.svg").read_bytes() == inspect_asset(
        _changed_svg(), "logo.svg").data
    assert result.notices == [
        "assets/acme/logo.svg: sanitising changes the SVG (removes external_href); the sanitised SVG is used"]


def test_a_built_pack_reads_back_in_installed_mode(tmp_path):
    _pack(tmp_path / "src")
    build(tmp_path / "src", tmp_path / "out", _BUILTIN)
    assert check(tmp_path / "out", _BUILTIN, "installed") == CheckResult([], [])


@pytest.mark.parametrize("mode", ["build", "folder"])
def test_a_version_json_written_by_hand_is_an_unknown_entry(tmp_path, mode):
    root = _pack(tmp_path / "src", {"version.json": "{}"})
    assert check(root, _BUILTIN, mode).problems == ["unknown entry 'version.json'"]


def test_files_the_pack_does_not_use_are_not_written(tmp_path):
    _pack(tmp_path / "src", {"NOTICE": "x", ".git/config": "x"})
    build(tmp_path / "src", tmp_path / "out", _BUILTIN)
    names = set(_files(tmp_path / "out"))
    assert not names & {"README.md", "LICENSE", "NOTICE", ".DS_Store", ".git/config"}


def test_a_failing_pack_is_refused_and_nothing_is_written(tmp_path):
    _pack(tmp_path / "src", {"styles/acme-standard.html": _page("<script>x()</script>")})
    (tmp_path / "out").mkdir()
    with pytest.raises(PackRefused) as refused:
        build(tmp_path / "src", tmp_path / "out", _BUILTIN)
    assert refused.value.result.problems == ["styles/acme-standard.html: <script> is not accepted"]
    assert list((tmp_path / "out").iterdir()) == []


def test_an_out_that_is_not_empty_is_refused(tmp_path):
    _pack(tmp_path / "src")
    (tmp_path / "out").mkdir()
    (tmp_path / "out" / "keep.txt").write_text("x")
    with pytest.raises(ValueError, match="is not an empty folder"):
        build(tmp_path / "src", tmp_path / "out", _BUILTIN)
    assert _files(tmp_path / "out") == {"keep.txt": b"x"}


def test_clean_rewrites_only_the_changed_svg(tmp_path):
    root = _pack(tmp_path / "src", {"assets/acme/logo.svg": _changed_svg()})
    before = _files(root)
    assert clean(root, _BUILTIN) == ["assets/acme/logo.svg"]
    after = _files(root)
    assert after["assets/acme/logo.svg"] == inspect_asset(_changed_svg(), "logo.svg").data
    assert {p: d for p, d in after.items() if p != "assets/acme/logo.svg"} == {
        p: d for p, d in before.items() if p != "assets/acme/logo.svg"}
    assert clean(root, _BUILTIN) == []


@pytest.mark.skipif(os.name == "nt", reason="POSIX permission bits")
def test_clean_keeps_the_permissions_of_the_file(tmp_path):
    root = _pack(tmp_path / "src", {"assets/acme/logo.svg": _changed_svg()})
    target = root / "assets" / "acme" / "logo.svg"
    target.chmod(0o644)
    clean(root, _BUILTIN)
    assert stat.S_IMODE(target.stat().st_mode) == 0o644


# --- the command ---------------------------------------------------------------------------


@pytest.fixture
def builtin(monkeypatch):
    monkeypatch.setattr(command, "builtin_names", lambda: _BUILTIN)
    monkeypatch.setattr(builder, "builtin_names", lambda: _BUILTIN)


def test_check_passes(tmp_path, capsys, builtin):
    assert command.main(["check", str(_pack(tmp_path / "src"))]) == 0
    assert capsys.readouterr().out == "Acme v2026.12.1: passes\n"


def test_check_prints_problems_and_notices(tmp_path, capsys, builtin):
    root = _pack(tmp_path / "src", {"styles/acme-standard.html": _page("<script>x()</script>"),
                                    "assets/acme/logo.svg": _changed_svg()})
    assert command.main(["check", str(root)]) == 1
    assert capsys.readouterr().out == (
        "problem: styles/acme-standard.html: <script> is not accepted\n"
        "notice: assets/acme/logo.svg: sanitising changes the SVG (removes external_href); the sanitised SVG is "
        "used; read through org_dir this SVG is left out, and --clean rewrites it\n"
        "Acme v2026.12.1: 1 problem\n")


def test_check_clean_rewrites_and_then_passes(tmp_path, capsys, builtin):
    root = _pack(tmp_path / "src", {"assets/acme/logo.svg": _changed_svg()})
    assert command.main(["check", "--clean", str(root)]) == 0
    assert capsys.readouterr().out == "cleaned: assets/acme/logo.svg\nAcme v2026.12.1: passes\n"


def test_check_reads_a_zip(tmp_path, capsys, builtin):
    archive = _zip(_pack(tmp_path / "src"), tmp_path / "acme.zip")
    assert command.main(["check", str(archive)]) == 0
    assert capsys.readouterr().out == "Acme v2026.12.1: passes\n"


def test_check_refuses_an_unsafe_zip(tmp_path, capsys, builtin):
    archive = tmp_path / "bad.zip"
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr("../pack.yaml", "x")
    assert command.main(["check", str(archive)]) == 1
    assert capsys.readouterr().out == "problem: '../pack.yaml': has a '..' segment\nbad.zip: the zip was not unpacked\n"


def test_check_usage_errors(tmp_path, capsys, builtin):
    archive = _zip(_pack(tmp_path / "src"), tmp_path / "acme.zip")
    assert command.main(["check", "--clean", str(archive)]) == 2
    assert command.main(["check", str(tmp_path / "missing")]) == 2
    with pytest.raises(SystemExit) as usage:
        command.main(["check"])
    assert usage.value.code == 2


def test_build_writes_and_summarises(tmp_path, capsys, builtin):
    root = _pack(tmp_path / "src", {"assets/acme/logo.svg": _changed_svg()})
    assert command.main(["build", str(root), str(tmp_path / "out")]) == 0
    out = capsys.readouterr()
    assert out.out == "Acme v2026.12.1: 1 styles, 1 templates, 1 themes, 1 asset sources\n"
    assert out.err.startswith("notice: assets/acme/logo.svg: ")
    assert (tmp_path / "out" / "version.json").is_file()


def test_build_refuses_a_failing_pack(tmp_path, capsys, builtin):
    root = _pack(tmp_path / "src", {"pack.yaml": None})
    assert command.main(["build", str(root), str(tmp_path / "out")]) == 1
    out = capsys.readouterr()
    assert out.out == "" and out.err == "problem: pack.yaml: missing\nsrc: not built (1 problems)\n"
    assert not (tmp_path / "out").exists()


def test_build_usage_errors(tmp_path, capsys, builtin):
    root = _pack(tmp_path / "src")
    (tmp_path / "full").mkdir()
    (tmp_path / "full" / "x").write_text("x")
    assert command.main(["build", str(root), str(tmp_path / "full")]) == 2
    assert command.main(["build", str(tmp_path / "missing"), str(tmp_path / "out")]) == 2
    with pytest.raises(SystemExit) as usage:
        command.main(["build", str(root)])
    assert usage.value.code == 2


def test_the_module_runs_as_a_command(tmp_path):
    root = _pack(tmp_path / "src", {"policy.yaml": "format: 1\n"})
    run = subprocess.run([sys.executable, "-m", "sdpm.knowledge.orgpack", "check", str(root)],
                         capture_output=True, text=True, cwd=_REPO, timeout=120)
    assert (run.returncode, run.stdout) == (0, "Acme v2026.12.1: passes\n"), run.stderr
    broken = subprocess.run([sys.executable, "-m", "sdpm.knowledge.orgpack", "check", str(tmp_path)],
                            capture_output=True, text=True, cwd=_REPO, timeout=120)
    assert broken.returncode == 1 and "problem: pack.yaml: missing" in broken.stdout
