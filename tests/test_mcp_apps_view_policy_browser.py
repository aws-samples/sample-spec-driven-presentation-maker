# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""The deck viewer's own policy holds under a host that gives the view none.

``mcp_app_host`` sends no Content-Security-Policy, so whatever is refused here is refused by
the view's ``<meta>`` (``mcp-view`` in engine/html/outer_page_csp.json), which every block's
``srcdoc`` frame inherits. Each block is a complete document, the kind an import writes and
the build adds no policy to. A refusal is read from the ``securitypolicyviolation`` event:
the test browser has no network, so a request that went out would fail too, but with no
event. A block the build wraps still runs under it:
``test_mcp_apps_view_blocks_browser.py::…::test_a_document_the_build_wraps_runs_as_the_build_wrote_it``.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import deck_surface_dom as dom
import pytest
from mcp_app_host import mounted
from deck_viewer_answers import BLOCK_SLUGS, BOX, SAYS_EVERY_MS, needs_surface
from deck_viewer_answers import block_answers as _answers
from test_mcp_apps_view_surface_browser import full_screen_and_back, save_the_outline, send_a_comment, surface_answers, visit_the_tabs

from sdpm.engine.html.browser import find_browser
from sdpm.tools import apps

pytestmark = pytest.mark.skipif(
    os.environ.get("SDPM_TEST_BROWSER") != "1" and find_browser() is None,
    reason="no Chrome or Edge on this machine (SDPM_TEST_BROWSER=1 makes this a failure)",
)

_ENV_BROWSER = os.environ.get("SDPM_BROWSER")
ELSEWHERE = "https://example.com/elsewhere"


@pytest.fixture(autouse=True)
def use_browser(monkeypatch):
    """Undo conftest's SDPM_BROWSER=none. Fails (not skips) without a browser."""
    if _ENV_BROWSER:
        monkeypatch.setenv("SDPM_BROWSER", _ENV_BROWSER)
    else:
        monkeypatch.delenv("SDPM_BROWSER", raising=False)
    if os.environ.get("SDPM_TEST_BROWSER") == "1" and find_browser() is None:
        pytest.fail("SDPM_TEST_BROWSER=1 but no Chrome or Edge found (set SDPM_BROWSER to its path)")


def _document(name: str, script: str) -> str:
    """A complete document that runs ``script`` and says, every ``SAYS_EVERY_MS``, what
    ``result`` holds and which directives refused something in it."""
    return (
        '<!doctype html><html><head><meta charset="utf-8"></head><body><p>block</p><script>'
        "var result=null,refused=[];"
        "document.addEventListener('securitypolicyviolation',function(e){refused.push(e.effectiveDirective)});"
        f"{script}"
        "setInterval(function(){top.postMessage({said:" + json.dumps(name) + ",result:result,refused:refused},'*')},"
        f"{SAYS_EVERY_MS});</script></body></html>"
    )


def _on_gauge(host, answers: dict) -> None:
    """Open the deck, start listening to what the view refuses, and go to the block's slide."""
    host.set_width(770)
    dom.started(host, answers["deck"]["deck_id"])
    host.eval("window.viewRefused = [];"
              "frame.contentDocument.addEventListener('securitypolicyviolation', function (e) {"
              " window.viewRefused.push([e.effectiveDirective, e.blockedURI]); }); true")
    dom.go(host, "gauge", BLOCK_SLUGS)


@needs_surface
def test_the_view_carries_its_policy_where_the_host_gives_none(tmp_path: Path) -> None:
    answers = _answers()
    with mounted(apps.view_html(apps.DECK_VIEWER, built=True), tmp_path, answers=answers) as host:
        meta = host.eval("frame.contentDocument.querySelector('meta[http-equiv=\"Content-Security-Policy\"]').content")
        assert meta == apps.view_policy()


@needs_surface
def test_a_complete_document_cannot_send_its_frame_to_another_site(tmp_path: Path) -> None:
    """The view's frame-src refuses it (the event names only the origin, a browser's rule
    for a cross-origin navigation)."""
    away = _document("away", f"result='loaded';setTimeout(function(){{location.href={json.dumps(ELSEWHERE)}}},300);")
    answers = _answers({"gauge": [(BOX, away)]})
    with mounted(apps.view_html(apps.DECK_VIEWER, built=True), tmp_path, answers=answers) as host:
        _on_gauge(host, answers)
        assert host.frame_said("away", "said.result === 'loaded'") is not None, host.log()
        assert host.wait("window.viewRefused.some(function (v) { return v[0] === 'frame-src'"
                         " && v[1] === 'https://example.com'; })"), host.eval("JSON.stringify(window.viewRefused)")


@needs_surface
def test_a_complete_document_loads_nothing_from_the_network(tmp_path: Path) -> None:
    net = _document("net", "result='sent';"
                           "fetch('https://example.com/f').catch(function(){});"
                           "new Image().src='https://example.com/i.png';")
    answers = _answers({"gauge": [(BOX, net)]})
    with mounted(apps.view_html(apps.DECK_VIEWER, built=True), tmp_path, answers=answers) as host:
        _on_gauge(host, answers)
        said = host.frame_said("net", "said.refused.indexOf('connect-src') >= 0 && said.refused.indexOf('img-src') >= 0")
        assert said is not None, host.frame_says("net")


