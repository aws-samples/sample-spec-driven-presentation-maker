# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Which of the fonts a deck names this machine does not have (``sdpm.engine.preview.fonts``).

fontconfig answers a request for a font that is not installed with another font and exit
code 0, so a preview laid out in a substitute looks like any other preview. The deck names
its fonts; the build and the measure report now name the ones that came back as another
family.

``fc-match`` is faked here (the suite turns the check off for every other test, so a
build's warnings do not depend on the host's fonts); one case asks the real one where it
exists.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest
from lxml import etree
from pptx import Presentation

import fake_libreoffice
import sdpm.api
from sdpm.engine.preview import fonts
from sdpm.engine.preview.measure import format_measure_report

A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
TEMPLATE = Path(__file__).parent.parent / "sdpm" / "templates" / "blank-dark.pptx"

#: What a machine with Meiryo and Amazon Ember, and nothing else the decks here name, answers.
INSTALLED = {
    "meiryo": ["Meiryo", "メイリオ"],
    "メイリオ": ["Meiryo", "メイリオ"],
    "amazon ember": ["Amazon Ember"],
}
FALLBACK = ["Noto Sans"]


def _machine(name: str) -> list[str]:
    return INSTALLED.get(name.casefold(), FALLBACK)


@pytest.fixture()
def font_check(monkeypatch):
    """The check is on, and asks ``_machine`` instead of fontconfig. Returns the names asked."""
    asked: list[str] = []

    def match(name: str) -> list[str]:
        asked.append(name)
        return _machine(name)

    monkeypatch.delenv("SDPM_FONT_CHECK")
    monkeypatch.setattr(fonts, "fc_match", match)
    return asked


def _built(slides: list[dict], deck_fonts: dict | None = None):
    from sdpm.engine.builder import PPTXBuilder

    builder = PPTXBuilder(
        str(TEMPLATE),
        fonts=deck_fonts or {"fullwidth": "Meiryo", "halfwidth": "Amazon Ember"},
        default_text_color="#FFFFFF",
    )
    for slide in slides:
        builder.add_slide(slide)
    return builder.prs


def _textbox(text: str) -> dict:
    return {"type": "textbox", "x": 100, "y": 100, "width": 900, "height": 200,
            "fontSize": 24, "text": text}


BODY = {"layout": "Blank", "elements": [_textbox("日本語とEnglish")]}
TITLED = {"layout": "Title and Content", "placeholders": {"0": "A title"},
          "elements": [_textbox("本文")]}


class TestNamedFonts:
    def test_the_families_the_runs_name(self):
        assert fonts.named_fonts(_built([BODY])) == ["Amazon Ember", "Meiryo"]

    def test_an_inline_font_is_named_too(self):
        prs = _built([{"layout": "Blank", "elements": [
            _textbox("{{font=Ember Modern Text:Heading}} 本文")]}])
        assert "Ember Modern Text" in fonts.named_fonts(prs)

    def test_the_themes_font_is_asked_for_only_where_a_run_leaves_it_to_the_theme(self):
        # Every run on BODY names its fonts, so the theme's Calibri sets nothing there.
        # A title placeholder names none: it is set in the theme's.
        assert "Calibri" not in fonts.named_fonts(_built([BODY]))
        assert "Calibri" in fonts.named_fonts(_built([BODY, TITLED]))

    def test_a_reference_to_the_theme_is_not_a_family(self):
        prs = _built([{"layout": "Blank", "elements": [_textbox("{{font=+mn-lt:Body}}")]}])
        assert not [name for name in fonts.named_fonts(prs) if name.startswith("+")]

    def test_a_run_with_no_text_asks_for_nothing(self):
        prs = _built([{"layout": "Blank", "elements": [_textbox("{{font=Unused Face:   }}")]}])
        assert "Unused Face" not in fonts.named_fonts(prs)

    def test_a_layout_no_slide_uses_is_not_read(self):
        prs = Presentation(str(TEMPLATE))
        for sld_id in list(prs.slides._sldIdLst):
            prs.part.drop_rel(sld_id.rId)
            prs.slides._sldIdLst.remove(sld_id)
        used, unused = prs.slide_layouts[0], prs.slide_layouts[1]
        for layout, face in ((used, "Used Layout Face"), (unused, "Unused Layout Face")):
            props = etree.SubElement(layout._element, f"{A}defRPr")
            etree.SubElement(props, f"{A}latin").set("typeface", face)
        slide = prs.slides.add_slide(used)
        slide.shapes.add_textbox(0, 0, 914400, 914400).text_frame.text = "inherits its font"

        named = fonts.named_fonts(prs)
        assert "Used Layout Face" in named and "Unused Layout Face" not in named


