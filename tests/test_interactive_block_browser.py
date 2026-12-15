# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""An interactive block's document, run in a real browser.

Run by the browser job (``SDPM_TEST_BROWSER=1``). What cannot be known without running the
document: the stage fills whatever view it is given and a canvas is never drawn smaller
than the stage, a deck font loads without a ``data:`` URL, the first state is still while
the picture is taken, ``block.onShow`` comes again when the view is painted after a pause,
and the picture a build takes is the block.

The page stands in for PowerPoint's web view the way PowerPoint for the web was measured to
use it (2026-12-10): a frame laid out smaller than the block and scaled up.
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import re
import subprocess
import time
from collections.abc import Iterator
from pathlib import Path
from urllib.parse import urlsplit

import pytest
from PIL import Image

from sdpm.engine.html import browser, browser_check
from sdpm.engine.html.browser import find_browser
from sdpm.engine.html.browser_check import shoot_document
from sdpm.engine.html.cdp import CdpConnection
from sdpm.engine.interactive import poster
from sdpm.engine.interactive.document import build_document
from sdpm.engine.interactive.poster import take_poster

# conftest sets SDPM_BROWSER=none for every test; these tests restore the environment's.
_ENV_BROWSER = os.environ.get("SDPM_BROWSER")

pytestmark = pytest.mark.skipif(
    os.environ.get("SDPM_TEST_BROWSER") != "1",
    reason="real-browser check: set SDPM_TEST_BROWSER=1 with Chrome or Edge installed")

THEME = {"text": "#FFFFFF", "background": "#102030", "accent1": "#FF0000"}

# A canvas sized the way the guide says, and everything a test reads written on the stage.
PLATE = """<div class="plate">
  <canvas></canvas>
  <button class="go">Go</button>
  <style>
    .plate { background: var(--sdpm-theme-accent1); }
    canvas { position: absolute; left: 0; top: 0; width: 100%; height: 100%; }
    .go { position: absolute; left: 100px; top: 100px; width: 400px; height: 200px; }
  </style>
  <script>
    var canvas = stage.querySelector("canvas");
    canvas.width = Math.round(block.width * block.ratio);
    canvas.height = Math.round(block.height * block.ratio);
    window.shows = 0;
    block.onShow(function () { window.shows++; });
    stage.querySelector(".go").addEventListener("click", function () { window.clicked = true; });
    window.seen = { still: block.still, width: block.width, height: block.height, stage: stage.className };
  </script>
</div>
"""


@pytest.fixture(autouse=True)
def use_browser(monkeypatch, tmp_path):
    """Undo conftest's SDPM_BROWSER=none. Fails (not skips) without a browser, so a CI run
    that lost its browser is red."""
    if _ENV_BROWSER:
        monkeypatch.setenv("SDPM_BROWSER", _ENV_BROWSER)
    else:
        monkeypatch.delenv("SDPM_BROWSER", raising=False)
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    monkeypatch.setattr(poster, "_GIVEN_UP", {})  # what one test gave up on is not the next one's
    if find_browser() is None:
        pytest.fail("SDPM_TEST_BROWSER=1 but no Chrome or Edge found (set SDPM_BROWSER to its path)")


def _document(text: str, deck_dir: Path, *, width: int = 1920, height: int = 1080) -> str:
    built = build_document(text, deck_dir=deck_dir, where="block", width=width, height=height, theme=THEME,
                           fonts={"halfwidth": "Arial", "fullwidth": "Meiryo"})
    assert built.warnings == [], built.warnings
    return built.html


