# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""sdpm.knowledge.orgpack.archive and .files: a pack zip or folder cannot reach outside the pack."""

import os
import stat
import zipfile

import pytest

from sdpm.knowledge.orgpack import limits
from sdpm.knowledge.orgpack.archive import ArchiveRefused, extract_safe
from sdpm.knowledge.orgpack.files import FolderPackFiles, PackEntry

_PACK_YAML = b'format: 1\nname: Acme\nversion: "1"\n'


def _zip(tmp_path, entries, name="pack.zip"):
    """A zip of ``entries``: ``(name, data)`` or ``(name, data, mode)``; ``mode`` goes in external_attr."""
    path = tmp_path / name
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for entry in entries:
            member, data, mode = (*entry, None) if len(entry) == 2 else entry
            info = zipfile.ZipInfo("placeholder")
            info.filename = member  # set after construction so no platform rewrites it
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = ((stat.S_IFREG | 0o644) if mode is None else mode) << 16
            zf.writestr(info, data)
    return path


def _refused(tmp_path, entries) -> ArchiveRefused:
    with pytest.raises(ArchiveRefused) as info:
        extract_safe(_zip(tmp_path, entries), tmp_path / "out")
    return info.value


def _unsafe(tmp_path, entries) -> list[str]:
    refused = _refused(tmp_path, entries)
    assert refused.code == "archive_unsafe"
    return refused.reasons


# --- accepted --------------------------------------------------------------------------


def test_pack_at_the_top_is_unpacked(tmp_path):
    root = extract_safe(_zip(tmp_path, [("pack.yaml", _PACK_YAML), ("styles/a.html", b"<p>a</p>")]),
                        tmp_path / "out")
    assert root == tmp_path / "out"
    assert (root / "styles" / "a.html").read_bytes() == b"<p>a</p>"


def test_a_single_wrapping_folder_is_accepted(tmp_path):
    zip_path = _zip(tmp_path, [("acme-main/", b"", stat.S_IFDIR | 0o755), ("acme-main/pack.yaml", _PACK_YAML),
                               ("acme-main/styles/a.html", b"x")])
    root = extract_safe(zip_path, tmp_path / "out")
    assert root == tmp_path / "out" / "acme-main"
    assert (root / "pack.yaml").read_bytes() == _PACK_YAML


def test_macosx_and_dot_names_are_skipped(tmp_path):
    zip_path = _zip(tmp_path, [("acme/pack.yaml", _PACK_YAML), ("__MACOSX/acme/._pack.yaml", b"junk"),
                               ("acme/.DS_Store", b"junk"), ("acme/.git/config", b"junk")])
    root = extract_safe(zip_path, tmp_path / "out")
    assert root == tmp_path / "out" / "acme"
    assert not (tmp_path / "out" / "__MACOSX").exists()
    assert not (root / ".DS_Store").exists()
    assert not (root / ".git").exists()


def test_mode_zero_counts_as_a_regular_file(tmp_path):
    root = extract_safe(_zip(tmp_path, [("pack.yaml", _PACK_YAML, 0)]), tmp_path / "out")
    assert (root / "pack.yaml").is_file()


def test_a_ratio_under_the_floor_is_accepted(tmp_path):
    root = extract_safe(_zip(tmp_path, [("pack.yaml", _PACK_YAML), ("zeros", b"\0" * (512 * 1024))]),
                        tmp_path / "out")
    assert (root / "zeros").stat().st_size == 512 * 1024


# --- refused ---------------------------------------------------------------------------


@pytest.mark.parametrize("member, reason", [
    ("../x", "'../x': has a '..' segment"),
    ("a/../../x", "'a/../../x': has a '..' segment"),
    ("/abs", "'/abs': is an absolute path"),
    ("C:/x", "'C:/x': starts with a drive name"),
    ("a\\b", "'a\\\\b': holds a backslash"),
    ("a\x01b", "'a\\x01b': holds a control character"),
])
def test_an_unsafe_name_is_refused(tmp_path, member, reason):
    assert _unsafe(tmp_path, [("pack.yaml", _PACK_YAML), (member, b"x")]) == [reason]
    assert not (tmp_path / "x").exists()


def test_every_unsafe_name_is_reported(tmp_path):
    reasons = _unsafe(tmp_path, [("pack.yaml", _PACK_YAML), ("../x", b"x"), ("/abs", b"x")])
    assert reasons == ["'../x': has a '..' segment", "'/abs': is an absolute path"]


def test_nothing_is_written_when_a_name_is_unsafe(tmp_path):
    _unsafe(tmp_path, [("pack.yaml", _PACK_YAML), ("../x", b"x")])
    assert not (tmp_path / "out" / "pack.yaml").exists()


def test_a_symlink_entry_is_refused(tmp_path):
    reasons = _unsafe(tmp_path, [("pack.yaml", _PACK_YAML), ("link", b"/etc/passwd", stat.S_IFLNK | 0o777)])
    assert reasons == ["'link': is a symbolic link"]


def test_a_fifo_entry_is_refused(tmp_path):
    reasons = _unsafe(tmp_path, [("pack.yaml", _PACK_YAML), ("pipe", b"", stat.S_IFIFO | 0o644)])
    assert reasons == ["'pipe': is not a regular file or folder"]


def test_a_ratio_bomb_is_refused(tmp_path):
    reasons = _unsafe(tmp_path, [("pack.yaml", _PACK_YAML), ("bomb", b"\0" * (2 * 1024 * 1024))])
    assert reasons == ["'bomb': unpacks to more than 100 times its compressed size"]


