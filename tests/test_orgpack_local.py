# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""The organisation pack on this machine: installing, removing, reading, the views and the commands."""

import json
import os
import shutil
import time
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest

from sdpm import config
from sdpm.knowledge.orgpack import __main__ as command
from sdpm.knowledge.orgpack import builder, local
from sdpm.knowledge.orgpack.view import local_view, org_view
from test_orgpack_build import _zip
from test_orgpack_check import _BUILTIN, _changed_svg, _clean_svg, _pack


@pytest.fixture(autouse=True)
def _fresh(monkeypatch):
    """No copy of another test's pack, and the test's bundled names in every check."""
    monkeypatch.setattr(local, "_cache", None)
    monkeypatch.setattr(local, "_warned", None)
    monkeypatch.setattr(local, "builtin_names", lambda: _BUILTIN)
    monkeypatch.setattr(builder, "builtin_names", lambda: _BUILTIN)
    config.invalidate_cache()
    yield
    config.invalidate_cache()


def _home() -> Path:
    return config.get_user_config_dir()


def _org() -> Path:
    return _home() / "org"


def _pack_zip(tmp_path: Path, name: str = "pack.zip", changes: dict | None = None) -> Path:
    src = tmp_path / f"src-{name}"
    _pack(src, changes)
    return _zip(src, tmp_path / name)


def _v2(tmp_path: Path) -> Path:
    return _pack_zip(tmp_path, "v2.zip", {"pack.yaml": 'format: 1\nname: Acme\nversion: "2026.12.2"\n'})


def _leftovers() -> list[str]:
    return sorted(p.name for p in _home().iterdir() if p.name.startswith(".org"))


def _set_org_dir(path) -> None:
    _home().mkdir(parents=True, exist_ok=True)
    (_home() / "config.json").write_text(json.dumps({"org_dir": str(path)}), encoding="utf-8")
    config.invalidate_cache()


def _snapshot() -> dict[str, bytes]:
    return {p.relative_to(_org()).as_posix(): p.read_bytes() for p in sorted(_org().rglob("*")) if p.is_file()}


# --- installing and removing ---------------------------------------------------------------

def test_install_builds_the_pack_into_the_config_dir_and_marks_it(tmp_path):
    result = local.install(_pack_zip(tmp_path), _BUILTIN)
    assert (result.name, result.version, result.same) == ("Acme", "2026.12.1", False)
    assert result.counts == {"styles": 1, "templates": 1, "themes": 1, "sources": 1}
    assert result.notices == []
    marker = json.loads((_org() / local.MARKER).read_text(encoding="utf-8"))
    version = json.loads((_org() / "version.json").read_text(encoding="utf-8"))
    assert set(marker) == {"format", "installedAt", "from", "digest"}
    assert marker["format"] == 1 and marker["from"] == "pack.zip" and marker["digest"] == version["digest"]
    assert marker["installedAt"].endswith("Z") and len(marker["installedAt"]) == 20
    assert _leftovers() == []
    state = local.local_state()
    assert state.mode == "installed" and state.installed == marker and state.problems == []
    assert state.layer.name == "Acme" and list(state.layer.styles) == ["acme-standard"]
    assert local.local_layer() is state.layer


def test_installing_another_version_replaces_the_pack(tmp_path):
    local.install(_pack_zip(tmp_path), _BUILTIN)
    result = local.install(_v2(tmp_path), _BUILTIN)
    assert (result.version, result.same) == ("2026.12.2", False)
    assert local.local_state().layer.version == "2026.12.2"
    assert json.loads((_org() / local.MARKER).read_text(encoding="utf-8"))["from"] == "v2.zip"
    assert _leftovers() == []


def _with_member(path: Path, name: str, data: bytes) -> Path:
    with zipfile.ZipFile(path, "a") as zf:
        zf.writestr(name, data)
    return path