class Page:
    """The host page over CDP; ``view`` reads the block's own window."""

    def __init__(self, cdp: CdpConnection, session: str) -> None:
        self._cdp = cdp
        self._session = session

    def eval(self, expression: str, *, await_promise: bool = False):
        return self._cdp.evaluate(self._session, expression, await_promise=await_promise)

    def view(self, expression: str, *, await_promise: bool = False):
        """``expression`` with ``w`` as the block's window. Read from outside it: the block's
        own policy refuses ``eval`` inside."""
        return self.eval(f"(function(){{var f=document.getElementById('view');"
                         f"var w=f?f.contentWindow:window;return ({expression});}})()",
                         await_promise=await_promise)

    def unpainted(self, seconds: float) -> None:
        """Take the view out of what the page paints for a while, then put it back."""
        self.eval("document.getElementById('view').style.display='none';0")
        time.sleep(seconds)
        self.eval("document.getElementById('view').style.display='';0")

    def click(self, x: float, y: float) -> None:
        for kind in ("mousePressed", "mouseReleased"):
            self._cdp.send("Input.dispatchMouseEvent",
                           {"type": kind, "x": x, "y": y, "button": "left", "clickCount": 1},
                           session=self._session)

    def drag(self, start: tuple[float, float], end: tuple[float, float]) -> None:
        """Press at ``start``, move to ``end`` with the button held, release."""
        for kind, (x, y), held in (("mousePressed", start, 1), ("mouseMoved", end, 1), ("mouseReleased", end, 0)):
            self._cdp.send("Input.dispatchMouseEvent",
                           {"type": kind, "x": x, "y": y, "button": "left", "buttons": held,
                            "clickCount": 0 if kind == "mouseMoved" else 1},
                           session=self._session)


@contextlib.contextmanager
def hosted(html: str, root: Path, *, view: tuple[int, int] = (800, 450), zoom: float = 2.0,
           still: bool = False) -> Iterator[Page]:
    """Put the document in a frame laid out at ``view`` px and drawn ``zoom`` times that size.

    The document is the frame's ``srcdoc``, so the test can read the block's own window (a
    ``file:`` frame is another origin). ``still`` opens the document on its own under
    ``#sdpm-check`` instead, the way the picture is taken.
    """
    (root / "block.html").write_text(html, encoding="utf-8")
    host = ('<!doctype html><meta charset="utf-8"><body style="margin:0;background:#000">'
            f'<iframe id="view" style="border:0;width:{view[0]}px;height:{view[1]}px;'
            f'transform-origin:0 0;transform:scale({zoom})"></iframe>'
            f'<script>document.getElementById("view").srcdoc={json.dumps(html).replace("</", "<" + chr(92) + "/")};'
            '</script>')
    (root / "host.html").write_text(host, encoding="utf-8")
    url = ((root / "block.html").resolve().as_uri() + "#sdpm-check" if still
           else (root / "host.html").resolve().as_uri())
    with browser.local_browser(find_browser(), 1920, 1080) as endpoint, \
            CdpConnection(endpoint.url, endpoint.headers) as cdp:
        target = next(t for t in cdp.send("Target.getTargets")["targetInfos"] if t.get("type") == "page")
        session = cdp.send("Target.attachToTarget", {"targetId": target["targetId"], "flatten": True})["sessionId"]
        cdp.send("Page.enable", session=session)
        cdp.send("Runtime.enable", session=session)
        cdp.send("Page.navigate", {"url": url}, session=session)
        page = Page(cdp, session)
        end = time.monotonic() + 15
        while time.monotonic() < end:
            with contextlib.suppress(Exception):
                if page.view("!!w.__sdpmBlockReady"):
                    break
            time.sleep(0.05)
        assert page.view("w.__sdpmBlockReady.then(function(){return 1;})", await_promise=True) == 1
        yield page


def _rect(page: Page) -> list[float]:
    return page.view("(function(){var r=w.document.querySelector('[data-sdpm-stage]').getBoundingClientRect();"
                     "return [r.left,r.top,r.width,r.height];})()")


