# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Organisation pack checks."""

import dataclasses
import io
import json
import os
import zipfile
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator
from PIL import Image

from sdpm import config
from sdpm.engine import analyzer
from sdpm.knowledge import layers, themes
from sdpm.knowledge.assets import manifest as asset_manifest
from sdpm.knowledge.assets import rules
from sdpm.knowledge.assets.validation import inspect_asset
from sdpm.knowledge.orgpack import BuiltinNames, CheckResult, FolderPackFiles, builtin_names, check, limits, read_pack
from sdpm.knowledge.orgpack.styles import style_problems
from sdpm.knowledge.orgpack.templates import pptx_problems

_REPO = Path(__file__).resolve().parents[1]
_STYLES = sorted((_REPO / "sdpm" / "references" / "examples" / "styles").glob("*.html"))
_TEMPLATES = _REPO / "sdpm" / "templates"


# --- rules: style HTML -----------------------------------------------------------------


def _page(body: str = "", head: str = "") -> str:
    return f"<!doctype html><html><head><title>t</title>{head}</head><body>{body}</body></html>"


def test_the_18_bundled_styles_pass():
    assert len(_STYLES) == 18
    assert {path.name: style_problems(path.read_text(encoding="utf-8")) for path in _STYLES} == {
        path.name: [] for path in _STYLES}


def test_a_plain_style_passes():
    html = _page('<div class="a" style="color: red; background: url(#g)"><svg><use href="#material/x"/></svg>'
                 '<img src="data:image/png;base64,AAAA" srcset="data:image/png;base64,AA,BB 1x, #x 2x"></div>',
                 "<style>.a { background: url('data:image/svg+xml,%3Csvg/%3E') }</style>")
    assert style_problems(html) == []


@pytest.mark.parametrize("tag", ["script", "iframe", "frame", "object", "embed", "link", "base", "form", "portal"])
def test_a_refused_element(tag):
    assert style_problems(_page(head=f"<{tag}></{tag}>") if tag in ("link", "base")
                          else _page(f"<{tag}></{tag}>")) == [f"<{tag}> is not accepted"]


def test_meta_http_equiv_is_refused():
    assert style_problems(_page(head='<meta http-equiv="refresh" content="0;url=https://example.com">')) == [
        "<meta http-equiv> is not accepted"]


def test_meta_without_http_equiv_is_accepted():
    assert style_problems(_page(head='<meta charset="utf-8">')) == []


@pytest.mark.parametrize("attr", ["onclick", "ONLOAD", "onmouseover"])
def test_an_event_handler_attribute_is_refused(attr):
    assert style_problems(_page(f'<div {attr}="x()"></div>')) == [
        f"<div> {attr.lower()}: event handler attributes are not accepted"]


@pytest.mark.parametrize("tag, attr", [
    ("a", "href"), ("img", "src"), ("use", "xlink:href"), ("img", "srcset"), ("button", "formaction"),
    ("video", "poster"), ("div", "action"),
])
def test_a_url_attribute_pointing_outside_is_refused(tag, attr):
    problems = style_problems(_page(f'<{tag} {attr}=" https://example.com/x.png "></{tag}>'))
    assert problems == [f'<{tag}> {attr}="https://example.com/x.png": only #… and data:image/ URLs are accepted']


@pytest.mark.parametrize("url", ["javascript:alert(1)", "data:text/html,<p>", "data:image/gif;base64,AA",
                                 "//example.com/x", ""])
def test_href_values_other_than_fragments_and_images_are_refused(url):
    assert len(style_problems(_page(f'<a href="{url}">x</a>'))) == 1


def test_a_long_url_is_quoted_to_80_characters():
    url = "https://example.com/" + "x" * 200
    assert style_problems(_page(f'<a href="{url}">x</a>')) == [
        f'<a> href="{url[:80]}": only #… and data:image/ URLs are accepted']


def test_one_srcset_candidate_outside_is_refused():
    assert style_problems(_page('<img srcset="data:image/png;base64,AA 1x, https://example.com/b.png 2x">')) == [
        '<img> srcset="https://example.com/b.png": only #… and data:image/ URLs are accepted']


@pytest.mark.parametrize("css, problem", [
    ("@import 'https://example.com/a.css';", "@import is not accepted"),
    ("a { width: expression(alert(1)) }", "expression() is not accepted"),
    ("a { background: javascript:alert(1) }", "javascript: is not accepted"),
    ("a { background: url(https://example.com/a.png) }",
     "url(https://example.com/a.png): only #… and data:image/ URLs are accepted"),
    ("a { background: URL( 'https://example.com/a.png' ) }",
     "url(https://example.com/a.png): only #… and data:image/ URLs are accepted"),
    ("a { background: u\\72l(https://example.com/a.png) }",
     "url(https://example.com/a.png): only #… and data:image/ URLs are accepted"),
    ("a { background: u\\rl(https://example.com/a.png) }",
     "url(https://example.com/a.png): only #… and data:image/ URLs are accepted"),
    ("a { background: ur/* x */l(https://example.com/a.png) }",
     "url(https://example.com/a.png): only #… and data:image/ URLs are accepted"),
    ("@im\\70 ort 'x.css';", "@import is not accepted"),
])
def test_css_in_a_style_element_is_checked(css, problem):
    assert style_problems(_page(head=f"<style>{css}</style>")) == [f"<style>: {problem}"]


def test_a_url_inside_a_comment_is_ignored():
    assert style_problems(_page(head="<style>/* url(https://example.com/a.png) */ a { color: red }</style>")) == []


def test_a_comment_opener_inside_a_string_does_not_hide_a_url():
    css = 'a { content: "/*" } b { background: url(https://example.com/a.png) } c { content: "*/" }'
    assert style_problems(_page(head=f"<style>{css}</style>")) == [
        "<style>: url(https://example.com/a.png): only #… and data:image/ URLs are accepted"]


def test_css_in_a_style_attribute_is_checked():
    assert style_problems(_page('<div style="background: url(https://example.com/a.png)"></div>')) == [
        "<div> style: url(https://example.com/a.png): only #… and data:image/ URLs are accepted"]


