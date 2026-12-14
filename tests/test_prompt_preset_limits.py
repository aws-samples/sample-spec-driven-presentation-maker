# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""The prompt preset limits and id pattern match between the cloud API and the Web UI.

api/prompt_presets.py (cloud routes) and web-ui/src/lib/promptPresets.ts (local routes and
the page's form) are mirrors. This parses the TS source so a limit changed on one side
fails CI until the other side matches.
"""

import importlib.util
import re
from pathlib import Path

_root = Path(__file__).resolve().parent.parent

# Load api/prompt_presets.py by path, without putting api/ on sys.path.
_spec = importlib.util.spec_from_file_location("api_prompt_presets", _root / "api" / "prompt_presets.py")
_presets = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_presets)

_TS = (_root / "web-ui" / "src" / "lib" / "promptPresets.ts").read_text(encoding="utf-8")


def test_the_limits_match():
    limits = {name: int(value) for name, value in re.findall(r"export const PROMPT_(\w+) = (\d+)\b", _TS)}
    assert limits == {
        "TITLE_MAX": _presets.TITLE_MAX,
        "DESCRIPTION_MAX": _presets.DESCRIPTION_MAX,
        "BODY_MAX": _presets.BODY_MAX,
        "COUNT_MAX": _presets.COUNT_MAX,
    }


def test_the_id_pattern_matches():
    match = re.search(r"export const PROMPT_ID_RE = /(.+)/\s*$", _TS, re.MULTILINE)
    assert match, "PROMPT_ID_RE literal not found in promptPresets.ts"
    assert match[1] == _presets.PROMPT_ID_RE.pattern