@pytest.mark.parametrize("case", ["bad manifest", "member leaving the pack", "svg with a script", "not a zip"])
def test_a_refused_zip_leaves_the_installed_pack_as_it_was(tmp_path, case):
    local.install(_pack_zip(tmp_path), _BUILTIN)
    before = _snapshot()
    if case == "bad manifest":
        bad, code = _pack_zip(tmp_path, "bad.zip", {"assets/acme/manifest.json": "{"}), "pack_invalid"
        expected = ["assets/acme/manifest.json: is not JSON"]
    elif case == "member leaving the pack":
        bad, code = _with_member(_pack_zip(tmp_path, "bad.zip"), "../x", b"x"), "archive_unsafe"
        expected = ["'../x': has a '..' segment"]
    elif case == "svg with a script":
        svg = _clean_svg().replace(b"</svg>", b"<script>x()</script></svg>")
        bad, code = _pack_zip(tmp_path, "bad.zip", {"assets/acme/logo.svg": svg}), "pack_invalid"
        expected = None
    else:
        bad, code = tmp_path / "bad.zip", "not_a_zip"
        bad.write_bytes(b"not a zip")
        expected = None
    with pytest.raises(local.InstallRefused) as refused:
        local.install(bad, _BUILTIN)
    assert refused.value.code == code and refused.value.reasons
    if expected is not None:
        assert refused.value.reasons == expected
    if case == "svg with a script":
        assert len(refused.value.reasons) == 1
        assert refused.value.reasons[0].startswith("assets/acme/logo.svg: SVG contains active content")
    assert _snapshot() == before
    assert _leftovers() == []


def test_the_same_pack_is_not_swapped_in_again(tmp_path):
    zip_path = _pack_zip(tmp_path)
    local.install(zip_path, _BUILTIN)
    marker = (_org() / local.MARKER).read_bytes()
    inode = _org().stat().st_ino
    result = local.install(zip_path, _BUILTIN)
    assert result.same and (result.name, result.version) == ("Acme", "2026.12.1")
    assert (_org() / local.MARKER).read_bytes() == marker and _org().stat().st_ino == inode
    assert _leftovers() == []


def test_install_is_refused_when_org_dir_is_set(tmp_path):
    _set_org_dir(tmp_path / "kept")
    with pytest.raises(local.InstallRefused) as refused:
        local.install(_pack_zip(tmp_path), _BUILTIN)
    assert refused.value.code == "managed_elsewhere" and str(tmp_path / "kept") in refused.value.message
    assert not _org().exists() and _leftovers() == []


def test_a_held_lock_makes_install_busy_and_removes_its_staging(tmp_path, monkeypatch):
    monkeypatch.setattr(local, "LOCK_TIMEOUT", 0.1)
    (_home() / ".org.lock").mkdir(parents=True)
    with pytest.raises(local.InstallRefused) as refused:
        local.install(_pack_zip(tmp_path), _BUILTIN)
    assert refused.value.code == "busy"
    assert _leftovers() == [".org.lock"] and not _org().exists()


def test_a_stale_lock_is_taken_over(tmp_path):
    lock = _home() / ".org.lock"
    lock.mkdir(parents=True)
    os.utime(lock, (time.time() - local.LOCK_STALE_AFTER - 5,) * 2)
    assert not local.install(_pack_zip(tmp_path), _BUILTIN).same
    assert _leftovers() == []


def test_a_swap_stopped_between_the_renames_is_put_right(tmp_path):
    zip_path = _pack_zip(tmp_path)
    local.install(zip_path, _BUILTIN)
    os.rename(_org(), _home() / ".org-old-00000000000000aa")
    assert local.local_state().mode == "none"
    assert local.install(zip_path, _BUILTIN).same
    assert (_org() / local.MARKER).is_file() and _leftovers() == []


def test_a_failed_second_rename_puts_the_previous_pack_back(tmp_path, monkeypatch, capsys):
    local.install(_pack_zip(tmp_path), _BUILTIN)
    before = _snapshot()
    rename = os.rename

    def failing(src, dst):
        if Path(dst) == _org() and Path(src).name == "pack":
            raise OSError(28, "No space left on device")
        rename(src, dst)

    monkeypatch.setattr(os, "rename", failing)
    with pytest.raises(local.InstallRefused) as refused:
        local.install(_v2(tmp_path), _BUILTIN)
    assert refused.value.code == "storage_error"
    assert "ERROR: organisation pack: could not rename" in capsys.readouterr().err
    assert _snapshot() == before and _leftovers() == []


