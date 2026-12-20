# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Folding a view away, in a real browser: the deck viewer and the style gallery.

Run by the browser job (``SDPM_TEST_BROWSER=1``). A view sits in the conversation at the
height of its content and stays there, one for every tool call that drew one, and a host
need not offer a way to put it away: the controls Kiro Crew draws on the frame only make it
larger. MCP Apps has no display mode for less room either. What a host that sizes the frame
from the size a view reports does honour is a smaller size, so each view has a button that
hides everything under its header and reports the height of what is left.

The host here sizes the frame from that report, as a host panel does, so what is checked is
the frame's own height and not only what the view says about itself.
"""

from __future__ import annotations

import contextlib
import json
import os
from pathlib import Path

import deck_surface_dom as dom
import pytest
from mcp_app_host import FULLSCREEN_HEIGHT, mounted
from deck_viewer_answers import VIEWS, SIXTEEN_NINE_BOX, needs_surface, served
from deck_viewer_answers import answers as _answers
from deck_viewer_answers import payloads as _payloads

from sdpm.engine.html.browser import find_browser
from sdpm.tools import apps

#: Every check here lays a view out, so the whole module belongs to the browser job.
pytestmark = pytest.mark.skipif(
    os.environ.get("SDPM_TEST_BROWSER") != "1",
    reason="real-browser check: set SDPM_TEST_BROWSER=1 with Chrome or Edge installed")

_ENV_BROWSER = os.environ.get("SDPM_BROWSER")

SLUGS = ["cover", "points"]
STYLES = {"styles": [{"name": "aws-sa-bloom"}]}
PREVIEWS = {"previews": {"aws-sa-bloom": {
    "whole": True, "slides": ["<!DOCTYPE html><html><body>one</body></html>",
                              "<!DOCTYPE html><html><body>two</body></html>"]}},
            "missing": []}

#: What each view shows under its header, which is what folding takes away.
BODY = {apps.DECK_VIEWER: dom.panel("slides"), apps.GALLERY: "#list"}
#: The padding #app (the gallery) and #root (the deck viewer, view.css) put above and below
#: their content, which a folded view keeps.
PADDING = 24
#: Each view's controls: the gallery's own, the deck viewer's ``ViewChrome`` (design §10.3).
FOLD = {apps.DECK_VIEWER: dom.CHROME["fold"], apps.GALLERY: "#fold"}
FULLSCREEN = {apps.DECK_VIEWER: dom.CHROME["fullscreen"], apps.GALLERY: "#fullscreen"}
SETTINGS = {apps.DECK_VIEWER: dom.CHROME["settings"], apps.GALLERY: "#settings"}
SETTINGS_PANEL = {apps.DECK_VIEWER: dom.CHROME["settings-panel"], apps.GALLERY: "#settings-panel"}
STATUS = {apps.DECK_VIEWER: dom.CHROME["status"], apps.GALLERY: "#status"}


@pytest.fixture(autouse=True)
def use_browser(monkeypatch):
    """Undo conftest's SDPM_BROWSER=none. Fails (not skips) without a browser, so a CI run
    that lost its browser is red."""
    if _ENV_BROWSER:
        monkeypatch.setenv("SDPM_BROWSER", _ENV_BROWSER)
    else:
        monkeypatch.delenv("SDPM_BROWSER", raising=False)
    if os.environ.get("SDPM_TEST_BROWSER") == "1" and find_browser() is None:
        pytest.fail("SDPM_TEST_BROWSER=1 but no Chrome or Edge found (set SDPM_BROWSER to its path)")


@contextlib.contextmanager
def _shown(name: str, tmp_path: Path):
    """One of the two views with something in it: a deck of two slides on its Slides tab,
    or a gallery of one style whose preview has arrived."""
    if name == apps.DECK_VIEWER:
        view, previews = _payloads(SIXTEEN_NINE_BOX, SLUGS, declare_size=True)
        with mounted(served(name), tmp_path, answers=_answers(view, previews)) as host:
            dom.started(host, view["deck_id"])
            assert host.wait(f"window.viewCount({json.dumps(dom.THUMB)}) === 2")
            host.settle(0.5)
            yield host
    else:
        with mounted(apps.view_html(name), tmp_path, answers={"style_previews": PREVIEWS}) as host:
            host.tool_result({"structuredContent": STYLES})
            assert host.wait('window.viewCount("#grid .card") === 1'), "the gallery drew no style"
            assert host.wait('window.viewCount("#grid .thumb iframe") === 1'), "no preview arrived"
            host.settle(0.5)
            yield host


def _folded(host, name: str) -> bool:
    if name == apps.DECK_VIEWER:
        return host.attr(dom.ROOT, "data-collapsed") == "true"
    return host.attr("#app", "data-folded") == "true"


def _fold(host, name: str) -> None:
    assert host.click(FOLD[name]), "there is no fold button to press"
    host.settle(0.4)


def _header_height(host, name: str) -> float:
    if name == apps.DECK_VIEWER:
        box = dom.header_box(host)
        return box[3] - box[1]
    return host.rect("header")[1]


def _body_shown(host, name: str) -> bool:
    """Whether what the view shows under its header is drawn (the deck viewer draws no panel
    while it is folded)."""
    return host.count(BODY[name]) > 0 and host.style(BODY[name], "display") != "none"


def _choose_language(host, name: str, value: str) -> str | None:
    """Choose a language in the view's settings (the deck viewer's are in a panel)."""
    return dom.choose(host, "lang", value) if name == apps.DECK_VIEWER else host.choose("#lang", value)


def _fits(host) -> None:
    """The frame is as tall as what the view holds, to the px above it: a gallery card is a
    fraction of a px tall at most widths, and the view reports the whole px that holds it."""
    assert 0 <= host.frame_height() - host.content_height() <= 1, \
        f"a frame of {host.frame_height()} px for {host.content_height()} px: {host.log()}"


def _same_height_again(host, before: int) -> None:
    """The frame fits the open view again after full screen, at the height it had.

    To within a few px, and not exactly: a gallery card is as tall as it is wide, and this
    browser draws a scrollbar beside the view before full screen that is gone after it, so
    the cards come back 15 px wider and 2 px taller. That is so without any of this, and
    it is not what these checks are about.
    """
    _fits(host)
    assert abs(host.frame_height() - before) <= 4, \
        f"{host.frame_height()} px after full screen, {before} px before: {host.log()}"


def _announces_nothing(host) -> None:
    """Make this host one that answers a display-mode request and says nothing more.

    The spec has a host return the mode in its answer and lets it announce the change in a
    host-context-changed notification as well; this test host does both. Dropping the
    notification on its way to the view leaves the answer as the only word the view gets.
    """
    host.eval(
        "(function(){var w=document.getElementById('frame').contentWindow;"
        "var real=w.postMessage.bind(w);"
        "w.postMessage=function(m,o){"
        "if(m&&m.method==='ui/notifications/host-context-changed')return;real(m,o)};})();0")


def _arrow(host, name: str) -> str:
    """What the fold button draws: the symbol it uses, or the path it is drawn with."""
    if name == apps.DECK_VIEWER:
        return host.attr(f"{FOLD[name]} use", "href")
    return host.attr("#fold-icon use", "href") or host.attr("#fold-icon path", "d")


def _visible_under_header(host, name: str) -> str:
    """The names of everything still drawn below the header, comma-separated: the gallery's
    ids; the deck viewer's ``data-chrome`` or ``data-surface`` names of what its root holds
    besides the header, and its status line wherever it is.

    Drawn is taking room: the status line with nothing to say stays in the page, so that a
    screen reader has met the region before a message arrives in it, and is no line and no
    margin, which is nothing a reader sees."""
    if name == apps.DECK_VIEWER:
        return host.eval(
            "(function(){var d=document.getElementById('frame').contentDocument;"
            f"var root=d.querySelector({json.dumps(dom.ROOT)}),tab=d.querySelector({json.dumps(dom.TAB)});"
            f"var status=d.querySelector({json.dumps(STATUS[name])});"
            "var nodes=Array.prototype.filter.call(root.children,function(n){return !n.contains(tab)});"
            "if(status&&nodes.indexOf(status)<0&&!nodes.some(function(n){return n.contains(status)}))nodes.push(status);"
            "return nodes.filter(function(n){var s=getComputedStyle(n);return s.display!=='none'&&"
            "n.getBoundingClientRect().height+parseFloat(s.marginTop)+parseFloat(s.marginBottom)>0})"
            ".map(function(n){return n.dataset.chrome||n.dataset.surface||n.id||n.tagName}).join(',')})()")
    return host.eval(
        "(function(){var d=document.getElementById('frame').contentDocument;"
        "return Array.prototype.filter.call(d.querySelectorAll('#app > :not(header)'),"
        "function(n){var s=getComputedStyle(n);return s.display!=='none'&&"
        "n.getBoundingClientRect().height+parseFloat(s.marginTop)+parseFloat(s.marginBottom)>0})"
        ".map(function(n){return n.id||n.tagName}).join(',')})()")


def _say(host, name: str, text: str) -> str:
    """Put ``text`` in the view's status line and return what it reads."""
    return host.eval(
        "(function(){var d=document.getElementById('frame').contentDocument;"
        f"d.querySelector({STATUS[name]!r}).textContent={text!r};"
        f"return d.querySelector({STATUS[name]!r}).textContent}})()")


