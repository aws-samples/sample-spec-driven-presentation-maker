# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""A view is one height whatever it holds, and says what it is waiting for, in a real browser.

Run by the browser job (``SDPM_TEST_BROWSER=1``). What is checked here is what a reader of a
conversation sees of a view that is not simply showing its content: how tall it is on each
tab and before there is anything in it, what stands where the content will be while it is on
its way, when it could not be had and when there is none, and the scrollbar a view has no
use for.

The numbers these replace, for one deck in a 770 px panel: the deck viewer was 561 px on
Brief, 556 on Outline and 669 on Slides, 141 px before the deck arrived, and 8 px shorter on
a tab reached after another one wherever a scrollbar takes room. The gallery opened at 94 px
and grew twice.
"""

from __future__ import annotations

import contextlib
import copy
import json
import os
import time
from pathlib import Path

import deck_surface_dom as dom
import pytest
from mcp_app_host import FULLSCREEN_HEIGHT, mounted
from deck_viewer_answers import VIEWS, SIXTEEN_NINE_BOX, served
from deck_viewer_answers import SPEC_SLUGS as SLUGS
from deck_viewer_answers import answers as _answers
from deck_viewer_answers import payloads as _payloads
from deck_viewer_answers import specs as _specs

from sdpm.engine.html.browser import find_browser
from sdpm.tools import apps

#: Every check here lays a view out, so the whole module belongs to the browser job.
pytestmark = pytest.mark.skipif(
    os.environ.get("SDPM_TEST_BROWSER") != "1",
    reason="real-browser check: set SDPM_TEST_BROWSER=1 with Chrome or Edge installed")

_ENV_BROWSER = os.environ.get("SDPM_BROWSER")
TABS = ["brief", "artDirection", "outline", "slides"]
#: The padding #app (the gallery) and #root (the deck viewer, view.css) put round their content.
PADDING = 12
#: Each view's controls: the gallery's own, the deck viewer's ``ViewChrome`` (design §10.3).
FULLSCREEN = {apps.DECK_VIEWER: dom.CHROME["fullscreen"], apps.GALLERY: "#fullscreen"}
STATUS = {apps.DECK_VIEWER: dom.CHROME["status"], apps.GALLERY: "#status"}
#: The last thing each view draws, which its padding is under.
LAST = {apps.DECK_VIEWER: dom.ROOT, apps.GALLERY: "#list"}
#: What stands where the content will be while there is none (the deck viewer's ``ReadState``).
BLANK = {apps.DECK_VIEWER: dom.READ_STATE, apps.GALLERY: "#blank"}
#: How long the slow host of these tests takes to answer, in ms, and how long to wait for it.
SLOW = 1200
LANDED = SLOW / 1000 + 0.8

FRAME = "document.getElementById('frame')"
DOC = FRAME + ".contentDocument"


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
def _deck(tmp_path: Path, view: dict, previews: dict, *, width: int = 770, theme: str = "dark",
          tab: str | None = "slides", answers: dict | None = None, window: tuple[int, int] = (1000, 900)):
    """The deck viewer in a panel ``width`` wide, handed ``view`` on ``tab`` (None: not yet), in
    a browser window of ``window`` ``(width, height)``."""
    given = _answers(view, previews) if answers is None else answers
    with mounted(served(apps.DECK_VIEWER), tmp_path, theme=theme, answers=given, window=window) as host:
        host.set_width(width)
        host.settle(0.4)
        if tab:
            _open(host, view, tab)
        yield host


def _open(host, view: dict, tab: str) -> None:
    host.tool_result({"structuredContent": {"deck_id": view["deck_id"], "tab": tab}})
    assert host.wait(f"window.viewCount({json.dumps(dom.root_in('ready'))}) > 0"), host.log()
    if tab == "slides" and view["slides"]:
        assert host.wait(f"window.viewCount({json.dumps(dom.DRAWN)}) > 0"), "no slide was drawn"
    host.settle(0.4)


def _press(host, tab: str) -> None:
    assert host.click(dom.tab(tab)), f"there is no {tab} tab"
    host.settle(0.35)


def _fits(host) -> None:
    """The frame is as tall as what the view holds, to the px above it: a slide's height is a
    fraction of a px at most widths, and the view reports the whole px that holds it."""
    assert 0 <= host.frame_height() - host.content_height() <= 1, \
        f"a frame of {host.frame_height()} px for {host.content_height()} px: {host.log()}"


def _state(host) -> str:
    return dom.state(host)


BRIEF_TEXT = f'{dom.panel("brief")} {dom.DOC}'
#: What each document tab scrolls: the brief's text, the outline's rows.
SCROLLED = {"brief": BRIEF_TEXT, "outline": dom.OUTLINE_ROW}
#: What stands where the panels go before the deck can be shown (``ReadState``).
LOADING = f"{dom.ROOT} [role=status]"
FAILED = f"{dom.ROOT} [role=alert]"


def _saying(host, selector: str) -> int:
    """How many of the live regions ``selector`` names say something. The surface keeps its
    notices' live regions in the page before there is anything to say (and the gallery its
    loading lines), so an empty one is not what stands in for the content."""
    return host.eval(
        f"Array.prototype.filter.call({DOC}.querySelectorAll({json.dumps(selector)}),"
        " function (n) { return n.textContent.trim() !== ''; }).length")


def _scroller(selector: str) -> str:
    """A JS expression: the element ``selector``'s first match scrolls in, its nearest
    ancestor that scrolls (the body when none does); null when nothing matches."""
    return (
        "(function(){var d=" + DOC + ",w=d.defaultView;"
        f"var n=d.querySelector({json.dumps(selector)});if(!n)return null;n=n.parentElement;"
        "while(n&&n!==d.body){var s=w.getComputedStyle(n).overflowY+' '+w.getComputedStyle(n).overflowX;"
        "if(/auto|scroll/.test(s))break;n=n.parentElement}return n})()")


def _scroll_box(host, selector: str) -> dict:
    """The box ``selector`` scrolls in (:func:`_scroller`): its four edges and whether it
    holds more than it shows."""
    out = host.eval(
        "(function(){var n=" + _scroller(selector) + ";if(!n)return null;"
        "var r=n.getBoundingClientRect();"
        "return JSON.stringify({box:[r.left,r.top,r.right,r.bottom],"
        "scrolls:n.scrollHeight>n.clientHeight+1||n.scrollWidth>n.clientWidth+1})})()")
    assert out, f"nothing drawn for {selector}"
    return json.loads(out)


def _line(host, text: str, within: str = dom.ROOT, *, exact: bool = False) -> tuple[float, float, float, float] | None:
    """The box of the innermost element inside ``within`` whose drawn text holds ``text`` (is
    ``text``, with ``exact``)."""
    test = (f"n.textContent.trim()==={json.dumps(text)}" if exact
            else f"n.innerText&&n.innerText.indexOf({json.dumps(text)})>=0")
    out = host.eval(
        "(function(){var d=" + DOC + f";var root=d.querySelector({json.dumps(within)});if(!root)return null;"
        "var found=null;root.querySelectorAll('*').forEach(function(n){"
        f"if(n.getClientRects().length&&{test})found=n}});"
        "if(!found)return null;var r=found.getBoundingClientRect();"
        "return JSON.stringify([r.left,r.top,r.right,r.bottom])})()")
    return tuple(json.loads(out)) if out else None


def _notice_says(words) -> str:
    """A JS expression: whether one of the surface's notices (``Notice.tsx``) holds one of
    ``words`` in its drawn text."""
    return (
        f"Array.prototype.some.call({DOC}.querySelectorAll({json.dumps(dom.NOTICE)}),function(n){{"
        f"return {json.dumps(list(words))}.some(function(w){{return n.innerText.indexOf(w)>=0}})}})")


def _drawn(host, selector: str) -> bool:
    """Whether ``selector`` names an element that is drawn and seen."""
    return host.eval(
        f"(function(){{var n={DOC}.querySelector({json.dumps(selector)});if(!n)return false;"
        "var r=n.getBoundingClientRect();return r.width>0&&r.height>0&&"
        "getComputedStyle(n).visibility!=='hidden'&&!n.closest('[hidden],[inert]')})()")


def _soon(check, seconds: float = 5.0) -> bool:
    """Whether ``check()`` holds within ``seconds``."""
    end = time.monotonic() + seconds
    while not check():
        if time.monotonic() > end:
            return False
        time.sleep(0.05)
    return True


def _opacity(host, selector: str) -> float:
    """How opaque ``selector`` is drawn: its own opacity and every one around it."""
    return host.eval(
        f"(function(){{var n={DOC}.querySelector({json.dumps(selector)}),o=1;"
        "while(n&&n.nodeType===1){o*=parseFloat(getComputedStyle(n).opacity);n=n.parentElement}return o})()")


#: A slide's picture on the stage, the one landed or the one before it while the next is on its way.
PICTURE = f"{dom.STAGE} svg, {dom.STAGE} img"


def _styles(count: int, *, slides: int = 2) -> tuple[dict, dict]:
    names = [f"style-{n:02d}" for n in range(count)]
    page = "<!DOCTYPE html><html><body>{}</body></html>"
    listing = {"styles": [{"name": name, "description": "What this style is for."} for name in names]}
    previews = {"previews": {name: {"whole": True, "slides": [page.format(f"{name} {i}") for i in range(slides)]}
                             for name in names}, "missing": []}
    return listing, previews


@contextlib.contextmanager
def _gallery(tmp_path: Path, count: int | None, *, width: int = 770, answers: dict | None = None):
    """The gallery in a panel ``width`` wide, handed ``count`` styles (None: not yet)."""
    listing, previews = _styles(count or 0)
    served = {"style_previews": previews} if answers is None else answers
    with mounted(apps.view_html(apps.GALLERY), tmp_path, answers=served) as host:
        host.set_width(width)
        host.settle(0.4)
        if count is not None:
            host.tool_result({"structuredContent": listing})
            host.settle(0.6)
        yield host


class TestOneHeightForTheTabs:
    @pytest.mark.parametrize("width", [300, 480, 770])
    def test_pressing_a_tab_does_not_change_how_tall_the_view_is(self, tmp_path: Path, width) -> None:
        view, previews = _specs()
        with _deck(tmp_path, view, previews, width=width) as host:
            tall = host.frame_height()
            _fits(host)
            reported = len(host.sizes())
            for tab in ("brief", "artDirection", "outline", "slides", "outline", "artDirection", "brief"):
                _press(host, tab)
                assert host.frame_height() == tall, f"{tab} is {host.frame_height()} px, Slides was {tall}"
                _fits(host)
            assert host.sizes()[reported:] == [], "pressing a tab reported another size to the host"
            assert host.overflow("html") == 0, "the view scrolls sideways"

    def test_a_document_longer_than_the_tab_scrolls_inside_it(self, tmp_path: Path) -> None:
        view, previews = _specs()
        with _deck(tmp_path, view, previews) as host:
            for tab in ("brief", "outline"):
                _press(host, tab)
                scroller = _scroll_box(host, SCROLLED[tab])
                assert scroller["scrolls"], f"the {tab} is not scrolling what it cannot show"
                bottom = scroller["box"][3]
                assert bottom <= host.frame_height() - PADDING + 1, f"the {tab} runs under the bottom of the view"
                # It has the whole of the tab under its bar, not a slide's height of it with
                # the rest of the tab left empty below.
                assert bottom >= host.frame_height() - PADDING - 1, \
                    f"the {tab} ends at {bottom} in a view of {host.frame_height()}"

    def test_a_document_of_one_line_leaves_its_tab_as_tall(self, tmp_path: Path) -> None:
        """The cap alone made a tab as tall as what it held up to a slide's height: a brief of
        three lines was a view of 229 px, between two of 556 and 669."""
        view, previews = _payloads(SIXTEEN_NINE_BOX, ["cover"], declare_size=True)
        with _deck(tmp_path, view, previews) as host:
            tall = host.frame_height()
            for tab in ("brief", "outline"):
                _press(host, tab)
                assert host.frame_height() == tall, f"{tab} is {host.frame_height()} px, Slides was {tall}"
            _press(host, "brief")
            assert not _scroll_box(host, BRIEF_TEXT)["scrolls"]

    @pytest.mark.parametrize("first", ["outline", "brief"])
    def test_a_tab_is_the_same_height_however_it_was_reached(self, tmp_path: Path, first) -> None:
        """Where a scrollbar takes room the Brief tab was 553 px opened first and 561 px after
        the Slides tab: the view kept a scrollbar it had no use for, 15 px narrower for it."""
        view, previews = _specs()
        seen = {}
        for opened in (first, "slides"):
            with _deck(tmp_path, view, previews, tab=opened) as host:
                heights = []
                for tab in (opened, "slides", "brief", "outline", "slides"):
                    _press(host, tab)
                    heights.append(host.frame_height())
                    assert host.view_width() == 770, \
                        f"on {tab} the view is laid out {host.view_width()} px wide in a 770 px frame"
                seen[opened] = heights
        assert len({h for heights in seen.values() for h in heights}) == 1, seen

    @pytest.mark.parametrize("width", [300, 480, 770])
    def test_the_view_is_that_tall_before_a_deck_is_in_it(self, tmp_path: Path, width: int) -> None:
        """It was 141 px of an empty Outline tab, and everything under it in the conversation
        moved down by the rest when the deck landed. In a 300 px panel it grew 34 px more: the
        tabs gained their check marks and slide count and the controls wrapped under them.

        Where scrollbars take room (Linux, Windows) the thumbnails of a long deck overflow
        their strip and its scrollbar adds its own height once the deck is in: an accepted
        leftover (an always-shown empty track looks broken on a small deck, a hidden one takes
        the visible way to scroll from a mouse). Nothing else may grow."""
        view, previews = _specs()
        with _deck(tmp_path, view, previews, tab=None, width=width) as host:
            empty = host.frame_height()
            _fits(host)
            reported = len(host.sizes())
            _open(host, view, "slides")
            # The strip is the box the thumbnails scroll in; its scrollbar is its height less
            # what it shows and its borders.
            bar = host.eval(
                "(function(){var s=" + _scroller(dom.THUMB) + ";if(!s)return 0;"
                "var c=s.ownerDocument.defaultView.getComputedStyle(s);"
                "return s.offsetHeight-s.clientHeight-parseFloat(c.borderTopWidth)-parseFloat(c.borderBottomWidth)})()")
            assert host.frame_height() == empty + bar, \
                f"{empty} px before the deck, {host.frame_height()} px with it (the strip's scrollbar {bar} px)"
            # One new size for the scrollbar, and none without one.
            assert host.sizes()[reported:] == ([empty + bar] if bar else []), host.log()

    def test_a_reader_who_lifts_the_cap_gets_the_room_on_that_tab_only(self, tmp_path: Path) -> None:
        view, previews = _specs()
        brief = dom.panel("brief")
        show_all, fit = dom.words("deckSurface.fit.showAll"), dom.words("deckSurface.fit.fitHeight")
        with _deck(tmp_path, view, previews) as host:
            tall = host.frame_height()
            _press(host, "brief")
            assert dom.click_named(host, show_all, within=brief), "the brief offers no Show all"
            host.settle(0.5)
            whole = host.frame_height()
            assert whole > tall + 100, f"the whole brief is {whole} px and the capped one {tall}"
            assert not _scroll_box(host, BRIEF_TEXT)["scrolls"]
            _fits(host)
            _press(host, "slides")
            assert host.frame_height() == tall, "the room the brief asked for stayed on the Slides tab"
            _press(host, "brief")
            assert host.frame_height() == whole, "the cap came back by itself"
            assert dom.click_named(host, fit, within=brief)
            host.settle(0.5)
            assert host.frame_height() == tall

    def test_what_is_added_under_the_slide_is_added_to_every_tab(self, tmp_path: Path) -> None:
        """A comment drawn on a slide puts the tray of drafts under the panels. The tray keeps
        its place while it holds nothing (drawn hidden), so the first draft draws it without
        moving the view, and every tab pressed after that is the height the view has now."""
        view, previews = _specs()
        with _deck(tmp_path, view, previews) as host:
            tall = host.frame_height()
            # The tray is in the page from the start and drawn once it holds a draft.
            assert not _drawn(host, dom.TRAY), "a tray with no draft in it"
            assert host.click(dom.COMMENT_TOOL), "there is no comment tool"
            left, top, right, bottom = host.page_box(dom.DRAWN)
            host.drag((left + (right - left) * 0.2, top + (bottom - top) * 0.3),
                      (left + (right - left) * 0.6, top + (bottom - top) * 0.7))
            assert host.wait(f"window.viewCount({json.dumps(dom.CARD_FIELD)}) === 1"), "no card to write in"
            dom.type_into(host, dom.CARD_FIELD, "Make this bigger")
            host.press("Enter")
            assert _soon(lambda: _drawn(host, dom.TRAY)), "one draft, and no tray"
            host.settle(0.6)
            grown = host.frame_height()
            assert grown == tall, f"{grown} px with the tray, {tall} px without: its place was not kept"
            for tab in ("outline", "brief", "slides"):
                _press(host, tab)
                assert host.frame_height() == grown, f"{tab} is {host.frame_height()} px, not {grown}"

    def test_thumbnails_are_not_fetched_for_a_strip_nobody_is_looking_at(self, tmp_path: Path) -> None:
        """The Slides tab keeps its place under the others, so its thumbnails still meet the
        strip's box there. A preview is a tool call, and one for a hidden strip is for nothing."""
        view, previews = _specs()
        with _deck(tmp_path, view, previews) as host:
            host.settle(1.2)
            asked = len(host.calls("slide_preview"))
            assert asked >= 2, "the strip on screen asked for no thumbnails"
            _press(host, "outline")
            # The deck is built again while the reader is on Outline: every preview is new.
            rebuilt, redrawn = copy.deepcopy(view), copy.deepcopy(previews)
            for slide in rebuilt["slides"]:
                slide["preview"] = redrawn[slide["slug"]]["stamp"] = slide["preview"] + "-again"
            host.answers(_answers(rebuilt, redrawn))
            assert host.click(dom.CHROME["reload"])
            host.settle(1.2)
            # The slide on the stage is asked for again, so it is there when the reader comes
            # back; the thumbnails beside it are not.
            assert set(host.calls("slide_preview")[asked:]) <= {SLUGS[0]}, \
                f"fetched for a strip that is not on screen: {host.calls('slide_preview')[asked:]}"
            # Back on the tab, the strip in view is filled.
            _press(host, "slides")
            host.settle(1.2)
            assert len(host.calls("slide_preview")) >= asked + 2, host.calls("slide_preview")[asked:]


