# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Unpack a pack's zip without letting it write outside the folder it is unpacked into.

A zip can come from outside the organisation, so every member is checked before anything
is written: its name (NFC; no ``\\``, control character, drive, leading ``/`` or ``..``
segment), its type (a regular file or a folder; a symbolic link or any other type is
refused), names that differ only in case, and the number of files. Members are then
unpacked by streaming, counting the bytes actually written rather than trusting the sizes
in the zip's headers: the total, and the ratio of each large member to its compressed
size, are limited (:mod:`.limits`). Every target path is resolved and must lie inside the
destination.

Names whose first segment is ``__MACOSX`` or with a segment starting with ``.`` (``.git``,
``.DS_Store``) are skipped: they are not unpacked and not part of the pack.
"""

from __future__ import annotations

import os
import re
import stat
import unicodedata
import zipfile
from pathlib import Path

from . import limits

_CHUNK = 64 * 1024
_DRIVE = re.compile(r"[A-Za-z]:")


class ArchiveRefused(ValueError):
    """The zip was not unpacked; ``code`` is ``not_a_zip`` or ``archive_unsafe``.

    ``reasons`` holds one line per problem. Files already written stay in the destination;
    the caller removes the destination.
    """

    def __init__(self, code: str, reasons: list[str]):
        super().__init__("; ".join(reasons))
        self.code = code
        self.reasons = reasons


def is_skipped(path: str) -> bool:
    """Whether the pack-relative POSIX ``path`` is left out of a pack."""
    segments = path.strip("/").split("/")
    return segments[0] == "__MACOSX" or any(segment.startswith(".") for segment in segments)


def _name_problem(name: str) -> str | None:
    if "\\" in name:
        return f"{name!r}: holds a backslash"
    if any(unicodedata.category(ch) == "Cc" for ch in name):
        return f"{name!r}: holds a control character"
    if _DRIVE.match(name):
        return f"{name!r}: starts with a drive name"
    if name.startswith("/"):
        return f"{name!r}: is an absolute path"
    if ".." in name.split("/"):
        return f"{name!r}: has a '..' segment"
    return None


def _type_problem(name: str, mode: int) -> str | None:
    if stat.S_ISLNK(mode):
        return f"{name!r}: is a symbolic link"
    if stat.S_IFMT(mode) not in (0, stat.S_IFREG, stat.S_IFDIR):
        return f"{name!r}: is not a regular file or folder"
    return None


def _inside(root: str, target: str) -> bool:
    return target == root or target.startswith(root + os.sep)


def _plan(zf: zipfile.ZipFile) -> list[tuple[zipfile.ZipInfo, str, bool]]:
    """The members to unpack as ``(info, NFC name, is folder)``, or ArchiveRefused."""
    problems: list[str] = []
    members = []
    seen: dict[str, str] = {}
    files = 0
    for info in zf.infolist():
        name = unicodedata.normalize("NFC", info.filename)
        mode = info.external_attr >> 16
        problem = _name_problem(name) or _type_problem(name, mode)
        if problem:
            problems.append(problem)
            continue
        if is_skipped(name):
            continue
        folded = name.rstrip("/").casefold()
        if folded in seen:
            problems.append(f"{name!r}: has the same name as {seen[folded]!r} apart from case")
            continue
        seen[folded] = name
        is_dir = info.is_dir() or stat.S_ISDIR(mode)
        if not is_dir:
            files += 1
        members.append((info, name, is_dir))
    if files > limits.MAX_FILES:
        problems.append(f"the zip holds more than {limits.MAX_FILES} files")
    if problems:
        raise ArchiveRefused("archive_unsafe", problems)
    return members


def _unpack(zf: zipfile.ZipFile, info: zipfile.ZipInfo, name: str, target: str, total: int) -> int:
    """Stream one member to ``target``; the new running total of bytes written."""
    written = 0
    ceiling = limits.MAX_RATIO * max(info.compress_size, 1)
    with zf.open(info) as source, open(target, "wb") as out:
        while chunk := source.read(_CHUNK):
            written += len(chunk)
            total += len(chunk)
            if total > limits.MAX_UNPACKED_BYTES:
                raise ArchiveRefused("archive_unsafe", [
                    f"the zip unpacks to more than {limits.MAX_UNPACKED_BYTES // limits.MiB} MiB"])
            if written > limits.RATIO_FLOOR_BYTES and written > ceiling:
                raise ArchiveRefused("archive_unsafe", [
                    f"{name!r}: unpacks to more than {limits.MAX_RATIO} times its compressed size"])
            out.write(chunk)
    return total


def _pack_root(dest: Path, members: list[tuple[zipfile.ZipInfo, str, bool]]) -> Path:
    if (dest / "pack.yaml").is_file():
        return dest
    tops = {name.split("/", 1)[0] for _info, name, _is_dir in members}
    if len(tops) == 1:
        folder = dest / tops.pop()
        if (folder / "pack.yaml").is_file():
            return folder
    raise ArchiveRefused("archive_unsafe", ["pack.yaml is not at the top of the zip or of its one folder"])


def extract_safe(zip_path: Path, dest: Path) -> Path:
    """Unpack the pack zip at ``zip_path`` into the folder ``dest``; the folder holding ``pack.yaml``.

    That folder is ``dest`` itself, or the zip's one top-level folder (as in GitHub's
    "Download ZIP").

    Raises:
        ArchiveRefused: ``not_a_zip`` when ``zip_path`` is not a zip; ``archive_unsafe`` with
            every unsafe member name, or the first size limit passed, or no ``pack.yaml``.
    """
    if zip_path.stat().st_size > limits.MAX_ZIP_BYTES:
        raise ArchiveRefused("archive_unsafe", [f"the zip is larger than {limits.MAX_ZIP_BYTES // limits.MiB} MiB"])
    dest.mkdir(parents=True, exist_ok=True)
    root = os.path.realpath(dest)
    try:
        with zipfile.ZipFile(zip_path) as zf:
            members = _plan(zf)
            total = 0
            for info, name, is_dir in members:
                target = os.path.realpath(os.path.join(root, name.rstrip("/")))
                if not _inside(root, target):
                    raise ArchiveRefused("archive_unsafe", [f"{name!r}: would be written outside the pack"])
                try:
                    if is_dir:
                        os.makedirs(target, exist_ok=True)
                        continue
                    os.makedirs(os.path.dirname(target), exist_ok=True)
                    total = _unpack(zf, info, name, target, total)
                except (OSError, RuntimeError, NotImplementedError) as error:
                    raise ArchiveRefused("archive_unsafe", [f"{name!r}: could not be unpacked ({error})"]) from None
    except zipfile.BadZipFile as error:
        raise ArchiveRefused("not_a_zip", [f"not a zip file ({error})"]) from None
    return _pack_root(dest, members)