def _bottom(host, selector: str) -> float:
    """How far down the frame one of the view's elements reaches, in CSS px."""
    return host.eval(
        "document.getElementById('frame').contentDocument"
        f".querySelector({selector!r}).getBoundingClientRect().bottom")


@pytest.mark.parametrize("name", VIEWS)
class TestFoldingAViewAway:
    def test_a_folded_view_is_as_tall_as_its_header(self, tmp_path: Path, name) -> None:
        with _shown(name, tmp_path) as host:
            open_height = host.frame_height()
            assert open_height > 150, f"the view is only {open_height} px tall to begin with"
            _fold(host, name)
            assert _folded(host, name)
            header = _header_height(host, name)
            assert host.frame_height() == round(header) + PADDING, \
                f"frame {host.frame_height()} px, header {header} px"
            assert host.frame_height() == host.content_height()
            assert host.sizes()[-1] == host.frame_height(), host.log()

    def test_nothing_under_the_header_is_left_on_screen(self, tmp_path: Path, name) -> None:
        """With nothing to report, a folded view is its header and no more.

        The status line is exempt from the rule that hides everything under the header, so
        this also pins that an empty one is still hidden — otherwise a folded view would
        carry a blank line it has no use for.
        """
        with _shown(name, tmp_path) as host:
            _fold(host, name)
            assert _visible_under_header(host, name) == "", \
                f"still drawn under the header: {_visible_under_header(host, name)}"

    def test_a_message_stays_readable_while_the_view_is_folded(
        self, tmp_path: Path, name
    ) -> None:
        """The header's buttons still work folded, so their answer has to be visible.

        `open-file`, `open-folder` and `refresh` all report what happened through the
        status line, and `display:none` would both hide the text and take the live region
        out of the accessibility tree, so a screen reader would not hear it either. The
        text is put there directly rather than through a button, because the rule under
        test is about the folded view, not about which button wrote the message.
        """
        with _shown(name, tmp_path) as host:
            _fold(host, name)
            quiet = host.frame_height()
            assert _say(host, name, "Opened the deck folder") == "Opened the deck folder"
            host.settle(0.4)
            assert _folded(host, name), "writing a message opened the view"
            assert host.style(STATUS[name], "display") != "none", \
                "the answer to a button that still works is invisible"
            assert _visible_under_header(host, name) == "status", _visible_under_header(host, name)
            assert host.frame_height() > quiet, (
                f"the message is drawn but the frame stayed {host.frame_height()} px, "
                f"so the host has nowhere to show it: {host.log()}")
            assert host.frame_height() == host.content_height()
            assert _say(host, name, "") == ""
            host.settle(0.4)
            assert _visible_under_header(host, name) == "", _visible_under_header(host, name)
            assert host.style(STATUS[name], "display") != "none", \
                "the live region is out of the page, where a message would arrive unannounced"
            assert host.frame_height() == quiet, \
                f"back to nothing to report, but {host.frame_height()} px not {quiet} px"

    def test_opening_it_again_gives_back_the_height_it_had(self, tmp_path: Path, name) -> None:
        with _shown(name, tmp_path) as host:
            open_height = host.frame_height()
            _fold(host, name)
            _fold(host, name)
            assert not _folded(host, name)
            assert _body_shown(host, name)
            assert host.frame_height() == open_height, host.log()

    def test_the_button_says_what_pressing_it_will_do(self, tmp_path: Path, name) -> None:
        fold = FOLD[name]
        with _shown(name, tmp_path) as host:
            assert host.attr(fold, "aria-label") == "Fold this view away"
            assert host.attr(fold, "aria-expanded") == "true"
            arrow_open = _arrow(host, name)
            _fold(host, name)
            assert host.attr(fold, "aria-label") == "Open this view"
            assert host.attr(fold, "title") == "Open this view"
            assert host.attr(fold, "aria-expanded") == "false"
            assert _arrow(host, name) != arrow_open, "the arrow points the same way folded and open"
            _fold(host, name)
            assert host.attr(fold, "aria-label") == "Fold this view away"
            assert host.attr(fold, "aria-expanded") == "true"
            assert _arrow(host, name) == arrow_open

    def test_it_stays_folded_when_the_view_draws_itself_again(self, tmp_path: Path, name) -> None:
        """Choosing a language redraws everything the view says, which is the largest
        redraw a reader can ask for. It says the button's words again, in that language,
        and leaves the view as it was."""
        with _shown(name, tmp_path) as host:
            _fold(host, name)
            folded_height = host.frame_height()
            assert _choose_language(host, name, "ja") == "ja"
            host.settle(0.5)
            assert _folded(host, name), "choosing a language opened the view"
            assert host.attr(FOLD[name], "aria-label") == "このビューを開く"
            assert host.frame_height() == folded_height, host.log()
            _fold(host, name)
            assert host.attr(FOLD[name], "aria-label") == "このビューを畳む"


