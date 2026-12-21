# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""The two views look like one server's, in a real browser: the header, the controls, the size.

Run by the browser job (``SDPM_TEST_BROWSER=1``). The style gallery had a stylesheet of its
own, written before the deck viewer's settled, and the two parted: bordered drop-downs in
one header and icons in the other, another button, and a gallery as tall as every card it
held (3,697 px for 37 styles, beside a deck viewer of 669 px). They start from one
stylesheet now (``views/base.css``), and what is checked here is what a reader sees of
that: the same row at the top of both, the same controls in it drawn the same way, and a
gallery whose height does not follow the number of styles.
"""

from __future__ import annotations

import contextlib
import json
import os
from pathlib import Path

import deck_surface_dom as dom
import pytest
from mcp_app_host import FULLSCREEN_HEIGHT, mounted
from deck_viewer_answers import VIEWS, served

from sdpm.engine.html.browser import find_browser
from sdpm.tools import apps

#: Every check here lays a view out, so the whole module belongs to the browser job.
pytestmark = pytest.mark.skipif(
    os.environ.get("SDPM_TEST_BROWSER") != "1",
    reason="real-browser check: set SDPM_TEST_BROWSER=1 with Chrome or Edge installed")

_ENV_BROWSER = os.environ.get("SDPM_BROWSER")
#: Both views, for a test that compares one with the other.
BOTH = [apps.DECK_VIEWER, apps.GALLERY]

#: A panel's widths: a chat panel, the width under which the tabs drop their words, a narrow one.
WIDTHS = [770, 480, 300]
#: The padding #app (the gallery) and #root (the deck viewer, view.css) put round their content.
PADDING = 12
#: What both headers hold, and what a stylesheet could draw differently about each: the
#: gallery's control and the deck viewer's (``ViewChrome``, design §10.3). The gallery's
#: ``#lang-label`` has no pair: ViewChrome has no attribute for it.
PAIRS = {
    "#settings": dom.CHROME["settings"],
    "#fold": dom.CHROME["fold"],
    "#fullscreen": dom.CHROME["fullscreen"],
    "#settings-panel": dom.CHROME["settings-panel"],
    "#lang": dom.CHROME["lang"],
    "#theme": dom.CHROME["theme"],
    "#status": dom.CHROME["status"],
}
DRAWN = ["fontSize", "fontFamily", "fontWeight", "lineHeight", "color", "backgroundColor",
         "paddingTop", "paddingRight", "paddingBottom", "paddingLeft",
         "borderTopWidth", "borderTopStyle", "borderTopColor", "borderTopLeftRadius",
         "marginTop", "minHeight", "cursor"]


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


def _slide(text: str) -> str:
    return f"<!DOCTYPE html><html><body>{text}</body></html>"


@contextlib.contextmanager
def _gallery(tmp_path: Path, count: int, *, width: int = 770, slides: int = 3, mine: int = 0,
             window: tuple[int, int] = (1000, 900), styles: list[dict] | None = None):
    """The gallery holding ``count`` styles, each with its preview, in a panel ``width`` wide.
    The first ``mine`` are the reader's own (``kind: "user"``), as the listing orders them.
    ``styles`` gives the listing's rows instead (``count`` is then their number)."""
    if styles is None:
        styles = [{"name": f"style-{n:02d}", "kind": "user" if n < mine else "builtin"} for n in range(count)]
    names = [row["name"] for row in styles]
    listing = {"styles": [{"description": "What this style is for.", **row} for row in styles]}
    previews = {"previews": {name: {"whole": True, "slides": [_slide(f"{name} {i}") for i in range(slides)]}
                             for name in names},
                "missing": []}
    with mounted(apps.view_html(apps.GALLERY), tmp_path, answers={"style_previews": previews},
                 window=window) as host:
        host.set_width(width)
        host.tool_result({"structuredContent": listing})
        assert host.wait(f'window.viewCount("#grid .card") === {count}'), "the gallery drew no cards"
        assert host.wait(f'window.viewCount("#grid .thumb iframe") === {count}'), "previews did not arrive"
        host.settle(0.6)
        yield host


def _height(host, selector: str) -> float:
    return host.rect(selector)[1]


def _control(view: str, selector: str) -> str:
    """The gallery's control ``selector``, or its pair in the deck viewer."""
    return PAIRS[selector] if view == apps.DECK_VIEWER else selector


