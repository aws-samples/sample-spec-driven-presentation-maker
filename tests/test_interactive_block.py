# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""The ``interactive`` element: a part of a PPTX slide the presenter operates.

What the file holds was read from decks PowerPoint's own "interactive slide" feature made,
so these tests hold the build to that shape; that PowerPoint runs it is checked by hand and
said in the guide. Here: the block goes onto the slide and comes back off it unchanged, a
fragment becomes one self-contained document, everything that goes wrong is said with the
build's other warnings, and an import followed by a build puts the same block back.

No test here starts a browser (conftest turns it off); the picture is given with ``poster``
or the stand-in is expected. ``tests/test_interactive_block_browser.py`` runs the document.
"""

from __future__ import annotations

import base64
import io
import json
import re
import zipfile
from pathlib import Path

import pytest
from PIL import Image
from pptx import Presentation

from sdpm import api
from sdpm.engine.html.slide_js import LIBRARIES
from sdpm.engine.interactive import document, package, poster
from sdpm.engine.interactive.document import BlockSourceError, build_document, is_document
from sdpm.engine.interactive.package import BLOCK_NAME, MC_NS, P_NS, add_block, read_block
from sdpm.engine.schema.lint import lint

ROOT = Path(__file__).parent.parent
TEMPLATE = ROOT / "sdpm" / "templates" / "blank-dark.pptx"
GUIDES = ROOT / "sdpm" / "references" / "guides"

FRAGMENT = """<div class="stage">
  <h1>Latency</h1>
  <button class="go">Go</button>
  <style>.stage { padding: 40px; } h1 { color: var(--sdpm-theme-accent1); }</style>
  <script>stage.querySelector(".go").addEventListener("click", function () { stage.classList.add("on"); });</script>
</div>
"""
DOCUMENT = ('<!DOCTYPE html>\n<html lang="ja"><head><meta charset="utf-8"><title>手書き</title></head>'
            '<body><p id="a">"引用" &amp; <b>太字</b> </script-ish></p>'
            "<script>var s = '</' + 'script>'; document.title = s.length + \"件\";</script></body></html>\n")


def _png(color: str = "#336699", size: tuple[int, int] = (320, 180)) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", size, color).save(out, "PNG")
    return out.getvalue()


def _blocks(prs) -> list[tuple[int, package.Block]]:
    """(slide number, block) for every block of a presentation, in slide and drawing order."""
    found = []
    for number, slide in enumerate(prs.slides, 1):
        for node in slide.shapes._spTree:
            block = read_block(node, slide.part)
            if block is not None:
                found.append((number, block))
    return found


def _block_node(prs):
    """(slide, node) of the first block of a presentation."""
    for slide in prs.slides:
        for node in slide.shapes._spTree:
            if node.tag == f"{{{MC_NS}}}AlternateContent":
                return slide, node
    raise AssertionError("no block in the presentation")


@pytest.fixture()
def deck(tmp_path):
    """A deck directory with one fragment and one poster, and a way to build it."""
    root = tmp_path / "deck"
    for name in ("slides", "specs", "includes", "images"):
        (root / name).mkdir(parents=True)
    (root / "deck.json").write_text(json.dumps({
        "template": str(TEMPLATE), "fonts": {"halfwidth": "Arial", "fullwidth": "Meiryo"},
        "defaultTextColor": "#FFFFFF"}), encoding="utf-8")
    (root / "includes" / "latency.html").write_text(FRAGMENT, encoding="utf-8")
    (root / "images" / "latency.png").write_bytes(_png())

    def build(*slides: dict, name: str = "out.pptx") -> tuple[Presentation, list[str]]:
        for old in (root / "slides").glob("*.json"):
            old.unlink()
        lines = []
        for i, slide in enumerate(slides, 1):
            (root / "slides" / f"s{i:02d}.json").write_text(json.dumps(slide, ensure_ascii=False), encoding="utf-8")
            lines.append(f"- [s{i:02d}] a slide")
        (root / "specs" / "outline.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
        result = api.generate(root, output_path=tmp_path / name)
        return Presentation(str(tmp_path / name)), result["warnings"]

    build.root = root
    build.out = tmp_path
    return build


def _slide(*elements: dict, title: str = "") -> dict:
    """A slide of these elements, on the layout without a title unless a title is asked for:
    ``BLOCK`` fills the slide, which is for a slide that has none. A block where a title
    belongs, or over one, is what ``TestWhatABlockCovers`` is about."""
    if not title:
        return {"layout": "Blank", "elements": list(elements)}
    return {"layout": "Title Only", "placeholders": {"0": title}, "elements": list(elements)}


BLOCK = {"type": "htmlBlock", "src": "includes/latency.html", "poster": "images/latency.png"}


# ── the block in the file ────────────────────────────────────────────────

class TestPackage:
    def _saved(self, tmp_path, html: str, **kwargs):
        prs = Presentation(str(TEMPLATE))
        slide = prs.slides.add_slide(prs.slide_layouts[0])
        add_block(prs, slide, html, _png(), **kwargs)
        path = tmp_path / "block.pptx"
        prs.save(str(path))
        return path

    @pytest.mark.parametrize("html", [
        DOCUMENT,
        "<p>plain</p>",
        "<p>日本語と emoji 🎛 と \u2028 行区切り</p>",
        "<a href='x?a=1&b=2'>\"q\" &lt; &#x26; \\ \\u0041 \t\r\n</a>",
    ])
    def test_the_document_comes_back_character_for_character(self, tmp_path, html):
        prs = Presentation(str(self._saved(tmp_path, html)))
        [(_, block)] = _blocks(prs)
        assert block.html == html

    def test_the_block_fills_the_slide_unless_a_box_is_given(self, tmp_path):
        prs = Presentation(str(self._saved(tmp_path, "<p>x</p>")))
        [(_, block)] = _blocks(prs)
        assert block.box == (0, 0, prs.slide_width, prs.slide_height)
        prs = Presentation(str(self._saved(tmp_path, "<p>x</p>", box=(10, 20, 3000, 4000))))
        assert _blocks(prs)[0][1].box == (10, 20, 3000, 4000)

    def test_a_reader_that_does_not_know_the_block_gets_the_picture_in_the_same_box(self, tmp_path):
        prs = Presentation(str(self._saved(tmp_path, "<p>x</p>", box=(10, 20, 3000, 4000), alt="A dial")))
        _, node = _block_node(prs)
        pic = node.find(f"{{{MC_NS}}}Fallback/{{{P_NS}}}pic")
        off = pic.find(f"{{{P_NS}}}spPr/{{{package.A_NS}}}xfrm/{{{package.A_NS}}}off")
        ext = pic.find(f"{{{P_NS}}}spPr/{{{package.A_NS}}}xfrm/{{{package.A_NS}}}ext")
        assert (off.get("x"), off.get("y"), ext.get("cx"), ext.get("cy")) == ("10", "20", "3000", "4000")
        [(_, block)] = _blocks(prs)
        assert block.picture == _png() and block.picture_type == "image/png"

    def test_both_branches_are_one_shape_to_anything_that_points_at_it(self, tmp_path):
        """An animation target or a link names a shape id; the block and its picture share it,
        and no other shape of the slide has it."""
        prs = Presentation(str(self._saved(tmp_path, "<p>x</p>", alt="A dial")))
        slide, node = _block_node(prs)
        tree = slide.shapes._spTree
        props = list(node.iter(f"{{{P_NS}}}cNvPr"))
        assert len(props) == 2
        assert props[0].get("id") == props[1].get("id")
        assert [p.get("name") for p in props] == [BLOCK_NAME, BLOCK_NAME]
        assert [p.get("descr") for p in props] == ["A dial", "A dial"]
        others = [p.get("id") for p in tree.iter(f"{{{P_NS}}}cNvPr") if p not in props]
        assert props[0].get("id") not in others

    def test_the_block_is_numbered_one_past_every_id_of_its_slide(self, tmp_path):
        """One way of numbering, the slide's own. Ids that raw XML brings later are the
        build's to keep free (``free_shape_ids``, which moves both shapes of a block
        together): ``tests/test_interactive_block_shape_ids.py``."""
        prs = Presentation(str(TEMPLATE))
        slide = prs.slides.add_slide(prs.slide_layouts[0])
        taken = {int(i) for i in slide.shapes._spTree.xpath("//@id") if str(i).isdigit()}
        node = add_block(prs, slide, "<p>x</p>", _png())
        assert [p.get("id") for p in node.iter(f"{{{P_NS}}}cNvPr")] == [str(max(taken) + 1)] * 2

    def test_the_block_can_be_moved_and_resized(self, tmp_path):
        """Copilot locks its blocks in place. PowerPoint does not need that: an unlocked
        block was moved and resized in PowerPoint for Mac and ran at its new box, so whoever
        receives a deck can place its blocks. ``noChangeAspect`` stays on both shapes as
        Copilot writes it; PowerPoint for Mac changed the ratio all the same, which is why
        the stage's size is kept apart from the box (``TestImport``)."""
        prs = Presentation(str(self._saved(tmp_path, "<p>x</p>")))
        _, node = _block_node(prs)
        a = "http://schemas.openxmlformats.org/drawingml/2006/main"
        [frame] = node.iter(f"{{{a}}}graphicFrameLocks")
        [picture] = node.iter(f"{{{a}}}picLocks")
        for locks in (frame, picture):
            assert locks.get("noChangeAspect") == "1"
            assert locks.get("noMove") is None and locks.get("noResize") is None

    def test_the_block_is_not_named_after_another_product(self, tmp_path):
        prs = Presentation(str(self._saved(tmp_path, "<p>x</p>")))
        _, node = _block_node(prs)
        props = list(node.iter(f"{{{P_NS}}}cNvPr"))
        assert {p.get("name") for p in props} == {p.get("title") for p in props} == {"HTML Block"}

    def test_the_part_is_declared_the_way_powerpoint_reads_it(self, tmp_path):
        path = self._saved(tmp_path, "<p>日本語</p>")
        with zipfile.ZipFile(path) as z:
            names = z.namelist()
            part = z.read("ppt/webextensions/webextension1.xml").decode("utf-8")
            types = z.read("[Content_Types].xml").decode("utf-8")
            rels = z.read("ppt/webextensions/_rels/webextension1.xml.rels").decode("utf-8")
        assert "ppt/webextensions/webextension1.xml" in names
        assert 'PartName="/ppt/webextensions/webextension1.xml"' in types
        assert "application/vnd.ms-office.webextension+xml" in types
        assert 'storeType="sdxcatalog"' in part and 'name="contentBlockHtml"' in part
        # ASCII only, as PowerPoint's own writer leaves it: non-ASCII is \uXXXX inside the JSON string.
        assert part.isascii() and "\\u65e5\\u672c\\u8a9e" in part
        assert "relationships/image" in rels  # the snapshot

    def test_two_blocks_get_two_parts(self, tmp_path):
        prs = Presentation(str(TEMPLATE))
        slide = prs.slides.add_slide(prs.slide_layouts[0])
        add_block(prs, slide, "<p>one</p>", _png("#111111"))
        add_block(prs, slide, "<p>two</p>", _png("#222222"))
        path = tmp_path / "two.pptx"
        prs.save(str(path))
        assert [b.html for _, b in _blocks(Presentation(str(path)))] == ["<p>one</p>", "<p>two</p>"]

    def test_other_alternate_content_is_not_a_block(self, tmp_path):
        prs = Presentation(str(self._saved(tmp_path, "<p>x</p>")))
        slide, node = _block_node(prs)
        node.remove(node.find(f"{{{MC_NS}}}Choice"))  # what is left is how a 3D model's fallback looks
        assert read_block(node, slide.part) is None
        assert read_block(slide.shapes._spTree[0], slide.part) is None


