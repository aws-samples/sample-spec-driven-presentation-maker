# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""The generated deck viewer (``make views``; served with ``SDPM_DECK_VIEWER=surface``) with
the deck surface in it, in a host page: the four tabs at one height, a comment drawn and sent,
the outline edited and saved, folding, full screen, the Art direction tab in a frame with a
ceiling, and the sample slides in one column in full screen (design §10.2, §6.8, §6.11).

Selectors come from ``deck_surface_dom`` (the DOM contract of design §10.3); a button is found
by its role and its name. Every test ends with no CSP refusal, no error and no console error
in the view (``watch=True``).
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import deck_surface_dom as dom
import pytest
from deck_viewer_answers import block_answers as _block_answers
from mcp_app_host import FULLSCREEN_HEIGHT, mounted
from test_mcp_apps_deck import Fake
from test_mcp_apps_view_art_browser import _style

from sdpm.engine.html.browser import find_browser
from sdpm.tools import apps
from sdpm.tools.apps import deck

pytestmark = pytest.mark.skipif(
    os.environ.get("SDPM_TEST_BROWSER") != "1",
    reason="real-browser check: set SDPM_TEST_BROWSER=1 with Chrome or Edge installed")

_ENV_BROWSER = os.environ.get("SDPM_BROWSER")
DOC = "document.getElementById('frame').contentDocument"
#: What the server answers a review with: the id, and the message the view puts in the chat.
REVIEW = {"id": "r-1", "message": "Read reviews/r-1.json and apply the comments."}
#: The widest a sample slide is in full screen (design §6.11: a column of at most 896 px, less the numbers).
SAMPLE_MAX = 846


@pytest.fixture(autouse=True)
def use_browser(monkeypatch):
    """Undo conftest's SDPM_BROWSER=none. Fails (not skips) without a browser."""
    if _ENV_BROWSER:
        monkeypatch.setenv("SDPM_BROWSER", _ENV_BROWSER)
    else:
        monkeypatch.delenv("SDPM_BROWSER", raising=False)
    if os.environ.get("SDPM_TEST_BROWSER") == "1" and find_browser() is None:
        pytest.fail("SDPM_TEST_BROWSER=1 but no Chrome or Edge found (set SDPM_BROWSER to its path)")


def surface_answers() -> dict:
    """The blocks tests' deck of four slides, with an art direction of six sample slides, the
    templates, and the server's answers to a review and a saved outline."""
    answers = _block_answers()
    fake = Fake(files={deck.ART_DIRECTION: _style(6)})
    answers["deck"] = {**answers["deck"], "art_direction": fake.art_stamp("d1")}
    answers["art_direction"] = deck.art_direction("d1", fake.access())
    answers["templates"] = {"templates": [{"name": "sample", "description": "The sample template", "source": "builtin"}]}
    answers["styles"] = {"styles": []}
    answers["submit_review"] = REVIEW
    answers["save_outline"] = {"bytes": 1, "replaced": False}
    return answers


def _view() -> str:
    return apps.view_html(apps.DECK_VIEWER, built=True)


# --- reading and using the view by role and name ----------------------------------------------


def _press(host, name: str, scope: str = dom.ROOT, among: str = "button") -> bool:
    """Press the first of ``among`` inside ``scope`` whose accessible name (its aria-label, or
    its words) starts with ``name`` (a key hint may follow the words); False when there is
    none, or it is disabled."""
    return host.eval(
        "(function(){var s=" + DOC + f".querySelector({json.dumps(scope)});if(!s)return false;"
        f"var b=Array.prototype.find.call(s.querySelectorAll({json.dumps(among)}),function(n){{"
        f"return (n.getAttribute('aria-label')||n.textContent).trim().indexOf({json.dumps(name)})===0}});"
        "if(!b||b.disabled)return false;b.click();return true})()")


def _shown(host, selector: str) -> bool:
    """Whether the element is drawn and visible: laid out, and not hidden from sight."""
    return host.eval(
        "(function(){var n=" + DOC + f".querySelector({json.dumps(selector)});"
        "if(!n||!n.getClientRects().length)return false;"
        "return getComputedStyle(n).visibility==='visible'})()")


