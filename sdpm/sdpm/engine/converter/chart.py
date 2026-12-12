# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Chart extraction."""
import math

from pptx.enum.chart import XL_CHART_TYPE, XL_TICK_MARK

from sdpm.engine.builder.elements.chart_axes import axes_by_position, default_gridlines, kind_axis_roles
from sdpm.engine.schema.chart import chart_fingerprint
from sdpm.engine.schema.chart_model import (
    DATA_LABEL_CONTENT,
    LABEL_POSITION_TO_OOXML,
    LABEL_POSITIONS,
    MARKER_SHAPES,
    applies,
    chart_kind,
    dash_from_ooxml,
    default_label_content,
    default_label_format,
    is_line_width,
    is_marker_size,
    legend_entry_index,
)

from .constants import _base_element, _hex
from .color import _resolve_scheme_color
from .xml_helpers import _extract_fill_from_xml

_NS = {'c': 'http://schemas.openxmlformats.org/drawingml/2006/chart',
       'a': 'http://schemas.openxmlformats.org/drawingml/2006/main'}

# Keys hoisted from every series to the chart (§6.1). lineWidth and dashStyle are
# the default of a line or radar line only, so other kinds keep them per series.
_HOISTED = ("dataLabels", "marker", "lineWidth", "dashStyle")
_LINE_ONLY = ("lineWidth", "dashStyle")
_MISSING = object()

def _xy_values(ser_el, tag_name: str) -> dict[int, float | int]:
    """The numbers of a scatter series' ``c:xVal`` or ``c:yVal``, keyed by ``c:pt`` idx.

    A cache lists only the points that hold a value, so a blank cell leaves a gap in
    the idx sequence rather than an empty ``c:pt``.
    """
    ns_num = {'c': 'http://schemas.openxmlformats.org/drawingml/2006/chart'}
    val_el = ser_el.find(f'c:{tag_name}', ns_num)
    if val_el is None:
        return {}
    values: dict[int, float | int] = {}
    for pt in val_el.findall('.//c:pt', ns_num):
        v_el = pt.find('c:v', ns_num)
        idx_attr = pt.get('idx')
        if v_el is None or v_el.text is None or idx_attr is None:
            continue
        try:
            raw = float(v_el.text)
            idx = int(idx_attr)
        except ValueError:
            continue
        if not math.isfinite(raw):
            continue
        values[idx] = int(raw) if raw.is_integer() else raw
    return values


def _on(el) -> bool:
    """A CT_Boolean child that is present and true (``val`` defaults to true)."""
    return el is not None and el.get('val', '1') in ('1', 'true')


def _content_applies(content: str, kind: str) -> bool:
    path = f"dataLabels.content.{content}"
    return path not in _CONTENT_PATHS or applies(path, kind)


_CONTENT_PATHS = ("dataLabels.content.percent", "dataLabels.content.category")
_SHOW_TAGS = dict(zip(DATA_LABEL_CONTENT, ("showVal", "showCatName", "showSerName", "showPercent")))
_OOXML_TO_POSITION = {ooxml: name for name, ooxml in LABEL_POSITION_TO_OOXML.items()}
_MARKER_KINDS = ("line", "radar", "scatter")
_MARKER_DEFAULTS = {"shape": "circle", "size": 8, "lineWidth": 1.5}


def _rich_text(rich) -> str:
    """The text of a ``c:rich``: its paragraphs joined with ``\n`` (read with lxml, nothing is added)."""
    return "\n".join("".join(t.text or "" for t in p.iter(f"{{{_NS['a']}}}t"))
                      for p in rich.findall('a:p', _NS))


