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

import deck_surface_dom as dom
import pytest
from mcp_app_host import mounted
from test_mcp_apps_deck import Fake
from deck_viewer_answers import SIXTEEN_NINE_BOX, apps_wide_min, served
from deck_viewer_answers import answers as _answers
from deck_viewer_answers import payloads as _payloads

from sdpm.engine.html.browser import find_browser
from sdpm.tools import apps
from sdpm.tools.apps import deck, gallery

#: Every check here lays the view out, so the whole module belongs to the browser job.
pytestmark = pytest.mark.skipif(
    os.environ.get("SDPM_TEST_BROWSER") != "1",
    reason="real-browser check: set SDPM_TEST_BROWSER=1 with Chrome or Edge installed")

_ENV_BROWSER = os.environ.get("SDPM_BROWSER")
DOC = "document.getElementById('frame').contentDocument"
ART = dom.panel("artDirection")
#: The deck's sample slides (``StyleSlides``: one list item per slide, its number and its frame).
SAMPLES = f"{ART} li"
SAMPLE_FRAMES = f"{SAMPLES} iframe"
#: The tab's "Show all", which lifts the cap on its height in a chat column (``FitToggle``).
SHOW_ALL = dom.words("deckSurface.fit.showAll")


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


def _deck_with(style: str | None, *, writable: bool = False) -> tuple[dict, dict]:
    """``(deck payload, the host's answers)`` for a deck of two slides whose art direction is
    ``style`` (None: it has none yet), each as the tool returns it. A deck the caller may not
    write offers no style or template to choose: the tab only shows the style. A writable one
    is answered the styles and templates to choose from as well."""
    view, previews = _payloads(SIXTEEN_NINE_BOX, ["cover", "points"], declare_size=True)
    fake = Fake(files={} if style is None else {deck.ART_DIRECTION: style})
    view["art_direction"] = fake.art_stamp("d1")
    view["writable"] = writable
    answers = _answers(view, previews)
    answers["art_direction"] = deck.art_direction("d1", fake.access())
    if writable:
        answers["styles"] = gallery.styles_listing(
            {"styles": [{"name": "aurora", "description": "A style of these tests", "kind": "builtin"}]})
        answers["style_previews"] = gallery.style_previews(["aurora"], lambda names: {"aurora": _style(3, "Aurora")})
        answers["templates"] = gallery.templates_listing({"templates": []})
    return view, answers


def _asked(host) -> int:
    """How many times the view asked for the art direction."""
    return len(host.calls("art_direction"))


def _deck_reads(host) -> int:
    return len(host.calls("deck"))


def _started(host, view: dict) -> None:
    dom.started(host, view["deck_id"])


def _open_art(host, slides: int) -> None:
    dom.press_tab(host, "artDirection")
    assert host.wait(f"window.viewCount({json.dumps(SAMPLE_FRAMES)}) === {slides}"), \
        f"{host.count(SAMPLE_FRAMES)} of {slides} sample slides drew: {host.log()}"
    host.settle(0.4)


def _sample_title(number: int, language: str = "en") -> str:
    # deckSurface.art.slideTitle: "{name}: slide {number}", named deckSurface.art.deckStyle
    return (dom.words("deckSurface.art.slideTitle", language)
            .replace("{name}", dom.words("deckSurface.art.deckStyle", language)).replace("{number}", str(number)))


def _scrolls(host) -> bool:
    """Whether the tab holds more sample slides than it shows, down a scroll of its own."""
    return host.eval(
        "(function(){var d=" + DOC + ",w=d.defaultView;"
        f"var n=d.querySelector({json.dumps(SAMPLES)});"
        "while(n&&n!==d.body){var s=w.getComputedStyle(n).overflowY;"
        "if((s==='auto'||s==='scroll')&&n.scrollHeight>n.clientHeight+1)return true;n=n.parentElement}"
        "return false})()")


def _controls(host) -> tuple[float, float, float, float] | None:
    """The box of ViewChrome's row: the nearest element holding reload and full screen."""
    out = host.eval(
        "(function(){var d=" + DOC + f";var a=d.querySelector({json.dumps(dom.CHROME['reload'])}),"
        f"b=d.querySelector({json.dumps(dom.CHROME['fullscreen'])});if(!a||!b)return null;"
        "var n=a;while(n&&!n.contains(b))n=n.parentElement;var r=n.getBoundingClientRect();"
        "return JSON.stringify([r.left,r.top,r.right,r.bottom])})()")
    return tuple(json.loads(out)) if out else None


