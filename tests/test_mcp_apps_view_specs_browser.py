# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""The deck viewer's Brief and Outline tabs in a real browser: read, bounded, and edited.

Run by the browser job (``SDPM_TEST_BROWSER=1``). The host answers ``app_action`` with what
``deck.deck_view`` really returns, so these measure the view against the tool's own payload.

None of this can be seen without laying the view out:

- the brief is the document it is written as, not the file's own characters;
- a tab is as tall as this deck's slide and scrolls inside that, where the brief of a real
  deck used to make the view 2300 px tall;
- the writing that opens an outline folds away, so a slide is on screen when the tab opens;
- a line nobody edited goes back to the agent exactly as it was;
- one finding about eight slides is one line, and each of those slides is marked.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest
from mcp_app_host import FULLSCREEN_HEIGHT, mounted
from deck_viewer_answers import SIXTEEN_NINE_BOX, WIDE_BOX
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


def _on(host, view: dict, tab: str) -> None:
    """Hand the view its deck as a host does, opened on ``tab``."""
    host.tool_result({"structuredContent": {"deck_id": view["deck_id"], "tab": tab}})
    assert host.wait(f'window.viewAttr("#panel-{tab}","hidden") === null'), f"{tab} did not open"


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
    with mounted(apps.view_html(apps.DECK_VIEWER), tmp_path, answers=_answers(view, previews)) as host:
        host.set_width(width)
        _on(host, view, "slides")
        assert host.wait("window.viewCount('#stage iframe, #stage img') > 0"), "no slide was drawn"
        host.settle(0.4)
        slides_tall = host.frame_height()
        assert host.click(f'[role="tab"][data-tab="{tab}"]')
        host.settle(0.4)
        panel = "#brief-scroll" if tab == "brief" else "#outline"
        # What the reader sees: this tab is the height the Slides tab was.
        assert host.frame_height() == slides_tall, \
            f"the view is {host.frame_height()} px on {tab} against {slides_tall} px on Slides"
        assert host.scrolls(panel), f"the {tab} is not scrolling what it cannot show"
        assert host.box(panel)[3] <= host.frame_height(), f"the {tab} runs under the bottom of the view"
        assert host.overflow("body") == 0, "the view scrolls sideways"


