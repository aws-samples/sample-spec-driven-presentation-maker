# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""`scripts/ci/changelog_fragment.py` — the check that a pull request adds a fragment."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "ci"))
import changelog_fragment as cf  # noqa: E402

TYPES = cf.fragment_types(ROOT / "pyproject.toml")


def test_the_types_are_the_changelog_headings() -> None:
    assert TYPES == ["added", "changed", "removed", "fixed", "security"]


def test_no_fragment_fails_and_says_what_to_add() -> None:
    ok, message = cf.verdict("someone", [], [], TYPES)
    assert not ok
    assert "changelog.d/+<slug>.<type>.md" in message
    assert "skip-changelog" in message


def test_files_outside_changelog_d_are_not_fragments() -> None:
    ok, _ = cf.verdict("someone", [], ["CHANGELOG.md", "docs/+x.fixed.md"], TYPES)
    assert not ok


@pytest.mark.parametrize("fragment", [f"changelog.d/+some-change.{t}.md" for t in TYPES])
def test_a_fragment_of_any_type_passes(fragment: str) -> None:
    ok, message = cf.verdict("someone", [], [fragment], TYPES)
    assert ok
    assert fragment in message


@pytest.mark.parametrize("name", [
    "some-change.fixed.md",  # not an orphan: towncrier reads "some-change" as an issue
    "+some-change.feature.md",  # not one of our types
    "+some-change.fixed",  # no .md
    "+some.change.fixed.md",  # a dot in the slug
])
def test_a_misnamed_fragment_fails_even_beside_a_good_one(name: str) -> None:
    ok, message = cf.verdict("someone", [], ["changelog.d/+good.added.md", f"changelog.d/{name}"], TYPES)
    assert not ok
    assert name in message


def test_the_readme_and_template_are_not_misnamed_fragments() -> None:
    ok, _ = cf.verdict("someone", [], ["changelog.d/README.md", "changelog.d/template.md",
                                       "changelog.d/+good.added.md"], TYPES)
    assert ok


def test_the_skip_label_passes_without_a_fragment() -> None:
    ok, message = cf.verdict("someone", ["documentation", "skip-changelog"], [], TYPES)
    assert ok
    assert "skip-changelog" in message


def test_dependabot_passes_without_a_fragment() -> None:
    ok, message = cf.verdict("dependabot[bot]", [], [], TYPES)
    assert ok
    assert "Dependabot" in message