def _header(host, view: str) -> tuple[float, float, float, float]:
    """``(left, top, right, bottom)`` of the view's header row."""
    return dom.header_box(host) if view == apps.DECK_VIEWER else host.box("header")


def _fits(host) -> None:
    """The frame is as tall as what the view holds. To the px above: a slide's height is a
    fraction of a px at most widths (746 px across is 419.625 down), the view reports the
    whole px that holds it, and the page's own count of its height rounds to the nearest."""
    assert 0 <= host.frame_height() - host.content_height() <= 1, \
        f"a frame of {host.frame_height()} px for {host.content_height()} px: {host.log()}"


def _one_row(host) -> dict:
    """The deck viewer's header against its row: the header's height, the height of the band
    the tabs and the full-screen control are drawn in, and the header's own top and bottom
    padding."""
    return json.loads(host.eval(
        "(function () { var d = document.getElementById('frame').contentDocument, w = d.defaultView;"
        f" var t = d.querySelector('[role=\"tablist\"]'), f = d.querySelector({json.dumps(dom.CHROME['fullscreen'])});"
        " var n = t; while (n && !n.contains(f)) n = n.parentElement;"
        " var h = n.getBoundingClientRect(), a = t.getBoundingClientRect(), b = f.getBoundingClientRect(),"
        "  s = w.getComputedStyle(n);"
        " return JSON.stringify({header: h.height, row: Math.max(a.bottom, b.bottom) - Math.min(a.top, b.top),"
        "  edge: parseFloat(s.paddingTop) + parseFloat(s.paddingBottom)}); })()"))


class TestTheHeader:
    @pytest.mark.parametrize("width", WIDTHS)
    def test_the_header_is_one_row_in_both_views(self, tmp_path: Path, width) -> None:
        """Each view's header is one row. The gallery's is its own; the deck viewer's header
        is the tab row (decision 5 of pr8-prep §6 item 5), so it is as tall as that row and
        its own edge, not as tall as the gallery's."""
        for view in BOTH:
            with mounted(served(view), tmp_path) as host:
                host.set_width(width)
                host.settle(0.4)
                assert host.overflow("html") == 0, f"{view} runs off the side at {width} px"
                if view == apps.DECK_VIEWER:
                    row = _one_row(host)
                    assert abs(row["header"] - row["row"] - row["edge"]) <= 1, row

    def test_the_controls_both_views_have_are_drawn_alike(self, tmp_path: Path) -> None:
        """Read off the laid-out page, so a rule that never applies cannot pass: each
        control's size, and everything a stylesheet says about how it is drawn."""
        seen = {}
        for view in BOTH:
            with mounted(served(view), tmp_path) as host:
                host.set_width(770)
                host.settle(0.4)
                assert host.click(_control(view, "#settings")), f"{view} has no settings button"
                host.settle(0.3)
                seen[view] = {
                    selector: {"size": host.rect(_control(view, selector)),
                               **{prop: host.style(_control(view, selector), prop) for prop in DRAWN}}
                    for selector in PAIRS}
        for selector in PAIRS:
            assert seen[apps.GALLERY][selector]["size"], f"the gallery draws no {selector}"
            assert seen[apps.GALLERY][selector] == seen[apps.DECK_VIEWER][selector], \
                f"{selector} is drawn differently: {json.dumps(seen, indent=1)}"

    def test_the_controls_sit_at_the_same_distance_from_the_edge(self, tmp_path: Path) -> None:
        """The last control of the row ends where the row does, in both: a header that holds
        its buttons somewhere else is still another header. The deck viewer's header is the
        tab row (decision 5 of pr8-prep §6 item 5), with an edge of its own, so its last
        control ends at that edge and sits in that row, rather than at the gallery's gaps."""
        gaps = {}
        for view in BOTH:
            with mounted(served(view), tmp_path) as host:
                host.set_width(770)
                host.settle(0.4)
                header, last = _header(host, view), host.box(_control(view, "#fullscreen"))
                gaps[view] = (round(header[2] - last[2]), round(last[1] - header[1]))
                if view == apps.DECK_VIEWER:
                    edge = json.loads(host.eval(
                        "(function () { var d = document.getElementById('frame').contentDocument;"
                        f" var t = d.querySelector('[role=\"tablist\"]'), f = d.querySelector({json.dumps(dom.CHROME['fullscreen'])});"
                        " var n = t; while (n && !n.contains(f)) n = n.parentElement;"
                        " var s = d.defaultView.getComputedStyle(n);"
                        " return JSON.stringify([parseFloat(s.paddingRight), parseFloat(s.paddingTop)]); })()"))
                    row = _one_row(host)
                    assert abs((header[2] - last[2]) - edge[0]) <= 1, (gaps, edge)
                    # Inside the row: below the header's top edge, above its bottom one.
                    assert edge[1] - 1 <= last[1] - header[1] <= edge[1] + row["row"] - (last[3] - last[1]) + 1, \
                        (gaps, edge, row)
        # The gallery's header is its row: the last control ends at its right edge.
        assert gaps[apps.GALLERY][0] == 0, gaps

    def test_a_folded_view_is_its_header_in_both(self, tmp_path: Path) -> None:
        """Folded, each view is its header and the view's own edge round it, nothing more. The
        heights differ because the deck viewer's header is the tab row (decision 5 of pr8-prep
        §6 item 5); the rule is the same in both."""
        folded = {}
        for view in BOTH:
            with mounted(served(view), tmp_path) as host:
                host.set_width(770)
                assert host.click(_control(view, "#fold"))
                host.settle(0.4)
                header = _header(host, view)
                folded[view] = (host.frame_height(), round(header[3] - header[1]))
        for view, (frame, header) in folded.items():
            assert abs(frame - header - 2 * PADDING) <= 1, folded

    def test_the_gallery_keeps_its_settings_behind_one_button(self, tmp_path: Path) -> None:
        with mounted(apps.view_html(apps.GALLERY), tmp_path) as host:
            assert host.style("#settings-panel", "display") == "none"
            assert host.attr("#settings", "aria-label") == "Settings"
            assert host.click("#settings")
            host.settle(0.3)
            assert host.style("#settings-panel", "display") != "none"
            assert host.attr("#settings", "aria-expanded") == "true"
            assert host.text("#lang-label") == "Language"
            assert host.text("#theme-label") == "Colour theme"
            host.press("Escape")
            host.settle(0.3)
            assert host.style("#settings-panel", "display") == "none"