class TestBeforeThereIsADeck:
    def test_the_view_says_the_deck_is_on_its_way_and_its_tabs_cannot_be_pressed(self, tmp_path: Path) -> None:
        """It drew the Outline tab over nothing: the bar's "specs/outline.md", a dimmed Edit
        and a dimmed "Outline looks good", for a deck that was not there. The tabs are drawn,
        where they will be, and cannot be pressed until the deck is here (design §6.11)."""
        view, previews = _specs()
        with _deck(tmp_path, view, previews, tab=None) as host:
            assert _state(host) == "loading"
            assert _saying(host, LOADING) == 1
            assert dom.shows(host, dom.words("deckSurface.states.loading"), LOADING)
            assert host.count(dom.TAB) == 4
            assert host.count(f'{dom.TAB}[aria-disabled="true"]') == 4, "a tab can be pressed before there is a deck"
            for tab in TABS:
                assert not _drawn(host, dom.panel(tab)), f"the {tab} panel is drawn before there is a deck"
            assert not _drawn(host, dom.STAGE), "the stage is drawn before there is a deck"

    def test_it_goes_on_saying_so_until_the_deck_is_here(self, tmp_path: Path) -> None:
        view, previews = _specs()
        loading = dom.words("deckSurface.states.loading")
        with _deck(tmp_path, view, previews, tab=None) as host:
            host.slow(SLOW)
            host.tool_result({"structuredContent": {"deck_id": view["deck_id"], "tab": "slides"}})
            host.settle(0.4)
            assert _state(host) == "loading"
            assert host.attr(dom.tab("slides"), "aria-selected") == "true"
            assert dom.shows(host, loading, LOADING)
            assert (host.text(STATUS[apps.DECK_VIEWER]) or "") == "", "the same thing is said twice"
            assert host.wait(f"window.viewCount({json.dumps(dom.root_in('ready'))}) > 0", LANDED + 2)
            assert not dom.shows(host, loading), "it still says the deck is on its way"

    def test_it_says_so_in_the_readers_language(self, tmp_path: Path) -> None:
        view, previews = _specs()
        with _deck(tmp_path, view, previews, tab=None) as host:
            assert dom.choose(host, "lang", "ja") == "ja"
            host.settle(0.3)
            assert dom.shows(host, dom.words("deckSurface.states.loading", "ja"), LOADING)

    def test_a_deck_that_cannot_be_loaded_says_why_and_offers_to_ask_again(self, tmp_path: Path) -> None:
        """It was one grey line under an empty slide that said "Select a slide": the line and
        the grey a view uses for "Loading the deck…"."""
        view, previews = _specs()
        reload = dom.words("deckSurface.states.reload")
        with _deck(tmp_path, view, previews, tab=None, answers={}) as host:
            waiting = host.frame_height()
            host.tool_result({"structuredContent": {"deck_id": view["deck_id"], "tab": "slides"}})
            assert host.wait(f"window.viewCount({json.dumps(dom.root_in('failed'))}) > 0"), host.log()
            host.settle(0.3)
            assert _saying(host, FAILED) == 1, "the failure is not an alert"
            assert dom.shows(host, dom.words("deckSurface.states.loadFailed"), FAILED)
            # mcpViews.deckViewer.couldNotLoadDeck: "Could not load the deck: {reason}"
            reason = dom.words("mcpViews.deckViewer.couldNotLoadDeck").replace("{reason}", "no data in this host")
            assert dom.shows(host, reason, FAILED), host.text(FAILED)
            assert dom.shows(host, dom.words("deckSurface.states.loading")) is False
            assert not _drawn(host, dom.STAGE), "an empty slide is drawn under the reason"
            assert host.frame_height() == waiting
            # The host answers now, and asking again is one press where the reason is.
            host.answers(_answers(view, previews))
            assert dom.click_named(host, reload, within=FAILED), "there is nothing to press to ask again"
            assert host.wait(f"window.viewCount({json.dumps(dom.root_in('ready'))}) > 0"), host.log()
            assert host.wait(f"window.viewCount({json.dumps(dom.DRAWN)}) > 0")
            assert _saying(host, FAILED) == 0

    def test_the_reason_is_said_again_in_another_language(self, tmp_path: Path) -> None:
        view, previews = _specs()
        with _deck(tmp_path, view, previews, tab=None, answers={}) as host:
            host.tool_result({"structuredContent": {"deck_id": view["deck_id"], "tab": "slides"}})
            assert host.wait(f"window.viewCount({json.dumps(dom.root_in('failed'))}) > 0")
            assert dom.choose(host, "lang", "ja") == "ja"
            host.settle(0.3)
            reason = dom.words("mcpViews.deckViewer.couldNotLoadDeck", "ja").replace("{reason}", "no data in this host")
            assert dom.shows(host, reason, FAILED), host.text(FAILED)
            assert dom.named_count(host, dom.words("deckSurface.states.reload", "ja"), within=FAILED) == 1

    def test_a_view_handed_no_deck_says_so_and_has_nothing_to_ask_again(self, tmp_path: Path) -> None:
        view, previews = _specs()
        with _deck(tmp_path, view, previews, tab=None) as host:
            host.tool_result({"structuredContent": {}})
            assert host.wait(f"window.viewCount({json.dumps(dom.root_in('failed'))}) > 0"), host.log()
            assert dom.shows(host, dom.words("mcpViews.deckViewer.noDeckPassed"), FAILED), host.text(FAILED)
            assert dom.named_count(host, dom.words("deckSurface.states.reload"), within=FAILED) == 0

    def test_a_reload_that_fails_keeps_the_deck_and_says_so_under_it(self, tmp_path: Path) -> None:
        view, previews = _specs()
        said = (dom.words("mcpViews.deckViewer.followingTrouble"), "no data in this host")
        with _deck(tmp_path, view, previews) as host:
            host.answers({"deck": None})
            assert host.click(dom.CHROME["reload"])
            assert host.wait(_notice_says(said)), host.log()
            host.settle(0.3)
            assert _state(host) == "ready", "the deck on screen went away"
            assert host.count(dom.DRAWN) == 1

    def test_a_deck_with_no_slides_says_so_where_the_slide_would_be(self, tmp_path: Path) -> None:
        """It offered to "Select a slide" of a deck with none, over "0 slides" and how to mark
        a part of one."""
        view, previews = _specs()
        bare = copy.deepcopy(view)
        bare.update(slides=[], outline=[], outline_text="")
        with _deck(tmp_path, bare, {}) as host:
            assert dom.shows(host, dom.words("deckSurface.states.noSlides"), dom.panel("slides"))
            assert host.count(dom.THUMB) == 0, "thumbnails are drawn for a deck with no slides"
            assert not _drawn(host, dom.COMMENT_TOOL), "Comment is offered with no slide to mark"
            tall = host.frame_height()
            for tab in ("outline", "brief"):
                _press(host, tab)
                assert host.frame_height() == tall