def test_css_url_to_a_data_image_is_accepted():
    assert style_problems(_page(head='<style>a { background: url("data:image/webp;base64,AA") }</style>')) == []


_EXTERNAL_IMG = '<img src="https://example.com/x.png" onerror="x()">'
_EXTERNAL_IMG_PROBLEMS = ['<img> src="https://example.com/x.png": only #… and data:image/ URLs are accepted',
                          "<img> onerror: event handler attributes are not accepted"]
_FOREIGN_STYLE = "<style> inside <svg> or <math> is not accepted"
_STYLE_MARKUP = "<style>: < and & are not accepted in a style sheet"
_STYLE_TAG = "<style>: a style start tag is accepted only as <style>, with no attributes"


@pytest.mark.parametrize("wrapper", ["svg|style", "svg|title", "svg|textarea", "svg|xmp", "svg|noembed",
                                     "svg|noframes", "math|mtext|style"])
def test_markup_inside_text_only_elements_in_svg_or_math_is_checked(wrapper):
    tags = wrapper.split("|")
    body = "".join(f"<{t}>" for t in tags) + _EXTERNAL_IMG + "".join(f"</{t}>" for t in reversed(tags))
    style = tags[-1] == "style"
    assert style_problems(_page(body)) == [*([_FOREIGN_STYLE] if style else []), *_EXTERNAL_IMG_PROBLEMS,
                                           *([_STYLE_MARKUP] if style else [])]


def test_a_script_inside_an_svg_style_is_refused():
    assert style_problems(_page("<svg><style><script>x()</script></style></svg>")) == [
        _FOREIGN_STYLE, "<script> is not accepted", _STYLE_MARKUP]


def test_css_in_an_svg_style_is_checked_with_its_references_decoded():
    assert style_problems(_page("<svg><style>@&#105;mport 'https://example.com/a.css';</style></svg>")) == [
        _FOREIGN_STYLE, "<style>: @import is not accepted", _STYLE_MARKUP]


def test_what_follows_the_closing_html_tag_is_checked():
    html = _page() + _EXTERNAL_IMG + "<style>@import 'https://example.com/a.css';</style>"
    assert style_problems(html) == [*_EXTERNAL_IMG_PROBLEMS, "<style>: @import is not accepted"]


@pytest.mark.parametrize("css", ['b::before { content: "<b>" }', ".a { & .b { color: red } }",
                                 "b::before { content: '&lt;' }"], ids=["markup", "nesting", "reference"])
def test_a_less_than_sign_or_ampersand_in_a_style_is_refused(css):
    assert style_problems(_page(head=f"<style>{css}</style>")) == [_STYLE_MARKUP]


@pytest.mark.parametrize("html", [
    '<html><body></body></html><svg></math><style>@im<!---->port "https://e.example/a.css";</style></svg>',
    "<html><body></body></html><svg></math><style>rect{fill:ur<!---->l(https://e.example/x.png)}</style></svg>",
    '<!doctype html><html></html>\n<svg></math><style>@im<![CDATA[port]]> "https://e.example/a.css";</style></svg>',
    '<html><body></body></html><math></svg><style>@im<!---->port "https://e.example/a.css";</style></math>',
    '<html><body></body></html><svg></math><style>@im&#112;ort "https://e.example/a.css";</style></svg>',
    '<html><body></body></html><svg></math><STYLE>a{}</style-x>@im&#112;ort "https://e.example/a.css";</style>',
    '<html><body></body></html><svg></math><svg:style>@im&#x70;ort "https://e.example/a.css";</svg:style>',
], ids=["comment", "url-split", "cdata", "svg-in-math", "reference", "false-end-tag", "prefixed"])
def test_a_split_or_encoded_sheet_is_refused_wherever_the_style_sits(html):
    assert _STYLE_MARKUP in style_problems(html)


@pytest.mark.parametrize("html", [
    '<html><body></body></html><svg></math><style title="></style>">@im<!---->port "https://e.example/a.css";</style></svg>',
    "<html><body></body></html><svg></math><style title='></style>'>rect{fill:ur<!---->l(https://e.example/x.png)}</style></svg>",
], ids=["double-quoted-import", "single-quoted-url"])
def test_a_quoted_end_tag_in_a_style_start_tag_is_refused(html):
    assert _STYLE_TAG in style_problems(html)


@pytest.mark.parametrize("tag", ['<style media="print">', "<style/>", "<STYLE >", "<svg:style id=a>"])
def test_a_style_start_tag_with_anything_after_its_name_is_refused(tag):
    assert style_problems(_page(head=f"{tag}a {{ color: red }}</style>")) == [_STYLE_TAG]


def test_markup_nested_too_deep_in_element_text_is_refused():
    assert style_problems(_page("<svg><style>" * 20 + "x")) == [
        _FOREIGN_STYLE, "markup nested more than 8 deep in element text is not accepted", _STYLE_MARKUP]


@pytest.mark.parametrize("body", [
    '<svg><style>@im<!---->port "https://e.example/a.css";</style></svg>',
    '<svg><style>@im<a></a>port "https://e.example/a.css";</style></svg>',
    '<svg><style>@im<![CDATA[port]]> "https://e.example/a.css";</style></svg>',
    '<svg><style>@im<?x?>port "https://e.example/a.css";</style></svg>',
    "<svg><style>rect{fill:ur<!---->l(https://e.example/x.png)}</style></svg>",
    '<math><mtext><style>@im<!---->port "https://e.example/a.css";</style></mtext></math>',
    '<svg><title><style>@im<!---->port "https://e.example/a.css";</style></title></svg>',
    "<svg><style>rect { fill: red }</style></svg>",
], ids=["comment", "element", "cdata", "pi", "url-split", "math", "title", "plain"])
def test_a_style_inside_svg_or_math_is_refused(body):
    markup = [_STYLE_MARKUP] if "<svg><style>rect { fill: red }" not in body else []
    assert style_problems(_page(body)) == [_FOREIGN_STYLE, *markup]


def test_a_style_after_a_closed_svg_is_accepted():
    assert style_problems(_page("<svg><rect/></svg>", "<style>rect { fill: red }</style>")) == []