def _shown(host, selector: str) -> int:
    """How many of the elements ``selector`` names are drawn (not display:none)."""
    return host.eval(
        "(function(){var d=document.getElementById('frame').contentDocument,n=0;"
        f"d.querySelectorAll({json.dumps(selector)}).forEach(function(e){{"
        "if(e.getClientRects().length)n++});return n})()")


class TestHowTallTheGalleryIs:
    """In a conversation nothing scrolls inside the gallery (MCP Apps, Claude and OpenAI
    inline guidelines): it shows the first two rows of cards and "Show all (n)" under them,
    and the frame grows to the rest when the reader asks. The cards used to scroll in a box a
    slide high, inside a conversation that scrolls too."""

    def test_a_long_list_shows_its_first_two_rows_and_scrolls_nowhere(self, tmp_path: Path) -> None:
        with _gallery(tmp_path, 12) as host:
            columns = _columns(host, "#grid .card")
            assert columns == 3, f"{columns} columns at 770 px"
            assert _shown(host, "#grid .card") == 2 * columns
            assert not host.scrolls("#list"), "a list that scrolls inside the conversation"
            assert host.style("#foot", "display") != "none"
            assert host.text("#list-open") == "Show all (12)"
            _fits(host)
            assert host.overflow("html") == 0

    def test_the_frame_is_no_taller_for_more_styles(self, tmp_path: Path) -> None:
        with _gallery(tmp_path, 12) as host:
            twelve = host.frame_height()
        with _gallery(tmp_path, 30) as host:
            assert host.frame_height() == twelve

    def test_show_all_grows_the_frame_to_every_card_and_gives_it_back(self, tmp_path: Path) -> None:
        with _gallery(tmp_path, 12) as host:
            capped = host.frame_height()
            assert host.attr("#list-open", "aria-expanded") == "false"
            assert host.click("#list-open")
            host.settle(0.6)
            assert _shown(host, "#grid .card") == 12
            assert not host.scrolls("#list")
            assert host.frame_height() > capped + 300, host.log()
            _fits(host)
            assert host.attr("#list-open", "aria-expanded") == "true"
            assert host.text("#list-open") == "Show fewer"
            assert host.click("#list-open")
            host.settle(0.6)
            assert _shown(host, "#grid .card") == 6
            assert host.frame_height() == capped, f"{host.frame_height()} px after, {capped} px before: {host.log()}"

    @pytest.mark.parametrize("count", [2, 6])
    def test_a_list_that_fits_in_two_rows_offers_nothing_to_show(self, tmp_path: Path, count) -> None:
        with _gallery(tmp_path, count) as host:
            assert _shown(host, "#grid .card") == count
            assert not host.scrolls("#list")
            assert host.style("#foot", "display") == "none", f"{count} cards, and an offer to show all"
            _fits(host)

    @pytest.mark.parametrize(("width", "columns"), [(480, 2), (300, 1)])
    def test_a_narrow_panel_shows_two_rows_of_its_columns(self, tmp_path: Path, width, columns) -> None:
        with _gallery(tmp_path, 12, width=width) as host:
            assert _columns(host, "#grid .card") == columns
            assert _shown(host, "#grid .card") == 2 * columns
            assert not host.scrolls("#list")
            _fits(host)

    @pytest.mark.parametrize(("width", "shown"), [(770, 3), (300, 2)])
    def test_all_slides_of_a_style_are_a_grid_with_nothing_scrolling(self, tmp_path: Path, width, shown) -> None:
        """One style's slides take the cards' place as a grid of the same columns and two
        rows, under the bar that names the style; more than that is behind the same
        "Show all (n)"."""
        with _gallery(tmp_path, 12, width=width) as host:
            assert host.click('#grid button[data-action="all"]')
            assert host.wait('window.viewCount("#detail .thumb iframe") === 3'), host.log()
            host.settle(0.5)
            assert host.text("#detail-name") == "style-00"
            assert host.text("#detail-count") == "3 slides"
            wide, slide = host.rect("#detail .thumb")
            assert abs(wide / slide - 16 / 9) < 0.01, "the slide lost its shape"
            assert _shown(host, "#detail .thumb") == shown
            assert not host.scrolls("#list"), "the slides scroll inside the conversation"
            if shown < 3:
                assert host.text("#list-open") == "Show all (3)"
                assert host.click("#list-open")
                host.settle(0.5)
                assert _shown(host, "#detail .thumb") == 3
            else:
                assert host.style("#foot", "display") == "none"
            _fits(host)

    def test_back_shows_the_cards_as_the_reader_left_them(self, tmp_path: Path) -> None:
        with _gallery(tmp_path, 12) as host:
            assert host.click("#list-open")
            host.settle(0.4)
            assert host.click('#grid button[data-action="all"]')
            host.settle(0.4)
            assert host.attr("#app", "data-doc-open") == "false", "the slides open with all of the cards shown"
            assert host.click("#back")
            host.settle(0.4)
            assert _shown(host, "#grid .card") == 12
            assert host.text("#list-open") == "Show fewer"


