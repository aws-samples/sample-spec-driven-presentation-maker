# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Organisation pack checks."""

import zipfile
from pathlib import Path

import pytest

from sdpm.knowledge.orgpack import limits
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
                 "<style>.a { background: url('data:image/svg+xml,<svg/>') }</style>")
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
