# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""The deck viewer's Art direction tab, in a real browser: the deck's style as its sample slides.

Run by the browser job (``SDPM_TEST_BROWSER=1``). The host answers ``app_action`` with what
``deck.deck_view`` and ``deck.art_direction`` really return for a deck whose
``specs/art-direction.html`` is a style of a few slides, so the view is measured against the
tool's own payloads.

What is held here:

- the tab stands between Brief and Outline, as on the Web UI's deck page, and shows the
  style's slides numbered, in the box the style gallery draws a slide in;
- it only shows them: nothing in it is pressed to choose or change a style;
- the style is asked for when the tab is shown and not before, and the deck's repeated
  reading never carries it; another style applied while the view is open is drawn by itself
  where the tab is showing, and by the next time it is shown where it is not;
- a chat column gets a grid that scrolls in the tab's room, as tall as the other tabs; from
  bridge.WIDE_MIN it is a page of larger slides that scrolls nowhere inside;
- every word of it is said in English and in Japanese.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest
from mcp_app_host import mounted
from test_mcp_apps_deck import Fake
from deck_surface_dom import _started
from deck_viewer_answers import SIXTEEN_NINE_BOX, apps_wide_min
from deck_viewer_answers import answers as _answers
from deck_viewer_answers import payloads as _payloads

from sdpm.engine.html.browser import find_browser
from sdpm.tools import apps
from sdpm.tools.apps import deck

#: Every check here lays the view out, so the whole module belongs to the browser job.
pytestmark = pytest.mark.skipif(
    os.environ.get("SDPM_TEST_BROWSER") != "1",
    reason="real-browser check: set SDPM_TEST_BROWSER=1 with Chrome or Edge installed")

_ENV_BROWSER = os.environ.get("SDPM_BROWSER")
DOC = "document.getElementById('frame').contentDocument"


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


def _style(count: int, word: str = "Sample") -> str:
    """A style of ``count`` sample slides, each saying ``word`` and its number."""
    slides = "".join(f'<div class="slide"><h1>{word} {n}</h1></div>\n' for n in range(1, count + 1))
    return ("<!DOCTYPE html><html><head><title>Deck style</title>"
            "<style>.slide{width:1920px;height:1080px;background:#123;color:#fff;font-size:120px}</style>"
            f"</head><body>\n{slides}</body></html>")


def _deck_with(style: str | None) -> tuple[dict, dict]:
    """``(deck payload, the host's answers)`` for a deck of two slides whose art direction is
    ``style`` (None: it has none yet), each as the tool returns it."""
    view, previews = _payloads(SIXTEEN_NINE_BOX, ["cover", "points"], declare_size=True)
    fake = Fake(files={} if style is None else {deck.ART_DIRECTION: style})
    view["art_direction"] = fake.art_stamp("d1")
    answers = _answers(view, previews)
    answers["art_direction"] = deck.art_direction("d1", fake.access())
    return view, answers


def _asked(host) -> int:
    """How many times the view asked for the art direction."""
    return len(host.calls("art_direction"))


def _deck_reads(host) -> int:
    return len(host.calls("deck"))


def _open_art(host, slides: int) -> None:
    assert host.click("#tab-art"), "there is no Art direction tab"
    assert host.wait(f'window.viewCount("#art-slides .style-slide iframe") === {slides}'), \
        f'{host.count("#art-slides .style-slide iframe")} of {slides} sample slides drew: {host.log()}'
    host.settle(0.4)


def _texts(host, selector: str) -> list[str]:
    return json.loads(host.eval(
        "JSON.stringify(Array.prototype.map.call(" + DOC + f".querySelectorAll({json.dumps(selector)}),"
        "function(n){return n.textContent}))"))


def _columns(host, selector: str) -> int:
    """How many columns the drawn elements ``selector`` names are laid out in: their distinct lefts."""
    return host.eval(
        "(function(){var d=" + DOC + ",s={};"
        f"d.querySelectorAll({json.dumps(selector)}).forEach(function(n){{"
        "if(n.getClientRects().length)s[Math.round(n.getBoundingClientRect().left)]=1});"
        "return Object.keys(s).length})()")


