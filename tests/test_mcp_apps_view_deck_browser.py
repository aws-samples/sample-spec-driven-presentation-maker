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
import re
from pathlib import Path

import pytest
from compose_fixture import compose_files
from mcp_app_host import mounted
from test_mcp_apps_deck import Fake

from sdpm.engine.html.browser import find_browser
from sdpm.tools import apps
from sdpm.tools.apps import deck

real_browser = pytest.mark.skipif(
    os.environ.get("SDPM_TEST_BROWSER") != "1",
    reason="real-browser check: set SDPM_TEST_BROWSER=1 with Chrome or Edge installed")

_ENV_BROWSER = os.environ.get("SDPM_BROWSER")

# 51409 × 27861 is a real template's slide box as LibreOffice writes it into a compose payload:
# 1.845 wide, what an 18,507,075 × 10,029,825 EMU template measures. 33867 × 19050 is the 16:9
# one the compose fixture ships. 1280 × 720 is the size the fake deck.json declares.
WIDE_BOX = "0 0 51409 27861"
SIXTEEN_NINE_BOX = "0 0 33867 19050"
WIDE_RATIO = 51409 / 27861
DECLARED_RATIO = 1280 / 720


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


def _deck_json(declare_size: bool) -> dict:
    out = {"template": "blank-dark", "fonts": {"fullwidth": "Noto Sans JP", "halfwidth": "Amazon Ember"},
           "defaultTextColor": "#A1B2C3"}
    if declare_size:
        out["slideSize"] = {"width": 1280, "height": 720, "ptPerPx": 0.75}
    return out


def _payloads(view_box: str, slugs: list[str], *, declare_size: bool = False,
              outline: str | None = None, brief: str = "Brief line\n",
              made: list[str] | None = None, revision: int = 100) -> tuple[dict, dict]:
    """``(deck payload, preview payload per slug)`` for a deck of ``slugs`` drawn at ``view_box``.

    ``outline`` and ``brief`` are the deck's own specs where a test needs particular writing
    in them; by default each slide is one line and the brief is one. ``made`` are the slides
    composed so far (all of them by default): the others are in the outline and nowhere else.
    ``revision`` numbers the build the slides came from: another one is the slides made again.
    """
    if outline is None:
        outline = "# Deck\n" + "".join(f"- [{slug}] Slide {slug}\n" for slug in slugs)
    fake = Fake(files={"deck.json": json.dumps(_deck_json(declare_size)),
                       "specs/brief.md": brief, "specs/outline.md": outline})
    made = slugs if made is None else made
    fake.built = set(made)
    fake.images = {}
    source = {name.rsplit("_", 1)[0]: data for name, data in compose_files().items()}
    for index, slug in enumerate(["defs", *slugs]):
        if slug != "defs" and slug not in made:
            continue
        payload = json.loads(source["defs" if slug == "defs" else "cover"])
        if "viewBox" in payload:
            payload["viewBox"] = view_box
        stamp = f"decks/d1/compose/{slug}_{revision + index}.json"
        fake.compose[slug] = stamp
        fake.compose_data[stamp] = json.dumps(payload).encode("utf-8")
    access = fake.access()
    return deck.deck_view("d1", access), {slug: deck.slide_preview("d1", slug, access) for slug in made}


def _answers(view: dict, previews: dict) -> dict:
    return {"deck": view, **{f"slide_preview:{slug}": p for slug, p in previews.items()}}


def _started(host, view: dict) -> None:
    """Hand the view its deck the way a host does, and wait for the first slide to be drawn."""
    host.tool_result({"structuredContent": {"deck_id": view["deck_id"], "tab": "slides"}})
    assert host.wait("window.viewCount('#stage iframe, #stage img') > 0"), "no slide was drawn"


def _drawn_box(host) -> str | None:
    """The viewBox of the SVG on the stage: what shape the slide's box has to match.

    The view sandboxes the slide's frame, so it has no document to read here; the SVG it was
    given to draw is read off the frame's srcdoc instead.
    """
    doc = host.attr("#stage iframe", "srcdoc") or ""
    found = re.search(r'viewBox="([^"]+)"', doc)
    return found.group(1) if found else None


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
    with mounted(apps.view_html(apps.DECK_VIEWER), tmp_path, answers=_answers(view, previews)) as host:
        _started(host, view)
        assert _drawn_box(host) == view_box
        width, height = host.rect("#stage")
        band = height - width / ratio
        assert abs(band) < 1, f"{band:.1f} px of the view's own background above and below the slide"