class TestTheGalleryInFullScreen:
    def test_the_list_ends_inside_the_frame_and_scrolls_there(self, tmp_path: Path) -> None:
        with _gallery(tmp_path, 12) as host:
            assert host.click("#fullscreen"), host.log()
            assert host.wait('window.hostLog.join("|").indexOf("display mode fullscreen") >= 0'), host.log()
            host.settle(0.5)
            assert host.attr("#fullscreen", "aria-label") == "Exit full screen"
            top, bottom = host.box("#list")[1], host.box("#list")[3]
            assert bottom <= FULLSCREEN_HEIGHT, f"the list ends at {bottom} in a frame of {FULLSCREEN_HEIGHT}"
            assert bottom - top > FULLSCREEN_HEIGHT * 0.7, "the list does not take the room it has"
            assert host.scrolls("#list")
            assert host.overflow("html") == 0, "the page scrolls under a list that scrolls"
            assert host.style("#foot", "display") == "none", "nothing to lift where the host owns the height"

    def test_back_returns_to_where_the_reader_was_in_the_list(self, tmp_path: Path) -> None:
        with _gallery(tmp_path, 12) as host:
            assert host.click("#fullscreen"), host.log()
            assert host.wait('window.hostLog.join("|").indexOf("display mode fullscreen") >= 0'), host.log()
            host.settle(0.5)
            at = host.eval(
                "(function(){var l=document.getElementById('frame').contentDocument"
                ".getElementById('list');l.scrollTop=200;return l.scrollTop})()")
            assert at == 200
            assert host.click('#grid button[data-action="all"]')
            host.settle(0.4)
            assert host.click("#back")
            host.settle(0.4)
            assert host.eval("document.getElementById('frame').contentDocument"
                             ".getElementById('list').scrollTop") == 200

    def test_every_card_is_in_the_room(self, tmp_path: Path) -> None:
        with _gallery(tmp_path, 12) as host:
            host.context(displayMode="fullscreen")
            host.settle(0.5)
            assert _shown(host, "#grid .card") == 12

    def test_a_slide_is_no_taller_than_the_room_on_a_wide_screen(self, tmp_path: Path) -> None:
        """A screen is wider than it is tall, and a slide as wide as one is taller than it:
        830 px in a frame of 700 at 1500 px across, so no slide was ever whole."""
        with _gallery(tmp_path, 3, width=1500) as host:
            host.context(displayMode="fullscreen")
            host.settle(0.5)
            assert host.click('#grid button[data-action="all"]')
            assert host.wait('window.viewCount("#detail .thumb iframe") === 3'), host.log()
            host.settle(0.5)
            room, slide = _height(host, "#list"), _height(host, "#detail .thumb")
            assert slide <= room + 1, f"a slide is {slide} px in a room of {room} px"
            assert slide > room * 0.9, "the slide is smaller than the room it has"