def test_the_tab_shows_the_decks_style_as_numbered_sample_slides(tmp_path: Path) -> None:
    view, answers = _deck_with(_style(5))
    with mounted(apps.view_html(apps.DECK_VIEWER), tmp_path, answers=answers) as host:
        host.set_width(770)
        _started(host, view)
        assert _texts(host, '[role="tab"]') == ["Brief", "Art direction", "Outline", "Slides"]
        assert _asked(host) == 0, "the style was fetched before its tab was shown"
        _open_art(host, 5)
        assert host.attr("#tab-art", "aria-selected") == "true"
        assert host.text("#art-count") == "5 sample slides"
        assert _texts(host, ".art-slide .num") == ["1", "2", "3", "4", "5"]
        for n in (1, 5):
            frame = f"#art-slides .art-slide:nth-child({n}) iframe"
            assert f"Sample {n}</h1>" in host.attr(frame, "srcdoc")
            assert host.attr(frame, "sandbox") == "", "a sample slide's frame can run scripts"
            assert host.attr(frame, "title") == f"Sample slide {n}"
        # A slide is drawn at 1920 px and scaled to its box, as in the gallery: it fills the
        # box's width and is 16:9.
        wide, tall = host.rect("#art-slides .style-slide")
        assert abs(wide / tall - 16 / 9) < 0.02, f"a sample slide's box is {wide} × {tall}"
        scale = host.style("#art-slides .style-slide iframe", "transform")
        assert scale.startswith("matrix(") and abs(float(scale[7:].split(",")[0]) - wide / 1920) < 0.01, scale
        # It shows the style and offers nothing to do with it.
        assert host.count("#art button, #art a, #art input, #art select") == 0
        assert host.overflow("html") == 0, "the view scrolls sideways"
        # Shown again, what is drawn is still the deck's style, and is not fetched again.
        assert host.click("#tab-slides")
        assert host.click("#tab-art")
        host.settle(0.4)
        assert host.count("#art-slides iframe") == 5 and _asked(host) == 1
        assert host.call_args("art_direction") == [{"action": "art_direction", "deck_id": "d1"}]


def test_a_style_that_is_listed_and_unreadable_is_asked_for_once(tmp_path: Path) -> None:
    """The deck lists specs/art-direction.html and the read finds none (a hand edit saved in
    another encoding). The tab says the file could not be read, as a fault, and does not ask
    again while the deck goes on listing the same file: it used to fetch it every few seconds
    under "No art direction yet"."""
    view, answers = _deck_with(_style(2))
    answers["art_direction"] = {"available": False, "stamp": None}
    with mounted(apps.view_html(apps.DECK_VIEWER), tmp_path, answers=answers) as host:
        host.set_width(770)
        _started(host, view)
        assert host.click("#tab-art")
        assert host.wait('(window.viewText("#art-hint") || "").indexOf("could not be read") > 0'), host.text("#art-hint")
        assert host.attr("#art-hint", "data-kind") == "bad"
        reads = _deck_reads(host)
        assert host.wait(f'window.hostLog.filter(function (l) {{ return l === "tools/call deck"; }}).length >= {reads + 2}', 15), \
            "the deck was not read again"
        assert _asked(host) == 1, f"the unreadable style was asked for {_asked(host)} times"


def test_the_tab_names_the_template_the_deck_uses(tmp_path: Path) -> None:
    """Which template the style was applied with (deck.json), as the Web UI's tab says it."""
    view, answers = _deck_with(_style(2))
    assert view["template"] == "blank-dark"
    with mounted(apps.view_html(apps.DECK_VIEWER), tmp_path, answers=answers) as host:
        host.set_width(770)
        _started(host, view)
        _open_art(host, 2)
        assert host.text("#art-template") == "Template: blank-dark"
        assert host.choose("#lang", "ja") == "ja"
        host.settle(0.4)
        assert host.text("#art-template") == "テンプレート: blank-dark"


def test_a_deck_with_no_art_direction_yet_says_so_and_asks_for_nothing(tmp_path: Path) -> None:
    view, answers = _deck_with(None)
    assert answers["art_direction"] == {"available": False, "stamp": None}
    with mounted(apps.view_html(apps.DECK_VIEWER), tmp_path, answers=answers) as host:
        host.set_width(770)
        _started(host, view)
        assert host.click("#tab-art")
        host.settle(0.4)
        assert host.attr("#panel-art", "hidden") is None
        assert (host.text("#art-hint") or "").startswith("No art direction yet (specs/art-direction.html).")
        assert host.attr("#art-hint", "data-kind") is None, "having no style yet is drawn as an error"
        assert host.text("#art-count") == "" and host.count("#art-slides iframe") == 0
        assert _asked(host) == 0
        assert host.choose("#lang", "ja") == "ja"
        host.settle(0.4)
        assert (host.text("#art-hint") or "").startswith("アートディレクションはまだありません")


def test_the_tab_says_it_in_japanese(tmp_path: Path) -> None:
    view, answers = _deck_with(_style(3))
    with mounted(apps.view_html(apps.DECK_VIEWER), tmp_path, answers=answers) as host:
        host.set_width(770)
        _started(host, view)
        _open_art(host, 3)
        assert host.attr("#tab-art", "aria-label") == "Art direction (specs/art-direction.html)"
        assert host.choose("#lang", "ja") == "ja"
        host.settle(0.4)
        assert host.text("#tab-art") == "アートディレクション"
        assert host.attr("#tab-art", "aria-label") == "アートディレクション（specs/art-direction.html）"
        assert host.text("#art-count") == "サンプル 3 枚"
        assert host.attr("#art-slides .art-slide:nth-child(2) iframe", "title") == "サンプル 2"
        assert host.attr("#art-open", "aria-label") == "サンプルを全部表示する"
        # Saying it again drew nothing again: the slides are the ones that were there.
        assert host.count("#art-slides iframe") == 3 and _asked(host) == 1