class TestASlideOnItsWay:
    def test_the_first_slide_has_a_ring_where_it_will_be(self, tmp_path: Path) -> None:
        view, previews = _specs()
        with _deck(tmp_path, view, previews, tab=None) as host:
            host.slow(SLOW)
            host.tool_result({"structuredContent": {"deck_id": view["deck_id"], "tab": "slides"}})
            assert host.wait(f"window.viewCount({json.dumps(dom.root_in('ready'))}) > 0", LANDED + 2)
            host.settle(0.2)
            assert host.count(dom.DRAWN) == 0, "this host answered before it was asked"
            assert host.count(dom.BUSY) == 1
            assert host.text(dom.BUSY) == dom.words("deckSurface.slides.loading")
            assert host.wait(f"window.viewCount({json.dumps(dom.DRAWN)}) > 0", LANDED + 2)
            assert host.count(dom.BUSY) == 0

    def test_the_slide_on_the_stage_stays_until_the_next_one_lands(self, tmp_path: Path) -> None:
        """The stage was emptied first, so stepping to a slide not seen yet was a slide, a grey
        box with a line of small print, and a slide."""
        view, previews = _specs()
        # The strip reads every thumbnail in view from the start: the next slide's picture is
        # kept on its way, longer than the deck takes to open.
        held = 3000
        with _deck(tmp_path, view, previews, tab=None) as host:
            host.slow(held, f"slide_preview:{SLUGS[1]}")
            _open(host, view, "slides")
            first = host.attr(dom.DRAWN, "aria-label")
            host.press("ArrowRight")
            host.settle(0.3)
            assert dom.stage_slug(host) == SLUGS[1]
            assert host.count(dom.BUSY) == 1
            assert host.count(PICTURE) > 0, "the slide that was there is gone"
            assert _opacity(host, PICTURE) < 0.6, "it is drawn as if it were the new one"
            assert host.wait(f"window.viewCount({json.dumps(dom.DRAWN)}) === 1 && "
                             f"window.viewAttr({json.dumps(dom.DRAWN)}, 'aria-label') !== {json.dumps(first)}",
                             held / 1000 + 2)
            assert host.count(dom.BUSY) == 0
            assert _opacity(host, dom.DRAWN) == 1

    def test_a_slide_seen_before_is_drawn_at_once(self, tmp_path: Path) -> None:
        view, previews = _specs()
        with _deck(tmp_path, view, previews) as host:
            first = host.attr(dom.DRAWN, "aria-label")
            host.press("ArrowRight")
            assert host.wait(f"window.viewCount({json.dumps(dom.DRAWN)}) === 1 && "
                             f"window.viewAttr({json.dumps(dom.DRAWN)}, 'aria-label') !== {json.dumps(first)}")
            host.slow(SLOW)
            host.press("ArrowLeft")
            host.settle(0.2)
            assert host.attr(dom.DRAWN, "aria-label") == first
            assert host.count(dom.BUSY) == 0


