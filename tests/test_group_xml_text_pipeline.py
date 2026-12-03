# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Text kept as raw DrawingML goes through the text pipeline too (#720).

A rotated group, a group holding freeforms or sub-pixel children, and a group
whose fill is a gradient are converted by keeping the whole ``p:grpSp`` as a
string. The builder injects that string and returns before it reads the child
elements extracted beside it, so the raw copy is the one PowerPoint renders.
Three things used to miss it, all from that one bypass: the translation
scripts, the CJK/Latin spacing, and the ``ja-JP`` run language that PowerPoint
needs before it will apply kinsoku.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

from lxml import etree

_REPO_ROOT = Path(__file__).resolve().parent.parent
_TEMPLATE = _REPO_ROOT / "sdpm" / "templates" / "blank-light.pptx"
_EXTRACT_CLI = _REPO_ROOT / "sdpm" / "scripts" / "translate_extract.py"
_APPLY_CLI = _REPO_ROOT / "sdpm" / "scripts" / "translate_apply.py"

_NS_P = "http://schemas.openxmlformats.org/presentationml/2006/main"
_NS_A = "http://schemas.openxmlformats.org/drawingml/2006/main"
_XML_SPACE = "{http://www.w3.org/XML/1998/namespace}space"


def _builder(auto_spacing: bool = True):
    from sdpm.engine.builder import PPTXBuilder

    return PPTXBuilder(
        str(_TEMPLATE),
        fonts={"fullwidth": "Meiryo", "halfwidth": "Arial"},
        default_text_color="#000000",
        auto_spacing=auto_spacing,
    )


def _group_xml(*paragraphs: str) -> str:
    """A minimal p:grpSp whose single shape holds the given paragraph XML."""
    body = "".join(paragraphs)
    return (
        f'<p:grpSp xmlns:p="{_NS_P}" xmlns:a="{_NS_A}">'
        "<p:nvGrpSpPr><p:cNvPr id=\"2\" name=\"g\"/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>"
        "<p:grpSpPr/>"
        "<p:sp><p:nvSpPr><p:cNvPr id=\"3\" name=\"s\"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr>"
        f"<p:spPr/><p:txBody><a:bodyPr/><a:lstStyle/>{body}</p:txBody></p:sp>"
        "</p:grpSp>"
    )


def _runs(xml_el) -> list[tuple[str, str | None]]:
    """(text, lang) for every ``a:r`` in document order."""
    out = []
    for run in xml_el.iter(f"{{{_NS_A}}}r"):
        t_el = run.find(f"{{{_NS_A}}}t")
        r_pr = run.find(f"{{{_NS_A}}}rPr")
        out.append((t_el.text if t_el is not None else None,
                    r_pr.get("lang") if r_pr is not None else None))
    return out


def _para(*runs_xml: str) -> str:
    return "<a:p>" + "".join(runs_xml) + "</a:p>"


def _run(text: str, lang: str | None = None) -> str:
    r_pr = f'<a:rPr lang="{lang}"/>' if lang else ""
    return f"<a:r>{r_pr}<a:t>{text}</a:t></a:r>"


# --- the run language -------------------------------------------------------

def test_a_japanese_run_in_injected_xml_is_tagged_ja_jp():
    el = etree.fromstring(_group_xml(_para(_run("あらゆる業種で", lang="en-US"))))
    _builder()._apply_text_pipeline_to_injected_xml(el)
    assert _runs(el) == [("あらゆる業種で", "ja-JP")]


def test_a_run_with_no_rpr_gains_one_before_its_text():
    el = etree.fromstring(_group_xml(_para("<a:r><a:t>日本語</a:t></a:r>")))
    _builder()._apply_text_pipeline_to_injected_xml(el)
    run = el.find(f".//{{{_NS_A}}}r")
    # CT_RegularTextRun is rPr? then t — a trailing rPr makes the file invalid.
    assert [etree.QName(c).localname for c in run] == ["rPr", "t"]
    assert run.find(f"{{{_NS_A}}}rPr").get("lang") == "ja-JP"


