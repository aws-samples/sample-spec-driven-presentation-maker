# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Narration (deck.json ``"narration": true``, #881): the phrases a build takes from the
notes, and what the deck carries with and without it. The player itself runs in
``test_html_narration_browser.py``."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from lxml import html as lxml_html

from sdpm import api
from sdpm.engine.html import narration
from sdpm.engine.html.assemble import inline_js
from sdpm.engine.html.csp import script_hash, speaker_view_script
from sdpm.engine.html.narration import CJK_LIMIT, LATIN_LIMIT, NARRATION_JS, narration_phrases, narration_script
from sdpm.engine.html.slide_js import SLIDE_HELPER
from sdpm.engine.schema import validate_specs

_SCRIPT_RE = re.compile(r"<script\b[^>]*>(.*?)</script[^>]*>", re.IGNORECASE | re.DOTALL)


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

    def test_a_long_sentence_without_a_comma_is_cut_into_equal_pieces(self):
        """P4: no short tail such as a lone 「。」."""
        text = "あ" * 95 + "。"
        got = captions(text)
        assert [len(c) for c in got] == [32, 32, 32]

    def test_a_full_stop_just_past_the_limit_stays_with_its_sentence(self):
        """P4: the review deck had 「…書きます」 and then 「。」 alone."""
        text = "い" * CJK_LIMIT + "。"
        assert captions(text) == [text]

    def test_a_short_comma_piece_is_not_cut_off(self):
        """P4: 「このデッキは、」 came first on its own; a piece is at least 30 % of the limit."""
        text = "このデッキは、SDPM の HTML デッキに付いた読み上げと字幕を試すために作りました。"
        assert captions(text) == [text]
        text = "HTML デッキは、reveal.js とスライドとスクリプトを 1 つの output.html にまとめたものです。"
        assert captions(text) == ["HTML デッキは、reveal.js とスライドとスクリプトを",
                                  "1 つの output.html にまとめたものです。"]

    def test_a_sentence_with_a_url_is_not_cut_inside_or_around_it(self):
        """P4: 「くわしくは」 was read alone when the URL went into the next piece."""
        text = "くわしくは https://revealjs.com/speaker-view/ を見てください。"
        assert phrases(text) == [{"caption": text, "speech": "くわしくは を見てください。"}]

    def test_every_piece_is_within_the_limit_and_not_too_short(self):
        text = "うえお、" * 30 + "かきく。"
        got = captions(text)
        assert "".join(got) == text
        assert all(round(CJK_LIMIT * 0.3) <= len(c) <= CJK_LIMIT for c in got)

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


class TestScript:
    def test_the_script_is_the_player_and_the_phrases(self):
        script = narration_script([("cover", [{"caption": "a", "speech": "b"}]), ("empty", [])])
        assert script.startswith(NARRATION_JS)
        call = script[len(NARRATION_JS):].strip()
        assert call.startswith("__sdpmNarration(") and call.endswith(");")
        assert json.loads(call[len("__sdpmNarration("):-2]) == {
            "slides": {"cover": [{"caption": "a", "speech": "b"}], "empty": []}}

    def test_the_player_carries_the_voice_table(self):
        """A4: the novelty and preferred voice names are data in the repository, inside the deck."""
        table = json.loads((Path(narration.__file__).with_name("narration_voices.json")).read_text(encoding="utf-8"))
        assert "__SDPM_VOICES__" not in NARRATION_JS
        assert "Albert" in table["special"] and table["preferred"]["ja"] == ["Kyoko"]
        expected = json.dumps({"special": table["special"], "preferred": table["preferred"]},
                              ensure_ascii=False, separators=(",", ":"))
        assert f"VOICES={expected};" in NARRATION_JS

    def test_notes_cannot_close_the_script(self):
        script = inline_js(narration_script([("s", [{"caption": "</script><!-- x", "speech": "</SCRIPT>"}])]))
        assert "</script" not in script.lower() and "<!--" not in script

    def test_non_ascii_stays_as_written(self):
        assert "読み上げ" in narration_script([("s", [{"caption": "読み上げ", "speech": "よみあげ"}])])


def _deck(tmp_path: Path, slides: dict[str, str], **meta_extra) -> Path:
    deck = tmp_path / "deck"
    api.init("t", output_dir=deck, output_format="html")
    assert api.apply_style(deck, style="typographic", template="blank-light")["status"] == "ok"
    outline = "# Narration\n\n" + "".join(f"- [{slug}] {slug}\n" for slug in slides)
    (deck / "specs" / "outline.md").write_text(outline, encoding="utf-8")
    for slug, text in slides.items():
        (deck / "slides" / f"{slug}.html").write_text(text, encoding="utf-8")
    meta = json.loads((deck / "deck.json").read_text(encoding="utf-8"))
    meta.update(meta_extra)
    (deck / "deck.json").write_text(json.dumps(meta), encoding="utf-8")
    return deck