def _read_label(el, kind: str) -> dict | None:
    """The whole label a ``c:dLbls`` or ``c:dLbl`` shows, or ``None`` when it shows none.

    ``c:delete``, or no text and no ``show*`` on, is no label. A ``c:tx/c:rich`` gives
    ``text`` (``content`` and ``numberFormat`` are then not read); otherwise ``show*``
    give ``content`` (values that do not apply to the kind are not read) and a
    ``c:numFmt`` not linked to the source ``numberFormat``. ``c:dLblPos`` gives
    ``position`` when the kind takes it.
    """
    if el is None or _on(el.find('c:delete', _NS)):
        return None
    label: dict = {}
    rich = el.find('c:tx/c:rich', _NS)
    text = _rich_text(rich) if rich is not None else ""
    if text:
        label["text"] = text
    else:
        content = [c for c in DATA_LABEL_CONTENT
                   if _on(el.find(f'c:{_SHOW_TAGS[c]}', _NS)) and _content_applies(c, kind)]
        if not content:
            return None
        label["content"] = content
        num_fmt = el.find('c:numFmt', _NS)
        if num_fmt is not None and num_fmt.get('sourceLinked') == '0' and num_fmt.get('formatCode'):
            label["numberFormat"] = num_fmt.get('formatCode')
    pos = el.find('c:dLblPos', _NS)
    position = _OOXML_TO_POSITION.get(pos.get('val')) if pos is not None else None
    if position in LABEL_POSITIONS[kind]:
        label["position"] = position
    return label


def _label_json(label: dict, kind: str):
    """A read label as JSON: the keys that differ from the kind's defaults, or ``True``."""
    out = {}
    content = label.get("content")
    if content is not None and content != default_label_content(kind):
        out["content"] = content
    number_format = label.get("numberFormat")
    if number_format and number_format != default_label_format(content or default_label_content(kind)):
        out["numberFormat"] = number_format
    for key in ("position", "text"):
        if key in label:
            out[key] = label[key]
    return out or True


def _series_label_el(ser_el, plot_el):
    """The ``c:dLbls`` that labels a series: its own, else the chart's (other software)."""
    dlbls = ser_el.find('c:dLbls', _NS)
    if dlbls is None and plot_el is not None:
        dlbls = plot_el.find('c:dLbls', _NS)
    return dlbls


def _read_data_labels(dlbls, kind: str):
    """A series' ``dataLabels`` from its effective ``c:dLbls``: ``None``, ``True`` or an object.

    ``c:delete`` or no ``show*`` on means no labels. ``content`` and a
    ``numberFormat`` that is not linked to the source are kept only where they
    differ from the kind's defaults; with nothing left the labels are ``True``.
    ``content`` values that do not apply to the kind are not read (a scatter
    chart's ``showCatName``).
    """
    label = _read_label(dlbls, kind)
    if label is None or "text" in label:
        return None
    return _label_json(label, kind)


def _solid_color(parent, theme_colors=None, color_mapping=None) -> str | None:
    """The colour of ``parent``'s ``a:solidFill`` child (``#RRGGBB``), or ``None``."""
    if parent is None:
        return None
    sf = parent.find('a:solidFill', _NS)
    if sf is None:
        return None
    srgb = sf.find('a:srgbClr', _NS)
    if srgb is not None:
        return _hex(srgb)
    scheme = sf.find('a:schemeClr', _NS)
    if scheme is not None:
        return _resolve_scheme_color(scheme.get('val'), theme_colors, color_mapping)
    return None


def _marker_raw(mk, theme_colors=None, color_mapping=None) -> dict:
    """What a ``c:marker`` writes: ``symbol``, ``size``, ``lineWidth``, ``outline`` and ``fill``.

    A key is absent when the element does not write it; ``fill`` is ``"none"`` for
    ``a:noFill``, else a colour.
    """
    raw: dict = {}
    if mk is None:
        return raw
    symbol = mk.find('c:symbol', _NS)
    if symbol is not None and symbol.get('val'):
        raw["symbol"] = symbol.get('val')
    size_el = mk.find('c:size', _NS)
    try:
        size = int(size_el.get('val')) if size_el is not None else None
    except (TypeError, ValueError):
        size = None
    if is_marker_size(size):
        raw["size"] = size
    sp_pr = mk.find('c:spPr', _NS)
    if sp_pr is None:
        return raw
    ln = sp_pr.find('a:ln', _NS)
    if ln is not None:
        width = _width_pt(ln)
        if width is not None:
            raw["lineWidth"] = width
        outline = _solid_color(ln, theme_colors, color_mapping)
        if outline:
            raw["outline"] = outline
    if sp_pr.find('a:noFill', _NS) is not None:
        raw["fill"] = "none"
    else:
        fill = _solid_color(sp_pr, theme_colors, color_mapping)
        if fill:
            raw["fill"] = fill
    return raw


