# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""The deck viewer runs a PPTX slide's HTML blocks over the slide, and marks a part of a
slide for a comment only while Comment is pressed.

A block is a frame the view sandboxes, so nothing here can read into one: each block of
these tests says what it holds (``mcp_app_host``'s ``frameSays``), and is operated with the
browser's own pointer and keys, which go where a reader's would.

What the host answers is what the viewer's own operations return (``deck.slide_preview``,
``deck.slide_blocks``) for a deck whose compose payloads carry the blocks' boxes.
"""

from __future__ import annotations

import copy
import json
import os
import zlib
from pathlib import Path

import deck_surface_dom as dom
import pytest
from mcp_app_host import mounted
from deck_viewer_answers import BLOCK_SLUGS as SLUGS
from deck_viewer_answers import BOX, SAYS_EVERY_MS, served
from deck_viewer_answers import block as _block
from deck_viewer_answers import block_answers as _answers

from sdpm.engine.html.browser import find_browser
from sdpm.tools import apps

pytestmark = pytest.mark.skipif(
    os.environ.get("SDPM_TEST_BROWSER") != "1" and find_browser() is None,
    reason="no Chrome or Edge on this machine (SDPM_TEST_BROWSER=1 makes this a failure)",
)

_ENV_BROWSER = os.environ.get("SDPM_BROWSER")

#: Virtual key codes of the keys these tests press.
ARROW_LEFT, ARROW_RIGHT = 37, 39
#: A block on the stage (``BlockFrames.tsx``: ``data-surface="frame"``, named ``<slug>/<n>``),
#: and the frame it runs in.
BLOCKS = dom.FRAME
BLOCK_DOCUMENT = f"{dom.FRAME} iframe"
MARKS = dom.MARK
SLIDES = dom.panel("slides")
#: What the line under the slide says where a host changed a block on its way, so the slide's
#: picture is shown (user decision, pr8-prep §6 item 1 (c)).
PREVIEW_LINE = {language: dom.words("deckSurface.slides.blocksChanged", language) for language in ("en", "ja")}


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


def _open(host, answers: dict, *, width: int = 770) -> None:
    """Hand the view its deck on the Slides tab and wait for the first slide (``cover``)."""
    host.set_width(width)
    host.settle(0.3)
    dom.started(host, answers["deck"]["deck_id"])
    host.settle(0.3)


def _go(host, slug: str) -> None:
    """Step to ``slug`` with the view's own keys and wait until it is the slide on the stage."""
    dom.go(host, slug, SLUGS)
    host.settle(0.3)


def _block_title(number: int) -> str:
    # deckSurface.slides.htmlBlockTitle: "HTML block {number}"
    return dom.words("deckSurface.slides.htmlBlockTitle").replace("{number}", str(number))


def _running(host, name: str) -> dict:
    """Wait for the block that calls itself ``name`` to speak, and return what it said."""
    said = host.frame_said(name)
    assert said is not None, f"block {name} never ran: {host.log()}"
    return said


def _stopped(host, name: str) -> bool:
    """No block is on the stage, and the one that called itself ``name`` says nothing more."""
    return host.count(BLOCKS) == 0 and host.frame_silent(name)


def _started_over(host, name: str, first: dict) -> dict:
    """Wait for another run of the block than the one that said ``first``; what it says."""
    again = host.frame_said(name, f"said.began !== {json.dumps(first['began'])}")
    assert again is not None, f"block {name} did not start over: {host.log()[-6:]}"
    return again


def _moved(host, name: str, test: str) -> dict:
    """Wait until the slider of the block ``name`` holds a value that passes ``test`` (as in
    ``>= 8``) and has come to rest there; what the block says then."""
    said = host.frame_said(name, f"Number(said.value) {test}")
    assert said is not None, f"the slider of {name} is at {host.frame_says(name)['value']}, not {test}"
    # The end of the drag may still be on its way to the block when the first value that
    # passes is heard: the value the slider rests at is the one two messages running agree on.
    for _ in range(10):
        after = host.frame_speaks(name)
        assert after is not None, f"block {name} stopped while its slider was moved"
        if after["value"] == said["value"]:
            return after
        said = after
    raise AssertionError(f"the slider of {name} never came to rest: {said['value']}")


