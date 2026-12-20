# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Environment doctor for local use — diagnoses common setup problems.

Checks:
- required commands: uv (server runtime), LibreOffice + poppler (previews)
- checkout integrity: the path anchors in sdpm.config resolve to real
  directories (catches a moved/renamed checkout, the most common breakage)
- organisation pack: this machine's pack (sdpm.knowledge.orgpack.local); each of its
  problems is a failure, each notice a warning

Run: make doctor
"""

import os
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "sdpm"))

# Colour only on a terminal, and not when NO_COLOR is set (https://no-color.org).
if sys.stdout.isatty() and not os.environ.get("NO_COLOR"):
    OK, NG, WARN = "\033[32m✓\033[0m", "\033[31m✗\033[0m", "\033[33m!\033[0m"
else:
    OK, NG, WARN = "✓", "✗", "!"


def main() -> int:
    failures = 0

    # --- commands ---
    print("Commands:")
    if shutil.which("uv"):
        print(f"  {OK} uv — {shutil.which('uv')}")
    else:
        failures += 1
        print(f"  {NG} uv not found — required to run the local server.")
        print("      Install: https://docs.astral.sh/uv/")

    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if soffice:
        print(f"  {OK} LibreOffice — {soffice}")
    else:
        print(f"  {WARN} LibreOffice not found — slide previews (PNG) will not render.")
        print("      macOS: brew install --cask libreoffice / Linux: apt install libreoffice")

    if shutil.which("pdftoppm"):
        print(f"  {OK} poppler (pdftoppm) — {shutil.which('pdftoppm')}")
    else:
        print(f"  {WARN} poppler not found — slide previews (PNG) will not render.")
        print("      macOS: brew install poppler / Linux: apt install poppler-utils")

    # --- checkout integrity ---
    print("Checkout:")
    try:
        from sdpm import config
    except ImportError as e:
        print(f"  {NG} cannot import sdpm.config: {e}")
        print("      Are you running from the repository root? (make doctor)")
        return 1

    anchors = {
        "SKILL_ROOT": config.SKILL_ROOT,
        "REFERENCES_DIR": config.REFERENCES_DIR,
        "TEMPLATES_DIR": config.TEMPLATES_DIR,
        "WORKFLOWS_DIR": config.REFERENCES_DIR / "workflows",
    }
    for name, path in anchors.items():
        if path.is_dir():
            print(f"  {OK} {name} — {path}")
        else:
            failures += 1
            print(f"  {NG} {name} missing — {path}")

    if any(not p.is_dir() for p in anchors.values()):
        print(
            "\n  Hint: if you moved or renamed this checkout, MCP client configs\n"
            "  still point at the old path — re-register the server (e.g.\n"
            "  `make install-kiro`) or set SDPM_SKILL_ROOT to the new sdpm/ path."
        )

    # --- organisation pack ---
    print("Organisation pack:")
    from sdpm.knowledge.orgpack import local

    state = local.local_state(warn=False)
    if state.layer is not None:
        print(f"  {OK} {state.layer.name} v{state.layer.version} — {state.location}")
    elif state.mode == "none":
        print(f"  {OK} none installed")
    for problem in state.problems:
        failures += 1
        print(f"  {NG} {problem}")
    for notice in state.notices:
        print(f"  {WARN} {notice}")

    print()
    if failures:
        print(f"doctor: {failures} problem(s) found")
        return 1
    print("doctor: all required checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
