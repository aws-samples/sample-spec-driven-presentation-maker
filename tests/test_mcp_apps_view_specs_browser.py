# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""The deck viewer's Brief and Outline tabs in a real browser: read, bounded, and edited.

Run by the browser job (``SDPM_TEST_BROWSER=1``). The host answers ``app_action`` with what
``deck.deck_view`` really returns, so these measure the view against the tool's own payload.

None of this can be seen without laying the view out:

- a tab is as tall as this deck's slide and scrolls inside that, where the brief of a real
  deck used to make the view 2300 px tall;
- the writing that opens an outline folds when it is long, so a slide is on screen when the
  tab opens;
- a line nobody edited goes back to the agent exactly as it was;
- one finding about eight slides is one line, and each of those slides is marked.
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

import deck_surface_dom as dom
import pytest
from mcp_app_host import FULLSCREEN_HEIGHT, mounted
from deck_viewer_answers import SIXTEEN_NINE_BOX, WIDE_BOX, served
from deck_viewer_answers import SPEC_OUTLINE as OUTLINE
from deck_viewer_answers import SPEC_SLUGS as SLUGS
from deck_viewer_answers import answers as _answers
from deck_viewer_answers import payloads as _payloads
from deck_viewer_answers import specs as _specs

from sdpm.engine.html.browser import find_browser
from sdpm.tools import apps

real_browser = pytest.mark.skipif(
    os.environ.get("SDPM_TEST_BROWSER") != "1",
    reason="real-browser check: set SDPM_TEST_BROWSER=1 with Chrome or Edge installed")

_ENV_BROWSER = os.environ.get("SDPM_BROWSER")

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


DOC = "document.getElementById('frame').contentDocument"
BRIEF_TEXT = f'{dom.panel("brief")} {dom.DOC}'
#: What check_specs says, in the outline's top row (``CheckFindings``): its badge and its list.
CHECK = "[data-surface-check]"
CHECK_LIST = "[data-surface-check-list]"


def _on(host, view: dict, tab: str) -> None:
    """Hand the view its deck as a host does, opened on ``tab``."""
    dom.started(host, view["deck_id"], tab=tab)
    assert host.wait(f"window.viewAttr({json.dumps(dom.tab(tab))}, 'aria-selected') === 'true'"), \
        f"{tab} did not open"
    if tab == "outline" and view.get("outline_text") is not None:
        assert host.wait(f"window.viewCount({json.dumps(dom.OUTLINE_ROW)}) === {len(SLUGS)}"), host.log()


def _scroll_box(host, selector: str) -> dict:
    """The box ``selector`` scrolls in (its nearest scrolling ancestor): its four edges, how
    tall it is, and whether it holds more than it shows."""
    out = host.eval(
        "(function(){var d=" + DOC + ",w=d.defaultView;"
        f"var n=d.querySelector({json.dumps(selector)});if(!n)return null;n=n.parentElement;"
        "while(n&&n!==d.body){var s=w.getComputedStyle(n).overflowY;"
        "if(s==='auto'||s==='scroll')break;n=n.parentElement}"
        "var r=n.getBoundingClientRect();"
        "return JSON.stringify({box:[r.left,r.top,r.right,r.bottom],height:r.height,"
        "scrolls:n.scrollHeight>n.clientHeight+1})})()")
    assert out, f"nothing drawn for {selector}"
    return json.loads(out)


#: What each document tab scrolls: the brief's text, the outline's rows.
SCROLLED = {"brief": BRIEF_TEXT, "outline": dom.OUTLINE_ROW}


def _past_the_panel(host, panel: str) -> list[str]:
    """The controls of ``panel`` (its buttons and switches) that reach outside its box. One
    that cannot be reached by anyone (``inert``: the outline's closed Markdown drawer, which
    waits beside the panel) is not counted."""
    return json.loads(host.eval(
        "(function(){var d=" + DOC + f";var p=d.querySelector({json.dumps(panel)});"
        "var b=p.getBoundingClientRect(),out=[];"
        "p.querySelectorAll('button,[role=switch]').forEach(function(n){var r=n.getBoundingClientRect();"
        "if(!r.width||n.closest('[inert]'))return;if(r.left<b.left-1||r.right>b.right+1)"
        "out.push((n.getAttribute('aria-label')||n.textContent).trim())});"
        "return JSON.stringify(out)})()"))


def _row_name(number: int, title: str) -> str:
    # deckSurface.outline.slideRow: "Slide {number}: {title}"
    return dom.words("deckSurface.outline.slideRow").replace("{number}", str(number)).replace("{title}", title)