@pytest.mark.parametrize("attr", ["fill", "stroke", "filter", "mask", "clip-path", "marker-start", "marker-mid",
                                  "marker-end"])
def test_a_url_in_an_svg_presentation_attribute_is_refused(attr):
    assert style_problems(_page(f'<svg><rect {attr}="url(https://e.example/{attr}.svg#g)"/></svg>')) == [
        f"<rect> {attr}: url(https://e.example/{attr}.svg#g): only #… and data:image/ URLs are accepted"]


def test_an_import_or_image_set_in_any_attribute_is_refused():
    assert style_problems(_page("<div title=\"@import 'a.css'\" data-x='image-set(\"https://e.example/a.png\" 1x)'>"
                                "</div>")) == [
        "<div> title: @import is not accepted",
        '<div> data-x: image-set("https://e.example/a.png"): only #… and data:image/ URLs are accepted']


def test_a_fragment_url_in_a_presentation_attribute_is_accepted():
    assert style_problems(_page('<svg><rect fill="url(#g)" mask="url(#m)"/></svg>')) == []


@pytest.mark.parametrize("element, tag", [
    ('<set attributeName="href" to="https://e.example/x.png"/>', "set"),
    ('<set attributeName="xlink:href" to="https://e.example/x.png"/>', "set"),
    ('<animate attributeName="href" values="https://e.example/x.png"/>', "animate"),
    ('<animate attributeName="opacity" values="0;1"/>', "animate"),
    ('<animateMotion path="M0 0"/>', "animatemotion"),
    ('<animateTransform attributeName="transform"/>', "animatetransform"),
    ('<animateColor attributeName="fill"/>', "animatecolor"),
    ("<discard/>", "discard"),
])
def test_an_svg_animation_element_is_refused(element, tag):
    assert style_problems(_page(f"<svg><image>{element}</image></svg>")) == [f"<{tag}> is not accepted"]


def test_an_animation_of_fill_to_an_external_url_is_refused():
    assert style_problems(_page('<svg><rect><animate attributeName="fill" values="url(https://e.example/p.svg#p)"/>'
                                "</rect></svg>")) == [
        "<animate> is not accepted",
        "<animate> values: url(https://e.example/p.svg#p): only #… and data:image/ URLs are accepted"]


@pytest.mark.parametrize("css, url", [
    ('a { background: image-set("https://example.com/a.png" 1x, "data:image/png;base64,AA" 2x) }',
     "https://example.com/a.png"),
    ("a { background: -webkit-image-set('https://example.com/a.png' 1x) }", "https://example.com/a.png"),
])
def test_quoted_urls_in_image_set_are_checked(css, url):
    assert style_problems(_page(head=f"<style>{css}</style>")) == [
        f'<style>: image-set("{url}"): only #… and data:image/ URLs are accepted']


def test_image_set_with_inline_images_and_types_is_accepted():
    css = 'a { background: image-set("data:image/png;base64,AA" type("image/png") 1x, "#g" 2x) }'
    assert style_problems(_page(head=f"<style>{css}</style>")) == []


@pytest.mark.parametrize("tag", ["table", "td", "th"])
def test_the_background_attribute_is_checked(tag):
    body = {"table": '<table background="https://example.com/x.png"></table>',
            "td": '<table><tr><td background="https://example.com/x.png"></td></tr></table>',
            "th": '<table><tr><th background="https://example.com/x.png"></th></tr></table>'}[tag]
    assert style_problems(_page(body)) == [
        f'<{tag}> background="https://example.com/x.png": only #… and data:image/ URLs are accepted']


def test_the_background_attribute_of_the_body_is_checked():
    html = _page().replace("<body>", '<body background="https://example.com/x.png">')
    assert style_problems(html) == [
        '<body> background="https://example.com/x.png": only #… and data:image/ URLs are accepted']


def test_html_that_cannot_be_read_is_refused():
    problems = style_problems("")
    assert len(problems) == 1 and problems[0].startswith("could not be read as HTML: ")


def test_style_limits_are_the_design_numbers():
    assert (limits.MAX_STYLE_BYTES, limits.MAX_STYLES) == (512 * 1024, 200)
    assert limits.STYLE_NAME_RE.fullmatch("acme_standard-2")
    assert not limits.STYLE_NAME_RE.fullmatch("x" * 65)
    assert not limits.STYLE_NAME_RE.fullmatch("a.b")


# --- rules: pptx -----------------------------------------------------------------------


@pytest.mark.parametrize("name", ["blank-dark.pptx", "blank-light.pptx"])
def test_the_bundled_templates_pass(name):
    assert pptx_problems(_TEMPLATES / name) == []


_PRES_RELS = "ppt/_rels/presentation.xml.rels"


def _modified(tmp_path, add=None, edit=None) -> Path:
    """A copy of blank-light.pptx with members added (``add``) or rewritten (``edit``: name -> fn)."""
    source = _TEMPLATES / "blank-light.pptx"
    path = tmp_path / "modified.pptx"
    with zipfile.ZipFile(source) as src, zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as out:
        for info in src.infolist():
            data = src.read(info)
            if edit and info.filename in edit:
                data = edit[info.filename](data)
            out.writestr(info, data)
        for name, data in (add or {}).items():
            out.writestr(name, data)
    return path


def _add_relationship(kind: str, target_mode: str = "External"):
    def edit(data: bytes) -> bytes:
        rel = (f'<Relationship Id="rId999" Type="http://schemas.openxmlformats.org/officeDocument/2006/'
               f'relationships/{kind}" Target="https://example.com/x" TargetMode="{target_mode}"/>')
        return data.replace(b"</Relationships>", rel.encode() + b"</Relationships>")
    return edit


def test_an_unchanged_copy_passes(tmp_path):
    assert pptx_problems(_modified(tmp_path)) == []


def test_a_vba_project_is_refused(tmp_path):
    assert pptx_problems(_modified(tmp_path, add={"ppt/vbaProject.bin": b"\0" * 16})) == [
        "ppt/vbaProject.bin: a VBA project (macros) is not accepted"]