class TestTheRowsOfTheSlidesTab:
    @pytest.mark.parametrize("language", ["en", "ja"])
    def test_what_dragging_does_and_the_keys_are_one_row(self, tmp_path: Path, language) -> None:
        """They were three: the icon on a line of its own, the sentence, then the keys. What a
        drag does is said over the slide while the comment tool is on, and the keys under it,
        one row each."""
        view, previews = _specs()
        with _deck(tmp_path, view, previews) as host:
            assert dom.choose(host, "lang", language) == language
            host.settle(0.4)
            keys = _line(host, dom.words("deckSurface.slides.keySlide", language), dom.panel("slides"), exact=True)
            assert keys, "the keys are not said under the slide"
            assert keys[3] - keys[1] <= 24, f"the keys are {keys[3] - keys[1]} px tall"
            assert host.click(dom.COMMENT_TOOL)
            host.settle(0.3)
            # Said over the slide (``ReviewToolHint``, beside the stage in the Slides tab).
            drag = _line(host, dom.words("deckSurface.comments.hintDrag", language), dom.panel("slides"))
            assert drag, "what a drag does is not said"
            assert drag[3] - drag[1] <= 24, f"what a drag does is {drag[3] - drag[1]} px tall"
            for key in ("deckSurface.comments.hintClick", "deckSurface.comments.hintExit"):
                part = _line(host, dom.words(key, language), dom.panel("slides"))
                assert part and abs(part[1] - drag[1]) <= 4, f"{key} is not on the row: {part} vs {drag}"

    def test_a_long_slug_does_not_push_a_narrow_view_sideways(self, tmp_path: Path) -> None:
        slugs = ["a-rather-long-slug-for-the-first-slide-of-the-deck", "second"]
        view, previews = _payloads(SIXTEEN_NINE_BOX, slugs, declare_size=True)
        with _deck(tmp_path, view, previews, width=320) as host:
            assert dom.stage_slug(host) == slugs[0]
            assert host.overflow("html") == 0, f'the view is {host.overflow("html")} px wider than its panel'
            past = host.eval(
                "(function(){var d=" + DOC + f";var n=d.querySelectorAll({json.dumps(dom.panel('slides') + ' button')}),w=0;"
                "n.forEach(function(b){var r=b.getBoundingClientRect();if(r.width)w=Math.max(w,r.right)});return w})()")
            assert past <= 320, f"a button of the Slides tab ends at {past} px"

    def test_the_decks_own_name_is_whole_while_any_of_its_folders_show(self, tmp_path: Path) -> None:
        """Both parts shrank, in proportion, and half a px off the name ended it in an
        ellipsis: "…interacti…" with 91 px of folders beside it. The header shows the deck's
        title (no name written: the last part of where it is) whole, and where it is from
        721 px of the surface, cut first (design §6.11)."""
        view, previews = _specs()
        named = copy.deepcopy(view)
        named["deck_id"] = "/home/someone/Documents/SDPM-Presentations/20261211-0126-far-1-interactive"
        named["open"] = {"file": True, "folder": True}
        name = named["deck_id"].rsplit("/", 1)[1]
        with _deck(tmp_path, named, previews, width=770) as host:
            got = json.loads(host.eval(
                "(function(){var d=" + DOC + f";var root=d.querySelector({json.dumps(dom.ROOT)}),"
                f"tab=d.querySelector({json.dumps(dom.TAB)}),b=null,a=null;"
                "root.querySelectorAll('*').forEach(function(n){if(n.contains(tab))return;var t=n.textContent.trim();"
                f"if(t==={json.dumps(name)})b=n;if(t==={json.dumps(named['deck_id'])})a=n}});"
                "var c=b.cloneNode(true);c.style.cssText='position:absolute;visibility:hidden;flex:none;overflow:visible';"
                "b.parentNode.appendChild(c);var natural=c.getBoundingClientRect().width;c.remove();"
                "return JSON.stringify({name:b.getBoundingClientRect().width,natural:natural,"
                "folders:a.getBoundingClientRect().width,foldersNatural:a.scrollWidth})})()"))
            assert got["folders"] < got["foldersNatural"], "this panel has room for the whole path"
            assert got["folders"] > 0, "this panel has no room for any folder"
            assert got["name"] >= got["natural"] - 0.05, \
                f'the name is {got["name"]} px of its {got["natural"]} with {got["folders"]} px of folders showing'

    def test_a_dark_slide_has_no_light_line_down_its_edge(self, tmp_path: Path) -> None:
        """A frame that names no colour scheme is a light one, and in a dark view the browser
        gives it a white backdrop. A slide is a fraction of a px short of its box, so its last
        column was part white: a hairline down the right of every dark slide."""
        view, previews = _specs()
        dark = copy.deepcopy(previews)
        # A background that stops half a px short of the slide's edge at this width, as the
        # one LibreOffice writes does.
        for preview in dark.values():
            preview.update(bgFill="rgb(0,0,0)", components=[], detail=[],
                           bgSvg='<rect x="0" y="0" width="33844" height="19050" fill="#000"/>')
        with _deck(tmp_path, view, dark, theme="dark") as host:
            left, top, right, bottom = (round(v) for v in host.box(dom.DRAWN))
            image = host.screenshot()
            scale = image.width / host.eval("window.innerWidth")
            middle = round((top + bottom) / 2 * scale)
            edge = [sum(image.getpixel((round((right - back) * scale), middle))) / 3 for back in (1, 2, 3)]
            assert max(edge) < 40, f"the slide's last columns are {edge} bright on a black slide"