def _asked(host) -> list[str]:
    return [line for line in host.log() if line.startswith("tools/call slide_blocks")]


def _slider(host, selector: str = BLOCKS) -> tuple[float, float, float, float]:
    """``(x at value 1, x at value 10, y, block's left edge)`` of the slider a test block draws."""
    left, top, right, bottom = host.page_box(selector)
    width, height = right - left, bottom - top
    return left + width * 0.1, left + width * 0.9, top + height * 0.45 + 8, left


def _slide_the_slider(host, selector: str = BLOCKS) -> None:
    """Drag the block's slider from where it starts (4 of 1 to 10) nearly to its end."""
    low, high, y, _ = _slider(host, selector)
    host.drag((low + (high - low) * 3 / 9, y), (low + (high - low) * 0.95, y))


def _centre(host, selector: str) -> tuple[float, float]:
    left, top, right, bottom = host.page_box(selector)
    return (left + right) / 2, (top + bottom) / 2


class TestABlockRunsOverTheSlide:
    def test_it_runs_in_a_frame_of_its_own_over_its_box(self, tmp_path: Path) -> None:
        answers = _answers()
        with mounted(served(apps.DECK_VIEWER), tmp_path, answers=answers) as host:
            _open(host, answers)
            _go(host, "gauge")
            said = _running(host, "gauge")
            assert said["value"] == "4"
            assert host.count(BLOCKS) == 1
            # Scripts and nothing else: with an origin of its own, a block reads neither the
            # view nor the host, opens no window and moves no page.
            assert host.attr(BLOCK_DOCUMENT, "sandbox") == "allow-scripts"
            assert host.attr(BLOCK_DOCUMENT, "referrerpolicy") == "no-referrer"
            assert host.attr(BLOCK_DOCUMENT, "title") == _block_title(1)
            assert host.attr(BLOCKS, "data-name") == "gauge/1"
            stage, block = host.box(dom.STAGE), host.box(BLOCKS)
            width, height = stage[2] - stage[0], stage[3] - stage[1]
            want = (stage[0] + BOX["x"] * width, stage[1] + BOX["y"] * height,
                    stage[0] + (BOX["x"] + BOX["width"]) * width, stage[1] + (BOX["y"] + BOX["height"]) * height)
            assert all(abs(a - b) <= 1 for a, b in zip(block, want)), f"the block is at {block}, its box at {want}"

    def test_two_blocks_are_each_over_their_own_box(self, tmp_path: Path) -> None:
        answers = _answers()
        with mounted(served(apps.DECK_VIEWER), tmp_path, answers=answers) as host:
            _open(host, answers)
            _go(host, "pair")
            _running(host, "left")
            _running(host, "right")
            assert host.count(BLOCKS) == 2
            first, second = host.box(dom.block_frame("pair/1")), host.box(dom.block_frame("pair/2"))
            assert first[2] < second[0], f"the first block {first} is not left of the second {second}"
            assert [host.attr(f'{dom.block_frame(f"pair/{n}")} iframe', "title") for n in (1, 2)] == \
                [_block_title(1), _block_title(2)]

    def test_a_slide_without_blocks_asks_for_no_documents(self, tmp_path: Path) -> None:
        """A block's document can be over a megabyte: only a slide that has one costs the call."""
        answers = _answers()
        with mounted(served(apps.DECK_VIEWER), tmp_path, answers=answers) as host:
            _open(host, answers)
            _go(host, "plain")
            host.settle(0.4)
            assert host.count(BLOCKS) == 0
            # cover and plain were shown, and gauge was stepped over on the way.
            assert set(_asked(host)) <= {"tools/call slide_blocks gauge"}, _asked(host)

    def test_the_view_is_no_taller_for_a_running_block(self, tmp_path: Path) -> None:
        answers = _answers()
        with mounted(served(apps.DECK_VIEWER), tmp_path, answers=answers) as host:
            _open(host, answers)
            host.settle(0.6)
            tall, said = host.frame_height(), len(host.sizes())
            _go(host, "gauge")
            _running(host, "gauge")
            host.settle(0.6)
            assert host.frame_height() == tall and host.sizes()[said:] == []
            assert not dom.shows(host, PREVIEW_LINE["en"], SLIDES)

    def test_the_reader_operates_it_with_the_pointer(self, tmp_path: Path) -> None:
        answers = _answers()
        with mounted(served(apps.DECK_VIEWER), tmp_path, answers=answers) as host:
            _open(host, answers)
            _go(host, "gauge")
            _running(host, "gauge")
            _slide_the_slider(host)
            _moved(host, "gauge", ">= 8")
            # The drag was the block's, not a mark on the slide.
            assert host.count(MARKS) == 0 and host.count(dom.CARD) == 0

    def test_only_the_slide_on_the_stage_runs_its_blocks(self, tmp_path: Path) -> None:
        """A thumbnail is the picture of its slide: fifteen of them are not fifteen running blocks."""
        answers = _answers()
        with mounted(served(apps.DECK_VIEWER), tmp_path, answers=answers) as host:
            _open(host, answers)
            drawn = f"{dom.THUMB} svg:not([aria-hidden])"
            assert host.wait(f"window.viewCount({json.dumps(drawn)}) >= {len(SLUGS) - 1}"), \
                f"the strip drew {host.count(drawn)} thumbnails"
            assert host.count(f"{dom.THUMB} {dom.FRAME}") == 0
            assert host.count(f"{dom.THUMB} iframe") == 0

    def test_a_document_the_build_wraps_runs_as_the_build_wrote_it(self, tmp_path: Path) -> None:
        """The engine's own document for a fragment: its policy, its runtime, ``stage`` and
        ``block`` in the script, and ``block.onShow`` at the start."""
        from sdpm.engine.interactive.document import build_document

        fragment = (
            '<div class="stage"><p>gauge</p><script>'
            "var shown = 0;"
            "block.onShow(function () { shown++; });"
            "setInterval(function () { top.postMessage({ said: 'built', shown: shown, still: block.still,"
            f" size: [block.width, block.height], stage: stage.className }}, '*'); }}, {SAYS_EVERY_MS});"
            "</script></div>"
        )
        theme = {"text": "#FFFFFF", "background": "#000000", **{f"accent{n}": "#FF9900" for n in range(1, 7)}}
        built = build_document(fragment, deck_dir=tmp_path, where="gauge", width=960, height=540, theme=theme)
        assert built.wrapped and "Content-Security-Policy" in built.html
        answers = _answers({"gauge": [(BOX, built.html)]})
        with mounted(served(apps.DECK_VIEWER), tmp_path, answers=answers) as host:
            _open(host, answers)
            _go(host, "gauge")
            said = host.frame_said("built", "said.shown >= 1")
            assert said is not None, f"block.onShow was never called: {host.frame_says('built')}"
            assert said["size"] == [960, 540] and said["stage"] == "stage"
            assert said["still"] is False, said