def _width_pt(ln) -> float | int | None:
    """An ``a:ln@w`` in points (whole or 2 decimals), or ``None``."""
    try:
        width = int(ln.get('w')) / 12700 if ln.get('w') is not None else None
    except ValueError:
        return None
    if width is None:
        return None
    width = int(width) if width.is_integer() else round(width, 2)
    return width if is_line_width(width) else None


def _read_marker(raw: dict) -> dict:
    """A series' ``marker`` keys that differ from circle / 8 / 1.5 pt / the border colour.

    A ``c:symbol`` outside ``MARKER_SHAPES`` (``auto``, ``picture``) leaves the shape
    unread. The fill is ``"none"`` for ``a:noFill`` and a colour only when it differs
    from the marker's border (the inverse of the builder's colour rule).
    """
    marker: dict = {}
    if raw.get("symbol") in MARKER_SHAPES and raw["symbol"] != "circle":
        marker["shape"] = raw["symbol"]
    for key in ("size", "lineWidth"):
        if key in raw and raw[key] != _MARKER_DEFAULTS[key]:
            marker[key] = raw[key]
    fill = raw.get("fill")
    if fill == "none" or (fill is not None and fill != raw.get("outline")):
        marker["fill"] = fill
    return marker


def _read_line(ser_el, s: dict) -> None:
    """A line or radar series' ``lineWidth`` (≠ 2.5 pt) and ``dashStyle`` (≠ solid)."""
    ln = ser_el.find('c:spPr/a:ln', _NS)
    if ln is None:
        return
    width = _width_pt(ln)
    if width is not None and width != 2.5:
        s["lineWidth"] = width
    dash = ln.find('a:prstDash', _NS)
    name = dash_from_ooxml(dash.get('val')) if dash is not None else None
    if name and name != "solid":
        s["dashStyle"] = name


def _read_axes(chart, kind: str) -> dict:
    """``xAxis`` / ``yAxis`` read through the builder's ``axes_by_position``.

    ``title`` is the axis title's text (radar has none). Numeric axes give ``min`` /
    ``max`` / ``majorUnit``; ``gridlines`` is written only
    when it differs from the axis' default; ``line: "none"`` and ``tickMark: "none"``
    on both axes (radar ``xAxis`` reads neither gridlines nor line). An empty axis is omitted.
    """
    roles = kind_axis_roles(kind)
    if not roles:
        return {}
    result = {}
    for name, axis in axes_by_position(chart).items():
        info = {}
        if applies(f"{name}.title", kind):
            try:
                rich = axis._element.find('c:title/c:tx/c:rich', _NS)
                title = _rich_text(rich) if rich is not None else ""
                if title:
                    info["title"] = title
            except Exception:
                pass
        try:
            if roles[name] == "value" and applies(f"{name}.min", kind):
                if axis.minimum_scale is not None:
                    info["min"] = axis.minimum_scale
                if axis.maximum_scale is not None:
                    info["max"] = axis.maximum_scale
                if getattr(axis, "major_unit", None) is not None:
                    info["majorUnit"] = axis.major_unit
        except Exception:
            pass
        if applies(f"{name}.gridlines", kind):
            try:
                gridlines = axis.has_major_gridlines
                if gridlines != default_gridlines(kind, name):
                    info["gridlines"] = gridlines
            except Exception:
                pass
        if applies(f"{name}.line", kind):
            ln = axis._element.find('c:spPr/a:ln', _NS)
            if ln is not None and ln.find('a:noFill', _NS) is not None:
                info["line"] = "none"
        try:
            if axis.major_tick_mark == XL_TICK_MARK.NONE:
                info["tickMark"] = "none"
        except Exception:
            pass
        if info:
            result[name] = info
    return {name: result[name] for name in ("xAxis", "yAxis") if name in result}


def _point_fills(ser_el, kind: str, theme_colors, color_mapping) -> dict:
    """Bar, pie and donut point colours and gradients from a series' ``c:dPt/c:spPr``.

    A point with no fill or ``a:noFill`` is skipped, opacity is not read.
    """
    overrides = {}
    for dpt in ser_el.findall('c:dPt', _NS):
        index = _idx(dpt)
        if index is None:
            continue
        fill = _extract_fill_from_xml(dpt.find('c:spPr', _NS), theme_colors, color_mapping)
        gradient = fill.get("gradient")
        if isinstance(gradient, dict) and len(gradient.get("stops", [])) >= 2 and applies("point.gradient", kind):
            overrides[index] = {"gradient": gradient}
        elif fill.get("fill") not in (None, "none") and applies("point.color", kind):
            overrides[index] = {"color": fill["fill"]}
    return overrides