def _start(host, answers: dict, tab: str = "slides", width: int | None = 770) -> None:
    """Hand the view its deck on ``tab`` and wait for the first slide on the stage."""
    host.set_width(width)
    host.settle(0.3)
    host.tool_result({"structuredContent": {"deck_id": answers["deck"]["deck_id"], "tab": tab}})
    assert host.wait(f"window.viewCount({json.dumps(dom.root_in('ready'))}) === 1"), host.log()
    assert host.wait(f"window.viewCount({json.dumps(dom.STAGE + ' img, ' + dom.STAGE + ' svg')}) > 0"), host.log()
    host.settle(0.5)


def _selected(host) -> str | None:
    return host.eval(
        "(function(){var t=" + DOC + f".querySelector({json.dumps(dom.TAB + '[aria-selected=true]')});"
        "return t?t.dataset.tab:null})()")


def _open_tab(host, name: str) -> None:
    assert host.click(dom.tab(name)), host.log()
    assert host.wait(f"{json.dumps(name)} === (function(){{var t={DOC}.querySelector("
                     f"{json.dumps(dom.TAB + '[aria-selected=true]')});return t&&t.dataset.tab}})()"), _selected(host)
    host.settle(0.5)


def _columns(host, selector: str) -> int:
    """How many columns the drawn elements ``selector`` names are laid out in: their distinct lefts."""
    return host.eval(
        "(function(){var s={};" + DOC + f".querySelectorAll({json.dumps(selector)}).forEach(function(n){{"
        "if(n.getClientRects().length)s[Math.round(n.getBoundingClientRect().left)]=1});"
        "return Object.keys(s).length})()")


def _widths(host, selector: str) -> list[float]:
    return json.loads(host.eval(
        "JSON.stringify(Array.prototype.map.call(" + DOC + f".querySelectorAll({json.dumps(selector)}),"
        "function(n){return n.getBoundingClientRect().width}))"))


# --- the steps, also used by the policy test ---------------------------------------------------


def visit_the_tabs(host) -> list[int]:
    """Open each tab in turn; return the frame's height on each."""
    heights = []
    for name in ("brief", "artDirection", "outline", "slides"):
        _open_tab(host, name)
        assert _shown(host, dom.panel(name)), name
        heights.append(host.frame_height())
    return heights


def send_a_comment(host, words: str = "Make the title larger") -> dict:
    """Turn the comment tool on, draw a frame on the slide, write in its card, save it with
    Enter and send it from the tray; return the review the server was sent."""
    _open_tab(host, "slides")
    assert _press(host, "Comment", among="button[aria-pressed]"), host.log()
    left, top, right, bottom = host.page_box(dom.STAGE)
    host.drag((left + (right - left) * 0.2, top + (bottom - top) * 0.2), (left + (right - left) * 0.6, top + (bottom - top) * 0.5))
    assert host.wait(f"window.viewCount({json.dumps(dom.CARD + ' textarea')}) === 1"), host.log()
    assert host.wait(f"{DOC}.activeElement && {DOC}.activeElement.tagName === 'TEXTAREA'"), "the card's field has no focus"
    host.insert_text(words)
    host.type_key("Enter", 13)
    host.settle(0.4)
    asked = len(host.call_args("submit_review"))
    assert _press(host, "Request changes", scope=dom.TRAY), host.text(dom.TRAY)
    assert host.wait(f"window.hostArgs.filter(function(a){{return a.action==='submit_review'}}).length > {asked}"), host.log()
    assert host.wait(f"window.hostMessages.some(function(m){{return JSON.stringify(m).indexOf({json.dumps(REVIEW['message'])})>=0}})"), \
        host.messages()
    assert host.wait(f"({DOC}.querySelector({json.dumps(dom.TRAY)}).textContent || '').indexOf('Passed to the chat') >= 0"), \
        host.text(dom.TRAY)
    return host.call_args("submit_review")[-1]["review"]