@real_browser
def test_a_deck_that_declares_no_size_is_not_drawn_as_16_9(tmp_path: Path) -> None:
    """The band above would also come out at 0 if the view ignored the shape and the deck were
    16:9 anyway. This pins that the wide deck is drawn wide: at this width a 16:9 box is 19 px
    taller, so the two cannot be confused."""
    view, previews = _payloads(WIDE_BOX, ["cover"])
    assert view["slide_shape"] == [1920, round(1920 / WIDE_RATIO)]
    with mounted(apps.view_html(apps.DECK_VIEWER), tmp_path, answers=_answers(view, previews)) as host:
        _started(host, view)
        width, height = host.rect("#stage")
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
    with mounted(apps.view_html(apps.DECK_VIEWER), tmp_path, answers=_answers(view, previews)) as host:
        host.set_width(width)
        _started(host, view)
        host.settle(0.3)
        assert host.overflow("header") == 0, "the header runs off the side of the panel"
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
    with mounted(apps.view_html(apps.DECK_VIEWER), tmp_path, answers=_answers(view, previews)) as host:
        _started(host, view)
        host.settle(0.3)
        inline = host.frame_height()
        assert host.click("#fullscreen")
        assert host.wait('window.viewAttr("#app","data-full") === "true"'), "the view did not go full screen"
        host.context(displayMode="inline")
        assert host.wait('window.viewAttr("#app","data-full") === "false"'), \
            "the view kept the mode it had asked for"
        assert host.wait(f"window.frameHeight() <= {inline + 40}"), \
            f"frame {host.frame_height()} px against {inline} px inline before"
        assert host.attr("#fullscreen", "aria-label") == "Full screen"


@real_browser
def test_the_arrow_keys_only_move_a_slide_on_the_slides_tab(tmp_path: Path) -> None:
    """On Brief or Outline the arrows would move a slide nobody can see, and fetch its preview:
    a tool call for a change with nothing on screen to show it."""
    view, previews = _payloads(WIDE_BOX, ["cover", "points"])
    with mounted(apps.view_html(apps.DECK_VIEWER), tmp_path, answers=_answers(view, previews)) as host:
        _started(host, view)
        assert host.wait('window.viewCount(".thumb") === 2')
        asked = len(host.calls("slide_preview"))
        assert host.click('[role="tab"][data-tab="outline"]')
        host.press("ArrowRight")
        host.press("ArrowRight")
        host.settle(0.4)
        assert len(host.calls("slide_preview")) == asked, "an arrow key on Outline fetched a preview"
        assert host.click('[role="tab"][data-tab="slides"]')
        host.press("ArrowRight")
        assert host.wait('window.viewText("#stage-n") === "2 / 2"'), host.eval('window.viewText("#stage-n")')


@real_browser
def test_every_thumbnail_the_strip_shows_draws_itself(tmp_path: Path) -> None:
    """Opening the strip draws every thumbnail in it, with no click on any slide.

    A thumbnail used to stay empty until its slide had been selected once, so the strip only
    filled in as the slides were clicked through.
    """
    slugs = ["cover", "points", "third"]
    view, previews = _payloads(WIDE_BOX, slugs)
    with mounted(apps.view_html(apps.DECK_VIEWER), tmp_path, answers=_answers(view, previews)) as host:
        _started(host, view)
        assert host.click("#strip-toggle")
        assert host.wait(f"window.viewCount('.thumb .shot iframe') === {len(slugs)}", 15), \
            f"{host.count('.thumb .shot iframe')} of {len(slugs)} thumbnails drew"
        assert sorted(host.calls("slide_preview")) == sorted(slugs), "one preview per slide, no more"
        assert [line for line in host.log() if line.startswith("click")] == ["click Show"]


@real_browser
def test_a_slide_the_strip_never_showed_costs_nothing(tmp_path: Path) -> None:
    """A preview is a tool call, so the strip asks only for the thumbnails it is showing.

    This deck has more slides than fit across the strip, so the ones beyond its right edge are
    never fetched, while every one on screen draws.
    """
    slugs = [f"slide{index:02d}" for index in range(20)]
    view, previews = _payloads(WIDE_BOX, slugs)
    with mounted(apps.view_html(apps.DECK_VIEWER), tmp_path, answers=_answers(view, previews)) as host:
        _started(host, view)
        assert host.click("#strip-toggle")
        shown = host.thumbs_in_view()
        assert 0 < len(shown) < len(slugs), f"{len(shown)} of {len(slugs)} thumbnails are on screen"
        assert host.wait(f"window.viewCount('.thumb .shot iframe') >= {len(shown)}", 20), \
            f"{host.count('.thumb .shot iframe')} drew of the {len(shown)} on screen"
        asked = host.calls("slide_preview")
        assert set(shown) <= set(asked), "a thumbnail on screen was never fetched"
        assert len(asked) < len(slugs), f"{len(asked)} previews fetched for {len(shown)} on screen"


