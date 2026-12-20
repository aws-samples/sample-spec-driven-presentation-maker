# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""A style's HTML loads nothing from outside in the MCP Apps views, in a real browser.

Run by the browser job (``SDPM_TEST_BROWSER=1``). The styles are the payloads in
tests/fixtures/style_frame/payloads.json: the HTML that got past the PR 2 style check in its
review and made Chrome fetch outside URLs, and what only a policy can stop. Their URLs point at
``https://e.example/<id>``. The host here gives the view no policy, so what holds is the view's
own and the one every style frame opens with (``style-frame`` in
engine/html/outer_page_csp.json): ``bridge.styleSlide`` puts it in the style gallery's,
the deck surface's ``ScaledFrame`` in the deck viewer's.

What the browser asks the network for is read with the DevTools ``Fetch`` domain on the
browser's own session, which sees every page and frame: a request a policy refuses never gets
there, one that would go out does (and is answered with an error; the test browser has no
network anyway). Every test also shows the same documents without the policy, in frames with the
same sandbox on the host page, and waits for every payload that loads without one
(``loadsWithoutPolicy``): what the test would have seen before.

Surfaces: the style gallery's cards and a style's slides (M1); the deck viewer's Art direction
tab (M2), a style holding every payload as a slide, and each pass-5 payload as a whole document.
"""

from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path

import pytest
from mcp_app_host import mounted
from test_mcp_apps_view_art_browser import SAMPLE_FRAMES, _deck_with, _open_art, _started

from sdpm.engine.html.browser import find_browser
from sdpm.tools import apps
from sdpm.tools.apps import gallery

pytestmark = pytest.mark.skipif(
    os.environ.get("SDPM_TEST_BROWSER") != "1",
    reason="real-browser check: set SDPM_TEST_BROWSER=1 with Chrome or Edge installed")

_ENV_BROWSER = os.environ.get("SDPM_BROWSER")
DOC = "document.getElementById('frame').contentDocument"
OUT = "https://e.example"
_FIXTURE = Path(__file__).resolve().parent / "fixtures" / "style_frame" / "payloads.json"
PAYLOADS = json.loads(_FIXTURE.read_text(encoding="utf-8"))["payloads"]
META = f'<meta http-equiv="Content-Security-Policy" content="{apps.style_frame_policy()}">'
SETTLE_S = 1.5


@pytest.fixture(autouse=True)
def use_browser(monkeypatch):
    """Undo conftest's SDPM_BROWSER=none. Fails (not skips) without a browser."""
    if _ENV_BROWSER:
        monkeypatch.setenv("SDPM_BROWSER", _ENV_BROWSER)
    else:
        monkeypatch.delenv("SDPM_BROWSER", raising=False)
    if os.environ.get("SDPM_TEST_BROWSER") == "1" and find_browser() is None:
        pytest.fail("SDPM_TEST_BROWSER=1 but no Chrome or Edge found (set SDPM_BROWSER to its path)")


def _whole(p: dict) -> str:
    return p["html"].replace("{OUT}", OUT)


def _in_slide(p: dict) -> str:
    """The payload as a slide; its ``</body>`` would end the slide early (``style_display_parts``)."""
    return '<div class="slide">' + _whole(p).replace("</body>", "") + "</div>"


def _one_slide(p: dict) -> str:
    return f"<!DOCTYPE html><html><head><title>{p['id']}</title></head><body>{_in_slide(p)}</body></html>"


def _all_slides() -> str:
    return ("<!DOCTYPE html><html><head><title>slides</title></head><body>"
            + "\n".join(_in_slide(p) for p in PAYLOADS) + "</body></html>")


def _ids(doc: str) -> set[str]:
    """The payload ids a document's URLs name."""
    return set(re.findall(re.escape(OUT) + r"/([\w-]+)", doc))


class Requests:
    """Every request the browser sends to the network, from any page or frame
    (``Fetch.requestPaused`` on the browser's own session), each answered with an error."""

    def __init__(self, host) -> None:
        self.urls: list[str] = []
        cdp = host._cdp

        def on_event(event: dict) -> None:
            if event.get("method") == "Fetch.requestPaused":
                params = event["params"]
                self.urls.append(params["request"]["url"])
                cdp.post("Fetch.failRequest", {"requestId": params["requestId"], "errorReason": "Failed"},
                         session=event.get("sessionId"))

        cdp.on_event = on_event
        cdp.send("Fetch.enable", {"patterns": [{"urlPattern": "*"}]})

    def outside(self) -> list[str]:
        return [u for u in self.urls if u.startswith(OUT)]

    def heard(self) -> set[str]:
        return _ids(" ".join(self.outside()))

    def forget(self) -> None:
        self.urls.clear()


def _frames(host, selector: str) -> list[dict]:
    """``{srcdoc, sandbox}`` of every frame of the view that ``selector`` finds."""
    return json.loads(host.eval(
        "JSON.stringify(Array.prototype.map.call(" + DOC + f".querySelectorAll({json.dumps(selector)}),"
        "function(f){return {srcdoc: f.getAttribute('srcdoc'), sandbox: f.getAttribute('sandbox')}}))"))