def save_the_outline(host, slug: str = "gauge", added: str = " — edited") -> dict:
    """Edit a claim on its row, let the view read the deck again, then send the change; return
    what ``save_outline`` was called with."""
    _open_tab(host, "outline")
    row_button = dom.outline_row(slug) + " button"  # the row's own button comes first
    x1, y1, x2, y2 = host.page_box(row_button)
    host.click_at((x1 + x2) / 2, (y1 + y2) / 2)
    assert host.wait(f"{DOC}.activeElement && {DOC}.activeElement.matches({json.dumps(row_button)})"), "the row has no focus"
    host.settle(0.2)
    host.type_key("Enter", 13)
    # The claim's field opens on the row with the focus (the detail under the row has fields too).
    assert host.wait(f"{DOC}.activeElement && {DOC}.activeElement.tagName === 'TEXTAREA'"
                     f" && !!{DOC}.activeElement.closest({json.dumps(dom.outline_row(slug))})"), "the claim's field has no focus"
    host.eval(f"(function(){{var f={DOC}.activeElement;f.setSelectionRange(f.value.length,f.value.length)}})()")
    host.insert_text(added)
    host.type_key("Enter", 13)
    host.settle(0.3)
    # A reading of the deck between the edit and the send keeps the edit.
    reads = len(host.calls("deck"))
    assert host.click(dom.CHROME["reload"]), host.log()
    assert host.wait(f"window.hostLog.filter(function(l){{return l==='tools/call deck'}}).length > {reads}"), host.log()
    host.settle(0.5)
    assert added.strip() in (host.text(dom.outline_row(slug)) or ""), host.text(dom.outline_row(slug))
    asked = len(host.call_args("save_outline"))
    assert _press(host, "Send changes", scope=dom.panel("outline")), host.text(dom.panel("outline"))
    assert host.wait(f"window.hostArgs.filter(function(a){{return a.action==='save_outline'}}).length > {asked}"), host.log()
    assert host.wait("window.hostMessages.length > 0"), host.log()
    return host.call_args("save_outline")[-1]


def full_screen_and_back(host) -> float:
    """Go to full screen and back; return the root's height in full screen (the frame's,
    less the view's own padding around it)."""
    assert host.click(dom.CHROME["fullscreen"]), host.log()
    assert host.wait(f"window.viewCount({json.dumps(dom.ROOT + '[data-placement=fill]')}) === 1"), host.log()
    host.settle(0.5)
    height = host.rect(dom.ROOT)[1]
    assert host.click(dom.CHROME["fullscreen"]), host.log()
    assert host.wait(f"window.viewCount({json.dumps(dom.ROOT + '[data-placement=content]')}) === 1"), host.log()
    host.settle(0.4)
    return height


# --- the tests ---------------------------------------------------------------------------------


def test_the_four_tabs_show_their_panels_at_one_height(tmp_path: Path) -> None:
    answers = surface_answers()
    with mounted(_view(), tmp_path, answers=answers, watch=True) as host:
        _start(host, answers)
        assert _selected(host) == "slides"
        assert host.count(dom.TAB) == 4
        heights = visit_the_tabs(host)
        assert max(heights) - min(heights) <= 1, heights
        for name in ("brief", "artDirection", "outline"):
            assert not _shown(host, dom.panel(name)), f"{name} is shown under the Slides tab"
        assert host.view_problems() == []


def test_the_tool_results_tab_comes_first(tmp_path: Path) -> None:
    answers = surface_answers()
    with mounted(_view(), tmp_path, answers=answers, watch=True) as host:
        host.tool_result({"structuredContent": {"deck_id": answers["deck"]["deck_id"], "tab": "brief"}})
        assert host.wait(f"window.viewCount({json.dumps(dom.root_in('ready'))}) === 1"), host.log()
        assert _selected(host) == "brief"
        assert _shown(host, dom.panel("brief"))
        assert host.view_problems() == []


def test_a_comment_drawn_on_the_slide_is_sent_and_handed_to_the_chat(tmp_path: Path) -> None:
    answers = surface_answers()
    with mounted(_view(), tmp_path, answers=answers, watch=True) as host:
        _start(host, answers)
        review = send_a_comment(host)
        assert [c["text"] for c in review["comments"]] == ["Make the title larger"]
        comment = review["comments"][0]
        assert comment["slide"] == "cover"
        x, y, w, h = comment["rect"]
        assert 0 < x < 1920 and 0 < y < 1080 and w > 100 and h > 100, comment["rect"]
        assert host.view_problems() == []