@pytest.mark.parametrize("name", VIEWS)
class TestInFullScreen:
    """In full screen the host owns the frame's height, so there is nothing to fold into."""

    def test_the_button_goes_and_comes_back(self, tmp_path: Path, name) -> None:
        with _shown(name, tmp_path) as host:
            assert host.style(FOLD[name], "display") != "none"
            host.context(displayMode="fullscreen")
            host.settle(0.4)
            assert host.style(FOLD[name], "display") == "none", "a fold button in full screen"
            host.context(displayMode="inline")
            host.settle(0.4)
            assert host.style(FOLD[name], "display") != "none", "the button did not come back"

    def test_it_follows_the_mode_whatever_language_the_reader_chose(self, tmp_path: Path, name) -> None:
        """A view left on the host's language says everything again when the host's context
        changes, the fold button included, which hid whether the fold listens for itself.
        One whose reader chose a language does not."""
        with _shown(name, tmp_path) as host:
            assert _choose_language(host, name, "en") == "en"
            host.settle(0.3)
            _fold(host, name)
            host.context(displayMode="fullscreen")
            host.settle(0.4)
            assert not _folded(host, name), "folded in full screen"
            assert host.style(FOLD[name], "display") == "none", "a fold button in full screen"
            host.context(displayMode="inline")
            host.settle(0.4)
            assert host.style(FOLD[name], "display") != "none", "the button did not come back"

    def test_a_folded_view_opens_when_the_host_takes_it_full_screen(self, tmp_path: Path, name) -> None:
        with _shown(name, tmp_path) as host:
            open_height = host.frame_height()
            _fold(host, name)
            host.context(displayMode="fullscreen")
            host.settle(0.4)
            assert host.frame_height() == FULLSCREEN_HEIGHT
            assert not _folded(host, name), "the whole screen for a header and nothing under it"
            assert _body_shown(host, name)
            # It comes back open, at the height it had before it was folded.
            host.context(displayMode="inline")
            host.settle(0.5)
            assert not _folded(host, name)
            _same_height_again(host, open_height)