class TestInFullScreen:
    def test_the_slides_tab_ends_inside_the_screen(self, tmp_path: Path) -> None:
        """The slide was the screen's height less 150 px, which stood for the rows around it
        and was 99 px short of them: on a screen wider than a slide the strip and the end of
        the hint were under the bottom of it."""
        view, previews = _specs()
        with _deck(tmp_path, view, previews, width=1500) as host:
            host.context(displayMode="fullscreen")
            host.settle(0.6)
            assert host.frame_height() == FULLSCREEN_HEIGHT
            # The strip is the thumbnails' nearest scrolling ancestor.
            strip = _scroll_box(host, dom.THUMB)["box"]
            assert strip[3] <= FULLSCREEN_HEIGHT - PADDING + 1, \
                f"the strip ends at {strip[3]} on a screen of {FULLSCREEN_HEIGHT}"
            assert host.content_height() <= FULLSCREEN_HEIGHT, "the page scrolls under the slide"
            width, height = host.rect(dom.DRAWN)
            assert height > FULLSCREEN_HEIGHT * 0.6, f"the slide is {height} px of a {FULLSCREEN_HEIGHT} px screen"
            assert abs(width / height - 16 / 9) < 0.01, "the slide lost its shape"
            # A screen this wide shows the thumbnails as a rail beside the slide, inside the screen.
            assert host.attr(dom.ROOT, "data-layout") == "wide"
            assert host.count(dom.THUMB) > 0 and host.rect(dom.THUMB)[1] > 0, "the rail shows no thumbnail"
            # Narrower than a page, the thumbnails are a row under the slide, inside the screen too.
            host.set_width(1000)
            host.settle(0.6)
            assert host.attr(dom.ROOT, "data-layout") == "compact"
            assert _scroll_box(host, dom.THUMB)["box"][3] <= FULLSCREEN_HEIGHT - PADDING + 1
            assert host.content_height() <= FULLSCREEN_HEIGHT

    @pytest.mark.parametrize("tab", ["brief", "outline"])
    def test_a_document_takes_what_is_left_of_the_screen(self, tmp_path: Path, tab) -> None:
        view, previews = _specs()
        with _deck(tmp_path, view, previews, width=1500, tab=tab) as host:
            host.context(displayMode="fullscreen")
            host.settle(0.6)
            _, top, _, bottom = _scroll_box(host, SCROLLED[tab])["box"]
            assert bottom <= FULLSCREEN_HEIGHT - PADDING + 1
            assert bottom - top > FULLSCREEN_HEIGHT * 0.7, "the document does not take the room it has"
            assert host.content_height() <= FULLSCREEN_HEIGHT

    def test_the_view_is_its_inline_height_again_afterwards(self, tmp_path: Path) -> None:
        view, previews = _specs()
        with _deck(tmp_path, view, previews) as host:
            tall = host.frame_height()
            host.context(displayMode="fullscreen")
            host.settle(0.5)
            host.context(displayMode="inline")
            host.settle(0.6)
            assert host.frame_height() == tall, host.log()
            assert host.view_width() == 770


@pytest.mark.parametrize("name", VIEWS)
class TestTheLineAViewAnswersOn:
    def test_it_takes_no_room_while_it_has_nothing_to_say(self, tmp_path: Path, name) -> None:
        """It kept a line's height for itself, always, and a view ended in 39 px of nothing
        where its other three sides have 12."""
        with mounted(served(name), tmp_path) as host:
            host.set_width(770)
            host.settle(0.5)
            assert host.rect(STATUS[name])[1] == 0 and host.style(STATUS[name], "marginTop") == "0px"
            under = host.frame_height() - host.box(LAST[name])[3]
            assert abs(under - PADDING) <= 1, f"{under} px under the last thing in the view, {PADDING} beside it"

    def test_it_is_in_the_page_before_it_has_anything_to_say(self, tmp_path: Path, name) -> None:
        """A live region is announced when its text changes, by a screen reader that has
        already met it. Taken out with display:none while empty, it came back in the same
        moment as its first message, and that message could go unsaid."""
        with mounted(served(name), tmp_path) as host:
            host.settle(0.5)
            assert host.attr(STATUS[name], "role") == "status"
            assert host.text(STATUS[name]) == ""
            assert host.style(STATUS[name], "display") != "none"
            assert host.style(STATUS[name], "visibility") == "visible"

    def test_what_stands_in_for_the_content_is_announced_too(self, tmp_path: Path, name) -> None:
        """Before there is a deck, "Loading…" and "Could not load…" are said where the
        content will be and not on the status line. That place is a live region as well, or
        a load that failed is drawn and never spoken."""
        with mounted(served(name), tmp_path) as host:
            host.settle(0.5)
            assert host.attr(BLANK[name], "role") == "status"
            assert host.style(BLANK[name], "display") != "none"


