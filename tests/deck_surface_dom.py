# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""The selectors a test may read in the served deck viewer: the DOM contract of design §10.3."""

from __future__ import annotations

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
