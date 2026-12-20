# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Build an organisation pack into the folder that is installed or deployed.

:func:`build` checks a pack folder or zip in ``build`` mode and, when nothing is wrong,
writes the files sdpm reads: ``pack.yaml``, ``policy.yaml``, the styles, the templates and
their notes, the themes, and each asset source's manifest with the files it names. A
changed SVG is written as sanitised; every other file is copied byte for byte. Files the
pack does not use (``README.md``, ``LICENSE*``, ``NOTICE*``, names starting with ``.``) are
not written.

``version.json`` comes last. Its ``digest`` is the SHA-256 of one ``<path>\\t<sha256>\\n``
line per written file in path order, and it holds no time, so the same pack always builds
to the same bytes.

:func:`clean` rewrites, in a pack folder, each SVG that sanitising would change, so the
folder can be read through ``org_dir``.
"""

from __future__ import annotations

import hashlib
import json
import os
import stat
import tempfile
from pathlib import Path
from typing import Optional

from .archive import extract_safe
from .files import FolderPackFiles
from .meta import FORMAT
from .pack import BuiltinNames, CheckResult, OrgLayer, builtin_names, read_pack


class PackRefused(ValueError):
    """The pack has problems and nothing was written; ``result`` holds every problem."""

    def __init__(self, result: CheckResult):
        super().__init__("; ".join(result.problems))
        self.result = result


def _written_paths(layer: OrgLayer) -> list[str]:
    listed = {entry.path for entry in layer.files.entries()}
    paths = ["pack.yaml"]
    if "policy.yaml" in listed:
        paths.append("policy.yaml")
    paths += [path for path, _title in layer.styles.values()]
    for path, _note in layer.templates.values():
        paths.append(path)
        note = path[:-len(".pptx")] + ".md"
        if note in listed:
            paths.append(note)
    paths += [f"themes/{theme_id}.json" for theme_id in layer.themes]
    for folder, parsed in layer.sources.values():
        paths.append(f"{folder}/manifest.json")
        paths += sorted({f"{folder}/{item['file']}" for item in parsed.items.values()})
    return sorted(set(paths))


def build(src: Path, out: Path, builtin: Optional[BuiltinNames] = None) -> CheckResult:
    """Check the pack folder or zip ``src`` in ``build`` mode and write it to ``out``.

    ``out`` must not exist or be an empty folder. ``builtin`` defaults to this checkout's
    bundled names.

    Raises:
        PackRefused: the pack has a problem; nothing is written.
        ArchiveRefused: ``src`` is a zip that is not a zip or is not safe to unpack.
        ValueError: ``out`` is a file or a folder that is not empty.
    """
    src, out = Path(src), Path(out)
    if out.exists() and (not out.is_dir() or any(out.iterdir())):
        raise ValueError(f"{out}: exists and is not an empty folder")
    with tempfile.TemporaryDirectory() as tmp:
        root = extract_safe(src, Path(tmp)) if src.is_file() else src
        layer = read_pack(FolderPackFiles(root), builtin or builtin_names(), "build")
        if layer.result.problems:
            raise PackRefused(layer.result)
        lines = []
        out.mkdir(parents=True, exist_ok=True)
        for path in _written_paths(layer):
            data = layer.cleaned.get(path)
            if data is None:
                data = layer.files.read(path)
            target = out.joinpath(*path.split("/"))
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
            lines.append(f"{path}\t{hashlib.sha256(data).hexdigest()}\n")
    digest = hashlib.sha256("".join(lines).encode("utf-8")).hexdigest()
    version = {"format": FORMAT, "name": layer.name, "version": layer.version, "digest": f"sha256:{digest}"}
    (out / "version.json").write_text(json.dumps(version, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return layer.result


def clean(root: Path, builtin: Optional[BuiltinNames] = None) -> list[str]:
    """Rewrite each SVG of the pack folder ``root`` that sanitising changes; their paths.

    Each file is replaced through a temporary file in the same folder, so a reader never
    sees half a file, and keeps the permissions it had.
    """
    root = Path(root)
    if not root.is_dir():
        raise ValueError(f"{root}: is not a folder")
    layer = read_pack(FolderPackFiles(root), builtin or builtin_names(), "build")
    for path, data in sorted(layer.cleaned.items()):
        target = root.joinpath(*path.split("/"))
        with tempfile.NamedTemporaryFile(dir=target.parent, prefix=".clean-", delete=False) as tmp:
            tmp.write(data)
        os.chmod(tmp.name, stat.S_IMODE(target.stat().st_mode))
        os.replace(tmp.name, target)
    return sorted(layer.cleaned)