class TestTheLayoutFollowsTheWidth:
    """``data-layout`` on the view's root (the gallery's ``#app``, the deck viewer's surface
    root) is ``wide`` from 1024 px of view and ``compact`` below, read off the host's
    container width when it sends one and off the frame otherwise. A full screen does not
    make a view wide: a host's side panel can be full screen and narrow."""

    @staticmethod
    def _layout(host, expected: str, view: str) -> str:
        if view == apps.DECK_VIEWER:
            host.wait(f"window.viewAttr({json.dumps(dom.ROOT)}, 'data-layout') === {json.dumps(expected)}", timeout=3)
            return host.attr(dom.ROOT, "data-layout")
        host.wait(f'document.getElementById("frame").contentDocument'
                  f'.getElementById("app").dataset.layout === "{expected}"', timeout=3)
        return host.attr("#app", "data-layout")

    @pytest.mark.parametrize("view", VIEWS)
    def test_wide_from_1024_px_of_frame(self, tmp_path: Path, view) -> None:
        with mounted(served(view), tmp_path) as host:
            for width, expected in ((770, "compact"), (1000, "compact"), (1400, "wide"), (770, "compact")):
                host.set_width(width)
                assert self._layout(host, expected, view) == expected, width

    @pytest.mark.parametrize("view", VIEWS)
    def test_the_hosts_container_width_wins_over_the_frames(self, tmp_path: Path, view) -> None:
        with mounted(served(view), tmp_path) as host:
            host.set_width(770)
            host.context(containerDimensions={"width": 1400})
            assert self._layout(host, "wide", view) == "wide"
            host.context(containerDimensions={"width": 800})
            assert self._layout(host, "compact", view) == "compact"

    @pytest.mark.parametrize("view", VIEWS)
    def test_a_narrow_full_screen_is_compact(self, tmp_path: Path, view) -> None:
        with mounted(served(view), tmp_path) as host:
            host.set_width(600)
            host.context(displayMode="fullscreen")
            host.settle(0.3)
            assert self._layout(host, "compact", view) == "compact"
            if view == apps.DECK_VIEWER:
                assert host.attr(dom.ROOT, "data-placement") == "fill"
            else:
                assert host.attr("#app", "data-full") == "true"


#: A wide panel, and a browser window it is on screen in.
WIDE, WIDE_WINDOW = 1400, (1500, 900)


def _columns(host, selector: str) -> int:
    """How many columns the drawn elements ``selector`` names are laid out in: their distinct lefts."""
    return host.eval(
        "(function(){var d=document.getElementById('frame').contentDocument,s={};"
        f"d.querySelectorAll({json.dumps(selector)}).forEach(function(n){{"
        "if(n.getClientRects().length)s[Math.round(n.getBoundingClientRect().left)]=1});"
        "return Object.keys(s).length})()")