def _failing_marker(monkeypatch) -> None:
    replace = os.replace

    def failing(src, dst):
        if Path(dst).name == local.MARKER:
            raise OSError(28, "No space left on device")
        replace(src, dst)

    monkeypatch.setattr(os, "replace", failing)


def test_a_failed_marker_write_puts_the_previous_pack_back(tmp_path, monkeypatch, capsys):
    local.install(_pack_zip(tmp_path), _BUILTIN)
    before = _snapshot()
    _failing_marker(monkeypatch)
    with pytest.raises(local.InstallRefused) as refused:
        local.install(_v2(tmp_path), _BUILTIN)
    assert refused.value.code == "storage_error"
    assert "ERROR: organisation pack: could not write" in capsys.readouterr().err
    assert _snapshot() == before and _leftovers() == []


def test_a_rollback_that_fails_too_keeps_the_previous_pack(tmp_path, monkeypatch):
    local.install(_pack_zip(tmp_path), _BUILTIN)
    before = _snapshot()
    _failing_marker(monkeypatch)
    rename = os.rename

    def failing(src, dst):
        if Path(src) == _org() and Path(dst).name == "pack":
            raise OSError(5, "Input/output error")
        rename(src, dst)

    monkeypatch.setattr(os, "rename", failing)
    with pytest.raises(local.InstallRefused):
        local.install(_v2(tmp_path), _BUILTIN)
    olds = [p for p in _home().iterdir() if p.name.startswith(".org-old-")]
    assert len(olds) == 1
    assert {p.relative_to(olds[0]).as_posix(): p.read_bytes() for p in olds[0].rglob("*") if p.is_file()} == before
    assert local.local_state().mode == "unmarked"


def test_a_file_in_use_on_windows_is_retried_then_busy(tmp_path, monkeypatch):
    local.install(_pack_zip(tmp_path), _BUILTIN)
    before = _snapshot()
    calls = []

    def in_use(src, dst):
        calls.append(dst)
        raise PermissionError(13, "in use")

    v2 = _v2(tmp_path)
    with monkeypatch.context() as patched:
        patched.setattr(local.sys, "platform", "win32")
        patched.setattr(local, "RENAME_RETRY_INTERVAL", 0)
        patched.setattr(os, "rename", in_use)
        with pytest.raises(local.InstallRefused) as refused:
            local.install(v2, _BUILTIN)
    assert refused.value.code == "busy" and len(calls) == local.RENAME_RETRIES + 1
    assert _snapshot() == before


def test_another_install_during_the_build_leaves_this_staging(tmp_path, monkeypatch):
    first, second = _pack_zip(tmp_path), _v2(tmp_path)
    real_build = builder.build
    seen = []

    def building(src, out, builtin=None):
        if not seen:
            seen.append(out.parent)
            local.install(second, _BUILTIN)
            assert out.parent.is_dir()
        return real_build(src, out, builtin)

    monkeypatch.setattr(local, "build", building)
    result = local.install(first, _BUILTIN)
    assert result.version == "2026.12.1" and not result.same
    assert local.local_state().layer.version == "2026.12.1"
    assert not seen[0].exists() and _leftovers() == []


def test_only_leftovers_older_than_an_hour_are_removed(tmp_path):
    _home().mkdir(parents=True)
    names = [".org-staging-00000000000000aa", ".org-old-00000000000000bb", ".org-removed-00000000000000cc"]
    for name in names:
        (_home() / name).mkdir()
        os.utime(_home() / name, (time.time() - local.LEFTOVER_AGE - 60,) * 2)
    fresh = _home() / ".org-staging-00000000000000dd"
    fresh.mkdir()
    local.install(_pack_zip(tmp_path), _BUILTIN)
    assert _leftovers() == [fresh.name]


