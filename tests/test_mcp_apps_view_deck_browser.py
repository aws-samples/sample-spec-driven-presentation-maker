# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""The deck viewer with a deck in it, in a real browser: the slide's box and the strip.

Run by the browser job (``SDPM_TEST_BROWSER=1``). The host answers ``app_action`` with what
``deck.deck_view`` and ``deck.slide_preview`` really return, built over the dict-backed deck of
``test_mcp_apps_deck`` — so these measure the view against the tool's own payload rather than
against a hand-written imitation of it.

Neither thing here can be seen without laying the view out:

- the slide's box has the shape the preview draws, leaving no band of the view's own background
  above and below the slide (a deck whose template is not 16:9 was drawn inside a 16:9 box);
- every thumbnail the strip shows draws itself with no click, while a slide the strip has not
  scrolled to is not fetched at all;
- a slide made while the view is open appears by itself, and a view nobody can see asks
  for nothing.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import deck_surface_dom as dom
import pytest
from mcp_app_host import mounted
from deck_viewer_answers import (
    DECLARED_RATIO,
    SIXTEEN_NINE_BOX,
    WIDE_BOX,
    WIDE_RATIO,
    apps_wide_min,
    served,
)
from deck_viewer_answers import answers as _answers
from deck_viewer_answers import payloads as _payloads

from sdpm.engine.html.browser import find_browser
from sdpm.tools import apps

real_browser = pytest.mark.skipif(
    os.environ.get("SDPM_TEST_BROWSER") != "1",
    reason="real-browser check: set SDPM_TEST_BROWSER=1 with Chrome or Edge installed")
#: A thumbnail that has drawn its slide (the surface draws SVG inline; its icons are aria-hidden).
THUMB_DRAWN = f"{dom.THUMB} svg:not([aria-hidden])"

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


def _started(host, view: dict) -> None:
    dom.started(host, view["deck_id"])


def _drawn_box(host) -> str | None:
    """The viewBox of the SVG on the stage: what shape the slide's box has to match. The
    surface draws the slide's SVG inline, so it is read off the drawn slide itself."""
    return host.attr(f"{dom.DRAWN} svg", "viewBox")


def _drawn(host) -> int:
    """How many thumbnails have drawn their slide."""
    return host.count(THUMB_DRAWN)


def _scroller(host, selector: str) -> dict | None:
    """The nearest element at or above the first drawn ``selector`` that scrolls on its own:
    its box (``left, top, right, bottom``), whether it holds more than it shows, and the box of
    the element that holds it (``outer``). An element ``display: none`` hides is passed over:
    the outline draws a slide's detail in two places and shows one of them for the width."""
    out = host.eval(
        "(function () { var d = document.getElementById('frame').contentDocument, w = d.defaultView;"
        f" var n = Array.prototype.find.call(d.querySelectorAll({json.dumps(selector)}),"
        "  function (e) { return e.getClientRects().length > 0; });"
        " while (n && n !== d.body) { var s = w.getComputedStyle(n);"
        "  if (/(auto|scroll)/.test(s.overflowX + ' ' + s.overflowY)) break; n = n.parentElement; }"
        " if (!n || n === d.body) return null; var r = n.getBoundingClientRect(),"
        "  o = n.parentElement.getBoundingClientRect();"
        " return JSON.stringify({box: [r.left, r.top, r.right, r.bottom], outer: [o.left, o.top, o.right, o.bottom],"
        "  scrolls: n.scrollHeight > n.clientHeight + 1 || n.scrollWidth > n.clientWidth + 1}); })()")
    return json.loads(out) if out else None


def _slides_tab(host) -> str | None:
    """The Slides tab's name, which says how far the deck has got (deckSurface.tabs.progress)."""
    return host.attr(dom.tab("slides"), "aria-label")


def _clicks(host) -> list[str]:
    return [line for line in host.log() if line.startswith("click")]