@pytest.mark.parametrize("name", VIEWS)
class TestTheControlsBesideIt:
    """The header's other two controls, which every view has: full screen and the settings."""

    def test_full_screen_from_a_folded_view_opens_it(self, tmp_path: Path, name) -> None:
        """Through the view's own button, which asks the host for the mode. A host answers
        that request and need not also announce the change, so the fold cannot wait to be
        told: this host is made one that announces nothing."""
        with _shown(name, tmp_path) as host:
            _announces_nothing(host)
            open_height = host.frame_height()
            _fold(host, name)
            assert host.click(FULLSCREEN[name]), host.log()
            assert host.wait('window.hostLog.join("|").indexOf("display mode fullscreen") >= 0'), host.log()
            host.settle(0.4)
            assert not _folded(host, name)
            assert host.style(FOLD[name], "display") == "none"
            assert _body_shown(host, name)
            assert host.click(FULLSCREEN[name]), host.log()
            assert host.wait('window.hostLog.join("|").indexOf("display mode inline") >= 0'), host.log()
            host.settle(0.5)
            assert host.style(FOLD[name], "display") != "none"
            if name == apps.GALLERY:
                _same_height_again(host, open_height)
            else:
                assert host.frame_height() == open_height, host.log()

    def test_the_settings_open_in_a_folded_view_without_being_cut_off(self, tmp_path: Path, name) -> None:
        """The settings hang below the header, where a folded frame ends. The frame grows
        for them while they are open and goes back when they close."""
        with _shown(name, tmp_path) as host:
            _fold(host, name)
            folded_height = host.frame_height()
            assert host.click(SETTINGS[name])
            host.settle(0.4)
            assert _folded(host, name)
            assert _bottom(host, SETTINGS_PANEL[name]) <= host.frame_height(), \
                f'the settings end at {_bottom(host, SETTINGS_PANEL[name])} in a frame of {host.frame_height()}'
            assert host.click(SETTINGS[name])
            host.settle(0.4)
            assert host.frame_height() == folded_height, host.log()


