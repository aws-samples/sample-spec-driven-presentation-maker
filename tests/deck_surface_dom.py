# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""The selectors a test may read in the served deck viewer: the DOM contract of design §10.3."""

from __future__ import annotations

from deck_viewer_answers import BLOCK_SLUGS

ROOT = '[data-surface="root"]'
TAB = '[data-surface="tab"]'
PANEL = '[data-surface="panel"]'
STAGE = '[data-surface="stage"]'
THUMB = '[data-surface="thumb"]'
TRAY = '[data-surface="tray"]'
CARD = '[data-surface="card"]'
FRAME = '[data-surface="frame"]'
NOTICE = '[data-surface="notice"]'
OUTLINE_ROW = '[data-surface="outline-row"]'
OUTLINE_DETAIL = '[data-surface="outline-detail"]'
DOC = '[data-surface="doc"]'
#: ``ViewChrome``'s controls by name.
CHROME = {
    name: f'[data-chrome="{name}"]'
    for name in ("reload", "settings", "fold", "fullscreen", "settings-panel", "lang", "theme", "status")
}


def root_in(state: str) -> str:
    """The surface's root once its ``data-state`` is ``state`` (empty, loading, failed, ready)."""
    return f'{ROOT}[data-state="{state}"]'


def tab(name: str) -> str:
    return f'{TAB}[data-tab="{name}"]'


def panel(name: str) -> str:
    return f'{PANEL}[data-tab="{name}"]'


def thumb(slug: str) -> str:
    return f'{THUMB}[data-slide="{slug}"]'


def outline_row(slug: str) -> str:
    return f'{OUTLINE_ROW}[data-slug="{slug}"]'


def block_frame(name: str) -> str:
    return f'{FRAME}[data-name="{name}"]'


# --- hand-written view, removed at the end of phase 1 ------------------------------------------
# The readers of the hand-written deck-viewer.html several test files share, moved here unchanged
# while those files are pointed at the generated view one at a time.


def _started(host, view: dict) -> None:
    """Hand the view its deck the way a host does, and wait for the first slide to be drawn."""
    host.tool_result({"structuredContent": {"deck_id": view["deck_id"], "tab": "slides"}})
    assert host.wait("window.viewCount('#stage iframe, #stage img') > 0"), "no slide was drawn"


def _open(host, answers: dict, *, width: int = 770) -> None:
    """Hand the view its deck on the Slides tab and wait for the first slide (``cover``)."""
    host.set_width(width)
    host.settle(0.3)
    host.tool_result({"structuredContent": {"deck_id": answers["deck"]["deck_id"], "tab": "slides"}})
    assert host.wait("window.viewCount('#stage > iframe, #stage > img') > 0"), f"no slide was drawn: {host.log()}"
    host.settle(0.3)


def _go(host, slug: str) -> None:
    """Step to ``slug`` with the view's own keys and wait until it is the slide on the stage."""
    for _ in range(len(BLOCK_SLUGS)):
        if host.text("#stage-slug") == slug:
            break
        at = BLOCK_SLUGS.index(host.text("#stage-slug"))
        host.press("ArrowRight" if BLOCK_SLUGS.index(slug) > at else "ArrowLeft")
        host.settle(0.15)
    assert host.text("#stage-slug") == slug, host.log()
    host.settle(0.3)
