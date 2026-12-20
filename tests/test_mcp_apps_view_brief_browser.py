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

import pytest
from mcp_app_host import mounted
from deck_viewer_answers import SIXTEEN_NINE_BOX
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


#: Lines wrapped where a mark ends or begins, in English and in Japanese. Two Latin words
#: that meet across a wrap take a space, and two Japanese ones take none, whatever marks
#: stand between them: the reader sees the words, not the marks.
WRAPPED_AT_MARKS = """# Brief

## Latin

Use the `foo`
tool and **bold**
text here.

Read it with
`cat` first, then ~~drop~~
it.

- Call the `tool`
  again later.

## Japanese

日本語の文が**強調**
で終わる。設定は `fast`
にする。
"""


def _brief_deck(brief: str = BRIEF) -> tuple[dict, dict]:
    view, previews = _payloads(SIXTEEN_NINE_BOX, SLUGS, declare_size=True, brief=brief)
    view["deck_id"] = DECK_PATH
    return view, previews


def _opened(host, view: dict) -> None:
    host.tool_result({"structuredContent": {"deck_id": view["deck_id"], "tab": "brief"}})
    assert host.wait('window.viewAttr("#panel-brief","hidden") === null'), "the brief did not open"
    assert host.wait('window.viewCount("#brief h1") === 1'), "the brief was never read"


class TestTheBriefAsItIsWritten:
    def test_a_paragraph_wrapped_over_two_lines_is_one_paragraph(self, tmp_path: Path) -> None:
        view, previews = _brief_deck()
        with mounted(apps.view_html(apps.DECK_VIEWER), tmp_path, answers=_answers(view, previews)) as host:
            _opened(host, view)
            # Three paragraphs are written: the audience over two lines, the bare URL, the link.
            assert host.count("#brief > p") == 3, host.count("#brief > p")
            opening = host.text("#brief > p")
            assert "知りたい。画面共有で" in opening, opening

    def test_a_list_item_wrapped_over_two_lines_is_one_item(self, tmp_path: Path) -> None:
        view, previews = _brief_deck()
        with mounted(apps.view_html(apps.DECK_VIEWER), tmp_path, answers=_answers(view, previews)) as host:
            _opened(host, view)
            # Three numbered items before the table, each one wrapped; four after it.
            assert host.count("#brief ol") == 2, host.count("#brief ol")
            assert host.count("#brief ol li") == 4, host.count("#brief ol li")
            assert "知覚と理解の基盤モデルである" in (host.text("#brief ol li") or "")

    def test_a_numbered_list_that_resumes_counts_from_its_own_number(self, tmp_path: Path) -> None:
        view, previews = _brief_deck()
        with mounted(apps.view_html(apps.DECK_VIEWER), tmp_path, answers=_answers(view, previews)) as host:
            _opened(host, view)
            # The item after the table is written as 4, and read as 4: the list used to
            # start over at 1, because its numbers are drawn, not written.
            resumed = host.attr("#brief ol:last-of-type", "start")
            assert resumed == "4", resumed

    def test_a_mark_the_wrap_split_in_two_is_still_one_mark(self, tmp_path: Path) -> None:
        view, previews = _brief_deck()
        with mounted(apps.view_html(apps.DECK_VIEWER), tmp_path, answers=_answers(view, previews)) as host:
            _opened(host, view)
            # The bold phrase opens on one line and closes on the next.
            assert host.count("#brief strong") == 2, host.count("#brief strong")
            assert "**" not in (host.text("#brief") or ""), "a bold mark was left as its characters"

    def test_code_inside_a_bold_phrase_is_code(self, tmp_path: Path) -> None:
        view, previews = _brief_deck()
        with mounted(apps.view_html(apps.DECK_VIEWER), tmp_path, answers=_answers(view, previews)) as host:
            _opened(host, view)
            assert host.count("#brief strong code") == 3, host.count("#brief strong code")
            assert "`" not in (host.text("#brief strong") or ""), "backticks are on screen"

    def test_a_link_in_a_paragraph_keeps_its_label_and_its_address(self, tmp_path: Path) -> None:
        view, previews = _brief_deck()
        with mounted(apps.view_html(apps.DECK_VIEWER), tmp_path, answers=_answers(view, previews)) as host:
            _opened(host, view)
            assert host.text("#brief .lnk") == "FAR blog"
            assert host.text("#brief .url") == "https://far.amazon.invalid/blog/far-1-base/"

    def test_a_quote_wrapped_over_two_lines_is_one_paragraph(self, tmp_path: Path) -> None:
        view, previews = _brief_deck()
        with mounted(apps.view_html(apps.DECK_VIEWER), tmp_path, answers=_answers(view, previews)) as host:
            _opened(host, view)
            assert host.count("#brief blockquote") == 1
            assert host.count("#brief blockquote p") == 1, host.count("#brief blockquote p")

    def test_writing_under_a_bullet_stays_inside_that_bullet(self, tmp_path: Path) -> None:
        view, previews = _brief_deck()
        with mounted(apps.view_html(apps.DECK_VIEWER), tmp_path, answers=_answers(view, previews)) as host:
            _opened(host, view)
            # The indented sentence under the first bullet belongs to it. Read as a
            # paragraph of its own it ended the list, and the bullet after it began a
            # second one.
            assert host.count("#brief ul") == 1, host.count("#brief ul")
            assert host.count("#brief ul > li") == 2, host.count("#brief ul > li")
            assert host.count("#brief ul > li p") == 1
            assert "リハーサルで" in (host.text("#brief ul > li p") or "")