def test_an_embedding_is_refused(tmp_path):
    assert pptx_problems(_modified(tmp_path, add={"ppt/embeddings/oleObject1.bin": b"\0" * 16})) == [
        "ppt/embeddings/oleObject1.bin: embedded objects are not accepted"]


def test_an_activex_control_is_refused(tmp_path):
    assert pptx_problems(_modified(tmp_path, add={"ppt/activeX/activeX1.xml": b"<x/>"})) == [
        "ppt/activeX/activeX1.xml: ActiveX controls are not accepted"]


@pytest.mark.parametrize("token", ["macroEnabled", "vbaProject", "oleObject"])
def test_a_content_type_is_refused(tmp_path, token):
    def edit(data: bytes) -> bytes:
        entry = f'<Default Extension="bin" ContentType="application/vnd.ms-office.{token}"/>'
        return data.replace(b"</Types>", entry.encode() + b"</Types>")
    assert pptx_problems(_modified(tmp_path, edit={"[Content_Types].xml": edit})) == [
        f"[Content_Types].xml: {token} content is not accepted"]


def test_an_external_relationship_other_than_a_hyperlink_is_refused(tmp_path):
    path = _modified(tmp_path, edit={_PRES_RELS: _add_relationship("oleObject")})
    assert pptx_problems(path) == [
        f"{_PRES_RELS}: an external link of type "
        "http://schemas.openxmlformats.org/officeDocument/2006/relationships/oleObject is not accepted"]


def test_an_external_hyperlink_is_accepted(tmp_path):
    assert pptx_problems(_modified(tmp_path, edit={_PRES_RELS: _add_relationship("hyperlink")})) == []


def test_an_internal_relationship_is_accepted(tmp_path):
    assert pptx_problems(_modified(tmp_path, edit={_PRES_RELS: _add_relationship("image", "Internal")})) == []


def test_a_rels_part_that_is_not_xml_is_refused(tmp_path):
    problems = pptx_problems(_modified(tmp_path, edit={_PRES_RELS: lambda data: b"<Relationships"}))
    assert len(problems) == 1 and problems[0].startswith(f"{_PRES_RELS}: could not be read as XML")


def test_a_rels_part_with_a_doctype_is_refused(tmp_path):
    def edit(data: bytes) -> bytes:
        return b'<!DOCTYPE x [<!ENTITY e SYSTEM "file:///etc/passwd">]>' + data.split(b"?>", 1)[1]
    problems = pptx_problems(_modified(tmp_path, edit={_PRES_RELS: edit}))
    assert len(problems) == 1 and problems[0].startswith(f"{_PRES_RELS}: could not be read as XML")


def test_a_ratio_bomb_in_a_pptx_is_refused(tmp_path):
    assert pptx_problems(_modified(tmp_path, add={"ppt/media/zeros.dat": b"\0" * (2 * 1024 * 1024)})) == [
        "ppt/media/zeros.dat: unpacks to more than 100 times its compressed size"]


def test_too_many_entries_are_refused(tmp_path, monkeypatch):
    monkeypatch.setattr(limits, "PPTX_MAX_ENTRIES", 5)
    assert pptx_problems(_modified(tmp_path)) == ["holds more than 5 entries"]


def test_too_many_bytes_are_refused(tmp_path, monkeypatch):
    monkeypatch.setattr(limits, "PPTX_MAX_UNPACKED_BYTES", 1000)
    assert pptx_problems(_modified(tmp_path)) == ["unpacks to more than 0 MiB"]


def test_a_file_that_is_not_a_zip_is_refused(tmp_path):
    path = tmp_path / "x.pptx"
    path.write_bytes(b"not a zip")
    assert pptx_problems(path) == ["not a pptx file"]


def test_pptx_and_template_limits_are_the_design_numbers():
    assert (limits.PPTX_MAX_ENTRIES, limits.PPTX_MAX_UNPACKED_BYTES) == (2000, 200 << 20)
    assert (limits.MAX_TEMPLATE_BYTES, limits.MAX_TEMPLATES, limits.MAX_TEMPLATE_NOTE_BYTES) == (50 << 20, 100, 4096)
    assert limits.TEMPLATE_NAME_RE.fullmatch("Acme 16x9 (2026).v2")
    assert not limits.TEMPLATE_NAME_RE.fullmatch("acme ")
    assert not limits.TEMPLATE_NAME_RE.fullmatch(" acme")
    assert not limits.TEMPLATE_NAME_RE.fullmatch("x" * 65)
    assert limits.TEMPLATE_NAME_RE.fullmatch("x" * 64)


# --- the whole pack: read_pack and check ----------------------------------------------------

_FIXTURES = Path(__file__).resolve().parent / "fixtures"
_BUILTIN = BuiltinNames(styles=frozenset({"plain", "dark"}), templates=frozenset({"blank-light"}),
                        themes=frozenset({"ink", "mono"}), sources=frozenset({"aws", "material"}))
_MODES = ("build", "folder", "installed")


def _clean_svg(extra: str = "") -> bytes:
    """An SVG sanitising leaves as it is (``extra`` is added inside it first)."""
    raw = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"><rect width="10" height="10"/>{extra}</svg>'
    return inspect_asset(raw.encode(), "x.svg").data


def _png() -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (4, 4), "white").save(out, "PNG")
    return out.getvalue()


def _theme(source: str = "minimal.json", theme_id: str = "acme") -> bytes:
    data = json.loads((_FIXTURES / "themes" / source).read_text(encoding="utf-8"))
    return json.dumps({**data, "id": theme_id}).encode()


def _manifest(**assets) -> bytes:
    return json.dumps({"format": "sdpm-assets/2",
                       "assets": assets or {"logo": {"file": "logo.svg"}, "photo": {"file": "photo.png"}}}).encode()


_POLICY = ("format: 1\nhide:\n  styles: [plain]\n  assetSources: [material]\n  assets: [aws/Arch_Amazon-Lightsail]\n"
           "defaultStyle: acme-standard\ndefaultTemplate: acme-16x9\ndefaultTheme: acme\n")


