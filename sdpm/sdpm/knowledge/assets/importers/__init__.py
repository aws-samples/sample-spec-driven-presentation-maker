# SPDX-License-Identifier: MIT-0
"""Per-vendor importers that turn an official icon package into an ``sdpm-assets/2`` catalog.

Each vendor module (``aws``, ``material``, ``lucide``) holds that vendor's rules: which files to
take, their reference keys, aliases, tags and attributes. Tags are the vendor's categories only,
copied in the vendor's spelling; nothing is inferred from names. Each importer writes its import record to the
manifest's top-level ``attrs``: ``attrs.sdpm.importer`` (the module's ``IMPORTER_VERSION``; a
catalog with another version is re-installed) and ``attrs.<source>`` (what was imported).
``plan`` is a pure function of the package's file names (and, for material, the fetched
categories); ``install`` downloads, writes the files with :func:`write_file` and the manifest last
with :func:`write_catalog`, so a reader sees either the previous catalog or the complete new one.

Only ``download.install_assets`` imports this package (lazily); the generic asset modules never do.
Standard library only, plus ``..manifest`` and ``sdpm.config``: the CDK bundling runs the importers
with a bare ``python3``.
"""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

__all__ = ["write_catalog", "write_file"]


def write_file(destination: Path, name: str, data: bytes) -> Path:
    """Write ``destination/name`` atomically (a temporary file in the same directory, then replace)."""
    destination = Path(destination)
    destination.mkdir(parents=True, exist_ok=True)
    target = destination / name
    fd, tmp = tempfile.mkstemp(dir=str(destination), prefix=".", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
        os.chmod(tmp, 0o644)  # mkstemp creates 0600; catalog files stay readable as before
        os.replace(tmp, str(target))
    except BaseException:
        try:
            os.unlink(tmp)
        except FileNotFoundError:
            pass
        raise
    return target


def write_catalog(destination: Path, manifest: dict) -> Path:
    """Write ``destination/manifest.json``; call it after every file of the catalog is written."""
    text = json.dumps(manifest, indent=2, ensure_ascii=False)
    return write_file(destination, "manifest.json", text.encode("utf-8"))
