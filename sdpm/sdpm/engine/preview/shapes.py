# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""The shapes of one page of a LibreOffice SVG export, in the order they are drawn."""

SVG_NS = "http://www.w3.org/2000/svg"

#: Placeholder classes that are furniture, not content.
EXCLUDE_CLASSES = {"DateTime", "Footer", "PageNumber", "Header"}

_G = f"{{{SVG_NS}}}g"
_GROUP_CLASS = "Group"


def iter_shapes(parent):
    """Yield each shape under *parent* in drawing order, a group's members in the group's place.

    LibreOffice writes a group as ``<g class="Group">`` holding one ``<g>`` per member, a nested
    group included. Each member carries its own ``BoundingBox`` and its own text, in slide
    coordinates whatever transform the group itself had: a group that was moved, scaled or
    flipped arrives with its members already where they are drawn. The group has no box, text
    or fill of its own, so it is the members that get measured and judged. Read as one shape, a
    group gave one row made of the first box in it and the first text in it, which need not
    belong to each other, and every later text in it went unread.
    """
    for node in parent:
        if node.tag != _G:
            continue
        cls = node.get("class", "")
        if cls in EXCLUDE_CLASSES:
            continue
        if cls == _GROUP_CLASS:
            yield from iter_shapes(node)
        else:
            yield node
