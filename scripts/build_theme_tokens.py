# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Write the files generated from the bundled colour themes (``make tokens``).

    uv run python scripts/build_theme_tokens.py

The themes are ``sdpm/sdpm/knowledge/themes/builtin/*.json``. From them:

- ``sdpm/sdpm/tools/apps/views/tokens.css``: the default theme's tokens, for the views;
- ``web-ui/src/app/tokens.css``: the same file, for the Web UI's build (it sees ``web-ui/`` alone);
- ``web-ui/src/app/themes.css``: every other theme, under ``:root[data-color-theme="<id>"]``;
- ``web-ui/src/lib/themes.generated.json``: the list of themes the Web UI offers.

A theme that does not pass its checks stops the build: nothing is written.
``tests/test_mcp_apps_view_tokens.py`` fails while a file differs from :func:`outputs`.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from sdpm.knowledge import themes

ROOT = Path(__file__).resolve().parents[1]


def outputs() -> dict[Path, str]:
    """The text of every generated file, by its path."""
    bundled = themes.builtin()
    failures = [f"{theme.id}: {failure}" for theme in bundled for failure in themes.check(theme).failures]
    if failures:
        raise themes.ThemeRefused(failures)
    default = next(theme for theme in bundled if theme.id == themes.DEFAULT)
    tokens = themes.tokens_css(default)
    return {
        ROOT / "sdpm" / "sdpm" / "tools" / "apps" / "views" / "tokens.css": tokens,
        ROOT / "web-ui" / "src" / "app" / "tokens.css": tokens,
        ROOT / "web-ui" / "src" / "app" / "themes.css":
            themes.themes_css(theme for theme in bundled if theme.id != themes.DEFAULT),
        ROOT / "web-ui" / "src" / "lib" / "themes.generated.json":
            json.dumps(themes.manifest(bundled, themes.DEFAULT), indent=2, ensure_ascii=False) + "\n",
    }


def main() -> int:
    try:
        files = outputs()
    except themes.ThemeRefused as refused:
        print("A bundled theme cannot be used; nothing was written:", file=sys.stderr)
        for reason in refused.reasons:
            print(f"  {reason}", file=sys.stderr)
        return 1
    for path, text in files.items():
        path.write_text(text, encoding="utf-8", newline="\n")
        print(f"wrote {path.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
