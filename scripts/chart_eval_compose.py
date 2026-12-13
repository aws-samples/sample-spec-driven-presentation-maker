# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Chart evaluation set: let a composer draw one chart natively, then check what it drew.

The evaluation set (``tests/fixtures/chart_eval/<NN>-<name>.json`` + ``.csv``) holds one
chart per number. ``prepare`` makes a fixed deck for one number under the local deck root
(``sdpm.api._get_output_base_dir()``): the bundled ``aws-light`` style on ``blank-light``,
the check deck's fonts and text colour, the number's data as ``attachments/eval-<NN>.csv``,
a brief and a one-slide outline. It prints the deck path and the two lines that start a
composer on it. ``check`` reads the slide the composer wrote and prints the chart count,
the hand-drawn elements over the chart, the chart lint rules, which of the number's main
fields it used, and the contrast of every text against what is behind it.

The constants and ``used_items`` / ``contrast_report`` are shared with
``tests/test_chart_eval_set.py``.

Run: uv run python scripts/chart_eval_compose.py prepare 1 --run 1
     uv run python scripts/chart_eval_compose.py check 1 --run 1
"""

import argparse
import csv
import json
import shlex
import shutil
import sys
from pathlib import Path

from sdpm import api
from sdpm.engine.schema import chart_model as cm
from sdpm.engine.schema.lint import lint

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures" / "chart_eval"
CHECK_DECK = ROOT / "tests" / "fixtures" / "chart-check"

#: Number → the stage that first draws it.
STAGES = {
    "01": "1b", "02": "1b", "03": "3", "04": "1b", "05": "1b", "06": "1b",
    "07": "3", "08": "2", "09": "1b", "10": "1b", "10b": "4", "11": "1b",
}

#: Number → the fixture name (``<NN>-<name>``).
NAMES = {
    "01": "01-emphasis-bar", "02": "02-direct-label-line", "03": "03-plan-actual-combo",
    "04": "04-composition-donut", "05": "05-group-scatter", "06": "06-ranking-bar",
    "07": "07-stacked-composition", "08": "08-target-line-bar", "09": "09-hollow-marker-line",
    "10": "10-diverging-bar", "10b": "10b-percent-bar", "11": "11-waterfall",
}

#: Number → the instruction the composer gets (the user's request).
INSTRUCTIONS = {
    "01": "店舗数を都市別に棒グラフで。東京が最大であることを強調。値は棒の中に",
    "02": "製品 A と B の月次売上の推移。凡例は使わず線の端に名前、最新の実績の値も示す。6 月以降は予測なので区別して",
    "03": "月次の売上実績を棒、計画を線で。達成率を右の軸に百分率で",
    "04": "年間コストの内訳をドーナツで。中央に合計、各区分に名前と割合。Compute を強調",
    "05": "来場者数と客単価を店舗ごとに。都市・郊外・地方を区別、各群の平均と外れ値 2 店を示す、両軸に単位",
    "06": "市場シェアを会社別に横棒で上位から。自社を強調、値は棒の右",
    "07": "売上を区分別の積み上げ縦棒で。各年の合計を棒の上に。小さい区分の数字は出さない",
    "08": "月次の受注件数を棒で。目標 120 件を線で示す",
    "09": "年間来場者数の推移。目盛りに単位（万人）、目盛り線は控えめに、縦軸に項目名",
    "10": "アンケート 3 問の回答分布を 5 段階で。『どちらでもない』の中央で左右に揃える",
    "10b": "アンケート 3 問の回答数を 5 段階の構成比で",
    "11": "営業利益の前期から当期への増減要因をウォーターフォールで。増加・減少・合計を色で分け、各棒に増減の値を示す",
}

#: Number → the slide's claim (one sentence written from the instruction and the data).
CLAIMS = {
    "01": "東京の店舗数は 92 店で、2 位の大阪の 74 店を大きく上回り都市別で最大",
    "02": "製品 A は 5 月の 21 から 8 月に 28 まで伸びる予測で、15 にとどまる製品 B との差が広がる",
    "03": "売上実績は 6 か月のうち 4 か月で計画を上回り、9 月は 170 百万円で達成率 103%",
    "04": "年間コスト 124 億円のうち Compute が 64.5 億円で、半分を超える 52% を占める",
    "05": "都市・郊外・地方の順に来場者数も客単価も下がり、Shibuya と Karuizawa はその傾向から外れる",
    "06": "自社のシェアは 17% で 3 位、首位の A 社の 31% とは 14 ポイントの差",
    "07": "売上は FY21 の 68 から FY24 の 106 に伸び、伸びの大半は Software と Services による",
    "08": "受注件数は 7 月と 8 月に目標の 120 件を超えたが、9 月は 118 件で下回った",
    "09": "年間来場者数は 2020 年の 640 万人から回復し、2024 年に 1,730 万人と 2019 年を上回った",
    "10": "3 問とも肯定が否定を上回り、Product は肯定が 69% と最も高い",
    "10b": "3 問とも肯定が否定を上回り、Product は肯定が 69 件と最も多い",
    "11": "売上増が原価増と為替影響を上回り、営業利益は前期の 120 億円から当期 140 億円に増えた",
}

#: Number → the main fields of §13.5 as JSON key paths. A path walks dict keys; a list
#: is walked through every item, ``*`` stands for every value of a dict
#: (``pointOverrides``), and ``=<JSON>`` asks for that value at the end of the path.
MAIN_ITEMS = {
    "01": ["series.pointOverrides.*.color", "series.pointOverrides.*.dataLabel.text",
           "series.pointOverrides.*.dataLabel.font.bold=true", "series.dataLabels.position=\"insideEnd\"",
           "series.dataLabels.font.color", "yAxis.tickLabels.position=\"none\""],
    "02": ["legend=false", "series.values=null", "series.dashStyle", "series.pointOverrides.*.dataLabel.text",
           "series.pointOverrides.*.dataLabel.position=\"right\"",
           "series.pointOverrides.*.dataLabel.position=\"above\"", "series.pointOverrides.*.dataLabel.font"],
    "03": ["series.chartType", "series.axis=\"y2\"", "y2Axis.tickLabels.numberFormat"],
    "04": ["centerLabel", "series.dataLabels.content=\"category\"", "series.dataLabels.content=\"percent\"",
           "series.dataLabels.separator", "series.line", "series.lineWidth", "series.pointOverrides.*.explosion",
           "series.pointOverrides.*.color"],
    "05": ["series.marker.shape", "series.marker.fill=\"none\"", "series.legend=false",
           "series.dataLabels.content=\"series\"", "series.pointOverrides.*.dataLabel.text", "xAxis.title",
           "yAxis.title", "xAxis.min", "yAxis.min", "style.font"],
    "06": ["horizontal=true", "series.pointOverrides.*.color", "series.pointOverrides.*.dataLabel.font",
           "xAxis.tickLabels.position=\"none\"", "yAxis.line=\"none\""],
    "07": ["series.pointOverrides.*.dataLabel=false", "series.chartType=\"line\"", "series.line=\"none\""],
    "08": ["referenceLines.label", "referenceLines.font", "referenceLines.dashStyle"],
    "09": ["marker.fill", "marker.lineWidth", "yAxis.tickLabels.numberFormat", "style.gridlineColor", "yAxis.title"],
    "10": ["horizontal=true", "stacked=true", "series.opacity=0", "series.line=\"none\"", "series.legend=false",
           "series.dataLabels=false", "xAxis.tickLabels.position=\"none\"", "series.dataLabels.font"],
    "10b": ["stacked=\"percent\""],
    "11": ["stacked=true", "series.opacity=0", "series.line=\"none\"", "series.legend=false",
           "series.dataLabels=false", "series.pointOverrides.*.color", "series.dataLabels.numberFormat",
           "series.pointOverrides.*.dataLabel.text"],
}

#: The slide background of the check deck's template (blank-light).
SLIDE_BACKGROUND = "#FFFFFF"

_HAND_DRAWN = ("shape", "textbox", "line", "freeform")


def number_of(value: str) -> str:
    """``"1"`` → ``"01"``; ``"10b"`` stays. Raises ``ValueError`` for a number not in the set."""
    number = value.zfill(2) if value.isdigit() else value
    if number not in NAMES:
        raise ValueError(f"unknown evaluation number {value!r}; one of {', '.join(NAMES)}")
    return number


def fixture(number: str) -> dict:
    """The number's chart element (``tests/fixtures/chart_eval/<NN>-<name>.json``)."""
    return json.loads((FIXTURES / f"{NAMES[number]}.json").read_text(encoding="utf-8"))