#: A tab's word (``SurfaceTabs``: the span of each tab that is not aria-hidden).
TAB_WORDS = f"{dom.TAB} > span:not([aria-hidden])"


def _worded(host) -> bool:
    """Whether the Art direction tab shows its word (it is only its icon where the row is narrow)."""
    width = host.rect(f'{dom.tab("artDirection")} > span:not([aria-hidden])')
    return width is not None and width[0] > 1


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
    with mounted(served(apps.DECK_VIEWER), tmp_path, answers=answers) as host:
        host.set_width(770)
        _started(host, view)
        titles = json.loads(host.eval(
            "JSON.stringify(Array.prototype.map.call(" + DOC + f".querySelectorAll({json.dumps(dom.TAB)}),"
            "function(n){return n.getAttribute('title')}))"))
        assert titles == ["Brief", "Art direction", "Outline", "Slides"]
        assert _asked(host) == 0, "the style was fetched before its tab was shown"
        _open_art(host, 5)
        assert host.attr(dom.tab("artDirection"), "aria-selected") == "true"
        # deckSurface.art.sampleCount
        assert dom.shows(host, "5 sample slides", ART)
        assert _texts(host, f"{SAMPLES} > span") == ["1", "2", "3", "4", "5"]
        for n in (1, 5):
            frame = f"{SAMPLES}:nth-child({n}) iframe"
            assert f"Sample {n}</h1>" in host.attr(frame, "srcdoc")
            assert host.attr(frame, "sandbox") == "", "a sample slide's frame can run scripts"
            assert host.attr(frame, "title") == _sample_title(n)
        # A slide is drawn at 1920 px and scaled to its box, as in the gallery: it fills the
        # box's width and is 16:9.
        wide, tall = host.rect(SAMPLE_FRAMES)
        assert abs(wide / tall - 16 / 9) < 0.02, f"a sample slide's box is {wide} × {tall}"
        assert host.eval(f"{DOC}.querySelector({json.dumps(SAMPLE_FRAMES)}).offsetWidth") == 1920
        # It shows the style and offers nothing to do with it: the one thing to press is the
        # tab's own "Show all", which a chat column has on every document tab.
        assert host.count(f"{ART} button, {ART} a, {ART} input, {ART} select, {ART} [role=button]") == 1
        assert dom.named_count(host, SHOW_ALL, within=ART) == 1
        assert host.overflow("html") == 0, "the view scrolls sideways"
        # Shown again, what is drawn is still the deck's style, and is not fetched again.
        dom.press_tab(host, "slides")
        dom.press_tab(host, "artDirection")
        host.settle(0.4)
        assert host.count(SAMPLE_FRAMES) == 5 and _asked(host) == 1
        assert host.call_args("art_direction") == [{"action": "art_direction", "deck_id": "d1"}]


def test_a_style_that_is_listed_and_unreadable_is_asked_for_once(tmp_path: Path) -> None:
    """The deck lists specs/art-direction.html and the read finds none (a hand edit saved in
    another encoding). The tab says the file could not be read, as a fault, and does not ask
    again while the deck goes on listing the same file: it used to fetch it every few seconds
    under "No art direction yet"."""
    view, answers = _deck_with(_style(2))
    answers["art_direction"] = {"available": False, "stamp": None}
    with mounted(served(apps.DECK_VIEWER), tmp_path, answers=answers) as host:
        host.set_width(770)
        _started(host, view)
        dom.press_tab(host, "artDirection")
        alert = json.dumps(f"{ART} [role=alert]")
        assert host.wait(f"window.viewCount({alert}) === 1"), "the unreadable style is not said as a fault"
        assert dom.shows(host, dom.words("deckSurface.art.loadFailed"), ART)
        reads = _deck_reads(host)
        assert host.wait(f'window.hostLog.filter(function (l) {{ return l === "tools/call deck"; }}).length >= {reads + 2}', 15), \
            "the deck was not read again"
        assert _asked(host) == 1, f"the unreadable style was asked for {_asked(host)} times"


