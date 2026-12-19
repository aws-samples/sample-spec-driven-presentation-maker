# SPDX-License-Identifier: MIT-0
"""Compatibility wrapper for installing official Material Symbols."""

import sys
from pathlib import Path

# Runs standalone (`python3 sdpm/scripts/download_*_icons.py`, also inside the CDK
# bundling container) as well as from an installed sdpm-skill.
_SKILL_ROOT = Path(__file__).resolve().parent.parent
if str(_SKILL_ROOT) not in sys.path:
    sys.path.insert(0, str(_SKILL_ROOT))

from sdpm.knowledge.assets.download import source_main  # noqa: E402
from sdpm.knowledge.assets.importers.material import (  # noqa: E402
    MATERIAL_REPO_URL,
    MATERIAL_SVG_SUBDIR,
)

__all__ = [
    "MATERIAL_REPO_URL",
    "MATERIAL_SVG_SUBDIR",
]


if __name__ == "__main__":
    source_main("material")