class TestWhereABlockStops:
    def test_it_stops_when_its_slide_leaves_the_stage_and_starts_over_on_return(self, tmp_path: Path) -> None:
        answers = _answers()
        with mounted(served(apps.DECK_VIEWER), tmp_path, answers=answers) as host:
            _open(host, answers)
            _go(host, "gauge")
            first = _running(host, "gauge")
            _slide_the_slider(host)
            _moved(host, "gauge", ">= 8")
            _go(host, "plain")
            assert _stopped(host, "gauge")
            _go(host, "gauge")
            again = _started_over(host, "gauge", first)
            assert again["value"] == "4", "the block came back in the state it was left in"

    def test_it_stops_as_its_slide_is_left_and_not_when_the_next_one_lands(self, tmp_path: Path) -> None:
        """The slide being left stays on the stage, dimmed, until the next one is here. Its
        block does not go on running under that."""
        answers = _answers()
        with mounted(served(apps.DECK_VIEWER), tmp_path, answers=answers) as host:
            # The strip reads every thumbnail in view from the start: plain's picture is kept
            # on its way for as long as this test looks at the stage.
            host.slow(8000, "slide_preview:plain")
            _open(host, answers)
            _go(host, "gauge")
            _running(host, "gauge")
            host.press("ArrowRight")  # plain, whose picture is not here yet
            host.settle(0.4)
            assert dom.stage_slug(host) == "plain"
            assert host.count(dom.BUSY) == 1, "the next slide is not on its way"
            assert host.count(f"{dom.STAGE} svg:not([aria-hidden])") == 1, \
                "the slide before is not kept while the next is on its way"
            assert host.count(BLOCKS) == 0, "the block of the slide being left is still on the stage"
            assert _stopped(host, "gauge")

    def test_documents_that_land_after_the_reader_moved_on_are_not_run(self, tmp_path: Path) -> None:
        answers = _answers()
        with mounted(served(apps.DECK_VIEWER), tmp_path, answers=answers) as host:
            _open(host, answers)
            _go(host, "pair")  # every slide has been drawn once, and the documents kept are pair's
            _running(host, "left")
            host.slow(500)
            host.press("ArrowLeft")  # plain
            host.press("ArrowLeft")  # gauge: its documents are asked for again
            host.press("ArrowRight")  # plain, before they are here
            host.settle(1.3)
            assert dom.stage_slug(host) == "plain"
            assert [line for line in _asked(host) if line.endswith("gauge")][1:], "gauge's documents were not asked for again"
            assert _stopped(host, "gauge"), "gauge's block runs over another slide"

    def test_a_slide_drawn_again_on_another_tab_starts_no_block(self, tmp_path: Path) -> None:
        answers = _answers()
        with mounted(served(apps.DECK_VIEWER), tmp_path, answers=answers) as host:
            _open(host, answers)
            _go(host, "gauge")
            _running(host, "gauge")
            dom.press_tab(host, "outline")
            host.settle(0.5)
            said = len(host.calls("deck"))
            assert host.click(dom.CHROME["reload"])
            assert host.wait(f'window.hostArgs.filter(function (a) {{ return a.action === "deck"; }}).length > {said}')
            host.settle(0.8)
            assert _stopped(host, "gauge")

    @pytest.mark.parametrize("away", ["another tab", "the view folded away"])
    def test_it_stops_where_it_cannot_be_seen_and_starts_over_when_it_can(self, tmp_path: Path, away) -> None:
        answers = _answers()
        with mounted(served(apps.DECK_VIEWER), tmp_path, answers=answers) as host:
            _open(host, answers)
            _go(host, "gauge")
            first = _running(host, "gauge")
            if away == "another tab":
                dom.press_tab(host, "outline")
            else:
                assert host.click(dom.CHROME["fold"])
            host.settle(0.3)
            assert _stopped(host, "gauge"), f"the block runs on with {away}"
            if away == "another tab":
                dom.press_tab(host, "slides")
            else:
                assert host.click(dom.CHROME["fold"])
            # Waited for, however long the block takes to speak. chrome-headless-shell 159 was
            # measured running this block's 40 ms timer once a second after the view is
            # unfolded (every 40 ms after another tab, and in full Chrome either way), and
            # "it spoke in the last 0.4 s" failed there four runs in six.
            _started_over(host, "gauge", first)
            # The documents were kept for the slide on the stage: coming back cost no call.
            assert _asked(host) == ["tools/call slide_blocks gauge"]

    def test_full_screen_and_back_leave_it_in_the_state_it_was_in(self, tmp_path: Path) -> None:
        answers = _answers()
        with mounted(served(apps.DECK_VIEWER), tmp_path, answers=answers) as host:
            _open(host, answers)
            _go(host, "gauge")
            first = _running(host, "gauge")
            _slide_the_slider(host)
            value = _moved(host, "gauge", ">= 8")["value"]
            for mode in ("fullscreen", "inline"):
                host.context(displayMode=mode)
                host.settle(0.7)
                said = host.frame_speaks("gauge")
                assert said is not None, f"the block stopped going {mode}"
                assert (said["began"], said["value"]) == (first["began"], value), f"the block started over going {mode}"