@real_browser
@pytest.mark.parametrize("width", [300, 360, 480])
def test_each_tabs_own_bar_stays_inside_a_narrow_panel(tmp_path: Path, width) -> None:
    """Each tab now carries its own row of controls — the file's name, what is in it, the
    check, and the buttons — and the editor carries another. A row that runs off the side of
    the panel puts its last control where nothing can reach it, as the header once did."""
    view, previews = _specs()
    with mounted(apps.view_html(apps.DECK_VIEWER), tmp_path, answers=_answers(view, previews)) as host:
        host.set_width(width)
        _on(host, view, "brief")
        host.settle(0.3)
        assert host.overflow("#panel-brief .doc-bar") == 0, "the brief's own row runs off the side"
        assert host.overflow("body") == 0
        assert host.click('[role="tab"][data-tab="outline"]')
        assert host.wait('window.viewCount(".ol-slide") > 0')
        host.settle(0.3)
        assert host.overflow("#outline-view .doc-bar") == 0, "the outline's own row runs off the side"
        assert host.wait('window.viewAttr("#outline-edit","disabled") === null')
        assert host.click("#outline-edit")
        assert host.wait(f'window.viewCount(".card") === {len(SLUGS)}')
        host.settle(0.3)
        assert host.overflow("#outline-editor .doc-bar") == 0, "the editor's own row runs off the side"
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
    with mounted(apps.view_html(apps.DECK_VIEWER), tmp_path, answers=_answers(view, previews)) as host:
        _on(host, view, tab)
        host.settle(0.4)
        inline = host.frame_height()
        assert host.click("#fullscreen")
        assert host.wait('window.viewAttr("#app","data-full") === "true"'), "the view did not go full screen"
        host.settle(0.4)
        assert host.frame_height() == FULLSCREEN_HEIGHT, "the host did not size the frame itself"
        assert host.click("#fullscreen")
        assert host.wait('window.viewAttr("#app","data-full") === "false"')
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

    Read on the brief, which is long enough to reach the cap; the outline is the same `.doc`
    and takes the same rule, but this deck's outline is shorter than either cap.
    """
    tab = "brief"
    view, previews = _specs()
    with mounted(apps.view_html(apps.DECK_VIEWER), tmp_path, answers=_answers(view, previews)) as host:
        _on(host, view, tab)
        host.set_width(1500)   # a screen is wide: twice as wide as the 700 px the host gives it is tall
        assert host.click("#fullscreen")
        assert host.wait('window.viewAttr("#app","data-full") === "true"'), "the view did not go full screen"
        host.settle(0.4)
        assert host.frame_height() == FULLSCREEN_HEIGHT, "the host did not size the frame itself"
        over = host.content_height() - FULLSCREEN_HEIGHT
        assert over <= 0, f"the {tab} runs {over} px past the bottom of the screen"


@real_browser
def test_language_and_theme_are_one_settings_button(tmp_path: Path) -> None:
    """Both are settings, not things to reach for while reading a deck: two drop-downs in the
    header competed with the tabs and ran off the side of a narrow panel. One button opens
    them, and anywhere else closes it."""
    view, previews = _specs()
    with mounted(apps.view_html(apps.DECK_VIEWER), tmp_path, answers=_answers(view, previews)) as host:
        _on(host, view, "outline")
        host.settle(0.3)
        assert host.attr("#settings-panel", "hidden") is not None, "the settings are open to begin with"
        assert host.rect("#lang") is None or host.rect("#lang")[1] == 0, \
            "the language control is on screen before the settings are opened"
        assert host.click("#settings")
        assert host.wait('window.viewAttr("#settings-panel","hidden") === null')
        assert host.rect("#lang")[1] > 0 and host.rect("#theme")[1] > 0
        # The choice still works from in there.
        assert host.choose("#lang", "ja") == "ja"
        assert host.wait('window.viewAttr("html","lang") === "ja"')
        assert host.eval('JSON.stringify(window.viewText("#lang-label"))') == '"言語"'
        host.press("Escape")
        assert host.wait('window.viewAttr("#settings-panel","hidden") !== null'), "Escape did not close it"


@real_browser
@pytest.mark.parametrize("width", [300, 360, 480, 640])
def test_the_header_holds_four_icons_at_any_width(tmp_path: Path, width) -> None:
    """With the two drop-downs behind one button the row is icons only, so it fits without
    the controls wrapping among themselves."""
    view, previews = _specs()
    view["open"] = {"file": True, "folder": True}
    with mounted(apps.view_html(apps.DECK_VIEWER), tmp_path, answers=_answers(view, previews)) as host:
        host.set_width(width)
        _on(host, view, "outline")
        host.settle(0.4)
        assert host.overflow("header") == 0, "the header runs off the side of the panel"
        assert host.overflow("body") == 0, "the view scrolls sideways"
        assert host.rect("#settings")[0] > 0, "the settings button has no width"


@real_browser
def test_the_whole_document_opens_on_request(tmp_path: Path) -> None:
    """Bounded is the default, not the only state: the reader can have the whole brief, and
    then the frame grows to it, because that is a choice rather than what a tab does on its
    own."""
    view, previews = _specs()
    with mounted(apps.view_html(apps.DECK_VIEWER), tmp_path, answers=_answers(view, previews)) as host:
        _on(host, view, "brief")
        host.settle(0.3)
        bounded = host.rect("#brief-scroll")[1]
        assert host.click("#brief-open")
        assert host.wait('window.viewAttr("#app","data-doc-open") === "true"')
        host.settle(0.4)
        assert host.rect("#brief-scroll")[1] > bounded + 50, "opening it showed no more"
        assert host.attr("#brief-open", "aria-expanded") == "true"
        assert host.click("#brief-open")
        host.settle(0.4)
        assert abs(host.rect("#brief-scroll")[1] - bounded) < 1.5, "it did not fold back"


@real_browser
def test_a_slide_is_on_screen_when_the_outline_opens(tmp_path: Path) -> None:
    """The writing that opens an outline says how the deck was planned, and spelled out in
    full it filled the whole panel: on a real deck not one slide was on screen until the
    reader scrolled. The first line is the deck's title and the rest folds away."""
    view, previews = _specs()
    with mounted(apps.view_html(apps.DECK_VIEWER), tmp_path, answers=_answers(view, previews)) as host:
        _on(host, view, "outline")
        assert host.wait(f'window.viewCount(".ol-slide") === {len(SLUGS)}')
        host.settle(0.3)
        assert host.text(".ol-lead .ttl") == "AWS Context now that it is out"
        assert host.attr(".ol-lead-body", "hidden") is not None, "the opening paragraphs are spelled out"
        panel = host.rect("#outline")[1]
        first = host.eval(
            'JSON.parse(window.viewRect(".ol-slide")) && (function () {'
            ' var doc = document.getElementById("frame").contentDocument;'
            ' var box = doc.querySelector(".ol-slide").getBoundingClientRect();'
            ' var band = doc.getElementById("outline").getBoundingClientRect();'
            ' return box.bottom - band.top; })()')
        assert first < panel, f"the first slide sits {first:.0f} px into a {panel:.0f} px panel"
        assert host.click(".ol-more")
        assert host.wait('window.viewAttr(".ol-lead-body","hidden") === null'), "they would not open"