class TestCheckFonts:
    @pytest.fixture(autouse=True)
    def _check_is_on(self, monkeypatch):
        monkeypatch.delenv("SDPM_FONT_CHECK")

    def test_every_font_installed(self):
        assert fonts.check_fonts(["Meiryo", "Amazon Ember"], _machine) == {
            "status": "ok", "named": ["Meiryo", "Amazon Ember"], "missing": []}

    def test_a_font_answered_with_another_family_is_missing(self):
        # fc-match "Ember Modern Text" prints Amazon Ember and exits 0.
        check = fonts.check_fonts(["Ember Modern Text", "Meiryo"], lambda name: (
            ["Amazon Ember"] if name == "Ember Modern Text" else _machine(name)))
        assert check["status"] == "missing"
        assert check["missing"] == [{"font": "Ember Modern Text", "substitute": "Amazon Ember"}]

    @pytest.mark.parametrize("name", ["MEIRYO", "meiryo", "メイリオ"])
    def test_a_font_is_installed_under_any_of_its_names_whatever_the_case(self, name):
        assert fonts.check_fonts([name], _machine)["status"] == "ok"

    def test_fontconfig_with_nothing_to_give(self):
        check = fonts.check_fonts(["Meiryo"], lambda name: [])
        assert check["missing"] == [{"font": "Meiryo", "substitute": None}]

    def test_no_fontconfig_to_ask_is_not_a_pass(self):
        check = fonts.check_fonts(["Meiryo", "Arial"], lambda name: None)
        assert check == {"status": "unchecked", "named": ["Meiryo", "Arial"], "missing": []}

    def test_the_switch_turns_it_off(self, monkeypatch):
        monkeypatch.setenv("SDPM_FONT_CHECK", "none")
        asked: list[str] = []
        check = fonts.check_fonts(["Arial"], lambda name: asked.append(name) or FALLBACK)
        assert check["status"] == "off" and check["missing"] == [] and asked == []


class TestFcMatch:
    @pytest.fixture()
    def calls(self, monkeypatch):
        """``fc-match`` is on the PATH and prints two names. Returns the commands run."""
        ran: list[list[str]] = []

        def run(cmd, **kwargs):
            ran.append(list(cmd))
            return subprocess.CompletedProcess(cmd, 0, stdout="Meiryo\nメイリオ\n", stderr="")

        monkeypatch.setattr(fonts.shutil, "which", lambda name: f"/usr/bin/{name}")
        monkeypatch.setattr(fonts.subprocess, "run", run)
        return ran

    def test_every_name_the_matched_font_goes_by(self, calls):
        assert fonts.fc_match("Meiryo") == ["Meiryo", "メイリオ"]
        assert calls == [["/usr/bin/fc-match", "-f", "%{[]family{%{family}\n}}", "--", "Meiryo"]]

    @pytest.mark.parametrize("name, pattern", [
        ("UD Digi Kyokasho N-R", "UD Digi Kyokasho N\\-R"),  # "-" starts the point size
        ("Name: Subtitle", "Name\\: Subtitle"),              # ":" starts a property
        ("One, Two", "One\\, Two"),                          # "," separates families
        ("Back\\slash", "Back\\\\slash"),
        ("--help", "\\-\\-help"),                              # a name is never an option
    ])
    def test_a_family_name_is_not_read_as_a_pattern(self, calls, name, pattern):
        fonts.fc_match(name)
        assert calls[0][-1] == pattern

    def test_no_fc_match_on_this_machine(self, monkeypatch):
        monkeypatch.setattr(fonts.shutil, "which", lambda name: None)
        assert fonts.fc_match("Meiryo") is None

    def test_an_fc_match_that_fails_is_no_answer(self, monkeypatch):
        monkeypatch.setattr(fonts.shutil, "which", lambda name: f"/usr/bin/{name}")
        monkeypatch.setattr(fonts.subprocess, "run", lambda cmd, **kwargs: (
            subprocess.CompletedProcess(cmd, 1, stdout="", stderr="Fontconfig error")))
        assert fonts.fc_match("Meiryo") is None

    @pytest.mark.skipif(shutil.which("fc-match") is None, reason="needs fontconfig's fc-match")
    def test_the_real_fc_match_gives_another_family_for_a_font_nobody_has(self, monkeypatch):
        monkeypatch.delenv("SDPM_FONT_CHECK")
        name = "No Such Family 721-Regular: test, only"
        check = fonts.check_fonts([name])
        assert check["status"] == "missing"
        [entry] = check["missing"]
        assert entry["font"] == name and entry["substitute"] not in (None, "", name)


