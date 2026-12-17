# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""The narration player (deck.json ``"narration": true``, #881) in a real browser.

Run by the browser job (``SDPM_TEST_BROWSER=1``). Headless Chrome has no voice to speak
with, so each page gets a stand-in ``speechSynthesis`` before the deck loads: it records
what is spoken, with which voice, rate and pitch and what the caption showed when the
phrase started, and ends each utterance on its own or when the test says so.

``SDPM_NARRATION_SHOTS`` (a directory) also saves a screenshot at the points a person
would look at.
"""

from __future__ import annotations

import base64
import contextlib
import json
import os
import time
from collections.abc import Iterator
from pathlib import Path

import pytest

from sdpm import api
from sdpm.engine.html import browser
from sdpm.engine.html.browser import find_browser
from sdpm.engine.html.cdp import CdpConnection

# conftest sets SDPM_BROWSER=none for every test; these tests restore the environment's.
_ENV_BROWSER = os.environ.get("SDPM_BROWSER")
_SHOTS = os.environ.get("SDPM_NARRATION_SHOTS")

pytestmark = pytest.mark.skipif(
    os.environ.get("SDPM_TEST_BROWSER") != "1",
    reason="real-browser check: set SDPM_TEST_BROWSER=1 with Chrome or Edge installed")

SLIDES = {
    "one": ("One", "最初の文です。次の文です。"),
    "two": ("Two", '<p><ruby>入出力<rp>(</rp><rt>にゅうしゅつりょく</rt><rp>)</rp></ruby>の話。</p>\n---\n出典 https://example.com'),
    "silent": ("Silent", ""),
    "four": ("Four", "四枚目です。"),
}
# Slide four steps through two fragments.
FRAGMENTS = {"four": '<p class="fragment">a</p><p class="fragment">b</p>'}
# The phrases the build takes from the notes above, in reading order.
SPOKEN = ["最初の文です。", "次の文です。", "にゅうしゅつりょくの話。", "四枚目です。"]
CAPTIONS = ["最初の文です。", "次の文です。", "入出力の話。", "四枚目です。"]

VOICES = [
    {"name": "Online JA", "lang": "ja-JP", "localService": False, "default": True},
    {"name": "Local EN", "lang": "en-US", "localService": True, "default": False},
    {"name": "Local JA", "lang": "ja_JP", "localService": True, "default": False},
]

# The stand-in. ``mode``: "auto" ends each utterance after ``dur`` ms, "manual" waits for
# __speech.finish(), "silent" never starts one.
FAKE = """(function(cfg){
if(cfg.none){try{delete window.speechSynthesis;}catch(e){}window.speechSynthesis=undefined;window.SpeechSynthesisUtterance=undefined;return;}
var S=window.__speech={log:[],cancels:0,mode:cfg.mode,dur:cfg.dur,cur:null};var timers=[];
function later(f,ms){timers.push(setTimeout(f,ms));}
window.SpeechSynthesisUtterance=function(t){this.text=t;};
var voices=cfg.voices.map(function(v){return {name:v.name,lang:v.lang,localService:v.localService,'default':v['default'],voiceURI:v.name};});
S.finish=function(){var u=S.cur;S.cur=null;if(u&&u.onend)u.onend({});};
var synth={speaking:false,pending:false,paused:false,
 getVoices:function(){return voices.slice();},
 speak:function(u){var e={text:u.text,voice:u.voice&&u.voice.name,rate:u.rate,pitch:u.pitch,lang:u.lang};S.log.push(e);S.cur=u;
  if(S.mode==='silent')return;
  later(function(){if(S.cur!==u)return;var c=document.querySelector('.sdpm-nr-cap');if(u.onstart)u.onstart({});
   e.caption=c&&!c.hidden?c.textContent:null;if(S.mode==='auto')later(function(){if(S.cur===u){S.cur=null;if(u.onend)u.onend({});}},S.dur);},20);},
 cancel:function(){var u=S.cur;S.cur=null;S.cancels++;timers.forEach(clearTimeout);timers=[];if(u&&u.onerror)setTimeout(function(){u.onerror({error:'interrupted'});},0);},
 pause:function(){},resume:function(){},addEventListener:function(){},removeEventListener:function(){}};
Object.defineProperty(window,'speechSynthesis',{configurable:true,get:function(){return synth;}});
})(%s);"""


@pytest.fixture(autouse=True)
def use_browser(monkeypatch):
    """Undo conftest's SDPM_BROWSER=none. Fails (not skips) without a browser, so a CI run
    that lost its browser is red."""
    if _ENV_BROWSER:
        monkeypatch.setenv("SDPM_BROWSER", _ENV_BROWSER)
    else:
        monkeypatch.delenv("SDPM_BROWSER", raising=False)
    if find_browser() is None:
        pytest.fail("SDPM_TEST_BROWSER=1 but no Chrome or Edge found (set SDPM_BROWSER to its path)")


@pytest.fixture(scope="module")
def deck(tmp_path_factory) -> Path:
    deck = tmp_path_factory.mktemp("narration") / "deck"
    api.init("t", output_dir=deck, output_format="html")
    assert api.apply_style(deck, style="typographic", template="blank-light")["status"] == "ok"
    outline = "# Narration deck\n\n" + "".join(f"- [{slug}] {slug}\n" for slug in SLIDES)
    (deck / "specs" / "outline.md").write_text(outline, encoding="utf-8")
    for slug, (title, notes) in SLIDES.items():
        aside = f'<aside class="notes">{notes}</aside>' if notes else ""
        (deck / "slides" / f"{slug}.html").write_text(
            f'<section data-layout="Title Only"><h1 data-ph="title">{title}</h1>{FRAGMENTS.get(slug, "")}{aside}</section>',
            encoding="utf-8")
    meta = json.loads((deck / "deck.json").read_text(encoding="utf-8"))
    meta.update({"narration": True, "language": "ja-JP"})
    (deck / "deck.json").write_text(json.dumps(meta), encoding="utf-8")
    assert api.generate_html(deck)["narration"] is True
    return deck


def _wait(predicate, timeout: float = 8.0):
    end = time.monotonic() + timeout
    while True:
        value = predicate()
        if value or time.monotonic() > end:
            return value
        time.sleep(0.05)


class Page:
    def __init__(self, cdp: CdpConnection, session: str) -> None:
        self.cdp = cdp
        self.session = session

    def eval(self, expression: str):
        return self.cdp.evaluate(self.session, expression)

    def click(self, selector: str) -> None:
        """A real mouse click at the middle of ``selector``."""
        x, y = self.eval(f"(function(){{var r=document.querySelector({json.dumps(selector)}).getBoundingClientRect();"
                         "return [r.left+r.width/2,r.top+r.height/2];})()")
        for kind in ("mousePressed", "mouseReleased"):
            self.cdp.send("Input.dispatchMouseEvent", {"type": kind, "x": x, "y": y, "button": "left",
                                                       "clickCount": 1}, session=self.session)

    def key(self, key: str, code: str, keycode: int, text: str = "") -> None:
        for kind in ("keyDown", "keyUp"):
            params = {"type": kind, "key": key, "code": code, "windowsVirtualKeyCode": keycode}
            if text and kind == "keyDown":
                params["text"] = text
            self.cdp.send("Input.dispatchKeyEvent", params, session=self.session)

    def h(self) -> int:
        return self.eval("Reveal.getIndices().h")

    def log(self) -> list[dict]:
        return self.eval("window.__speech?window.__speech.log:[]")

    def spoken(self) -> list[str]:
        return [e["text"] for e in self.log()]

    def caption(self) -> str | None:
        return self.eval("(function(){var c=document.querySelector('.sdpm-nr-cap');return c&&!c.hidden?c.textContent:null;})()")

    def status(self) -> str:
        return self.eval("document.querySelector('.sdpm-nr-status').textContent")

    def shot(self, name: str, session: str | None = None) -> None:
        if not _SHOTS:
            return
        data = self.cdp.send("Page.captureScreenshot", {"format": "png"}, session=session or self.session)["data"]
        Path(_SHOTS).mkdir(parents=True, exist_ok=True)
        (Path(_SHOTS) / f"{name}.png").write_bytes(base64.b64decode(data))

    def problems(self) -> list[str]:
        """CSP violations, JS exceptions and console errors seen so far."""
        out = []
        for e in self.cdp.take_events():
            method, params = e.get("method"), e.get("params", {})
            if method == "Log.entryAdded" and params["entry"].get("level") == "error":
                out.append(params["entry"].get("text") or "")
            elif method == "Runtime.exceptionThrown":
                out.append(json.dumps(params.get("exceptionDetails", {}))[:300])
            elif method == "Runtime.consoleAPICalled" and params.get("type") == "error":
                out.append(" ".join(str(a.get("value", a.get("description"))) for a in params.get("args", [])))
        return out


@contextlib.contextmanager
def opened(deck: Path, *, mode: str = "auto", dur: int = 150, voices=None, none: bool = False,
           fragment: str = "") -> Iterator[Page]:
    url = (deck / "output.html").resolve().as_uri() + fragment
    config = {"mode": mode, "dur": dur, "voices": VOICES if voices is None else voices, "none": none}
    with browser.local_browser(find_browser(), 1280, 720) as endpoint, \
            CdpConnection(endpoint.url, endpoint.headers) as cdp:
        target = next(t for t in cdp.send("Target.getTargets")["targetInfos"] if t.get("type") == "page")
        session = cdp.send("Target.attachToTarget", {"targetId": target["targetId"], "flatten": True})["sessionId"]
        for domain in ("Page", "Runtime", "Log"):
            cdp.send(f"{domain}.enable", session=session)
        cdp.send("Emulation.setDeviceMetricsOverride", {"width": 1280, "height": 720, "deviceScaleFactor": 1,
                                                        "mobile": False}, session=session)
        cdp.send("Page.addScriptToEvaluateOnNewDocument", {"source": FAKE % json.dumps(config)}, session=session)
        cdp.send("Page.navigate", {"url": url}, session=session)
        page = Page(cdp, session)
        assert _wait(lambda: page.eval("!!(window.Reveal&&Reveal.isReady&&Reveal.isReady())"))
        yield page


def _ready(page: Page) -> None:
    assert _wait(lambda: page.eval("!!document.querySelector('#sdpm-narration .sdpm-nr-play')"))


class TestPlaying:
    def test_play_reads_every_phrase_in_order_with_its_caption_and_turns_the_slides(self, deck):
        """Checks 1 and 2: the spoken text and the caption are the build's, the voice is the
        on-device one of the deck's language (not the online default), and each slide's end
        moves to the next; the last one stops."""
        with opened(deck) as page:
            _ready(page)
            page.shot("01-bar-stopped")
            time.sleep(0.5)
            assert page.spoken() == [] and page.caption() is None  # nothing starts by itself
            page.click("#sdpm-narration .sdpm-nr-play")
            assert _wait(lambda: len(page.spoken()) >= 1)
            page.shot("02-playing-caption")
            assert _wait(lambda: page.eval("document.querySelector('#sdpm-narration').dataset.state") == "stopped",
                         timeout=15)
            log = page.log()
            assert [e["text"] for e in log] == SPOKEN
            assert [e.get("caption") for e in log] == CAPTIONS
            assert {e["voice"] for e in log} == {"Local JA"}
            assert {(e["rate"], e["pitch"]) for e in log} == {(1.4, 1.05)}
            assert page.h() == 3
            assert page.caption() is None
            assert page.problems() == []

    def test_pause_and_play_read_the_same_phrase_again_and_stop_goes_back_to_the_first(self, deck):
        """Check 3."""
        with opened(deck, mode="manual") as page:
            _ready(page)
            page.click("#sdpm-narration .sdpm-nr-play")
            assert _wait(lambda: page.spoken() == SPOKEN[:1])
            page.eval("__speech.finish()")
            assert _wait(lambda: page.spoken() == SPOKEN[:2])
            page.click("#sdpm-narration .sdpm-nr-pause")
            assert "一時停止中" in page.status()
            page.click("#sdpm-narration .sdpm-nr-play")
            assert _wait(lambda: page.spoken() == [SPOKEN[0], SPOKEN[1], SPOKEN[1]])
            page.click("#sdpm-narration .sdpm-nr-stop")
            assert page.h() == 0
            assert page.caption() is None
            page.click("#sdpm-narration .sdpm-nr-play")
            assert _wait(lambda: page.spoken()[-1:] == SPOKEN[:1] and len(page.spoken()) == 4)
            assert page.h() == 0

    def test_moving_while_playing_reads_the_new_slide_and_while_paused_does_not_resume(self, deck):
        """Check 4."""
        with opened(deck, mode="manual") as page:
            _ready(page)
            page.click("#sdpm-narration .sdpm-nr-play")
            assert _wait(lambda: page.spoken() == SPOKEN[:1])
            page.eval("Reveal.slide(1);0")
            assert _wait(lambda: page.spoken() == [SPOKEN[0], SPOKEN[2]])
            page.click("#sdpm-narration .sdpm-nr-pause")
            page.eval("Reveal.slide(3);0")
            time.sleep(0.5)
            assert page.spoken() == [SPOKEN[0], SPOKEN[2]]
            assert "4/4" in page.eval("document.querySelector('.sdpm-nr-progress').textContent")
            page.click("#sdpm-narration .sdpm-nr-play")
            assert _wait(lambda: page.spoken()[-1] == SPOKEN[3])
            # D5: a slide the reading enters shows all its fragments.
            assert page.eval("document.querySelectorAll('section.present .fragment:not(.visible)').length") == 0
            assert page.eval("document.querySelectorAll('section.present .fragment.visible').length") == 2

    def test_mute_speaks_nothing_while_the_captions_and_slides_go_on(self, deck):
        """Check 5."""
        with opened(deck) as page:
            _ready(page)
            page.click("#sdpm-narration .sdpm-nr-mute")
            assert page.eval("document.querySelector('.sdpm-nr-mute').getAttribute('aria-pressed')") == "true"
            page.click("#sdpm-narration .sdpm-nr-play")
            assert _wait(lambda: page.caption() == CAPTIONS[0])
            assert _wait(lambda: page.caption() == CAPTIONS[1], timeout=4)
            assert _wait(lambda: page.h() == 1, timeout=6)
            assert page.spoken() == []


    def test_captions_off_hides_them_while_the_reading_goes_on(self, deck):
        with opened(deck, mode="manual") as page:
            _ready(page)
            page.click("#sdpm-narration .sdpm-nr-play")
            assert _wait(lambda: page.caption() == CAPTIONS[0])
            page.click("#sdpm-narration .sdpm-nr-cc")
            assert page.eval("document.querySelector('.sdpm-nr-cc').getAttribute('aria-pressed')") == "false"
            assert page.caption() is None
            page.eval("__speech.finish()")
            assert _wait(lambda: page.spoken() == SPOKEN[:2])
            assert page.caption() is None
            time.sleep(0.2)  # the phrase has started
            page.click("#sdpm-narration .sdpm-nr-cc")
            assert page.caption() == CAPTIONS[1]

    def test_a_voice_that_never_starts_is_left_after_3_s_and_the_captions_go_on(self, deck):
        """Chrome sometimes sends no start event: after 3 s the phrase is timed instead."""
        with opened(deck, mode="silent") as page:
            _ready(page)
            page.click("#sdpm-narration .sdpm-nr-play")
            assert _wait(lambda: page.spoken() == SPOKEN[:1])
            assert _wait(lambda: "応答しません" in page.status(), timeout=5)
            assert page.caption() == CAPTIONS[0]
            assert _wait(lambda: page.caption() == CAPTIONS[1], timeout=6)


class TestCaptionsOnly:
    def test_without_speech_synthesis_it_shows_captions_only(self, deck):
        """Check 6."""
        with opened(deck, none=True) as page:
            _ready(page)
            assert "字幕のみ" in page.status()
            page.click("#sdpm-narration .sdpm-nr-play")
            assert _wait(lambda: page.caption() == CAPTIONS[0])
            page.shot("06-captions-only-no-api")
            assert _wait(lambda: page.caption() == CAPTIONS[1], timeout=4)
            assert page.problems() == []

    def test_with_no_on_device_voice_of_the_deck_language_it_uses_none(self, deck):
        """D4: an online Japanese voice and a local English one are both left alone."""
        voices = [v for v in VOICES if v["name"] != "Local JA"]
        with opened(deck, voices=voices) as page:
            _ready(page)
            assert _wait(lambda: "日本語" in page.status() and "字幕のみ" in page.status(), timeout=4)
            page.click("#sdpm-narration .sdpm-nr-play")
            assert _wait(lambda: page.caption() == CAPTIONS[0])
            page.shot("07-captions-only-no-voice")
            time.sleep(0.5)
            assert page.spoken() == []


class TestKeys:
    def test_space_on_a_bar_button_does_not_move_the_slide(self, deck):
        """Check 7: the button takes the key, reveal.js does not."""
        with opened(deck, mode="manual") as page:
            _ready(page)
            page.eval("document.querySelector('#sdpm-narration .sdpm-nr-play').focus();0")
            page.key(" ", "Space", 32, " ")
            assert _wait(lambda: page.spoken() == SPOKEN[:1])
            assert page.h() == 0
            page.eval("document.querySelector('#sdpm-narration .sdpm-nr-stop').focus();0")
            page.key("ArrowRight", "ArrowRight", 39)
            assert page.h() == 0
            page.eval("document.activeElement.blur();0")
            page.key("ArrowRight", "ArrowRight", 39)
            assert _wait(lambda: page.h() == 1)

    def test_the_menu_places_the_bar_and_escape_closes_it(self, deck):
        with opened(deck) as page:
            _ready(page)
            page.click("#sdpm-narration .sdpm-nr-gear")
            assert page.eval("!document.querySelector('.sdpm-nr-panel').hidden")
            page.shot("03-menu")
            page.eval("document.querySelector('.sdpm-nr-panel [data-pos=mini]').click();0")
            assert page.eval("document.querySelector('#sdpm-narration').dataset.pos") == "mini"
            page.eval("document.querySelector('.sdpm-nr-panel .sdpm-nr-item').focus();0")
            page.key("Escape", "Escape", 27)
            assert page.eval("document.querySelector('.sdpm-nr-panel').hidden")
            assert page.eval("document.activeElement===document.querySelector('.sdpm-nr-gear')")
            assert not page.eval("Reveal.isOverview()")
            page.shot("04-mini")
            page.eval("document.querySelector('.sdpm-nr-gear').click();"
                      "document.querySelector('.sdpm-nr-panel [data-pos=top]').click();0")
            assert page.eval("document.querySelector('.sdpm-nr-bar').getBoundingClientRect().top") < 100
            page.eval("document.querySelector('.sdpm-nr-panel .sdpm-nr-item').click();0")  # hide the bar
            assert page.eval("getComputedStyle(document.querySelector('.sdpm-nr-bar')).display") == "none"
            assert page.eval("getComputedStyle(document.querySelector('.sdpm-nr-gear')).display") != "none"

    def test_the_grip_moves_the_bar_by_keys_and_by_dragging(self, deck):
        with opened(deck) as page:
            _ready(page)
            left = "document.querySelector('#sdpm-narration').getBoundingClientRect().left"
            start = page.eval(left)
            page.eval("document.querySelector('.sdpm-nr-grip').focus();0")
            page.key("ArrowRight", "ArrowRight", 39)
            assert page.eval(left) == pytest.approx(start + 8, abs=1)
            page.cdp.send("Input.dispatchKeyEvent", {"type": "keyDown", "key": "ArrowLeft", "code": "ArrowLeft",
                                                     "windowsVirtualKeyCode": 37, "modifiers": 8}, session=page.session)
            assert page.eval(left) == pytest.approx(start - 32, abs=1)
            assert page.h() == 0
            x, y = page.eval("(function(){var r=document.querySelector('.sdpm-nr-grip').getBoundingClientRect();"
                             "return [r.left+r.width/2,r.top+r.height/2];})()")
            for kind, (px, py), held in (("mousePressed", (x, y), 1), ("mouseMoved", (x - 200, y - 300), 1),
                                         ("mouseReleased", (x - 200, y - 300), 0)):
                page.cdp.send("Input.dispatchMouseEvent", {"type": kind, "x": px, "y": py, "button": "left",
                                                           "buttons": held, "clickCount": 1}, session=page.session)
            top = page.eval("document.querySelector('#sdpm-narration').getBoundingClientRect().top")
            assert top < 400
            page.shot("08-dragged")
            page.eval("document.querySelector('.sdpm-nr-gear').click();"
                      "document.querySelectorAll('.sdpm-nr-panel .sdpm-nr-item')[4].click();0")  # reset
            assert page.eval(left) == pytest.approx(start, abs=1)

    def test_the_speed_is_locked_while_playing(self, deck):
        with opened(deck, mode="manual") as page:
            _ready(page)
            assert page.eval("(function(){var r=document.querySelector('.sdpm-nr-speed input');"
                             "return [r.min,r.max,r.step,r.value];})()") == ["0.5", "2", "0.1", "1.4"]
            page.click("#sdpm-narration .sdpm-nr-play")
            assert _wait(lambda: page.spoken() == SPOKEN[:1])
            assert page.eval("document.querySelector('.sdpm-nr-speed input').disabled")
            page.click("#sdpm-narration .sdpm-nr-pause")
            page.eval("var r=document.querySelector('.sdpm-nr-speed input');r.value='2';r.dispatchEvent(new Event('input'));0")
            page.click("#sdpm-narration .sdpm-nr-play")
            assert _wait(lambda: len(page.log()) == 2)
            assert page.log()[1]["rate"] == 2.0 and page.log()[1]["text"] == SPOKEN[0]


class TestWhereItIsNotShown:
    @pytest.mark.parametrize("fragment", ["#sdpm-receiver", "#sdpm-receiver?controls=false", "#print-pdf",
                                          "#sdpm-check"])
    def test_no_bar(self, deck, fragment):
        """Check 8."""
        with opened(deck, fragment=fragment) as page:
            time.sleep(0.5)
            assert page.eval("!document.querySelector('#sdpm-narration')&&!document.querySelector('.sdpm-nr-cap')")

    def test_the_speaker_view_frames_have_no_bar(self, deck):
        with opened(deck) as page:
            _ready(page)
            page_target = next(t["targetId"] for t in page.cdp.send("Target.getTargets")["targetInfos"]
                               if t.get("type") == "page")
            page.cdp.send("Runtime.evaluate", {"expression": "Reveal.getPlugin('notes').open();0", "userGesture": True},
                          session=page.session)

            def popup():
                return next((t for t in page.cdp.send("Target.getTargets")["targetInfos"]
                             if t.get("type") == "page" and t["targetId"] != page_target), None)

            target = _wait(popup)
            assert target, "the speaker view did not open"
            notes = page.cdp.send("Target.attachToTarget", {"targetId": target["targetId"], "flatten": True})["sessionId"]
            page.cdp.send("Page.enable", session=notes)

            def frames() -> list[str]:
                """Each slide frame of the speaker view: "bar", "none", or "" while it loads. The
                frames are file: documents, another origin, so they are read from an isolated world."""
                tree = page.cdp.send("Page.getFrameTree", session=notes)["frameTree"]
                seen = []
                for child in tree.get("childFrames", []):
                    world = page.cdp.send("Page.createIsolatedWorld", {"frameId": child["frame"]["id"]},
                                          session=notes)["executionContextId"]
                    value = page.cdp.send("Runtime.evaluate", {
                        "expression": "document.readyState==='complete'&&document.querySelector('.reveal .slides section')?"
                                      "(document.querySelector('#sdpm-narration')?'bar':'none'):''",
                        "contextId": world, "returnByValue": True}, session=notes)["result"].get("value")
                    seen.append(value)
                return seen

            assert _wait(lambda: (lambda v: len(v) >= 2 and all(v))(frames()), timeout=10), frames()
            time.sleep(0.5)
            assert set(frames()) == {"none"}
            assert "次の文です" in page.cdp.evaluate(notes, "document.querySelector('.speaker-controls-notes').textContent")
            page.shot("05-speaker-view", session=notes)


class TestPolicy:
    def test_no_csp_violation_or_error_through_a_session(self, deck):
        """Check 9: play, pause, menu, mute, captions and full screen raise nothing."""
        with opened(deck) as page:
            _ready(page)
            for selector in (".sdpm-nr-play", ".sdpm-nr-pause", ".sdpm-nr-cc", ".sdpm-nr-mute", ".sdpm-nr-play",
                             ".sdpm-nr-gear", ".sdpm-nr-gear", ".sdpm-nr-fs", ".sdpm-nr-stop"):
                page.click(f"#sdpm-narration {selector}")
                time.sleep(0.15)
            problems = page.problems()
            assert [p for p in problems if "Content Security Policy" in p] == []
            assert problems == []