def test_total_over_the_limit_is_refused(tmp_path, monkeypatch):
    monkeypatch.setattr(limits, "MAX_UNPACKED_BYTES", 100)
    reasons = _unsafe(tmp_path, [("pack.yaml", _PACK_YAML), ("big", os.urandom(200))])
    assert reasons == ["the zip unpacks to more than 0 MiB"]


def test_count_over_the_limit_is_refused(tmp_path, monkeypatch):
    monkeypatch.setattr(limits, "MAX_FILES", 2)
    reasons = _unsafe(tmp_path, [("pack.yaml", _PACK_YAML), ("a", b"x"), ("b", b"x")])
    assert reasons == ["the zip holds more than 2 files"]


def test_a_zip_over_the_size_limit_is_refused(tmp_path, monkeypatch):
    monkeypatch.setattr(limits, "MAX_ZIP_BYTES", 10)
    reasons = _unsafe(tmp_path, [("pack.yaml", _PACK_YAML)])
    assert reasons == ["the zip is larger than 0 MiB"]


def test_names_that_differ_only_in_case_are_refused(tmp_path):
    reasons = _unsafe(tmp_path, [("pack.yaml", _PACK_YAML), ("styles/A.html", b"x"), ("styles/a.html", b"y")])
    assert reasons == ["'styles/a.html': has the same name as 'styles/A.html' apart from case"]


def test_no_pack_yaml_is_refused(tmp_path):
    assert _unsafe(tmp_path, [("styles/a.html", b"x")]) == [
        "pack.yaml is not at the top of the zip or of its one folder"]


def test_pack_yaml_two_folders_down_is_refused(tmp_path):
    assert _unsafe(tmp_path, [("a1/b1/pack.yaml", _PACK_YAML)]) == [
        "pack.yaml is not at the top of the zip or of its one folder"]


def test_pack_yaml_in_one_of_two_folders_is_refused(tmp_path):
    assert _unsafe(tmp_path, [("a1/pack.yaml", _PACK_YAML), ("b1/x", b"x")]) == [
        "pack.yaml is not at the top of the zip or of its one folder"]


def test_a_non_zip_is_refused_as_not_a_zip(tmp_path):
    path = tmp_path / "pack.zip"
    path.write_bytes(b"not a zip at all")
    with pytest.raises(ArchiveRefused) as info:
        extract_safe(path, tmp_path / "out")
    assert info.value.code == "not_a_zip"


def test_limits_are_the_design_numbers():
    assert (limits.MAX_FILES, limits.MAX_UNPACKED_BYTES, limits.MAX_ZIP_BYTES) == (5000, 500 << 20, 200 << 20)
    assert (limits.RATIO_FLOOR_BYTES, limits.MAX_RATIO) == (1 << 20, 100)


# --- FolderPackFiles -------------------------------------------------------------------


def _folder(tmp_path):
    root = tmp_path / "acme"
    (root / "styles").mkdir(parents=True)
    (root / "pack.yaml").write_bytes(_PACK_YAML)
    (root / "styles" / "a.html").write_bytes(b"<p>a</p>")
    (root / ".git").mkdir()
    (root / ".git" / "config").write_bytes(b"x")
    (root / "__MACOSX").mkdir()
    (root / "__MACOSX" / "x").write_bytes(b"x")
    return root


def test_folder_lists_regular_files_sorted(tmp_path):
    files = FolderPackFiles(_folder(tmp_path))
    assert files.entries() == [PackEntry("pack.yaml", len(_PACK_YAML)), PackEntry("styles/a.html", 8)]
    assert files.problems == []
    assert files.read("styles/a.html") == b"<p>a</p>"
    assert files.local_path("pack.yaml") == tmp_path / "acme" / "pack.yaml"


@pytest.mark.parametrize("path", ["missing.html", ".git/config", "../acme/pack.yaml", "styles"])
def test_folder_refuses_a_path_that_is_not_listed(tmp_path, path):
    files = FolderPackFiles(_folder(tmp_path))
    with pytest.raises(ValueError):
        files.read(path)
    with pytest.raises(ValueError):
        files.local_path(path)


def _symlink_or_skip(target, link, **kwargs):
    if not hasattr(os, "symlink"):
        pytest.skip("os.symlink is not available")
    try:
        os.symlink(target, link, **kwargs)
    except (OSError, NotImplementedError):
        pytest.skip("symbolic links cannot be created here")


def test_folder_refuses_a_symlink(tmp_path):
    root = _folder(tmp_path)
    secret = tmp_path / "secret.txt"
    secret.write_text("secret")
    _symlink_or_skip(secret, root / "styles" / "b.html")
    _symlink_or_skip(tmp_path, root / "templates", target_is_directory=True)
    files = FolderPackFiles(root)
    assert files.problems == ["styles/b.html: is a symbolic link", "templates: is a symbolic link"]
    assert [entry.path for entry in files.entries()] == ["pack.yaml", "styles/a.html"]
    with pytest.raises(ValueError):
        files.read("styles/b.html")


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="os.mkfifo is not available")
def test_folder_refuses_a_fifo(tmp_path):
    root = _folder(tmp_path)
    os.mkfifo(root / "pipe")
    files = FolderPackFiles(root)
    assert files.problems == ["pipe: is not a regular file"]
    assert "pipe" not in [entry.path for entry in files.entries()]