def test_the_tab_names_the_template_the_deck_uses(tmp_path: Path) -> None:
    """Which template the style was applied with (deck.json), as the Web UI's tab says it."""
    view, answers = _deck_with(_style(2))
    assert view["template"] == "blank-dark"
    with mounted(served(apps.DECK_VIEWER), tmp_path, answers=answers) as host:
        host.set_width(770)
        _started(host, view)
        _open_art(host, 2)
        # deckSurface.art.templateTitle (a heading, drawn in capitals), templateInUse
        assert dom.named_count(host, dom.words("deckSurface.art.templateTitle"), role="heading", within=ART) == 1
        assert dom.shows(host, "In use: blank-dark", ART)
        assert dom.choose(host, "lang", "ja") == "ja"
        host.settle(0.4)
        assert dom.shows(host, "使用中: blank-dark", ART)


def test_a_deck_with_no_art_direction_yet_says_so_and_asks_for_nothing(tmp_path: Path) -> None:
    """Where the reader may not write the deck, the tab says there is no art direction yet and
    asks for nothing. Where they may, it opens on the styles to choose from: it asks for them
    once, and still asks for no art direction."""
    view, answers = _deck_with(None)
    assert answers["art_direction"] == {"available": False, "stamp": None}
    with mounted(served(apps.DECK_VIEWER), tmp_path, answers=answers) as host:
        host.set_width(770)
        _started(host, view)
        dom.press_tab(host, "artDirection")
        host.settle(0.4)
        assert host.attr(ART, "hidden") is None
        assert dom.shows(host, dom.words("deckSurface.states.noArtDirection"), ART)
        assert host.count(f"{ART} [role=alert]") == 0, "having no style yet is drawn as an error"
        assert host.count(SAMPLE_FRAMES) == 0
        assert _asked(host) == 0 and host.calls("styles") == []
        assert dom.choose(host, "lang", "ja") == "ja"
        host.settle(0.4)
        assert dom.shows(host, dom.words("deckSurface.states.noArtDirection", "ja"), ART)

    view, answers = _deck_with(None, writable=True)
    with mounted(served(apps.DECK_VIEWER), tmp_path, answers=answers) as host:
        host.set_width(770)
        _started(host, view)
        dom.press_tab(host, "artDirection")
        assert host.wait(f"window.viewCount({json.dumps(f'{ART} [role=button]')}) === 1"), "the styles were not shown"
        assert dom.shows(host, dom.words("deckSurface.art.chooseStyle"), ART)
        host.settle(1.0)
        assert len(host.calls("styles")) == 1 and _asked(host) == 0


def test_the_tab_says_it_in_japanese(tmp_path: Path) -> None:
    view, answers = _deck_with(_style(3))
    with mounted(served(apps.DECK_VIEWER), tmp_path, answers=answers) as host:
        host.set_width(770)
        _started(host, view)
        _open_art(host, 3)
        art = dom.tab("artDirection")
        # deckSurface.tabs.done: "{name}: written"
        assert host.attr(art, "aria-label") == "Art direction: written"
        assert dom.choose(host, "lang", "ja") == "ja"
        host.settle(0.4)
        assert host.attr(art, "title") == "アートディレクション"
        assert host.attr(art, "aria-label") == "アートディレクション: 作成済み"
        # deckSurface.art.sampleCount
        assert dom.shows(host, "サンプル 3 枚", ART)
        assert host.attr(f"{SAMPLES}:nth-child(2) iframe", "title") == _sample_title(2, "ja")
        # Saying it again drew nothing again: the slides are the ones that were there.
        assert host.count(SAMPLE_FRAMES) == 3 and _asked(host) == 1


