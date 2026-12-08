# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""How LibreOffice is called: a throwaway profile that does not take the user's fonts with it.

LibreOffice writes a user profile on first run, which several callers here kept out of the real
home by pointing ``HOME`` at the output directory. fontconfig reads the user's own fonts from
``$HOME/.local/share/fonts`` and its cache from ``$HOME/.cache/fontconfig``, so that hid every
font the user had installed and laid the deck out in a fallback face — on a Japanese deck,
lines broken 1.66x too wide for their text box. ``-env:UserInstallation`` puts the profile
somewhere else without touching the environment, which is what the Windows branch already did.
"""

from __future__ import annotations

import os
from pathlib import Path

from sdpm.engine.preview.backend import LibreOfficeBackend

_ROOT = Path(__file__).resolve().parent.parent


def test_the_profile_is_a_user_installation_argument(tmp_path: Path) -> None:
    cmd, _ = LibreOfficeBackend()._make_cmd("svg", str(tmp_path), Path("deck.pptx"))
    assert [a for a in cmd if a.startswith("-env:UserInstallation=")] == \
        [f"-env:UserInstallation={tmp_path.resolve().as_uri()}"]
    assert cmd[1] == "--headless" and str(Path("deck.pptx")) == cmd[-1]


def test_the_environment_keeps_the_home_the_fonts_are_under(tmp_path: Path) -> None:
    _, env = LibreOfficeBackend()._make_cmd("pdf", str(tmp_path), Path("deck.pptx"))
    assert env.get("HOME") == os.environ.get("HOME")
    assert str(tmp_path) not in env.values(), "the output directory is standing in for a home"


def test_no_caller_of_soffice_moves_home(tmp_path: Path) -> None:
    """The rule for every caller, not only the one measured: three of them moved ``HOME``.

    A file that runs ``soffice`` and also assigns ``HOME`` is the shape of this bug. The three
    that did (the preview backend, the runtime's preview render and its warm-up) are the before
    value for this count.
    """
    callers, moved = [], []
    sources = [p for name in ("sdpm", "servers", "api", "shared", "agent", "scripts")
               for p in sorted((_ROOT / name).rglob("*.py"))]
    for path in sources:
        if any(part in {".venv", "node_modules", "_work", "build", "__pycache__"} for part in path.parts):
            continue
        text = path.read_text(encoding="utf-8", errors="ignore")
        if '"soffice"' not in text and "'soffice'" not in text:
            continue
        callers.append(path.relative_to(_ROOT).as_posix())
        if '"HOME"]' in text or "'HOME']" in text:
            moved.append(path.relative_to(_ROOT).as_posix())
    assert callers, "no caller of soffice found: this check has stopped looking at anything"
    assert moved == [], f"{moved} run soffice with HOME moved, which hides the user's fonts"