def _other(answers: dict, change) -> dict:
    """``answers`` with the gauge slide's ``slide_blocks`` answer changed by ``change``."""
    out = copy.deepcopy(answers)
    change(out["slide_blocks:gauge"])
    return out


def _another_build(answer: dict) -> None:
    answer["stamp"] = "decks/d1/compose/gauge_999.json"


def _no_documents(answer: dict) -> None:
    answer["blocks"] = []


def _one_too_many(answer: dict) -> None:
    answer["blocks"].append(dict(answer["blocks"][0]))


def _no_document_in_it(answer: dict) -> None:
    del answer["blocks"][0]["html"]


def _a_box_off_the_slide(answer: dict) -> None:
    answer["blocks"][0]["x"] = 1.5


class TestDocumentsThatAreNotTheSlides:
    @pytest.mark.parametrize("change", [_another_build, _no_documents, _one_too_many, _no_document_in_it,
                                        _a_box_off_the_slide], ids=lambda f: f.__name__.strip("_"))
    def test_the_slide_keeps_its_pictures(self, tmp_path: Path, change) -> None:
        """Box and document are one block only when both come from the same build, and a
        block is run whole or not at all."""
        answers = _other(_answers(), change)
        with mounted(served(apps.DECK_VIEWER), tmp_path, answers=answers) as host:
            _open(host, answers)
            _go(host, "gauge")
            assert host.wait('window.hostLog.join("|").indexOf("tools/call slide_blocks gauge") >= 0'), host.log()
            host.settle(0.6)
            assert host.count(BLOCKS) == 0 and host.frame_says("gauge") is None
            assert host.count(dom.DRAWN) == 1, "the slide's own picture went with its blocks"
            assert not dom.shows(host, PREVIEW_LINE["en"], SLIDES)

    def test_a_host_that_answers_no_call_leaves_the_pictures(self, tmp_path: Path) -> None:
        answers = _answers()
        del answers["slide_blocks:gauge"]
        with mounted(served(apps.DECK_VIEWER), tmp_path, answers=answers) as host:
            _open(host, answers)
            _go(host, "gauge")
            host.settle(0.8)
            assert host.count(BLOCKS) == 0 and host.count(dom.DRAWN) == 1
            assert host.count(dom.NOTICE) == 0, "a block that could not be had is not an error to report"

    @pytest.mark.parametrize(("language", "says"), [("en", PREVIEW_LINE["en"]), ("ja", PREVIEW_LINE["ja"])])
    def test_a_document_the_host_changed_on_its_way_is_not_run(self, tmp_path: Path, language, says) -> None:
        """Kiro Crew redacts what looks like a credential in a view's call results. A script
        with a piece of it replaced is not the block the deck holds."""
        def redact(answer: dict) -> None:
            answer["blocks"][0]["html"] = answer["blocks"][0]["html"].replace("began", "[REDACTED]")

        answers = _other(_answers(), redact)
        with mounted(served(apps.DECK_VIEWER), tmp_path, answers=answers) as host:
            _open(host, answers)
            assert dom.choose(host, "lang", language) == language
            _go(host, "gauge")
            for _ in range(20):
                if dom.shows(host, says, SLIDES):
                    break
                host.settle(0.2)
            assert dom.shows(host, says, SLIDES), host.log()
            assert host.count(BLOCKS) == 0 and host.frame_says("gauge") is None
            # Said under the slide it is true of, and gone with it.
            _go(host, "plain")
            assert not dom.shows(host, says, SLIDES)

    def test_the_check_is_of_the_document_as_utf8(self, tmp_path: Path) -> None:
        """The server takes the checksum of the bytes it read and the view of the text it was
        handed: they agree for text that is two, three and four bytes a character."""
        words = "é 日本語のブロック 🎛"
        html = _block("gauge", words)
        answers = _answers({"gauge": [(BOX, html)]})
        assert answers["slide_blocks:gauge"]["blocks"][0]["check"] == zlib.crc32(html.encode("utf-8"))
        with mounted(served(apps.DECK_VIEWER), tmp_path, answers=answers) as host:
            _open(host, answers)
            _go(host, "gauge")
            assert _running(host, "gauge")["words"] == words