@real_browser
@pytest.mark.parametrize("view_box, declare_size, ratio", [
    (WIDE_BOX, False, WIDE_RATIO),
    (SIXTEEN_NINE_BOX, False, 16 / 9),
    (WIDE_BOX, True, DECLARED_RATIO),
])
def test_the_slide_box_leaves_no_band_around_the_slide(
        tmp_path: Path, view_box, declare_size, ratio) -> None:
    """The box the slide is drawn in has the shape of the slide, so nothing shows around it.

    An SVG keeps its own proportions inside its frame, so a box of another shape leaves the
    view's own background above and below the slide — 8 px of it at the width this host gives,
    which is what a 16:9 box did to a 1.845 deck. Where deck.json declares ``slideSize`` the
    box is that, whatever a preview draws: a deck that disagrees with its own template is the
    deck's error to fix, not the view's to guess around.
    """
    view, previews = _payloads(view_box, ["cover", "points"], declare_size=declare_size)
    with mounted(served(apps.DECK_VIEWER), tmp_path, answers=_answers(view, previews)) as host:
        _started(host, view)
        assert _drawn_box(host) == view_box
        width, height = host.rect(dom.STAGE)
        band = height - width / ratio
        assert abs(band) < 1, f"{band:.1f} px of the view's own background above and below the slide"


@real_browser
def test_a_deck_that_declares_no_size_is_not_drawn_as_16_9(tmp_path: Path) -> None:
    """The band above would also come out at 0 if the view ignored the shape and the deck were
    16:9 anyway. This pins that the wide deck is drawn wide: at this width a 16:9 box is 19 px
    taller, so the two cannot be confused."""
    view, previews = _payloads(WIDE_BOX, ["cover"])
    assert view["slide_shape"] == [1920, round(1920 / WIDE_RATIO)]
    with mounted(served(apps.DECK_VIEWER), tmp_path, answers=_answers(view, previews)) as host:
        _started(host, view)
        width, height = host.rect(dom.STAGE)
        assert height < width / (16 / 9) - 1, "the slide was drawn in a 16:9 box"


@real_browser
@pytest.mark.parametrize("width", [300, 360, 420, 480, 640])
def test_every_control_stays_inside_the_panel(tmp_path: Path, width) -> None:
    """The header fits the panel at any width, so no control is off the side of it.

    It used to run 158 px past a 300 px panel, with the theme and full-screen controls cut off
    where nothing could reach them. The row keeps the tabs' words while they fit, drops them
    and the theme's icon under 480 px, and the controls wrap as one block when even that does
    not fit. This deck offers both open buttons, so every control the header can hold is up.
    """
    view, previews = _payloads(WIDE_BOX, ["cover"])
    view["open"] = {"file": True, "folder": True}
    with mounted(served(apps.DECK_VIEWER), tmp_path, answers=_answers(view, previews)) as host:
        host.set_width(width)
        _started(host, view)
        host.settle(0.3)
        room = host.view_width()
        header = dom.header_box(host)
        assert header is not None and header[2] <= room, f"the header {header} runs off a panel {room} px wide"
        for name in ("reload", "settings", "fold", "fullscreen"):
            control = host.box(dom.CHROME[name])
            assert control is not None and control[2] <= room, f"{name} {control} is off a panel {room} px wide"
        assert host.overflow("body") == 0, "the view scrolls sideways"


@real_browser
def test_the_host_ending_full_screen_returns_the_slide_to_the_inline_size(tmp_path: Path) -> None:
    """A host ends full screen by itself (Esc, its own control) and only says so in the host
    context. The view used to keep the state it had asked for: the button went on offering to
    exit, and the slide went on being sized against the frame's height while inline — the loop
    the stage's rule warns about, which on a portrait deck grew the frame from 861 px to 1932.
    """
    view, previews = _payloads("0 0 19050 33867", ["cover"])  # a portrait deck
    assert view["slide_shape"][1] > view["slide_shape"][0], "this deck should be taller than wide"
    with mounted(served(apps.DECK_VIEWER), tmp_path, answers=_answers(view, previews)) as host:
        _started(host, view)
        host.settle(0.3)
        inline = host.frame_height()
        root = json.dumps(dom.ROOT)
        assert host.click(dom.CHROME["fullscreen"])
        assert host.wait(f'window.viewAttr({root},"data-placement") === "fill"'), "the view did not go full screen"
        host.context(displayMode="inline")
        assert host.wait(f'window.viewAttr({root},"data-placement") === "content"'), \
            "the view kept the mode it had asked for"
        assert host.wait(f"window.frameHeight() <= {inline + 40}"), \
            f"frame {host.frame_height()} px against {inline} px inline before"
        assert host.attr(dom.CHROME["fullscreen"], "aria-label") == dom.words("mcpViews.deckViewer.fullScreen")