@real_browser
def test_one_finding_about_many_slides_is_one_line(tmp_path: Path) -> None:
    """check_specs says the same sentence once per slide. Eight of them, one line each, was a
    box taller than the outline it was about; the kind is said once and the slides it names
    are chips. The banner is closed while the outline passes, because then there is nothing
    to act on."""
    view, previews = _payloads(SIXTEEN_NINE_BOX, SLUGS, declare_size=True,
                               outline=OUTLINE.replace("  - body:", "  - BODY:"))
    warnings = [w for w in view["check"]["warnings"] if "missing" in w]
    assert view["check"]["ok"] and len(warnings) >= 3, warnings
    with mounted(apps.view_html(apps.DECK_VIEWER), tmp_path, answers=_answers(view, previews)) as host:
        _on(host, view, "outline")
        assert host.wait('window.viewAttr("#check-pill","hidden") === null'), "the check is not reported"
        assert host.attr("#check", "hidden") is not None, "a passing check opens its own detail"
        assert "warning" in (host.text("#check-pill") or "")
        assert host.click("#check-pill")
        assert host.wait('window.viewAttr("#check","hidden") === null')
        # One row per kind, not one per slide, and every slide named is a chip on its row.
        assert host.count(".ck-group") < len(view["check"]["warnings"])
        named = host.eval(
            'JSON.stringify(Array.prototype.map.call('
            'document.getElementById("frame").contentDocument'
            '.querySelectorAll(".ck-group .ck-slugs button"), function (b) { return b.textContent; }))')
        assert "cover" in named and "next" in named


@real_browser
def test_a_slide_the_check_names_is_marked_where_it_is_read_and_written(tmp_path: Path) -> None:
    """A finding that names a slide is marked on that slide's own row, and in the editor on
    the sub-item it says is missing — so it is answered where the writing happens and not
    only in the banner. Clicking the chip goes to the row."""
    view, previews = _specs()
    missing = [w for w in view["check"]["warnings"] if "slide cover missing" in w]
    assert missing, view["check"]["warnings"]
    with mounted(apps.view_html(apps.DECK_VIEWER), tmp_path, answers=_answers(view, previews)) as host:
        _on(host, view, "outline")
        assert host.wait(f'window.viewCount(".ol-slide") === {len(SLUGS)}')
        assert host.count('.ol-slide[data-slug="cover"] .warn-dot') == 1, "the row is not marked"
        assert host.count('.ol-slide[data-slug="points"] .warn-dot') == 0, \
            "a slide with every sub-item is marked too"
        assert host.click("#check-pill")
        assert host.click('.ck-slugs button')
        assert host.wait('window.viewCount(\'.ol-slide[data-found="true"]\') === 1')
        assert host.wait('window.viewAttr("#outline-edit","disabled") === null')
        assert host.click("#outline-edit")
        assert host.wait(f'window.viewCount(".card") === {len(SLUGS)}')
        asked = host.eval(
            'JSON.stringify(Array.prototype.map.call('
            'document.getElementById("frame").contentDocument'
            '.querySelectorAll(\'.card .addsub button[data-asked="true"]\'),'
            'function (b) { return b.textContent; }))')
        assert "+ body" in asked and "+ visual" in asked, asked