# ── a source file becomes the document ───────────────────────────────────

def _built(text: str, deck_dir: Path, **kwargs) -> document.BuiltDocument:
    options = dict(deck_dir=deck_dir, where="page02(x) includes/x.html", width=1920, height=1080,
                   theme={"text": "#FFFFFF", "background": "#000000", "accent1": "#4F81BD"},
                   fonts={"halfwidth": "Arial", "fullwidth": "Meiryo"})
    options.update(kwargs)
    return build_document(text, **options)


class TestDocument:
    @pytest.mark.parametrize("text", [DOCUMENT, "<html><body>x</body></html>", "\n <!-- note -->\n<!doctype html><p>x"])
    def test_a_complete_document_is_used_as_written(self, tmp_path, text):
        assert is_document(text)
        built = _built(text, tmp_path)
        assert built.html == text and not built.wrapped

    def test_a_complete_document_has_no_policy_of_the_builds_and_the_build_says_so(self, tmp_path):
        """A fragment gets a policy that allows nothing from anywhere, which the build
        checks it against. A complete document is used byte for byte, so it gets none. That
        is said, so a document written to get around the check is seen."""
        phones_home = "<!doctype html><body><script>fetch('https://example.com/')</script></body>"
        [line] = _built(phones_home, tmp_path).warnings
        assert line.startswith("page02(x) includes/x.html: a complete document is used as written, "
                               "with no policy of sdpm's")
        assert "write a fragment" in line and "Content-Security-Policy" in line
        assert _built(FRAGMENT, tmp_path).warnings == []

    def test_a_document_that_carries_its_own_policy_is_not_warned_about(self, tmp_path):
        own = ('<!doctype html><html><head><meta http-equiv="content-security-policy" '
               "content=\"default-src 'none'\"></head><body>x</body></html>")
        assert document.has_policy(own) and _built(own, tmp_path).warnings == []
        # no <head> written: the parser puts a meta that comes before any content in one
        assert document.has_policy("<!doctype html><meta http-equiv=\"Content-Security-Policy\" "
                                   "content=\"default-src 'none'\"><p>x")
        for text in (DOCUMENT, "<!doctype html><!-- Content-Security-Policy --><p>x",
                     '<!doctype html><meta http-equiv="Content-Security-Policy" content=" ">',
                     '<!doctype html><meta name="Content-Security-Policy" content="default-src *">'):
            assert not document.has_policy(text), text

    def test_a_policy_outside_the_head_is_no_policy(self, tmp_path):
        """A browser ignores a Content-Security-Policy meta that is not in ``<head>``, so a
        document that carries one in its body and fetches is as unchecked as one with none."""
        in_body = ('<!doctype html><html><head></head><body><meta http-equiv="Content-Security-Policy" '
                   "content=\"default-src 'none'\"><script>fetch('https://example.com/')</script></body></html>")
        assert not document.has_policy(in_body)
        [line] = _built(in_body, tmp_path).warnings
        assert "a complete document is used as written, with no policy of sdpm's" in line

    def test_a_document_out_of_an_imported_deck_is_not_warned_about(self, tmp_path):
        """It was in the deck before sdpm saw it and it has to stay as it was; none of the 14
        documents in the two decks PowerPoint's own feature made carries a policy."""
        built = _built(DOCUMENT, tmp_path, imported=True)
        assert built.html == DOCUMENT and built.warnings == []

    @pytest.mark.parametrize("text", [
        "", "<div>x</div>", "<htmlish>x</htmlish>", "<html-x>x</html-x>",
        "<!-- <html> -->\n<div>x</div>", "<!-- never closed <html>",
    ])
    def test_what_only_looks_like_a_document_is_a_fragment(self, text):
        assert not is_document(text)

    def test_any_number_of_comments_is_read_in_one_pass(self):
        """The file is whatever an author or an imported deck holds; telling a document from
        a fragment must not be something a crafted file can stall (it was a pattern once)."""
        import time

        started = time.monotonic()
        assert not is_document("<!--" + "--><!--" * 200_000 + "x")
        assert is_document("<!---->" * 200_000 + "<HTML lang='ja'>")
        assert time.monotonic() - started < 5

    def test_a_fragment_is_wrapped_into_one_document(self, tmp_path):
        assert not is_document(FRAGMENT)
        built = _built(FRAGMENT, tmp_path)
        html = built.html
        assert built.wrapped and built.warnings == []
        assert html.startswith("<!DOCTYPE html>") and is_document(html)
        # the stage keeps the element's size in px and is found by the wrapper
        assert 'data-sdpm-stage' in html and "width:1920px!important;height:1080px!important" in html
        # the slide's colours and the deck's fonts reach the block by name
        assert "--sdpm-theme-accent1:#4F81BD" in html and "--sdpm-theme-text:#FFFFFF" in html
        assert '--sdpm-font:"Arial", "Meiryo", sans-serif' in html
        # the author's style is in the head, the script runs with the stage and the block
        assert "<style>.stage { padding: 40px; }" in html
        assert "__sdpmBlock(function(stage,block){" in html
        body = html[html.index("<body>"):]
        assert "<style" not in body and body.count("<script>") == 1
        # nothing from anywhere
        assert "Content-Security-Policy" in html and "default-src 'none'" in html

    def test_the_stage_takes_the_elements_size(self, tmp_path):
        html = _built(FRAGMENT, tmp_path, width=880, height=660).html
        assert "width:880px!important;height:660px!important" in html
        assert "var W=880,H=660," in html

    def test_style_and_script_beside_the_stage_are_taken_too(self, tmp_path):
        text = "<style>.a{color:red}</style>\n<div class='a'>x</div>\n<script>stage.dataset.ran = 1;</script>\n"
        html = _built(text, tmp_path).html
        assert "<style>.a{color:red}</style>" in html and "stage.dataset.ran = 1;" in html

    def test_the_styles_own_tokens_work_in_the_block(self, tmp_path):
        html = _built(FRAGMENT, tmp_path, style_root=":root{--color-accent:#FF9900;--fs-body:24}").html
        assert ":root{--color-accent:#FF9900;--fs-body:24}:root{--sdpm-font:" in html

    @pytest.mark.parametrize("text, said", [
        ("<div>a</div><div>b</div>", "exactly one root element"),
        ("<style>.a{}</style>", "exactly one root element"),
        ("stray <div>a</div>", "text outside the root element"),
        ("<div>a</div> stray", "text outside the root element"),
    ])
    def test_a_fragment_that_is_not_one_stage_is_refused_with_the_fix(self, tmp_path, text, said):
        with pytest.raises(BlockSourceError, match=said):
            _built(text, tmp_path)

    def test_deck_files_go_into_the_document(self, tmp_path):
        (tmp_path / "images").mkdir()
        (tmp_path / "images" / "dot.png").write_bytes(_png(size=(4, 4)))
        (tmp_path / "includes").mkdir()
        (tmp_path / "includes" / "lib.js").write_text("window.LIB = 7;", encoding="utf-8")
        (tmp_path / "includes" / "more.css").write_text(".more{background:url(images/dot.png)}", encoding="utf-8")
        text = ('<div><img src="images/dot.png"><i style="background:url(images/dot.png)"></i>'
                '<link rel="stylesheet" href="includes/more.css"><script src="includes/lib.js"></script>'
                "<script>stage.title = LIB;</script></div>")
        built = _built(text, tmp_path)
        html = built.html
        uri = "data:image/png;base64," + base64.b64encode(_png(size=(4, 4))).decode()
        assert built.warnings == []
        assert html.count(uri) == 3  # the <img>, the inline style, the linked stylesheet
        assert "images/dot.png" not in html and "includes/lib.js" not in html and "<link" not in html
        # a library file runs as written, before the block's own script
        assert html.index("<script>window.LIB = 7;</script>") < html.index("__sdpmBlock(function(stage,block){")

    def test_what_is_not_in_the_deck_is_left_out_and_said(self, tmp_path):
        text = ('<div><script src="https://cdn.example/x.js"></script>'
                '<link rel="stylesheet" href="https://cdn.example/x.css"><img src="images/nope.png"></div>')
        built = _built(text, tmp_path)
        assert "cdn.example" not in built.html
        said = "\n".join(built.warnings)
        assert "<script src='https://cdn.example/x.js'> is not a file of the deck" in said
        assert "<link href='https://cdn.example/x.css'> is not a stylesheet of the deck" in said
        assert "file not found: images/nope.png" in said
        assert all(w.startswith("page02(x) includes/x.html: ") for w in built.warnings)

    def test_a_path_out_of_the_deck_is_not_read(self, tmp_path):
        deck_dir = tmp_path / "deck"
        deck_dir.mkdir()
        (tmp_path / "secret.js").write_text("SECRET", encoding="utf-8")
        built = _built('<div><script src="../secret.js"></script></div>', deck_dir)
        assert "SECRET" not in built.html
        assert any("outside the deck directory" in w for w in built.warnings)

    def test_a_frame_in_the_file_is_said_without_running_it(self, tmp_path):
        built = _built('<div><iframe srcdoc="<p>x</p>"></iframe></div>', tmp_path)
        assert built.warnings == [document.frame_warning("page02(x) includes/x.html")]
        assert "PowerPoint for the web replaced a block that added one" in built.warnings[0]

    def test_a_data_block_stays_where_it_is(self, tmp_path):
        text = '<div><script type="application/json" id="d">{"a": 1}</script><script>var d = 1;</script></div>'
        html = _built(text, tmp_path).html
        assert '<script type="application/json" id="d">{"a": 1}</script>' in html[html.index("<body>"):]

    def test_a_bundled_library_comes_with_data_libs(self, tmp_path):
        plain = _built("<div>x</div>", tmp_path)
        with_d3 = _built('<div data-libs="d3 nope">x</div>', tmp_path)
        assert len(with_d3.html) - len(plain.html) > 200_000
        assert "Copyright" in with_d3.html  # the library's licence travels with it
        assert with_d3.warnings == ["page02(x) includes/x.html: data-libs names 'nope', which is not bundled "
                                    "(bundled: d3, echarts, world)"]

    def test_the_world_land_map_comes_with_its_decoder_and_licences(self, tmp_path):
        """``world`` is topojson-client and world-atlas's land at 1:110m, decoded into
        ``world.land`` at load; it carries no country borders."""
        html = _built('<div data-libs="world">x</div>', tmp_path).html
        assert "topojson-client v3.1.0" in html
        assert "window.world={land:topojson.feature(t,t.objects.land)}" in html
        assert html.count("Michael Bostock") >= 2  # both ISC notices travel with it
        assert '"countries"' not in html

    def test_a_font_of_the_deck_is_handed_over_as_bytes(self, tmp_path):
        """PowerPoint's web view loads no font from a data: URL, so the rule is taken out
        of the CSS and its file goes to FontFace."""
        (tmp_path / "fonts").mkdir()
        (tmp_path / "fonts" / "a.woff2").write_bytes(b"not really a font")
        css = ('@font-face { font-family: "Plate"; src: url("fonts/a.woff2") format("woff2"); '
               "font-weight: 700; font-style: italic; }\n.t { font-family: Plate; }")
        built = _built(f"<div class='t'>x<style>{css}</style></div>", tmp_path)
        html = built.html
        assert built.warnings == []
        assert "@font-face" not in html and "data:font" not in html
        rows = json.loads(re.search(r"FONTS=(\[.*?\]);", html).group(1))
        assert rows == [["Plate", {"weight": "700", "style": "italic"},
                         base64.b64encode(b"not really a font").decode()]]
        assert ".t { font-family: Plate; }" in html

    def test_a_font_that_is_not_in_the_deck_is_said(self, tmp_path):
        css = "@font-face{font-family:Gone;src:url(https://fonts.example/gone.woff2)}"
        built = _built(f"<div>x<style>{css}</style></div>", tmp_path)
        assert "@font-face" not in built.html and "fonts.example" not in built.html
        assert any("@font-face 'Gone' names no file of the deck" in w for w in built.warnings)

    def test_closing_tags_inside_code_cannot_end_the_script(self, tmp_path):
        text = "<div><script>var s = '</script' + '>';</script><style>.a::after{content:'</style>'}</style></div>"
        html = _built(text, tmp_path).html
        assert html.count("</script>") == html.count("<script>")
        assert html.count("</style>") == html.count("<style>")