def test_a_latin_run_is_left_alone():
    el = etree.fromstring(_group_xml(_para(_run("Foundational excellence", lang="en-US"))))
    _builder()._apply_text_pipeline_to_injected_xml(el)
    assert _runs(el) == [("Foundational excellence", "en-US")]


def test_an_east_asian_language_already_on_the_run_is_kept():
    # zh-CN and ko-KR already get kinsoku; replacing them with ja-JP would be
    # a guess about which language the text is.
    el = etree.fromstring(_group_xml(
        _para(_run("上下文图谱", lang="zh-CN")),
        _para(_run("컨텍스트", lang="ko-KR")),
        _para(_run("文脈", lang="ja-JP")),
    ))
    _builder()._apply_text_pipeline_to_injected_xml(el)
    assert [lang for _, lang in _runs(el)] == ["zh-CN", "ko-KR", "ja-JP"]


def test_a_fields_cached_text_is_not_touched():
    # a:fld holds what PowerPoint last rendered for a slide number or date;
    # it rewrites that itself, so the pipeline must not reach into it.
    el = etree.fromstring(_group_xml(
        '<a:p><a:fld id="{1}" type="slidenum"><a:rPr lang="en-US"/>'
        "<a:t>日本語のキャッシュ</a:t></a:fld></a:p>"
    ))
    _builder()._apply_text_pipeline_to_injected_xml(el)
    fld = el.find(f".//{{{_NS_A}}}fld")
    assert fld.find(f"{{{_NS_A}}}rPr").get("lang") == "en-US"
    assert fld.find(f"{{{_NS_A}}}t").text == "日本語のキャッシュ"


def test_the_language_test_is_the_one_the_text_frames_use():
    # Both surfaces must agree, or the same string gets kinsoku in a textbox
    # and not in a group. The predicate is deliberately not is_fullwidth.
    from sdpm.utils.text import is_fullwidth, needs_ja_lang

    assert needs_ja_lang("あらゆる業種で")
    assert needs_ja_lang("ｱｲｳ")        # half-width katakana is East Asian text
    assert not needs_ja_lang("Context graph")
    assert not needs_ja_lang("")
    # Where the two disagree, needs_ja_lang is the one that answers "is this
    # run East-Asian text" rather than "is this glyph two columns wide".
    assert is_fullwidth("⺀") and not needs_ja_lang("⺀")      # a CJK radical
    assert needs_ja_lang("ｱ") and not is_fullwidth("ｱ")


# --- spacing ----------------------------------------------------------------

def test_auto_spacing_reaches_text_inside_injected_xml():
    el = etree.fromstring(_group_xml(_para(_run("コンテキストGRAPHの話"))))
    _builder(auto_spacing=True)._apply_text_pipeline_to_injected_xml(el)
    assert _runs(el)[0][0] == "コンテキスト GRAPH の話"


def test_auto_spacing_off_keeps_the_source_text_verbatim():
    el = etree.fromstring(_group_xml(_para(_run("コンテキストGRAPHの話"))))
    _builder(auto_spacing=False)._apply_text_pipeline_to_injected_xml(el)
    assert _runs(el)[0][0] == "コンテキストGRAPHの話"


def test_a_boundary_between_two_runs_is_found():
    # The rule looks at adjacent characters, so a boundary that falls on a run
    # edge is only visible on the paragraph's joined text. The space goes at
    # the end of the run before it, keeping that run's formatting.
    el = etree.fromstring(_group_xml(_para(
        '<a:r><a:rPr b="1"/><a:t>Skills</a:t></a:r>',
        _run("はデータです"),
    )))
    _builder()._apply_text_pipeline_to_injected_xml(el)
    assert [text for text, _ in _runs(el)] == ["Skills ", "はデータです"]
    first = el.findall(f".//{{{_NS_A}}}r")[0]
    assert first.find(f"{{{_NS_A}}}rPr").get("b") == "1"  # formatting survives
    assert first.find(f"{{{_NS_A}}}t").get(_XML_SPACE) == "preserve"


