# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""The files of a pack, wherever the pack is kept.

:class:`PackFiles` is what the checks read: the pack's files as pack-relative POSIX paths
with their sizes, and their bytes. :class:`FolderPackFiles` reads a folder. It looks at each
entry without following links, so a symbolic link cannot make it read a file outside the
pack: a link, and anything else that is not a regular file or a folder, is recorded as a
problem and left out of the entries. On Windows a directory junction looks like a folder to
``lstat``, so its reparse tag is read as well and a junction counts as a link. The names :func:`.archive.is_skipped` names
(``__MACOSX``, names starting with ``.``) are not part of the pack.
"""

from __future__ import annotations

import os
import stat
from dataclasses import dataclass
from pathlib import Path
from typing import Optional, Protocol

from .archive import is_skipped

#: The reparse tag of a Windows directory junction; ``stat`` defines it on Windows only.
_JUNCTION_TAG = getattr(stat, "IO_REPARSE_TAG_MOUNT_POINT", 0xA0000003)


@dataclass(frozen=True)
class PackEntry:
    """One file of a pack: its pack-relative POSIX path and its size in bytes."""

    path: str
    size: int


class PackFiles(Protocol):
    """The files of a pack."""

    def entries(self) -> list[PackEntry]:
        """Every file of the pack, sorted by path."""

    def read(self, path: str) -> bytes:
        """The bytes of the listed file ``path``."""

    def local_path(self, path: str) -> Optional[Path]:
        """The listed file ``path`` on the local disk, or ``None`` when it is kept elsewhere."""


class FolderPackFiles:
    """The files of the pack folder ``root``.

    ``problems`` holds one line per symbolic link (``<path>: is a symbolic link``), per
    Windows junction (``<path>: is a junction``) and per entry that is neither a regular
    file nor a folder (``<path>: is not a regular file``).
    """

    def __init__(self, root: Path):
        self.root = Path(root)
        self.problems: list[str] = []
        self._entries: dict[str, PackEntry] = {}
        self._walk(self.root, "")
        self._entries = dict(sorted(self._entries.items()))
        self.problems.sort()

    def _walk(self, folder: Path, prefix: str) -> None:
        with os.scandir(folder) as listing:
            for item in listing:
                path = prefix + item.name
                if is_skipped(path):
                    continue
                info = os.lstat(item.path)
                mode = info.st_mode
                if stat.S_ISLNK(mode):
                    self.problems.append(f"{path}: is a symbolic link")
                elif getattr(info, "st_reparse_tag", 0) == _JUNCTION_TAG:
                    self.problems.append(f"{path}: is a junction")
                elif stat.S_ISDIR(mode):
                    self._walk(Path(item.path), path + "/")
                elif stat.S_ISREG(mode):
                    self._entries[path] = PackEntry(path, info.st_size)
                else:
                    self.problems.append(f"{path}: is not a regular file")

    def _listed(self, path: str) -> Path:
        if path not in self._entries:
            raise ValueError(f"{path}: is not a file of the pack")
        return self.root.joinpath(*path.split("/"))

    def entries(self) -> list[PackEntry]:
        return list(self._entries.values())

    def read(self, path: str) -> bytes:
        return self._listed(path).read_bytes()

    def local_path(self, path: str) -> Optional[Path]:
        return self._listed(path)