# ── the element in a build ───────────────────────────────────────────────

class TestBuild:
    def test_the_block_is_on_its_slide_over_the_whole_of_it(self, deck):
        prs, warnings = deck(_slide(), _slide(BLOCK))
        [(number, block)] = _blocks(prs)
        assert number == 2
        assert block.box == (0, 0, prs.slide_width, prs.slide_height)
        assert block.picture == (deck.root / "images" / "latency.png").read_bytes()
        assert is_document(block.html) and "__sdpmBlock(function(stage,block){" in block.html
        # the stage is the slide in px
        assert "width:1920px!important;height:1080px!important" in block.html
        assert not [w for w in warnings if "latency" in w]

    def test_a_box_places_it_beside_native_shapes(self, deck):
        text = {"type": "textbox", "x": 60, "y": 200, "width": 800, "height": 300, "text": "Editable"}
        prs, _ = deck(_slide(text, {**BLOCK, "x": 960, "y": 200, "width": 880, "height": 660, "alt": "A dial"}))
        [(_, block)] = _blocks(prs)
        emu = prs.slide_width / 1920
        assert block.box == tuple(round(v * emu) for v in (960, 200, 880, 660))
        assert block.alt == "A dial"
        assert "width:880px!important;height:660px!important" in block.html
        assert any(shape.has_text_frame and shape.text_frame.text == "Editable" for shape in prs.slides[0].shapes)

    def test_the_stage_is_the_boxs_size_unless_it_is_given_its_own(self, deck):
        """The box is where PowerPoint shows the block; the stage is what the HTML is laid
        out at. One size by default, and two once a block has been given another box."""
        box = {"x": 264, "y": 280, "width": 648, "height": 670}
        prs, warnings = deck(_slide({**BLOCK, **box}), _slide({**BLOCK, **box, "stageWidth": 1080, "stageHeight": 670}))
        [(_, as_box), (_, own)] = _blocks(prs)
        assert as_box.box == own.box
        assert document.stage_size(as_box.html) == (648, 670)
        assert document.stage_size(own.html) == (1080, 670)
        assert "width:1080px!important;height:670px!important" in own.html
        assert not [w for w in warnings if "latency" in w]

    def test_the_slides_colours_reach_the_block(self, deck):
        prs, _ = deck({**_slide(BLOCK), "background": "#102030", "defaultTextColor": "#FFEEDD"})
        html = _blocks(prs)[0][1].html
        assert "--sdpm-theme-background:#102030" in html and "--sdpm-theme-text:#FFEEDD" in html

    def test_the_decks_style_tokens_reach_the_block(self, deck):
        (deck.root / "specs" / "art-direction.html").write_text(
            "<style>:root{--color-accent:#FF9900}</style>", encoding="utf-8")
        prs, _ = deck(_slide(BLOCK))
        assert ":root{--color-accent:#FF9900}" in _blocks(prs)[0][1].html

    def test_a_complete_document_goes_in_untouched(self, deck):
        (deck.root / "includes" / "whole.html").write_text(DOCUMENT, encoding="utf-8", newline="")
        prs, warnings = deck(_slide({**BLOCK, "src": "includes/whole.html"}))
        assert _blocks(prs)[0][1].html == DOCUMENT
        [line] = [w for w in warnings if "whole" in w]
        assert line.startswith("page01(s01) includes/whole.html: a complete document is used as written, "
                               "with no policy of sdpm's")

    def test_a_fragment_is_not_warned_about_a_policy(self, deck):
        _, warnings = deck(_slide(BLOCK))
        assert not [w for w in warnings if "policy" in w]

    @pytest.mark.parametrize("how", ["absolute", "link"])
    def test_the_blocks_file_has_to_be_inside_the_deck(self, deck, how):
        """A local build lets an image or a video name a file anywhere on the machine. A
        block's file is HTML that runs when the deck is opened, so it is held to the deck:
        an absolute path, and a link in ``includes/`` that leads out of it."""
        outside = deck.out / "outside.html"
        outside.write_text("<div>SECRET</div>", encoding="utf-8")
        if how == "absolute":
            src = str(outside)
        else:
            try:
                (deck.root / "includes" / "link.html").symlink_to(outside)
            except (OSError, NotImplementedError):
                pytest.skip("this machine does not let the test make a link")
            src = "includes/link.html"
        prs, warnings = deck(_slide({"type": "htmlBlock", "src": src, "poster": "images/latency.png"}))
        assert _blocks(prs) == []
        [line] = [w for w in warnings if "must be a file inside the deck" in w]
        assert line.startswith("page01(s01) ") and line.endswith("the block is MISSING from the slide")
        with zipfile.ZipFile(deck.out / "out.pptx") as z:
            assert not any(b"SECRET" in z.read(name) for name in z.namelist())

    def test_send_to_back_puts_the_block_under_what_follows(self, deck):
        shape = {"type": "shape", "shape": "rectangle", "x": 100, "y": 300, "width": 200, "height": 100}
        prs, _ = deck({"layout": "Title Only", "placeholders": {"0": ""}, "elements": [shape, {**BLOCK, "sendToBack": True}]})
        tree = list(prs.slides[0].shapes._spTree)
        kinds = [n.tag.split("}")[-1] for n in tree if n.tag.split("}")[-1] in ("AlternateContent", "sp")]
        assert kinds == ["AlternateContent", "sp"]

    @pytest.mark.parametrize("element, said", [
        ({"type": "htmlBlock"}, "htmlBlock element has no `src`"),
        ({"type": "htmlBlock", "src": "includes/nope.html"}, "HTML block not found: includes/nope.html"),
        ({"type": "htmlBlock", "src": "../outside.html"}, "must not contain '..'"),
        ({**BLOCK, "width": "wide"}, "x, y, width and height must be numbers of px"),
        ({**BLOCK, "x": 1920}, "the block's box is empty (0 x 1080 px)"),
        ({**BLOCK, "stageWidth": -5}, "stageWidth and stageHeight must be numbers of px above 0"),
        ({**BLOCK, "stageHeight": "tall"}, "stageWidth and stageHeight must be numbers of px above 0"),
    ])
    def test_a_block_that_cannot_be_built_is_said_and_left_out(self, deck, element, said):
        (deck.out / "outside.html").write_text("<div>x</div>", encoding="utf-8")
        prs, warnings = deck(_slide(element))
        assert _blocks(prs) == []
        [line] = [w for w in warnings if said in w]
        assert line.startswith("page01(s01) ") and line.endswith("the block is MISSING from the slide")

    def test_a_fragment_that_is_not_one_stage_is_said_and_left_out(self, deck):
        (deck.root / "includes" / "two.html").write_text("<div>a</div><div>b</div>", encoding="utf-8")
        prs, warnings = deck(_slide({"type": "htmlBlock", "src": "includes/two.html"}))
        assert _blocks(prs) == []
        assert any("page01(s01) includes/two.html: expected exactly one root element" in w
                   and w.endswith("MISSING from the slide") for w in warnings)

    def test_what_the_document_left_out_is_said_with_the_builds_warnings(self, deck):
        (deck.root / "includes" / "cdn.html").write_text(
            '<div><script src="https://cdn.example/x.js"></script></div>', encoding="utf-8")
        prs, warnings = deck(_slide({**BLOCK, "src": "includes/cdn.html"}))
        assert len(_blocks(prs)) == 1
        assert any(w.startswith("page01(s01) includes/cdn.html: <script src=") for w in warnings)

    def test_inside_a_group_is_said_and_left_out(self, deck):
        group = {"type": "group", "elements": [
            {"type": "shape", "shape": "rectangle", "x": 0, "y": 0, "width": 10, "height": 10}, BLOCK]}
        prs, warnings = deck(_slide(), _slide(group))
        assert _blocks(prs) == []
        [line] = [w for w in warnings if "cannot be inside a group" in w]
        assert line.startswith("page02(s02) includes/latency.html: ") and line.endswith("MISSING from the slide")

    def test_an_edit_to_a_blocks_file_redraws_the_slide_that_names_it(self):
        """What a server redraws after an edit is decided from the changed paths; a block's
        file counts like a code block's."""
        from sdpm.engine.schema import affected_slugs, is_pptx_build_input

        slides = {"cover": _slide(), "dial": _slide(BLOCK), "other": _slide({**BLOCK, "src": "includes/b.html"})}
        assert is_pptx_build_input("includes/latency.html")
        assert affected_slugs(["includes/latency.html"], slides) == ["dial"]

    def test_without_a_browser_or_a_poster_the_block_still_goes_in_and_the_build_says_what_is_missing(self, deck):
        prs, warnings = deck({**_slide({"type": "htmlBlock", "src": "includes/latency.html"}),
                              "background": "#102030"})
        [(_, block)] = _blocks(prs)
        picture = Image.open(io.BytesIO(block.picture))
        assert picture.size == (960, 540) and picture.getpixel((5, 5)) == (0x10, 0x20, 0x30)
        [line] = [w for w in warnings if "no picture of the block was taken" in w]
        assert line.startswith("page01(s01) includes/latency.html: ")
        assert "no Chrome or Edge is available here" in line and "`poster`" in line

    @pytest.mark.parametrize("poster_ref, said", [
        ("images/nope.png", "Image not found: images/nope.png"),
        ("images/vector.svg", "poster must be a PNG or JPEG: images/vector.svg"),
    ])
    def test_a_poster_that_cannot_be_used_is_said_and_the_picture_is_taken_instead(self, deck, poster_ref, said):
        (deck.root / "images" / "vector.svg").write_text("<svg xmlns='http://www.w3.org/2000/svg'/>", encoding="utf-8")
        prs, warnings = deck(_slide({**BLOCK, "poster": poster_ref}))
        assert len(_blocks(prs)) == 1
        assert any(said in w and "taken from the block instead" in w for w in warnings)