def test_applying_it_twice_adds_nothing():
    el = etree.fromstring(_group_xml(_para(_run("コンテキストGRAPHの話"))))
    builder = _builder()
    builder._apply_text_pipeline_to_injected_xml(el)
    once = _runs(el)
    builder._apply_text_pipeline_to_injected_xml(el)
    assert _runs(el) == once


def test_text_already_spaced_in_the_source_is_not_doubled():
    el = etree.fromstring(_group_xml(_para(_run("コンテキスト GRAPH の話"))))
    _builder()._apply_text_pipeline_to_injected_xml(el)
    assert _runs(el)[0][0] == "コンテキスト GRAPH の話"


# --- both injection sites ---------------------------------------------------

def test_a_group_built_into_a_slide_carries_the_language():
    builder = _builder()
    builder.add_slide({
        "layout": "Blank",
        "elements": [{
            "type": "group",
            "_groupXml": _group_xml(_para(_run("あらゆる業種で", lang="en-US"))),
        }],
    })
    xml = builder.prs.slides[-1]._element
    assert ("あらゆる業種で", "ja-JP") in _runs(xml)


def test_a_raw_shape_built_into_a_slide_carries_the_language():
    # _shapeXml (the WordArt-class passthrough) is injected verbatim by the
    # same code path, so it has the same bypass.
    shape_xml = (
        f'<p:sp xmlns:p="{_NS_P}" xmlns:a="{_NS_A}">'
        '<p:nvSpPr><p:cNvPr id="4" name="w"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr>'
        "<p:spPr/><p:txBody><a:bodyPr/><a:lstStyle/>"
        + _para(_run("使うたびに賢くなります", lang="en-US"))
        + "</p:txBody></p:sp>"
    )
    builder = _builder()
    builder.add_slide({
        "layout": "Blank",
        "elements": [{"type": "rawShape", "_shapeXml": shape_xml}],
    })
    xml = builder.prs.slides[-1]._element
    assert ("使うたびに賢くなります", "ja-JP") in _runs(xml)


# --- translation ------------------------------------------------------------

_SHADOW_CHILD_TEXT = "The child copy the builder never reads"


def _deck_with_raw_group(deck_dir: Path, *paragraphs: str) -> None:
    deck_dir.mkdir(parents=True, exist_ok=True)
    (deck_dir / "deck.json").write_text(
        json.dumps({"template": "blank-light.pptx"}), encoding="utf-8")
    slides = deck_dir / "slides"
    slides.mkdir()
    raw = _group_xml(*paragraphs)
    (slides / "slide-01.json").write_text(
        json.dumps({
            "layout": "Blank",
            "elements": [{
                "type": "group",
                "_groupXml": raw,
                # The converter extracts the children as well, and the builder
                # never reads them. Its text differs from the raw XML's here on
                # purpose: in a real deck both copies hold the same string, so
                # a test asserting on that string would pass whether or not the
                # raw XML was walked at all.
                "elements": [{"type": "textbox", "text": _SHADOW_CHILD_TEXT}],
            }],
        }, ensure_ascii=False),
        encoding="utf-8",
    )


def _run_cli(script: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(script), *args],
        capture_output=True, text=True, check=False,
    )


def _raw_group_of(deck: Path) -> str:
    data = json.loads((deck / "slides" / "slide-01.json").read_text(encoding="utf-8"))
    return data["elements"][0]["_groupXml"]


def test_extract_finds_text_inside_raw_group_xml(tmp_path):
    src = tmp_path / "deck"
    _deck_with_raw_group(src, _para(_run("Each cycle makes the graph smarter")))
    out = tmp_path / "deck-ja"
    result = _run_cli(_EXTRACT_CLI, str(src), "--target-lang", "ja", "--output-dir", str(out))
    assert result.returncode == 0, result.stderr
    dictionary = json.loads((out / "translate" / "translation_map.json").read_text(encoding="utf-8"))
    # Only the raw XML holds this string, so it can only have come from there.
    assert "Each cycle makes the graph smarter" in dictionary
    assert _SHADOW_CHILD_TEXT in dictionary  # the ordinary walk still works