class TestMarkingAPartOfTheSlide:
    def test_a_drag_marks_nothing_until_comment_is_pressed(self, tmp_path: Path) -> None:
        answers = _answers()
        with mounted(served(apps.DECK_VIEWER), tmp_path, answers=answers) as host:
            _open(host, answers)
            _go(host, "plain")
            left, top, right, bottom = host.page_box(dom.STAGE)
            start, end = (left + 30, top + 30), (left + 200, top + 140)
            assert host.attr(dom.COMMENT_TOOL, "aria-pressed") == "false"
            assert dom.cursor_over(host, dom.STAGE) != "crosshair"
            host.drag(start, end)
            host.settle(0.3)
            assert host.count(MARKS) == 0 and host.count(dom.CARD) == 0

            host.click_at(*_centre(host, dom.COMMENT_TOOL))
            host.settle(0.2)
            assert host.attr(dom.COMMENT_TOOL, "aria-pressed") == "true"
            assert dom.cursor_over(host, dom.STAGE) == "crosshair"
            host.drag(start, end)
            host.settle(0.3)
            assert host.count(MARKS) == 1 and host.count(dom.CARD_FIELD) == 1
            # It stays pressed for the next mark, as in the Web UI. The first mark's card opens
            # beside its frame, so the next drag starts on the slide below both of them.
            card = host.page_box(dom.CARD)
            second = (left + 30, bottom - 90), (left + 180, bottom - 20)
            assert second[0][1] > max(card[3], top + 140), f"the next drag would start in the card {card}"
            host.drag(*second)
            host.settle(0.3)
            assert host.count(MARKS) == 2 and host.attr(dom.COMMENT_TOOL, "aria-pressed") == "true"

    def test_a_part_of_a_block_is_marked_and_the_block_goes_on(self, tmp_path: Path) -> None:
        answers = _answers()
        with mounted(served(apps.DECK_VIEWER), tmp_path, answers=answers) as host:
            _open(host, answers)
            _go(host, "gauge")
            first = _running(host, "gauge")
            _slide_the_slider(host)
            value = _moved(host, "gauge", ">= 8")["value"]

            host.click_at(*_centre(host, dom.COMMENT_TOOL))
            host.settle(0.2)
            # A drag across the slider: with Comment pressed it is the slide's.
            left, top, right, bottom = host.page_box(BLOCKS)
            host.drag((left + (right - left) * 0.2, top + (bottom - top) * 0.3),
                      (left + (right - left) * 0.8, top + (bottom - top) * 0.7))
            host.settle(0.3)
            assert host.count(MARKS) == 1 and host.count(dom.CARD_FIELD) == 1
            said = host.frame_speaks("gauge")
            assert said is not None, "the block stopped when a part of it was marked"
            assert (said["began"], said["value"]) == (first["began"], value), said
            # The mark is where the drag was: inside the block's box. Its card is beside it,
            # covering none of it.
            mark, block, card = host.box(MARKS), host.box(BLOCKS), host.box(dom.CARD)
            assert block[0] <= mark[0] and mark[2] <= block[2] and block[1] <= mark[1] and mark[3] <= block[3]
            assert card[2] <= mark[0] or mark[2] <= card[0] or card[3] <= mark[1] or mark[3] <= card[1], \
                f"the card {card} lies over its mark {mark}"

            host.click_at(*_centre(host, dom.COMMENT_TOOL))
            host.settle(0.2)
            low, high, y, _ = _slider(host)
            host.drag((low + (high - low) * 0.95, y), (low + (high - low) * 0.1, y))
            _moved(host, "gauge", "<= 3")  # the block takes the pointer again
            assert host.count(MARKS) == 1

    def test_a_mark_stays_over_a_block_that_starts_again(self, tmp_path: Path) -> None:
        """A block is put on the stage after the marks when the reader comes back to its
        slide. Drawn over them, it would hide what the reader marked on it."""
        answers = _answers()
        with mounted(served(apps.DECK_VIEWER), tmp_path, answers=answers) as host:
            _open(host, answers)
            _go(host, "gauge")
            _running(host, "gauge")
            assert host.click(dom.COMMENT_TOOL)
            left, top, right, bottom = host.page_box(BLOCKS)
            host.drag((left + 20, top + 20), (right - 20, bottom - 20))
            host.settle(0.3)
            assert host.count(MARKS) == 1
            # Another tab and back: the block is started again with the mark already there.
            dom.press_tab(host, "outline")
            host.settle(0.5)
            assert host.count(BLOCKS) == 0
            dom.press_tab(host, "slides")
            host.settle(0.5)
            assert host.count(BLOCKS) == 1 and host.count(MARKS) == 1
            assert dom.on_top(host, MARKS), "the block is drawn over the mark made on it"

    def test_c_presses_it_and_lets_it_go_and_escape_lets_it_go(self, tmp_path: Path) -> None:
        answers = _answers()
        with mounted(served(apps.DECK_VIEWER), tmp_path, answers=answers) as host:
            _open(host, answers)
            pressed = lambda: host.attr(dom.COMMENT_TOOL, "aria-pressed")  # noqa: E731
            host.press("c")
            assert pressed() == "true"
            host.press("c")
            assert pressed() == "false"
            host.press("Escape")
            assert pressed() == "false"
            host.press("C")
            assert pressed() == "true"
            host.press("Escape")
            assert pressed() == "false"
            # Typed into a comment, a c is a letter.
            host.press("c")
            left, top, _, _ = host.page_box(dom.STAGE)
            host.drag((left + 30, top + 30), (left + 200, top + 140))
            host.settle(0.3)
            assert host.eval("document.getElementById('frame').contentDocument.activeElement.tagName") == "TEXTAREA"
            host.press("c")
            assert pressed() == "true"
            # On another tab there is no slide to comment on.
            dom.press_tab(host, "outline")
            host.eval("document.getElementById('frame').contentDocument.activeElement.blur();0")
            host.press("c")
            assert pressed() == "true"

    @pytest.mark.parametrize("language", ["en", "ja"])
    def test_the_line_under_the_slide_says_what_a_drag_does_now(self, tmp_path: Path, language) -> None:
        """With Comment pressed, the line over the slide says what a drag and a click do
        (``ReviewToolHint``); before, the button says what pressing it does."""
        answers = _answers()
        with mounted(served(apps.DECK_VIEWER), tmp_path, answers=answers) as host:
            _open(host, answers)
            assert dom.choose(host, "lang", language) == language
            hint = dom.words("deckSurface.comments.hintDrag", language)
            assert not dom.shows(host, hint, SLIDES)
            assert host.text(dom.COMMENT_TOOL).startswith(dom.words("deckSurface.comments.tool", language))
            assert host.attr(dom.COMMENT_TOOL, "title") == dom.words("deckSurface.comments.toolTitle", language)
            assert host.attr(dom.COMMENT_TOOL, "title").endswith("(C)")
            assert host.click(dom.COMMENT_TOOL)
            assert dom.shows(host, hint, SLIDES)
            assert dom.shows(host, dom.words("deckSurface.comments.hintClick", language), SLIDES)
            # Said again in the language the reader changes to.
            other = "ja" if language == "en" else "en"
            assert dom.choose(host, "lang", other) == other
            assert dom.shows(host, dom.words("deckSurface.comments.hintDrag", other), SLIDES)
            assert not dom.shows(host, hint, SLIDES) and host.attr(dom.COMMENT_TOOL, "aria-pressed") == "true"

    def test_the_button_keeps_its_name_where_its_word_does_not_fit(self, tmp_path: Path) -> None:
        answers = _answers()
        with mounted(served(apps.DECK_VIEWER), tmp_path, answers=answers) as host:
            _open(host, answers, width=400)
            word = host.rect(f"{dom.COMMENT_TOOL} span")
            assert word is not None and word[0] <= 1, f"the word is drawn {word[0]} px wide"
            assert host.text(dom.COMMENT_TOOL).startswith(dom.words("deckSurface.comments.tool"))
            bar, tool = host.box(SLIDES), host.box(dom.COMMENT_TOOL)
            assert bar[0] <= tool[0] and tool[2] <= bar[2], f"the button {tool} is outside its row {bar}"

    def test_a_mark_the_pointer_was_taken_from_is_not_left_on_the_slide(self, tmp_path: Path) -> None:
        """A drag that ended in something else left its frame on the slide, with no comment
        to its name and no way to remove it."""
        answers = _answers()
        with mounted(served(apps.DECK_VIEWER), tmp_path, answers=answers) as host:
            _open(host, answers)
            _go(host, "plain")
            assert host.click(dom.COMMENT_TOOL)
            left, top, _, _ = host.page_box(dom.STAGE)
            host.move_pointer(left + 30, top + 30)
            host._mouse("mousePressed", left + 30, top + 30, True)
            host._mouse("mouseMoved", left + 160, top + 120, True)
            host.settle(0.2)
            assert host.count(MARKS) == 0 and host.count(dom.CARD) == 0, "a drag on its way is already a comment"
            # Taken from the layer the pointer went down on, as another element would take it.
            host.eval("(function(){var f=document.getElementById('frame'),w=f.contentWindow,d=f.contentDocument;"
                      f"var r=d.querySelector({json.dumps(dom.STAGE)}).getBoundingClientRect();"
                      "d.elementFromPoint(r.left+30,r.top+30)"
                      ".dispatchEvent(new w.PointerEvent('lostpointercapture',{bubbles:true}));})();0")
            host.settle(0.2)
            assert host.count(MARKS) == 0 and host.count(dom.CARD) == 0
            host._mouse("mouseReleased", left + 160, top + 120, False)
            host.settle(0.2)
            assert host.count(MARKS) == 0 and host.count(dom.CARD) == 0

    def test_drawing_a_frame_puts_the_reader_in_its_cards_field(self, tmp_path: Path) -> None:
        """A comment is written in the card beside its frame. A frame drawn low on a wide
        screen's slide has its card below what the window shows: after the drag the caret is
        in the card's field, and the field is inside the window, also though the frame only
        becomes tall enough for it once the host has applied the view's new size."""
        answers = _answers()
        with mounted(served(apps.DECK_VIEWER), tmp_path, answers=answers, window=(1400, 800)) as host:
            _open(host, answers, width=1400)
            _go(host, "plain")
            left, top, right, bottom = host.page_box(dom.STAGE)
            assert host.click(dom.COMMENT_TOOL)
            host.drag((left + (right - left) * 0.3, top + (bottom - top) * 0.6),
                      (left + (right - left) * 0.6, top + (bottom - top) * 0.9))
            assert host.wait(f"window.viewCount({json.dumps(dom.CARD_FIELD)}) === 1"), "no card was opened"
            doc = "document.getElementById('frame').contentDocument"
            assert host.eval(f"{doc}.activeElement === {doc}.querySelector({json.dumps(dom.CARD_FIELD)})"), \
                "the caret is not in the card's field"
            host.settle(1.5)
            _, field_top, _, field_bottom = host.page_box(dom.CARD_FIELD)
            assert 0 <= field_top and field_bottom <= host.eval("innerHeight"), \
                f"the field is at {field_top:.0f}..{field_bottom:.0f} of a window {host.eval('innerHeight')} tall"