# --- Main fields --------------------------------------------------------------------


def _walk(value, keys: list[str]) -> list:
    if isinstance(value, list):
        return [found for item in value for found in _walk(item, keys)]
    if not keys:
        return [value]
    key, rest = keys[0], keys[1:]
    if not isinstance(value, dict):
        return []
    if key == "*":
        return [found for item in value.values() for found in _walk(item, rest)]
    if key not in value:
        return []
    return _walk(value[key], rest) if rest else _leaf(value[key])


def _leaf(value) -> list:
    return list(value) if isinstance(value, list) else [value]


def _same(value, target) -> bool:
    """JSON equality: ``0`` and ``0.0`` are the same number, ``false`` is not ``0``."""
    if isinstance(target, bool) or isinstance(value, bool) or target is None or value is None:
        return value is target
    if isinstance(target, (int, float)):
        return isinstance(value, (int, float)) and value == target
    return value == target


def _uses(elem: dict, path: str) -> bool:
    path, sep, wanted = path.partition("=")
    found = _walk(elem, path.split("."))
    if not sep:
        return bool(found)
    target = json.loads(wanted)
    return any(_same(v, target) for v in found)


def used_items(elem: dict, number: str) -> dict[str, bool]:
    """Each main field path of ``number`` → whether the chart ``elem`` uses it."""
    return {path: _uses(elem, path) for path in MAIN_ITEMS[number]}