@real_browser
def test_the_arrow_keys_only_move_a_slide_on_the_slides_tab(tmp_path: Path) -> None:
    """On Brief or Outline the arrows would move a slide nobody can see, and fetch its preview:
    a tool call for a change with nothing on screen to show it."""
    view, previews = _payloads(WIDE_BOX, ["cover", "points"])
    with mounted(served(apps.DECK_VIEWER), tmp_path, answers=_answers(view, previews)) as host:
        _started(host, view)
        assert host.wait(f"window.viewCount({json.dumps(dom.THUMB)}) === 2")
        asked = len(host.calls("slide_preview"))
        dom.press_tab(host, "outline")
        host.press("ArrowRight")
        host.press("ArrowRight")
        host.settle(0.4)
        assert len(host.calls("slide_preview")) == asked, "an arrow key on Outline fetched a preview"
        # Every thumbnail is read at once into the cache the stage shares, so a stage moved on
        # Outline may fetch nothing: what is on the stage says whether it moved.
        assert dom.stage_slug(host) == "cover", "an arrow key on Outline moved the stage"
        dom.press_tab(host, "slides")
        host.press("ArrowRight")
        for _ in range(25):
            if dom.stage_slug(host) == "points":
                break
            host.settle(0.2)
        assert dom.stage_slug(host) == "points"


@real_browser
def test_every_thumbnail_the_strip_shows_draws_itself(tmp_path: Path) -> None:
    """The strip is always shown, and every thumbnail in it draws itself, with no click on
    any slide.

    A thumbnail used to stay empty until its slide had been selected once, so the strip only
    filled in as the slides were clicked through.
    """
    slugs = ["cover", "points", "third"]
    view, previews = _payloads(WIDE_BOX, slugs)
    with mounted(served(apps.DECK_VIEWER), tmp_path, answers=_answers(view, previews)) as host:
        _started(host, view)
        assert host.wait(f"window.viewCount({json.dumps(THUMB_DRAWN)}) === {len(slugs)}", 15), \
            f"{_drawn(host)} of {len(slugs)} thumbnails drew"
        assert sorted(host.calls("slide_preview")) == sorted(slugs), "one preview per slide, no more"
        assert _clicks(host) == []


@real_browser
def test_a_slide_the_strip_never_showed_costs_nothing(tmp_path: Path) -> None:
    """A preview is a tool call, so the strip asks only for the thumbnails it is showing.

    This deck has more slides than fit across the strip, so the ones beyond its right edge are
    never fetched, while every one on screen draws.
    """
    slugs = [f"slide{index:02d}" for index in range(20)]
    view, previews = _payloads(WIDE_BOX, slugs)
    with mounted(served(apps.DECK_VIEWER), tmp_path, answers=_answers(view, previews)) as host:
        _started(host, view)
        shown = host.thumbs_in_view()
        assert 0 < len(shown) < len(slugs), f"{len(shown)} of {len(slugs)} thumbnails are on screen"
        assert host.wait(f"window.viewCount({json.dumps(THUMB_DRAWN)}) >= {len(shown)}", 20), \
            f"{_drawn(host)} drew of the {len(shown)} on screen"
        asked = host.calls("slide_preview")
        assert set(shown) <= set(asked), "a thumbnail on screen was never fetched"
        assert len(asked) < len(slugs), f"{len(asked)} previews fetched for {len(shown)} on screen"


@real_browser
def test_on_a_wide_screen_the_thumbnails_are_a_rail_beside_the_slide(tmp_path: Path) -> None:
    """From 1024 px the thumbnails are a rail 184 px wide down the left of the slide, as tall
    as the slide's column; from 1100 px the comments' tray is a column of 304 px on its
    right; the slide keeps its shape at no more than 1280 px wide.

    The rail scrolls on its own, so the thumbnails below its bottom edge are not fetched
    while every one in view draws, as in the row.
    """
    slugs = [f"slide{index:02d}" for index in range(20)]
    view, previews = _payloads(WIDE_BOX, slugs)
    with mounted(served(apps.DECK_VIEWER), tmp_path, answers=_answers(view, previews)) as host:
        host.set_width(1400)
        _started(host, view)
        host.settle(0.3)
        rail = _scroller(host, dom.THUMB)
        assert rail is not None, "the thumbnails do not scroll on their own"
        # The rail is the column the list of thumbnails scrolls in (its line and gap inside).
        strip, stage = rail["outer"], host.box(dom.STAGE)
        assert strip[2] <= stage[0], f"the strip {strip} is not left of the stage {stage}"
        assert abs((strip[2] - strip[0]) - 184) <= 2, f"the rail is {strip[2] - strip[0]:.0f} px wide"
        first, second = host.box(dom.thumb(slugs[0])), host.box(dom.thumb(slugs[1]))
        assert abs(first[0] - second[0]) < 1 and second[1] >= first[3], "the thumbnails are not stacked"
        tray = host.box(dom.TRAY)
        assert tray is not None and stage[2] <= tray[0], f"the tray {tray} is not right of the stage {stage}"
        assert abs((tray[2] - tray[0]) - 304) <= 2, f"the tray is {tray[2] - tray[0]:.0f} px wide"
        width, height = host.rect(dom.STAGE)
        assert width <= 1280, f"the stage is {width:.0f} px wide"
        assert abs(height - width / WIDE_RATIO) < 1, "the stage does not have the slide's shape"
        shown = host.thumbs_in_view()
        assert 0 < len(shown) < len(slugs), f"{len(shown)} of {len(slugs)} thumbnails are on screen"
        assert host.wait(f"window.viewCount({json.dumps(THUMB_DRAWN)}) >= {len(shown)}", 20), \
            f"{_drawn(host)} drew of the {len(shown)} on screen"
        asked = host.calls("slide_preview")
        assert set(shown) <= set(asked), "a thumbnail on screen was never fetched"
        assert len(asked) < len(slugs), f"{len(asked)} previews fetched for {len(shown)} on screen"
        assert not _clicks(host), "the rail needed a click"


