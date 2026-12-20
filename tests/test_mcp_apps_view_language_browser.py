# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""The views in Japanese or English, in a real browser.

Run by the browser job (``SDPM_TEST_BROWSER=1``). What cannot be seen without laying the
views out: the reader's choice reaches every part of a view, including the parts drawn before
the deck arrives and the parts redrawn after it; and the deck's own content — a brief, an
outline, a slug, a style's name — is left in the language its author wrote it in.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest
from mcp_app_host import mounted
from deck_viewer_answers import SIXTEEN_NINE_BOX
from deck_viewer_answers import SPEC_BRIEF as BRIEF
from deck_viewer_answers import SPEC_OUTLINE as OUTLINE
from deck_viewer_answers import SPEC_SLUGS as SLUGS
from deck_viewer_answers import answers as _answers
from deck_viewer_answers import payloads as _payloads

from sdpm.engine.html.browser import find_browser
from sdpm.tools import apps

real_browser = pytest.mark.skipif(
    os.environ.get("SDPM_TEST_BROWSER") != "1",
    reason="real-browser check: set SDPM_TEST_BROWSER=1 with Chrome or Edge installed")

_ENV_BROWSER = os.environ.get("SDPM_BROWSER")

STYLES = {"styles": [{"name": "aws-sa-bloom", "slides": ["<html><body>one</body></html>"]}]}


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


def _chrome(host) -> list[str]:
    """Every word the view's own chrome is showing, so a language can be told from the other
    without naming each control."""
    return json.loads(host.eval(
        'JSON.stringify(Array.prototype.map.call('
        'document.getElementById("frame").contentDocument'
        '.querySelectorAll("header button, header option, .doc-bar button, '
        '#ed-notes .pill, #check .note, .ol-more, #raw summary, .row button, .row .hint"),'
        'function (n) { return n.textContent.trim(); }).filter(function (w) { return w; }))'))


@real_browser
def test_the_reader_chooses_japanese_or_english(tmp_path: Path) -> None:
    """The choice reaches the whole view at once: the chrome drawn at the start, each tab's
    own row, and the words the editor puts up as it is used."""
    view, previews = _payloads(SIXTEEN_NINE_BOX, SLUGS, declare_size=True,
                               outline=OUTLINE, brief=BRIEF)
    with mounted(apps.view_html(apps.DECK_VIEWER), tmp_path, answers=_answers(view, previews)) as host:
        host.tool_result({"structuredContent": {"deck_id": view["deck_id"], "tab": "outline"}})
        assert host.wait(f'window.viewCount(".ol-slide") === {len(SLUGS)}')
        host.settle(0.3)
        assert host.attr("html", "lang") == "en"
        english = _chrome(host)
        assert "Edit" in english and "Outline looks good" in english

        assert host.choose("#lang", "ja") == "ja"
        assert host.wait('window.viewAttr("html","lang") === "ja"'), "the page is not marked Japanese"
        host.settle(0.3)
        japanese = _chrome(host)
        assert "編集" in japanese and "このアウトラインで進める" in japanese
        assert "Edit" not in japanese and "Outline looks good" not in japanese
        # The editor is drawn after the choice, and says the same language.
        assert host.click("#outline-edit")
        assert host.wait(f'window.viewCount(".card") === {len(SLUGS)}')
        editor = _chrome(host)
        assert "編集をエージェントへ送る" in editor and "やめる" in editor
        assert not [word for word in editor if word in ("Send outline edits", "Cancel")], editor

        # And back: nothing is one-way.
        assert host.click("#outline-cancel")
        assert host.choose("#lang", "en") == "en"
        assert host.wait('window.viewAttr("html","lang") === "en"')
        host.settle(0.3)
        assert "Edit" in _chrome(host)