@needs_surface
class TestTheDeckViewer:
    def test_a_tab_pressed_while_folded_opens_the_view_on_that_tab(self, tmp_path: Path) -> None:
        name = apps.DECK_VIEWER
        with _shown(name, tmp_path) as host:
            _fold(host, name)
            assert host.click(dom.tab("outline"))
            host.settle(0.4)
            assert not _folded(host, name), "the tab was pressed and the view stayed folded"
            assert host.attr(dom.tab("outline"), "aria-selected") == "true"
            assert host.count(dom.panel("outline")) == 1
            assert host.attr(dom.panel("outline"), "hidden") is None
            assert host.style(dom.panel("outline"), "display") != "none"
            assert host.attr(FOLD[name], "aria-expanded") == "true"
            assert host.frame_height() > 150

    def test_the_arrow_keys_move_no_slide_while_the_view_is_folded(self, tmp_path: Path) -> None:
        """They would move a slide nobody can see, and fetch its preview: a tool call for a
        change with nothing on screen to show it."""
        name = apps.DECK_VIEWER
        with _shown(name, tmp_path) as host:
            assert dom.stage_slug(host) == "cover"
            asked = len(host.calls("slide_preview"))
            _fold(host, name)
            host.press("ArrowRight")
            host.settle(0.4)
            assert len(host.calls("slide_preview")) == asked, "an arrow key fetched a preview"
            _fold(host, name)
            assert dom.stage_slug(host) == "cover", "a slide moved while the view was folded"
            host.press("ArrowRight")
            current = json.dumps(f'{dom.THUMB}[aria-current="true"]')
            assert host.wait(f"window.viewAttr({current}, 'data-slide') === 'points'"), dom.stage_slug(host)

    def test_the_controls_are_one_block_on_a_second_row_at_320_px(self, tmp_path: Path) -> None:
        """At 320 px a local server's header (four tabs, the two "open" buttons, the view's
        own four controls) has no one row to hold it: under 481 px of the surface the
        operations and the view's controls go under the tabs as one block (design §6.8), and
        nothing runs past the panel."""
        view, previews = _payloads(SIXTEEN_NINE_BOX, SLUGS, declare_size=True)
        view["open"] = {"file": True, "folder": True}
        with mounted(served(apps.DECK_VIEWER), tmp_path, answers=_answers(view, previews)) as host:
            dom.started(host, view["deck_id"])
            assert dom.named_count(host, dom.words("deckSurface.operations.openPptx")) == 1, \
                "this host shows no open buttons"
            host.set_width(320)
            host.settle(0.4)
            tabs = host.box('[role="tablist"]')
            reload, full = host.box(dom.CHROME["reload"]), host.box(dom.CHROME["fullscreen"])
            assert reload[1] >= tabs[3] - 1, f"the controls {reload} are not on a row under the tabs {tabs}"
            assert abs(reload[1] - full[1]) < 2, f"the controls are not one block: {reload} vs {full}"
            assert host.overflow("html") == 0, "the header runs off the side of the panel"
            # Folded, those two rows are all there is.
            _fold(host, apps.DECK_VIEWER)
            assert host.frame_height() == round(_header_height(host, apps.DECK_VIEWER)) + PADDING