@real_browser
@pytest.mark.parametrize("width", [1400, 770])
def test_the_strip_follows_the_slide_on_the_stage(tmp_path: Path, width: int) -> None:
    """Stepping through the deck with the arrows keeps the current slide's thumbnail in the
    strip's box: the wide rail shows about six beside the stage, and the thumbnail of the
    slide on the stage was left below its bottom edge. The row under a narrower stage scrolls
    sideways the same way."""
    slugs = [f"slide{index:02d}" for index in range(20)]
    view, previews = _payloads(WIDE_BOX, slugs)
    with mounted(served(apps.DECK_VIEWER), tmp_path, answers=_answers(view, previews)) as host:
        host.set_width(width)
        _started(host, view)
        host.settle(0.3)
        shown = host.thumbs_in_view()
        assert 0 < len(shown) < len(slugs), f"{len(shown)} of {len(slugs)} thumbnails are on screen"
        steps = len(shown) + 3
        for _ in range(steps):
            host.press("ArrowRight")
        current = json.dumps(f'{dom.THUMB}[aria-current="true"]')
        assert host.wait(f"window.viewAttr({current}, 'data-slide') === {json.dumps(slugs[steps])}"), \
            dom.stage_slug(host)
        host.settle(0.2)
        assert slugs[steps] in host.thumbs_in_view(), f"{slugs[steps]} is not in {host.thumbs_in_view()}"


@real_browser
def test_a_slide_made_while_the_view_is_open_appears_by_itself(tmp_path: Path) -> None:
    """The composers write the slides after the view was opened for the outline's review, so
    the view reads the deck again by itself: the Slides tab's name says how far the deck has
    got, a slide that was made draws its thumbnail and loses its "not built yet" mark (one the
    stage has not shown yet is marked as arriving), and the slide already on screen is not
    fetched a second time. Nothing here is pressed."""
    slugs = ["cover", "points", "third"]
    before, first = _payloads(WIDE_BOX, slugs, made=["cover"])
    after, previews = _payloads(WIDE_BOX, slugs)
    # deckSurface.slides.notBuilt / rebuilt: the mark on a thumbnail.
    not_built = json.dumps(f'{dom.THUMB} [role=img][aria-label="{dom.words("deckSurface.slides.notBuilt")}"]')
    arrived = json.dumps(f'{dom.THUMB} [role=img][aria-label="{dom.words("deckSurface.slides.rebuilt")}"]')
    with mounted(served(apps.DECK_VIEWER), tmp_path, answers=_answers(before, first)) as host:
        _started(host, before)
        assert host.wait(f"window.viewCount({json.dumps(THUMB_DRAWN)}) === 1", 15)
        # deckSurface.tabs.progress: "{name}, {done} of {total} slides"
        assert _slides_tab(host) == "Slides, 1 of 3 slides"
        assert host.count(json.loads(not_built)) == 2, "two slides are not built yet"
        host.answers(_answers(after, previews))
        assert host.wait(f"window.viewCount({json.dumps(THUMB_DRAWN)}) === {len(slugs)}", 20), \
            f"{_drawn(host)} of {len(slugs)} thumbnails drew without a reload"
        assert _slides_tab(host) == "Slides 3"
        assert host.count(json.loads(not_built)) == 0
        # The stage followed to a slide that arrived (design §3 rule 3): that one has been on
        # the stage since, and the other is the one marked as arriving.
        on_stage = dom.stage_slug(host)
        assert on_stage in {"points", "third"}, on_stage
        marked = json.loads(host.eval(
            f"JSON.stringify(Array.prototype.map.call(document.getElementById('frame').contentDocument"
            f".querySelectorAll({arrived}), function (n) {{"
            f" return n.closest({json.dumps(dom.THUMB)}).getAttribute('data-slide'); }}))"))
        assert marked == [slug for slug in ("points", "third") if slug != on_stage], marked
        assert sorted(host.calls("slide_preview")) == sorted(slugs), "one preview per slide, no more"
        assert _clicks(host) == []


