# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Does this pull request add a changelog fragment? (.github/workflows/changelog.yml)

    changelog_fragment.py --base HEAD^1 --author "$PR_AUTHOR" --labels "$PR_LABELS"

Passes when the pull request adds at least one `changelog.d/+<slug>.<type>.md`, carries
the `skip-changelog` label, or is Dependabot's. Fails when it adds none, or when a file it
adds to changelog.d/ is not named like a fragment (towncrier would not pick it up). The
types are the ones `[tool.towncrier]` in pyproject.toml defines. Stdlib only.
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
SKIP_LABEL = "skip-changelog"
DEPENDABOT = "dependabot[bot]"
# Files in changelog.d/ that are not fragments (towncrier ignores both).
NOT_FRAGMENTS = {"README.md", "template.md"}


def fragment_types(pyproject: Path) -> list[str]:
    """The fragment types `[tool.towncrier]` defines, in its order."""
    config = tomllib.loads(pyproject.read_text(encoding="utf-8"))["tool"]["towncrier"]
    return [entry["directory"] for entry in config["type"]]


def verdict(author: str, labels: list[str], added: list[str], types: list[str]) -> tuple[bool, str]:
    """Whether the check passes, and the line that says why."""
    if author == DEPENDABOT:
        return True, "Dependabot pull request: no changelog fragment needed."
    if SKIP_LABEL in labels:
        return True, f"Labelled {SKIP_LABEL}: no changelog fragment needed."
    name = re.compile(r"\+[A-Za-z0-9][A-Za-z0-9_-]*\.(?:" + "|".join(map(re.escape, types)) + r")\.md")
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


def added_files(base: str, head: str) -> list[str]:
    """Paths the pull request adds under changelog.d/ (a rename counts as an add)."""
    out = subprocess.run(
        ["git", "diff", "--name-only", "--no-renames", "--diff-filter=A", f"{base}..{head}", "--", DIRECTORY],
        cwd=ROOT, check=True, capture_output=True, text=True,
    ).stdout
    return [line for line in out.splitlines() if line]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--base", required=True, help="the commit the pull request is compared with")
    parser.add_argument("--head", default="HEAD")
    parser.add_argument("--author", default="", help="the pull request author's login")
    parser.add_argument("--labels", default="[]", help="the pull request's label names, as a JSON list")
    args = parser.parse_args(argv)
    labels = json.loads(args.labels) or []
    ok, message = verdict(args.author, labels, added_files(args.base, args.head), fragment_types(ROOT / "pyproject.toml"))
    print(message if ok else f"::error::{message}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
