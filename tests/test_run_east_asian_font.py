# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""The East Asian typeface (<a:ea>) on every run the builder fonts.

PowerPoint picks a run's font per script: ``a:latin`` for Latin text,
``a:ea`` for CJK. python-pptx writes only ``a:latin``, so a run styled with
the deck's ``fonts.fullwidth`` used to carry that name where PowerPoint never
looks, and Japanese text fell back to the theme's East Asian font — empty in
the bundled templates, so the renderer chose for itself (LibreOffice embedded
Noto Sans for a deck that asked for Noto Serif JP), and a Latin font without
CJK glyphs produced tofu.

Runs whose font is inherited on purpose (a title placeholder, an imported
``_lstStyle``) carry no ``a:latin``, and keep carrying no ``a:ea``.

``{{font=…}}`` names the Latin face, and the East Asian one only for a family
that sets CJK text; ``{{eafont=…}}`` names the East Asian face outright. A
``font=`` used to name both whatever the family, so a Latin face on Japanese
text became the East Asian font — and an import that read only ``a:latin``
made a round trip do exactly that.
"""

from pathlib import Path

import pytest
from lxml import etree

A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
TEMPLATE = Path(__file__).parent.parent / "sdpm" / "templates" / "blank-dark.pptx"

FULLWIDTH = "Meiryo"
HALFWIDTH = "Arial"


def _slide(slide_def: dict, fonts: dict | None = None):
    """Build one slide in memory and return its python-pptx slide."""
    from sdpm.engine.builder import PPTXBuilder

    builder = PPTXBuilder(
        str(TEMPLATE),
        fonts={"fullwidth": FULLWIDTH, "halfwidth": HALFWIDTH} if fonts is None else fonts,
        default_text_color="#FFFFFF",
    )
    builder.add_slide(slide_def)
    return builder.prs.slides[0]


def _runs(slide) -> list[tuple[str, str | None, str | None]]:
    """(text, a:latin typeface, a:ea typeface) for every run on the slide."""
    out = []
    for sp in slide.shapes:
        for r in sp._element.iter(f"{A}r"):
            t = r.find(f"{A}t")
            rPr = r.find(f"{A}rPr")
            latin = rPr.find(f"{A}latin") if rPr is not None else None
            ea = rPr.find(f"{A}ea") if rPr is not None else None
            out.append((
                t.text if t is not None else "",
                latin.get("typeface") if latin is not None else None,
                ea.get("typeface") if ea is not None else None,
            ))
    return out


def _textbox(**props) -> dict:
    return {"type": "textbox", "x": 100, "y": 100, "width": 900, "height": 200,
            "fontSize": 24, **props}


def _deck(*elements) -> dict:
    return {"layout": "Blank", "elements": list(elements)}


class TestEastAsianFontOnRuns:
    def test_a_cjk_run_names_the_decks_fullwidth_font(self):
        runs = _runs(_slide(_deck(_textbox(text="日本語の見出し"))))
        assert runs == [("日本語の見出し", FULLWIDTH, FULLWIDTH)]

    def test_a_latin_run_names_it_too_so_a_stray_cjk_char_still_resolves(self):
        # Runs are split by character width, so a:latin differs per run while
        # a:ea stays the deck's Japanese font on both.
        runs = _runs(_slide(_deck(_textbox(text="日本語とEnglish"))))
        assert runs == [("日本語と", FULLWIDTH, FULLWIDTH),
                        (" English", HALFWIDTH, FULLWIDTH)]

    def test_ea_follows_latin_as_the_schema_requires(self):
        # CT_TextCharacterProperties is an ordered sequence; PowerPoint drops
        # children that appear out of order.
        slide = _slide(_deck(_textbox(text="日本語")))
        (r,) = list(slide.shapes[0]._element.iter(f"{A}r"))
        tags = [c.tag.split("}")[1] for c in r.find(f"{A}rPr")]
        assert tags.index("ea") == tags.index("latin") + 1

    @pytest.mark.parametrize("element", [
        {"type": "shape", "shape": "rectangle", "x": 10, "y": 10, "width": 400,
         "height": 200, "fill": "#333333", "text": "図形の日本語"},
        {"type": "freeform", "x": 10, "y": 10, "width": 400, "height": 200,
         "fill": "#333333", "text": "図形の日本語",
         "path": [{"cmd": "M", "x": 0, "y": 0}, {"cmd": "L", "x": 400, "y": 0},
                  {"cmd": "L", "x": 400, "y": 200}, {"cmd": "Z"}]},
        {"type": "table", "x": 10, "y": 10, "width": 400, "height": 100,
         "rows": [["表の日本語"]]},
    ], ids=["shape", "freeform", "table"])
    def test_every_text_surface_carries_it(self, element):
        assert (FULLWIDTH, FULLWIDTH) in [(latin, ea) for _, latin, ea in
                                          _runs(_slide(_deck(element)))]

    def test_speaker_notes_carry_it(self):
        slide = _slide({"layout": "Blank", "elements": [], "notes": "日本語のノート"})
        runs = [(latin, ea) for _, latin, ea in
                _runs(slide.notes_slide) if _ == "日本語のノート"]
        assert runs == [(FULLWIDTH, FULLWIDTH)]

    def test_an_inline_font_marker_names_itself_on_both(self):
        runs = _runs(_slide(_deck(_textbox(text="{{font=Yu Gothic:日本語}}"))))
        assert runs == [("日本語", "Yu Gothic", "Yu Gothic")]

    def test_a_latin_family_is_not_made_the_east_asian_font(self):
        # Arial has no Japanese glyphs: as the East Asian font it left the
        # renderer to pick a face of its own for this text.
        runs = _runs(_slide(_deck(_textbox(text="{{font=Arial:日本語テキスト}}"))))
        assert runs == [("日本語テキスト", "Arial", FULLWIDTH)]

    def test_eafont_names_the_east_asian_face(self):
        runs = _runs(_slide(_deck(_textbox(text="{{eafont=Kiwi Maru:日本語}}"))))
        assert runs == [("日本語", FULLWIDTH, "Kiwi Maru")]

    @pytest.mark.parametrize("latin", ["Arial", "Meiryo UI"])
    def test_eafont_is_the_east_asian_face_whatever_font_says(self, latin):
        runs = _runs(_slide(_deck(_textbox(
            text=f"{{{{font={latin},eafont=Yu Gothic:日本語とEnglish}}}}"))))
        assert [(lt, ea) for _, lt, ea in runs] == [(latin, "Yu Gothic")] * 2

    def test_a_latin_family_names_no_ea_where_the_deck_has_none(self):
        runs = _runs(_slide(_deck(_textbox(text="{{font=Arial:日本語}}")),
                            fonts={"fullwidth": None, "halfwidth": HALFWIDTH}))
        assert runs == [("日本語", "Arial", None)]

    def test_font_family_restyles_latin_only_and_leaves_ea_japanese(self):
        # fontFamily is the halfwidth font (a code face, say) — it must not
        # become the Japanese font.
        runs = _runs(_slide(_deck(_textbox(text="日本語とcode",
                                           fontFamily="Lucida Console"))))
        assert runs == [("日本語と", FULLWIDTH, FULLWIDTH),
                        (" code", "Lucida Console", FULLWIDTH)]

    def test_a_deck_with_no_fullwidth_font_writes_no_ea(self):
        runs = _runs(_slide(_deck(_textbox(text="日本語")),
                            fonts={"fullwidth": None, "halfwidth": HALFWIDTH}))
        assert runs == [("日本語", None, None)]

    def test_a_title_placeholder_keeps_the_templates_own_font(self):
        slide = _slide({"layout": "Title and Content",
                        "placeholders": {"0": "日本語の題"}, "elements": []})
        runs = [(latin, ea) for text, latin, ea in _runs(slide)
                if text == "日本語の題"]
        assert runs == [(None, None)]

    @pytest.mark.parametrize("marker, expected", [
        # A Latin face: the title's Japanese font stays the template's, and
        # the deck's body font does not replace it.
        ("font=Arial", ("Arial", None)),
        ("font=Yu Gothic", ("Yu Gothic", "Yu Gothic")),
        ("eafont=Kiwi Maru", (None, "Kiwi Maru")),
    ])
    def test_a_marker_in_a_title_names_only_what_it_says(self, marker, expected):
        slide = _slide({"layout": "Title and Content", "elements": [],
                        "placeholders": {"0": f"{{{{{marker}:日本語の題}}}}"}})
        runs = [(latin, ea) for text, latin, ea in _runs(slide)
                if text == "日本語の題"]
        assert runs == [expected]

    def test_ea_without_latin_still_sits_where_the_schema_puts_it(self):
        # No a:latin to follow: a:ea must still come after the fill and the
        # highlight, or PowerPoint drops what is out of order.
        slide = _slide({"layout": "Title and Content", "elements": [], "placeholders": {
            "0": "{{eafont=Yu Gothic,#FF9900,highlight=#333333:日本語の題}}"}})
        (rPr,) = [r.find(f"{A}rPr") for sp in slide.shapes
                  for r in sp._element.iter(f"{A}r")
                  if r.find(f"{A}t").text == "日本語の題"]
        tags = [c.tag.split("}")[1] for c in rPr]
        assert tags == ["solidFill", "highlight", "ea"]


class TestKnownEastAsianFamilies:
    """Which families ``font=`` also makes the East Asian font."""

    # The families ``font=`` carries on Japanese text in 88 real decks.
    @pytest.mark.parametrize("name", [
        "Noto Sans JP", "Meiryo", "Meiryo UI", "メイリオ", "Yu Gothic",
        "思源黑体", "HGP創英角ｺﾞｼｯｸUB", "游ゴシック", "Hiragino Sans", "MS PGothic",
        "Noto Sans CJK JP", "IBM Plex Sans KR", "Microsoft YaHei", "Malgun Gothic",
        "+mn-ea", "+mj-ea",
    ])
    def test_a_cjk_family_is_known(self, name):
        from sdpm.utils.text import is_east_asian_font

        assert is_east_asian_font(name)

    @pytest.mark.parametrize("name", [
        "Amazon Ember Display", "Amazon Ember", "Ember Modern Text", "AWS Diatype",
        "Consolas", "Arial", "Lucida Console", "+mn-lt", "+mj-lt",
        "Century Gothic",      # "Gothic" alone says nothing
        "Alegreya Sans SC",    # SC: small caps
        "", None,
    ])
    def test_a_latin_family_is_not(self, name):
        from sdpm.utils.text import is_east_asian_font

        assert not is_east_asian_font(name)


class TestFontMarkers:
    """The two keys as the parser reads them."""

    @pytest.mark.parametrize("text, expected", [
        ("{{font=Arial:x}}", {"fontName": "Arial"}),
        ("{{eafont=Yu Gothic:x}}", {"eaFontName": "Yu Gothic"}),
        ("{{font=Arial,eafont=Yu Gothic:x}}",
         {"fontName": "Arial", "eaFontName": "Yu Gothic"}),
        # A family whose name ends in "pt" was read as a size that did not
        # parse, and the font was dropped.
        ("{{font=Segoe Script:x}}", {"fontName": "Segoe Script"}),
        ("{{eafont=Prompt,24pt:x}}", {"eaFontName": "Prompt", "fontSize": 24}),
    ])
    def test_each_key_is_read_into_its_own_field(self, text, expected):
        from sdpm.utils.text import parse_styled_text

        assert parse_styled_text(text) == [{"text": "x", **expected}]

    def test_eafont_alone_is_prose_and_is_still_spaced(self):
        # font= marks code or imported text and is left verbatim; a Japanese
        # phrase set in another Japanese face is ordinary prose.
        from sdpm.utils.text import parse_styled_text

        assert parse_styled_text("{{eafont=Yu Gothic:日本語とEnglish}}")[0]["text"] \
            == "日本語と English"
        assert parse_styled_text("{{font=Arial:日本語とEnglish}}")[0]["text"] \
            == "日本語とEnglish"


class TestRoundTrip:
    """Build → import → build keeps both faces of every run."""

    FONTS = {"fullwidth": FULLWIDTH, "halfwidth": HALFWIDTH}
    # What an import writes as the deck's fonts when the theme names no East
    # Asian one: the runs carry theirs or nothing does.
    IMPORTED_FONTS = {"fullwidth": "", "halfwidth": "Calibri"}

    def _imported(self, pptx: Path, out: Path) -> dict:
        from sdpm.engine.converter.pipeline import pptx_to_json

        return pptx_to_json(pptx, out)["slides"][-1]

    def _texts(self, slide: dict) -> list[str]:
        return [e["text"] for e in slide["elements"] if e.get("text")]

    def _rebuilt(self, slide: dict, fonts: dict) -> list:
        return _runs(_slide({"layout": "Blank", "elements": slide["elements"]},
                            fonts=fonts))

    def _source(self, tmp_path: Path, latin: str, ea: str, text: str = "日本語テキスト") -> Path:
        """A deck with one run naming two faces, as PowerPoint writes them."""
        from pptx import Presentation

        prs = Presentation(str(TEMPLATE))
        slide = prs.slides.add_slide(prs.slide_layouts[6])
        run = slide.shapes.add_textbox(914400, 914400, 4572000, 914400) \
            .text_frame.paragraphs[0].add_run()
        run.text = text
        run.font.name = latin
        etree.SubElement(run._r.get_or_add_rPr(), f"{A}ea").set("typeface", ea)
        prs.save(tmp_path / "source.pptx")
        return tmp_path / "source.pptx"

    def test_a_built_latin_and_japanese_textbox_comes_back_as_built(self, tmp_path):
        from sdpm.engine.builder import PPTXBuilder

        builder = PPTXBuilder(str(TEMPLATE), fonts=self.FONTS, default_text_color="#FFFFFF")
        builder.add_slide(_deck(_textbox(text="日本語とEnglish")))
        builder.prs.save(tmp_path / "built.pptx")
        built = _runs(builder.prs.slides[0])
        assert built == [("日本語と", FULLWIDTH, FULLWIDTH), (" English", HALFWIDTH, FULLWIDTH)]

        slide = self._imported(tmp_path / "built.pptx", tmp_path / "imported")
        assert self._texts(slide) == [
            f"{{{{font={FULLWIDTH}:日本語と}}}}{{{{font={HALFWIDTH}: English}}}}"]
        assert self._rebuilt(slide, self.FONTS) == built
        # With the fonts the import itself wrote, the Japanese run still names
        # its face. The Latin run names none: it holds nothing one would set.
        assert self._rebuilt(slide, self.IMPORTED_FONTS) == [
            ("日本語と", FULLWIDTH, FULLWIDTH), (" English", HALFWIDTH, None)]

    @pytest.mark.parametrize("latin, ea, text", [
        # Japanese text in a box fonted Arial, with its own Japanese face.
        ("Arial", "Yu Gothic", "{{font=Arial,eafont=Yu Gothic:日本語テキスト}}"),
        # One CJK family on both: font= says it all.
        ("Meiryo UI", "Meiryo UI", "{{font=Meiryo UI:日本語テキスト}}"),
        # A family the builder does not know: both are spelled out.
        ("Kiwi Maru", "Kiwi Maru", "{{font=Kiwi Maru,eafont=Kiwi Maru:日本語テキスト}}"),
    ])
    def test_a_run_naming_two_faces_keeps_both(self, tmp_path, latin, ea, text):
        imported = self._imported(self._source(tmp_path, latin, ea), tmp_path / "imported")
        assert self._texts(imported) == [text]
        for fonts in (self.FONTS, self.IMPORTED_FONTS):
            assert self._rebuilt(imported, fonts) == [("日本語テキスト", latin, ea)]

    def test_an_english_run_translated_is_set_in_the_decks_japanese_font(self, tmp_path):
        # English decks name their Latin family as the East Asian font too.
        # Imported as it stands, it was the font of the Japanese that replaced
        # the text — one with no Japanese glyphs.
        source = self._source(tmp_path, "Amazon Ember", "Amazon Ember", text="Context for agents")
        imported = self._imported(source, tmp_path / "imported")
        assert self._texts(imported) == ["{{font=Amazon Ember:Context for agents}}"]

        translated = _deck(_textbox(text="{{font=Amazon Ember:エージェントに文脈を}}"))
        assert _runs(_slide(translated)) == [("エージェントに文脈を", "Amazon Ember", FULLWIDTH)]

    def test_minimal_output_drops_both_keys(self):
        from sdpm.engine.schema.minimal import minimize

        (elem,) = minimize([_textbox(
            text="{{font=Arial,eafont=Yu Gothic:日本語}}{{bold,eafont=Yu Gothic:太字}}")])
        assert elem["text"] == "日本語{{bold:太字}}"