@real_browser
def test_the_stage_moves_to_the_first_slide_that_has_something_to_show(tmp_path: Path) -> None:
    """Opened before any slide exists, the stage is on the first slide and says it is not
    built yet. The first slide to be made is not always that one; the stage goes to it. A
    slide the reader picks holds the stage for 3 s (followChange.FOLLOW_PAUSE_MS), and after
    that the stage goes on following what is made."""
    slugs = ["cover", "points", "third"]
    before, _ = _payloads(WIDE_BOX, slugs, made=[])
    after, previews = _payloads(WIDE_BOX, slugs, made=["points"])
    later, more = _payloads(WIDE_BOX, slugs, made=["points", "third"])
    current = json.dumps(f'{dom.THUMB}[aria-current="true"]')
    with mounted(served(apps.DECK_VIEWER), tmp_path, answers=_answers(before, {})) as host:
        host.tool_result({"structuredContent": {"deck_id": before["deck_id"], "tab": "slides"}})
        assert host.wait(f"window.viewAttr({current}, 'data-slide') === 'cover'"), dom.stage_slug(host)
        assert dom.shows(host, dom.words("deckSurface.slides.notBuilt"), dom.STAGE)
        host.answers(_answers(after, previews))
        assert host.wait(f"window.viewAttr({current}, 'data-slide') === 'points'", 20), dom.stage_slug(host)
        assert host.wait(f"window.viewCount({json.dumps(dom.DRAWN)}) > 0"), "the slide that was made is not drawn"
        # The reader picks the cover; 3 s later the next slide made still takes the stage.
        assert host.click(dom.thumb("cover"))
        assert dom.stage_slug(host) == "cover"
        host.settle(3.2)
        host.answers(_answers(later, more))
        assert host.wait(f"window.viewAttr({current}, 'data-slide') === 'third'", 20), dom.stage_slug(host)


@real_browser
def test_a_slide_made_again_is_drawn_again(tmp_path: Path) -> None:
    """The agent changes a slide the reader is looking at: the stage draws the new one by
    itself. Here the second build draws at another shape, which is how the two are told apart."""
    slugs = ["cover", "points"]
    view, previews = _payloads(WIDE_BOX, slugs, declare_size=True)
    again, redrawn = _payloads(SIXTEEN_NINE_BOX, slugs, declare_size=True, revision=200)
    with mounted(served(apps.DECK_VIEWER), tmp_path, answers=_answers(view, previews)) as host:
        _started(host, view)
        assert _drawn_box(host) == WIDE_BOX
        host.answers(_answers(again, redrawn))
        for _ in range(100):
            if _drawn_box(host) == SIXTEEN_NINE_BOX:
                break
            host.settle(0.2)
        assert _drawn_box(host) == SIXTEEN_NINE_BOX, "the slide on the stage is still the first build"
        assert host.calls("slide_preview").count("cover") == 2, "the slide on the stage is fetched once per build"
        assert not _clicks(host)