@pytest.mark.parametrize(("width", "columns"), [(300, 1), (770, 3)])
def test_in_a_chat_column_the_samples_scroll_in_a_tab_as_tall_as_the_others(tmp_path: Path, width, columns) -> None:
    view, answers = _deck_with(_style(16))
    with mounted(served(apps.DECK_VIEWER), tmp_path, answers=answers) as host:
        host.set_width(width)
        _started(host, view)
        host.settle(0.4)
        tall = host.frame_height()
        _open_art(host, 16)
        assert host.attr(dom.ROOT, "data-layout") == "compact"
        assert host.frame_height() == tall, f"Art direction is {host.frame_height()} px, Slides was {tall}"
        assert _scrolls(host), "sixteen sample slides do not scroll in the tab's room"
        assert _columns(host, SAMPLES) == columns
        assert host.overflow("html") == 0, "the view scrolls sideways"
        # The reader may lift the cap, as on Brief and Outline, and gets every slide.
        assert dom.click_named(host, SHOW_ALL), "there is no Show all"
        host.settle(0.5)
        assert host.frame_height() > tall + 100 and not _scrolls(host)


def test_on_a_wide_screen_the_art_direction_is_a_page_of_larger_slides(tmp_path: Path) -> None:
    view, answers = _deck_with(_style(6))
    with mounted(served(apps.DECK_VIEWER), tmp_path, answers=answers) as host:
        host.set_width(apps_wide_min() + 376)
        _started(host, view)
        _open_art(host, 6)
        assert host.attr(dom.ROOT, "data-layout") == "wide"
        assert _columns(host, SAMPLES) == 2
        assert host.rect(SAMPLE_FRAMES)[0] >= 480
        assert not _scrolls(host), "the sample slides scroll inside the page"
        assert dom.named_count(host, SHOW_ALL) == 0
        assert 0 <= host.frame_height() - host.content_height() <= 1, "the frame is not as tall as the page"
        host.set_width(770)
        host.settle(0.6)
        assert host.attr(dom.ROOT, "data-layout") == "compact"
        assert _columns(host, SAMPLES) == 3
        assert dom.named_count(host, SHOW_ALL) == 1, "a chat column cannot lift the tab's cap"


def test_another_style_applied_while_the_view_is_open_is_drawn_by_itself(tmp_path: Path) -> None:
    """The view reads the deck again every few seconds. That reading carries the style's
    stamp alone: a changed stamp fetches the style where its tab is showing, and nothing
    where it is not, until the tab is shown."""
    view, answers = _deck_with(_style(3, "First"))
    with mounted(served(apps.DECK_VIEWER), tmp_path, answers=answers) as host:
        host.set_width(770)
        _started(host, view)
        _open_art(host, 3)
        assert "First 1" not in json.dumps(view), "the deck's own payload carries the style"

        _, second = _deck_with(_style(4, "Second"))
        host.answers(second)
        assert host.wait(f"window.viewCount({json.dumps(SAMPLE_FRAMES)}) === 4", 20), "the new style was not drawn"
        assert "Second 4</h1>" in host.attr(f"{SAMPLES}:nth-child(4) iframe", "srcdoc")
        assert dom.shows(host, "4 sample slides", ART) and _asked(host) == 2

        # On another tab the change is noted and not fetched.
        dom.press_tab(host, "outline")
        reads = _deck_reads(host)
        _, third = _deck_with(_style(2, "Third"))
        host.answers(third)
        assert host.wait(f'window.hostLog.filter(function (l) {{ return l === "tools/call deck"; }}).length > {reads}', 20)
        host.settle(0.5)
        assert _asked(host) == 2, "a style nobody is looking at was fetched"
        _open_art(host, 2)
        assert "Third 1</h1>" in host.attr(f"{SAMPLES}:nth-child(1) iframe", "srcdoc")
        assert _asked(host) == 3

        # The style taken away: the tab says there is none, without asking.
        _, none = _deck_with(None)
        host.answers(none)
        assert host.wait(f"window.viewCount({json.dumps(SAMPLE_FRAMES)}) === 0", 20), "the old style stayed on screen"
        assert dom.shows(host, dom.words("deckSurface.states.noArtDirection"), ART)
        assert _asked(host) == 3


