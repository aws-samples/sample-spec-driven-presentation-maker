# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""JSON file I/O helpers with explicit UTF-8 encoding."""

import json
import os
import time
import uuid
from pathlib import Path
from typing import Any


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def write_text_atomic(path: Path, text: str) -> None:
    """Replace *path* with *text* so a concurrent reader sees the old or the new file, never half of it.

    The text goes to a temp file in the same directory, then ``os.replace`` swaps it in.
    The temp name ends in ``.tmp`` so ``*.json`` / ``*.md`` globs never pick it up.
    servers/local/sandbox.py's run_python runner carries a copy of this function.
    """
    path = Path(path)
    tmp = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    try:
        with open(tmp, "x", encoding="utf-8") as f:
            f.write(text)
        for attempt in range(5):
            try:
                os.replace(tmp, path)
                break
            except PermissionError:
                # Windows refuses to replace a file another process has open; readers hold it briefly.
                if os.name != "nt" or attempt == 4:
                    raise
                time.sleep(0.05)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def write_json(path: Path, data: Any, *, indent: int = 2, ensure_ascii: bool = False, suffix: str = "") -> None:
    write_text_atomic(path, json.dumps(data, indent=indent, ensure_ascii=ensure_ascii) + suffix)
