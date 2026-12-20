# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""``python -m sdpm.knowledge.themes check <file.json>``: whether a theme file can be used.

Exit 0 when it can; 1 with every reason when the file is not a theme or a pair is short of
what the checks ask; 2 on a wrong command line.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import ThemeRefused, check, load


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m sdpm.knowledge.themes", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    one = commands.add_parser("check", help="read one theme file, derive its colours and check them")
    one.add_argument("file", type=Path)
    args = parser.parse_args(argv)

    try:
        theme = load(args.file, kind="user")
    except ThemeRefused as refused:
        print(f"{args.file.name}: not a theme")
        for reason in refused.reasons:
            print(f"  {reason}")
        return 1
    report = check(theme)
    for notice in report.notices:
        print(f"  note: {notice}")
    if not report.ok:
        print(f"{args.file.name}: theme {theme.id} cannot be used")
        for failure in report.failures:
            print(f"  {failure}")
        return 1
    print(f"{args.file.name}: theme {theme.id} passes {len(report.rows)} checks")
    return 0


if __name__ == "__main__":
    sys.exit(main())