class TestWhatWentWrongIsDrawnAsThat:
    def test_in_the_deck_viewer(self, tmp_path: Path) -> None:
        """An operation that failed (opening the file) is said in the surface's notices as an
        error, not on a line of the view's state; one that went as asked is a notice too, and
        not an error."""
        view, previews = _specs()
        opens = copy.deepcopy(view)
        opens["open"] = {"file": True, "folder": True}
        with _deck(tmp_path, opens, previews, tab="outline") as host:
            assert dom.click_named(host, dom.words("deckSurface.operations.openPptx")), "this deck offers no file to open"
            error = f'{dom.NOTICE}[data-surface-notice="error"]'
            assert host.wait(f"window.viewCount({json.dumps(error)}) > 0"), host.log()
            assert dom.shows(host, dom.words("deckSurface.operations.errorOpenPptx"), error), host.text(error)
            # Something that went as asked is said as that.
            proceed = dom.words("deckSurface.outline.proceed")
            assert host.wait(
                "Array.prototype.some.call(" + DOC + ".querySelectorAll('button'),function(b){"
                f"return b.textContent.trim()==={json.dumps(proceed)}&&b.getAttribute('aria-disabled')!=='true'}})"), \
                "the outline cannot go on"
            assert dom.click_named(host, proceed)
            done = f'{dom.NOTICE}[data-surface-notice="success"]'
            assert host.wait(f"window.viewCount({json.dumps(done)}) > 0"), host.log()
            assert dom.shows(host, dom.words("deckSurface.outline.proceedHanded"), done), host.text(done)

    def test_in_the_gallery(self, tmp_path: Path) -> None:
        with _gallery(tmp_path, 3, answers={}) as host:
            assert host.wait('window.viewText("#status") !== ""')
            assert host.text("#status") == "Previews could not be loaded for 3 styles."
            assert host.style("#status", "color") == host.token("--bad")
            assert host.click('#grid .card button[data-action="use"]')
            assert host.wait('window.viewText("#status").indexOf("Passed to the chat") === 0'), host.text("#status")
            assert host.style("#status", "color") == host.token("--muted")


@pytest.mark.parametrize("name", VIEWS)
class TestTheViewsOwnScrollbar:
    """A view reports its height and the host makes the frame that tall, so there is nothing
    to scroll; where a scrollbar takes room, one that stayed made the view 15 px narrower."""

    def test_there_is_none_while_the_frame_fits_the_view(self, tmp_path: Path, name) -> None:
        with mounted(served(name), tmp_path) as host:
            host.set_width(770)
            host.settle(0.6)
            _fits(host)
            assert host.view_width() == 770
            # The view grows, the frame follows, and no scrollbar is left behind.
            host.eval("(function(){var d=" + DOC + ";var tall=d.createElement('div');"
                      "tall.style.height='400px';d.body.appendChild(tall);})();0")
            host.settle(0.8)
            _fits(host)
            assert host.view_width() == 770

    def test_the_page_scrolls_in_a_frame_the_host_does_not_make_tall_enough(self, tmp_path: Path, name) -> None:
        """A host whose frame is fixed, or has a ceiling: what does not fit has to be reachable."""
        with mounted(served(name), tmp_path) as host:
            host.set_width(770)
            host.settle(0.6)
            tall = host.frame_height()
            assert tall > 300, "this view is too short to be cut off at 300 px"
            host.eval(FRAME + ".style.height='300px';0")
            host.settle(1.0)
            scroll = host.eval("getComputedStyle(" + DOC + ".documentElement).overflowY")
            assert scroll != "hidden", "300 px of a taller view, and no way to the rest of it"
            assert host.eval(DOC + ".documentElement.scrollHeight") > 300
            # The host makes the frame fit again, and the scrollbar goes with the need for it.
            host.eval(FRAME + ".style.height='';0")
            host.settle(1.0)
            assert host.view_width() == 770
            assert host.frame_height() == tall
            assert host.eval("getComputedStyle(" + DOC + ".documentElement).overflowY") == "hidden", \
                "the page went on scrolling in a frame that fits it, which is how a scrollbar gets left behind"

    def test_a_view_that_outgrows_a_frame_the_host_leaves_alone_can_be_scrolled(self, tmp_path: Path, name) -> None:
        """Nothing resizes the frame here, so nothing but the view's own report says to look
        again: a host that ignores the size it is sent."""
        with mounted(served(name), tmp_path) as host:
            host.set_width(770)
            host.settle(0.6)
            host.eval(FRAME + ".style.height='" + str(host.frame_height() + 40) + "px';0")
            host.settle(0.8)
            assert host.eval("getComputedStyle(" + DOC + ".documentElement).overflowY") == "hidden"
            host.eval("(function(){var d=" + DOC + ";var tall=d.createElement('div');"
                      "tall.style.height='400px';d.body.appendChild(tall);})();0")
            host.settle(1.0)
            assert host.eval("getComputedStyle(" + DOC + ".documentElement).overflowY") != "hidden", \
                "400 px more than the frame holds, and no way to it"

    def test_in_full_screen_the_page_scrolls_and_inline_again_it_does_not(self, tmp_path: Path, name) -> None:
        """The host owns the height there, and what a reader adds to a view can outgrow it."""
        with mounted(served(name), tmp_path) as host:
            host.set_width(770)
            host.settle(0.6)
            scroll = "getComputedStyle(" + DOC + ".documentElement).overflowY"
            assert host.eval(scroll) == "hidden"
            assert host.click(FULLSCREEN[name]), host.log()
            assert host.wait('window.hostLog.join("|").indexOf("display mode fullscreen") >= 0'), host.log()
            host.settle(0.5)
            assert host.eval(scroll) != "hidden"
            host.context(displayMode="inline")
            host.settle(0.6)
            assert host.eval(scroll) == "hidden"

    @pytest.mark.parametrize("by", ["the view's own button", "the host"])
    def test_the_mode_is_followed_where_the_frame_does_not_change_size(self, tmp_path: Path, name, by) -> None:
        """A resize is one sign that the mode changed, and not one to wait for: a host need
        not resize the frame for full screen, and may resize it before or after it says so."""
        with mounted(served(name), tmp_path) as host:
            host.set_width(770)
            host.settle(0.6)
            # A frame already as tall as this host's full screen, and as the view (the deck viewer
            # keeps its Slides tab's height before the deck, 724 px at 770): the change of mode
            # moves nothing.
            fixed = max(FULLSCREEN_HEIGHT, host.frame_height())
            host.eval(FRAME + ".style.height='" + str(fixed) + "px';0")
            host.settle(0.8)
            scroll = "getComputedStyle(" + DOC + ".documentElement).overflowY"
            assert host.eval(scroll) == "hidden"
            if by == "the host":
                host.context(displayMode="fullscreen")
            else:
                assert host.click(FULLSCREEN[name]), host.log()
                assert host.wait('window.hostLog.join("|").indexOf("display mode fullscreen") >= 0'), host.log()
            host.settle(0.5)
            assert host.eval(scroll) != "hidden", "full screen, and the page still does not scroll"