def test_a_style_that_cannot_be_read_says_why_and_is_read_again_on_retry(tmp_path: Path) -> None:
    """A failed read stays until the tab is shown again or the reader presses Retry (design
    §2.4, ``loadArtDirection``): the deck's own readings do not ask again."""
    view, answers = _deck_with(_style(3))
    style = answers.pop("art_direction")
    with mounted(served(apps.DECK_VIEWER), tmp_path, answers=answers) as host:
        host.set_width(770)
        _started(host, view)
        dom.press_tab(host, "artDirection")
        alert = json.dumps(f"{ART} [role=alert]")
        assert host.wait(f"window.viewCount({alert}) === 1"), host.log()
        assert dom.shows(host, dom.words("deckSurface.art.loadFailed"), ART)
        assert dom.shows(host, "no data in this host", ART)
        # The deck's next readings do not ask again by themselves.
        reads = _deck_reads(host)
        assert host.wait(f'window.hostLog.filter(function (l) {{ return l === "tools/call deck"; }}).length > {reads}', 20)
        assert _asked(host) == 1
        host.answers({"art_direction": style})
        assert dom.click_named(host, dom.words("deckSurface.art.retry"), within=ART), "there is no Retry"
        assert host.wait(f"window.viewCount({json.dumps(SAMPLE_FRAMES)}) === 3"), host.log()
        assert host.count(f"{ART} [role=alert]") == 0 and _asked(host) == 2


@pytest.mark.parametrize("language", ["en", "ja"])
@pytest.mark.parametrize("width", [320, 400, 481, 600, 601, 690, 691, 770, 900])
def test_four_tabs_and_a_local_servers_toolbar_share_a_row(tmp_path: Path, language, width) -> None:
    """The fourth tab is 116 px of words in English and 163 px in Japanese on the system it
    was measured on, and the toolbar dropped under the tabs for it between 480 px and 596
    (684 in Japanese), and again under 348 px. The words give way where they do not fit, so
    the header is one row from 481 px; narrower, the view's controls are one block on a
    second row (or beside the tabs, where the tabs' marks gave way for that), and nothing runs
    past the panel.

    Where they fit depends on the font that draws them (a CI machine's letters are wider and
    the row that held at 601 px here did not hold there), so this asks what must hold with
    any font: one row; words only given up where the row could not hold them; words at a
    width with room to spare, none at the narrowest. The header gives way in an order: the
    location first, then the tabs' words, then their marks, then the deck's name; so at 770 px the words are
    sure in English only, and Japanese, whose words are longer, has them sure at 900 px."""
    view, answers = _deck_with(_style(2))
    view["open"] = {"file": True, "folder": True}
    with mounted(served(apps.DECK_VIEWER), tmp_path, answers=answers) as host:
        _started(host, view)
        assert dom.named_count(host, dom.words("deckSurface.operations.openPptx")) == 1, "this host shows no open buttons"
        assert dom.choose(host, "lang", language) == language
        host.set_width(width)
        host.settle(0.4)
        tabs, controls = host.box('[role="tablist"]'), _controls(host)
        if width > 480:
            assert abs(tabs[1] - controls[1]) < 12, f"the toolbar is on a row of its own: {tabs} vs {controls}"
        else:
            # The row wraps: the controls are one block under the tabs, or beside them where
            # the tabs' check marks and slide count gave way for that (fit.ts).
            if abs(tabs[1] - controls[1]) >= 12:
                assert controls[1] >= tabs[3] - 1, f"the controls {controls} are not on a row under the tabs {tabs}"
            assert abs(host.box(dom.CHROME["reload"])[1] - host.box(dom.CHROME["fullscreen"])[1]) < 2, \
                "the controls are not one block"
        assert host.overflow("html") == 0, "the header runs off the side of the panel"
        worded = _worded(host)
        if width >= (900 if language == "ja" else 770):
            assert worded, "the tabs lost their words with room for them"
        if width <= 400:
            assert not worded, "the tabs kept their words at the narrowest"
        # Japanese between 770 and 900 px may be icon-only tabs although the words would just
        # fit: the header keeps room for the location and the deck's name (its give-way order).
        may_drop = language == "ja" and 770 <= width < 900
        if not worded and width > 480 and not may_drop:
            # With its words back the row does not hold: giving them up was needed. Holding is
            # what the header's fit looks at (fit.ts): the controls beside the tabs, nothing past
            # the row or the panel, and the deck's name whole in its group (the words give way
            # before the name is cut). Without the last two a CI machine's wider letters failed
            # this at 690 px, where the panel held and the row or the name did not.
            holds = host.eval(
                "(function(){var d=" + DOC + f";var w=d.querySelectorAll({json.dumps(TAB_WORDS)});"
                "w.forEach(function(e){e.style.cssText='position:static;width:auto;height:auto;margin:0;"
                "overflow:visible;clip:auto;clip-path:none;white-space:nowrap'});"
                f"var l=d.querySelector('[role=tablist]'),b=d.querySelector({json.dumps(dom.CHROME['fullscreen'])});"
                "var t=l.getBoundingClientRect(),f=b.getBoundingClientRect();"
                "var n=l;while(n&&!n.contains(b))n=n.parentElement;"
                "var h=n&&n.querySelector('h1,h2,h3,h4,h5,h6'),g=h&&h.parentElement;"
                "var ok=f.top<t.bottom-4&&d.documentElement.scrollWidth<=d.documentElement.clientWidth"
                "&&n.scrollWidth<=n.clientWidth"
                "&&(!g||g.scrollWidth<=g.clientWidth+0.5);"
                "w.forEach(function(e){e.style.cssText=''});return ok})()")
            assert holds is False, f"the tabs gave up their words at {width} px with room for them"
        art = dom.tab("artDirection")
        assert host.attr(art, "aria-label"), "a tab that is only its icon has no name"
        # The smallest thing to press in the row is still a target of 24 px.
        assert min(host.rect(art)) >= 24 and min(host.rect(dom.CHROME["fold"])) >= 24