def _detail_field(key: str, number: int | None = None) -> str:
    """A field of the outline's detail by its name (``deckSurface.outline.claimField``: "Slide
    {number} claim"; ``deckSurface.outline.body``: "Body")."""
    name = dom.words(key)
    if number is not None:
        name = name.replace("{number}", str(number))
    return f"{dom.OUTLINE_DETAIL} [aria-label={json.dumps(name)}]"


def _select(host, number: int, title: str) -> None:
    """Select a row of the outline, which shows its detail."""
    assert dom.click_named(host, _row_name(number, title)), f"no row for slide {number}"
    claim = _detail_field("deckSurface.outline.claimField", number)
    # The detail is drawn in two places, one shown for the width.
    assert _soon(lambda: dom.drawn_count(host, claim) == 1), "the detail did not show the slide"


def _soon(check, seconds: float = 5.0) -> bool:
    """Whether ``check()`` holds within ``seconds``."""
    end = time.monotonic() + seconds
    while not check():
        if time.monotonic() > end:
            return False
        time.sleep(0.05)
    return True


def _full_screen(host, on: bool) -> None:
    assert host.click(dom.CHROME["fullscreen"])
    placement = "fill" if on else "content"
    assert host.wait(f"window.viewAttr({json.dumps(dom.ROOT)}, 'data-placement') === {json.dumps(placement)}"), \
        f"the view did not go {placement}"


@real_browser
@pytest.mark.parametrize("tab", ["brief", "outline"])
@pytest.mark.parametrize("width", [380, 560, 820])
def test_a_document_tab_is_as_tall_as_the_slides_tab_and_scrolls_inside_it(
        tmp_path: Path, tab, width) -> None:
    """A tab is exactly as tall as the Slides tab, and a document longer than that scrolls
    inside the panel rather than growing the view.

    The Brief tab grew with its file: a 102-line brief made the view 2300 px tall, and the
    reader scrolled the whole conversation to get past it. It was then capped at a slide's
    height, which left three heights for three tabs (the Slides tab has rows under its slide,
    and a document shorter than the cap was a shorter tab). The tabs now share one cell of a
    grid that the Slides tab sets the height of; tests/test_mcp_apps_view_states_browser.py
    holds the rest of that.
    """
    view, previews = _specs()
    with mounted(served(apps.DECK_VIEWER), tmp_path, answers=_answers(view, previews)) as host:
        host.set_width(width)
        _on(host, view, "slides")
        host.settle(0.4)
        slides_tall = host.frame_height()
        dom.press_tab(host, tab)
        host.settle(0.4)
        # What the reader sees: this tab is the height the Slides tab was.
        assert host.frame_height() == slides_tall, \
            f"the view is {host.frame_height()} px on {tab} against {slides_tall} px on Slides"
        scroller = _scroll_box(host, SCROLLED[tab])
        assert scroller["scrolls"], f"the {tab} is not scrolling what it cannot show"
        assert scroller["box"][3] <= host.frame_height(), f"the {tab} runs under the bottom of the view"
        assert host.overflow("body") == 0, "the view scrolls sideways"


@real_browser
@pytest.mark.parametrize("width", [300, 360, 480])
def test_each_tabs_own_bar_stays_inside_a_narrow_panel(tmp_path: Path, width) -> None:
    """Each tab carries its own row of controls — the file's name, what is in it, the check,
    and the buttons — and an edit puts up more. A row that runs off the side of the panel puts
    its last control where nothing can reach it, as the header once did."""
    view, previews = _specs()
    with mounted(served(apps.DECK_VIEWER), tmp_path, answers=_answers(view, previews)) as host:
        host.set_width(width)
        _on(host, view, "brief")
        host.settle(0.3)
        assert _past_the_panel(host, dom.panel("brief")) == [], "the brief's own row runs off the side"
        assert host.overflow("body") == 0
        dom.press_tab(host, "outline")
        assert host.wait(f"window.viewCount({json.dumps(dom.OUTLINE_ROW)}) > 0")
        host.settle(0.3)
        assert _past_the_panel(host, dom.panel("outline")) == [], "the outline's own row runs off the side"
        # An edit adds what is unsent, Discard and Send to the row.
        _select(host, 1, "What this is and why now")
        claim = _detail_field("deckSurface.outline.claimField", 1)
        assert dom.type_into(host, claim, "What this is, and why now") == "What this is, and why now"
        assert _soon(lambda: dom.named_count(host, dom.words("deckSurface.outline.discard")) == 1), "no edit to send"
        host.settle(0.3)
        assert _past_the_panel(host, dom.panel("outline")) == [], "the edit's row runs off the side"
        assert host.overflow("body") == 0, "the view scrolls sideways"