def _idx(el) -> int | None:
    idx_el = el.find('c:idx', _NS)
    try:
        return int(idx_el.get('val'))
    except (AttributeError, TypeError, ValueError):
        return None


def _point_markers(ser_el, s: dict, theme_colors, color_mapping) -> dict:
    """Line, radar and scatter point ``color`` / ``marker`` from a series' ``c:dPt/c:marker``.

    The inverse of the builder's marker colour rule: the border colour is the
    point's ``color`` when it differs from the series ``color``; the fill is the
    point's ``marker.fill`` when it differs from what the point inherits (the
    series' ``marker.fill``, else the point's border colour). Shape, size and border
    width are written where they differ from the series. A point whose marker
    shape resolves to ``none`` gives only ``marker: {"shape": "none"}`` (when its
    series draws markers): it draws no colour, fill or size.
    """
    series_marker = s.get("marker", {})
    series_shape = series_marker.get("shape", "circle")
    series_color = s.get("color")
    overrides = {}
    for dpt in ser_el.findall('c:dPt', _NS):
        index = _idx(dpt)
        mk = dpt.find('c:marker', _NS)
        if index is None or mk is None:
            continue
        raw = _marker_raw(mk, theme_colors, color_mapping)
        symbol = raw.get("symbol")
        shape = series_shape if symbol is None else (symbol if symbol in MARKER_SHAPES else None)
        if shape == "none":
            if series_shape != "none":
                overrides[index] = {"marker": {"shape": "none"}}
            continue
        override: dict = {}
        outline = raw.get("outline")
        if outline and outline != series_color:
            override["color"] = outline
        marker: dict = {}
        if shape is not None and shape != series_shape:
            marker["shape"] = shape
        for key in ("size", "lineWidth"):
            if key in raw and raw[key] != series_marker.get(key, _MARKER_DEFAULTS[key]):
                marker[key] = raw[key]
        inherited = series_marker.get("fill", outline or series_color)
        if "fill" in raw and raw["fill"] != inherited:
            marker["fill"] = raw["fill"]
        if marker:
            override["marker"] = marker
        if override:
            overrides[index] = override
    return overrides


def _point_labels(ser_el, plot_el, kind: str) -> dict:
    """Point ``dataLabel`` values from a series' ``c:dLbls/c:dLbl`` (§6.3).

    Series labels on, point off → ``false``. Series off, point on → the keys that
    differ from the kind's defaults, or ``true``. Both on → the keys that differ
    from the series' label (none: nothing is written). Both off → nothing.
    """
    series_label = _read_label(_series_label_el(ser_el, plot_el), kind)
    dlbls = ser_el.find('c:dLbls', _NS)
    labels = {}
    for dlbl in dlbls.findall('c:dLbl', _NS) if dlbls is not None else []:
        index = _idx(dlbl)
        if index is None:
            continue
        label = _read_label(dlbl, kind)
        if label is None:
            if series_label is not None:
                labels[index] = False
        elif series_label is None:
            labels[index] = _label_json(label, kind)
        else:
            differs = {k: v for k, v in label.items() if series_label.get(k) != v}
            if differs:
                labels[index] = differs
    return labels


def _read_point_overrides(ser_el, plot_el, kind: str, s: dict, theme_colors, color_mapping,
                          index_map: dict | None = None) -> dict:
    """A series' ``pointOverrides``: fills (bar kinds, pie, donut), markers (line, radar,
    scatter) and data labels (every kind). Each is read in its own ``try``.

    ``index_map`` maps a scatter chart's ``c:pt idx`` to the JSON index of its point;
    an index outside it is dropped.
    """
    overrides: dict[int, dict] = {}
    try:
        found: dict = {}
        if kind in _MARKER_KINDS:
            found = _point_markers(ser_el, s, theme_colors, color_mapping)
        elif applies("point.color", kind) or applies("point.gradient", kind):
            found = _point_fills(ser_el, kind, theme_colors, color_mapping)
        for index, override in found.items():
            overrides.setdefault(index, {}).update(override)
    except Exception:
        pass
    if applies("point.dataLabel", kind):
        try:
            for index, label in _point_labels(ser_el, plot_el, kind).items():
                overrides.setdefault(index, {})["dataLabel"] = label
        except Exception:
            pass
    if index_map is not None:
        overrides = {index_map[i]: o for i, o in overrides.items() if i in index_map}
    return {str(i): overrides[i] for i in sorted(overrides) if overrides[i]}