# ── what a block covers, and what the other checks make of it ────────────

class TestWhatABlockCovers:
    """python-pptx lists the shapes it knows, and a block is not one of them. So the block is
    on the slide and missing from every check that asks python-pptx what the slide holds;
    and nothing said that a title under a block that fills the slide is never seen."""

    TEXT = {"type": "textbox", "x": 60, "y": 220, "width": 820, "height": 300, "text": "Native text beside it"}
    HALF = {**BLOCK, "x": 960, "y": 220, "width": 880, "height": 660}

    def _said(self, warnings: list[str]) -> list[str]:
        return [w for w in warnings if "share the block's place" in w]

    def _title_place(self, warnings: list[str]) -> list[str]:
        return [w for w in warnings if "lies over the place of the slide's title" in w]

    @staticmethod
    def _untitled(*elements: dict) -> dict:
        """A slide whose layout has a title and whose own title is left empty."""
        return {"layout": "Title Only", "placeholders": {"0": ""}, "elements": list(elements)}

    def test_a_title_under_a_block_that_fills_the_slide_is_named(self, deck):
        _, warnings = deck(_slide(), _slide(BLOCK, title="A title nobody will see"))
        [line] = self._said(warnings)
        assert line.startswith('page02(s02) includes/latency.html: 1 shape(s) share the block\'s place '
                               '("A title nobody will see")')
        assert "move them off the block's box" in line
        assert self._title_place(warnings) == []  # said once, by the line above

    def test_a_title_written_as_a_textbox_under_the_block_is_named_the_same_way(self, deck):
        heading = {"type": "textbox", "x": 120, "y": 48, "width": 1680, "height": 96, "text": "A title in a textbox"}
        _, warnings = deck(self._untitled(heading, BLOCK))
        [line] = self._said(warnings)
        assert '"A title in a textbox"' in line
        assert self._title_place(warnings) == []

    def test_a_block_where_the_title_belongs_is_said_when_the_slide_has_none(self, deck):
        """A deck of four slides came back with the title and the line under it inside the
        block on two of them, the block filling the slide, and as slide text on the other two."""
        nearly_all = {**BLOCK, "x": 0, "y": 0, "width": 1920, "height": 972}
        _, warnings = deck(self._untitled(BLOCK), self._untitled(nearly_all))
        said = self._title_place(warnings)
        assert [w.split(": ")[0] for w in said] == ["page01(s01) includes/latency.html",
                                                    "page02(s02) includes/latency.html"]
        assert all("give the block a box below them" in w for w in said)

    def test_a_block_below_the_title_is_not_said(self, deck):
        heading = {"type": "textbox", "x": 120, "y": 48, "width": 1680, "height": 96, "text": "A title in a textbox"}
        below = {**BLOCK, "x": 120, "y": 280, "width": 1000, "height": 670}
        a_little_high = {**BLOCK, "x": 100, "y": 150, "width": 800, "height": 450}
        _, warnings = deck(self._untitled(heading, below), _slide(below, title="A title in its place"),
                           self._untitled(a_little_high))
        assert self._title_place(warnings) == []

    def test_a_slide_that_is_all_block_has_a_layout_without_a_title(self, deck):
        _, warnings = deck(_slide(BLOCK))
        assert self._title_place(warnings) == []

    def test_a_block_an_import_brought_is_not_said_to_be_in_the_titles_place(self, deck):
        bundle = deck.root / "attachments" / "imports" / "b1" / "deck" / "includes"
        bundle.mkdir(parents=True)
        (bundle / "whole.html").write_text(DOCUMENT, encoding="utf-8", newline="")
        brought = {**BLOCK, "src": "attachments/imports/b1/deck/includes/whole.html"}
        _, warnings = deck(self._untitled(brought))
        assert self._title_place(warnings) == []

    def test_a_shape_added_after_the_block_counts_too(self, deck):
        _, warnings = deck(_slide(BLOCK, self.TEXT))
        [line] = self._said(warnings)
        assert '"Native text beside it"' in line

    def test_text_beside_the_block_is_not_named(self, deck):
        touching = {**self.TEXT, "x": 140, "width": 820}  # its right edge is the block's left edge
        _, warnings = deck(_slide(self.TEXT, self.HALF, title="A title above both"), _slide(touching, self.HALF))
        assert self._said(warnings) == []

    def test_a_ground_under_the_block_is_not_named_and_a_picture_is(self, deck):
        ground = {"type": "shape", "shape": "rectangle", "x": 900, "y": 180, "width": 1000, "height": 760}
        picture = {"type": "image", "src": "images/latency.png", "x": 1000, "y": 300, "width": 320, "height": 180}
        _, warnings = deck(_slide(ground, self.HALF), _slide(picture, self.HALF))
        [line] = self._said(warnings)
        assert line.startswith("page02(s02) ")

    def test_many_are_counted_and_the_first_few_named(self, deck):
        boxes = [{**self.TEXT, "x": 1000, "y": 240 + 90 * i, "width": 300, "height": 60, "text": f"Label {i}"}
                 for i in range(6)]
        _, warnings = deck(_slide(self.HALF, *boxes))
        [line] = self._said(warnings)
        assert '6 shape(s)' in line and '"Label 0", "Label 1", "Label 2", "Label 3" and 2 more' in line

    def test_the_layout_check_counts_the_block(self, deck):
        """Text on the left and a block on the right is a balanced slide. Read without the
        block it is one textbox near the top, and the build called it top-heavy."""
        from sdpm.engine.preview import check_layout_imbalance_data

        with_block, alone = _slide(self.TEXT, self.HALF, title="Both"), _slide(self.TEXT, title="Text only")
        deck(with_block, alone)
        alerts = check_layout_imbalance_data(deck.out / "out.pptx", [with_block, alone])
        assert [a["slide"] for a in alerts] == [2]
        assert alerts[0]["bbox"].startswith("x=60..880 y=220..520")

    def test_a_slide_that_holds_only_a_block_is_measured_by_it(self, deck):
        from sdpm.engine.preview import check_layout_imbalance_data

        low = {**BLOCK, "x": 60, "y": 700, "width": 600, "height": 300}
        deck(_slide(low))
        [alert] = check_layout_imbalance_data(deck.out / "out.pptx", [_slide(low)])
        assert alert["direction"] == "bottom-heavy" and alert["bbox"].startswith("x=60..660 y=700..1000")


