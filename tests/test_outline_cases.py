# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""The outline read the same in Python and the Web UI.

tests/fixtures/outline_cases.json holds outline texts and their ``parse_outline_entries``
entries; the Web UI mirror (web-ui/src/deck-surface/outline/outlineCases.test.ts) runs the
same file against ``parseOutline`` and the editing model. After changing the parser,
regenerate ``entries`` with ``parse_outline_entries`` and read them through.
"""

import json
from pathlib import Path

import pytest

from sdpm.engine.schema import parse_outline_entries
from sdpm.engine.schema.slugs import RESERVED_SLUGS

_FIXTURE = json.loads((Path(__file__).resolve().parent / "fixtures" / "outline_cases.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("case", _FIXTURE["cases"], ids=[c["name"] for c in _FIXTURE["cases"]])
def test_fixture_case(case):
    assert parse_outline_entries(case["text"]) == case["entries"]


def test_reserved_slugs_match():
    assert _FIXTURE["reserved_slugs"] == sorted(RESERVED_SLUGS)


def test_enough_cases():
    assert len(_FIXTURE["cases"]) >= 14
    assert len({c["name"] for c in _FIXTURE["cases"]}) == len(_FIXTURE["cases"])