def test_remove_deletes_the_pack(tmp_path):
    local.install(_pack_zip(tmp_path), _BUILTIN)
    assert local.local_state().mode == "installed"
    local.remove()
    assert not _org().exists() and _leftovers() == []
    assert local.local_state().mode == "none"
    with pytest.raises(local.InstallRefused) as refused:
        local.remove()
    assert refused.value.code == "not_installed"


def test_remove_deletes_a_previous_pack_left_behind(tmp_path):
    local.install(_pack_zip(tmp_path), _BUILTIN)
    shutil.copytree(_org(), _home() / ".org-old-00000000000000aa")
    local.remove()
    assert not _org().exists() and _leftovers() == []
    with pytest.raises(local.InstallRefused) as refused:
        local.remove()
    assert refused.value.code == "not_installed"


def test_remove_without_a_config_dir_is_not_installed():
    assert not _home().exists()
    with pytest.raises(local.InstallRefused) as refused:
        local.remove()
    assert refused.value.code == "not_installed" and not _home().exists()


# --- reading -------------------------------------------------------------------------------

def test_no_folder_is_no_pack():
    state = local.local_state()
    assert (state.mode, state.layer, state.problems, state.notices) == ("none", None, [], [])
    assert state.location == _org()


def test_a_folder_without_the_marker_is_not_read():
    _pack(_org())
    state = local.local_state()
    assert (state.mode, state.layer, state.problems) == ("unmarked", None, [])
    assert state.notices == [f"{_org()} was not installed with sdpm org install and is not read; "
                             "install the pack with: sdpm org install <zip>"]


def test_org_dir_is_read_in_folder_mode_and_a_changed_svg_is_left_out(tmp_path, capsys):
    root = _pack(tmp_path / "kept", {"assets/acme/logo.svg": _changed_svg()})
    _set_org_dir(root)
    state = local.local_state()
    assert state.mode == "folder" and state.location == root and state.installed is None
    assert list(state.layer.sources["acme"][1].items) == ["photo"]
    assert len(state.problems) == 1 and state.problems[0].startswith("assets/acme/logo.svg: ")
    assert capsys.readouterr().err == f"WARNING: organisation pack {root}: {state.problems[0]}\n"


def test_a_warning_is_printed_once_per_fingerprint(tmp_path, monkeypatch, capsys):
    root = _pack(tmp_path / "kept", {"assets/acme/logo.svg": _changed_svg()})
    _set_org_dir(root)
    monkeypatch.setattr(local, "RECHECK_SECONDS", 0)
    first = local.local_state()
    assert capsys.readouterr().err.count("WARNING") == 1
    assert local.local_state() is first
    assert capsys.readouterr().err == ""
    (root / "README.md").write_text("# Acme pack, again\n", encoding="utf-8")
    assert local.local_state() is not first
    assert capsys.readouterr().err.count("WARNING") == 1


def test_an_org_dir_that_is_not_a_folder_is_a_problem(tmp_path):
    _set_org_dir(tmp_path / "missing")
    state = local.local_state()
    assert (state.mode, state.layer) == ("folder", None)
    assert state.problems == [f"org_dir {tmp_path / 'missing'} is not a folder"]


def test_a_relative_org_dir_is_a_problem(tmp_path, monkeypatch):
    _pack(tmp_path / "kept")
    monkeypatch.chdir(tmp_path)
    _set_org_dir("kept")
    state = local.local_state()
    assert (state.mode, state.layer) == ("folder", None)
    assert state.problems == ["org_dir kept is not an absolute path; write the folder's full path in config.json"]


def test_a_broken_pack_yaml_gives_no_layer(tmp_path):
    root = _pack(tmp_path / "kept", {"pack.yaml": "format: 1\n"})
    _set_org_dir(root)
    state = local.local_state()
    assert state.layer is None and state.problems


def test_an_org_dir_with_too_many_files_is_not_read(tmp_path, monkeypatch):
    monkeypatch.setattr(local.limits, "MAX_FILES", 3)
    _set_org_dir(_pack(tmp_path / "kept"))
    state = local.local_state()
    assert state.layer is None and state.problems == [f"{tmp_path / 'kept'}: holds more than 3 files and is not read"]