# ── the picture, when a browser takes it ─────────────────────────────────

class TestPoster:
    @pytest.fixture(autouse=True)
    def _cache(self, tmp_path, monkeypatch):
        monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
        monkeypatch.setattr(poster, "_GIVEN_UP", {})  # each test is a process of its own

    def _shoot(self, monkeypatch, result: dict) -> list[dict]:
        calls: list[dict] = []

        def fake(html, *, size, long_edge=None, deadline=None):
            calls.append({"html": html, "size": size, "long_edge": long_edge})
            return dict(result)

        monkeypatch.setattr(poster, "shoot_document", fake)
        return calls

    def test_the_picture_is_the_documents_first_state_at_the_blocks_size(self, monkeypatch):
        calls = self._shoot(monkeypatch, {"status": "ok", "png": b"PNG", "errors": []})
        taken = poster.take_poster("<p>x</p>", width=880, height=660, where="w")
        assert (taken.png, taken.taken, taken.warnings) == (b"PNG", True, [])
        assert calls == [{"html": "<p>x</p>", "size": (880, 660), "long_edge": 1760}]
        poster.take_poster("<p>y</p>", width=1920, height=1080, where="w")
        assert calls[-1]["long_edge"] == 1920

    def test_a_block_that_did_not_change_is_not_taken_again(self, monkeypatch):
        calls = self._shoot(monkeypatch, {"status": "ok", "png": b"PNG", "errors": []})
        for _ in range(3):
            assert poster.take_poster("<p>x</p>", width=880, height=660, where="w").png == b"PNG"
        assert len(calls) == 1
        poster.take_poster("<p>x</p>", width=881, height=660, where="w")  # another box is another picture
        poster.take_poster("<p>x!</p>", width=880, height=660, where="w")
        assert len(calls) == 3

    def test_js_errors_are_said_every_time_until_they_are_fixed(self, monkeypatch):
        error = {"slug": None, "rule": "js-error", "message": "JS error: ReferenceError: nope is not defined"}
        calls = self._shoot(monkeypatch, {"status": "issues", "png": b"PNG", "errors": [error]})
        for _ in range(2):
            taken = poster.take_poster("<p>x</p>", width=880, height=660, where="page02(a) includes/a.html")
            assert taken.png == b"PNG"
            assert taken.warnings == ["page02(a) includes/a.html: JS error: ReferenceError: nope is not defined"]
        assert len(calls) == 2

    def test_a_block_that_reached_for_the_network_is_said_every_time(self, monkeypatch):
        """The browser that takes the picture fails every request and counts them. A
        fragment's own policy stops a load before it is a request (a JS error instead), so
        a count is a complete document's."""
        calls = self._shoot(monkeypatch, {"status": "ok", "png": b"PNG", "errors": [], "blocked_requests": 3})
        for _ in range(2):
            taken = poster.take_poster("<!doctype html><p>x", width=880, height=660, where="page02(a) includes/a.html")
            assert taken.png == b"PNG"
            [line] = taken.warnings
            assert line.startswith("page02(a) includes/a.html: the block made 3 request(s) to the network")
        assert len(calls) == 2

    def test_a_document_that_never_gets_there_is_not_waited_for_twice(self, monkeypatch):
        """A deck is rebuilt on every edit to any of its slides, twice when a slide is
        measured. A block whose script never returns cost every one of those builds the
        whole wait (measured: 81 s for an edit to its slide, 41 s for an edit to another)."""
        reason = "the document did not reach its first state within 15 s; a script that never returns can cause this"
        calls = self._shoot(monkeypatch, {"status": "timeout", "png": None, "errors": [], "note": reason,
                                          "stuck": True})
        first = poster.take_poster("<p>x</p>", width=880, height=660, where="page02(a) includes/a.html")
        again = poster.take_poster("<p>x</p>", width=880, height=660, where="page03(b) includes/a.html")
        assert len(calls) == 1
        assert not first.taken and not again.taken
        assert f"({reason})" in first.warnings[0]
        # said again, for the slide that is asking, and why nothing was tried
        [line] = again.warnings
        assert line.startswith("page03(b) includes/a.html: no picture of the block was taken")
        assert reason in line and "not tried again until the file changes or sdpm is started again" in line
        poster.take_poster("<p>fixed</p>", width=880, height=660, where="page02(a) includes/a.html")
        assert len(calls) == 2

    def test_time_that_ran_out_once_is_not_remembered_by_the_next_process(self, monkeypatch, tmp_path):
        """From outside, a script that never returns and a machine that was slow for a moment
        are the same timeout. Kept on disk, the second left the block without a picture in
        every later build until its file changed, with a browser that was fast again."""
        slow = {"status": "timeout", "png": None, "errors": [], "note": "ran out of time", "stuck": True}
        calls = self._shoot(monkeypatch, slow)
        assert not poster.take_poster("<p>x</p>", width=880, height=660, where="w").taken
        assert not [p for p in (tmp_path / "cache").rglob("*") if p.is_file()]  # nothing kept on disk

        monkeypatch.setattr(poster, "_GIVEN_UP", {})  # what a new process starts with
        calls = self._shoot(monkeypatch, {"status": "ok", "png": b"PNG", "errors": []})
        taken = poster.take_poster("<p>x</p>", width=880, height=660, where="w")
        assert len(calls) == 1 and taken.taken and taken.png == b"PNG" and taken.warnings == []

    def test_what_an_earlier_version_kept_is_not_used(self, monkeypatch, tmp_path):
        """Version 1 of the cache kept the white picture of a block that reloads itself, and
        a ``.stuck`` note for a document it gave up on. Neither is read any more."""
        import hashlib

        html, here = "<p>x</p>", poster.cache_dir()
        assert here == tmp_path / "cache" / "sdpm" / "interactive" / "v2"
        v1_key = hashlib.sha256(b"1|880x660|" + html.encode("utf-8")).hexdigest()
        (here.parent / "v1").mkdir(parents=True)
        (here.parent / "v1" / f"{v1_key}.png").write_bytes(b"WHITE")
        (here.parent / "v1" / f"{v1_key}.stuck").write_text("gave up", encoding="utf-8")
        here.mkdir()
        (here / f"{poster._key(html, 880, 660)}.stuck").write_text("gave up", encoding="utf-8")
        calls = self._shoot(monkeypatch, {"status": "ok", "png": b"NEW", "errors": []})
        taken = poster.take_poster(html, width=880, height=660, where="w")
        assert len(calls) == 1 and taken.png == b"NEW" and taken.warnings == []

    def test_what_the_block_did_while_its_picture_was_taken_is_said(self, monkeypatch):
        error = {"slug": None, "rule": "js-error",
                 "message": "JS error: ReferenceError: nope is not defined\n    at about:blank:51:1\n    at start"}
        self._shoot(monkeypatch, {"status": "issues", "png": b"PNG", "errors": [error],
                                  "dialogs": ["alert", "confirm", "alert"], "frames": 2})
        taken = poster.take_poster("<p>x</p>", width=880, height=660, where="page02(a) includes/a.html")
        said = taken.warnings
        # the error's first line: the rest is a stack through the document the build made
        assert said[0] == "page02(a) includes/a.html: JS error: ReferenceError: nope is not defined"
        assert any("opened 3 dialog(s) (alert, confirm)" in w for w in said)
        assert document.frame_warning("page02(a) includes/a.html") in said
        assert taken.png == b"PNG" and len(said) == 3

    def test_no_picture_is_said_with_the_reason_and_nothing_is_kept(self, monkeypatch):
        calls = self._shoot(monkeypatch, {"status": "timeout", "png": None, "errors": [],
                                          "note": "the document's first state was not ready within 40 s"})
        for _ in range(2):
            taken = poster.take_poster("<p>x</p>", width=880, height=660, where="w", background="#102030")
            assert not taken.taken
            assert Image.open(io.BytesIO(taken.png)).getpixel((0, 0)) == (0x10, 0x20, 0x30)
            assert "(the document's first state was not ready within 40 s)" in taken.warnings[0]
        assert len(calls) == 2

    def test_the_build_uses_the_picture_the_browser_took(self, deck, monkeypatch):
        error = {"slug": None, "rule": "js-error", "message": "JS error: boom"}
        self._shoot(monkeypatch, {"status": "issues", "png": _png("#abcdef"), "errors": [error]})
        prs, warnings = deck(_slide({"type": "htmlBlock", "src": "includes/latency.html"}))
        assert _blocks(prs)[0][1].picture == _png("#abcdef")
        assert "page01(s01) includes/latency.html: JS error: boom" in warnings

    def test_the_picture_is_taken_at_the_boxs_size_with_the_stage_scaled_into_it(self, deck, monkeypatch):
        """PowerPoint shows a block in its box and scales the stage into it, between bands
        when the two differ in ratio. The picture stands in for that view, so it is the
        box's size and the document inside it keeps the stage's."""
        calls = self._shoot(monkeypatch, {"status": "ok", "png": _png(), "errors": []})
        deck(_slide({"type": "htmlBlock", "src": "includes/latency.html", "x": 264, "y": 280,
                     "width": 648, "height": 670, "stageWidth": 1080, "stageHeight": 670}))
        [call] = calls
        assert call["size"] == (648, 670)
        assert document.stage_size(call["html"]) == (1080, 670)


