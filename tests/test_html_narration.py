# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Narration (deck.json ``"narration": true``, #881): the phrases a build takes from the
notes, and the deck.json field."""

from __future__ import annotations


import pytest
from lxml import html as lxml_html

from sdpm.engine.html.narration import CJK_LIMIT, LATIN_LIMIT, narration_phrases
from sdpm.engine.schema import validate_specs

def phrases(notes: str, *, extra: str = "") -> list[dict[str, str]]:
    section = lxml_html.fragment_fromstring(f'<section><h1>T</h1><aside class="notes">{notes}</aside>{extra}</section>')
    return narration_phrases(section)


def captions(notes: str, **kwargs) -> list[str]:
    return [p["caption"] for p in phrases(notes, **kwargs)]


def speech(notes: str, **kwargs) -> list[str]:
    return [p["speech"] for p in phrases(notes, **kwargs)]


class TestWhatIsRead:
    def test_plain_text_is_one_phrase_per_sentence(self):
        assert captions("おはようございます。今日の話です。") == ["おはようございます。", "今日の話です。"]

    @pytest.mark.parametrize("line", ["---", "----", "  ---  ", "\t-----"])
    def test_a_dash_line_ends_what_is_read(self, line):
        assert captions(f"読む。\n{line}\n出典 https://example.com") == ["読む。"]

    def test_a_dash_paragraph_and_an_hr_end_it_too(self):
        assert captions("<p>読む。</p><p>---</p><p>出典</p>") == ["読む。"]
        assert captions("<p>読む。</p><hr><p>出典</p>") == ["読む。"]
        assert captions("読む。<div><span>前</span><hr>後</div>") == ["読む。", "前"]

    def test_dashes_inside_a_line_or_two_of_them_are_text(self):
        assert captions("a---b") == ["a---b"]
        assert captions("--\n続き") == ["-- 続き"]

    def test_ruby_shows_the_base_and_reads_the_reading(self):
        notes = "<ruby>入出力<rp>(</rp><rt>にゅうしゅつりょく</rt><rp>)</rp></ruby>を見る。"
        assert phrases(notes) == [{"caption": "入出力を見る。", "speech": "にゅうしゅつりょくを見る。"}]

    def test_ruby_per_character_and_an_empty_reading(self):
        notes = "<ruby>漢<rt>かん</rt>字<rt>じ</rt></ruby>と<ruby>仮名<rt></rt></ruby>。"
        assert phrases(notes) == [{"caption": "漢字と仮名。", "speech": "かんじと仮名。"}]

    def test_nested_inline_elements_run_on(self):
        assert captions("これは<strong>とても<em>大事</em></strong>な点です。") == ["これはとても大事な点です。"]

    def test_blocks_never_run_together(self):
        assert captions("<p>一つ目</p><p>二つ目</p><ul><li>三</li><li>四</li></ul>一行目<br>二行目") == \
            ["一つ目", "二つ目", "三", "四", "一行目", "二行目"]

    def test_a_blank_line_is_a_break(self):
        assert captions("前の段落\n\n次の段落") == ["前の段落", "次の段落"]

    def test_every_notes_aside_is_read_in_order(self):
        extra = '<aside class="notes">二つ目のノート。</aside><aside>not notes</aside>'
        assert captions("一つ目のノート。", extra=extra) == ["一つ目のノート。", "二つ目のノート。"]

    @pytest.mark.parametrize("notes", ["", "   ", "\n---\n出典だけ", "<hr>出典"])
    def test_nothing_to_read(self, notes):
        assert phrases(notes) == []

    def test_no_notes_at_all(self):
        assert narration_phrases(lxml_html.fragment_fromstring("<section><h1>T</h1></section>")) == []

    def test_line_breaks_between_cjk_close_up_and_elsewhere_become_a_space(self):
        assert captions("日本語の\n文章です。") == ["日本語の文章です。"]
        assert captions("An English\n  sentence.") == ["An English sentence."]
        assert captions("AWS の\nLambda") == ["AWS の Lambda"]

    def test_script_and_style_in_the_notes_are_not_read(self):
        assert captions("読む<script>x()</script><style>p{}</style>。") == ["読む。"]


class TestPhrases:
    def test_english_sentences_split_at_a_full_stop_and_a_space(self):
        assert captions("First one. Second one? Yes! v1.2 stays.") == ["First one.", "Second one?", "Yes!", "v1.2 stays."]

    def test_closing_brackets_stay_with_their_sentence(self):
        assert captions("「はい。」次です。（補足！）") == ["「はい。」", "次です。", "（補足！）"]

    def test_a_long_japanese_sentence_is_cut_after_the_last_comma_before_the_limit(self):
        text = "これはとても長い文で、句読点を含みながら四十字を超えるように書いてあり、字幕が二行に収まるように切られるかを確かめます。"
        got = captions(text)
        assert got == ["これはとても長い文で、句読点を含みながら四十字を超えるように書いてあり、",
                       "字幕が二行に収まるように切られるかを確かめます。"]
        assert all(len(c) <= CJK_LIMIT for c in got)
        assert "".join(got) == text

    def test_a_long_sentence_without_a_comma_is_cut_at_the_limit(self):
        text = "あ" * 95 + "。"
        got = captions(text)
        assert [len(c) for c in got] == [CJK_LIMIT, CJK_LIMIT, 16]

    def test_a_long_english_sentence_uses_the_latin_limit(self):
        text = ("word " * 40).strip() + "."
        got = captions(text)
        assert len(got) == 2 and all(len(c) <= LATIN_LIMIT for c in got)
        assert " ".join(got) == text

    def test_urls_are_shown_but_not_read(self):
        assert phrases("詳しくは https://docs.aws.amazon.com/x を見ます。") == [
            {"caption": "詳しくは https://docs.aws.amazon.com/x を見ます。", "speech": "詳しくは を見ます。"}]

    def test_a_phrase_of_only_a_url_is_shown_with_nothing_to_read(self):
        assert phrases("https://example.com") == [{"caption": "https://example.com", "speech": ""}]


def _minimal() -> dict:
    return {"template": "blank-light", "fonts": {"halfwidth": "Arial", "fullwidth": "Meiryo"},
            "slideSize": {"width": 1920, "height": 1080, "ptPerPx": 0.5}, "defaultTextColor": "#000000",
            "defaultBackground": ""}


class TestDeckJson:
    @pytest.mark.parametrize("value", [True, False])
    def test_a_boolean_passes(self, value):
        result = validate_specs({**_minimal(), "outputFormat": "html", "narration": value}, "- [a] A\n")
        assert "deck.json narration must be true or false" not in result["errors"]

    @pytest.mark.parametrize("value", ["yes", 1, None, "true"])
    def test_anything_else_is_an_error(self, value):
        result = validate_specs({**_minimal(), "outputFormat": "html", "narration": value}, "- [a] A\n")
        assert "deck.json narration must be true or false" in result["errors"]
        assert result["ok"] is False

    def test_a_pptx_deck_takes_it_without_an_error(self):
        assert validate_specs({**_minimal(), "narration": True}, "- [a] A\n")["errors"] == []
