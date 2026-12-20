# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""The Brief tab on a brief as an agent really writes one, in a real browser.

Run by the browser job (``SDPM_TEST_BROWSER=1``). A brief written for a deck is not the
tidy markdown a reader of the format would write: its paragraphs and list items are
wrapped at a column, its marks straddle those wraps, its tables carry the deck-relative
path of every asset, and a numbered list picks up again after one. Laid out, four things
were wrong, and nothing but a browser shows them:

- every line of a wrapped paragraph became a paragraph of its own, and every continuation
  line of a list item became a new item, so a list of four read 1, 2, 3 then 1, 2, 3;
- a mark the wrap split in two was left as its characters: ``**`` and backticks on screen;
- an asset path has nowhere to break, so the table holding one was as wide as the path —
  800 px past the text, under the list of headings, with the whole document scrolling
  sideways;
- the deck's name is the whole path of its folder locally, and asking for that width sent
  the toolbar under the tabs, which put the settings panel outside the view.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import deck_surface_dom as dom
import pytest
from mcp_app_host import mounted
from deck_viewer_answers import SIXTEEN_NINE_BOX, served
from deck_viewer_answers import answers as _answers
from deck_viewer_answers import payloads as _payloads

from sdpm.engine.html.browser import find_browser
from sdpm.tools import apps

#: Every check here lays the view out, so the whole module belongs to the browser job.
pytestmark = pytest.mark.skipif(
    os.environ.get("SDPM_TEST_BROWSER") != "1",
    reason="real-browser check: set SDPM_TEST_BROWSER=1 with Chrome or Edge installed")

_ENV_BROWSER = os.environ.get("SDPM_BROWSER")

#: One asset path of the length the import writes, which is a hash plus a file name.
PATH = ("attachments/imports/a34c54eb9dfdcd2b1eefc9ca16862e2192052483b5a62fb1e5155494da88d4b9"
        "/extracted/images/d7db7575_pens-0.jpg")
#: A deck held in a folder, as a local one is: its name here is that folder's whole path.
DECK_PATH = "/home/user/Documents/SDPM-Presentations/20261211-0126-far-1-interactive-demo"

BRIEF = f"""# Brief: FAR-1

## 聴き手と場

AWS の SA と、Physical AI に関心のある技術者（お客様を含む）。中身と使えるかどうかを
知りたい。画面共有で話者が操作しながら 5〜8 分で説明する短い資料。

## 見終わったあとに信じていてほしいこと

1. FAR-1 は Amazon FAR がロボットのためにゼロから学習した、知覚と理解の基盤モデルで
   ある。
2. 62B を 1 つのトークン系列で動かし、**用途に合わせて使う部分（`fast` /
   `thinking`）** を変える設計である。
3. 既存 VLA の土台になっている VLM を上回るという数字は、自己申告であり割り引いて読む。

## このデッキの形

- **操作する図（PPTX の `interactive` 要素）** を全スライドに入れる。

  リハーサルで話者がクリックして見せる前提。

- 質の目標は高い。

## Assets

| タスク | ファイル（デッキ相対） | 画像 | 音声の問い（原文） | 回答（原文） | 画面に出る数字 |
|---|---|---|---|---|---|
| 分割 | `{PATH}` | 出力前 | Segment the pen. | pen ①〜⑧ | TTFT 62 ms |

4. 約 500 台の本番ロボットですでに動いている。

論文は https://arxiv.invalid/abs/2612.06623.very.long.identifier.that.cannot.break にある。

> 引用が二行に折り返されて
> いても、一つの段落として読める。

See the [FAR blog](https://far.amazon.invalid/blog/far-1-base/) for the figures.
"""

SLUGS = ["cover", "points"]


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


def _brief_deck(brief: str = BRIEF) -> tuple[dict, dict]:
    """A local deck (its folder and file can be opened) held at ``DECK_PATH``."""
    view, previews = _payloads(SIXTEEN_NINE_BOX, SLUGS, declare_size=True, brief=brief)
    view["deck_id"] = DECK_PATH
    view["open"] = {"file": True, "folder": True}
    return view, previews


BRIEF_PANEL = dom.panel("brief")
#: The brief as a document (``BriefPanel``: the article of the panel).
TEXT = f"{BRIEF_PANEL} {dom.DOC}"
#: The box a table is drawn in, which scrolls sideways when the table is wider than the text.
TABLE_BOX = f"{TEXT} :has(> table)"
DOC = "document.getElementById('frame').contentDocument"