SLIDES = {
    "cover": '<section data-layout="Title Slide"><h1 data-ph="title">Hi</h1>'
             '<aside class="notes">AWSの話です。\n---\n出典</aside></section>',
    "chart": '<section data-layout="Title Only" data-libs="echarts"><h1 data-ph="title">C</h1>'
             '<script>\nvar x=1;\n</script><aside class="notes">グラフ。</aside></section>',
}


class TestDeck:
    def test_off_by_default_the_deck_is_as_before(self, tmp_path):
        deck = _deck(tmp_path, {"cover": SLIDES["cover"]})
        result = api.generate_html(deck)
        html = (deck / "output.html").read_text(encoding="utf-8")
        assert result["narration"] is False
        assert len(_SCRIPT_RE.findall(html)) == 3
        assert "sdpm-narration" not in html and "__sdpmNarration" not in html

    def test_false_is_the_same_as_absent(self, tmp_path):
        off = (api.generate_html(_deck(tmp_path / "a", {"cover": SLIDES["cover"]})), tmp_path / "a" / "deck")
        no = (api.generate_html(_deck(tmp_path / "b", {"cover": SLIDES["cover"]}, narration=False)), tmp_path / "b" / "deck")
        assert (off[1] / "output.html").read_bytes() == (no[1] / "output.html").read_bytes()

    def test_on_adds_one_script_after_the_libraries_and_before_the_helper(self, tmp_path):
        deck = _deck(tmp_path, SLIDES, narration=True, language="ja-JP")
        result = api.generate_html(deck)
        assert result["narration"] is True
        html = (deck / "output.html").read_text(encoding="utf-8")
        scripts = _SCRIPT_RE.findall(html)
        # reveal, notes, echarts, narration, helper, slide script, config
        assert len(scripts) == 7
        assert scripts[3].startswith(inline_js(NARRATION_JS)) and scripts[4] == SLIDE_HELPER
        data = json.loads(scripts[3][len(NARRATION_JS):].strip()[len("__sdpmNarration("):-2])
        # The phrases are taken after the auto spacing, so they read as the slide does.
        assert data == {"slides": {"cover": [{"caption": "AWS の話です。", "speech": "AWS の話です。"}],
                                   "chart": [{"caption": "グラフ。", "speech": "グラフ。"}]}}
        assert html.count('<style id="sdpm-narration-css">') == 1
        # The notes stay whole for the speaker view.
        assert "出典</aside>" in html

    def test_every_script_is_hashed(self, tmp_path):
        deck = _deck(tmp_path, SLIDES, narration=True)
        api.generate_html(deck)
        html = (deck / "output.html").read_text(encoding="utf-8")
        policy = re.search(r'http-equiv="Content-Security-Policy" content="([^"]+)"', html).group(1)
        sources = [s for d in policy.split(";") if d.strip().startswith("script-src") for s in d.split()[1:]]
        scripts = _SCRIPT_RE.findall(html)
        for text in scripts:
            assert f"'{script_hash(text)}'" in sources
        notes_js = (Path(api.__file__).resolve().parents[1] / "vendor" / "revealjs" / "plugin" / "notes.js")
        assert f"'{script_hash(speaker_view_script(notes_js.read_text(encoding='utf-8')))}'" in sources
        assert len(sources) == len(scripts) + 1

    def test_previews_have_no_player(self, tmp_path):
        deck = _deck(tmp_path, SLIDES, narration=True)
        api.generate_html(deck)
        for path in (deck / "preview").glob("*.html"):
            text = path.read_text(encoding="utf-8")
            assert "sdpm-narration" not in text and "__sdpmNarration" not in text

    def test_the_line_map_still_points_at_the_slide_script(self, tmp_path):
        from sdpm.config import TEMPLATES_DIR
        from sdpm.engine.html.assemble import assemble_deck
        from sdpm.engine.html.template import load_template_html

        deck = _deck(tmp_path, SLIDES)
        template = load_template_html(TEMPLATES_DIR / "blank-light.pptx", cache_root=tmp_path / "cache")
        result = assemble_deck(slides=list(SLIDES.items()), template=template, art_direction_html="",
                               default_background=None, default_text_color=None, title="t", deck_dir=deck,
                               narration=True)
        assert result.narration is True
        lines = result.html.split("\n")
        script_ranges = [(s, e) for s, e, owner in result.line_map if owner == "chart"][1:]
        assert script_ranges
        for start, end in script_ranges:
            assert lines[start - 1].startswith('<script>__sdpmSlide("chart"')
            assert "var x=1;" in "\n".join(lines[start - 1:end])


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

    def test_a_non_boolean_does_not_turn_it_on(self, tmp_path):
        deck = _deck(tmp_path, {"cover": SLIDES["cover"]}, narration="yes")
        assert api.generate_html(deck)["narration"] is False