class TestLines:
    MISSING = {"status": "missing", "named": ["Calibri", "Meiryo"],
               "missing": [{"font": "Calibri", "substitute": "Noto Sans"},
                           {"font": "Zapf", "substitute": None}]}

    def test_one_line_names_every_missing_font(self):
        [line] = fonts.font_warnings(self.MISSING)
        assert line.startswith('fonts not found on this machine: "Calibri", "Zapf" ')

    def test_the_line_does_not_say_which_font_is_used_instead(self):
        # fontconfig's answer for the bare name is not what Japanese text is set in.
        [line] = fonts.font_warnings(self.MISSING)
        assert "Noto Sans" not in line

    def test_a_check_that_did_not_run_says_so_and_names_the_fonts(self):
        [line] = fonts.font_warnings({"status": "unchecked", "named": ["Calibri", "Meiryo"],
                                      "missing": []})
        assert line.startswith("fonts not checked: fc-match (fontconfig) is not on this machine")
        assert '"Calibri", "Meiryo"' in line

    @pytest.mark.parametrize("check", [
        {"status": "ok", "named": ["Meiryo"], "missing": []},
        {"status": "off", "named": ["Meiryo"], "missing": []},
        {"status": "unchecked", "named": [], "missing": []},  # a deck that names no font
    ])
    def test_nothing_to_say(self, check):
        assert fonts.font_warnings(check) == []

    def test_the_measure_report_names_them_after_the_sizes(self):
        base = format_measure_report({}, page_to_slug={})
        report = format_measure_report({}, page_to_slug={},
                                       fonts=fonts.missing_fonts(self.MISSING))
        assert report.startswith(base)
        assert report[len(base):].split("\n") == [
            "",
            "",
            '⚠ Fonts not found on this machine: "Calibri", "Zapf". The sizes above were '
            "measured in substitutes and differ where the fonts are installed.",
        ]

    @pytest.mark.parametrize("lines", [None, []])
    def test_the_measure_report_is_as_before_when_no_font_is_missing(self, lines):
        assert format_measure_report({}, page_to_slug={}, fonts=lines) \
            == format_measure_report({}, page_to_slug={})


def _deck(tmp_path: Path, deck_fonts: dict) -> Path:
    deck = tmp_path / "deck"
    (deck / "slides").mkdir(parents=True)
    (deck / "specs").mkdir()
    (deck / "deck.json").write_text(json.dumps({
        "template": "blank-dark", "defaultTextColor": "#FFFFFF", "fonts": deck_fonts}))
    (deck / "specs" / "outline.md").write_text("- [body] body\n- [titled] titled\n")
    (deck / "slides" / "body.json").write_text(json.dumps(BODY, ensure_ascii=False))
    (deck / "slides" / "titled.json").write_text(json.dumps(TITLED, ensure_ascii=False))
    return deck


def _font_lines(warnings: list[str]) -> list[str]:
    return [w for w in warnings if w.startswith("fonts not ")]