def _opened(host, view: dict) -> None:
    dom.started(host, view["deck_id"], tab="brief")
    assert host.wait(f"window.viewAttr({json.dumps(dom.tab('brief'))}, 'aria-selected') === 'true'"), \
        "the brief did not open"
    assert host.wait(f"window.viewCount({json.dumps(TEXT + ' h1')}) === 1"), "the brief was never read"


def _scroller(host) -> dict:
    """The box the brief scrolls in (the nearest scrolling ancestor of its document): its four
    edges and how far it scrolls sideways."""
    out = host.eval(
        "(function(){var d=" + DOC + ",w=d.defaultView;"
        f"var n=d.querySelector({json.dumps(TEXT)});if(!n)return null;n=n.parentElement;"
        "while(n&&n!==d.body){var s=w.getComputedStyle(n).overflowY;"
        "if(s==='auto'||s==='scroll')break;n=n.parentElement}"
        "var r=n.getBoundingClientRect();"
        "return JSON.stringify({box:[r.left,r.top,r.right,r.bottom],"
        "over:Math.max(0,n.scrollWidth-n.clientWidth)})})()")
    assert out, "the brief is not drawn"
    return json.loads(out)


def _controls(host) -> tuple[float, float, float, float] | None:
    """The box of ViewChrome's row: the nearest element holding reload and full screen."""
    out = host.eval(
        "(function(){var d=" + DOC + f";var a=d.querySelector({json.dumps(dom.CHROME['reload'])}),"
        f"b=d.querySelector({json.dumps(dom.CHROME['fullscreen'])});if(!a||!b)return null;"
        "var n=a;while(n&&!n.contains(b))n=n.parentElement;var r=n.getBoundingClientRect();"
        "return JSON.stringify([r.left,r.top,r.right,r.bottom])})()")
    return tuple(json.loads(out)) if out else None


def _drawn_text(host, text: str) -> dict | None:
    """The innermost element of the header whose text is ``text``: how wide it is drawn and how
    wide its text is (``width`` 0 where it is not drawn)."""
    out = host.eval(
        "(function(){var d=" + DOC + f";var root=d.querySelector({json.dumps(dom.ROOT)});"
        f"var a=d.querySelector({json.dumps(dom.TAB)});if(!root||!a)return null;"
        "var found=null;root.querySelectorAll('*').forEach(function(n){"
        f"if(n.textContent.trim()==={json.dumps(text)}&&!n.contains(a))found=n}});"
        "if(!found)return null;var r=found.getBoundingClientRect();"
        "return JSON.stringify({width:r.width,scroll:found.scrollWidth,client:found.clientWidth})})()")
    return json.loads(out) if out else None


class TestNothingReachesOutsideTheView:
    def test_a_table_of_asset_paths_does_not_scroll_the_brief_sideways(self, tmp_path: Path) -> None:
        view, previews = _brief_deck()
        with mounted(served(apps.DECK_VIEWER), tmp_path, answers=_answers(view, previews)) as host:
            _opened(host, view)
            over = _scroller(host)["over"]
            assert over == 0, f"the brief scrolls {over} px sideways"
            # The table's box is inside the text's column, not out under the list of
            # headings. The table itself may be wider than the box and scroll in it.
            box, column = host.box(TABLE_BOX), host.box(TEXT)
            assert box[2] <= column[2] + 1, (box, column)

    def test_a_table_too_wide_for_the_column_scrolls_inside_its_own_box(self, tmp_path: Path) -> None:
        view, previews = _brief_deck()
        with mounted(served(apps.DECK_VIEWER), tmp_path, answers=_answers(view, previews)) as host:
            _opened(host, view)
            host.set_width(360)
            host.settle(0.4)
            # Six headings that do not wrap: this table cannot fit a 360 px panel however
            # its cells break, so it is the box around it that holds the width.
            assert host.overflow(TABLE_BOX) > 0, "this table fits, so it is not the case this is about"
            over = _scroller(host)["over"]
            assert over == 0, f"the brief scrolls {over} px sideways at 360 px"

    def test_a_bare_url_in_a_sentence_breaks_rather_than_widening_the_brief(self, tmp_path: Path) -> None:
        view, previews = _brief_deck()
        with mounted(served(apps.DECK_VIEWER), tmp_path, answers=_answers(view, previews)) as host:
            _opened(host, view)
            host.set_width(300)
            host.settle(0.4)
            # A URL written as itself, with no mark around it, has nowhere of its own to
            # break: the paragraph holding it was as wide as the URL.
            assert host.overflow(TEXT) == 0, f"the text is {host.overflow(TEXT)} px too wide"
            edge = _scroller(host)["box"][2]
            assert host.box(TEXT)[2] <= edge + 1, host.box(TEXT)

    @pytest.mark.parametrize("width", [300, 560, 900])
    def test_nothing_in_the_brief_reaches_past_the_panel(self, tmp_path: Path, width) -> None:
        view, previews = _brief_deck()
        with mounted(served(apps.DECK_VIEWER), tmp_path, answers=_answers(view, previews)) as host:
            _opened(host, view)
            host.set_width(width)
            host.settle(0.4)
            # Stacked under 761 px the brief is as wide as the panel: sized to its own
            # content instead, it was 593 px of text in a 262 px panel.
            edge = _scroller(host)["box"][2]
            # What sits inside a box of its own that scrolls (a table too wide for the
            # column) is drawn clipped, so it is the box that has to fit, not its content.
            over = host.eval(
                "(function(){var d=" + DOC + ";"
                f"var limit={edge}+1,worst=0;"
                f"Array.prototype.forEach.call(d.querySelectorAll({json.dumps(TEXT + ' *')}),function(n){{"
                "if(n.closest('table')) return;"
                "var r=n.getBoundingClientRect().right; if(r>limit) worst=Math.max(worst,r-limit);});"
                "return Math.round(worst)})()")
            assert over == 0, f"{over} px of the brief is outside the panel at {width} px"