def _holds(host, requests: Requests, shown: list[dict], surface: str, *, control: bool = True) -> None:
    """Each frame's document opens with the policy, after a doctype it starts with, and no
    request goes out. Without the policy, on the host page, the payloads that load without one
    do (``control``: there is one among them)."""
    assert shown, f"{surface}: no style frame"
    for frame in shown:
        doc = frame["srcdoc"]
        assert META in doc, f"{surface}: a frame without the policy"
        assert doc.find(META) == 0 or doc[:doc.find(META)].lstrip("\t\n\f\r ").lower().startswith("<!doctype"), \
            f"{surface}: something before the policy: {doc[:200]}"
        assert frame["sandbox"] == "", f"{surface}: a style frame that is not fully sandboxed"
    time.sleep(SETTLE_S)
    host.eval("0")  # read the events that came meanwhile
    assert requests.outside() == [], f"{surface}: {requests.outside()}"

    expected = {i for f in shown for i in _ids(f["srcdoc"])} & {p["id"] for p in PAYLOADS if p["loadsWithoutPolicy"]}
    assert expected or not control, f"{surface}: no payload that would load"
    controls = [{"srcdoc": f["srcdoc"].replace(META, ""), "sandbox": f["sandbox"]} for f in shown]
    host.eval("(function(docs){docs.forEach(function(d){var f=document.createElement('iframe');"
              "f.setAttribute('sandbox',d.sandbox);f.setAttribute('data-control','');f.srcdoc=d.srcdoc;"
              f"document.body.appendChild(f)}})}})({json.dumps(controls)});0")
    end = time.monotonic() + 20
    while expected - requests.heard() and time.monotonic() < end:
        host.eval("0")
        time.sleep(0.1)
    assert expected - requests.heard() == set(), f"{surface}: the control did not load {expected - requests.heard()}"
    host.eval("document.querySelectorAll('iframe[data-control]').forEach(function(f){f.remove()});0")
    requests.forget()


def _parts(htmls: list[str]) -> list[dict]:
    return gallery.display_parts(htmls)


#: How many cards one gallery is given. The time the gallery takes to draw its cards grows
#: faster than their count (93 at once kept a CI runner's page busy past CDP's 15 s), so the
#: payloads come in galleries of this many.
CARDS = 24


def _galleries() -> list[dict[str, str]]:
    """Every payload as a whole style and as the one slide of a style, in galleries of at most
    ``CARDS`` cards; the last also holds ``sfp-slides``, every payload as a slide of its own."""
    styles = {f"sfp-w-{p['id']}": _whole(p) for p in PAYLOADS}
    styles |= {f"sfp-s-{p['id']}": _one_slide(p) for p in PAYLOADS}
    styles["sfp-slides"] = _all_slides()
    items = list(styles.items())
    return [dict(items[i:i + CARDS]) for i in range(0, len(items), CARDS)]


@pytest.mark.parametrize("index", range(len(_galleries())))
def test_m1_the_style_gallery(tmp_path: Path, index: int) -> None:
    """One gallery of payload cards (``_galleries``); the last then opens ``sfp-slides``."""
    styles = _galleries()[index]
    names = list(styles)
    previews = {"previews": dict(zip(names, _parts(list(styles.values())))), "missing": []}
    listing = {"styles": [{"name": n, "description": "A payload.", "kind": "user"} for n in names]}
    with mounted(apps.view_html(apps.GALLERY), tmp_path, answers={"style_previews": previews},
                 window=(1000, 900)) as host:
        requests = Requests(host)
        host.tool_result({"structuredContent": listing})
        assert host.wait(f'window.viewCount("#grid .thumb iframe") === {len(names)}', 30), "previews did not arrive"
        _holds(host, requests, _frames(host, "#grid .thumb iframe"), f"M1 cards {index}")
        if "sfp-slides" not in styles:
            return

        assert host.click('.card[data-style="sfp-slides"] button[data-action="all"]')
        assert host.wait(f'window.viewCount("#detail .slides iframe") === {len(PAYLOADS)}'), "the slides did not draw"
        _holds(host, requests, _frames(host, "#detail .slides iframe"), "M1 slides")


def test_m2_the_deck_viewers_art_direction_of_many_slides(tmp_path: Path) -> None:
    view, answers = _deck_with(_all_slides())
    with mounted(apps.view_html(apps.DECK_VIEWER), tmp_path, answers=answers) as host:
        requests = Requests(host)
        _started(host, view)
        requests.forget()
        _open_art(host, len(PAYLOADS))
        _holds(host, requests, _frames(host, SAMPLE_FRAMES), "M2 slides")


@pytest.mark.parametrize("payload", [p for p in PAYLOADS if p["id"].startswith("p5-")], ids=lambda p: p["id"])
def test_m2_the_deck_viewers_art_direction_of_a_whole_document(tmp_path: Path, payload: dict) -> None:
    """The review's last payloads (pass 5), each the deck's whole art direction. Every payload
    is a slide of the art direction above, and a whole style in the gallery (M1); one view per
    document is what costs here."""
    view, answers = _deck_with(_whole(payload))
    with mounted(apps.view_html(apps.DECK_VIEWER), tmp_path, answers=answers) as host:
        requests = Requests(host)
        _started(host, view)
        requests.forget()
        _open_art(host, 1)
        _holds(host, requests, _frames(host, SAMPLE_FRAMES), f"M2 {payload['id']}",
               control=payload["loadsWithoutPolicy"])
