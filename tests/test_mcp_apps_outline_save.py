# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Where ``save_outline`` puts the outline: each server's ``DeckAccess`` (no MCP session).

The rules of the operation (what it refuses before it opens a deck) are in
tests/test_mcp_apps_deck.py; the operation through each server's ``app_action``, with the
remote server's own permission check, is in tests/test_mcp_apps_servers.py. Here: the Local
server's folder (the file's place is fixed, links are refused, the write goes through a
temporary file, line ends are kept) and the remote server's S3 key and deck record.
"""

from __future__ import annotations

import errno
import importlib.util
import logging
import os
import sys
from pathlib import Path

import pytest
from tools import deck_access as remote_access  # servers/remote (tests/conftest.py)

from sdpm.tools.apps import deck
from shared.schema import OUTLINE_MAX_BYTES, validate_outline_content

_ROOT = Path(__file__).resolve().parents[1]
CRLF = b"# Deck\r\n## Part one\r\n- [cover] The cover\r\n  - body: title\r\n- [why] \xe3\x81\xaa\xe3\x81\x9c\r\n"


def _load_local():
    spec = importlib.util.spec_from_file_location(
        "sdpm_local_deck_access_outline_test", _ROOT / "servers" / "local" / "deck_access.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


local_access = _load_local()
LOCAL = local_access.ACCESS


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    """A local deck with an outline, and a folder beside it that is not the deck's."""
    deck_dir = tmp_path / "deck"
    (deck_dir / "specs").mkdir(parents=True)
    (deck_dir / "deck.json").write_text("{}", encoding="utf-8")
    (deck_dir / "specs" / "outline.md").write_bytes(b"- [a] old\n")
    (tmp_path / "elsewhere").mkdir()
    (tmp_path / "elsewhere" / "outline.md").write_bytes(b"not the deck's\n")
    return deck_dir


def _tree(root: Path) -> dict[str, bytes | None]:
    """Every entry under ``root``: a file's bytes, None for a folder or a link."""
    return {
        str(p.relative_to(root)): p.read_bytes() if p.is_file() and not p.is_symlink() else None
        for p in sorted(root.rglob("*"))
    }


def _link(link: Path, to: Path, folder: bool = False) -> None:
    try:
        link.symlink_to(to, target_is_directory=folder)
    except OSError:
        pytest.skip("this user cannot create symlinks")


# --- the limit ---------------------------------------------------------------------------


def test_the_limit_is_the_web_uis() -> None:
    assert deck.MAX_OUTLINE_BYTES == OUTLINE_MAX_BYTES