def _pack(root: Path, changes: dict | None = None) -> Path:
    """A valid pack in ``root``; ``changes`` maps a pack path to new content (None removes it)."""
    files = {
        "pack.yaml": 'format: 1\nname: Acme\nversion: "2026.12.1"\ndescription: Acme decks\n',
        "policy.yaml": _POLICY,
        "styles/acme-standard.html": _page().replace("<title>t</title>", "<title>Acme standard</title>"),
        "templates/acme-16x9.pptx": (_TEMPLATES / "blank-light.pptx").read_bytes(),
        "templates/acme-16x9.md": "  The Acme 16:9 deck.\n",
        "themes/acme.json": _theme(),
        "assets/acme/manifest.json": _manifest(),
        "assets/acme/logo.svg": _clean_svg(),
        "assets/acme/photo.png": _png(),
        "README.md": "# Acme pack\n",
        "LICENSE": "MIT\n",
        ".DS_Store": b"\0",
    }
    for path, content in (changes or {}).items():
        if content is None:
            files.pop(path, None)
        else:
            files[path] = content
    for path, content in files.items():
        target = root.joinpath(*path.split("/"))
        target.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, str):
            target.write_text(content, encoding="utf-8")
        else:
            target.write_bytes(content)
    return root


def _read(root: Path, mode: str = "build", builtin: BuiltinNames = _BUILTIN):
    return read_pack(FolderPackFiles(root), builtin, mode)


def _problems(tmp_path, changes, mode="build") -> list[str]:
    return _read(_pack(tmp_path, changes), mode).result.problems


@pytest.mark.parametrize("mode", _MODES)
def test_the_valid_pack_passes_in_every_mode(tmp_path, mode):
    layer = _read(_pack(tmp_path), mode)
    assert layer.result == CheckResult([], [])
    assert (layer.name, layer.version, layer.description) == ("Acme", "2026.12.1", "Acme decks")
    assert layer.styles == {"acme-standard": ("styles/acme-standard.html", "Acme standard")}
    assert layer.templates == {"acme-16x9": ("templates/acme-16x9.pptx", "The Acme 16:9 deck.")}
    assert list(layer.themes) == ["acme"] and layer.themes["acme"].kind == "org"
    folder, parsed = layer.sources["acme"]
    assert folder == "assets/acme" and list(parsed.items) == ["logo", "photo"]
    assert layer.cleaned == {}
    assert layer.policy == layers.Policy(
        hidden={"styles": frozenset({"plain"}), "templates": frozenset(), "themes": frozenset(),
                "assetSources": frozenset({"material"}), "assets": frozenset({"aws/Arch_Amazon-Lightsail"})},
        default_style="acme-standard", default_template="acme-16x9", default_theme="acme")


def test_check_is_the_result_of_read_pack(tmp_path):
    assert check(_pack(tmp_path), _BUILTIN, "folder") == CheckResult([], [])


def test_a_pack_with_only_its_metadata_is_valid(tmp_path):
    (tmp_path / "pack.yaml").write_text('format: 1\nname: Acme\nversion: "1"\n', encoding="utf-8")
    layer = _read(tmp_path)
    assert layer.result == CheckResult([], []) and layer.policy == layers.EMPTY_POLICY


def test_builtin_names_are_this_checkout_s():
    names = builtin_names()
    assert names.styles == {path.stem for path in _STYLES}
    assert {"blank-dark", "blank-light"} <= names.templates
    assert names.themes == set(themes.BUILTIN) and names.sources == set(rules.BUILTIN_SOURCES)


def test_builtin_names_read_the_installed_catalog_keys(tmp_path, monkeypatch):
    (tmp_path / "aws").mkdir()
    (tmp_path / "aws" / "manifest.json").write_text(json.dumps(
        {"format": "sdpm-assets/2", "assets": {"Arch_Amazon-Lightsail": {"file": "a.svg"}}}), encoding="utf-8")
    monkeypatch.setattr(config, "ASSETS_DIR", tmp_path)
    assert builtin_names().asset_keys == {"aws": frozenset({"Arch_Amazon-Lightsail"})}
    monkeypatch.setattr(config, "ASSETS_DIR", tmp_path / "none")
    assert builtin_names().asset_keys is None


# --- rejections (design §13) ---------------------------------------------------------------


def test_a_broken_manifest_is_refused(tmp_path):
    assert _problems(tmp_path, {"assets/acme/manifest.json": "{"}) == ["assets/acme/manifest.json: is not JSON"]


def test_an_unreadable_manifest_is_refused(tmp_path):
    assert _problems(tmp_path, {"assets/acme/manifest.json": json.dumps({"format": "sdpm-assets/9"})}) == [
        'assets/acme/manifest.json: unsupported asset manifest format "sdpm-assets/9"; update sdpm']


def test_a_missing_manifest_is_refused(tmp_path):
    assert _problems(tmp_path, {"assets/acme/manifest.json": None}) == ["assets/acme/manifest.json: missing"]


def test_an_svg_with_a_script_is_refused(tmp_path):
    svg = _clean_svg().replace(b"</svg>", b"<script>x()</script></svg>")
    problems = _problems(tmp_path, {"assets/acme/logo.svg": svg})
    assert len(problems) == 1 and problems[0].startswith("assets/acme/logo.svg: SVG contains active content")


def test_an_svg_with_an_external_href_is_refused_in_a_pack_folder(tmp_path):
    svg = _clean_svg().replace(b"</svg>", b'<image href="https://example.com/x.png"/></svg>')
    assert _problems(tmp_path, {"assets/acme/logo.svg": svg}, "folder") == [
        "assets/acme/logo.svg: the SVG would be changed by sanitising; "
        "run `sdpm org check --clean <dir>` and commit the cleaned file"]


def test_a_style_with_a_script_is_refused(tmp_path):
    assert _problems(tmp_path, {"styles/acme-standard.html": _page("<script>x()</script>")}) == [
        "styles/acme-standard.html: <script> is not accepted"]


def test_a_style_loading_a_url_is_refused(tmp_path):
    html = _page('<div style="background: url(https://example.com/x.png)"></div>')
    assert _problems(tmp_path, {"styles/acme-standard.html": html}) == [
        "styles/acme-standard.html: <div> style: url(https://example.com/x.png): "
        "only #… and data:image/ URLs are accepted"]