@pytest.mark.parametrize("name", VIEWS)
class TestAHostWithACeilingOnTheFrame:
    """A host panel makes the frame as tall as the view says, up to a ceiling of its own."""

    @pytest.mark.parametrize("under", [3, 6, 40])
    def test_a_view_taller_than_the_ceiling_scrolls_and_says_no_more(self, tmp_path: Path, name, under) -> None:
        """With the ceiling within 8 px under the view's height, the view reported two sizes
        in turn for as long as it was open, about six a second, and the frame moved with
        them: cut off, its page scrolled; beside its own scrollbar the content was 8 px
        shorter and fitted, and it reported that; the host shrank the frame to it, which put
        the page back to not scrolling and the content back to its height."""
        with mounted(served(name), tmp_path) as host:
            host.set_width(770)
            host.settle(0.8)
            tall = host.frame_height()
            host.ceiling(tall - under)
            host.settle(1.2)
            said = len(host.sizes())
            host.settle(2.0)
            assert host.sizes()[said:] == [], f"still reporting under a ceiling of {tall - under}: {host.sizes()[said:]}"
            assert host.frame_height() == tall - under
            assert host.eval("getComputedStyle(" + DOC + ".documentElement).overflowY") != "hidden", \
                f"{under} px of the view are under the ceiling, and there is no way to them"

    def test_the_size_it_asks_for_is_the_one_it_has_without_its_own_scrollbar(self, tmp_path: Path, name) -> None:
        with mounted(served(name), tmp_path) as host:
            host.set_width(770)
            host.settle(0.8)
            tall = host.frame_height()
            host.ceiling(tall - 40)
            host.settle(1.2)
            assert host.view_width() < 770, "this browser's scrollbar takes no room: nothing to tell apart here"
            # Something else changes, and the view says its size again.
            host.eval("(function(){var d=" + DOC + ";var more=d.createElement('div');"
                      "more.style.height='100px';d.body.appendChild(more);})();0")
            host.settle(0.8)
            assert host.sizes()[-1] == tall + 100, \
                f"asked for {host.sizes()[-1]} px, and is {tall + 100} px where its page does not scroll"

    @pytest.mark.parametrize("where", ["its end", "part of the way down"])
    def test_measuring_leaves_the_page_where_the_reader_scrolled_it(self, tmp_path: Path, name, where) -> None:
        """Two boxes that stand side by side in the full width and one under the other beside
        a scrollbar: the content is 100 px shorter while it is measured, and a page scrolled
        to its end came out of the measurement 100 px higher up."""
        with mounted(served(name), tmp_path) as host:
            host.set_width(770)
            host.settle(0.8)
            box = '<span style="display:inline-block;width:383px;height:100px"></span>'
            host.eval("(function(){var d=" + DOC + ";var two=d.createElement('div');"
                      "two.style.cssText='font-size:0;line-height:0';two.innerHTML=" + json.dumps(box * 2) + ";"
                      "d.body.appendChild(two);})();0")
            host.settle(0.8)
            tall = host.frame_height()
            host.ceiling(tall - 200)
            host.settle(1.2)
            page = DOC + ".documentElement"
            assert host.eval(DOC + ".body.scrollHeight") > tall + 50, \
                "the two boxes still stand side by side: nothing is shorter without the scrollbar"
            host.eval(page + ".scrollTop=" + ("1e6" if where == "its end" else "60") + ";0")
            host.settle(0.3)
            scrolled = host.eval(page + ".scrollTop")
            assert scrolled > 0
            host.eval(FRAME + ".contentWindow.sdpmBridge.reportSize();0")
            host.settle(0.4)
            assert host.eval(page + ".scrollTop") == scrolled, \
                f"the page was at {scrolled} px and is at {host.eval(page + '.scrollTop')} px after the view measured itself"
            assert host.sizes()[-1] == tall


def test_a_notice_is_drawn_where_the_reader_can_see_it_in_a_view_taller_than_the_window(tmp_path: Path) -> None:
    """An inline deck viewer is as tall as what it holds, and can be taller than the window
    showing it: a notice at the root's bottom edge would be drawn under the window, where the
    reader does not see it. The notice follows the part of the view that is on screen
    (``visibleBand.ts``), here with the view's top and bottom both scrolled out of sight."""
    view, previews = _specs()
    said = (dom.words("mcpViews.deckViewer.followingTrouble"), "no data in this host")
    with _deck(tmp_path, view, previews, window=(1000, 400)) as host:
        window = host.eval("window.innerHeight")
        assert host.frame_height() > window + 200, \
            f"a view of {host.frame_height()} px fits a window of {window} px: nothing to follow here"
        host.eval("window.scrollTo(0, 100);0")
        host.settle(0.4)
        host.answers({"deck": None})
        assert host.click(dom.CHROME["reload"])
        assert host.wait(_notice_says(said)), host.log()

        def boxes() -> dict:
            # The notice and the root in the host window's coordinates: the frame's place on
            # the host page plus their place in the frame.
            return json.loads(host.eval(
                f"(function(){{var f={FRAME},d=f.contentDocument,o=f.getBoundingClientRect();"
                f"var n=d.querySelector({json.dumps(dom.NOTICE)}).getBoundingClientRect(),"
                f"r=d.querySelector({json.dumps(dom.ROOT)}).getBoundingClientRect();"
                "return JSON.stringify({top:o.top+n.top,bottom:o.top+n.bottom,root:o.top+r.bottom,"
                "window:window.innerHeight})})()"))

        def seen() -> bool:
            box = boxes()
            return box["top"] >= 0 and box["bottom"] <= box["window"]

        assert _soon(seen), f"the notice is drawn out of sight: {boxes()}"
        box = boxes()
        assert box["root"] > box["window"], f"the view's bottom edge is in sight: {box}"
        assert box["root"] - box["bottom"] > 13, f"the notice is at the root's bottom edge: {box}"


def test_a_list_put_back_under_its_cap_gives_the_frame_back_under_a_ceiling(tmp_path: Path) -> None:
    """Holding the reported size at the tallest seen while the page scrolls would stop the
    loop above as well, and would leave this frame at the ceiling with 520 px of gallery in
    it: the reader showed the whole list, which is taller than the host allows, and then
    put it back."""
    with _gallery(tmp_path, 12) as host:
        assert host.wait('window.viewCount("#grid .thumb iframe") === 12')
        host.settle(0.6)
        tall = host.frame_height()
        host.ceiling(tall + 200)
        assert host.click("#list-open")
        host.settle(1.2)
        assert host.frame_height() == tall + 200, "the whole list is not taller than this ceiling"
        assert host.eval("getComputedStyle(" + DOC + ".documentElement).overflowY") != "hidden"
        assert host.click("#list-open")
        host.settle(1.2)
        assert host.frame_height() == tall, f"{host.frame_height()} px of frame for a {tall} px view: {host.log()[-6:]}"
        assert host.view_width() == 770, "a scrollbar stayed beside a view that fits again"


def test_the_first_size_a_view_reports_is_the_one_it_keeps(tmp_path: Path) -> None:
    """A view measures itself as its script runs, before its document has finished loading.
    With a scrollbar there for that one measurement the gallery said 641 px and then 649."""
    with mounted(apps.view_html(apps.GALLERY), tmp_path) as host:
        host.settle(0.8)
        assert len(set(host.sizes())) == 1, host.sizes()