@real_browser
@pytest.mark.parametrize("tab", ["brief", "outline"])
def test_a_document_tab_leaves_no_blank_band_after_full_screen(tmp_path: Path, tab) -> None:
    """Coming back from full screen, the view is as tall as its content again.

    The host sizes the frame itself to go full screen, so on the way back it is not showing
    what the view last reported. A document tab's own height does not change across that — it
    is capped against the panel's width, not the frame's height — so the only thing that brings
    the frame down again is the bridge saying the size once more on the way back. Without it
    the host kept the tall frame, with a band of nothing under the outline.
    """
    view, previews = _specs()
    with mounted(served(apps.DECK_VIEWER), tmp_path, answers=_answers(view, previews)) as host:
        _on(host, view, tab)
        host.settle(0.4)
        inline = host.frame_height()
        _full_screen(host, True)
        host.settle(0.4)
        assert host.frame_height() == FULLSCREEN_HEIGHT, "the host did not size the frame itself"
        _full_screen(host, False)
        assert host.wait(f"window.frameHeight() <= {inline + 8}"), \
            f"frame {host.frame_height()} px against {inline} px before full screen"
        # What the band was: a frame taller than everything in it.
        host.settle(0.3)
        band = host.frame_height() - host.content_height()
        assert band <= 8, f"{band} px of nothing under the {tab}"


@real_browser
def test_a_document_tab_fits_the_screen_in_full_screen(tmp_path: Path) -> None:
    """In full screen the host owns the frame's height, so a document tab is bound by it, as
    the slide is. Capped against the panel's width alone, the tab was taller than a wide
    screen and its last lines sat below the bottom of it.

    Read on the brief, which is long enough to reach the cap; the outline takes the same rule,
    but this deck's outline is shorter than either cap.
    """
    tab = "brief"
    view, previews = _specs()
    with mounted(served(apps.DECK_VIEWER), tmp_path, answers=_answers(view, previews)) as host:
        _on(host, view, tab)
        host.set_width(1500)   # a screen is wide: twice as wide as the 700 px the host gives it is tall
        _full_screen(host, True)
        host.settle(0.4)
        assert host.frame_height() == FULLSCREEN_HEIGHT, "the host did not size the frame itself"
        over = host.content_height() - FULLSCREEN_HEIGHT
        assert over <= 0, f"the {tab} runs {over} px past the bottom of the screen"


@real_browser
def test_language_and_theme_are_one_settings_button(tmp_path: Path) -> None:
    """Both are settings, not things to reach for while reading a deck: two drop-downs in the
    header competed with the tabs and ran off the side of a narrow panel. One button opens
    them, and Escape or anywhere else closes it."""
    view, previews = _specs()
    panel, lang = dom.CHROME["settings-panel"], dom.CHROME["lang"]
    with mounted(served(apps.DECK_VIEWER), tmp_path, answers=_answers(view, previews)) as host:
        _on(host, view, "outline")
        host.settle(0.3)
        assert host.count(panel) == 0, "the settings are open to begin with"
        assert host.rect(lang) is None or host.rect(lang)[1] == 0, \
            "the language control is on screen before the settings are opened"
        assert host.click(dom.CHROME["settings"])
        assert host.wait(f"window.viewCount({json.dumps(panel)}) === 1")
        assert host.rect(lang)[1] > 0 and host.rect(dom.CHROME["theme"])[1] > 0
        # The choice still works from in there.
        assert host.choose(lang, "ja") == "ja"
        assert host.wait('window.viewAttr("html","lang") === "ja"')
        assert dom.shows(host, dom.words("mcpViews.deckViewer.language", "ja"), panel)
        host.press("Escape")
        assert host.wait(f"window.viewCount({json.dumps(panel)}) === 0"), "Escape did not close it"
        assert host.click(dom.CHROME["settings"])
        assert host.wait(f"window.viewCount({json.dumps(panel)}) === 1")
        assert host.click(dom.panel("outline"))
        assert host.wait(f"window.viewCount({json.dumps(panel)}) === 0"), "a click elsewhere did not close it"


