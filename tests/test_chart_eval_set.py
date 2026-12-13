# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""The chart evaluation set (tests/fixtures/chart_eval): every chart of the stages built so far.

Each number's JSON lints clean, builds with the check deck's settings, writes the OOXML of
its main fields, reads back to the same effective values twice, keeps every text readable
against what is behind it, uses its main fields, and is a slide of the PowerPoint check
deck. Numbers of a later stage are skipped with their stage.
"""

import importlib.util
import json
import re
from pathlib import Path

import pytest
from pptx import Presentation

from sdpm.api import generate
from sdpm.engine.converter.pipeline import pptx_to_json
from sdpm.engine.schema import chart_model as cm
from sdpm.engine.schema.lint import lint
from test_chart_roundtrip import _effective

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("chart_eval_compose", ROOT / "scripts" / "chart_eval_compose.py")
ev = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ev)

#: The stages this branch draws.
ACTIVE_STAGES = ("1a", "1b")

_C = "{http://schemas.openxmlformats.org/drawingml/2006/chart}"
_A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
_CDR = "{http://schemas.openxmlformats.org/drawingml/2006/chartDrawing}"
_CHECK_DECK = ROOT / "tests" / "fixtures" / "chart-check"
_TEXT = "#232F3E"


def _active(number: str) -> None:
    if ev.STAGES[number] not in ACTIVE_STAGES:
        pytest.skip(f"stage {ev.STAGES[number]}")


def _strip(ch: dict) -> dict:
    """A read-back chart's JSON without ``type`` and the ``_`` keys (what is built again)."""
    return {k: v for k, v in ch.items() if k != "type" and not k.startswith("_")}


def _build(tmp_path: Path, elem: dict):
    """Build ``elem`` on a one-slide deck with the check deck's settings; return the chart and its read-back."""
    deck = tmp_path / "deck"
    (deck / "slides").mkdir(parents=True)
    (deck / "specs").mkdir()
    (deck / "deck.json").write_text((_CHECK_DECK / "deck.json").read_text(encoding="utf-8"), encoding="utf-8")
    (deck / "specs" / "outline.md").write_text("- [s1] eval\n", encoding="utf-8")
    slide = {"layout": "Title Only", "placeholders": {"0": "eval"}, "elements": [elem]}
    (deck / "slides" / "s1.json").write_text(json.dumps(slide, ensure_ascii=False), encoding="utf-8")
    out = tmp_path / "out.pptx"
    generate(deck, output_path=out)
    [frame] = [s for s in Presentation(str(out)).slides[0].shapes if s.has_chart]
    [ch] = [e for e in pptx_to_json(out, tmp_path / "x")["slides"][0]["elements"] if e["type"] == "chart"]
    return frame.chart, ch


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    """Number → (built chart, first read-back, second read-back), built once per module."""
    cache: dict[str, tuple] = {}

    def get(number: str):
        if number not in cache:
            chart, first = _build(tmp_path_factory.mktemp(f"eval{number}a"), ev.fixture(number))
            _, second = _build(tmp_path_factory.mktemp(f"eval{number}b"), {"type": "chart", **_strip(first)})
            cache[number] = (chart, first, second)
        return cache[number]
    return get


# --- What each number's main fields write ---------------------------------------------


def _sers(cs) -> list:
    return cs.findall(f".//{_C}ser")


def _text(element) -> str:
    return "".join(t.text or "" for t in element.iter(f"{_A}t"))


def _point_fill(ser, idx: int) -> str | None:
    for dpt in ser.findall(f"{_C}dPt"):
        if dpt.find(f"{_C}idx").get("val") == str(idx):
            srgb = dpt.find(f"{_C}spPr/{_A}solidFill/{_A}srgbClr")
            return None if srgb is None else srgb.get("val")
    return None


def _point_label(ser, idx: int):
    for dlbl in ser.findall(f"{_C}dLbls/{_C}dLbl"):
        if dlbl.find(f"{_C}idx").get("val") == str(idx):
            return dlbl
    return None