@pytest.mark.parametrize(("width", "columns"), [(300, 1), (770, 3)])
def test_in_a_chat_column_the_samples_scroll_in_a_tab_as_tall_as_the_others(tmp_path: Path, width, columns) -> None:
    view, answers = _deck_with(_style(16))
    with mounted(apps.view_html(apps.DECK_VIEWER), tmp_path, answers=answers) as host:
        host.set_width(width)
        _started(host, view)
        host.settle(0.4)
        tall = host.frame_height()
        _open_art(host, 16)
        assert host.attr("#app", "data-layout") == "compact"
        assert host.frame_height() == tall, f"Art direction is {host.frame_height()} px, Slides was {tall}"
        assert host.scrolls("#art"), "sixteen sample slides do not scroll in the tab's room"
        assert _columns(host, "#art-slides .art-slide") == columns
        assert host.overflow("html") == 0, "the view scrolls sideways"
        # The reader may lift the cap, as on Brief and Outline, and gets every slide.
        assert host.click("#art-open")
        host.settle(0.5)
        assert host.frame_height() > tall + 100 and not host.scrolls("#art")


def test_on_a_wide_screen_the_art_direction_is_a_page_of_larger_slides(tmp_path: Path) -> None:
    view, answers = _deck_with(_style(6))
    with mounted(apps.view_html(apps.DECK_VIEWER), tmp_path, answers=answers) as host:
        host.set_width(apps_wide_min() + 376)
        _started(host, view)
        _open_art(host, 6)
        assert host.attr("#app", "data-layout") == "wide"
        assert _columns(host, "#art-slides .art-slide") == 2
        assert host.rect("#art-slides .style-slide")[0] >= 480
        assert not host.scrolls("#art"), "the sample slides scroll inside the page"
        assert host.style("#art-open", "display") == "none"
        assert 0 <= host.frame_height() - host.content_height() <= 1, "the frame is not as tall as the page"
        host.set_width(770)
        host.settle(0.6)
        assert host.attr("#app", "data-layout") == "compact"
        assert _columns(host, "#art-slides .art-slide") == 3
        assert host.style("#art-open", "display") != "none", "a chat column cannot lift the tab's cap"


def test_another_style_applied_while_the_view_is_open_is_drawn_by_itself(tmp_path: Path) -> None:
    """The view reads the deck again every few seconds. That reading carries the style's
    stamp alone: a changed stamp fetches the style where its tab is showing, and nothing
    where it is not, until the tab is shown."""
    view, answers = _deck_with(_style(3, "First"))
    with mounted(apps.view_html(apps.DECK_VIEWER), tmp_path, answers=answers) as host:
        host.set_width(770)
        _started(host, view)
        _open_art(host, 3)
        assert "First 1" not in json.dumps(view), "the deck's own payload carries the style"

        _, second = _deck_with(_style(4, "Second"))
        host.answers(second)
        assert host.wait('window.viewCount("#art-slides iframe") === 4', 20), "the new style was not drawn"
        assert "Second 4</h1>" in host.attr("#art-slides .art-slide:nth-child(4) iframe", "srcdoc")
        assert host.text("#art-count") == "4 sample slides" and _asked(host) == 2

        # On another tab the change is noted and not fetched.
        assert host.click("#tab-outline")
        reads = _deck_reads(host)
        _, third = _deck_with(_style(2, "Third"))
        host.answers(third)
        assert host.wait(f'window.hostLog.filter(function (l) {{ return l === "tools/call deck"; }}).length > {reads}', 20)
        host.settle(0.5)
        assert _asked(host) == 2, "a style nobody is looking at was fetched"
        _open_art(host, 2)
        assert "Third 1</h1>" in host.attr("#art-slides .art-slide:nth-child(1) iframe", "srcdoc")
        assert _asked(host) == 3

        # The style taken away: the tab says there is none, without asking.
        _, none = _deck_with(None)
        host.answers(none)
        assert host.wait('window.viewCount("#art-slides iframe") === 0', 20), "the old style stayed on screen"
        assert (host.text("#art-hint") or "").startswith("No art direction yet")
        assert host.text("#art-count") == "" and _asked(host) == 3