class TestTheStyleGallery:
    def test_all_slides_of_a_style_asks_the_host_for_nothing(self, tmp_path: Path) -> None:
        """They open where the cards were. The gallery used to ask for the whole screen here
        and to give it back on "Back", also where the reader had taken it themselves; the
        full-screen control is the one thing in a view that changes the host's layout."""
        with _shown(apps.GALLERY, tmp_path) as host:
            open_height = host.frame_height()
            assert host.click('#grid button[data-action="all"]'), "the style cannot be opened"
            assert host.wait('window.viewCount("#detail .thumb iframe") === 2'), host.log()
            host.settle(0.4)
            assert [line for line in host.log() if line.startswith("display mode")] == []
            assert host.style("#cards", "display") == "none"
            assert host.style("#fold", "display") != "none", "inline, and the fold button went"
            _fits(host)
            assert host.click("#back")
            host.settle(0.5)
            assert host.style("#cards", "display") != "none"
            assert host.count("#detail .thumb") == 0
            assert [line for line in host.log() if line.startswith("display mode")] == []
            _same_height_again(host, open_height)
            _fold(host, apps.GALLERY)
            assert host.frame_height() < 100, host.log()

    def test_back_leaves_the_reader_in_the_full_screen_they_chose(self, tmp_path: Path) -> None:
        with _shown(apps.GALLERY, tmp_path) as host:
            assert host.click("#fullscreen"), host.log()
            assert host.wait('window.hostLog.join("|").indexOf("display mode fullscreen") >= 0'), host.log()
            host.settle(0.4)
            assert host.click('#grid button[data-action="all"]'), "the style cannot be opened"
            assert host.wait('window.viewCount("#detail .thumb iframe") === 2'), host.log()
            assert host.click("#back")
            host.settle(0.5)
            assert [line for line in host.log() if line.startswith("display mode inline")] == [], \
                "Back ended a full screen the reader had asked for"
            assert host.frame_height() == FULLSCREEN_HEIGHT