class TestTheKeysWithABlockOnTheSlide:
    def test_a_block_that_was_clicked_has_the_keys_until_the_reader_clicks_outside_it(self, tmp_path: Path) -> None:
        """An arrow pressed after operating a block moved its slider, and went on doing so:
        nothing gave the slides their keys back. The line under the slide says how to get them
        back (``deckSurface.slides.keysInBlock``: a click outside the block)."""
        answers = _answers()
        with mounted(served(apps.DECK_VIEWER), tmp_path, answers=answers) as host:
            _open(host, answers)
            _go(host, "gauge")
            _running(host, "gauge")
            in_block = dom.words("deckSurface.slides.keysInBlock")
            # The reader has clicked in the view (on the slide, beside its block), so its keys
            # are its own to begin with.
            left, top, _, _ = host.page_box(dom.STAGE)
            host.click_at(left + 12, top + 12)
            host.settle(0.3)
            assert not dom.shows(host, in_block, SLIDES)
            low, high, y, _ = _slider(host)
            host.click_at(low + (high - low) * 0.5, y)
            host.settle(0.3)
            host.type_key("ArrowLeft", ARROW_LEFT)
            said = host.frame_said("gauge", "said.keys.length > 0")
            assert said is not None, "the key did not reach the block that was clicked"
            assert said["keys"] == ["ArrowLeft"]
            assert dom.stage_slug(host) == "gauge", "the arrow moved the slides from inside a block"
            assert dom.shows(host, in_block, SLIDES), "the line under the slide says the keys are the view's"

            host.click_at(left + 12, top + 12)
            host.settle(0.3)
            assert not dom.shows(host, in_block, SLIDES)
            host.type_key("ArrowRight", ARROW_RIGHT)
            host.settle(0.4)
            assert dom.stage_slug(host) == "plain", "the keys did not come back to the view"
