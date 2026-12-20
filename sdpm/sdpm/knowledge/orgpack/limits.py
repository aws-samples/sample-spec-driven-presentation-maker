# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Sizes, counts and name patterns of an organisation pack.

Bytes are in binary units (KiB, MiB). The asset limits are
:data:`sdpm.knowledge.assets.rules.MAX_ASSET_BYTES` and ``MAX_ASSET_PIXELS``, and a
theme file's size is :data:`sdpm.knowledge.themes.format.MAX_BYTES`; they are not
repeated here. Match every pattern with ``fullmatch``.
"""

import re

KiB = 1024
MiB = 1024 * KiB

#: One style file, and the number of styles in a pack.
MAX_STYLE_BYTES = 512 * KiB
MAX_STYLES = 200
#: One template file, and the number of templates in a pack.
MAX_TEMPLATE_BYTES = 50 * MiB
MAX_TEMPLATES = 100
#: One template description (``templates/<name>.md``).
MAX_TEMPLATE_NOTE_BYTES = 4 * KiB
#: Themes and asset sources in a pack.
MAX_THEMES = 16
MAX_SOURCES = 50
#: ``pack.yaml`` and ``policy.yaml``.
MAX_PACK_YAML_BYTES = 16 * KiB
MAX_POLICY_YAML_BYTES = 64 * KiB
#: Lists and mappings nested in one another in ``pack.yaml`` or ``policy.yaml``.
MAX_YAML_DEPTH = 32
#: The whole pack: files, bytes once unpacked, and the zip it arrives in.
MAX_FILES = 5000
MAX_UNPACKED_BYTES = 500 * MiB
MAX_ZIP_BYTES = 200 * MiB
#: A zip member larger than RATIO_FLOOR_BYTES may unpack to at most MAX_RATIO times its
#: compressed size.
RATIO_FLOOR_BYTES = 1 * MiB
MAX_RATIO = 100
#: The zip inside a pptx: entries and bytes once unpacked.
PPTX_MAX_ENTRIES = 2000
PPTX_MAX_UNPACKED_BYTES = 200 * MiB

#: Names each ``policy.yaml`` ``hide`` list may hold.
MAX_HIDDEN = {"styles": 200, "templates": 200, "themes": 200, "assetSources": 50, "assets": 2000}

#: ``pack.yaml`` ``name`` and ``description``, in characters.
MAX_NAME = 60
MAX_DESCRIPTION = 500

#: A style's file name without ``.html``.
STYLE_NAME_RE = re.compile(r"[A-Za-z0-9_-]{1,64}")
#: A template's file name without ``.pptx``: at most 64 characters, not ending in a space.
TEMPLATE_NAME_RE = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9_.() -]{0,62}[A-Za-z0-9_.()-])?")
#: ``pack.yaml`` ``version``.
VERSION_RE = re.compile(r"[0-9A-Za-z.+-]{1,32}")