def test_a_style_that_cannot_be_read_says_why_and_is_read_again_on_a_reload(tmp_path: Path) -> None:
    view, answers = _deck_with(_style(3))
    style = answers.pop("art_direction")
    with mounted(apps.view_html(apps.DECK_VIEWER), tmp_path, answers=answers) as host:
        host.set_width(770)
        _started(host, view)
        assert host.click("#tab-art")
        assert host.wait('window.viewAttr("#art-hint","data-kind") === "bad"'), host.log()
        assert host.text("#art-hint") == "Could not load the art direction: no data in this host"
        # The deck's next readings do not ask again by themselves.
        reads = _deck_reads(host)
        assert host.wait(f'window.hostLog.filter(function (l) {{ return l === "tools/call deck"; }}).length > {reads}', 20)
        assert _asked(host) == 1
        host.answers({"art_direction": style})
        assert host.click("#refresh")
        assert host.wait('window.viewCount("#art-slides iframe") === 3'), host.log()
        assert host.attr("#art-hint", "hidden") is not None and _asked(host) == 2


@pytest.mark.parametrize("language", ["en", "ja"])
@pytest.mark.parametrize("width", [320, 400, 481, 600, 601, 690, 691, 770])
def test_four_tabs_and_a_local_servers_toolbar_share_a_row(tmp_path: Path, language, width) -> None:
    """The fourth tab is 116 px of words in English and 163 px in Japanese on the system it
    was measured on, and the toolbar dropped under the tabs for it between 480 px and 596
    (684 in Japanese), and again under 348 px. The words give way where they do not fit, and
    the buttons close up at the narrowest, so the header is one row at every width.

    Where they fit depends on the font that draws them (a CI machine's letters are wider and
    the row that held at 601 px here did not hold there), so the view measures its row, and
    this asks what must hold with any font: one row; words only given up where the row
    could not hold them; words at a width with room to spare, none at the narrowest."""
    view, answers = _deck_with(_style(2))
    view["open"] = {"file": True, "folder": True}
    with mounted(apps.view_html(apps.DECK_VIEWER), tmp_path, answers=answers) as host:
        _started(host, view)
        assert host.attr("#open-file", "hidden") is None, "this host shows no open buttons"
        assert host.choose("#lang", language) == language
        host.set_width(width)
        host.settle(0.4)
        tabs, controls = host.box('[role="tablist"]'), host.box("#controls")
        assert abs(tabs[1] - controls[1]) < 12, f"the toolbar is on a row of its own: {tabs} vs {controls}"
        assert host.overflow("html") == 0, "the header runs off the side of the panel"
        worded = host.style("#tab-art .tab-label", "display") != "none"
        if width >= 770:
            assert worded, "the tabs lost their words with room for them"
        if width <= 400:
            assert not worded, "the tabs kept their words at the narrowest"
        if not worded:
            # With its words back the row does not hold: giving them up was needed.
            holds = host.eval(
                "(function(){var d=document.getElementById('frame').contentDocument;"
                "var h=d.querySelector('header'),t=h.querySelector('[role=tablist]'),c=d.getElementById('controls');"
                "delete h.dataset.tabs;"
                "var ok=c.offsetTop<t.offsetTop+t.offsetHeight-4&&h.scrollWidth<=h.clientWidth;"
                "h.dataset.tabs='icons';return ok})()")
            assert holds is False, f"the tabs gave up their words at {width} px with room for them"
        assert host.attr("#tab-art", "aria-label"), "a tab that is only its icon has no name"
        # The smallest thing to press in the row is still a target of 24 px.
        assert min(host.rect("#tab-art")) >= 24 and min(host.rect("#fold")) >= 24


@pytest.mark.parametrize("language", ["en", "ja"])
@pytest.mark.parametrize("width", [481, 601, 691, 770, 900])
def test_the_header_is_one_row_whatever_font_draws_its_words(tmp_path: Path, language, width) -> None:
    """The widths the words used to give way at (600 px, 690 in Japanese) were found with one
    system's letters. A CI machine's are wider: there the tabs kept their words at 601 px and
    the toolbar went under them. The words here are drawn a fifth wider than this machine
    draws them, which is what another font does, and the row has to hold all the same."""
    view, answers = _deck_with(_style(2))
    view["open"] = {"file": True, "folder": True}
    with mounted(apps.view_html(apps.DECK_VIEWER), tmp_path, answers=answers) as host:
        _started(host, view)
        assert host.choose("#lang", language) == language
        assert host.eval(
            "(function(){var d=document.getElementById('frame').contentDocument;"
            "var n=d.querySelectorAll('header .tab-label');"
            "Array.prototype.forEach.call(n,function(e){e.style.letterSpacing='2.4px'});return n.length})()") == 4
        host.set_width(width)
        host.settle(0.4)
        tabs, controls = host.box('[role="tablist"]'), host.box("#controls")
        assert abs(tabs[1] - controls[1]) < 12, f"the toolbar is on a row of its own: {tabs} vs {controls}"
        assert host.overflow("html") == 0, "the header runs off the side of the panel"