class TestTheView:
    def test_a_stage_keeps_its_ratio_in_a_box_of_another(self, tmp_path):
        """PowerPoint for Mac let a block's ratio change. The stage is then scaled until it
        fits and stands in the middle, with a band on either side of it."""
        html = _document(PLATE, tmp_path, width=1080, height=670)
        with hosted(html, tmp_path, view=(324, 335), zoom=2.0) as page:  # a box of 648 x 670
            assert page.view("w.block.scale") == pytest.approx(0.3, abs=1e-3)
            assert _rect(page) == pytest.approx([0, 67, 324, 201], abs=0.5)
            assert page.view("[w.block.width, w.block.height]") == [1080, 670]

    def test_the_stage_fills_a_view_smaller_than_the_block(self, tmp_path):
        with hosted(_document(PLATE, tmp_path), tmp_path) as page:
            assert _rect(page) == pytest.approx([0, 0, 800, 450], abs=0.5)
            assert page.view("w.block.scale") == pytest.approx(800 / 1920, abs=1e-3)
            assert page.view("w.seen") == {"still": False, "width": 1920, "height": 1080, "stage": "plate"}

    def test_a_canvas_is_never_drawn_smaller_than_the_stage(self, tmp_path):
        """PowerPoint was seen laying a full-slide block out at 800x450 and scaling it up: a
        canvas sized from the view would be drawn at 800 px and stretched."""
        with hosted(_document(PLATE, tmp_path), tmp_path) as page:
            assert page.view("w.block.ratio") >= 1
            assert page.view("w.document.querySelector('canvas').width") >= 1920

    def test_a_view_of_another_shape_keeps_the_whole_stage_in_sight(self, tmp_path):
        with hosted(_document(PLATE, tmp_path), tmp_path, view=(1000, 450)) as page:
            assert _rect(page) == pytest.approx([100, 0, 800, 450], abs=0.5)

    def test_the_view_changing_size_refits_the_stage(self, tmp_path):
        with hosted(_document(PLATE, tmp_path), tmp_path) as page:
            page.eval("document.getElementById('view').style.width='1600px';"
                      "document.getElementById('view').style.height='900px';0")
            time.sleep(0.3)
            assert _rect(page) == pytest.approx([0, 0, 1600, 900], abs=0.5)

    def test_a_control_answers_where_it_is_drawn(self, tmp_path):
        """The button is at 100..500 x 100..300 of the stage: 0.4167 of that in the view, twice
        that on the page."""
        with hosted(_document(PLATE, tmp_path), tmp_path) as page:
            page.click(250, 165)
            assert page.view("w.clicked === true")

    def test_the_slides_colours_are_the_blocks(self, tmp_path):
        with hosted(_document(PLATE, tmp_path), tmp_path) as page:
            assert page.view("w.getComputedStyle(w.document.querySelector('.plate')).backgroundColor") == "rgb(255, 0, 0)"
            assert page.view("w.getComputedStyle(w.document.body).backgroundColor") == "rgb(16, 32, 48)"
            assert page.view("w.getComputedStyle(w.document.querySelector('.plate')).color") == "rgb(255, 255, 255)"

    def test_a_script_that_throws_does_not_stop_the_next(self, tmp_path):
        text = "<div><script>nope();</script><script>window.second = true;</script></div>"
        with hosted(_document(text, tmp_path), tmp_path) as page:
            assert page.view("w.second === true")


class TestShown:
    def test_on_show_comes_once_at_the_start(self, tmp_path):
        with hosted(_document(PLATE, tmp_path), tmp_path) as page:
            time.sleep(1.0)
            assert page.view("w.shows") == 1

    def test_on_show_comes_again_when_the_view_is_painted_after_a_pause(self, tmp_path):
        """PowerPoint builds a block before its slide is on screen and no event marks the
        moment it appears; frames starting again after a gap is the sign there is."""
        with hosted(_document(PLATE, tmp_path), tmp_path) as page:
            time.sleep(1.2)
            page.unpainted(1.5)
            time.sleep(1.0)
            assert page.view("w.shows") == 2

    def test_not_once_somebody_has_operated_the_block(self, tmp_path):
        with hosted(_document(PLATE, tmp_path), tmp_path) as page:
            page.click(250, 165)
            assert page.view("w.clicked === true")
            time.sleep(1.2)
            page.unpainted(1.5)
            time.sleep(1.0)
            assert page.view("w.shows") == 1

    def test_the_first_state_is_still_while_the_picture_is_taken(self, tmp_path):
        with hosted(_document(PLATE, tmp_path), tmp_path, still=True) as page:
            assert page.view("w.seen.still") is True
            assert page.view("w.shows") == 1


def _a_font_file() -> Path | None:
    """Any TrueType or OpenType font of this machine (fontconfig), for the font test."""
    try:
        listed = subprocess.run(["fc-list", ":", "file"], capture_output=True, text=True, timeout=20).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    for line in listed.splitlines():
        path = Path(line.split(":")[0].strip())
        if path.suffix.lower() in (".ttf", ".otf") and path.is_file() and path.stat().st_size < 2_000_000:
            return path
    return None