def test_a_macro_template_is_refused(tmp_path):
    pptx = _modified(tmp_path, add={"ppt/vbaProject.bin": b"\0" * 16}).read_bytes()
    assert _problems(tmp_path / "pack", {"templates/acme-16x9.pptx": pptx}) == [
        "templates/acme-16x9.pptx: ppt/vbaProject.bin: a VBA project (macros) is not accepted"]


def test_an_external_link_template_is_refused(tmp_path):
    pptx = _modified(tmp_path, edit={_PRES_RELS: _add_relationship("oleObject")}).read_bytes()
    assert _problems(tmp_path / "pack", {"templates/acme-16x9.pptx": pptx}) == [
        f"templates/acme-16x9.pptx: {_PRES_RELS}: an external link of type "
        "http://schemas.openxmlformats.org/officeDocument/2006/relationships/oleObject is not accepted"]


def test_a_theme_failing_the_checks_is_refused(tmp_path):
    pale = _theme("pale-supporting-text.json")
    failures = themes.check(themes.load(pale, kind="org")).failures
    assert failures and _problems(tmp_path, {"themes/acme.json": pale}) == [f"themes/acme.json: {f}" for f in failures]


def test_a_theme_that_is_not_a_theme_is_refused(tmp_path):
    assert _problems(tmp_path, {"themes/acme.json": "[]"}) == ["themes/acme.json: the file is not a JSON object"]


def test_a_theme_whose_id_is_not_its_file_name_is_refused(tmp_path):
    assert _problems(tmp_path, {"themes/acme.json": _theme(theme_id="other")}) == [
        "themes/acme.json: its id is 'other'; the file name must be other.json"]


@pytest.mark.parametrize("key, name, kind", [
    ("styles", "nope", "style"), ("templates", "nope", "template"), ("themes", "nope", "theme"),
    ("assetSources", "nope", "asset source"),
])
def test_an_unknown_hidden_name_is_refused(tmp_path, key, name, kind):
    policy = f"format: 1\nhide:\n  {key}: [{name}]\n"
    assert _problems(tmp_path, {"policy.yaml": policy}) == [
        f"policy.yaml: hide.{key}: '{name}' is neither a built-in {kind} nor one of this pack's"]


def test_a_hidden_asset_of_a_pack_source_needs_its_key(tmp_path):
    policy = "format: 1\nhide:\n  assets: [acme/logo, acme/nope, other/x]\n"
    layer = _read(_pack(tmp_path, {"policy.yaml": policy}))
    assert layer.result.problems == [
        "policy.yaml: hide.assets: 'acme/nope': this pack's source acme has no asset 'nope'",
        "policy.yaml: hide.assets: 'other/x': 'other' is neither a built-in asset source nor one of this pack's"]


@pytest.mark.parametrize("key, value, kind", [
    ("defaultStyle", "plain", "style"), ("defaultStyle", "nope", "style"),
    ("defaultTemplate", "nope", "template"), ("defaultTheme", "nope", "theme"),
])
def test_a_default_that_is_not_visible_is_refused(tmp_path, key, value, kind):
    policy = f"format: 1\nhide:\n  styles: [plain]\n{key}: {value}\n"
    assert _problems(tmp_path, {"policy.yaml": policy}) == [f"policy.yaml: {key}: '{value}' is not a visible {kind}"]


def test_a_default_may_be_a_builtin_that_is_not_hidden(tmp_path):
    policy = "format: 1\ndefaultStyle: dark\ndefaultTemplate: blank-light\ndefaultTheme: mono\n"
    layer = _read(_pack(tmp_path, {"policy.yaml": policy}))
    assert layer.result.problems == []
    assert (layer.policy.default_style, layer.policy.default_template, layer.policy.default_theme) == (
        "dark", "blank-light", "mono")


def test_hiding_everything_is_refused(tmp_path):
    policy = "format: 1\nhide:\n  styles: [plain, dark, acme-standard]\n"
    assert _problems(tmp_path, {"policy.yaml": policy}) == [
        "policy.yaml: hide.styles: hides every style; at least one must stay visible"]


def test_hiding_everything_in_a_folder_applies_no_hide_list(tmp_path):
    policy = "format: 1\nhide:\n  themes: [ink, mono, acme]\n  styles: [plain]\n"
    layer = _read(_pack(tmp_path, {"policy.yaml": policy}), "folder")
    assert layer.result.problems == [
        "policy.yaml: hide.themes: hides every theme; at least one must stay visible; the list is not applied"]
    assert layer.policy.hidden["themes"] == frozenset() and layer.policy.hidden["styles"] == {"plain"}


@pytest.mark.parametrize("source", ["search", "items", "icons-legacy"])
def test_a_reserved_source_name_is_refused(tmp_path, source):
    changes = {f"assets/{source}/manifest.json": _manifest(), f"assets/{source}/logo.svg": _clean_svg(),
               f"assets/{source}/photo.png": _png()}
    assert _problems(tmp_path, changes) == [
        f"assets/{source}/: '{source}' is a reserved word and cannot name a source"]


def test_a_source_name_that_is_not_one_is_refused(tmp_path):
    assert _problems(tmp_path, {"assets/Acme_X/manifest.json": _manifest()}) == [
        "assets/Acme_X/: 'Acme_X' is not a source name "
        "(1 to 32 of a-z, 0-9 and -, starting and ending with a letter or digit)"]


def test_managed_by_is_refused(tmp_path):
    manifest = json.dumps({"format": "sdpm-assets/2", "managedBy": "sdpm", "assets": {"logo": {"file": "logo.svg"}}})
    assert _problems(tmp_path, {"assets/acme/manifest.json": manifest, "assets/acme/photo.png": None}) == [
        "assets/acme/manifest.json: managedBy: marks a source the Web UI manages; a pack's source has none"]