class TestBuild:
    FONTS = {"fullwidth": "Meiryo", "halfwidth": "Ember Modern Text"}

    def test_a_build_names_the_fonts_this_machine_does_not_have(self, tmp_path, font_check):
        result = sdpm.api.generate(_deck(tmp_path, self.FONTS), output_path=tmp_path / "out.pptx")
        [line] = _font_lines(result["warnings"])
        assert line.startswith(
            'fonts not found on this machine: "Calibri", "Ember Modern Text" ')
        assert font_check == ["Calibri", "Ember Modern Text", "Meiryo"]  # each asked once

    def test_a_build_on_a_machine_with_every_font_says_nothing(self, tmp_path, font_check):
        deck = _deck(tmp_path, {"fullwidth": "Meiryo", "halfwidth": "Amazon Ember"})
        (deck / "specs" / "outline.md").write_text("- [body] body\n")  # no title: no theme font
        result = sdpm.api.generate(deck, output_path=tmp_path / "out.pptx")
        assert _font_lines(result["warnings"]) == []

    def test_a_build_with_no_fontconfig_says_it_did_not_check(self, tmp_path, monkeypatch):
        monkeypatch.delenv("SDPM_FONT_CHECK")
        monkeypatch.setattr(fonts, "fc_match", lambda name: None)
        result = sdpm.api.generate(_deck(tmp_path, self.FONTS), output_path=tmp_path / "out.pptx")
        [line] = _font_lines(result["warnings"])
        assert line.startswith("fonts not checked: ") and '"Ember Modern Text"' in line

    def test_the_suite_runs_with_the_check_off(self, tmp_path, monkeypatch):
        monkeypatch.setattr(fonts, "fc_match", lambda name: FALLBACK)
        result = sdpm.api.generate(_deck(tmp_path, self.FONTS), output_path=tmp_path / "out.pptx")
        assert _font_lines(result["warnings"]) == []

    def test_with_checks_the_result_names_the_fonts_and_asks_nothing(self, tmp_path, font_check):
        # The caller asks the machine when it has a report to put the answer in.
        result = sdpm.api.generate(_deck(tmp_path, self.FONTS), output_path=tmp_path / "out.pptx",
                                   include_checks=True)
        assert _font_lines(result["warnings"]) == []
        assert result["checks"]["fonts"] == ["Calibri", "Ember Modern Text", "Meiryo"]
        assert font_check == []

    def test_a_partial_build_does_not_check(self, tmp_path, font_check):
        result = sdpm.api.generate(_deck(tmp_path, self.FONTS), output_path=tmp_path / "iso.pptx",
                                   only_slugs={"body"}, include_checks=True)
        assert "fonts" not in result["checks"] and font_check == []


class TestMeasure:
    FONTS = TestBuild.FONTS

    def test_the_measure_report_says_which_fonts_it_was_not_measured_in(
            self, tmp_path, monkeypatch, font_check):
        fake_libreoffice.install(monkeypatch)
        with sdpm.api.refresh_pptx(_deck(tmp_path, self.FONTS), [], ["body"]) as refresh:
            report = refresh.result["measure"]
        assert report.startswith("📐 Text measurement") and "Slide body:" in report
        assert report.split("\n")[-2:] == [
            "",
            '⚠ Fonts not found on this machine: "Calibri", "Ember Modern Text". The sizes '
            "above were measured in substitutes and differ where the fonts are installed.",
        ]
        # Asked once, for the report; neither build asks.
        assert font_check == ["Calibri", "Ember Modern Text", "Meiryo"]

    def test_a_rebuild_that_measures_nothing_does_not_ask(self, tmp_path, monkeypatch, font_check):
        # Every edit rebuilds the deck; only a measurement has somewhere to say it.
        fake_libreoffice.install(monkeypatch)
        with sdpm.api.refresh_pptx(_deck(tmp_path, self.FONTS), ["slides/body.json"], None) as refresh:
            assert refresh.pptx_path is not None and "measure" not in refresh.result
        assert font_check == []

    def test_a_check_that_did_not_run_is_not_repeated_on_every_measure(
            self, tmp_path, monkeypatch):
        monkeypatch.delenv("SDPM_FONT_CHECK")
        monkeypatch.setattr(fonts, "fc_match", lambda name: None)
        fake_libreoffice.install(monkeypatch)
        with sdpm.api.refresh_pptx(_deck(tmp_path, self.FONTS), [], ["body"]) as refresh:
            report = refresh.result["measure"]
        assert report.startswith("📐 Text measurement") and "Fonts" not in report