def test_a_new_fingerprint_reads_the_pack_again(tmp_path, monkeypatch):
    local.install(_pack_zip(tmp_path), _BUILTIN)
    monkeypatch.setattr(local, "RECHECK_SECONDS", 0)
    first = local.local_state()
    assert local.local_state() is first
    (_org() / "pack.yaml").write_text('format: 1\nname: Acme\nversion: "9"\n', encoding="utf-8")
    marker = _org() / local.MARKER
    marker.write_text(marker.read_text(encoding="utf-8") + " ", encoding="utf-8")
    assert local.local_state().layer.version == "9"


def test_within_the_recheck_window_the_marker_is_not_looked_at(tmp_path, monkeypatch):
    local.install(_pack_zip(tmp_path), _BUILTIN)
    clock = [100.0]
    monkeypatch.setattr(local, "time", SimpleNamespace(monotonic=lambda: clock[0], time=time.time, sleep=time.sleep))
    stats = []
    real_stat = os.stat

    def counting(path, *args, **kwargs):
        if str(path).endswith(local.MARKER):
            stats.append(path)
        return real_stat(path, *args, **kwargs)

    first = local.local_state()
    monkeypatch.setattr(os, "stat", counting)
    clock[0] += local.RECHECK_SECONDS - 0.1
    assert local.local_state() is first and stats == []
    clock[0] += 0.2
    assert local.local_state() is first and len(stats) == 1


def test_another_config_dir_is_read_at_once(tmp_path, monkeypatch):
    local.install(_pack_zip(tmp_path), _BUILTIN)
    assert local.local_state().mode == "installed"
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "other"))
    monkeypatch.setenv("APPDATA", str(tmp_path / "other"))
    assert local.local_state().mode == "none"


# --- the views -----------------------------------------------------------------------------

def test_org_view_without_a_pack():
    assert org_view(None) == {"pack": None, "defaults": {"style": None, "template": None, "theme": None},
                              "themes": {"hidden": [], "items": []}}


def test_org_view_and_local_view_of_an_installed_pack(tmp_path):
    policy = ("format: 1\nhide:\n  themes: [mono]\ndefaultStyle: acme-standard\ndefaultTemplate: acme-16x9\n"
              "defaultTheme: acme\n")
    local.install(_pack_zip(tmp_path, changes={"policy.yaml": policy}), _BUILTIN)
    state = local.local_state()
    view = org_view(state.layer)
    assert view["pack"] == {"name": "Acme", "version": "2026.12.1", "description": "Acme decks"}
    assert view["defaults"] == {"style": "acme-standard", "template": "acme-16x9", "theme": "acme"}
    assert view["themes"]["hidden"] == ["mono"]
    [item] = view["themes"]["items"]
    assert set(item) == {"id", "name", "kind", "chrome", "swatch", "tokens"}
    assert (item["id"], item["kind"]) == ("acme", "org") and set(item["tokens"]) == {"dark", "light"}
    assert local_view(state) == {"mode": "installed", "location": str(_org()),
                                 "installedAt": state.installed["installedAt"], "problems": [], "notices": []}
    json.dumps(view)


# --- the commands --------------------------------------------------------------------------

def test_the_install_status_and_remove_commands(tmp_path, capsys):
    zip_path = _pack_zip(tmp_path)
    assert command.main(["install", str(zip_path)]) == 0
    assert capsys.readouterr().out == "Installed Acme v2026.12.1 (1 style, 1 template, 1 theme, 1 asset source)\n"
    assert command.main(["install", str(zip_path)]) == 0
    assert capsys.readouterr().out == "Acme v2026.12.1 is already installed\n"

    assert command.main(["status"]) == 0
    day = json.loads((_org() / local.MARKER).read_text(encoding="utf-8"))["installedAt"][:10]
    assert capsys.readouterr().out == f"Acme v2026.12.1 (installed {day})\n  location {_org()}\n  mode installed\n"
    assert command.main(["status", "--json"]) == 0
    shown = json.loads(capsys.readouterr().out)
    assert shown["mode"] == "installed" and shown["location"] == str(_org())
    assert shown["pack"] == {"name": "Acme", "version": "2026.12.1", "description": "Acme decks"}

    assert command.main(["remove"]) == 0
    assert capsys.readouterr().out == "Removed the organisation pack.\n"
    assert command.main(["remove"]) == 0
    assert capsys.readouterr().out == "No organisation pack is installed.\n"
    assert command.main(["status"]) == 0
    assert capsys.readouterr().out == f"No organisation pack.\n  location {_org()}\n  mode none\n"
    assert json.loads((command.main(["status", "--json"]), capsys.readouterr().out)[1])["pack"] is None