@needs_surface
def test_eval_does_not_run_in_a_block(tmp_path: Path) -> None:
    """No 'unsafe-eval' in the view's policy: a block that calls eval (PowerPoint was seen
    running one, the note in interactive/document.py) gets an EvalError in the viewer."""
    calls = _document("eval", "try{result='ran: '+eval('6*7')}catch(e){result='refused: '+e.name}")
    answers = _answers({"gauge": [(BOX, calls)]})
    with mounted(apps.view_html(apps.DECK_VIEWER, built=True), tmp_path, answers=answers) as host:
        _on_gauge(host, answers)
        said = host.frame_said("eval", "said.result !== null")
        assert said is not None, host.log()
        assert said["result"] == "refused: EvalError", said
        assert "script-src" in said["refused"], said


# --- the generated deck viewer (make views; served with SDPM_DECK_VIEWER=surface) -----------


def _shows(host, selector: str, count: int = 1) -> bool:
    return bool(host.wait(f"window.viewCount({json.dumps(selector)}) === {count}"))


def _logged(host, line: str) -> bool:
    return bool(host.wait(f"window.hostLog.indexOf({json.dumps(line)}) >= 0"))


def _use_the_generated_view(host, answers: dict) -> None:
    """What a reader does with the generated view today: hand it the deck, leave it 3 s, open
    and close the settings, choose another language and then the default, fold and unfold, go
    to full screen and back, and reload."""
    host.tool_result({"structuredContent": {"deck_id": answers["deck"]["deck_id"], "tab": "slides"}})
    assert _shows(host, dom.root_in("ready")), host.log()
    host.settle(3.0)

    lang = "frame.contentDocument.documentElement.lang"
    assert host.click(dom.CHROME["settings"]), host.log()
    assert _shows(host, dom.CHROME["settings-panel"]), host.log()
    # Japanese, or English where the browser's own language already is Japanese.
    was = host.eval(lang)
    other = "en" if was == "ja" else "ja"
    assert host.choose(dom.CHROME["lang"], other) == other
    assert host.wait(f"{lang} === {json.dumps(other)}"), host.log()
    assert host.choose(dom.CHROME["lang"], "default") == "default"
    assert host.wait(f"{lang} === {json.dumps(was)}"), (was, host.eval(lang))
    assert host.click(dom.CHROME["settings"]), host.log()
    assert _shows(host, dom.CHROME["settings-panel"], 0), host.log()

    collapsed = f'{dom.ROOT}[data-collapsed="true"]'
    assert host.click(dom.CHROME["fold"]), host.log()
    assert _shows(host, collapsed), host.log()
    assert host.click(dom.CHROME["fold"]), host.log()
    assert _shows(host, collapsed, 0), host.log()

    assert host.click(dom.CHROME["fullscreen"]), host.log()
    assert _logged(host, "display mode fullscreen"), host.log()
    assert _shows(host, f'{dom.ROOT}[data-placement="fill"]'), host.log()
    assert host.click(dom.CHROME["fullscreen"]), host.log()
    assert _logged(host, "display mode inline"), host.log()
    assert _shows(host, f'{dom.ROOT}[data-placement="content"]'), host.log()

    asked = host.log().count("tools/call deck")
    assert host.click(dom.CHROME["reload"]), host.log()
    assert host.wait(f"window.hostLog.filter(function (l) {{ return l === 'tools/call deck'; }}).length > {asked}"), \
        host.log()
    assert _shows(host, dom.root_in("ready")), host.log()
    host.settle()


def test_the_generated_view_loads_and_is_used_with_no_refusal_and_no_error(tmp_path: Path) -> None:
    answers = _answers()
    with mounted(apps.view_html(apps.DECK_VIEWER, built=True), tmp_path, answers=answers, watch=True) as host:
        meta = host.eval("frame.contentDocument.querySelector('meta[http-equiv=\"Content-Security-Policy\"]').content")
        assert meta == apps.view_policy()
        _use_the_generated_view(host, answers)
        assert host.view_problems() == []


def test_the_host_hears_nothing_from_the_view_but_the_protocol(tmp_path: Path) -> None:
    """Only bridge.js talks to the host; React's scheduler and the surface's own frames (the
    HTML blocks, the sample slides) post messages too, and none of them may reach it: through
    the settings, folding, full screen, the four tabs, a comment sent and an outline saved
    (design §10.2)."""
    answers = surface_answers()
    with mounted(apps.view_html(apps.DECK_VIEWER, built=True), tmp_path, answers=answers) as host:
        _use_the_generated_view(host, answers)
        visit_the_tabs(host)
        send_a_comment(host)
        save_the_outline(host)
        full_screen_and_back(host)
        assert host.foreign() == []