# ── lint ─────────────────────────────────────────────────────────────────

class TestLint:
    def _rules(self, element: dict) -> list[str]:
        return [d["rule"] for d in lint([{"layout": "Title Only", "elements": [element]}])]

    def test_a_block_needs_only_its_document(self):
        assert self._rules({"type": "htmlBlock", "src": "includes/a.html"}) == []
        assert self._rules({**BLOCK, "x": 960, "y": 200, "width": 880, "height": 660}) == []
        # where an import puts one
        assert self._rules({"type": "htmlBlock", "src": "attachments/imports/ab12/deck/includes/s1.HTML"}) == []

    @pytest.mark.parametrize("element, rule", [
        ({"type": "htmlBlock"}, "html-block-missing-src"),
        ({"type": "htmlBlock", "src": " "}, "html-block-missing-src"),
        ({"type": "htmlBlock", "src": "includes/code.json"}, "html-block-src-not-html"),
        ({"type": "htmlBlock", "src": "a.html", "width": "880"}, "html-block-invalid-box"),
        ({"type": "htmlBlock", "src": "a.html", "x": -1}, "html-block-invalid-box"),
        ({"type": "htmlBlock", "src": "a.html", "x": 1200, "width": 880}, "out-of-bounds"),
        ({"type": "htmlBlock", "src": "a.html", "stageWidth": 0}, "html-block-invalid-stage"),
        ({"type": "htmlBlock", "src": "a.html", "stageHeight": "670"}, "html-block-invalid-stage"),
    ])
    def test_what_would_not_build_is_said_before_the_build(self, element, rule):
        assert rule in self._rules(element)

    def test_a_stage_of_its_own_size_is_a_block_like_any_other(self):
        assert self._rules({**BLOCK, "x": 264, "y": 280, "width": 648, "height": 670,
                            "stageWidth": 1080, "stageHeight": 670}) == []