def _read_legend_entries(chart, kind: str, series_list: list) -> None:
    """``legend: false`` on each series whose legend entry ``c:legendEntry/c:delete`` removes.

    The entry index maps back to the series with ``legend_entry_index`` (its own inverse).
    """
    legend = chart._chartSpace.find('.//c:legend', _NS)
    if legend is None:
        return
    count = len(series_list)
    for entry in legend.findall('c:legendEntry', _NS):
        index = _idx(entry)
        if index is None or not _on(entry.find('c:delete', _NS)) or not 0 <= index < count:
            continue
        series_list[legend_entry_index(kind, index, count)]["legend"] = False


def hoist_series_defaults(elem: dict) -> dict:
    """Put the per-series ``dataLabels`` / ``marker`` / ``lineWidth`` / ``dashStyle`` on the chart.

    A value every series has the same is written once at the chart level and
    removed from the series; a value the series do not share stays on each series.
    ``marker`` is compared key by key: the keys every series shares move to the
    chart, the rest stay. ``lineWidth`` and ``dashStyle`` are hoisted only on line
    and radar: on other kinds the chart value is not a series' border, so a series
    keeps its own. Mutates and returns ``elem``.
    """
    series = [s for s in elem.get("series", []) if isinstance(s, dict)]
    if not series:
        return elem
    kind = chart_kind(elem)
    for key in _HOISTED:
        if key in _LINE_ONLY and kind not in ("line", "radar"):
            continue
        values = [s.get(key, _MISSING) for s in series]
        if key == "marker":
            markers = [v if isinstance(v, dict) else {} for v in values]
            shared = {}
            for mk in dict.fromkeys(k for m in markers for k in m):
                found = [m.get(mk, _MISSING) for m in markers]
                if found[0] is not _MISSING and all(v == found[0] for v in found):
                    shared[mk] = found[0]
            if shared:
                elem["marker"] = shared
                for s, m in zip(series, markers):
                    rest = {k: v for k, v in m.items() if k not in shared}
                    if rest:
                        s["marker"] = rest
                    else:
                        s.pop("marker", None)
        elif values[0] is not _MISSING and all(v == values[0] for v in values):
            elem[key] = values[0]
            for s in series:
                s.pop(key, None)
    return elem


