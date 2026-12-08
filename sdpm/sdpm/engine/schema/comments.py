# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Comment-only entries in a slide's ``elements``."""


def is_comment_element(element: object) -> bool:
    """True for a comment-only entry in ``elements``: a dict with no ``type``.

    A section marker (``{"_comment": "--- Problem ---"}``) produces no shape. Slides from
    earlier versions may also carry layout regions (``{"_comment": "region: body", …}`` or
    ``{"region": "body", …}``); they are comment-only too, so those slides build unchanged. An
    element that *has* a ``type`` is a real element even when it also carries ``_comment``
    (the spec allows the key inside elements as an annotation); it must be built, diffed and
    linted like any other element.
    """
    return (
        isinstance(element, dict)
        and "type" not in element
        and ("_comment" in element or "region" in element)
    )