def test_a_written_source_other_than_the_folder_is_refused(tmp_path):
    manifest = json.dumps({"format": "sdpm-assets/2", "source": "other", "assets": {"logo": {"file": "logo.svg"}}})
    assert _problems(tmp_path, {"assets/acme/manifest.json": manifest, "assets/acme/photo.png": None}) == [
        "assets/acme/manifest.json: source is 'other'; it must be the folder name 'acme'"]


def test_manifest_and_files_must_agree(tmp_path):
    layer = _read(_pack(tmp_path, {"assets/acme/photo.png": None, "assets/acme/extra.png": _png()}), "folder")
    assert layer.result.problems == ["assets/acme/extra.png: is not named by the manifest",
                                     "assets/acme/photo.png: missing (named by the manifest)"]
    assert list(layer.sources["acme"][1].items) == ["logo"]


def test_an_unknown_top_level_entry_is_refused(tmp_path):
    assert _problems(tmp_path, {"scripts/run.sh": "x", "notes.txt": "x", "NOTICE.md": "x"}) == [
        "unknown entry 'notes.txt'", "unknown entry 'scripts/'"]


@pytest.mark.skipif(not hasattr(os, "symlink"), reason="no os.symlink")
def test_a_symbolic_link_in_a_pack_folder_is_refused(tmp_path):
    root = _pack(tmp_path / "pack")
    (tmp_path / "outside.html").write_text(_page(), encoding="utf-8")
    try:
        os.symlink(tmp_path / "outside.html", root / "styles" / "linked.html")
    except OSError:
        pytest.skip("symbolic links cannot be made here")
    layer = _read(root, "folder")
    assert layer.result.problems == ["styles/linked.html: is a symbolic link"]
    assert list(layer.styles) == ["acme-standard"]


def test_a_junction_in_a_pack_folder_is_refused(tmp_path, monkeypatch):
    root = _pack(tmp_path / "pack")
    junction = root / "styles" / "linked"
    junction.mkdir()
    (junction / "outside.html").write_text(_page(), encoding="utf-8")
    real_lstat = os.lstat

    def lstat(path, *args, **kwargs):
        info = real_lstat(path, *args, **kwargs)
        if Path(path) == junction:
            return type("Info", (), {"st_mode": info.st_mode, "st_size": info.st_size,
                                     "st_reparse_tag": 0xA0000003})()
        return info

    monkeypatch.setattr(os, "lstat", lstat)
    layer = _read(root, "folder")
    assert layer.result.problems == ["styles/linked: is a junction"]
    assert list(layer.styles) == ["acme-standard"]


def test_a_note_without_its_template_is_refused(tmp_path):
    assert _problems(tmp_path, {"templates/other.md": "x"}) == ["templates/other.md: there is no templates/other.pptx"]


def test_a_note_that_is_too_long_is_refused(tmp_path):
    assert _problems(tmp_path, {"templates/acme-16x9.md": "x" * 501}) == [
        "templates/acme-16x9.md: The description is at most 500 characters"]


def test_a_file_name_that_is_not_an_item_is_refused(tmp_path):
    assert _problems(tmp_path, {"styles/sub/x.html": _page(), "styles/a b.html": _page(),
                                "themes/x.yaml": "x", "assets/top.json": "{}"}) == [
        "styles/a b.html: 'a b' is not a style name (1 to 64 of A-Z, a-z, 0-9, _ and -)",
        "styles/sub/x.html: is not a style file (styles/<name>.html)",
        "themes/x.yaml: is not a theme file (themes/<id>.json)",
        "assets/top.json: is not in a source folder (assets/<source>/)"]


def test_a_style_over_its_size_is_refused(tmp_path, monkeypatch):
    monkeypatch.setattr(limits, "MAX_STYLE_BYTES", 10)
    assert _problems(tmp_path, {}) == ["styles/acme-standard.html: larger than 0 KiB"]


def test_styles_past_the_cap_are_left_out(tmp_path, monkeypatch):
    monkeypatch.setattr(limits, "MAX_STYLES", 1)
    layer = _read(_pack(tmp_path, {"styles/zz.html": _page()}), "folder")
    assert layer.result.problems == ["styles/: more than 1 styles; left out: zz"]
    assert list(layer.styles) == ["acme-standard"]


def test_too_many_files_give_no_items(tmp_path, monkeypatch):
    monkeypatch.setattr(limits, "MAX_FILES", 3)
    layer = _read(_pack(tmp_path), "installed")
    assert layer.result.problems == ["the pack holds more than 3 files"]
    assert (layer.styles, layer.templates, layer.themes, layer.sources) == ({}, {}, {}, {})


def test_too_many_bytes_give_no_items(tmp_path, monkeypatch):
    monkeypatch.setattr(limits, "MAX_UNPACKED_BYTES", 1000)
    layer = _read(_pack(tmp_path), "installed")
    assert layer.result.problems == ["the pack holds more than 0 MiB"] and layer.templates == {}


# --- the modes (design §4.2) ---------------------------------------------------------------


def test_analyze_template_runs_only_in_build(tmp_path, monkeypatch):
    def broken(path):
        raise KeyError("slideLayout1")
    monkeypatch.setattr(analyzer, "analyze_template", broken)
    root = _pack(tmp_path)
    assert _read(root, "build").result.problems == [
        "templates/acme-16x9.pptx: could not be analysed: 'slideLayout1'"]
    for mode in ("folder", "installed"):
        assert _read(root, mode).result.problems == [] and "acme-16x9" in _read(root, mode).templates


def _changed_svg() -> bytes:
    return _clean_svg().replace(b"</svg>", b'<image href="https://example.com/x.png"/></svg>')


def test_a_changed_svg_is_a_notice_in_build(tmp_path):
    layer = _read(_pack(tmp_path, {"assets/acme/logo.svg": _changed_svg()}), "build")
    assert layer.result.problems == []
    assert layer.result.notices == [
        "assets/acme/logo.svg: sanitising changes the SVG (removes external_href); the sanitised SVG is used"]
    assert layer.cleaned == {"assets/acme/logo.svg": inspect_asset(_changed_svg(), "logo.svg").data}