@pytest.mark.parametrize("content", [
    None, 3, ["- [a] b"], "- [a] b\x00", "x" * (OUTLINE_MAX_BYTES + 1), "あ" * (OUTLINE_MAX_BYTES // 3 + 1),
    "x" * OUTLINE_MAX_BYTES, "- [a] b\n",
])
def test_what_the_web_ui_refuses_is_refused_and_what_it_takes_is_taken(content, folder) -> None:
    """The Web UI's API and the view's operation write the same file, so they take the same text."""
    if validate_outline_content(content) is None:
        assert deck.save_outline(str(folder), "", content, LOCAL)["bytes"] == len(content.encode("utf-8"))
    else:
        with pytest.raises(ValueError):
            deck.save_outline(str(folder), "", content, LOCAL)
        assert (folder / "specs" / "outline.md").read_bytes() == b"- [a] old\n"


# --- Local: the deck folder --------------------------------------------------------------


def test_local_writes_the_bytes_and_leaves_no_other_file(folder: Path) -> None:
    text = "- [a] new\r\n- [b] 追加\n"
    got = deck.save_outline(str(folder), "- [a] old\n", text, LOCAL)
    assert got == {"bytes": len(text.encode("utf-8")), "replaced": False}
    assert _tree(folder) == {"deck.json": b"{}", "specs": None, "specs/outline.md": text.encode("utf-8")}


def test_local_makes_the_specs_folder_of_a_deck_without_one(tmp_path: Path) -> None:
    deck_dir = tmp_path / "bare"
    deck_dir.mkdir()
    (deck_dir / "deck.json").write_text("{}", encoding="utf-8")
    assert deck.save_outline(str(deck_dir), "", "- [a] first\n", LOCAL) == {"bytes": 12, "replaced": False}
    assert _tree(deck_dir) == {"deck.json": b"{}", "specs": None, "specs/outline.md": b"- [a] first\n"}


def test_local_reaches_a_deck_through_a_link_and_writes_inside_it(folder: Path, tmp_path: Path) -> None:
    """``deck_id`` names a folder, as for every local deck tool; the outline stays in that deck."""
    _link(tmp_path / "linked", folder, folder=True)
    deck.save_outline(str(tmp_path / "linked"), "- [a] old\n", "- [a] new\n", LOCAL)
    assert (folder / "specs" / "outline.md").read_bytes() == b"- [a] new\n"


@pytest.mark.parametrize("where", ["a folder without deck.json", "the folder above the deck", "nothing there",
                                   "a file", "a path that climbs out of the deck"])
def test_local_refuses_what_is_not_a_deck_and_creates_nothing(where: str, folder: Path, tmp_path: Path) -> None:
    deck_id = {
        "a folder without deck.json": tmp_path / "elsewhere",
        "the folder above the deck": tmp_path,
        "nothing there": tmp_path / "missing",
        "a file": folder / "deck.json",
        "a path that climbs out of the deck": folder / ".." / "elsewhere",
    }[where]
    before = _tree(tmp_path)
    with pytest.raises(ValueError, match="No deck at "):
        deck.save_outline(str(deck_id), "", "- [a] mine\n", LOCAL)
    assert _tree(tmp_path) == before
    assert LOCAL.writable(str(deck_id)) is False


def test_local_refuses_a_specs_folder_that_is_a_link_out_of_the_deck(folder: Path, tmp_path: Path) -> None:
    (folder / "specs" / "outline.md").unlink()
    (folder / "specs").rmdir()
    _link(folder / "specs", tmp_path / "elsewhere", folder=True)
    before = _tree(tmp_path)
    with pytest.raises(ValueError, match="the outline cannot be written here"):
        deck.save_outline(str(folder), "", "- [a] mine\n", LOCAL)
    assert _tree(tmp_path) == before
    assert (tmp_path / "elsewhere" / "outline.md").read_bytes() == b"not the deck's\n"


def test_local_refuses_a_specs_folder_that_is_a_link_to_nowhere(folder: Path, tmp_path: Path) -> None:
    (folder / "specs" / "outline.md").unlink()
    (folder / "specs").rmdir()
    _link(folder / "specs", tmp_path / "not-made-yet", folder=True)
    with pytest.raises(ValueError, match="the outline cannot be written here"):
        deck.save_outline(str(folder), "", "- [a] mine\n", LOCAL)
    assert not (tmp_path / "not-made-yet").exists()  # nothing is made through the link


def test_local_refuses_an_outline_that_is_a_link_out_of_the_deck(folder: Path, tmp_path: Path) -> None:
    (folder / "specs" / "outline.md").unlink()
    _link(folder / "specs" / "outline.md", tmp_path / "elsewhere" / "outline.md")
    before = _tree(tmp_path)
    # The view read the linked file as the outline, so ``base`` is that text.
    with pytest.raises(ValueError, match="the outline cannot be written here"):
        deck.save_outline(str(folder), "not the deck's\n", "- [a] mine\n", LOCAL)
    assert _tree(tmp_path) == before
    assert (tmp_path / "elsewhere" / "outline.md").read_bytes() == b"not the deck's\n"
    assert (folder / "specs" / "outline.md").is_symlink()


def test_local_refuses_an_outline_that_is_a_link_to_nowhere(folder: Path, tmp_path: Path) -> None:
    (folder / "specs" / "outline.md").unlink()
    _link(folder / "specs" / "outline.md", tmp_path / "elsewhere" / "not-made-yet.md")
    with pytest.raises(ValueError, match="the outline cannot be written here"):
        deck.save_outline(str(folder), "", "- [a] mine\n", LOCAL)
    assert not (tmp_path / "elsewhere" / "not-made-yet.md").exists()


def test_local_refuses_a_link_that_stays_inside_the_deck_too(folder: Path) -> None:
    """One rule, no exceptions to reason about: the outline is a file of its own, at its own place."""
    (folder / "notes.md").write_bytes(b"notes\n")
    (folder / "specs" / "outline.md").unlink()
    _link(folder / "specs" / "outline.md", folder / "notes.md")
    with pytest.raises(ValueError, match="the outline cannot be written here"):
        deck.save_outline(str(folder), "notes\n", "- [a] mine\n", LOCAL)
    assert (folder / "notes.md").read_bytes() == b"notes\n"


def test_local_refuses_an_outline_that_is_not_a_file(folder: Path) -> None:
    (folder / "specs" / "outline.md").unlink()
    (folder / "specs" / "outline.md").mkdir()
    with pytest.raises(ValueError, match="the outline cannot be written here"):
        deck.save_outline(str(folder), "", "- [a] mine\n", LOCAL)
    assert (folder / "specs" / "outline.md").is_dir() and list((folder / "specs").iterdir()) == [
        folder / "specs" / "outline.md"]


def test_local_refuses_a_specs_that_is_not_a_folder(folder: Path) -> None:
    (folder / "specs" / "outline.md").unlink()
    (folder / "specs").rmdir()
    (folder / "specs").write_bytes(b"a file where the folder goes")
    with pytest.raises(ValueError, match="the outline cannot be written here"):
        deck.save_outline(str(folder), "", "- [a] mine\n", LOCAL)
    assert (folder / "specs").read_bytes() == b"a file where the folder goes"


def test_local_write_that_fails_keeps_the_outline_and_leaves_no_temporary_file(
    folder: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    replaced: list[tuple[str, str]] = []

    def no_space(src, dst):
        replaced.append((str(src), str(dst)))
        raise OSError(errno.ENOSPC, os.strerror(errno.ENOSPC))

    monkeypatch.setattr(local_access.os, "replace", no_space)
    with pytest.raises(ValueError) as refused:
        deck.save_outline(str(folder), "- [a] old\n", "- [a] new\n", LOCAL)
    monkeypatch.undo()
    assert str(refused.value) == f"the outline could not be written: {os.strerror(errno.ENOSPC)}"
    # The temporary file was made in the deck's own specs folder, and is gone.
    (src, dst), = replaced
    assert Path(src).parent == Path(dst).parent == Path(os.path.realpath(folder / "specs"))
    assert Path(src).name.startswith(".outline.md.") and Path(src).name.endswith(".tmp")
    assert _tree(folder) == {"deck.json": b"{}", "specs": None, "specs/outline.md": b"- [a] old\n"}


@pytest.mark.skipif(os.name == "nt" or (hasattr(os, "geteuid") and os.geteuid() == 0),
                    reason="needs a folder this user cannot write to")
def test_local_write_into_a_folder_it_may_not_write_to_gives_the_systems_reason(folder: Path) -> None:
    (folder / "specs").chmod(0o555)
    try:
        with pytest.raises(ValueError) as refused:
            deck.save_outline(str(folder), "- [a] old\n", "- [a] new\n", LOCAL)
    finally:
        (folder / "specs").chmod(0o755)
    assert str(refused.value) == f"the outline could not be written: {os.strerror(errno.EACCES)}"
    assert (folder / "specs" / "outline.md").read_bytes() == b"- [a] old\n"


@pytest.mark.skipif(os.name == "nt", reason="needs POSIX permission bits")
def test_local_save_keeps_the_outlines_permission_and_a_new_one_gets_the_default(
    folder: Path, tmp_path: Path,
) -> None:
    outline = folder / "specs" / "outline.md"
    outline.chmod(0o600)
    deck.save_outline(str(folder), "- [a] old\n", "- [a] new\n", LOCAL)
    assert outline.read_bytes() == b"- [a] new\n"
    assert outline.stat().st_mode & 0o777 == 0o600
    fresh = tmp_path / "fresh"
    fresh.mkdir()
    (fresh / "deck.json").write_text("{}", encoding="utf-8")
    umask = os.umask(0)
    os.umask(umask)
    deck.save_outline(str(fresh), "", "- [a] first\n", LOCAL)
    assert (fresh / "specs" / "outline.md").stat().st_mode & 0o777 == 0o666 & ~umask


def test_local_writable_is_having_a_deck_json(folder: Path, tmp_path: Path) -> None:
    assert LOCAL.writable(str(folder)) is True
    assert deck.deck_view(str(folder), LOCAL)["writable"] is True
    assert LOCAL.writable(str(tmp_path / "elsewhere")) is False


# --- line ends ---------------------------------------------------------------------------


class _Storage:
    """The remote server's storage, as far as the outline goes."""

    pptx_bucket = "pptx-test"

    def __init__(self, objects: dict[str, bytes] | None = None) -> None:
        self.objects = dict(objects or {})
        self.downloads: list[str] = []
        self.uploads: list[tuple[str, bytes, str]] = []
        self.updates: list[tuple[str, str, dict]] = []
        self.update_fails = False

    def download_file_from_pptx_bucket(self, key: str) -> bytes:
        self.downloads.append(key)
        return self.objects[key]

    def list_files(self, prefix: str, bucket: str = "") -> list[str]:
        return sorted(k for k in self.objects if k.startswith(prefix))

    def upload_file(self, key: str, data: bytes, content_type: str = "", tagging: str = "") -> None:
        self.uploads.append((key, data, content_type))
        self.objects[key] = data

    def update_deck(self, deck_id: str, user_id: str, updates: dict, **_) -> dict:
        if self.update_fails:
            raise RuntimeError("the table is throttled")
        self.updates.append((deck_id, user_id, updates))
        return {}


def _remote(storage: _Storage, owner_of: tuple[str, ...] = ("d1",), checks: list | None = None):
    """The remote ``DeckAccess`` for a caller ``u1`` who owns ``owner_of`` and may read anything."""

    def check(deck_id: str, action: str) -> None:
        if checks is not None:
            checks.append((deck_id, action))
        if action != "read" and deck_id not in owner_of:
            raise ValueError(f"Access denied: Role 'viewer' cannot perform '{action}' on deck '{deck_id}'")

    return remote_access.make(
        lambda: storage, check, can_write=lambda deck_id: deck_id in owner_of, user_id=lambda: "u1")


def test_a_crlf_outline_reads_the_same_on_both_servers_and_saves_back_byte_for_byte(folder: Path) -> None:
    (folder / "specs" / "outline.md").write_bytes(CRLF)
    (folder / "specs" / "brief.md").write_bytes(b"line one\r\nline two\r\n")
    storage = _Storage({"decks/d1/deck.json": b"{}", "decks/d1/specs/outline.md": CRLF,
                        "decks/d1/specs/brief.md": b"line one\r\nline two\r\n"})
    remote = _remote(storage)
    for rel in ("specs/outline.md", "specs/brief.md"):
        assert LOCAL.read_text(str(folder), rel) == remote.read_text("d1", rel)
    loaded = LOCAL.read_text(str(folder), "specs/outline.md")
    assert loaded == CRLF.decode("utf-8") and "\r\n" in loaded
    assert deck.deck_view(str(folder), LOCAL)["outline_text"] == loaded == deck.deck_view("d1", remote)["outline_text"]
    # A view that saves what it loaded changes nothing, on either server.
    assert deck.save_outline(str(folder), loaded, loaded, LOCAL) == {"bytes": len(CRLF), "replaced": False}
    assert (folder / "specs" / "outline.md").read_bytes() == CRLF
    assert deck.save_outline("d1", loaded, loaded, remote) == {"bytes": len(CRLF), "replaced": False}
    assert storage.objects["decks/d1/specs/outline.md"] == CRLF
    # One edited line: the others keep their CRLF.
    edited = loaded.replace("The cover", "The cover, sharper")
    deck.save_outline(str(folder), loaded, edited, LOCAL)
    assert (folder / "specs" / "outline.md").read_bytes() == CRLF.replace(b"The cover", b"The cover, sharper")


def test_local_text_that_is_not_utf8_is_no_file(folder: Path) -> None:
    (folder / "specs" / "brief.md").write_bytes(b"\xff\xfe not utf-8")
    assert LOCAL.read_text(str(folder), "specs/brief.md") is None
    assert LOCAL.read_text(str(folder), "specs/../deck.json") is None  # only the deck's own four files


# --- Remote: the S3 key and the deck record ----------------------------------------------


def test_remote_writes_one_object_at_the_fixed_key_and_touches_the_deck(caplog) -> None:
    storage = _Storage({"decks/d1/specs/outline.md": b"- [a] old\n"})
    checks: list[tuple[str, str]] = []
    caplog.set_level(logging.INFO, logger="sdpm.deck_access")
    text = "- [a] new, 秘密の計画\n"
    got = deck.save_outline("d1", "- [a] old\n", text, _remote(storage, checks=checks))
    assert got == {"bytes": len(text.encode("utf-8")), "replaced": False}
    assert checks == [("d1", "edit_slide")]
    assert storage.uploads == [("decks/d1/specs/outline.md", text.encode("utf-8"), "text/markdown; charset=utf-8")]
    (deck_id, user, updates), = storage.updates
    assert (deck_id, user, list(updates)) == ("d1", "u1", ["updatedAt"]) and updates["updatedAt"].endswith("+00:00")
    # The log says which deck and how much, and nothing of what was written.
    assert [r.getMessage() for r in caplog.records] == [f"outline saved: deck='d1' bytes={got['bytes']}"]


def test_remote_refuses_a_caller_who_does_not_own_the_deck_before_anything_is_read_or_written() -> None:
    storage = _Storage({"decks/other/specs/outline.md": b"- [a] theirs\n", "decks/other/deck.json": b"{}"})
    checks: list[tuple[str, str]] = []
    access = _remote(storage, checks=checks)
    assert deck.deck_view("other", access)["writable"] is False  # the caller reads it
    checks.clear()
    storage.downloads.clear()
    with pytest.raises(ValueError, match="Access denied: Role 'viewer' cannot perform 'edit_slide' on deck 'other'"):
        deck.save_outline("other", "- [a] theirs\n", "- [a] mine\n", access)
    assert checks == [("other", "edit_slide")]
    assert storage.uploads == [] and storage.updates == [] and storage.downloads == []
    assert storage.objects["decks/other/specs/outline.md"] == b"- [a] theirs\n"


@pytest.mark.parametrize("deck_id", ["d1/../other", "../d1", "d1/specs", "other/../d1", "d1/", "/d1"])
def test_remote_takes_the_deck_id_as_it_is_so_a_path_in_it_names_no_deck_of_the_callers(deck_id: str) -> None:
    """The key is built from the very string the caller's ownership was checked for."""
    storage = _Storage({"decks/d1/specs/outline.md": b"- [a] mine\n", "decks/other/specs/outline.md": b"- [a] theirs\n"})
    before = dict(storage.objects)
    with pytest.raises(ValueError, match="Access denied"):
        deck.save_outline(deck_id, "", "- [a] overwritten\n", _remote(storage))
    assert storage.uploads == [] and storage.objects == before


def test_remote_save_stands_when_the_deck_record_cannot_be_touched(caplog) -> None:
    storage = _Storage()
    storage.update_fails = True
    caplog.set_level(logging.INFO, logger="sdpm.deck_access")
    assert deck.save_outline("d1", "", "- [a] new\n", _remote(storage)) == {"bytes": 10, "replaced": False}
    assert storage.objects["decks/d1/specs/outline.md"] == b"- [a] new\n"
    assert [(r.levelname, r.getMessage()) for r in caplog.records] == [
        ("WARNING", "outline saved, updatedAt not set: deck='d1' error=RuntimeError('the table is throttled')"),
        ("INFO", "outline saved: deck='d1' bytes=10"),
    ]


def test_remote_upload_that_fails_is_the_calls_failure() -> None:
    storage = _Storage()

    def down(**_):
        raise RuntimeError("S3 is down")

    storage.upload_file = down
    with pytest.raises(RuntimeError, match="S3 is down"):
        deck.save_outline("d1", "", "- [a] new\n", _remote(storage))
    assert storage.updates == []


def test_remote_writable_is_false_when_the_check_cannot_be_made() -> None:
    def broken(deck_id: str) -> bool:
        raise RuntimeError("no table")

    access = remote_access.make(lambda: _Storage(), lambda d, a: None, can_write=broken, user_id=lambda: "u1")
    assert access.writable("d1") is False
    truthy = remote_access.make(lambda: _Storage(), lambda d, a: None, can_write=lambda d: "yes", user_id=lambda: "u1")
    assert truthy.writable("d1") is False  # only the check's own True