class TestWordsThatMeetAcrossAWrap:
    """Whether a wrap between two lines is a space is decided by the words on either side of
    it. Read off the markdown as written, a line ending in a mark ended in a backtick or an
    asterisk, which is no Latin letter, and the space was lost: "Use the footool"."""

    def _paragraphs(self, tmp_path: Path) -> list[str]:
        view, previews = _brief_deck(WRAPPED_AT_MARKS)
        with mounted(apps.view_html(apps.DECK_VIEWER), tmp_path, answers=_answers(view, previews)) as host:
            _opened(host, view)
            return json.loads(host.eval(
                "JSON.stringify(Array.prototype.map.call("
                "document.getElementById('frame').contentDocument.querySelectorAll('#brief p, #brief li'),"
                "function(n){return n.textContent}))"))

    def test_a_line_that_ends_in_a_mark_keeps_its_space(self, tmp_path: Path) -> None:
        assert self._paragraphs(tmp_path)[0] == "Use the foo tool and bold text here."

    def test_a_line_that_starts_with_a_mark_keeps_its_space(self, tmp_path: Path) -> None:
        assert self._paragraphs(tmp_path)[1] == "Read it with cat first, then drop it."

    def test_a_list_item_wrapped_after_a_mark_keeps_its_space(self, tmp_path: Path) -> None:
        assert self._paragraphs(tmp_path)[2] == "Call the tool again later."

    def test_japanese_lines_join_with_nothing_between_them(self, tmp_path: Path) -> None:
        # Not after a bold phrase, and not where the line before ends in Latin code either:
        # a space there shows as a gap in the middle of a sentence.
        assert self._paragraphs(tmp_path)[3] == "日本語の文が強調で終わる。設定は fastにする。"


