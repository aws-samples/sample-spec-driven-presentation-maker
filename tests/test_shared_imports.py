# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""shared/ uses only the public names of the sdpm package (no ``_``-prefixed import)."""

import ast
from pathlib import Path

import pytest

SHARED = Path(__file__).resolve().parents[1] / "shared"


def _private_imports(path: Path) -> list[str]:
    found = []
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"), filename=str(path))):
        if isinstance(node, ast.ImportFrom) and (node.module or "").split(".")[0] == "sdpm":
            found += [f"{path.name}:{node.lineno} {node.module}.{a.name}" for a in node.names if a.name.startswith("_")]
    return found


@pytest.mark.parametrize("path", sorted(SHARED.glob("*.py")), ids=lambda p: p.name)
def test_shared_imports_no_private_sdpm_name(path):
    assert _private_imports(path) == []


def test_the_scan_finds_a_private_import(tmp_path):
    probe = tmp_path / "probe.py"
    probe.write_text("from sdpm.knowledge.assets import _strip_ext, strip_ext\n", encoding="utf-8")
    assert _private_imports(probe) == ["probe.py:1 sdpm.knowledge.assets._strip_ext"]