class TestFont:
    def test_a_deck_font_loads_without_a_data_url(self, tmp_path):
        """PowerPoint's web view takes no font from a ``data:`` URL. The rule is out of the
        CSS, the font is in ``document.fonts``, and the document's own policy (no font from
        any URL) was not broken to get it there."""
        font = _a_font_file()
        if font is None:
            pytest.skip("no TrueType or OpenType font found through fc-list")
        (tmp_path / "fonts").mkdir()
        (tmp_path / "fonts" / f"plate{font.suffix}").write_bytes(font.read_bytes())
        text = ('<div class="t">Plate<style>@font-face { font-family: "Plate Face"; '
                f'src: url("fonts/plate{font.suffix}"); font-weight: 700; }}'
                '.t { font: 700 40px "Plate Face"; }</style>'
                "<script>window.atStart = document.fonts.check('700 40px \"Plate Face\"');</script></div>")
        html = _document(text, tmp_path)
        assert "@font-face" not in html
        with hosted(html, tmp_path) as page:
            assert page.view("w.atStart") is True  # in before the block's script runs
            faces = page.view("Array.from(w.document.fonts).map(function(f){return [f.family,f.weight,f.status];})")
            assert ["Plate Face", "700", "loaded"] in [[f[0].strip('"'), f[1], f[2]] for f in faces]
        shot = shoot_document(html, size=(960, 540))
        assert shot["status"] == "ok", shot