def test_an_outline_edit_survives_a_reading_and_is_saved_then_told(tmp_path: Path) -> None:
    answers = surface_answers()
    with mounted(_view(), tmp_path, answers=answers, watch=True) as host:
        _start(host, answers)
        saved = save_the_outline(host)
        assert saved["base"] == answers["deck"]["outline_text"]
        assert "- [gauge] Slide gauge — edited" in saved["text"]
        assert saved["text"].replace(" — edited", "") == saved["base"]
        assert host.view_problems() == []


def test_folding_leaves_the_header_and_unfolding_brings_the_tab_back(tmp_path: Path) -> None:
    answers = surface_answers()
    with mounted(_view(), tmp_path, answers=answers, watch=True) as host:
        _start(host, answers)
        _open_tab(host, "outline")
        before = host.frame_height()
        assert host.click(dom.CHROME["fold"]), host.log()
        assert host.wait(f"window.viewCount({json.dumps(dom.ROOT + '[data-collapsed=true]')}) === 1"), host.log()
        host.settle(0.5)
        # Folded, the panels stay mounted in a hidden cell (B11: unfolding asks nothing again).
        assert not any(_shown(host, dom.panel(t)) for t in ("slides", "artDirection", "brief", "outline"))
        assert host.count(dom.TAB) == 4
        assert host.frame_height() < before / 2, (host.frame_height(), before)
        assert host.click(dom.CHROME["fold"]), host.log()
        assert host.wait(f"window.viewCount({json.dumps(dom.ROOT + '[data-collapsed=true]')}) === 0"), host.log()
        host.settle(0.5)
        assert _selected(host) == "outline"
        assert _shown(host, dom.panel("outline"))
        assert abs(host.frame_height() - before) <= 1, (host.frame_height(), before)
        assert host.view_problems() == []


def test_full_screen_fills_the_frame_and_comes_back_inline(tmp_path: Path) -> None:
    answers = surface_answers()
    with mounted(_view(), tmp_path, answers=answers, watch=True) as host:
        _start(host, answers)
        inline = host.frame_height()
        height = full_screen_and_back(host)
        assert FULLSCREEN_HEIGHT - 40 <= height <= FULLSCREEN_HEIGHT, height
        assert _selected(host) == "slides"
        host.settle(0.5)
        assert abs(host.frame_height() - inline) <= 1, (host.frame_height(), inline)
        assert host.view_problems() == []


def test_the_art_direction_tab_at_1030px_under_a_ceiling_settles(tmp_path: Path) -> None:
    """1030 px is between 1024 px (wide) and 1024 px plus a scrollbar: under a ceiling the wide
    layout overflows, and a layout read from the root's width would go back and forth (§6.8)."""
    answers = surface_answers()
    with mounted(_view(), tmp_path, answers=answers, window=(1200, 900), watch=True) as host:
        host.ceiling(600)
        _start(host, answers, width=1030)
        assert host.attr(dom.ROOT, "data-layout") == "wide"
        _open_tab(host, "artDirection")
        assert host.wait(f"window.viewCount({json.dumps(dom.panel('artDirection') + ' iframe')}) === 6"), host.log()
        host.settle(0.5)
        reported = len(host.sizes())
        host.settle(2.0)
        assert len(host.sizes()) - reported <= 3, host.sizes()[reported:]
        assert host.attr(dom.ROOT, "data-layout") == "wide"
        assert host.frame_height() <= 600
        assert host.view_problems() == []


def test_the_sample_slides_are_one_column_in_full_screen(tmp_path: Path) -> None:
    answers = surface_answers()
    with mounted(_view(), tmp_path, answers=answers, window=(1400, 900), watch=True) as host:
        _start(host, answers, width=None)
        _open_tab(host, "artDirection")
        samples = dom.panel("artDirection") + " iframe"
        assert host.wait(f"window.viewCount({json.dumps(samples)}) === 6"), host.log()
        assert _columns(host, samples) > 1, "inline, the samples are a grid"
        assert host.click(dom.CHROME["fullscreen"]), host.log()
        assert host.wait(f"window.viewCount({json.dumps(dom.ROOT + '[data-placement=fill]')}) === 1"), host.log()
        host.settle(0.6)
        assert _columns(host, samples) == 1
        widths = _widths(host, samples)
        assert len(widths) == 6 and all(0 < w <= SAMPLE_MAX + 0.5 for w in widths), widths
        assert host.view_problems() == []