def test_apply_rewrites_the_copy_that_renders(tmp_path):
    src = tmp_path / "deck"
    _deck_with_raw_group(src, _para(_run("Each cycle makes the graph smarter")))
    out = tmp_path / "deck-ja"
    assert _run_cli(_EXTRACT_CLI, str(src), "--target-lang", "ja",
                    "--output-dir", str(out)).returncode == 0
    before = _raw_group_of(out)
    (out / "translate" / "translation_map.json").write_text(
        json.dumps({"Each cycle makes the graph smarter": "周回ごとにグラフが賢くなります"},
                   ensure_ascii=False),
        encoding="utf-8",
    )
    assert _run_cli(_APPLY_CLI, str(out)).returncode == 0
    after = _raw_group_of(out)
    assert "<a:t>周回ごとにグラフが賢くなります</a:t>" in after
    assert "Each cycle makes the graph smarter" not in after
    # Only the text changed: every byte outside the a:t bodies is identical.
    strip = lambda s: re.sub(r"(<a:t[^>]*>).*?(</a:t>)", r"\1\2", s, flags=re.DOTALL)
    assert strip(before) == strip(after)


def test_apply_preserves_whitespace_a_reader_would_trim(tmp_path):
    src = tmp_path / "deck"
    _deck_with_raw_group(src, _para(_run("Finance glossary")))
    out = tmp_path / "deck-ja"
    assert _run_cli(_EXTRACT_CLI, str(src), "--target-lang", "ja",
                    "--output-dir", str(out)).returncode == 0
    (out / "translate" / "translation_map.json").write_text(
        json.dumps({"Finance glossary": "財務用語集 "}, ensure_ascii=False), encoding="utf-8")
    assert _run_cli(_APPLY_CLI, str(out)).returncode == 0
    assert '<a:t xml:space="preserve">財務用語集 </a:t>' in _raw_group_of(out)


def test_apply_escapes_a_translation_that_would_break_the_xml(tmp_path):
    src = tmp_path / "deck"
    _deck_with_raw_group(src, _para(_run("Finance glossary")))
    out = tmp_path / "deck-ja"
    assert _run_cli(_EXTRACT_CLI, str(src), "--target-lang", "ja",
                    "--output-dir", str(out)).returncode == 0
    (out / "translate" / "translation_map.json").write_text(
        json.dumps({"Finance glossary": "A&B <tag> の話"}, ensure_ascii=False), encoding="utf-8")
    assert _run_cli(_APPLY_CLI, str(out)).returncode == 0
    raw = _raw_group_of(out)
    assert "A&amp;B &lt;tag&gt; の話" in raw
    assert etree.fromstring(raw) is not None  # still parses


def _field(text: str, kind: str = "datetime1") -> str:
    return f'<a:p><a:fld id="{{B4D2}}" type="{kind}"><a:rPr lang="en-US"/><a:t>{text}</a:t></a:fld></a:p>'


def test_a_fields_cached_text_is_not_offered_for_translation(tmp_path):
    # The build leaves a field to PowerPoint, which recomputes it on open, so
    # the scripts have to leave it alone too or the two sides disagree about
    # what counts as text. Its cached value is not something anyone wrote.
    src = tmp_path / "deck"
    _deck_with_raw_group(
        src,
        _para(_run("Each cycle makes the graph smarter")),
        _field("December 3, 2026"),
        _field("7", kind="slidenum"),
    )
    out = tmp_path / "deck-ja"
    result = _run_cli(_EXTRACT_CLI, str(src), "--target-lang", "ja", "--output-dir", str(out))
    assert result.returncode == 0, result.stderr
    dictionary = json.loads((out / "translate" / "translation_map.json").read_text(encoding="utf-8"))
    assert "Each cycle makes the graph smarter" in dictionary
    assert "December 3, 2026" not in dictionary
    assert "7" not in dictionary