# ── import, then build again ─────────────────────────────────────────────

class TestImport:
    def _import(self, pptx: Path, out: Path) -> list[dict]:
        from sdpm.engine.converter.pipeline import pptx_to_json

        pptx_to_json(pptx, out)
        slides = [json.loads(p.read_text(encoding="utf-8")) for p in sorted((out / "slides").glob("*.json"))]
        return [e for s in slides for e in s.get("elements", []) if e.get("type") == "htmlBlock"]

    def test_a_block_comes_back_as_a_block(self, deck):
        deck(_slide(), _slide({**BLOCK, "x": 960, "y": 200, "width": 880, "height": 660, "alt": "A dial"}))
        built = _blocks(Presentation(str(deck.out / "out.pptx")))[0][1]
        [element] = self._import(deck.out / "out.pptx", deck.out / "imported")
        assert element == {"type": "htmlBlock", "src": "includes/slide2_block1.html",
                           "poster": "images/slide2_block1.png",
                           "x": 960, "y": 200, "width": 880, "height": 660, "alt": "A dial"}
        imported = deck.out / "imported"
        assert (imported / "includes" / "slide2_block1.html").read_bytes() == built.html.encode("utf-8")
        assert (imported / "images" / "slide2_block1.png").read_bytes() == built.picture

    @staticmethod
    def _resized(pptx: Path, out: Path, box_px: tuple[int, int, int, int]) -> Path:
        """A copy of *pptx* in which the block of slide 1 has another box, on both of its
        shapes, as PowerPoint saves a block that was moved and resized."""
        emu = 12192000 / 1920
        x, y, cx, cy = (round(v * emu) for v in box_px)
        with zipfile.ZipFile(pptx) as z:
            parts = {name: z.read(name) for name in z.namelist()}
        xml = parts["ppt/slides/slide1.xml"].decode("utf-8")
        block = re.search(r"<mc:AlternateContent.*?</mc:AlternateContent>", xml, flags=re.S).group(0)
        moved, count = re.subn(r'<a:off x="\d+" y="\d+"/><a:ext cx="\d+" cy="\d+"/>',
                               f'<a:off x="{x}" y="{y}"/><a:ext cx="{cx}" cy="{cy}"/>', block)
        assert count == 2  # the web view's frame and the picture
        parts["ppt/slides/slide1.xml"] = xml.replace(block, moved).encode("utf-8")
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
            for name, data in parts.items():
                z.writestr(name, data)
        return out

    def test_a_block_resized_in_powerpoint_comes_back_with_its_box_and_its_stage(self, deck):
        """PowerPoint lets a block be resized, its ratio too, and scales the stage into the
        new box: the HTML is not laid out again. Read back as one size, a rebuild made the
        stage the new box's px and a fragment laid out for the old ones no longer fitted."""
        block = {**BLOCK, "x": 120, "y": 280, "width": 1080, "height": 670}
        deck(_slide(block))
        [same] = self._import(deck.out / "out.pptx", deck.out / "same")
        assert "stageWidth" not in same and "stageHeight" not in same

        edited = self._resized(deck.out / "out.pptx", deck.out / "edited.pptx", (264, 280, 648, 670))
        [element] = self._import(edited, deck.out / "resized")
        assert (element["x"], element["y"], element["width"], element["height"]) == (264, 280, 648, 670)
        assert (element["stageWidth"], element["stageHeight"]) == (1080, 670)

    def test_the_hand_edit_diff_brings_back_both_and_a_rebuild_keeps_the_stage(self, deck):
        block = {**BLOCK, "x": 120, "y": 280, "width": 1080, "height": 670}
        deck(_slide(block))
        edited = self._resized(deck.out / "out.pptx", deck.out / "edited.pptx", (264, 280, 648, 670))
        report = api.diff_report(deck.root, edited)["report"]
        for line in ("width: 1080 → 648", "x: 120 → 264", "+stageWidth=1080", "+stageHeight=670"):
            assert line in report, report
        assert "height:" not in report

        synced = {**block, "x": 264, "width": 648, "stageWidth": 1080, "stageHeight": 670}
        prs, warnings = deck(_slide(synced), name="synced.pptx")
        [(_, built)] = _blocks(prs)
        emu = prs.slide_width / 1920
        assert built.box == tuple(round(v * emu) for v in (264, 280, 648, 670))
        assert document.stage_size(built.html) == (1080, 670)
        assert not [w for w in warnings if "latency" in w]
        assert not api.diff_report(deck.root, edited)["has_diff"]

    def test_a_block_powerpoint_made_has_no_stage_to_bring_back(self, deck):
        """Only a document sdpm wrapped says what size it was laid out at."""
        (deck.root / "includes" / "whole.html").write_text(DOCUMENT, encoding="utf-8", newline="")
        deck(_slide({**BLOCK, "src": "includes/whole.html", "x": 120, "y": 280, "width": 1080, "height": 670}))
        edited = self._resized(deck.out / "out.pptx", deck.out / "edited.pptx", (264, 280, 648, 670))
        [element] = self._import(edited, deck.out / "resized")
        assert element["width"] == 648 and "stageWidth" not in element

    def test_the_same_block_is_built_again_with_no_browser(self, deck):
        """What an import wrote is a complete document and a poster, so the build changes
        neither: this is what keeps a block through a translation."""
        (deck.root / "includes" / "whole.html").write_text(DOCUMENT, encoding="utf-8", newline="")
        deck(_slide({**BLOCK, "src": "includes/whole.html", "x": 100, "y": 150, "width": 800, "height": 450}))
        imported = deck.out / "imported"
        [element] = self._import(deck.out / "out.pptx", imported)

        root = deck.root
        for folder in ("includes", "images"):
            for path in (imported / folder).iterdir():
                (root / folder / path.name).write_bytes(path.read_bytes())
        prs, warnings = deck(_slide(element), name="again.pptx")
        [(_, block)] = _blocks(prs)
        assert block.html == DOCUMENT
        assert block.picture == (root / "images" / "latency.png").read_bytes()
        emu = prs.slide_width / 1920
        assert block.box == tuple(round(v * emu) for v in (100, 150, 800, 450))
        # Copied into the deck's own includes/ by hand, the document is one the build
        # cannot tell from an authored one, so the one thing said about it is that.
        [line] = [w for w in warnings if "block" in w]
        assert "a complete document is used as written, with no policy of sdpm's" in line

    def test_a_block_whose_box_is_not_numbers_comes_back_as_its_picture(self, deck, tmp_path):
        """One malformed block must not stop the import of the whole deck: before blocks
        were read, such a file imported and kept the picture."""
        deck(_slide(), _slide(BLOCK))
        prs = Presentation(str(deck.out / "out.pptx"))
        _, node = _block_node(prs)
        node.find(f"{{{MC_NS}}}Choice/{{{P_NS}}}graphicFrame/{{{P_NS}}}xfrm/{{{package.A_NS}}}off").set("x", "left")
        prs.save(str(tmp_path / "odd.pptx"))
        from sdpm.engine.converter.pipeline import pptx_to_json

        pptx_to_json(tmp_path / "odd.pptx", tmp_path / "imported")
        slides = [json.loads(p.read_text(encoding="utf-8"))
                  for p in sorted((tmp_path / "imported" / "slides").glob("*.json"))]
        assert [e["type"] for e in slides[1]["elements"]] == ["image"]
        assert not (tmp_path / "imported" / "includes").exists()

    def test_the_import_tool_carries_the_document_and_the_slide_already_points_at_it(self, deck, tmp_path):
        """``import_attachment`` keeps a bundle and deletes the conversion's own folder, so the
        document has to be in the bundle, and the bundle's slide has to say where: the import
        guide's Step 4 copies a slide into the active deck and rewrites image paths only. Its
        function is run here as the guide has it, and must leave the block's paths alone."""
        from sdpm.tools.attachment import pipeline

        (deck.root / "includes" / "whole.html").write_text(DOCUMENT, encoding="utf-8", newline="")
        deck(_slide(), _slide({**BLOCK, "src": "includes/whole.html", "alt": "A dial"}))
        source = deck.out / "out.pptx"
        target = tmp_path / "target"
        target.mkdir()
        result = pipeline.import_attachment_core(source, str(source), target)
        bundle_path = result["bundlePath"]
        assert "deck/includes/slide2_block1.html" in [f["path"] for f in result["files"]]
        assert (target / bundle_path / "deck" / "includes" / "slide2_block1.html").read_text(
            encoding="utf-8") == DOCUMENT

        guide = (GUIDES / "import-pptx.md").read_text(encoding="utf-8")
        function = re.search(r"^def rewrite_image_refs\(node\):\n(?:(?:    .*)?\n)+", guide, re.M).group(0)
        scope = {"bundle_path": bundle_path, "image_mapping": result["imageMapping"]}
        exec(function, scope)  # nosec B102 - the guide's own function, from this repository
        slide = json.loads((target / bundle_path / "deck" / "slides" / "slide-002.json").read_text(encoding="utf-8"))
        [element] = [e for e in slide["elements"] if e.get("type") == "htmlBlock"]
        assert element["src"] == f"{bundle_path}/deck/includes/slide2_block1.html"
        assert element["poster"] == f"{bundle_path}/extracted/images/slide2_block1.png"
        assert (target / element["src"]).is_file() and (target / element["poster"]).is_file()
        before = json.dumps(element)
        scope["rewrite_image_refs"](slide)
        assert json.dumps(element) == before

        # The active deck builds the block from the bundle, with no browser.
        for name in ("slides", "specs"):
            (target / name).mkdir()
        (target / "deck.json").write_text(json.dumps({
            "template": str(TEMPLATE), "fonts": {"halfwidth": "Arial", "fullwidth": "Meiryo"},
            "defaultTextColor": "#FFFFFF"}), encoding="utf-8")
        (target / "slides" / "s01.json").write_text(json.dumps(_slide(element)), encoding="utf-8")
        (target / "specs" / "outline.md").write_text("- [s01] a slide\n", encoding="utf-8")
        built = api.generate(target, output_path=tmp_path / "activated.pptx")
        [(_, block)] = _blocks(Presentation(str(tmp_path / "activated.pptx")))
        assert block.html == DOCUMENT and block.alt == "A dial"
        # Out of the bundle, which run_python cannot write to: nothing is said about its policy.
        assert not [w for w in built["warnings"] if "block" in w]

    def test_other_fallback_content_still_comes_back_as_its_picture(self, deck, tmp_path):
        deck(_slide(BLOCK))
        prs = Presentation(str(deck.out / "out.pptx"))
        _, node = _block_node(prs)
        node.remove(node.find(f"{{{MC_NS}}}Choice"))
        prs.save(str(tmp_path / "model.pptx"))
        from sdpm.engine.converter.pipeline import pptx_to_json

        pptx_to_json(tmp_path / "model.pptx", tmp_path / "imported")
        [slide] = [json.loads(p.read_text(encoding="utf-8")) for p in (tmp_path / "imported" / "slides").glob("*.json")]
        assert [e["type"] for e in slide["elements"]] == ["image"]