class TestTheHeaderOfALocalDeck:
    def test_the_tabs_and_the_toolbar_keep_one_row(self, tmp_path: Path) -> None:
        view, previews = _brief_deck()
        with mounted(served(apps.DECK_VIEWER), tmp_path, answers=_answers(view, previews)) as host:
            _opened(host, view)
            assert dom.named_count(host, dom.words("deckSurface.operations.openFolder")) == 1, \
                "this deck shows no open buttons"
            for width in (760, 1000):
                host.set_width(width)
                host.settle(0.3)
                tabs, controls = host.box('[role="tablist"]'), _controls(host)
                assert abs(tabs[1] - controls[1]) < 12, \
                    f"at {width} px the toolbar is on its own row: {tabs} vs {controls}"

    def test_the_folders_give_way_before_the_decks_own_name(self, tmp_path: Path) -> None:
        """The header shows the deck by its title (here none is written, so the last part of
        where it is) and, from 721 px of the surface, where it is (design §6.11). With too
        little room it is the location that is cut, not the title."""
        view, previews = _brief_deck()
        name = DECK_PATH.rsplit("/", 1)[1]
        with mounted(served(apps.DECK_VIEWER), tmp_path, answers=_answers(view, previews)) as host:
            _opened(host, view)
            # How much room the location has depends on the font that draws the tabs' words
            # beside it, so the width is one with room for the title on any: 1000 px.
            host.set_width(1000)
            host.settle(0.3)
            title, location = _drawn_text(host, name), _drawn_text(host, DECK_PATH)
            assert dom.named_count(host, name, role="heading") == 1, "the deck is not named in the header"
            assert title and title["scroll"] <= title["client"], f"the deck's title is cut off: {title}"
            assert location and location["width"] > 0, "the location is not shown at 1000 px"
            assert location["scroll"] > location["client"], \
                "the whole location fits at this width, so this is not the case it is about"
            # Narrower, the title itself may no longer fit. It is cut only once no location is
            # left to take from.
            host.set_width(770)
            host.settle(0.3)
            title, location = _drawn_text(host, name), _drawn_text(host, DECK_PATH)
            if title["scroll"] > title["client"]:
                assert location["width"] < 1, "the deck's title is cut off while its location is still shown"
            # The location is shown from 721 px of the surface and not under (the view's own
            # edge around the surface is why these are not 721 and 720).
            host.set_width(700)
            host.settle(0.3)
            assert (_drawn_text(host, DECK_PATH) or {"width": 0})["width"] < 1, "the location is shown at 700 px"
            assert _drawn_text(host, name)["width"] > 0, "the title went with the location"

    def test_the_settings_open_inside_the_view_however_narrow_it_is(self, tmp_path: Path) -> None:
        view, previews = _brief_deck()
        with mounted(served(apps.DECK_VIEWER), tmp_path, answers=_answers(view, previews)) as host:
            _opened(host, view)
            for width in (200, 300, 1000):
                host.set_width(width)
                host.settle(0.3)
                dom.open_settings(host)
                host.settle(0.3)
                # Inside the view's own page (its frame), whose edge the surface sits 12 px in from.
                panel = host.box(dom.CHROME["settings-panel"])
                right = host.eval(f"{DOC}.documentElement.clientWidth")
                assert panel[0] >= -1, f"at {width} px the settings start at {panel[0]}"
                assert panel[2] <= right + 1, f"at {width} px the settings end at {panel[2]} of {right}"
                assert host.click(dom.CHROME["settings"])