@real_browser
def test_on_a_wide_screen_the_thumbnails_are_a_rail_beside_the_slide(tmp_path: Path) -> None:
    """At 1400 px the view is a page: the thumbnails are a rail down the left of the slide, as
    tall as the slide's column and open with no click, and the slide keeps its shape at no
    more than 1280 px wide. Under a slide that wide, a row of thumbnails was a strip 112 px
    tall below 650 px of slide, folded to one line until the reader opened it.

    The rail scrolls on its own, so the thumbnails below its bottom edge are not fetched
    while every one in view draws, as in the row.
    """
    slugs = [f"slide{index:02d}" for index in range(20)]
    view, previews = _payloads(WIDE_BOX, slugs)
    with mounted(apps.view_html(apps.DECK_VIEWER), tmp_path, answers=_answers(view, previews)) as host:
        host.set_width(1400)
        _started(host, view)
        assert host.wait('window.viewAttr("#app","data-layout") === "wide"')
        host.settle(0.3)
        strip, stage, column = host.box("#strip"), host.box("#stage"), host.box("#slides")
        assert strip[2] <= stage[0], f"the strip {strip} is not left of the stage {stage}"
        assert abs((strip[3] - strip[1]) - (column[3] - column[1])) <= 3, \
            f"strip {strip[3] - strip[1]:.0f} px tall against the stage column's {column[3] - column[1]:.0f}"
        first, second = host.box(".thumb:nth-child(1)"), host.box(".thumb:nth-child(2)")
        assert abs(first[0] - second[0]) < 1 and second[1] >= first[3], "the thumbnails are not stacked"
        width, height = host.rect("#stage")
        assert width <= 1280, f"the stage is {width:.0f} px wide"
        assert abs(height - width / WIDE_RATIO) < 1, "the stage does not have the slide's shape"
        shown = host.thumbs_in_view()
        assert 0 < len(shown) < len(slugs), f"{len(shown)} of {len(slugs)} thumbnails are on screen"
        assert host.wait(f"window.viewCount('.thumb .shot iframe') >= {len(shown)}", 20), \
            f"{host.count('.thumb .shot iframe')} drew of the {len(shown)} on screen"
        asked = host.calls("slide_preview")
        assert set(shown) <= set(asked), "a thumbnail on screen was never fetched"
        assert len(asked) < len(slugs), f"{len(asked)} previews fetched for {len(shown)} on screen"
        assert not [line for line in host.log() if line.startswith("click")], "the rail needed a click"


@real_browser
@pytest.mark.parametrize("width", [1400, 770])
def test_the_strip_follows_the_slide_on_the_stage(tmp_path: Path, width: int) -> None:
    """Stepping through the deck with the arrows keeps the current slide's thumbnail in the
    strip's box: the wide rail shows about six beside the stage, and the thumbnail of the
    slide on the stage was left below its bottom edge. The row under a narrower stage scrolls
    sideways the same way."""
    slugs = [f"slide{index:02d}" for index in range(20)]
    view, previews = _payloads(WIDE_BOX, slugs)
    with mounted(apps.view_html(apps.DECK_VIEWER), tmp_path, answers=_answers(view, previews)) as host:
        host.set_width(width)
        _started(host, view)
        if width < apps_wide_min():
            assert host.click("#strip-toggle")
        host.settle(0.3)
        shown = host.thumbs_in_view()
        assert 0 < len(shown) < len(slugs), f"{len(shown)} of {len(slugs)} thumbnails are on screen"
        steps = len(shown) + 3
        for _ in range(steps):
            host.press("ArrowRight")
        assert host.wait(f'window.viewText("#stage-n") === "{steps + 1} / {len(slugs)}"'), \
            host.eval('window.viewText("#stage-n")')
        host.settle(0.2)
        assert slugs[steps] in host.thumbs_in_view(), f"{slugs[steps]} is not in {host.thumbs_in_view()}"