class TestTheGallery:
    def test_it_stands_a_slide_high_before_the_styles_are_in_it(self, tmp_path: Path) -> None:
        """It opened as a header and nothing, 94 px, and grew twice: for the cards, then for
        the row under them. While the styles are on their way the list is a slide's height,
        about what the first two rows of cards take, and it is one height again once they
        are in."""
        listing, previews = _styles(12)
        with _gallery(tmp_path, None, answers={"style_previews": previews}) as host:
            assert host.text("#blank") == "Loading the styles…"
            assert host.count("#blank .spin") == 1
            slide = host.rect("header")[0] * 9 / 16
            assert abs(host.rect("#blank")[1] - slide) <= 1, f"{host.rect('#blank')[1]} px, a slide is {slide}"
            _fits(host)
            host.tool_result({"structuredContent": listing})
            assert host.wait('window.viewCount("#grid .thumb iframe") === 12'), host.log()
            host.settle(0.6)
            assert host.style("#blank", "display") == "none"
            _fits(host)
            reported = len(host.sizes())
            host.settle(0.8)
            assert host.sizes()[reported:] == [], host.log()

    @pytest.mark.parametrize("count", [1, 2])
    def test_a_few_styles_are_shown_whole_and_offer_nothing(self, tmp_path: Path, count) -> None:
        with _gallery(tmp_path, count) as host:
            assert host.wait(f'window.viewCount("#grid .thumb iframe") === {count}')
            host.settle(0.5)
            _fits(host)
            assert host.style("#foot", "display") == "none", f"{count} cards, and an offer to show all"
            assert not host.scrolls("#list")

    def test_a_long_list_offers_to_show_all_of_it(self, tmp_path: Path) -> None:
        with _gallery(tmp_path, 12) as host:
            assert host.wait('window.viewCount("#grid .thumb iframe") === 12')
            host.settle(0.5)
            assert host.style("#foot", "display") != "none"
            assert host.text("#list-open") == "Show all (12)"

    @pytest.mark.parametrize("width", [300, 480, 770])
    def test_back_from_a_styles_slides_gives_the_view_its_height_again(self, tmp_path: Path, width) -> None:
        """One style's slides are as tall as they are, and Back is the cards again at the
        height they had."""
        with _gallery(tmp_path, 12, width=width) as host:
            assert host.wait('window.viewCount("#grid .thumb iframe") === 12')
            host.settle(0.6)
            tall = host.frame_height()
            assert host.click('#grid button[data-action="all"]')
            assert host.wait('window.viewCount("#detail .thumb iframe") === 2'), host.log()
            host.settle(0.6)
            _fits(host)
            assert not host.scrolls("#list")
            assert host.click("#back")
            host.settle(0.6)
            assert host.frame_height() == tall

    def test_no_styles_is_said_and_not_left_as_a_header_over_nothing(self, tmp_path: Path) -> None:
        with _gallery(tmp_path, None) as host:
            empty = host.frame_height()
            host.tool_result({"structuredContent": {"styles": []}})
            host.settle(0.5)
            assert host.text("#blank") == "There are no styles to show."
            assert host.count("#blank .spin") == 0 or host.style("#blank .spin", "display") == "none"
            assert host.text("#count") == "0 styles"
            assert host.frame_height() == empty

    def test_a_listing_that_failed_says_why(self, tmp_path: Path) -> None:
        with _gallery(tmp_path, None) as host:
            host.tool_result({"isError": True, "content": [{"type": "text", "text": "no styles directory"}]})
            host.settle(0.5)
            assert host.text("#blank .why") == "The styles could not be listed: no styles directory"
            assert host.style("#blank .why", "color") == host.token("--bad")
            assert host.style("#blank .spin", "display") == "none"

    def test_a_picture_on_its_way_is_drawn_as_that_and_stops_when_it_is_not_coming(self, tmp_path: Path) -> None:
        listing, previews = _styles(3)
        with _gallery(tmp_path, None, answers={"style_previews": previews}) as host:
            host.slow(SLOW)
            host.tool_result({"structuredContent": listing})
            host.settle(0.4)
            assert host.count("#grid .thumb.wait") == 3, "nothing says the pictures are on their way"
            assert host.style("#grid .thumb.wait", "animationName") == "sheen"
            assert host.wait('window.viewCount("#grid .thumb iframe") === 3', LANDED + 2)
            assert host.count("#grid .thumb.wait") == 0
        with _gallery(tmp_path, 3, answers={}) as host:
            assert host.wait('window.viewText("#status") !== ""')
            assert host.count("#grid .thumb.wait") == 0, "a picture that is not coming is still on its way"

    def test_a_cards_picture_opens_the_styles_slides(self, tmp_path: Path) -> None:
        with _gallery(tmp_path, 3) as host:
            assert host.wait('window.viewCount("#grid .thumb iframe") === 3')
            assert host.style("#grid .card .thumb", "cursor") == "pointer"
            assert host.click("#grid .card .thumb")
            assert host.wait('window.viewCount("#detail .thumb iframe") === 2'), host.log()
            assert host.text("#detail-name") == "style-00"
            assert host.style("#detail .thumb", "cursor") != "pointer", "a slide of the style is not a button"

    def test_each_cards_buttons_say_which_style_they_are_for(self, tmp_path: Path) -> None:
        """Thirty-seven buttons that all read "Use this style" are one button to a reader who
        hears them."""
        with _gallery(tmp_path, 3) as host:
            names = json.loads(host.eval(
                "JSON.stringify(Array.prototype.map.call(" + DOC + ".querySelectorAll('#grid .card button'),"
                "function(b){return b.getAttribute('aria-label')}))"))
            assert names[:4] == ["Use the style style-00", "All slides of style-00",
                                 "Use the style style-01", "All slides of style-01"]
            assert len(set(names)) == 6
            assert host.text("#grid .card button") == "Use this style"

    def test_the_marks_on_a_card_are_in_the_readers_language(self, tmp_path: Path) -> None:
        listing, previews = _styles(2)
        listing["styles"][0].update(kind="user")
        with _gallery(tmp_path, None, answers={"style_previews": previews}) as host:
            host.tool_result({"structuredContent": listing})
            assert host.wait('window.viewCount("#grid .thumb iframe") === 2')
            marks = "JSON.stringify(Array.prototype.map.call(" + DOC + ".querySelectorAll('.badge'),function(b){return b.textContent}))"
            assert json.loads(host.eval(marks)) == ["yours"]
            assert host.choose("#lang", "ja") == "ja"
            assert host.wait('window.viewCount("#grid .thumb iframe") === 2')
            host.settle(0.3)
            assert json.loads(host.eval(marks)) == ["自作"]
            assert host.attr("#grid .thumb iframe", "title") == "プレビュー"
            assert host.attr("#grid .card button", "aria-label") == "スタイル style-00 を使う"


def _contrast(host, selector: str, on: str | None = None) -> float:
    """WCAG contrast of an element's own colour on its own background, as drawn, or on the
    view's token ``on`` for an element with no background of its own. Each colour is read
    back off a canvas, which draws any notation (the views' fallbacks are oklch()) as sRGB."""
    back = "s.backgroundColor" if on is None else "window.tokenColour(" + json.dumps(on) + ")"
    return host.eval(
        "(function(){var n=" + DOC + ".querySelector(" + json.dumps(selector) + "),s=getComputedStyle(n);"
        "var x=document.createElement('canvas').getContext('2d');"
        "function rgb(c){x.clearRect(0,0,1,1);x.fillStyle=c;x.fillRect(0,0,1,1);"
        "return Array.from(x.getImageData(0,0,1,1).data).slice(0,3)}"
        "function lum(c){var v=c.slice(0,3).map(function(x){x/=255;return x<=0.03928?x/12.92:Math.pow((x+0.055)/1.055,2.4)});"
        "return 0.2126*v[0]+0.7152*v[1]+0.0722*v[2]}"
        "var a=lum(rgb(s.color)),b=lum(rgb(" + back + "));return (Math.max(a,b)+0.05)/(Math.min(a,b)+0.05)})()")


@pytest.mark.parametrize("theme", ["dark", "light"])
@pytest.mark.parametrize("palette", ["the host's", "the view's own"])
def test_a_filled_button_can_be_read(tmp_path: Path, theme, palette) -> None:
    """White words on the accent were 2.85:1 in the dark, where the accent is a colour that
    shows on the page; WCAG AA asks 4.5:1 of text this size. A card's button is outlined, the
    view's words on the ground a card has (the page's, or a surface in the wide layout); the
    filled one is over the slides of a style that is open."""
    listing, previews = _styles(1)
    variables = None if palette == "the host's" else {}
    with mounted(apps.view_html(apps.GALLERY), tmp_path, theme=theme, variables=variables,
                 answers={"style_previews": previews}) as host:
        host.tool_result({"structuredContent": listing})
        assert host.wait('window.viewCount("#grid .card button.outline") === 1')
        assert host.count("#grid .card button.primary") == 0
        for ground in ("--bg", "--surface"):
            ratio = _contrast(host, "#grid .card button.outline", on=ground)
            assert ratio >= 4.5, f"{ratio:.2f}:1 on {ground}"
        assert host.wait('window.viewCount("#grid .thumb iframe") === 1')
        assert host.click('#grid button[data-action="all"]')
        assert host.wait('window.viewCount("#detail .thumb iframe") === 2'), host.log()
        ratio = _contrast(host, "#use-detail")
        assert ratio >= 4.5, f"{ratio:.2f}:1"