@real_browser
@pytest.mark.parametrize("width", [300, 360, 480, 640])
def test_the_header_holds_four_icons_at_any_width(tmp_path: Path, width) -> None:
    """With the two drop-downs behind one button the view's own controls are four icons
    (reload, settings, fold, full screen), one block that fits at any width. From 481 px of
    the surface they share the tabs' row; narrower they go under it (design §6.8)."""
    view, previews = _specs()
    view["open"] = {"file": True, "folder": True}
    with mounted(served(apps.DECK_VIEWER), tmp_path, answers=_answers(view, previews)) as host:
        host.set_width(width)
        _on(host, view, "outline")
        host.settle(0.4)
        assert host.overflow("html") == 0, "the header runs off the side of the panel"
        assert host.overflow("body") == 0, "the view scrolls sideways"
        boxes = {name: host.box(dom.CHROME[name]) for name in ("reload", "settings", "fold", "fullscreen")}
        assert all(box and box[2] - box[0] > 0 for box in boxes.values()), boxes
        assert max(box[1] for box in boxes.values()) - min(box[1] for box in boxes.values()) < 2, \
            f"the controls wrap among themselves: {boxes}"
        assert all(box[2] <= host.view_width() + 1 for box in boxes.values()), f"a control is off the side: {boxes}"
        if width > 480:
            tabs = host.box('[role="tablist"]')
            assert abs(tabs[1] - boxes["fullscreen"][1]) < 12, f"the controls are on a row of their own: {boxes}"


@real_browser
def test_the_whole_document_opens_on_request(tmp_path: Path) -> None:
    """Bounded is the default, not the only state: the reader can have the whole brief, and
    then the frame grows to it, because that is a choice rather than what a tab does on its
    own."""
    view, previews = _specs()
    show_all, fit = dom.words("deckSurface.fit.showAll"), dom.words("deckSurface.fit.fitHeight")
    brief = dom.panel("brief")
    with mounted(served(apps.DECK_VIEWER), tmp_path, answers=_answers(view, previews)) as host:
        # A panel narrow enough that this brief is longer than the tab's height.
        host.set_width(560)
        _on(host, view, "brief")
        host.settle(0.3)
        assert _scroll_box(host, BRIEF_TEXT)["scrolls"], "the brief fits, so there is nothing to show"
        bounded = _scroll_box(host, BRIEF_TEXT)["height"]
        assert dom.click_named(host, show_all, within=brief), "the brief offers no Show all"
        assert _soon(lambda: dom.named_attr(host, fit, "aria-expanded", within=brief) == "true")
        host.settle(0.4)
        assert _scroll_box(host, BRIEF_TEXT)["height"] > bounded + 50, "opening it showed no more"
        assert dom.click_named(host, fit, within=brief)
        host.settle(0.4)
        assert abs(_scroll_box(host, BRIEF_TEXT)["height"] - bounded) < 1.5, "it did not fold back"


@real_browser
def test_a_slide_is_on_screen_when_the_outline_opens(tmp_path: Path) -> None:
    """The writing that opens an outline says how the deck was planned, and spelled out in
    full it filled the whole panel: on a real deck not one slide was on screen until the
    reader scrolled. The deck's title is shown, the writing after it folds when it is long,
    and the first slide's row is in view."""
    view, previews = _specs()
    outline = dom.panel("outline")
    # This outline has no title line: its first line opens the preamble.
    preamble = f'{outline} [aria-label={json.dumps(dom.words("deckSurface.outline.preambleField"))}]'
    show_all = dom.words("deckSurface.outline.showAll")
    with mounted(served(apps.DECK_VIEWER), tmp_path, answers=_answers(view, previews)) as host:
        _on(host, view, "outline")
        host.settle(0.3)
        assert dom.value(host, preamble).startswith("AWS Context now that it is out\n")
        assert dom.named_attr(host, show_all, "aria-expanded", within=outline) == "false", \
            "the opening paragraphs are spelled out"
        scroller = _scroll_box(host, dom.OUTLINE_ROW)
        first = host.box(dom.OUTLINE_ROW)
        assert first[3] <= scroller["box"][3], \
            f"the first slide ends at {first[3]:.0f} px, under a panel ending at {scroller['box'][3]:.0f} px"
        assert dom.click_named(host, show_all, within=outline)
        assert _soon(lambda: dom.named_attr(host, dom.words("deckSurface.outline.showLess"), "aria-expanded",
                                            within=outline) == "true"), "they would not open"