@real_browser
def test_a_slide_made_while_the_view_is_open_appears_by_itself(tmp_path: Path) -> None:
    """The composers write the slides after the view was opened for the outline's review, so
    the view reads the deck again by itself: the count says how far the deck has got, a slide
    that was made draws its thumbnail and loses "not composed yet" in the outline, and the
    slide already on screen is not fetched a second time. Nothing here is pressed but the
    strip's own toggle."""
    slugs = ["cover", "points", "third"]
    before, first = _payloads(WIDE_BOX, slugs, made=["cover"])
    after, previews = _payloads(WIDE_BOX, slugs)
    with mounted(apps.view_html(apps.DECK_VIEWER), tmp_path, answers=_answers(before, first)) as host:
        _started(host, before)
        assert host.click("#strip-toggle")
        assert host.wait("window.viewCount('.thumb .shot iframe') === 1", 15)
        assert host.text("#strip-count") == "1 of 3 slides"
        assert host.count(".ol-slide .state") == 2, "two slides are not composed yet"
        host.answers(_answers(after, previews))
        assert host.wait(f"window.viewCount('.thumb .shot iframe') === {len(slugs)}", 20), \
            f"{host.count('.thumb .shot iframe')} of {len(slugs)} thumbnails drew without a reload"
        assert host.text("#strip-count") == "3 slides"
        assert host.count(".ol-slide .state") == 0
        assert host.count('.thumb[data-arrived="true"]') == 2, "the two that arrived are marked as arriving"
        assert sorted(host.calls("slide_preview")) == sorted(slugs), "one preview per slide, no more"
        assert [line for line in host.log() if line.startswith("click")] == ["click Show"]


@real_browser
def test_the_stage_moves_to_the_first_slide_that_has_something_to_show(tmp_path: Path) -> None:
    """Opened before any slide exists, the stage is on the first slide and says it is not
    composed yet. The first slide to be made is not always that one; the stage goes to it,
    unless the reader has picked a slide themselves."""
    slugs = ["cover", "points", "third"]
    before, _ = _payloads(WIDE_BOX, slugs, made=[])
    after, previews = _payloads(WIDE_BOX, slugs, made=["points"])
    with mounted(apps.view_html(apps.DECK_VIEWER), tmp_path, answers=_answers(before, {})) as host:
        host.tool_result({"structuredContent": {"deck_id": before["deck_id"], "tab": "slides"}})
        assert host.wait('window.viewText("#stage-n") === "1 / 3"')
        host.answers(_answers(after, previews))
        assert host.wait('window.viewText("#stage-n") === "2 / 3"', 20), host.text("#stage-n")
        assert host.wait("window.viewCount('#stage iframe, #stage img') > 0"), "the slide that was made is not drawn"


@real_browser
def test_a_slide_made_again_is_drawn_again(tmp_path: Path) -> None:
    """The agent changes a slide the reader is looking at: the stage draws the new one by
    itself. Here the second build draws at another shape, which is how the two are told apart."""
    slugs = ["cover", "points"]
    view, previews = _payloads(WIDE_BOX, slugs, declare_size=True)
    again, redrawn = _payloads(SIXTEEN_NINE_BOX, slugs, declare_size=True, revision=200)
    with mounted(apps.view_html(apps.DECK_VIEWER), tmp_path, answers=_answers(view, previews)) as host:
        _started(host, view)
        assert _drawn_box(host) == WIDE_BOX
        host.answers(_answers(again, redrawn))
        for _ in range(100):
            if _drawn_box(host) == SIXTEEN_NINE_BOX:
                break
            host.settle(0.2)
        assert _drawn_box(host) == SIXTEEN_NINE_BOX, "the slide on the stage is still the first build"
        assert host.calls("slide_preview").count("cover") == 2, "the slide on the stage is fetched once per build"
        assert not [line for line in host.log() if line.startswith("click")]


@real_browser
def test_the_view_goes_to_the_slides_when_the_first_one_is_made(tmp_path: Path) -> None:
    """Opened for the outline's review, the view is on the Outline tab when composing starts.
    The first slide takes it to the Slides tab, once; the tab says how far the deck has got,
    and a reader who went back to the outline is left there when the next slide arrives."""
    slugs = ["cover", "points", "third"]
    none, _ = _payloads(WIDE_BOX, slugs, made=[], declare_size=True)
    one, first = _payloads(WIDE_BOX, slugs, made=["cover"], declare_size=True)
    two, second = _payloads(WIDE_BOX, slugs, made=["cover", "points"], declare_size=True)
    with mounted(apps.view_html(apps.DECK_VIEWER), tmp_path, answers=_answers(none, {})) as host:
        host.tool_result({"structuredContent": {"deck_id": none["deck_id"]}})
        assert host.wait("window.viewCount('.ol-slide') === 3"), "the outline was not drawn"
        assert host.attr("#tab-outline", "aria-selected") == "true"
        assert host.text("#slides-so-far") == ""
        host.answers(_answers(one, first))
        assert host.wait('window.viewText("#slides-so-far") === "1/3"', 20), host.text("#slides-so-far")
        assert host.attr("#tab-slides", "aria-selected") == "true", "the first slide did not open the Slides tab"
        assert host.wait("window.viewCount('#stage iframe, #stage img') > 0"), "the first slide is not on the stage"
        assert host.click("#tab-outline")
        host.answers(_answers(two, second))
        assert host.wait('window.viewText("#slides-so-far") === "2/3"', 20), host.text("#slides-so-far")
        assert host.attr("#tab-outline", "aria-selected") == "true", "the reader was taken off the outline again"