# --- Contrast -----------------------------------------------------------------------


def _luminance(hex_color: str) -> float:
    def channel(c: int) -> float:
        c = c / 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    h = hex_color.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
    return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b)


def contrast_ratio(a: str, b: str) -> float:
    """The WCAG 2.x contrast ratio of two ``#RRGGBB`` colours."""
    light, dark = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (light + 0.05) / (dark + 0.05)


def _blend(fill: str, background: str, opacity: float) -> str:
    f, b = fill.lstrip("#"), background.lstrip("#")
    return "#" + "".join(
        f"{round(int(f[i:i + 2], 16) * opacity + int(b[i:i + 2], 16) * (1 - opacity)):02X}" for i in (0, 2, 4))


def _opacity(*levels) -> float:
    return next((float(lv["opacity"]) for lv in levels if isinstance(lv, dict) and cm.is_opacity(lv.get("opacity"))),
                1.0)


def _legend_shown(elem: dict, kind: str) -> bool:
    series = elem.get("series") or []
    if kind in ("bar", "barHorizontal", "barStacked", "barStackedHorizontal") and len(series) <= 1:
        return elem.get("legend", False) is True
    return elem.get("legend", True) is not False


def _inside(kind: str, position) -> bool:
    """Whether a data label at ``position`` sits on its bar, slice or area fill."""
    if kind in ("bar", "barHorizontal"):
        return position in ("center", "insideEnd", "insideBase")
    if kind in ("barStacked", "barStackedHorizontal"):
        return position in (None, "center", "insideEnd", "insideBase")
    if kind == "pie":
        return position in (None, "center", "insideEnd")
    return kind in ("donut", "area")


def contrast_report(elem: dict, text_hex: str, background_hex: str) -> list[dict]:
    """The WCAG 2.x contrast of every text of the chart ``elem`` against what is behind it.

    Each text's colour, size and bold are the builder's (``default_text`` with the deck
    text colour ``text_hex``, then ``resolve_text``). A data label on its bar (center,
    insideEnd, insideBase; a stacked bar's default too), on its pie slice (the default,
    center, insideEnd), on a donut slice or on an area is checked against that fill (the
    point's ``color``, else the series', blended with the background by its opacity);
    every other text against the chart background (``style.chartArea.fill``, else
    ``background_hex``). A fill the JSON leaves to the theme palette is reported with
    ``ok: None``. The ratio must be 4.5:1, or 3:1 at 18 pt and above or 14 pt bold and above.
    """
    kind = cm.chart_kind(elem) or "bar"
    area = (elem.get("style") or {}).get("chartArea") if isinstance(elem.get("style"), dict) else None
    fill = area.get("fill") if isinstance(area, dict) else None
    background = fill.upper() if cm.is_hex_color(fill) else background_hex.upper()
    report: list[dict] = []

    def add(where: str, place: str, behind: str | None, **at):
        font = {**cm.default_text(place, elem, text_hex, background, None), **cm.resolve_text(place, elem, **at)}
        color = (font.get("color") or text_hex).upper()
        size = font.get("size", 10)
        bold = font.get("bold") is True
        need = 3.0 if size >= 18 or (size >= 14 and bold) else 4.5
        ratio = None if behind is None else round(contrast_ratio(color, behind), 2)
        report.append({"where": where, "color": color, "background": behind, "size": size, "bold": bold,
                       "ratio": ratio, "need": need, "ok": None if ratio is None else ratio >= need})

    if isinstance(elem.get("title"), str) and elem["title"]:
        add("title", "title", background)
    if kind not in ("pie", "donut"):
        for axis in ("xAxis", "yAxis"):
            spec = elem.get(axis) if isinstance(elem.get(axis), dict) else {}
            ticks = spec.get("tickLabels") if isinstance(spec.get("tickLabels"), dict) else {}
            if ticks.get("position") != "none":
                add(f"{axis} tick labels", "tickLabels", background, axis=axis)
            if cm.applies(f"{axis}.title", kind) and isinstance(spec.get("title"), str) and spec["title"]:
                add(f"{axis} title", "axisTitle", background, axis=axis)
    if _legend_shown(elem, kind):
        add("legend", "legend", background)
    if kind == "donut":
        for line, _text in cm.center_label_lines(elem):
            add(f"centerLabel[{line}]", "centerLabel", background, line=line)
    for i, series in enumerate(elem.get("series") or []):
        if not isinstance(series, dict):
            continue
        overrides = series.get("pointOverrides") if isinstance(series.get("pointOverrides"), dict) else {}
        data = series.get("points") if kind == "scatter" else series.get("values")
        for k, value in enumerate(data if isinstance(data, list) else []):
            if value is None:
                continue
            override = overrides.get(str(k))
            override = override if isinstance(override, dict) else None
            labels = cm.resolve_data_labels(elem, series, override)
            if labels is None:
                continue
            where = f"series[{i}] {series.get('name')!r} point {k}"
            behind = background
            series_kind = "line" if series.get("chartType") == "line" else kind
            if _inside(series_kind, labels.get("position")):
                gradient = override is not None and "gradient" in override
                color = (override or {}).get("color") if cm.is_hex_color((override or {}).get("color")) else None
                color = color or (series.get("color") if cm.is_hex_color(series.get("color")) else None)
                behind = None if gradient or color is None else _blend(color.upper(), background,
                                                                       _opacity(override, series))
                where += " (inside)"
            add(where, "dataLabels", behind, series=i, point=k)
    return report