@real_browser
def test_one_finding_about_many_slides_is_one_line(tmp_path: Path) -> None:
    """check_specs says the same sentence once per slide. Eight of them, one line each, was a
    box taller than the outline it was about; the kind is said once and the slides it names
    are chips. The list is closed while the outline passes, because then there is nothing
    to act on."""
    view, previews = _payloads(SIXTEEN_NINE_BOX, SLUGS, declare_size=True,
                               outline=OUTLINE.replace("  - body:", "  - BODY:"))
    warnings = [w for w in view["check"]["warnings"] if "missing" in w]
    assert view["check"]["ok"] and len(warnings) >= 3, warnings
    with mounted(served(apps.DECK_VIEWER), tmp_path, answers=_answers(view, previews)) as host:
        _on(host, view, "outline")
        assert host.wait(f"window.viewCount({json.dumps(CHECK)}) === 1"), "the check is not reported"
        assert host.attr(CHECK, "data-surface-check") == "warning"
        assert host.count(CHECK_LIST) == 0, "a passing check opens its own list"
        assert "warning" in (host.text(CHECK) or "")
        assert host.click(CHECK)
        assert host.wait(f"window.viewCount({json.dumps(CHECK_LIST)}) === 1")
        # One row per kind, not one per slide, and every slide named is a chip on its row.
        assert host.count(f"{CHECK_LIST} li") < len(view["check"]["warnings"])
        named = host.eval(
            "JSON.stringify(Array.prototype.map.call(" + DOC
            + f".querySelectorAll({json.dumps(CHECK_LIST + ' li button')}), function (b) {{ return b.textContent; }}))")
        assert "cover" in named and "next" in named


@real_browser
def test_a_slide_the_check_names_is_marked_where_it_is_read_and_written(tmp_path: Path) -> None:
    """A finding that names a slide is marked on that slide's own row, and its detail lists
    it beside the sub-items it says are missing — so it is answered where the writing happens
    and not only in the list. Clicking the chip selects the row."""
    view, previews = _specs()
    missing = [w for w in view["check"]["warnings"] if "slide cover missing" in w]
    assert missing, view["check"]["warnings"]
    mark = "[data-surface-check-mark]"
    with mounted(served(apps.DECK_VIEWER), tmp_path, answers=_answers(view, previews)) as host:
        _on(host, view, "outline")
        assert host.count(f'{dom.outline_row("cover")} {mark}') == 1, "the row is not marked"
        assert host.count(f'{dom.outline_row("points")} {mark}') == 0, \
            "a slide with every sub-item is marked too"
        if host.count(CHECK_LIST) == 0:
            assert host.click(CHECK)
        assert host.wait(f"window.viewCount({json.dumps(CHECK_LIST)}) === 1")
        assert dom.click_named(host, "cover", within=CHECK_LIST), "the finding names no cover"
        assert host.wait(f"window.viewCount({json.dumps(dom.outline_row('cover') + ' [aria-current=true]')}) === 1"), \
            "the chip did not select the row"
        assert _soon(lambda: dom.drawn_count(host, dom.OUTLINE_DETAIL + " [data-surface-check-detail]") == 1), \
            "the detail does not list the finding"
        for key in ("deckSurface.outline.addBody", "deckSurface.outline.addVisual"):
            assert dom.named_count(host, dom.words(key), within=dom.OUTLINE_DETAIL) == 1, f"no {dom.words(key)}"


@real_browser
def test_an_untouched_outline_goes_back_byte_for_byte(tmp_path: Path) -> None:
    """The outline is edited in fields, not as the file in a box, so it has to put the file
    back together. A line nobody edited keeps the line it came from: blank lines, the indent
    each sub-item is written with and the spacing of every slide line come back as they were,
    and the agent is never handed a diff of the whole file reformatted.
    """
    view, previews = _specs()
    # The send button's words and, in it, its key (deckSurface.outline.sendShortcut).
    send = dom.words("deckSurface.outline.sendChanges") + dom.words("deckSurface.outline.sendShortcut")
    with mounted(served(apps.DECK_VIEWER), tmp_path, answers=_answers(view, previews)) as host:
        _on(host, view, "outline")
        _select(host, 1, "What this is and why now")
        host.settle(0.3)
        # Looking is not editing: nothing is unsent, so there is nothing to send.
        assert dom.named_count(host, send) == 0, "selecting a slide reads as an edit"
        assert host.call_args("save_outline") == [], "an unchanged outline was sent"
        # One field edited sends one changed line, and nothing else moves.
        claim = _detail_field("deckSurface.outline.claimField", 1)
        assert dom.type_into(host, claim, "What this is, and why it is now") == "What this is, and why it is now"
        assert _soon(lambda: dom.named_count(host, send) == 1), "the edit is not counted"
        assert dom.click_named(host, send)
        assert host.wait('window.hostArgs.filter(function (a) '
                         '{ return a.action === "save_outline"; }).length === 1'), host.log()
        sent = host.call_args("save_outline")[0]
        base = sent["base"].split("\n")
        text = sent["text"].split("\n")
        assert sent["base"] == OUTLINE, "the base is not the outline the view was handed"
        assert len(text) == len(base), f"{len(text)} lines sent against {len(base)}"
        at = OUTLINE.split("\n").index("- [cover] What this is and why now")
        differ = [i for i, (a, b) in enumerate(zip(base, text)) if a != b]
        assert differ == [at], f"lines {differ} differ, not only line {at} which was edited"
        assert text[at] == "- [cover] What this is, and why it is now"


