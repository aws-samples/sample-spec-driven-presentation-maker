# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Publishing a Local deck's build outputs in build order.

Several builds of one deck can run at once (parallel composers). Each build:

1. takes ``next_build_rev(deck)`` after its own writes and before it reads the deck;
2. writes its outputs into a private ``build_dir(deck)``;
3. calls ``publish(deck, rev, groups)``, which moves a group's files into the deck
   with ``os.replace`` only when ``rev`` is above the rev last published for that
   group. A higher rev read every write a lower one read, so the newest slides win,
   and a reader (a download) always sees a whole file.

State lives in ``<deck>/_work/``: ``rev/<n>`` (one empty file per rev, made with
``O_EXCL`` so two builds never share one), ``published.json`` (group -> rev) and
``publish.lock`` (a directory, so it works the same on Windows).
"""

from __future__ import annotations

import json
import os
import shutil
import tempfile
import time
from collections.abc import Mapping
from pathlib import Path

from sdpm.engine.preview.backend import get_work_dir

_KEEP_REVS = 64
_LOCK_STALE_SECS = 30.0


def next_build_rev(deck_dir: Path) -> int:
    """A rev above every earlier one of this deck (and above the current time in ms,
    so it also beats the second-based epochs of older compose files)."""
    rev_dir = get_work_dir(deck_dir) / "rev"
    rev_dir.mkdir(exist_ok=True)
    taken = sorted(int(n) for n in os.listdir(rev_dir) if n.isdigit())
    rev = max([time.time_ns() // 1_000_000, *taken]) + 1
    while True:
        try:
            os.close(os.open(rev_dir / str(rev), os.O_CREAT | os.O_EXCL | os.O_WRONLY))
            break
        except FileExistsError:
            rev += 1
    # shortcut: a rev listed by a build that stalls while 64 newer revs are taken and
    # pruned could be reused; raise _KEEP_REVS (or keep a counter file) if that is seen.
    for old in taken[:-_KEEP_REVS]:
        (rev_dir / str(old)).unlink(missing_ok=True)
    return rev


def build_dir(deck_dir: Path) -> Path:
    """A fresh private directory for one build, on the deck's file system (``os.replace``
    from it is atomic). The caller removes it."""
    return Path(tempfile.mkdtemp(prefix="build-", dir=get_work_dir(deck_dir)))


def publish(deck_dir: Path, rev: int, groups: Mapping[str, Mapping[str, Path | None]]) -> set[str]:
    """Move each group's files into the deck when ``rev`` is newer than the group's
    last published rev; return the groups that were published.

    ``groups`` maps a group name (``"pptx"``, ``"preview/<slug>"``) to
    ``{deck-relative destination: source path}``; a None source removes the
    destination. A group whose rev is not newer is left alone: a newer build already
    published it. Raises OSError when a file cannot be replaced (Windows: the file is
    open in another app); groups published before that stay published.
    """
    work = get_work_dir(deck_dir)
    record_path = work / "published.json"
    done: set[str] = set()
    with _lock(work / "publish.lock"):
        try:
            record = json.loads(record_path.read_text(encoding="utf-8"))
            if not isinstance(record, dict):
                record = {}
        except (OSError, ValueError):
            record = {}
        try:
            for group, files in groups.items():
                last = record.get(group)
                if isinstance(last, int) and last >= rev:
                    continue
                for dest, src in files.items():
                    target = deck_dir / dest
                    if src is None:
                        target.unlink(missing_ok=True)
                    else:
                        target.parent.mkdir(parents=True, exist_ok=True)
                        _replace(Path(src), target)
                record[group] = rev
                done.add(group)
        finally:
            if done:
                tmp = work / f"published.{os.getpid()}.tmp"
                tmp.write_text(json.dumps(record), encoding="utf-8")
                _replace(tmp, record_path)
    return done


def _replace(src: Path, dst: Path) -> None:
    """``os.replace``, retried briefly on Windows, where a reader holding ``dst`` open
    makes it fail with PermissionError."""
    for attempt in range(5):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if os.name != "nt" or attempt == 4:
                raise
            time.sleep(0.05)


class _lock:
    """A ``mkdir`` lock; one older than _LOCK_STALE_SECS (a crashed publisher) is broken."""

    def __init__(self, path: Path):
        self.path = path

    def __enter__(self) -> None:
        while True:
            try:
                self.path.mkdir()
                return
            except FileExistsError:
                try:
                    if time.time() - self.path.stat().st_mtime > _LOCK_STALE_SECS:
                        shutil.rmtree(self.path, ignore_errors=True)
                        continue
                except FileNotFoundError:
                    continue
                time.sleep(0.01)

    def __exit__(self, *_exc: object) -> None:
        shutil.rmtree(self.path, ignore_errors=True)