def test_a_fields_cached_text_is_not_substituted(tmp_path):
    src = tmp_path / "deck"
    _deck_with_raw_group(src, _para(_run("Finance glossary")), _field("December 3, 2026"))
    out = tmp_path / "deck-ja"
    assert _run_cli(_EXTRACT_CLI, str(src), "--target-lang", "ja",
                    "--output-dir", str(out)).returncode == 0
    # Even with the field's text in the dictionary by hand, apply must skip it.
    (out / "translate" / "translation_map.json").write_text(
        json.dumps({"Finance glossary": "財務用語集", "December 3, 2026": "2026年12月3日"},
                   ensure_ascii=False),
        encoding="utf-8",
    )
    assert _run_cli(_APPLY_CLI, str(out)).returncode == 0
    raw = _raw_group_of(out)
    assert "<a:t>財務用語集</a:t>" in raw
    assert "<a:t>December 3, 2026</a:t>" in raw
    assert "2026年12月3日" not in raw


def test_a_paragraph_holding_only_a_field_is_not_called_split(tmp_path):
    src = tmp_path / "deck"
    _deck_with_raw_group(src, _field("December 3, 2026"), _field("7", kind="slidenum"))
    out = tmp_path / "deck-ja"
    result = _run_cli(_EXTRACT_CLI, str(src), "--target-lang", "ja", "--output-dir", str(out))
    assert "split across runs" not in result.stderr


def test_extract_names_a_paragraph_it_can_only_offer_in_pieces(tmp_path):
    src = tmp_path / "deck"
    _deck_with_raw_group(src, _para(_run("Skills"), _run(" are data")))
    out = tmp_path / "deck-ja"
    result = _run_cli(_EXTRACT_CLI, str(src), "--target-lang", "ja", "--output-dir", str(out))
    assert result.returncode == 0, result.stderr
    assert "slide-01.json" in result.stderr
    assert "split across runs" in result.stderr
    assert "Skills are data" in result.stderr


def test_extract_says_nothing_when_every_paragraph_is_one_run(tmp_path):
    src = tmp_path / "deck"
    _deck_with_raw_group(src, _para(_run("Each cycle makes the graph smarter")))
    out = tmp_path / "deck-ja"
    result = _run_cli(_EXTRACT_CLI, str(src), "--target-lang", "ja", "--output-dir", str(out))
    assert "split across runs" not in result.stderr


def _load_script(path: Path):
    """Import a translate script as a module to read its constants."""
    import importlib.util

    spec = importlib.util.spec_from_file_location(path.stem, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_two_scripts_agree_on_what_they_walk():
    # Both are deliberately self-contained copies ("keep in sync"), so the
    # shared constants need a machine check rather than a comment. Comparing
    # the loaded values, not the source text, catches a divergence written in
    # different words as well as a copy that was never updated.
    extract = _load_script(_EXTRACT_CLI)
    apply_ = _load_script(_APPLY_CLI)

    assert extract._TRANSLATABLE_KEYS == apply_._TRANSLATABLE_KEYS
    assert extract._SKIP_KEYS == apply_._SKIP_KEYS
    assert extract._RAW_XML_KEYS == apply_._RAW_XML_KEYS
    assert extract._RUN_TEXT_RE.pattern == apply_._RUN_TEXT_RE.pattern
    assert extract._RUN_TEXT_RE.flags == apply_._RUN_TEXT_RE.flags
    assert extract._RUN_RE.pattern == apply_._RUN_RE.pattern
    assert extract._RUN_RE.flags == apply_._RUN_RE.flags
    # The keys are raw-XML strings, so they must not also be walked as text.
    assert not (extract._RAW_XML_KEYS & extract._TRANSLATABLE_KEYS)
    assert not (extract._RAW_XML_KEYS & extract._SKIP_KEYS)