@pytest.mark.parametrize("language", ["en", "ja"])
@pytest.mark.parametrize("width", [481, 601, 691, 770, 900])
def test_the_header_is_one_row_whatever_font_draws_its_words(tmp_path: Path, language, width) -> None:
    """The widths the words used to give way at (600 px, 690 in Japanese) were found with one
    system's letters. A CI machine's are wider: there the tabs kept their words at 601 px and
    the toolbar went under them. The words here are drawn a fifth wider than this machine
    draws them, which is what another font does, and the row has to hold all the same."""
    view, answers = _deck_with(_style(2))
    view["open"] = {"file": True, "folder": True}
    with mounted(served(apps.DECK_VIEWER), tmp_path, answers=answers) as host:
        _started(host, view)
        assert dom.choose(host, "lang", language) == language
        assert host.eval(
            "(function(){var d=" + DOC + f";var n=d.querySelectorAll({json.dumps(TAB_WORDS)});"
            "Array.prototype.forEach.call(n,function(e){e.style.letterSpacing='2.4px'});return n.length})()") == 4
        host.set_width(width)
        host.settle(0.4)
        tabs, controls = host.box('[role="tablist"]'), _controls(host)
        assert abs(tabs[1] - controls[1]) < 12, f"the toolbar is on a row of its own: {tabs} vs {controls}"
        assert host.overflow("html") == 0, "the header runs off the side of the panel"


def test_choosing_a_style_tells_the_chat(tmp_path: Path) -> None:
    """Where the reader may write the deck, a style is chosen in the tab: a card of the
    gallery opens its slides, and Select hands the chat what to do with it, as the Web UI does."""
    view, answers = _deck_with(None, writable=True)
    with mounted(served(apps.DECK_VIEWER), tmp_path, answers=answers) as host:
        host.set_width(770)
        host.eval("window.sentMessages = [];"
                  "window.addEventListener('message', function (ev) {"
                  " var m = ev.data; if (ev.source !== frame.contentWindow || !m || m.method !== 'ui/message') return;"
                  " window.sentMessages.push((m.params.content || []).map(function (c) { return c.text || ''; }).join('')); });"
                  " true")
        _started(host, view)
        dom.press_tab(host, "artDirection")
        card = dom.words("deckSurface.art.previewStyle").replace("{name}", "aurora")
        assert host.wait(f"window.viewCount({json.dumps(f'{ART} [role=button]')}) === 1"), "the styles were not shown"
        assert dom.click_named(host, card), f"no card {card!r}"
        assert host.wait(f"window.viewCount({json.dumps(SAMPLE_FRAMES)}) === 3"), "the style's slides were not shown"
        assert dom.click_named(host, dom.words("deckSurface.art.select")), "no Select"
        assert host.wait("window.sentMessages.length === 1"), host.log()
        assert host.eval("window.sentMessages[0]") == 'Use the style "aurora" for this deck (apply_style).'
