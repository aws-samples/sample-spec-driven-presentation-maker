# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""The ``interactive`` element: a part of a PPTX slide that moves or is operated.

- ``package``  — the block as PowerPoint stores it (write one, read one back);
- ``document`` — a source file → the self-contained document the block runs;
- ``poster``   — the picture shown where the block cannot run;
- ``extract``  — the import's side: a block read off a slide becomes an element.

The builder's side is ``sdpm.engine.builder.elements.interactive``. The modules are imported
where they are used: a deck without a block loads none of them.
"""

ELEMENT_TYPE = "interactive"
#: Where an import writes a block's document, and where the guides tell a composer to put one.
SOURCE_DIR = "includes"

__all__ = ["ELEMENT_TYPE", "SOURCE_DIR"]