def _val(element, path: str) -> str | None:
    found = element.find(path)
    return None if found is None else found.get("val")


def _axis(cs, pos: str):
    for ax in cs.iter(f"{_C}catAx", f"{_C}valAx"):
        if _val(ax, f"{_C}axPos") == pos:
            return ax
    raise AssertionError(f"no axis at {pos}")


def _bar_chart(cs):
    return cs.find(f".//{_C}barChart")


def _check_01(chart):
    cs = chart._chartSpace
    [ser] = _sers(cs)
    assert _point_fill(ser, 0) == "FF9900"
    dlbl = _point_label(ser, 0)
    assert _text(dlbl.find(f"{_C}tx/{_C}rich")) == "最大 92"
    assert {r.get("b") for r in dlbl.findall(f"{_C}tx/{_C}rich//{_A}rPr")} == {"1"}
    assert _val(ser, f"{_C}dLbls/{_C}dLblPos") == "inEnd"
    assert _val(_axis(cs, "l"), f"{_C}tickLblPos") == "none"


def _check_02(chart):
    sers = _sers(chart._chartSpace)
    for ser, name in ((sers[1], "Product A"), (sers[3], "Product B")):
        dlbl = _point_label(ser, 7)
        assert _text(dlbl.find(f"{_C}tx/{_C}rich")) == name
        assert _val(dlbl, f"{_C}dLblPos") == "r"
        assert _val(ser, f"{_C}spPr/{_A}ln/{_A}prstDash") == "dash"
    for ser in (sers[0], sers[2]):
        assert _val(_point_label(ser, 4), f"{_C}dLblPos") == "t"
    assert chart._chartSpace.find(f".//{_C}legend") is None


def _check_04(chart):
    cs = chart._chartSpace
    [ser] = _sers(cs)
    explosion = {dpt.find(f"{_C}idx").get("val"): _val(dpt, f"{_C}explosion") for dpt in ser.findall(f"{_C}dPt")}
    assert explosion["0"] == "8"
    assert _point_fill(ser, 0) == "FF9900"
    assert _val(ser, f"{_C}dLbls/{_C}showCatName") == _val(ser, f"{_C}dLbls/{_C}showPercent") == "1"
    assert ser.find(f"{_C}dLbls/{_C}separator").text == "\n"
    from lxml import etree
    drawings = [etree.fromstring(rel.target_part.blob) for rel in chart.part.rels.values()
                if rel.reltype.endswith("/chartUserShapes")]
    boxes = [sp for d in drawings for sp in d.iter(f"{_CDR}sp")
             if sp.find(f"{_CDR}nvSpPr/{_CDR}cNvPr").get("name") == "sdpm-centerLabel"]
    assert len(boxes) == 1
    assert [_text(p) for p in boxes[0].iter(f"{_A}p")] == ["¥12.4B", "年間コスト"]


def _check_05(chart):
    # §13.1: the visitors-vs-ticket items
    cs = chart._chartSpace
    sers = _sers(cs)
    assert [_val(ser, f"{_C}marker/{_C}symbol") for ser in sers] == [
        "circle", "diamond", "triangle", "circle", "circle", "circle"]
    for ser in sers[3:]:
        assert _val(ser, f"{_C}marker/{_C}size") == "22"
        assert ser.find(f"{_C}marker/{_C}spPr/{_A}noFill") is not None
        assert _val(ser, f"{_C}dLbls/{_C}showSerName") == "1"
        assert _val(ser, f"{_C}dLbls/{_C}dLblPos") == "t"
    for ser, idx, name in ((sers[0], 3, "Shibuya"), (sers[2], 2, "Karuizawa")):
        dlbl = _point_label(ser, idx)
        assert _text(dlbl.find(f"{_C}tx/{_C}rich")) == name
        assert _val(dlbl, f"{_C}dLblPos") == "r"
    entries = cs.findall(f".//{_C}legend/{_C}legendEntry")
    assert [(_val(e, f"{_C}idx"), _val(e, f"{_C}delete")) for e in entries] == [("3", "1"), ("4", "1"), ("5", "1")]
    x, y = _axis(cs, "b"), _axis(cs, "l")
    assert _text(x.find(f"{_C}title")) == "Visitors per day"
    assert _text(y.find(f"{_C}title")) == "Ticket price (k JPY)"
    assert dict(y.find(f"{_C}title/{_C}tx/{_C}rich/{_A}bodyPr").attrib) == {"rot": "-5400000", "vert": "horz"}
    assert (_val(x, f"{_C}scaling/{_C}max"), _val(x, f"{_C}majorUnit")) == ("350.0", "50.0")
    assert (_val(y, f"{_C}scaling/{_C}max"), _val(y, f"{_C}majorUnit")) == ("8.0", "2.0")