class TestNothingReachesOutsideTheView:
    def test_a_table_of_asset_paths_does_not_scroll_the_brief_sideways(self, tmp_path: Path) -> None:
        view, previews = _brief_deck()
        with mounted(apps.view_html(apps.DECK_VIEWER), tmp_path, answers=_answers(view, previews)) as host:
            _opened(host, view)
            assert host.overflow("#brief-scroll") == 0, \
                f'the brief scrolls {host.overflow("#brief-scroll")} px sideways'
            # The table's box is inside the text's column, not out under the list of
            # headings. The table itself may be wider than the box and scroll in it.
            box, column = host.box(".md .tbl"), host.box("#brief")
            assert box[2] <= column[2] + 1, (box, column)

    def test_a_table_too_wide_for_the_column_scrolls_inside_its_own_box(self, tmp_path: Path) -> None:
        view, previews = _brief_deck()
        with mounted(apps.view_html(apps.DECK_VIEWER), tmp_path, answers=_answers(view, previews)) as host:
            _opened(host, view)
            host.set_width(360)
            host.settle(0.4)
            # Six headings that do not wrap: this table cannot fit a 360 px panel however
            # its cells break, so it is the box around it that holds the width.
            assert host.overflow(".md .tbl") > 0, "this table fits, so it is not the case this is about"
            assert host.overflow("#brief-scroll") == 0, \
                f'the brief scrolls {host.overflow("#brief-scroll")} px sideways at 360 px'

    def test_a_bare_url_in_a_sentence_breaks_rather_than_widening_the_brief(self, tmp_path: Path) -> None:
        view, previews = _brief_deck()
        with mounted(apps.view_html(apps.DECK_VIEWER), tmp_path, answers=_answers(view, previews)) as host:
            _opened(host, view)
            host.set_width(300)
            host.settle(0.4)
            # A URL written as itself, with no mark around it, has nowhere of its own to
            # break: the paragraph holding it was as wide as the URL.
            assert host.overflow("#brief") == 0, f'the text is {host.overflow("#brief")} px too wide'
            edge = host.box("#brief-scroll")[2]
            assert host.box("#brief")[2] <= edge + 1, host.box("#brief")

    @pytest.mark.parametrize("width", [300, 560, 900])
    def test_nothing_in_the_brief_reaches_past_the_panel(self, tmp_path: Path, width) -> None:
        view, previews = _brief_deck()
        with mounted(apps.view_html(apps.DECK_VIEWER), tmp_path, answers=_answers(view, previews)) as host:
            _opened(host, view)
            host.set_width(width)
            host.settle(0.4)
            # Stacked under 760 px the brief is as wide as the panel: sized to its own
            # content instead, it was 593 px of text in a 262 px panel.
            edge = host.box("#brief-scroll")[2]
            # What sits inside a box of its own that scrolls (a table too wide for the
            # column) is drawn clipped, so it is the box that has to fit, not its content.
            over = host.eval(
                "(function(){var d=document.getElementById('frame').contentDocument;"
                f"var limit={edge}+1,worst=0;"
                "Array.prototype.forEach.call(d.querySelectorAll('#brief *'),function(n){"
                "if(n.closest('.tbl')) return;"
                "var r=n.getBoundingClientRect().right; if(r>limit) worst=Math.max(worst,r-limit);});"
                "return Math.round(worst)})()")
            assert over == 0, f"{over} px of the brief is outside the panel at {width} px"


class TestTheHeaderOfALocalDeck:
    def test_the_tabs_and_the_toolbar_keep_one_row(self, tmp_path: Path) -> None:
        view, previews = _brief_deck()
        with mounted(apps.view_html(apps.DECK_VIEWER), tmp_path, answers=_answers(view, previews)) as host:
            _opened(host, view)
            for width in (760, 1000):
                host.set_width(width)
                host.settle(0.3)
                tabs, controls = host.box('[role="tablist"]'), host.box("#controls")
                assert abs(tabs[1] - controls[1]) < 12, \
                    f"at {width} px the toolbar is on its own row: {tabs} vs {controls}"

    def test_the_folders_give_way_before_the_decks_own_name(self, tmp_path: Path) -> None:
        view, previews = _brief_deck()
        with mounted(apps.view_html(apps.DECK_VIEWER), tmp_path, answers=_answers(view, previews)) as host:
            _opened(host, view)
            assert host.text("#deck-name .base") == DECK_PATH.rsplit("/", 1)[1]
            assert host.attr("#deck-name", "title") == DECK_PATH
            # How much room the path has depends on the font that draws the tabs' words beside
            # it, so the width is one with room for the name on any: 1000 px, with four tabs.
            host.set_width(1000)
            host.settle(0.3)
            assert host.overflow("#deck-name .base") == 0, "the deck's own name is cut off"
            assert host.overflow("#deck-name .dir") > 0, \
                "the whole path fits at this width, so this is not the case it is about"
            # Narrower, the name itself may no longer fit. It is cut only once no folder is
            # left to take from.
            host.set_width(770)
            host.settle(0.3)
            if host.overflow("#deck-name .base") > 0:
                dirs = host.box("#deck-name .dir")
                assert dirs[2] - dirs[0] < 1, "the deck's own name is cut off while folders are still shown"

    def test_the_settings_open_inside_the_view_however_narrow_it_is(self, tmp_path: Path) -> None:
        view, previews = _brief_deck()
        with mounted(apps.view_html(apps.DECK_VIEWER), tmp_path, answers=_answers(view, previews)) as host:
            _opened(host, view)
            for width in (200, 300, 1000):
                host.set_width(width)
                host.settle(0.3)
                assert host.click("#settings")
                host.settle(0.3)
                panel, view_box = host.box("#settings-panel"), host.box("#app")
                assert panel[0] >= view_box[0] - 1, f"at {width} px the settings start at {panel[0]}"
                assert panel[2] <= view_box[2] + 1, f"at {width} px the settings end at {panel[2]}"
                assert host.click("#settings")
