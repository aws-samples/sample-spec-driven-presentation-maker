# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Does this pull request add a changelog fragment? (.github/workflows/changelog.yml)

    changelog_fragment.py --base HEAD^1 --author "$PR_AUTHOR" --labels "$PR_LABELS"

Passes when the pull request adds at least one `changelog.d/+<slug>.<type>.md`, carries
the `skip-changelog` label, or is Dependabot's. Fails when it adds none, when a file it
adds to changelog.d/ is not named like a fragment (towncrier would not pick it up), or when
it adds a list item to CHANGELOG.md (an entry written there would sit beside its fragment,
or under a released version). Other edits to CHANGELOG.md (prose, links) pass. The release
pull request, which builds the fragments into CHANGELOG.md, carries the label. The types
are the ones `[tool.towncrier]` in pyproject.toml defines. Stdlib only.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DIRECTORY = "changelog.d"
CHANGELOG = "CHANGELOG.md"
SKIP_LABEL = "skip-changelog"
DEPENDABOT = "dependabot[bot]"
# Files in changelog.d/ that are not fragments (towncrier ignores both).
NOT_FRAGMENTS = {"README.md", "template.md"}
ENTRY = re.compile(r"\s*[-*] ")


def fragment_types(pyproject: Path) -> list[str]:
    """The fragment types `[tool.towncrier]` defines, in its order."""
    config = tomllib.loads(pyproject.read_text(encoding="utf-8"))["tool"]["towncrier"]
    return [entry["directory"] for entry in config["type"]]


def verdict(author: str, labels: list[str], added: list[str], entries: list[str],
            types: list[str]) -> tuple[bool, str]:
    """Whether the check passes, and the line that says why.

    `added` holds the paths the pull request adds, `entries` the list items it adds to
    CHANGELOG.md.
    """
    if author == DEPENDABOT:
        return True, "Dependabot pull request: no changelog fragment needed."
    if SKIP_LABEL in labels:
        return True, f"Labelled {SKIP_LABEL}: no changelog fragment needed."
    if entries:
        return False, (
            f"Adds an entry to {CHANGELOG} (\"{entries[0].strip()[:80]}\"). "
            f"Put it in a fragment, {DIRECTORY}/+<slug>.<type>.md "
            f"({DIRECTORY}/README.md), and leave {CHANGELOG} as it is on main. The release pull "
            f"request, which builds the fragments into {CHANGELOG}, carries the {SKIP_LABEL} label."
        )
    name = re.compile(r"\+[A-Za-z0-9][A-Za-z0-9-]*\.(?:" + "|".join(map(re.escape, types)) + r")\.md")
    ours = [path for path in added if path.startswith(DIRECTORY + "/")]
    fragments = [path for path in ours if name.fullmatch(path[len(DIRECTORY) + 1:])]
    misnamed = [path for path in ours if path not in fragments and path[len(DIRECTORY) + 1:] not in NOT_FRAGMENTS]
    if misnamed:
        return False, (
            f"Not named like a changelog fragment: {', '.join(misnamed)}. "
            f"A fragment is {DIRECTORY}/+<slug>.<type>.md with <type> one of {', '.join(types)} "
            f"({DIRECTORY}/README.md)."
        )
    if fragments:
        return True, f"Changelog fragment: {', '.join(fragments)}."
    return False, (
        f"No changelog fragment. Add {DIRECTORY}/+<slug>.<type>.md with <type> one of {', '.join(types)} "
        f"({DIRECTORY}/README.md), or, for a change with no user-visible effect, ask a maintainer "
        f"for the {SKIP_LABEL} label."
    )


def git(root: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=root, check=True, capture_output=True, text=True).stdout


def added_files(base: str, head: str, root: Path = ROOT) -> list[str]:
    """Paths the pull request adds under changelog.d/ (a rename counts as an add)."""
    out = git(root, "diff", "--name-only", "--no-renames", "--diff-filter=A", f"{base}..{head}", "--", DIRECTORY)
    return [line for line in out.splitlines() if line]


def added_entries(base: str, head: str, root: Path = ROOT) -> list[str]:
    """The list items (`- …`, at any depth) the pull request adds to CHANGELOG.md."""
    out = git(root, "diff", "--unified=0", f"{base}..{head}", "--", CHANGELOG)
    return [line[1:] for line in out.splitlines()
            if line.startswith("+") and not line.startswith("+++") and ENTRY.match(line[1:])]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--base", required=True, help="the commit the pull request is compared with")
    parser.add_argument("--head", default="HEAD")
    parser.add_argument("--author", default="", help="the pull request author's login")
    parser.add_argument("--labels", default="[]", help="the pull request's label names, as a JSON list")
    args = parser.parse_args(argv)
    labels = json.loads(args.labels) or []
    ok, message = verdict(args.author, labels, added_files(args.base, args.head),
                          added_entries(args.base, args.head), fragment_types(ROOT / "pyproject.toml"))
    print(message if ok else f"::error::{message}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
