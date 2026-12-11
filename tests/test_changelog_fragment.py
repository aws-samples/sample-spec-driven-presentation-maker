# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""`scripts/ci/changelog_fragment.py` — the check that a pull request adds a fragment."""

from __future__ import annotations

import subprocess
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
    ok, message = cf.verdict("someone", [], [], [], TYPES)
    assert not ok
    assert "changelog.d/+<slug>.<type>.md" in message
    assert "skip-changelog" in message


def test_files_outside_changelog_d_are_not_fragments() -> None:
    ok, _ = cf.verdict("someone", [], ["docs/+x.fixed.md"], [], TYPES)
    assert not ok


@pytest.mark.parametrize("fragment", [f"changelog.d/+some-change.{t}.md" for t in TYPES])
def test_a_fragment_of_any_type_passes(fragment: str) -> None:
    ok, message = cf.verdict("someone", [], [fragment], [], TYPES)
    assert ok
    assert fragment in message


@pytest.mark.parametrize("name", [
    "some-change.fixed.md",  # not an orphan: towncrier reads "some-change" as an issue
    "+some-change.feature.md",  # not one of our types
    "+some-change.fixed",  # no .md
    "+some.change.fixed.md",  # a dot in the slug
    "+some_change.fixed.md",  # an underscore in the slug
])
def test_a_misnamed_fragment_fails_even_beside_a_good_one(name: str) -> None:
    ok, message = cf.verdict("someone", [], ["changelog.d/+good.added.md", f"changelog.d/{name}"], [], TYPES)
    assert not ok
    assert name in message


def test_the_readme_and_template_are_not_misnamed_fragments() -> None:
    ok, _ = cf.verdict("someone", [], ["changelog.d/README.md", "changelog.d/template.md",
                                       "changelog.d/+good.added.md"], [], TYPES)
    assert ok


def test_the_skip_label_passes_without_a_fragment() -> None:
    ok, message = cf.verdict("someone", ["documentation", "skip-changelog"], [], [], TYPES)
    assert ok
    assert "skip-changelog" in message


def test_dependabot_passes_without_a_fragment() -> None:
    ok, message = cf.verdict("dependabot[bot]", [], [], [], TYPES)
    assert ok
    assert "Dependabot" in message


def test_an_entry_added_to_changelog_md_fails_even_with_a_fragment() -> None:
    ok, message = cf.verdict("someone", [], ["changelog.d/+good.added.md"], ["- **Thing.** Does it."], TYPES)
    assert not ok
    assert "CHANGELOG.md" in message and "**Thing.**" in message
    assert "skip-changelog" in message


def git(root: Path, *args: str) -> str:
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
                          cwd=root, check=True, capture_output=True, text=True).stdout.strip()


def commit(root: Path, files: dict[str, str | None]) -> str:
    """Write (or, for None, delete) the files and commit; return the commit."""
    for path, text in files.items():
        if text is None:
            git(root, "rm", "-q", path)
        else:
            (root / path).parent.mkdir(parents=True, exist_ok=True)
            (root / path).write_text(text, encoding="utf-8")
            git(root, "add", path)
    git(root, "commit", "-q", "--allow-empty", "-m", "x")
    return git(root, "rev-parse", "HEAD")


CHANGELOG = "# Changelog\n\n## [Unreleased]\n\n## [1.0.0]\n\n### Fixed\n\n- **Old.** Fixed it.\n"


@pytest.fixture
def repo(tmp_path: Path) -> tuple[Path, str]:
    git(tmp_path, "init", "-q")
    return tmp_path, commit(tmp_path, {"CHANGELOG.md": CHANGELOG, "changelog.d/README.md": "x\n",
                                       "changelog.d/+old.fixed.md": "- old\n", "src.py": "x = 1\n"})


def check(repo: tuple[Path, str], files: dict[str, str | None]) -> bool:
    root, base = repo
    head = commit(root, files)
    return cf.verdict("someone", [], cf.added_files(base, head, root),
                      cf.added_entries(base, head, root), TYPES)[0]


def test_git_a_pull_request_with_a_new_fragment_passes(repo: tuple[Path, str]) -> None:
    assert check(repo, {"src.py": "x = 2\n", "changelog.d/+new.added.md": "- new\n"})


def test_git_a_pull_request_without_one_fails(repo: tuple[Path, str]) -> None:
    assert not check(repo, {"src.py": "x = 2\n"})


def test_git_editing_an_existing_fragment_is_not_adding_one(repo: tuple[Path, str]) -> None:
    assert not check(repo, {"changelog.d/+old.fixed.md": "- old, reworded\n"})


def test_git_renaming_a_fragment_counts_as_adding_one(repo: tuple[Path, str]) -> None:
    root, _ = repo
    git(root, "mv", "changelog.d/+old.fixed.md", "changelog.d/+old.changed.md")
    assert check(repo, {})


def test_git_an_entry_written_into_changelog_md_fails(repo: tuple[Path, str]) -> None:
    edited = CHANGELOG.replace("## [Unreleased]\n", "## [Unreleased]\n\n### Added\n\n- **New.** Adds it.\n"
                                                      "  - and a sub-bullet\n")
    assert not check(repo, {"CHANGELOG.md": edited, "changelog.d/+new.added.md": "- **New.** Adds it.\n"})


def test_git_prose_in_changelog_md_beside_a_fragment_passes(repo: tuple[Path, str]) -> None:
    edited = CHANGELOG.replace("## [Unreleased]\n", "## [Unreleased]\n\nSee changelog.d/.\n")
    assert check(repo, {"CHANGELOG.md": edited, "changelog.d/+new.changed.md": "- **New.** Changes it.\n"})


def test_git_the_release_pull_request_passes_only_with_the_label(repo: tuple[Path, str]) -> None:
    release = {"CHANGELOG.md": CHANGELOG.replace("## [1.0.0]", "## [1.1.0]\n\n### Fixed\n\n- old\n\n## [1.0.0]"),
               "changelog.d/+old.fixed.md": None}
    assert not check(repo, release)
    root, base = repo
    assert cf.verdict("someone", ["skip-changelog"], cf.added_files(base, "HEAD", root),
                      cf.added_entries(base, "HEAD", root), TYPES)[0]
