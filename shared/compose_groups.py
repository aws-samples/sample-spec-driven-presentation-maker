# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""compose_slides slide groups: every slug in one group, once.

One composer runs per group and writes each of its slugs' files, so a slug listed twice
(in two groups or twice in one) would be written twice. Used by the Cloud agent
(agent/modes/composer.py) and the Local server (servers/local/compose_dispatch.py).
"""


def repeated_slug_error(slide_groups: list) -> str | None:
    """The error for the first slug listed twice in ``slide_groups`` (``[{"slugs": [...]}, ...]``), or None."""
    owner: dict[str, int] = {}
    for n, group in enumerate(slide_groups, 1):
        for slug in group["slugs"]:
            m = owner.get(slug)
            if m == n:
                return f"slug {slug!r} is listed twice in group {n}"
            if m is not None:
                return f"slug {slug!r} is in groups {m} and {n}"
            owner[slug] = n
    return None