def test_the_install_command_prints_every_reason_of_a_refusal(tmp_path, capsys):
    bad = _pack_zip(tmp_path, "bad.zip", {"assets/acme/manifest.json": "{", "templates/acme-16x9.md": "x" * 501})
    assert command.main(["install", str(bad)]) == 1
    err = capsys.readouterr().err.splitlines()
    assert sorted(line for line in err if line.startswith("problem: ")) == [
        "problem: assets/acme/manifest.json: is not JSON",
        "problem: templates/acme-16x9.md: The description is at most 500 characters"]
    assert err[-1] == "pack_invalid: bad.zip: 2 problems; nothing was installed"


def test_the_install_command_with_a_missing_zip_is_a_usage_error(tmp_path, capsys):
    assert command.main(["install", str(tmp_path / "missing.zip")]) == 2
    assert "no such file or folder" in capsys.readouterr().err


def test_the_remove_command_fails_when_busy(tmp_path, monkeypatch, capsys):
    local.install(_pack_zip(tmp_path), _BUILTIN)
    monkeypatch.setattr(local, "LOCK_TIMEOUT", 0.05)
    (_home() / ".org.lock").mkdir()
    assert command.main(["remove"]) == 1
    assert capsys.readouterr().err.startswith("busy: ")
    shutil.rmtree(_home() / ".org.lock")
    assert _org().is_dir()


def test_the_status_command_shows_problems_and_notices(tmp_path, capsys):
    _set_org_dir(_pack(tmp_path / "kept", {"assets/acme/logo.svg": _changed_svg()}))
    assert command.main(["status"]) == 0
    captured = capsys.readouterr()
    out = captured.out.splitlines()
    assert out[:3] == ["Acme v2026.12.1", f"  location {tmp_path / 'kept'}", "  mode folder"]
    assert len(out) == 4 and out[3].startswith("problem: assets/acme/logo.svg: ")
    assert captured.err == ""  # the problem is printed once, not also as a WARNING


# --- sdpm doctor -----------------------------------------------------------------------------

_DOCTOR = Path(__file__).resolve().parents[1] / "scripts" / "doctor.py"


def _doctor() -> tuple[int, list[str], str]:
    """``scripts/doctor.py`` run under this test's config dir: its exit code, its pack section and stderr."""
    import subprocess
    import sys

    env = {**os.environ, "NO_COLOR": "1"}
    done = subprocess.run([sys.executable, str(_DOCTOR)], capture_output=True, text=True, env=env, check=False)
    lines = done.stdout.splitlines()
    start = lines.index("Organisation pack:")
    section = []
    for line in lines[start + 1:]:
        if not line.startswith("  "):
            break
        section.append(line.strip())
    return done.returncode, section, done.stderr


def test_doctor_shows_no_pack():
    assert _doctor()[1] == ["✓ none installed"]


def test_doctor_fails_on_an_org_dir_that_is_not_a_folder(tmp_path):
    _set_org_dir(tmp_path / "missing")
    code, section, err = _doctor()
    assert code == 1
    assert section == [f"✗ org_dir {tmp_path / 'missing'} is not a folder"]
    assert "WARNING" not in err


def test_doctor_warns_about_a_folder_without_the_marker():
    (_org() / "styles").mkdir(parents=True)
    section = _doctor()[1]
    assert len(section) == 1 and section[0].startswith(f"! {_org()} was not installed with sdpm org install")
    assert section[0].endswith("sdpm org install <zip>")