def extract_chart_element(shape, theme_colors=None, color_mapping=None):
    """Extract chart element from a GraphicFrame containing a chart."""
    chart = shape.chart
    elem = _base_element(shape, "chart")

    # Map chart type
    ct = chart.chart_type
    type_map = {
        XL_CHART_TYPE.COLUMN_CLUSTERED: ("bar", False, False),
        XL_CHART_TYPE.COLUMN_STACKED: ("bar", True, False),
        XL_CHART_TYPE.BAR_CLUSTERED: ("bar", False, True),
        XL_CHART_TYPE.BAR_STACKED: ("bar", True, True),
        XL_CHART_TYPE.LINE: ("line", False, False),
        XL_CHART_TYPE.LINE_MARKERS: ("line", False, False),
        XL_CHART_TYPE.PIE: ("pie", False, False),
        XL_CHART_TYPE.DOUGHNUT: ("donut", False, False),
        XL_CHART_TYPE.RADAR: ("radar", False, False),
        XL_CHART_TYPE.RADAR_MARKERS: ("radar", False, False),
        XL_CHART_TYPE.AREA: ("area", False, False),
        XL_CHART_TYPE.AREA_STACKED: ("area", True, False),
        XL_CHART_TYPE.XY_SCATTER: ("scatter", False, False),
    }
    chart_type, stacked, horizontal = type_map.get(ct, ("bar", False, False))
    # The builder can make this chart again from its JSON only when chartType
    # describes it: one plot of a mapped type. Anything else (filled radar,
    # 100% stacked, combo charts…) is read as a bar chart and only _chartXml keeps it.
    rebuildable = ct in type_map and len(chart.plots) == 1
    elem["chartType"] = chart_type
    if stacked:
        elem["stacked"] = True
    if horizontal:
        elem["horizontal"] = True
    kind = chart_kind(elem)
    if chart_type == "line":
        # c:smooth with no val attribute means true (CT_Boolean default)
        for sm in chart._chartSpace.findall('.//c:lineChart/c:ser/c:smooth', _NS):
            if sm.get('val', '1') in ('1', 'true'):
                elem["smooth"] = True
                break

    # Title
    if chart.has_title:
        try:
            elem["title"] = chart.chart_title.text_frame.text
            # Title font colour and size, if explicit
            from pptx.oxml.ns import qn as _qn
            para = chart.chart_title.text_frame.paragraphs[0]
            runs = para.runs
            rPr = runs[0]._r.find(_qn('a:rPr')) if runs else None
            if rPr is None:
                # paragraph.font (what the builder sets) lives in pPr/defRPr
                rPr = para._p.find(f"{_qn('a:pPr')}/{_qn('a:defRPr')}")
            if rPr is not None:
                title_font = {}
                sf = rPr.find(_qn('a:solidFill'))
                if sf is not None:
                    srgb = sf.find(_qn('a:srgbClr'))
                    if srgb is not None:
                        title_font["color"] = _hex(srgb)
                sz = rPr.get('sz')
                if sz:
                    title_font["size"] = int(sz) // 100
                if title_font:
                    elem["style"] = {"titleFont": title_font}
        except Exception:
            pass

    # Categories and series
    plot = chart.plots[0]
    if chart_type != "scatter":
        try:
            cats = [str(c) for c in plot.categories]
            elem["categories"] = cats
        except Exception:
            elem["categories"] = []

    series_list = []
    for series in plot.series:
        s = {"name": ""}
        try:
            if hasattr(series, 'tx') and hasattr(series.tx, 'text'):
                s["name"] = str(series.tx.text)
            elif hasattr(series, '_element'):
                tx = series._element.find('.//c:tx//c:v', _NS)
                if tx is not None and tx.text:
                    s["name"] = tx.text
        except Exception:
            pass
        if chart_type == "scatter":
            # A point is the X and Y of one c:pt idx; a blank or non-numeric
            # value on either side drops that point and no other.
            xs = _xy_values(series._element, 'xVal')
            ys = _xy_values(series._element, 'yVal')
            s["points"] = [[xs[i], ys[i]] for i in sorted(xs.keys() & ys.keys())]
        else:
            try:
                s["values"] = list(series.values)
            except Exception:
                s["values"] = []
        # Extract color (solid or gradient fallback)
        try:
            if chart_type in ("bar", "area"):
                rgb = series.format.fill.fore_color.rgb
                s["color"] = f"#{rgb}"
            elif chart_type == "line":
                rgb = series.format.line.color.rgb
                s["color"] = f"#{rgb}"
            elif chart_type == "radar":
                if series._element.find('c:spPr/a:ln/a:solidFill', _NS) is not None:
                    rgb = series.format.line.color.rgb
                    s["color"] = f"#{rgb}"
            elif chart_type == "scatter":
                # The marker border, else its fill (other software)
                sp_pr = series._element.find('c:marker/c:spPr', _NS)
                color = (_solid_color(sp_pr.find('a:ln', _NS), theme_colors, color_mapping)
                         or _solid_color(sp_pr, theme_colors, color_mapping)) if sp_pr is not None else None
                if color:
                    s["color"] = color
        except Exception:
            # Try gradient: use last stop color as representative
            try:
                from pptx.oxml.ns import qn as _qn
                ser_el = series._element
                gradFill = ser_el.find(f'.//{_qn("a:gradFill")}')
                if gradFill is not None:
                    stops = gradFill.findall(f'.//{_qn("a:gs")}')
                    if stops:
                        last = stops[-1]
                        srgb = last.find(f'{_qn("a:srgbClr")}')
                        scheme = last.find(f'{_qn("a:schemeClr")}')
                        if srgb is not None:
                            s["color"] = _hex(srgb)
                        elif scheme is not None:
                            resolved = _resolve_scheme_color(scheme.get('val'), theme_colors, color_mapping)
                            if resolved:
                                s["color"] = resolved
            except Exception:
                pass
        # Per-series look (hoist_series_defaults moves what every series shares to the chart)
        ser_el = series._element
        if applies("series.marker", kind):
            try:
                marker = _read_marker(_marker_raw(ser_el.find('c:marker', _NS), theme_colors, color_mapping))
                if marker:
                    s["marker"] = marker
            except Exception:
                pass
        if applies("series.lineWidth", kind):
            try:
                _read_line(ser_el, s)
            except Exception:
                pass
        if applies("series.dataLabels", kind):
            try:
                labels = _read_data_labels(_series_label_el(ser_el, plot._element), kind)
                if labels is not None:
                    s["dataLabels"] = labels
            except Exception:
                pass
        if applies("series.pointOverrides", kind):
            index_map = None
            if chart_type == "scatter":
                index_map = {idx: j for j, idx in enumerate(sorted(xs.keys() & ys.keys()))}
            overrides = _read_point_overrides(ser_el, plot._element, kind, s, theme_colors, color_mapping,
                                              index_map)
            if overrides:
                s["pointOverrides"] = overrides
        series_list.append(s)
    elem["series"] = series_list
    if not series_list:
        # Empty chart (decorative) — still preserve XML for roundtrip
        from lxml import etree as _et
        elem["_chartXml"] = _et.tostring(chart._chartSpace, encoding='unicode')
        for rel in chart.part.rels.values():
            if rel.reltype.endswith('/chartUserShapes'):
                elem["_chartUserShapes"] = rel.target_part.blob.decode('utf-8')
                break
        elem["series"] = [{"name": "", "values": [1]}]  # dummy for builder
        elem["_chartRebuildable"] = False
        # Last, on the final element
        elem["_chartFingerprint"] = chart_fingerprint(elem)
        return elem

    # Axes
    try:
        elem.update(_read_axes(chart, kind))
    except Exception:
        pass

    # Legend, and the series it leaves out
    elem["legend"] = chart.has_legend
    if elem["legend"] and applies("series.legend", kind):
        try:
            _read_legend_entries(chart, kind, series_list)
        except Exception:
            pass

    # Bar gap/overlap (a stacked bar's c:overlap is python-pptx's template value)
    if chart_type == "bar":
        try:
            barChart = chart._chartSpace.find('.//c:barChart', _NS)
            if barChart is not None:
                gw = barChart.find('c:gapWidth', _NS)
                if gw is not None:
                    elem["gapWidth"] = int(gw.get('val'))
                ov = barChart.find('c:overlap', _NS)
                if ov is not None and applies("overlap", kind):
                    elem["overlap"] = int(ov.get('val'))
        except Exception:
            pass

    # Chart font size (from axis/data label defRPr)
    try:
        for tag in ['c:catAx', 'c:valAx']:
            ax = chart._chartSpace.find(f'.//{tag}', _NS)
            if ax is not None:
                defRPr = ax.find('.//c:txPr//a:defRPr', _NS)
                if defRPr is not None and defRPr.get('sz'):
                    elem["_chartFontSize"] = int(defRPr.get('sz'))
                    break
    except Exception:
        pass

    # Donut hole size
    if chart_type == "donut":
        try:
            hs = chart._chartSpace.find('.//c:holeSize', _NS)
            if hs is not None:
                elem["holeSize"] = int(hs.get('val'))
        except Exception:
            pass

    hoist_series_defaults(elem)

    # Preserve full chart XML for perfect roundtrip
    try:
        from lxml import etree as _et
        elem["_chartXml"] = _et.tostring(chart._chartSpace, encoding='unicode')
        if not rebuildable:
            elem["_chartRebuildable"] = False
        # Save chartUserShapes (text overlays on chart)
        for rel in chart.part.rels.values():
            if rel.reltype.endswith('/chartUserShapes'):
                elem["_chartUserShapes"] = rel.target_part.blob.decode('utf-8')
                break
        # Lets the builder tell an edited chart from an unedited one; last, on
        # the final element, so an imported chart is unedited.
        elem["_chartFingerprint"] = chart_fingerprint(elem)
    except Exception:
        pass

    return elem