@real_browser
def test_the_hosts_language_is_followed_when_it_changes_and_the_view_is_left_alone_when_it_does_not(
        tmp_path: Path) -> None:
    """A view on Default takes the host's language when the host changes it. A change of
    the host's context that is not one of language (its theme, its display mode) draws
    nothing again: a slide drawn again starts its HTML blocks over."""
    view, previews = _payloads(SIXTEEN_NINE_BOX, SLUGS, declare_size=True, outline=OUTLINE, brief=BRIEF)
    with mounted(apps.view_html(apps.DECK_VIEWER), tmp_path, answers=_answers(view, previews)) as host:
        host.tool_result({"structuredContent": {"deck_id": view["deck_id"], "tab": "slides"}})
        assert host.wait("window.viewCount('#stage > iframe') > 0"), "no slide was drawn"
        host.settle(0.3)
        assert host.attr("html", "lang") == "en"
        # A mark on the slide's own frame, which a redraw of the slide would not carry over.
        mark = "document.getElementById('frame').contentDocument.querySelector('#stage > iframe').dataset"
        host.eval(mark + ".kept = '1';0")

        host.context(theme="light")
        host.context(displayMode="fullscreen")
        host.context(displayMode="inline")
        host.settle(0.4)
        assert host.attr("html", "lang") == "en"
        assert host.eval(mark + ".kept") == "1", "the slide was drawn again for a change that was not of language"

        host.context(locale="ja-JP")
        assert host.wait('window.viewAttr("html","lang") === "ja"'), "the host's language was not followed"
        host.settle(0.3)
        assert "コメント" in host.text("#mark-tool")
        # The reader's own choice is not the host's to change.
        assert host.choose("#lang", "en") == "en"
        host.context(locale="ja-JP", theme="dark")
        host.settle(0.3)
        assert host.attr("html", "lang") == "en"


@real_browser
def test_the_decks_own_words_are_left_alone(tmp_path: Path) -> None:
    """A brief, an outline, a slug and what a check found are the user's and the tool's
    words. The view writes its own chrome in the reader's language and shows theirs as it
    is — a deck written in English does not half-turn into Japanese around its own text."""
    view, previews = _payloads(SIXTEEN_NINE_BOX, SLUGS, declare_size=True,
                               outline=OUTLINE, brief=BRIEF)
    with mounted(apps.view_html(apps.DECK_VIEWER), tmp_path, answers=_answers(view, previews)) as host:
        host.tool_result({"structuredContent": {"deck_id": view["deck_id"], "tab": "outline"}})
        assert host.wait(f'window.viewCount(".ol-slide") === {len(SLUGS)}')
        assert host.choose("#lang", "ja") == "ja"
        assert host.wait('window.viewAttr("html","lang") === "ja"')
        host.settle(0.3)
        assert host.text(".ol-lead .ttl") == OUTLINE.split("\n")[0]
        assert host.text('.ol-slide[data-slug="cover"] .msg') == "What this is and why now"
        assert host.text('.ol-slide[data-slug="cover"] .slug') == "cover"
        assert host.click("#check-pill")
        assert host.wait('window.viewAttr("#check","hidden") === null')
        # The finding is the tool's own sentence; the line around it is the view's.
        assert "missing body, visual, evidence" in (host.text("#check") or "")
        assert "気になる点は作成を止めません" in (host.text("#check") or "")
        assert host.click('[role="tab"][data-tab="brief"]')
        assert host.wait('window.viewCount("#brief h1") === 1')
        assert host.text("#brief h1") == "Brief — what this deck is for"


@real_browser
def test_the_style_gallery_takes_the_same_choice(tmp_path: Path) -> None:
    """The gallery is the other view a host shows, and it offers the same two languages."""
    with mounted(apps.view_html(apps.GALLERY), tmp_path, answers={}) as host:
        host.tool_result({"structuredContent": STYLES})
        assert host.wait('window.viewText("#heading") === "Styles"')
        host.settle(0.3)
        assert host.text("#count") == "1 style"
        assert host.choose("#lang", "ja") == "ja"
        assert host.wait('window.viewText("#heading") === "スタイル"'), "the gallery stayed in English"
        host.settle(0.3)
        assert host.attr("html", "lang") == "ja"
        assert host.text("#count") == "1 件"
        # A style's own name is the user's word, in either language.
        assert "aws-sa-bloom" in (host.text("#grid") or "")
        # The header's controls say what they do in the language chosen, each of them:
        # they are set from the view's own words when it draws itself again.
        assert host.attr("#settings", "aria-label") == "設定"
        assert host.text("#lang-label") == "言語"
        assert host.text("#theme-label") == "配色"
        assert host.attr("#fold", "aria-label") == "このビューを畳む"
        assert host.attr("#fullscreen", "aria-label") == "全画面にする"
        assert host.text("#list-open") == "すべて表示 (1)"
        assert host.text("#back") == "戻る"