@real_browser
def test_the_view_goes_to_the_slides_when_the_first_one_is_made(tmp_path: Path) -> None:
    """Opened for the outline's review, the view is on the Outline tab when composing starts.
    The first slide takes it to the Slides tab, once; the tab says how far the deck has got,
    and a reader who went back to the outline is left there when the next slide arrives."""
    slugs = ["cover", "points", "third"]
    none, _ = _payloads(WIDE_BOX, slugs, made=[], declare_size=True)
    one, first = _payloads(WIDE_BOX, slugs, made=["cover"], declare_size=True)
    two, second = _payloads(WIDE_BOX, slugs, made=["cover", "points"], declare_size=True)
    slides_tab = json.dumps(dom.tab("slides"))
    with mounted(served(apps.DECK_VIEWER), tmp_path, answers=_answers(none, {})) as host:
        host.tool_result({"structuredContent": {"deck_id": none["deck_id"]}})
        assert host.wait(f"window.viewCount({json.dumps(dom.OUTLINE_ROW)}) === 3"), "the outline was not drawn"
        assert host.attr(dom.tab("outline"), "aria-selected") == "true"
        # deckSurface.tabs.progress: "{name}, {done} of {total} slides"
        assert _slides_tab(host) == "Slides, 0 of 3 slides"
        host.answers(_answers(one, first))
        assert host.wait(f"window.viewAttr({slides_tab}, 'aria-label') === 'Slides, 1 of 3 slides'", 20), _slides_tab(host)
        assert host.attr(dom.tab("slides"), "aria-selected") == "true", "the first slide did not open the Slides tab"
        assert host.wait(f"window.viewCount({json.dumps(dom.DRAWN)}) > 0"), "the first slide is not on the stage"
        dom.press_tab(host, "outline")
        host.answers(_answers(two, second))
        assert host.wait(f"window.viewAttr({slides_tab}, 'aria-label') === 'Slides, 2 of 3 slides'", 20), _slides_tab(host)
        assert host.attr(dom.tab("outline"), "aria-selected") == "true", "the reader was taken off the outline again"


@real_browser
def test_a_view_nobody_can_see_asks_for_nothing(tmp_path: Path) -> None:
    """Reading the deck again is a tool call. A view that has scrolled out of the conversation
    makes none, and reads at once when it is scrolled back to."""
    slugs = ["cover", "points"]
    view, previews = _payloads(WIDE_BOX, slugs)
    with mounted(served(apps.DECK_VIEWER), tmp_path, answers=_answers(view, previews)) as host:
        _started(host, view)
        assert host.wait('window.hostLog.filter(function (l) { return l === "tools/call deck"; }).length >= 2', 15), \
            "the view never read the deck again"
        host.eval("document.getElementById('frame').style.marginTop = '4000px'; 0")
        host.settle(1.0)
        asked = len(host.calls("deck"))
        host.settle(5.0)
        assert len(host.calls("deck")) == asked, "the view read the deck while it was out of sight"
        host.eval("document.getElementById('frame').style.marginTop = '0'; 0")
        assert host.wait(f'window.hostLog.filter(function (l) {{ return l === "tools/call deck"; }}).length > {asked}', 3), \
            "the view did not read the deck when it came back"


@real_browser
def test_on_a_wide_screen_the_outline_scrolls_inside_the_tab(tmp_path: Path) -> None:
    """From bridge.WIDE_MIN the outline is the Web UI's: the list of slides and the selected
    slide's detail side by side, each scrolling inside the tab's height, so a long outline
    does not make the page as tall as itself."""
    slugs = [f"slide{index:02d}" for index in range(30)]
    outline = "# Deck\n\n## Opening\n" + "".join(
        f"- [{slug}] The claim of {slug}\n  - body: What {slug} says.\n" for slug in slugs)
    view, previews = _payloads(WIDE_BOX, slugs, outline=outline)
    with mounted(served(apps.DECK_VIEWER), tmp_path, answers=_answers(view, previews)) as host:
        host.set_width(apps_wide_min() + 376)
        host.tool_result({"structuredContent": {"deck_id": view["deck_id"], "tab": "outline"}})
        assert host.wait(f"window.viewCount({json.dumps(dom.OUTLINE_ROW)}) === {len(slugs)}"), "the outline was not drawn"
        assert host.click(dom.outline_row(slugs[0]))
        shown = (f"Array.prototype.filter.call(document.getElementById('frame').contentDocument"
                 f".querySelectorAll({json.dumps(dom.OUTLINE_DETAIL)}),"
                 " function (e) { return e.getClientRects().length > 0; }).length === 1")
        assert host.wait(shown), "no slide's detail is shown"
        host.settle(0.4)
        tab = host.box(dom.panel("outline"))
        rows, detail = _scroller(host, dom.OUTLINE_ROW), _scroller(host, dom.OUTLINE_DETAIL)
        assert rows is not None and rows["scrolls"], "thirty slides do not scroll inside the list"
        assert detail is not None, "the detail does not scroll on its own"
        for name, box in (("list", rows["box"]), ("detail", detail["box"])):
            assert tab[1] - 1 <= box[1] and box[3] <= tab[3] + 1, f"the {name} {box} runs out of the tab {tab}"
        assert rows["box"][2] <= detail["box"][0] + 1, "the list and the detail are not side by side"