# ── the guide says what the build does ───────────────────────────────────

class TestGuide:
    def test_the_guides_example_is_a_fragment_the_build_takes_as_it_stands(self, tmp_path):
        """Run for real in ``tests/test_interactive_block_browser.py``; here, that it is one
        root element the build makes into a document with nothing to say about it."""
        text = (GUIDES / "slide-json-html-block.md").read_text(encoding="utf-8")
        [example] = re.findall(r"```html\n(.*?)```", text, flags=re.S)
        built = _built(example, tmp_path)
        assert built.warnings == [] and not is_document(example)

    def test_what_the_guide_decides_gives_way_to_what_is_asked(self):
        """When to make a block and what goes in it are defaults; a brief or a user that
        asks for something else is followed. The guide has to say so where it decides."""
        for name in ("interactive-figures", "animated-figures"):
            text = (GUIDES / f"{name}.md").read_text(encoding="utf-8")
            assert "What the brief or the user asks for comes first" in text, name

    def test_the_guide_names_what_the_wrapper_gives_a_block(self):
        text = (GUIDES / "slide-json-html-block.md").read_text(encoding="utf-8")
        for name in ("block.still", "block.onShow", "block.ratio", "block.width", "--sdpm-theme-", "--sdpm-font",
                     "data-libs", "includes/", "poster", "stageWidth", "stageHeight"):
            assert name in text, name
        for name in LIBRARIES:  # every bundled library is named where data-libs is
            assert f"`{name}`" in text, name
        runtime = document.RUNTIME
        for name in ("still:", "onShow:", "ratio:", "width:", "height:", "scale:"):
            assert name in runtime, name