def _check_06(chart):
    cs = chart._chartSpace
    assert _val(_bar_chart(cs), f"{_C}barDir") == "bar"
    [ser] = _sers(cs)
    assert _point_fill(ser, 3) == "FF9900"
    assert _val(_axis(cs, "b"), f"{_C}tickLblPos") == "none"
    assert _axis(cs, "l").find(f"{_C}spPr/{_A}ln/{_A}noFill") is not None


def _check_09(chart):
    cs = chart._chartSpace
    [ser] = _sers(cs)
    marker = ser.find(f"{_C}marker")
    assert _val(marker, f"{_C}spPr/{_A}solidFill/{_A}srgbClr") == "FFFFFF"
    assert marker.find(f"{_C}spPr/{_A}ln").get("w") == "25400"
    y = _axis(cs, "l")
    num_fmt = y.find(f"{_C}numFmt")
    assert num_fmt.get("formatCode") == '#,##0"万人"' and num_fmt.get("sourceLinked") == "0"
    assert _text(y.find(f"{_C}title")) == "来場者数"


def _check_10(chart):
    cs = chart._chartSpace
    bar = _bar_chart(cs)
    assert (_val(bar, f"{_C}barDir"), _val(bar, f"{_C}grouping")) == ("bar", "stacked")
    filler = _sers(cs)[0]
    assert _val(filler, f"{_C}spPr/{_A}solidFill/{_A}srgbClr/{_A}alpha") == "0"
    assert filler.find(f"{_C}spPr/{_A}ln/{_A}noFill") is not None
    [entry] = cs.findall(f".//{_C}legend/{_C}legendEntry")
    index = cm.legend_entry_index("barStackedHorizontal", 0, 6)
    assert index == 5
    assert (_val(entry, f"{_C}idx"), _val(entry, f"{_C}delete")) == (str(index), "1")


def _check_11(chart):
    cs = chart._chartSpace
    bar = _bar_chart(cs)
    assert (_val(bar, f"{_C}barDir"), _val(bar, f"{_C}grouping")) == ("col", "stacked")
    filler, change = _sers(cs)
    assert _val(filler, f"{_C}spPr/{_A}solidFill/{_A}srgbClr/{_A}alpha") == "0"
    assert filler.find(f"{_C}spPr/{_A}ln/{_A}noFill") is not None
    assert [_point_fill(change, i) for i in (0, 2, 4, 5)] == ["232F3E", "C62828", "C62828", "232F3E"]
    dlbls = change.find(f"{_C}dLbls")
    assert (_val(dlbls, f"{_C}showVal"), _val(dlbls, f"{_C}dLblPos")) == ("1", "ctr")
    assert dlbls.find(f"{_C}numFmt").get("formatCode") == '#,##0" 億円"'
    assert _text(_point_label(change, 2).find(f"{_C}tx/{_C}rich")) == "-30 億円"


_XML_CHECKS = {"01": _check_01, "02": _check_02, "04": _check_04, "05": _check_05, "06": _check_06,
               "09": _check_09, "10": _check_10, "11": _check_11}

