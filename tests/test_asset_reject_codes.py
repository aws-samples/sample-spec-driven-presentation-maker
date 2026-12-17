# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Parity of the asset reject codes between the engine and the Web UI.

sdpm.knowledge.assets.rules.REJECT_CODES is the vocabulary the API and the Local routes
answer with; web-ui/src/lib/assets/rejectReason.ts lists the same codes in the same order
(plus the Web UI's own ``upload_failed`` and ``unknown``) and turns them into
``assetRejects.<code>`` messages. The test parses the TS source so a code added or renamed
on one side fails until the other side matches.
"""

import json
import re
from pathlib import Path

from sdpm.knowledge.assets.rules import REJECT_CODES

_root = Path(__file__).resolve().parent.parent
_TS_SOURCE = _root / "web-ui" / "src" / "lib" / "assets" / "rejectReason.ts"
_WEB_UI_ONLY = ("upload_failed", "unknown")


def _ts_codes() -> list[str]:
    source = _TS_SOURCE.read_text(encoding="utf-8")
    block = re.search(r"export const REJECT_CODES = \[(.*?)\] as const", source, re.S)
    assert block, "REJECT_CODES array not found in rejectReason.ts"
    return re.findall(r'"([a-z_]+)"', block.group(1))


def test_ts_codes_match_engine_codes():
    assert _ts_codes() == [*REJECT_CODES, *_WEB_UI_ONLY]


def test_every_code_has_a_message_in_both_locales():
    for locale in ("en", "ja"):
        messages = json.loads((_root / "web-ui" / "messages" / f"{locale}.json").read_text(encoding="utf-8"))
        assert sorted(messages["assetRejects"]) == sorted(_ts_codes()), locale