def contrast_failures(report: list[dict]) -> list[dict]:
    return [row for row in report if row["ok"] is False]


# --- Deck ---------------------------------------------------------------------------


def deck_dir(number: str, run: int) -> Path:
    return api._get_output_base_dir() / f"chart-eval-{number}-{run}"


def _check_deck_settings() -> dict:
    settings = json.loads((CHECK_DECK / "deck.json").read_text(encoding="utf-8"))
    return {k: settings[k] for k in ("fonts", "defaultTextColor", "language")}


def _csv_summary(path: Path) -> tuple[list[str], int]:
    with path.open(encoding="utf-8", newline="") as f:
        rows = list(csv.reader(f))
    return rows[0], len(rows) - 1


def prepare(number: str, run: int) -> Path:
    deck = deck_dir(number, run)
    if deck.exists() and any(deck.iterdir()):
        raise SystemExit(f"error: {deck} already exists and is not empty; use another --run")
    result = api.init(f"chart-eval-{number}-{run}", output_dir=deck)
    deck = Path(result["output_dir"]).resolve()
    styled = api.apply_style(deck, "aws-light", "blank-light")
    if "error" in styled:
        raise SystemExit(f"error: apply_style: {styled['error']}")
    deck_json = deck / "deck.json"
    settings = json.loads(deck_json.read_text(encoding="utf-8"))
    settings.update(_check_deck_settings())
    deck_json.write_text(json.dumps(settings, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    source = FIXTURES / f"{NAMES[number]}.csv"
    attachment = f"attachments/eval-{number}.csv"
    (deck / "attachments").mkdir(exist_ok=True)
    shutil.copyfile(source, deck / attachment)
    header, rows = _csv_summary(source)
    claim, instruction = CLAIMS[number], INSTRUCTIONS[number]
    (deck / "specs" / "brief.md").write_text(
        "# Brief\n\n"
        "## Audience\n\n社内の部長会。\n\n"
        f"## Message\n\n{claim}。\n\n"
        f"## Request\n\n利用者の依頼: 「{instruction}」\n\n"
        "## Sources\n\n"
        f"- `{attachment}` — このグラフの元データ（CSV、{rows} 行。列は {'・'.join(header)}）。"
        "スライド `chart` が使う。\n",
        encoding="utf-8")
    (deck / "specs" / "outline.md").write_text(
        f"# 評価 {number}\n\n"
        "評価セットの 1 枚。主張を 1 つのグラフで示す。\n\n"
        f"- [chart] {claim}\n"
        f"  - body: {claim}。そう言える数値の関係は `{attachment}` の表のとおり。\n"
        f"  - visual: {instruction}\n"
        f"  - evidence: `{attachment}`（全行）\n",
        encoding="utf-8")
    return deck


def compose_lines(deck: Path) -> list[str]:
    """The two shell lines that start the composer on ``deck``, quoted for a POSIX shell."""
    prompt = (f'You are a composer. Call start_composing(deck_id="{deck}", assigned_slugs=["chart"], '
              'mode="pptx") and follow the workflow it returns.')
    return [f"cd {shlex.quote(str(deck))}",
            "kiro-cli chat --agent sdpm-dev --no-interactive --trust-workspace --trust-tools=@sdpm "
            f"{shlex.quote(prompt)}"]


def _box(elem: dict) -> tuple[float, float, float, float] | None:
    if all(isinstance(elem.get(k), (int, float)) for k in ("x", "y", "width", "height")):
        return elem["x"], elem["y"], elem["x"] + elem["width"], elem["y"] + elem["height"]
    if all(isinstance(elem.get(k), (int, float)) for k in ("x1", "y1", "x2", "y2")):
        return (min(elem["x1"], elem["x2"]), min(elem["y1"], elem["y2"]),
                max(elem["x1"], elem["x2"]), max(elem["y1"], elem["y2"]))
    points = elem.get("points")
    if isinstance(points, list) and points:
        xy = [(p[0], p[1]) if isinstance(p, list) else (p.get("x"), p.get("y")) for p in points]
        xy = [(x, y) for x, y in xy if isinstance(x, (int, float)) and isinstance(y, (int, float))]
        if xy:
            return min(x for x, _ in xy), min(y for _, y in xy), max(x for x, _ in xy), max(y for _, y in xy)
    return None


def _overlaps(a, b) -> bool:
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def _flat(elements: list) -> list[dict]:
    out = []
    for e in elements:
        if isinstance(e, dict):
            out.append(e)
            if e.get("type") == "group" and isinstance(e.get("elements"), list):
                out.extend(_flat(e["elements"]))
    return out


def check(number: str, run: int) -> int:
    deck = deck_dir(number, run)
    slide_path = deck / "slides" / "chart.json"
    if not slide_path.is_file():
        raise SystemExit(f"error: {slide_path} not found")
    slide = json.loads(slide_path.read_text(encoding="utf-8"))
    settings = json.loads((deck / "deck.json").read_text(encoding="utf-8"))
    text_hex = settings.get("defaultTextColor") or "#232F3E"
    background = slide.get("background") if cm.is_hex_color(slide.get("background")) else SLIDE_BACKGROUND
    elements = _flat(slide.get("elements") or [])
    charts = [e for e in elements if e.get("type") == "chart"]
    print(f"deck: {deck}")
    print(f"charts: {len(charts)}")
    for ci, chart in enumerate(charts):
        box = _box(chart)
        over = [e for e in elements if e.get("type") in _HAND_DRAWN and box and _box(e) and _overlaps(box, _box(e))]
        print(f"\nchart {ci}: hand-drawn elements over it: {len(over)}"
              + "".join(f"\n  - {e.get('type')} {_box(e)}" for e in over))
        rules = [d for d in lint([{"elements": [chart]}])
                 if d["rule"].startswith("chart-") or d["rule"] == "invalid-color"]
        print(f"lint (chart-*, invalid-color): {len(rules)}"
              + "".join(f"\n  - {d['rule']}: {d.get('message', '')}" for d in rules))
        used = used_items(chart, number)
        print("main fields: used " + str(sum(used.values())) + f" of {len(used)}")
        for path, ok in used.items():
            print(f"  {'used   ' if ok else 'missing'} {path}")
        report = contrast_report(chart, text_hex, background)
        print(f"contrast: {len(contrast_failures(report))} below the threshold")
        for row in report:
            mark = "unknown" if row["ok"] is None else ("ok" if row["ok"] else "FAIL")
            ratio = "-" if row["ratio"] is None else f"{row['ratio']:.2f}"
            print(f"  {mark:7} {row['where']}: {row['color']} on {row['background']} "
                  f"{row['size']}pt{' bold' if row['bold'] else ''} {ratio} (needs {row['need']})")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    for name, text in (("prepare", "make the deck for one number"), ("check", "check the slide a composer wrote")):
        p = sub.add_parser(name, help=text)
        p.add_argument("number", help=f"evaluation number ({', '.join(NAMES)}; 1 = 01)")
        p.add_argument("--run", type=int, required=True, help="run number (one deck per run)")
    args = parser.parse_args(argv)
    try:
        number = number_of(args.number)
    except ValueError as e:
        parser.error(str(e))
    if args.command == "prepare":
        deck = prepare(number, args.run)
        print(deck)
        print()
        print("\n".join(compose_lines(deck)))
        return 0
    return check(number, args.run)


if __name__ == "__main__":
    sys.exit(main())
