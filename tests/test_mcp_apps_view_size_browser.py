# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""The size a view reports to its host, in a real browser, around full screen.

Run by the browser job (``SDPM_TEST_BROWSER=1``). The host here sizes the frame from what
the view reports, as a host panel does, so a frame left as tall as the full screen shows up
in the frame's own height and not only in the numbers.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from deck_surface_dom import CHROME
from deck_viewer_answers import served
from mcp_app_host import FULLSCREEN_HEIGHT, mounted

from sdpm.engine.html.browser import find_browser
from sdpm.tools import apps

real_browser = pytest.mark.skipif(
    os.environ.get("SDPM_TEST_BROWSER") != "1",
    reason="real-browser check: set SDPM_TEST_BROWSER=1 with Chrome or Edge installed")

_ENV_BROWSER = os.environ.get("SDPM_BROWSER")
# Each document by test id: the deck viewer's tests mount the generated one.
DOCUMENTS = {
    apps.DECK_VIEWER: lambda: served(apps.DECK_VIEWER),
    apps.GALLERY: lambda: served(apps.GALLERY),
}
VIEWS = list(DOCUMENTS)
# The full-screen control: the gallery's id, the deck viewer's data-chrome (design §10.3).
FULL_SCREEN = {apps.DECK_VIEWER: CHROME["fullscreen"]}


@pytest.fixture
def use_browser(monkeypatch):
    """Undo conftest's SDPM_BROWSER=none. Fails (not skips) without a browser, so a CI run
    that lost its browser is red."""
    if _ENV_BROWSER:
        monkeypatch.setenv("SDPM_BROWSER", _ENV_BROWSER)
    else:
        monkeypatch.delenv("SDPM_BROWSER", raising=False)
    if find_browser() is None:
        pytest.fail("SDPM_TEST_BROWSER=1 but no Chrome or Edge found (set SDPM_BROWSER to its path)")


def _a_px(reported: int, content: int) -> bool:
    """A report is the whole px that holds the content: a fractional height (the deck viewer
    reserves its Slides tab's height before the deck, 853.x px) is reported as the px above it."""
    return 0 <= reported - content <= 1


@real_browser
@pytest.mark.parametrize("view", VIEWS)
def test_a_view_reports_the_height_of_its_content(tmp_path: Path, use_browser, view) -> None:
    with mounted(DOCUMENTS[view](), tmp_path) as host:
        host.settle()
        assert host.sizes(), "the view reported no size at all"
        assert _a_px(host.sizes()[-1], host.content_height()), (host.sizes()[-1], host.content_height())
        assert _a_px(host.frame_height(), host.content_height()), (host.frame_height(), host.content_height())


@real_browser
@pytest.mark.parametrize("view", VIEWS)
def test_the_frame_fits_the_content_again_when_the_host_ends_full_screen(
        tmp_path: Path, use_browser, view) -> None:
    """The bug this covers: the view measured the document, whose height is the larger of its
    content and its frame, so once the host had grown the frame it could never read smaller.
    The frame stayed as tall as the full screen, the content at the top and a band below."""
    with mounted(DOCUMENTS[view](), tmp_path) as host:
        host.settle()
        inline = host.frame_height()
        assert _a_px(inline, host.content_height())

        host.context(displayMode="fullscreen")
        host.settle()
        assert host.frame_height() == FULLSCREEN_HEIGHT

        host.context(displayMode="inline")
        host.settle()
        assert host.sizes()[-1] == inline, host.log()
        assert host.frame_height() == inline, host.log()


@real_browser
@pytest.mark.parametrize("view", VIEWS)
def test_the_frame_fits_the_content_again_when_the_reader_leaves_full_screen(
        tmp_path: Path, use_browser, view) -> None:
    """The same, through the view's own control, which asks the host for the mode itself."""
    with mounted(DOCUMENTS[view](), tmp_path) as host:
        host.settle()
        inline = host.frame_height()
        assert _a_px(inline, host.content_height())

        assert host.click(FULL_SCREEN.get(view, "#fullscreen")), host.log()
        assert host.wait('window.hostLog.join("|").indexOf("display mode fullscreen") >= 0'), host.log()
        host.settle()
        assert host.frame_height() == FULLSCREEN_HEIGHT

        assert host.click(FULL_SCREEN.get(view, "#fullscreen")), host.log()
        assert host.wait('window.hostLog.join("|").indexOf("display mode inline") >= 0'), host.log()
        host.settle()
        assert host.sizes()[-1] == inline, host.log()
        assert host.frame_height() == inline, host.log()


@real_browser
@pytest.mark.parametrize("view", VIEWS)
def test_a_view_reports_no_size_while_the_host_owns_the_frame(tmp_path: Path, use_browser, view) -> None:
    """In full screen the host decides the frame; a size from the view would fight it."""
    with mounted(DOCUMENTS[view](), tmp_path) as host:
        host.settle()
        host.context(displayMode="fullscreen")
        host.settle()
        assert [line for line in host.log() if line.startswith("size ") and "fullscreen" in line] == []
        assert host.frame_height() == FULLSCREEN_HEIGHT


@real_browser
@pytest.mark.parametrize("view", VIEWS)
def test_a_size_measured_as_the_host_takes_the_frame_is_not_sent(tmp_path: Path, use_browser, view) -> None:
    """A host that goes to full screen resizes the frame and says so, in that order or the
    other, and the browser may hand the view the resize first. A size measured then is the
    inline one, and reporting it tells the host how tall to make a frame it has just taken
    for itself. The check above met this once in a dozen runs, as "size 738 in fullscreen",
    once the view was tall enough for this host's own page to gain and lose a scrollbar
    round it. Here the order is forced: the host has said so (the message is on its way),
    then the view sees a resize and measures, as its observer does."""
    with mounted(DOCUMENTS[view](), tmp_path) as host:
        host.settle()
        host.eval(
            "(function(){var f=document.getElementById('frame'),w=f.contentWindow,d=f.contentDocument;"
            "var tall=d.createElement('div');tall.style.height='300px';d.body.appendChild(tall);"
            "window.hostContext({displayMode:'fullscreen'});"
            "w.dispatchEvent(new w.Event('resize'));"
            "w.sdpmBridge.reportSize();})();0")
        host.settle()
        assert [line for line in host.log() if line.startswith("size ") and "fullscreen" in line] == []
        assert host.frame_height() == FULLSCREEN_HEIGHT


@real_browser
@pytest.mark.parametrize("view", VIEWS)
def test_a_view_reports_again_when_its_content_grows(tmp_path: Path, use_browser, view) -> None:
    """The guard against repeating a size must not swallow a real change."""
    with mounted(DOCUMENTS[view](), tmp_path) as host:
        host.settle()
        before = host.frame_height()
        host.eval('(function(){var d=document.getElementById("frame").contentDocument;'
                  'var tall=d.createElement("div");tall.style.height="400px";'
                  'd.body.appendChild(tall);})();0')
        assert host.wait(f"window.frameHeight() > {before}", 3.0), host.log()
        # To the px above: a slide's height is a fraction of a px at most widths, and the view
        # reports the whole px that holds it (1016 for 1015.x on CI's Linux Chrome).
        assert 0 <= host.frame_height() - host.content_height() <= 1, host.log()