@real_browser
def test_an_untouched_outline_goes_back_byte_for_byte(tmp_path: Path) -> None:
    """The editor is fields now, not the file in a box, so it has to put the file back
    together. A line nobody edited keeps the line it came from: blank lines, the indent each
    sub-item is written with and the spacing of every slide line come back as they were, and
    the agent is never handed a diff of the whole file reformatted.
    """
    view, previews = _specs()
    with mounted(apps.view_html(apps.DECK_VIEWER), tmp_path, answers=_answers(view, previews)) as host:
        _on(host, view, "outline")
        assert host.wait('window.viewAttr("#outline-edit","disabled") === null')
        assert host.click("#outline-edit")
        assert host.wait(f'window.viewCount(".card") === {len(SLUGS)}'), "the slides are not fields"
        assert host.attr("#ed-dirty", "hidden") is not None, "opening the editor reads as an edit"
        # Sending it unchanged is refused before any call: there is no diff to send.
        assert host.click("#outline-send")
        host.settle(0.3)
        assert host.call_args("outline_edit") == [], "an unchanged outline was sent as an edit"
        assert "unchanged" in (host.text("#status") or "")
        # One field edited sends one changed line, and nothing else moves.
        host.type(".card .f.msg", "What this is, and why it is now")
        assert host.wait('window.viewAttr("#ed-dirty","hidden") === null'), "the edit is not counted"
        assert host.text("#ed-dirty") == "unsent +1 \u22121"
        assert host.click("#outline-send")
        assert host.wait('window.hostArgs.filter(function (a) '
                         '{ return a.action === "outline_edit"; }).length === 1')
        sent = host.call_args("outline_edit")[0]
        base = sent["base"].split("\n")
        text = sent["text"].split("\n")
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
    of fields were right — so this measures the fields rather than reading them.
    """
    view, previews = _specs()
    with mounted(apps.view_html(apps.DECK_VIEWER), tmp_path, answers=_answers(view, previews)) as host:
        _on(host, view, "outline")
        assert host.wait('window.viewAttr("#outline-edit","disabled") === null')
        assert host.click("#outline-edit")
        assert host.wait(f'window.viewCount(".card") === {len(SLUGS)}')
        host.settle(0.4)
        short = json.loads(host.eval(
            'JSON.stringify(Array.prototype.filter.call('
            'document.getElementById("frame").contentDocument.querySelectorAll("#ed-list textarea"),'
            'function (f) { return f.value.trim() !== "" &&'
            ' f.getBoundingClientRect().height < f.scrollHeight - 1; })'
            '.map(function (f) { return [f.getAttribute("aria-label"),'
            ' Math.round(f.getBoundingClientRect().height), f.scrollHeight]; }))'))
        assert short == [], f"fields shorter than their text: {short}"
        # And the fields are what the file says, each on its own line.
        assert host.value(".lead-card .f.ttl") == OUTLINE.split("\n")[0]
        assert host.value(".card .f.msg") == "What this is and why now"
        assert host.value('.card .f.sub-f') .startswith("One graph")


@real_browser
def test_a_deck_with_no_specs_yet_says_so(tmp_path: Path) -> None:
    """A deck whose specs are not written yet is the first thing the viewer is opened on."""
    view, previews = _payloads(WIDE_BOX, ["cover"])
    view["brief"] = None
    view["outline_text"] = None
    view["outline"] = []
    with mounted(apps.view_html(apps.DECK_VIEWER), tmp_path, answers=_answers(view, previews)) as host:
        _on(host, view, "brief")
        assert host.wait('window.viewText("#brief").indexOf("No brief yet") >= 0')
        assert host.click('[role="tab"][data-tab="outline"]')
        assert host.wait('window.viewText("#outline").indexOf("No outline yet") >= 0')
        assert host.attr("#outline-ok", "disabled") is not None, "it offers to accept an outline that is not there"
