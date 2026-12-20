# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""The defs one slide draws from: ``referenced_defs`` against the shared cases.

The Web UI's deck surface picks the same part of the deck's defs (``usedDefs`` in
web-ui/src/deck-surface/slides/defs.ts, tested by defs.test.ts) from the same file,
tests/fixtures/used_defs_cases.json. A case's ``expected`` is the ids of the elements directly
inside the returned ``<defs>``, in order; ``[]`` stands for ``""`` and ``null`` for ``defs``
returned unchanged. The serialisation itself differs between lxml and the browser, so the
cases compare what was picked, not the string.
"""

import json
from pathlib import Path

import pytest
from lxml import etree

from sdpm.engine.preview.compose import referenced_defs

_CASES = json.loads((Path(__file__).resolve().parent / "fixtures" / "used_defs_cases.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("case", _CASES, ids=[c["name"] for c in _CASES])
def test_referenced_defs_picks_what_the_shared_case_expects(case):
    got = referenced_defs(case["defs"], case["fragments"])
    if case["expected"] is None:
        assert got == case["defs"]
    elif case["expected"] == []:
        assert got == ""
    else:
        root = etree.fromstring(got)
        assert etree.QName(root).localname == "defs"
        assert [el.get("id") for el in root] == case["expected"]