class TestPicture:
    def test_the_picture_is_the_blocks_first_state(self, tmp_path):
        html = _document(PLATE, tmp_path, width=880, height=660)
        shot = shoot_document(html, size=(880, 660), long_edge=1760)
        assert shot["status"] == "ok" and shot["errors"] == []
        image = Image.open(io.BytesIO(shot["png"])).convert("RGB")
        assert image.size == (1760, 1320)
        assert image.getpixel((1700, 1300)) == (255, 0, 0)  # the stage's ground, to the corner

    def test_a_transition_that_starts_another_is_taken_at_the_end_of_both(self, tmp_path):
        """Finishing the first transition moves ``--x`` to its end, which starts the box's own
        transform transition; the picture waits for that one too (a stack of layers spread by
        a registered length, each with its own transition, was taken still stacked)."""
        text = """<div>
          <div class="track"><div class="box"></div></div>
          <style>
            @property --x { syntax: "<length>"; inherits: true; initial-value: 0px; }
            .track { position: absolute; inset: 0; --x: 0px; transition: --x 1.4s; }
            .track.open { --x: 800px; }
            .box { position: absolute; left: 0; top: 0; width: 100px; height: 100px; background: #00FF00;
              transform: translateX(var(--x)); transition: transform 0.5s; }
          </style>
          <script>
            var track = stage.querySelector(".track");
            track.getBoundingClientRect(); track.classList.add("open");
          </script>
        </div>"""
        shot = shoot_document(_document(text, tmp_path, width=960, height=540), size=(960, 540))
        assert shot["status"] == "ok", shot
        image = Image.open(io.BytesIO(shot["png"])).convert("RGB")
        assert image.getpixel((850, 50)) == (0, 255, 0)  # at its end
        assert image.getpixel((50, 50)) != (0, 255, 0)  # not at its start

    def test_the_world_land_map_draws_on_a_projection(self, tmp_path):
        text = ("<div data-libs='d3 world'><script>"
                "window.got = [world.land.type, world.land.features.length > 0,"
                " typeof d3.geoPath(d3.geoOrthographic())(world.land)];</script></div>")
        with hosted(_document(text, tmp_path), tmp_path) as page:
            assert page.view("w.got") == ["FeatureCollection", True, "string"]

    def test_a_script_error_is_reported_and_the_picture_is_still_taken(self, tmp_path):
        text = "<div style='background:#00FF00'><script>notDefinedFunction();</script></div>"
        shot = shoot_document(_document(text, tmp_path), size=(960, 540))
        assert shot["status"] == "issues" and shot["png"]
        assert any("notDefinedFunction is not defined" in e["message"] for e in shot["errors"])

    def test_a_document_written_by_hand_is_taken_too(self, tmp_path):
        html = "<!doctype html><html><body style='margin:0;background:#0000FF'><p>x</p></body></html>"
        shot = shoot_document(html, size=(640, 360))
        assert shot["status"] == "ok"
        assert Image.open(io.BytesIO(shot["png"])).convert("RGB").getpixel((600, 300)) == (0, 0, 255)

    def test_nothing_is_fetched(self, tmp_path):
        text = ("<div><script>window.got = 'pending';"
                "fetch('https://example.com/').then(function(){window.got='reached';},"
                "function(){window.got='refused';});</script>"
                "<img src='data:image/gif;base64,R0lGODlhAQABAAAAACw='></div>")
        with hosted(_document(text, tmp_path), tmp_path) as page:
            time.sleep(0.5)
            assert page.view("w.got") == "refused"

    def test_a_fragment_that_reaches_for_the_network_is_reported_by_its_own_policy(self, tmp_path):
        """The wrapper's policy is in force in the browser that takes the picture, which is
        where it earns its keep: a load from outside comes back as an error the build
        reports, and never becomes a request. (PowerPoint for the web was measured to apply
        its own policy and not this one: ``eval`` ran there in a wrapped block.)"""
        text = ("<div><script>fetch('https://example.com/').catch(function(){});"
                "new Image().src='https://example.com/a.png';"
                "try{window.evaluated=eval('1+1');}catch(e){window.evaluated='refused';}"
                "stage.textContent=window.evaluated;</script></div>")
        shot = shoot_document(_document(text, tmp_path), size=(640, 360))
        said = " | ".join(e["message"] for e in shot["errors"])
        assert shot["status"] == "issues" and shot["png"]
        assert "Content Security Policy" in said
        # every address the errors name is the one the block reached for
        assert {urlsplit(url).hostname for url in re.findall(r"https://[^\s'\"]+", said)} == {"example.com"}
        assert shot["blocked_requests"] == 0
        with hosted(_document(text, tmp_path), tmp_path) as page:
            assert page.view("w.evaluated") == "refused"

    def test_a_complete_document_that_reaches_for_the_network_is_counted(self, tmp_path):
        """No policy of the build's is in a complete document, so its requests are made;
        the browser fails each one and the count is what the build can say."""
        html = ("<!doctype html><html><body style='margin:0;background:#00FF00'><script>"
                "fetch('https://example.com/').catch(function(){});"
                "new Image().src='https://example.com/a.png';</script></body></html>")
        shot = shoot_document(html, size=(640, 360))
        assert shot["png"] and shot["blocked_requests"] >= 2
        taken = take_poster(html, width=640, height=360, where="page02(a) includes/a.html")
        assert any("request(s) to the network while its picture was taken" in w for w in taken.warnings)
        assert Image.open(io.BytesIO(taken.png)).convert("RGB").getpixel((600, 300)) == (0, 255, 0)

    def test_a_script_that_never_returns_is_given_up_on_and_not_tried_again(self, tmp_path, monkeypatch):
        """Such a script is already running while the document is being set, so the wait is
        cut when the browser is up, not when the document is in. And the same document is
        not waited for twice: every build of the deck would pay it."""
        monkeypatch.setattr(browser_check, "FIRST_STATE_TIMEOUT", 3.0)
        html = _document("<div><script>while (true) {}</script></div>", tmp_path)
        started = time.monotonic()
        shot = shoot_document(html, size=(640, 360))
        assert shot["status"] == "timeout" and shot["stuck"] and shot["png"] is None
        assert time.monotonic() - started < 15
        first = take_poster(html, width=640, height=360, where="page02(a) includes/a.html")
        started = time.monotonic()
        again = take_poster(html, width=640, height=360, where="page02(a) includes/a.html")
        assert time.monotonic() - started < 1
        assert not first.taken and not again.taken
        assert "not tried again until the file changes or sdpm is started again" in again.warnings[0]
        assert not list((tmp_path / "cache").rglob("*.stuck"))  # remembered, not written down

    def test_a_block_that_reloads_itself_gets_no_picture_of_an_empty_page(self, tmp_path):
        """Here a reload leaves an empty page, and an empty page is ready at once: the
        picture was a white rectangle, taken without a word and kept."""
        text = "<div style='background:#00AA00'><script>if (!window.name) { window.name = 'x'; location.reload(); }</script></div>"
        shot = shoot_document(_document(text, tmp_path), size=(640, 360))
        assert shot["status"] == "navigated" and shot["stuck"] and shot["png"] is None

    def test_a_dialog_is_answered_and_named(self, tmp_path):
        """An alert nobody answers stops the page until the deadline."""
        text = "<div style='background:#00AA00'><script>alert('hello'); window.after = true;</script></div>"
        started = time.monotonic()
        shot = shoot_document(_document(text, tmp_path), size=(640, 360))
        assert shot["status"] == "ok" and shot["dialogs"] == ["alert"]
        assert Image.open(io.BytesIO(shot["png"])).convert("RGB").getpixel((600, 300)) == (0, 170, 0)
        assert time.monotonic() - started < 10

    def test_a_frame_the_block_adds_is_counted(self, tmp_path):
        text = ("<div><script>var f = document.createElement('iframe'); f.srcdoc = '<p>x</p>';"
                "stage.appendChild(f);</script></div>")
        html = _document(text, tmp_path)
        assert shoot_document(html, size=(640, 360))["frames"] == 1
        taken = take_poster(html, width=640, height=360, where="page02(a) includes/a.html")
        assert any("holds a frame" in w for w in taken.warnings)

    def test_a_build_takes_the_picture_once(self, tmp_path):
        html = _document(PLATE, tmp_path)
        first = take_poster(html, width=1920, height=1080, where="block")
        assert first.taken and first.warnings == []
        assert Image.open(io.BytesIO(first.png)).size == (1920, 1080)
        started = time.monotonic()
        again = take_poster(html, width=1920, height=1080, where="block")
        assert again.png == first.png and time.monotonic() - started < 0.5


