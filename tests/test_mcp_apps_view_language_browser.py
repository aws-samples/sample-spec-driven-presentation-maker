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
import time
from pathlib import Path

import deck_surface_dom as dom
import pytest
from mcp_app_host import mounted
from deck_viewer_answers import SIXTEEN_NINE_BOX, served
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


def _words(host) -> list[str]:
    """Every word the view's own controls are showing or are named by, so a language can be
    told from the other without naming each control."""
    return json.loads(host.eval(
        'JSON.stringify(Array.prototype.reduce.call('
        'document.getElementById("frame").contentDocument'
        '.querySelectorAll("button, option, [role=tab], [role=switch]"),'
        'function (out, n) { [n.textContent.trim(), (n.getAttribute("aria-label") || "").trim()]'
        '.forEach(function (w) { if (w) out.push(w); }); return out; }, []))'))


def _row_name(number: int, title: str, language: str) -> str:
    # deckSurface.outline.slideRow: "Slide {number}: {title}"
    return (dom.words("deckSurface.outline.slideRow", language)
            .replace("{number}", str(number)).replace("{title}", title))


def _field(key: str, number: int, language: str) -> str:
    """A field of the outline's detail by its name (``deckSurface.outline.claimField`` and the
    like: "Slide {number} claim")."""
    name = dom.words(key, language).replace("{number}", str(number))
    # Written out, not \u-escaped: CSS does not read a JSON escape.
    return f"{dom.OUTLINE_DETAIL} [aria-label={json.dumps(name, ensure_ascii=False)}]"


def _soon(check, seconds: float = 5.0) -> bool:
    """Whether ``check()`` holds within ``seconds``."""
    end = time.monotonic() + seconds
    while not check():
        if time.monotonic() > end:
            return False
        time.sleep(0.05)
    return True


def _outline_open(host, view: dict) -> None:
    dom.started(host, view["deck_id"], tab="outline")
    assert host.wait(f"window.viewCount({json.dumps(dom.OUTLINE_ROW)}) === {len(SLUGS)}"), host.log()
    host.settle(0.3)


@real_browser
def test_the_reader_chooses_japanese_or_english(tmp_path: Path) -> None:
    """The choice reaches the whole view at once: the chrome drawn at the start, each tab's
    own row, and the words the outline puts up as it is edited where it is read."""
    view, previews = _payloads(SIXTEEN_NINE_BOX, SLUGS, declare_size=True,
                               outline=OUTLINE, brief=BRIEF)
    with mounted(served(apps.DECK_VIEWER), tmp_path, answers=_answers(view, previews)) as host:
        _outline_open(host, view)
        assert host.attr("html", "lang") == "en"
        english = _words(host)
        tab, proceed = "deckSurface.tabs.outline", "deckSurface.outline.proceed"
        assert dom.words(tab) in english and dom.words(proceed) in english, english

        assert dom.choose(host, "lang", "ja") == "ja"
        assert host.wait('window.viewAttr("html","lang") === "ja"'), "the page is not marked Japanese"
        host.settle(0.3)
        japanese = _words(host)
        assert dom.words(tab, "ja") in japanese and dom.words(proceed, "ja") in japanese, japanese
        assert dom.words(tab) not in japanese and dom.words(proceed) not in japanese, japanese
        # The words of an edit are drawn after the choice, and say the same language.
        assert dom.click_named(host, _row_name(1, "What this is and why now", "ja")), "no row for cover"
        claim = _field("deckSurface.outline.claimField", 1, "ja")
        assert _soon(lambda: dom.drawn_count(host, claim) == 1), "the detail has no claim field"
        assert dom.type_into(host, claim, "What this is, and why now") == "What this is, and why now"
        send, discard = "deckSurface.outline.sendChanges", "deckSurface.outline.discard"

        def sent(language: str) -> str:
            # The send button's words and, in it, its key (deckSurface.outline.sendShortcut).
            return dom.words(send, language) + dom.words("deckSurface.outline.sendShortcut", language)

        assert _soon(lambda: dom.named_count(host, sent("ja")) > 0), "no edit to send"
        edited = _words(host)
        assert sent("ja") in edited and dom.words(discard, "ja") in edited, edited
        assert not [word for word in edited if word in (sent("en"), dom.words(discard))], edited

        # And back: nothing is one-way.
        assert dom.click_named(host, dom.words(discard, "ja"))
        assert dom.choose(host, "lang", "en") == "en"
        assert host.wait('window.viewAttr("html","lang") === "en"')
        host.settle(0.3)
        assert dom.words(tab) in _words(host)


@real_browser
def test_the_hosts_language_is_followed_when_it_changes_and_the_view_is_left_alone_when_it_does_not(
        tmp_path: Path) -> None:
    """A view on Default takes the host's language when the host changes it. A change of
    the host's context that is not one of language (its theme, its display mode) draws
    nothing again: a slide drawn again starts its HTML blocks over."""
    view, previews = _payloads(SIXTEEN_NINE_BOX, SLUGS, declare_size=True, outline=OUTLINE, brief=BRIEF)
    with mounted(served(apps.DECK_VIEWER), tmp_path, answers=_answers(view, previews)) as host:
        dom.started(host, view["deck_id"])
        host.settle(0.3)
        assert host.attr("html", "lang") == "en"
        # A mark on the drawn slide itself, which a redraw of the slide would not carry over.
        mark = ("document.getElementById('frame').contentDocument"
                f".querySelector({json.dumps(dom.DRAWN)}).dataset")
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
        assert dom.words("deckSurface.comments.tool", "ja") in (host.text(dom.COMMENT_TOOL) or "")
        # The reader's own choice is not the host's to change.
        assert dom.choose(host, "lang", "en") == "en"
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
    with mounted(served(apps.DECK_VIEWER), tmp_path, answers=_answers(view, previews)) as host:
        _outline_open(host, view)
        assert dom.choose(host, "lang", "ja") == "ja"
        assert host.wait('window.viewAttr("html","lang") === "ja"')
        host.settle(0.3)
        # This outline has no title line: its first line opens the preamble.
        preamble = f'{dom.panel("outline")} [aria-label={json.dumps(dom.words("deckSurface.outline.preambleField", "ja"), ensure_ascii=False)}]'
        assert dom.value(host, preamble).startswith(OUTLINE.split("\n")[0] + "\n")
        assert dom.shows(host, "What this is and why now", dom.outline_row("cover"))
        assert dom.click_named(host, _row_name(1, "What this is and why now", "ja")), "no row for cover"
        slug = _field("deckSurface.outline.slugField", 1, "ja")
        assert _soon(lambda: dom.drawn_count(host, slug) == 1), "the detail has no slug field"
        assert dom.value(host, slug) == "cover"
        # The check's list (warnings only: it opens when asked).
        if host.count("[data-surface-check-list]") == 0:
            assert host.click("[data-surface-check]")
        assert host.wait("window.viewCount('[data-surface-check-list]') === 1"), "the check's list did not open"
        found = host.text("[data-surface-check-list]") or ""
        # The finding is the tool's own sentence; the line around it is the view's.
        assert "missing body, visual, evidence" in found
        assert dom.words("deckSurface.outline.checkAdvises", "ja") in found
        dom.press_tab(host, "brief")
        heading = f'{dom.panel("brief")} {dom.DOC} h1'
        assert host.wait(f"window.viewCount({json.dumps(heading)}) === 1")
        assert host.text(heading) == "Brief — what this deck is for"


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