NUMBERS = list(ev.NAMES)


def test_every_active_number_has_its_xml_check():
    assert {n for n in NUMBERS if ev.STAGES[n] in ACTIVE_STAGES} == set(_XML_CHECKS)


def test_every_number_has_its_fixture_pair_and_texts():
    files = {p.name for p in (ROOT / "tests" / "fixtures" / "chart_eval").iterdir()}
    assert files == {f"{ev.NAMES[n]}{ext}" for n in NUMBERS for ext in (".json", ".csv")}
    for table in (ev.STAGES, ev.INSTRUCTIONS, ev.CLAIMS, ev.MAIN_ITEMS):
        assert set(table) == set(NUMBERS)


@pytest.mark.parametrize("number", NUMBERS)
def test_it_lints_clean(number):
    _active(number)
    rules = [d["rule"] for d in lint([{"elements": [ev.fixture(number)]}])]
    assert [r for r in rules if r.startswith("chart-") or r == "invalid-color"] == []


@pytest.mark.parametrize("number", NUMBERS)
def test_the_built_xml_holds_its_main_fields(number, built):
    _active(number)
    chart, _, _ = built(number)
    _XML_CHECKS[number](chart)


@pytest.mark.parametrize("number", NUMBERS)
def test_the_effective_values_survive_two_round_trips(number, built):
    _active(number)
    _, first, second = built(number)
    expected = _effective(ev.fixture(number), "#FFFFFF", _TEXT)
    assert _effective(first, "#FFFFFF", _TEXT) == expected
    assert _effective(second, "#FFFFFF", _TEXT) == expected
    assert _strip(second) == _strip(first)


@pytest.mark.parametrize("number", NUMBERS)
def test_every_text_stands_out_from_what_is_behind_it(number):
    _active(number)
    report = ev.contrast_report(ev.fixture(number), _TEXT, ev.SLIDE_BACKGROUND)
    assert report
    assert [row for row in report if row["ok"] is not True] == []


@pytest.mark.parametrize("number", NUMBERS)
def test_it_uses_its_main_fields(number):
    _active(number)
    assert [path for path, used in ev.used_items(ev.fixture(number), number).items() if not used] == []


@pytest.mark.parametrize("number", NUMBERS)
def test_it_is_a_slide_of_the_check_deck(number):
    _active(number)
    slug = f"{ev.STAGES[number]}-eval-{ev.NAMES[number]}"
    slide = json.loads((_CHECK_DECK / "slides" / f"{slug}.json").read_text(encoding="utf-8"))
    assert slide["elements"][0] == ev.fixture(number)
    outline = (_CHECK_DECK / "specs" / "outline.md").read_text(encoding="utf-8")
    assert slug in re.findall(r"^- \[([a-z0-9-]+)\]", outline, re.M)


def test_used_items_reads_paths_values_and_lists():
    elem = {"stacked": True, "series": [{"values": [1, None], "opacity": 0.0,
                                         "pointOverrides": {"2": {"dataLabel": {"text": "x"}}}}]}
    assert ev._uses(elem, "series.values=null")
    assert ev._uses(elem, "series.opacity=0")
    assert ev._uses(elem, "series.pointOverrides.*.dataLabel.text")
    assert ev._uses(elem, "stacked=true")
    assert not ev._uses(elem, "stacked=1")
    assert not ev._uses(elem, "series.dataLabels")


def test_contrast_report_flags_a_light_label_on_a_light_fill():
    elem = {"type": "chart", "chartType": "bar", "categories": ["A"],
            "series": [{"name": "s", "color": "#C8CCD2", "values": [1],
                        "dataLabels": {"position": "center", "font": {"color": "#FFFFFF"}}}]}
    [row] = [r for r in ev.contrast_report(elem, _TEXT, "#FFFFFF") if "inside" in r["where"]]
    assert row["background"] == "#C8CCD2" and row["ok"] is False