# ── the guide's own example ───────────────────────────────────────────────

class TestTheGuidesExample:
    """The example in ``slide-json-html-block`` is what a composer starts from: a canvas
    drawn every frame, a drag, an opening movement. It is run here as it stands in the
    guide, so that it cannot stop working while the guide still shows it."""

    GUIDE = Path(__file__).resolve().parent.parent / "sdpm" / "references" / "guides" / "slide-json-html-block.md"
    SIZE = (1080, 670)  # the box of the guide's element
    # The colour of the canvas where the mark stands when it has arrived, as [r, g, b, a].
    ARRIVED = ("(function(){var c=w.document.querySelector('canvas'),r=w.block.ratio;"
               "var d=c.getContext('2d').getImageData(Math.round(982*r),Math.round(335*r),1,1).data;"
               "return [d[0],d[1],d[2],d[3]];})()")
    MARK = [255, 0, 0, 255]  # THEME's accent1

    def _html(self, tmp_path) -> str:
        [example] = re.findall(r"```html\n(.*?)```", self.GUIDE.read_text(encoding="utf-8"), flags=re.S)
        return _document(example, tmp_path, width=self.SIZE[0], height=self.SIZE[1])

    def test_its_picture_is_the_finished_state_and_does_not_move(self, tmp_path):
        with hosted(self._html(tmp_path), tmp_path, still=True) as page:
            assert page.view(self.ARRIVED) == self.MARK
            time.sleep(0.4)
            assert page.view(self.ARRIVED) == self.MARK

    def test_it_moves_when_it_comes_on_screen_and_answers_a_drag(self, tmp_path):
        """Laid out at half its size and drawn twice that, as PowerPoint does, so a point of
        the page is the same point of the stage."""
        with hosted(self._html(tmp_path), tmp_path, view=(540, 335), zoom=2.0) as page:
            time.sleep(0.3)
            assert page.view(self.ARRIVED) != self.MARK  # on its way: the opening movement
            page.drag((60, 335), (20, 335))  # far left: the shortest delay, about 1.2 s
            time.sleep(0.2)
            assert page.view(self.ARRIVED) != self.MARK  # it set off again
            time.sleep(1.8)
            assert page.view(self.ARRIVED) == self.MARK