@real_browser
def test_a_view_nobody_can_see_asks_for_nothing(tmp_path: Path) -> None:
    """Reading the deck again is a tool call. A view that has scrolled out of the conversation
    makes none, and reads at once when it is scrolled back to."""
    slugs = ["cover", "points"]
    view, previews = _payloads(WIDE_BOX, slugs)
    with mounted(apps.view_html(apps.DECK_VIEWER), tmp_path, answers=_answers(view, previews)) as host:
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
def test_on_a_wide_screen_the_outline_is_a_storyboard(tmp_path: Path) -> None:
    """From bridge.WIDE_MIN the outline is drawn as the Web UI draws it: a chapter is a numbered
    heading, and a slide is a card with its body, visual and evidence written out, so a
    reviewer reads the whole outline without opening anything, and nothing scrolls inside it.
    Narrower it is the list it was, with a chip per sub-item."""
    outline = ("# Deck\n\n## Opening\n- [cover] The claim of the cover\n  - body: What the cover says.\n"
               "  - visual: One icon.\n  - evidence: The article.\n"
               "## Middle\n- [points] Three points\n  - body: The three.\n")
    view, previews = _payloads(WIDE_BOX, ["cover", "points"], outline=outline)
    with mounted(apps.view_html(apps.DECK_VIEWER), tmp_path, answers=_answers(view, previews)) as host:
        host.set_width(apps_wide_min() + 376)
        host.tool_result({"structuredContent": {"deck_id": view["deck_id"]}})
        assert host.wait("window.viewCount('.ol-slide') === 2"), "the outline was not drawn"
        assert host.style(".ol-full", "display") == "block"
        assert host.style(".ol-slide .chips", "display") == "none"
        assert host.text(".ol-sec .no") == "01"
        assert host.text(".ol-full .body") == "What the cover says."
        assert host.text(".ol-foot dd") == "One icon."
        assert not host.scrolls("#outline"), "the outline scrolls inside the page"
        host.set_width(770)
        host.settle(0.6)
        assert host.style(".ol-full", "display") == "none"
        assert host.style(".ol-slide .chips", "display") == "flex"
        assert host.style(".ol-sec .no", "display") == "none"


@real_browser
def test_drawing_a_mark_goes_to_the_field_its_comment_is_written_in(tmp_path: Path) -> None:
    """A comment is written under the slide, and under a wide screen's slide that is below what
    the window shows: a mark was drawn and nothing seemed to follow. After the drag the caret
    is in the mark's field, and the page has scrolled the field into the window, also though
    the frame only becomes tall enough for it once the host has applied the view's new size."""
    view, previews = _payloads(SIXTEEN_NINE_BOX, ["cover", "points"], declare_size=True)
    with mounted(apps.view_html(apps.DECK_VIEWER), tmp_path, answers=_answers(view, previews),
                 window=(1400, 800)) as host:
        _started(host, view)
        left, top, right, bottom = host.page_box("#stage")
        assert bottom > 700, "the slide does not reach the bottom of the window: this measures nothing"
        assert host.click("#mark-tool")
        host.drag((left + (right - left) * 0.3, top + (bottom - top) * 0.3),
                  (left + (right - left) * 0.6, top + (bottom - top) * 0.6))
        assert host.wait("window.viewCount('#comments input') === 1"), "no mark was drawn"
        doc = "document.getElementById('frame').contentDocument"
        assert host.eval(f"{doc}.activeElement === {doc}.querySelector('#comments input')"), \
            "the caret is not in the comment's field"
        host.settle(1.5)
        _, field_top, _, field_bottom = host.page_box("#comments input")
        assert 0 <= field_top and field_bottom <= host.eval("innerHeight"), \
            f"the field is at {field_top:.0f}..{field_bottom:.0f} of a window {host.eval('innerHeight')} tall"


def apps_wide_min() -> int:
    """bridge.WIDE_MIN, read from the file: the width from which the strip is a rail."""
    found = re.search(r"bridge\.WIDE_MIN = (\d+);", (Path(apps.__file__).parent / "views" / "bridge.js").read_text())
    assert found
    return int(found.group(1))