def test_a_changed_svg_is_a_problem_in_a_folder_and_only_its_item_is_left_out(tmp_path):
    layer = _read(_pack(tmp_path, {"assets/acme/logo.svg": _changed_svg()}), "folder")
    assert len(layer.result.problems) == 1 and layer.cleaned == {}
    assert list(layer.sources["acme"][1].items) == ["photo"]
    assert list(layer.styles) == ["acme-standard"] and list(layer.templates) == ["acme-16x9"]


def test_a_changed_svg_is_not_looked_at_once_installed(tmp_path):
    layer = _read(_pack(tmp_path, {"assets/acme/logo.svg": _changed_svg()}), "installed")
    assert layer.result == CheckResult([], []) and list(layer.sources["acme"][1].items) == ["logo", "photo"]


def test_content_checks_do_not_run_once_installed(tmp_path):
    changes = {"styles/acme-standard.html": _page("<script>x()</script>"),
               "assets/acme/photo.png": b"not a png"}
    assert _problems(tmp_path, changes, "installed") == []


@pytest.mark.parametrize("mode", ["folder", "installed"])
def test_folder_and_installed_keep_the_other_items(tmp_path, mode):
    changes = {"themes/acme.json": _theme("pale-supporting-text.json"), "templates/acme-16x9.md": "x" * 501,
               "styles/second.html": _page(), "themes/second.json": _theme(theme_id="second")}
    layer = _read(_pack(tmp_path, changes), mode)
    assert layer.result.problems
    assert list(layer.themes) == ["second"] and layer.templates == {}
    assert sorted(layer.styles) == ["acme-standard", "second"] and list(layer.sources) == ["acme"]
    assert any(p == "policy.yaml: defaultTheme: 'acme' is not a visible theme; it is not used"
               for p in layer.result.problems)
    assert layer.policy.default_theme is None and layer.policy.default_style == "acme-standard"


def test_an_unknown_hidden_name_is_skipped_with_a_notice_outside_build(tmp_path):
    layer = _read(_pack(tmp_path, {"policy.yaml": "format: 1\nhide:\n  styles: [plain, gone]\n"}), "installed")
    assert layer.result.problems == []
    assert layer.result.notices == [
        "policy.yaml: hide.styles: 'gone' is neither a built-in style nor one of this pack's; skipped"]
    assert layer.policy.hidden["styles"] == {"plain"}


@pytest.mark.parametrize("mode", _MODES)
@pytest.mark.parametrize("changes", [{"pack.yaml": "format: 1\nname: Acme\n"}, {"pack.yaml": None},
                                     {"policy.yaml": "format: 1\nhide: [x]\n"}])
def test_broken_metadata_gives_no_items(tmp_path, mode, changes):
    layer = _read(_pack(tmp_path, changes), mode)
    assert layer.result.problems
    assert (layer.styles, layer.templates, layer.themes, layer.sources) == ({}, {}, {}, {})
    assert layer.policy == layers.EMPTY_POLICY


# --- names shared with the built-ins --------------------------------------------------------


@pytest.mark.parametrize("mode", _MODES)
def test_a_builtin_name_is_a_notice(tmp_path, mode):
    changes = {"styles/plain.html": _page(), "templates/blank-light.pptx": (_TEMPLATES / "blank-light.pptx").read_bytes(),
               "themes/ink.json": _theme(theme_id="ink"), "assets/aws/manifest.json": _manifest(),
               "assets/aws/logo.svg": _clean_svg(), "assets/aws/photo.png": _png(),
               "policy.yaml": "format: 1\n"}
    result = _read(_pack(tmp_path, changes), mode).result
    assert result.problems == []
    assert result.notices == [
        "styles/plain.html: 'plain' is also a built-in style; the organisation's one is used",
        "templates/blank-light.pptx: 'blank-light' is also a built-in template; the organisation's one is used",
        "themes/ink.json: 'ink' is also a built-in theme; the organisation's one is used",
        "assets/aws/: 'aws' is also a built-in asset source; the organisation's one is used"]


def test_a_hidden_builtin_asset_is_checked_for_its_form_only_without_a_catalog(tmp_path):
    layer = _read(_pack(tmp_path, {"policy.yaml": "format: 1\nhide:\n  assets: [aws/x]\n"}))
    assert layer.result == CheckResult([], []) and layer.policy.hidden["assets"] == {"aws/x"}


def test_a_hidden_builtin_asset_missing_from_the_catalog_is_a_notice(tmp_path):
    builtin = dataclasses.replace(_BUILTIN, asset_keys={"aws": frozenset({"y"})})
    layer = _read(_pack(tmp_path, {"policy.yaml": "format: 1\nhide:\n  assets: [aws/x, aws/y]\n"}), builtin=builtin)
    assert layer.result.problems == []
    assert layer.result.notices == ["policy.yaml: hide.assets: 'aws/x': the bundled source aws has no asset 'x' here"]
    assert layer.policy.hidden["assets"] == {"aws/x", "aws/y"}


# --- the manifest schema and the pack check agree -------------------------------------------

_MANIFESTS = sorted((_FIXTURES / "orgpack" / "manifests").glob("*/*.json"))
_SCHEMA = Draft202012Validator(json.loads(asset_manifest.SCHEMA_PATH.read_text(encoding="utf-8")))


def test_there_are_manifests_of_both_kinds():
    assert {path.parent.name for path in _MANIFESTS} == {"valid", "invalid"}


@pytest.mark.parametrize("path", _MANIFESTS, ids=lambda p: f"{p.parent.name}/{p.stem}")
def test_the_schema_and_the_pack_check_agree(tmp_path, path):
    data = json.loads(path.read_text(encoding="utf-8"))
    root = _pack(tmp_path, {"assets/acme/manifest.json": path.read_bytes(), "assets/acme/logo.svg": None,
                            "assets/acme/photo.png": None})
    parsed = asset_manifest.parse_manifest(data, default_source="acme")
    for item in (parsed.items.values() if parsed else ()):
        target = root / "assets" / "acme" / item["file"]
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"x")
    problems = [p for p in _read(root, "installed").result.problems if p.startswith("assets/")]
    assert _SCHEMA.is_valid(data) == (problems == []) == (path.parent.name == "valid"), problems