class TestTheGalleryOnAWideScreen:
    """From 1024 px of view the gallery is a page, as the Web UI's styles page is: every card
    in a grid of several columns, the frame as tall as the cards and the host's page
    scrolling, the reader's styles and the bundled ones under headings."""

    def test_every_card_is_laid_out_with_nothing_scrolling_inside(self, tmp_path: Path) -> None:
        with _gallery(tmp_path, 19, width=WIDE, window=WIDE_WINDOW) as host:
            assert host.attr("#app", "data-layout") == "wide"
            assert not host.scrolls("#list"), "nineteen cards and a list that scrolls inside the view"
            assert _columns(host, "#grid .card") >= 4, host.log()
            assert host.style("#foot", "display") == "none", "no cap, and an offer to lift one"
            assert host.frame_height() > 900, "nineteen cards in a frame no taller than a slide"
            _fits(host)
            assert host.overflow("html") == 0

    def test_the_title_is_a_pages(self, tmp_path: Path) -> None:
        with _gallery(tmp_path, 3, width=WIDE, window=WIDE_WINDOW) as host:
            assert host.style("header h1", "fontSize") == "20px"
            assert host.style("#count", "fontSize") == "14px"
            left, _, right, _ = host.box("#app")
            assert right - left <= 1120, "the page column is wider than the Web UI's"

    def test_the_readers_styles_and_the_bundled_ones_are_under_headings(self, tmp_path: Path) -> None:
        with _gallery(tmp_path, 8, width=WIDE, mine=2, window=WIDE_WINDOW) as host:
            assert host.count("#grid .section") == 2
            assert host.text('#grid .section[data-section="myStyles"]') == "My styles"
            assert host.text('#grid .section[data-section="builtinStyles"]') == "Standard styles"
            assert host.style('#grid .section[data-section="myStyles"]', "display") != "none"
            mine_top = host.box('#grid .section[data-section="myStyles"]')[1]
            bundled_top = host.box('#grid .section[data-section="builtinStyles"]')[1]
            first_card, third_card = host.box('#grid .card[data-style="style-00"]'), \
                host.box('#grid .card[data-style="style-02"]')
            assert mine_top < first_card[1] < bundled_top < third_card[1], "a heading is not over its styles"
            assert host.choose("#lang", "ja") == "ja"
            assert host.wait('window.viewAttr("html","lang") === "ja"')
            assert host.text('#grid .section[data-section="myStyles"]') == "マイスタイル"
            assert host.text('#grid .section[data-section="builtinStyles"]') == "標準スタイル"
            host.set_width(770)
            host.settle(0.5)
            assert host.style('#grid .section[data-section="myStyles"]', "display") == "none", \
                "a heading in a compact grid"

    def test_the_organisations_default_heads_the_standard_styles(self, tmp_path: Path) -> None:
        # list_styles puts the default first of all; the gallery shows the reader's own first,
        # then the default, the organisation's others and the built-in ones under one heading.
        styles = [{"name": "acme-standard", "kind": "org", "default": True},
                  {"name": "mine", "kind": "user"},
                  {"name": "acme-wide", "kind": "org"},
                  {"name": "plain", "kind": "builtin"},
                  {"name": "ink", "kind": "builtin"}]
        with _gallery(tmp_path, len(styles), width=WIDE, window=WIDE_WINDOW, styles=styles) as host:
            order = json.loads(host.eval(
                "JSON.stringify(Array.from(document.getElementById('frame').contentDocument"
                ".querySelectorAll('#grid > *')).map(function (e) { return e.dataset.section || e.dataset.style; }))"))
            assert order == ["myStyles", "mine", "builtinStyles", "acme-standard", "acme-wide", "plain", "ink"]
            assert host.text('#grid .card[data-style="acme-standard"] .badge') == "default"
            assert host.count("#grid .badge") == 2, "a badge other than the reader's own and the default"
            assert host.choose("#lang", "ja") == "ja"
            assert host.wait('window.viewAttr("html","lang") === "ja"')
            assert host.text('#grid .card[data-style="acme-standard"] .badge') == "既定"

    def test_one_kind_of_style_has_no_heading(self, tmp_path: Path) -> None:
        with _gallery(tmp_path, 4, width=WIDE, window=WIDE_WINDOW) as host:
            assert host.count("#grid .section") == 0

    def test_all_slides_are_laid_out_in_columns(self, tmp_path: Path) -> None:
        with _gallery(tmp_path, 4, width=WIDE, slides=4, window=WIDE_WINDOW) as host:
            assert host.click('#grid button[data-action="all"]')
            assert host.wait('window.viewCount("#detail .thumb iframe") === 4'), host.log()
            host.settle(0.6)
            assert _columns(host, "#detail .thumb") > 1, "one slide a row on a wide screen"
            wide, tall = host.rect("#detail .thumb")
            assert abs(wide / tall - 16 / 9) < 0.01, "the slide lost its shape"
            assert not host.scrolls("#list")
            _fits(host)