@real_browser
def test_every_field_in_the_editor_shows_what_is_in_it(tmp_path: Path) -> None:
    """A field is as tall as the line it holds, and a sub-item runs to a few hundred
    characters. A field cannot be measured in a panel that is not on screen: measured there,
    every one came out 2 px tall and showed none of its text, while its value and the count
    of fields were right — so this measures the fields, after the tab was left and shown
    again, rather than reading them.
    """
    view, previews = _specs()
    outline = dom.panel("outline")
    with mounted(served(apps.DECK_VIEWER), tmp_path, answers=_answers(view, previews)) as host:
        _on(host, view, "outline")
        _select(host, 2, "The three things that are new")
        dom.press_tab(host, "slides")
        host.settle(0.3)
        dom.press_tab(host, "outline")
        host.settle(0.4)
        # The preamble folds when it is long (design §6.11: "長ければ畳む"), so it shows its
        # first lines and not all of them; every other field shows all it holds.
        preamble_name = dom.words("deckSurface.outline.preambleField")
        assert dom.named_attr(host, dom.words("deckSurface.outline.showAll"), "aria-expanded", within=outline) == "false"
        short = json.loads(host.eval(
            "JSON.stringify(Array.prototype.filter.call("
            + DOC + f".querySelectorAll({json.dumps(outline + ' textarea')}),"
            'function (f) { return f.value.trim() !== "" &&'
            ' f.getBoundingClientRect().height < f.scrollHeight - 1; })'
            '.map(function (f) { return [f.getAttribute("aria-label"),'
            ' Math.round(f.getBoundingClientRect().height), f.scrollHeight]; }))'))
        folded = [field for field in short if field[0] == preamble_name]
        assert [field for field in short if field[0] != preamble_name] == [], f"fields shorter than their text: {short}"
        assert all(height > 40 for _, height, _ in folded), f"the folded preamble shows none of its text: {folded}"
        # And the fields are what the file says, each in its own field.
        # This outline has no title line: its first line opens the preamble.
        preamble = f'{outline} [aria-label={json.dumps(dom.words("deckSurface.outline.preambleField"))}]'
        assert dom.value(host, preamble).startswith(OUTLINE.split("\n")[0] + "\n")
        assert dom.value(host, _detail_field("deckSurface.outline.claimField", 2)) == "The three things that are new"
        assert dom.value(host, _detail_field("deckSurface.outline.body")).startswith("One graph")


@real_browser
def test_a_deck_with_no_specs_yet_says_so(tmp_path: Path) -> None:
    """A deck whose specs are not written yet is the first thing the viewer is opened on."""
    view, previews = _payloads(WIDE_BOX, ["cover"])
    view["brief"] = None
    view["outline_text"] = None
    view["outline"] = []
    proceed = dom.words("deckSurface.outline.proceed")
    with mounted(served(apps.DECK_VIEWER), tmp_path, answers=_answers(view, previews)) as host:
        _on(host, view, "brief")
        assert _soon(lambda: dom.shows(host, dom.words("deckSurface.states.noBrief"), dom.panel("brief")))
        dom.press_tab(host, "outline")
        assert _soon(lambda: dom.shows(host, dom.words("deckSurface.states.noOutline"), dom.panel("outline")))
        enabled = host.eval(
            "Array.prototype.filter.call(" + DOC + ".querySelectorAll('button'),"
            f"function (b) {{ return b.textContent.trim() === {json.dumps(proceed)} && !b.disabled"
            " && b.getAttribute('aria-disabled') !== 'true'; }).length")
        assert enabled == 0, "it offers to accept an outline that is not there"
