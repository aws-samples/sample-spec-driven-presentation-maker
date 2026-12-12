# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Chart extraction."""
import itertools
import math

from pptx.enum.chart import XL_CHART_TYPE, XL_TICK_MARK

from sdpm.engine.builder.elements.chart_axes import axes_by_position, default_gridlines, kind_axis_roles
from sdpm.engine.builder.elements.chart_frame import CENTER_LABEL_NAME
from sdpm.engine.schema.chart import chart_fingerprint
from sdpm.engine.schema.chart_model import (
    DATA_LABEL_CONTENT,
    FONT_KEYS,
    LABEL_POSITION_TO_OOXML,
    LABEL_POSITIONS,
    MARKER_SHAPES,
    TICK_LABEL_POSITIONS,
    applies,
    chart_kind,
    dash_from_ooxml,
    default_label_content,
    default_label_format,
    default_text,
    is_explosion,
    is_line_width,
    is_marker_size,
    is_rotation,
    legend_entry_index,
    minimal_border,
    resolve_border,
)

from .constants import _base_element, _hex
from .color import _resolve_scheme_color
from .xml_helpers import _extract_fill_from_xml

_NS = {'c': 'http://schemas.openxmlformats.org/drawingml/2006/chart',
       'a': 'http://schemas.openxmlformats.org/drawingml/2006/main',
       'cdr': 'http://schemas.openxmlformats.org/drawingml/2006/chartDrawing'}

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


def _read_label(el, kind: str, theme_colors=None, color_mapping=None) -> dict | None:
    """The whole label a ``c:dLbls`` or ``c:dLbl`` shows, or ``None`` when it shows none.

    ``c:delete``, or no text and no ``show*`` on, is no label. A ``c:tx/c:rich`` gives
    ``text`` (``content`` and ``numberFormat`` are then not read); otherwise ``show*``
    give ``content`` (values that do not apply to the kind are not read) and a
    ``c:numFmt`` not linked to the source ``numberFormat``. ``c:dLblPos`` gives
    ``position`` when the kind takes it. ``font`` is the raw text read (the first
    run of a text label, else ``c:txPr``), ``box`` the raw ``c:spPr``
    (``_read_box``), ``separator`` the ``c:separator`` and, on a pie's
    ``c:dLbls``, ``leaderLines`` the ``c:showLeaderLines``.
    """
    if el is None or _on(el.find('c:delete', _NS)):
        return None
    label: dict = {}
    rich = el.find('c:tx/c:rich', _NS)
    text = _rich_text(rich) if rich is not None else ""
    if text:
        label["text"] = text
        label["font"] = _read_font(_run_rpr(rich), theme_colors, color_mapping)
    else:
        content = [c for c in DATA_LABEL_CONTENT
                   if _on(el.find(f'c:{_SHOW_TAGS[c]}', _NS)) and _content_applies(c, kind)]
        if not content:
            return None
        label["content"] = content
        num_fmt = el.find('c:numFmt', _NS)
        if num_fmt is not None and num_fmt.get('sourceLinked') == '0' and num_fmt.get('formatCode'):
            label["numberFormat"] = num_fmt.get('formatCode')
        label["font"] = _read_font(el.find('c:txPr/a:p/a:pPr/a:defRPr', _NS), theme_colors, color_mapping)
    pos = el.find('c:dLblPos', _NS)
    position = _OOXML_TO_POSITION.get(pos.get('val')) if pos is not None else None
    if position in LABEL_POSITIONS[kind]:
        label["position"] = position
    label["box"] = _read_box(el.find('c:spPr', _NS), theme_colors, color_mapping)
    separator = el.find('c:separator', _NS)
    if separator is not None and separator.text is not None and len(separator.text) <= 32:
        label["separator"] = separator.text
    leader = el.find('c:showLeaderLines', _NS)
    if applies("dataLabels.leaderLines", kind) and leader is not None and not _on(leader):
        label["leaderLines"] = False
    return label


def _box_json(box: dict, base: dict | None = None) -> dict:
    """A read label box as JSON keys: the fill and opacity, and the border as the
    shortest keys (no default colour, ``minimal_border``). With ``base`` (the
    series' read box) only the keys that change what the point inherits."""
    if base is None:
        out = {k: box[k] for k in ("fill", "opacity") if k in box}
        border = box.get("border")
        if border == "none":
            out["line"] = "none"
        elif border is not None:
            out.update(minimal_border(border["color"], border["width"], border["dash"], None))
        return out
    out = {}
    if box.get("fill") != base.get("fill"):
        out["fill"] = box.get("fill", "none")
    if box.get("fill") and box.get("opacity", 1) != base.get("opacity", 1):
        out["opacity"] = box.get("opacity", 1)
    out.update(_border_over(box.get("border"), _box_json(base), None))
    return out


def _label_json(label: dict, kind: str, default_font: dict | None = None):
    """A read label as JSON: the keys that differ from the kind's defaults, or ``True``.

    ``font`` keeps the keys that differ from ``default_font`` (the place's ``default_text``).
    """
    out = {}
    content = label.get("content")
    if content is not None and content != default_label_content(kind):
        out["content"] = content
    number_format = label.get("numberFormat")
    if number_format and number_format != default_label_format(content or default_label_content(kind)):
        out["numberFormat"] = number_format
    for key in ("position", "text", "separator", "leaderLines"):
        if key in label:
            out[key] = label[key]
    font = _drop_default(label.get("font") or {}, default_font or {})
    if font:
        out["font"] = font
    out.update(_box_json(label.get("box") or {}))
    return out or True


def _label_diff(label: dict, series_label: dict) -> dict:
    """A point's read label against its series': the keys that change what the point inherits."""
    simple = ("content", "numberFormat", "position", "text", "separator")
    differs = {k: label[k] for k in simple if k in label and series_label.get(k) != label[k]}
    font = label.get("font") or {}
    series_font = series_label.get("font") or {}
    font_diff = {k: v for k, v in font.items() if series_font.get(k) != v}
    if font_diff:
        differs["font"] = font_diff
    differs.update(_box_json(label.get("box") or {}, series_label.get("box") or {}))
    return differs


def _series_label_el(ser_el, plot_el):
    """The ``c:dLbls`` that labels a series: its own, else the chart's (other software)."""
    dlbls = ser_el.find('c:dLbls', _NS)
    if dlbls is None and plot_el is not None:
        dlbls = plot_el.find('c:dLbls', _NS)
    return dlbls


def _read_data_labels(dlbls, kind: str, default_font=None, theme_colors=None, color_mapping=None):
    """A series' ``dataLabels`` from its effective ``c:dLbls``: ``None``, ``True`` or an object.

    ``c:delete`` or no ``show*`` on means no labels. ``content`` and a
    ``numberFormat`` that is not linked to the source are kept only where they
    differ from the kind's defaults; with nothing left the labels are ``True``.
    ``content`` values that do not apply to the kind are not read (a scatter
    chart's ``showCatName``).
    """
    label = _read_label(dlbls, kind, theme_colors, color_mapping)
    if label is None or "text" in label:
        return None
    return _label_json(label, kind, default_font)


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
            alpha = _alpha(sp_pr)
            if alpha is not None:
                raw["alpha"] = alpha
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


def _float(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _number(value: float):
    """A whole number as ``int``, else ``value``."""
    return int(value) if float(value).is_integer() else value


def _run_rpr(rich):
    """The ``a:rPr`` of a ``c:rich``'s first run (else its first paragraph's ``a:defRPr``)."""
    if rich is None:
        return None
    r_pr = rich.find('a:p/a:r/a:rPr', _NS)
    return r_pr if r_pr is not None else rich.find('a:p/a:pPr/a:defRPr', _NS)


def _read_font(r_pr, theme_colors=None, color_mapping=None) -> dict:
    """A text object from an ``a:rPr`` / ``a:defRPr``: ``sz``, ``b``, ``i``, the solid colour and ``a:latin``.

    ``a:ea`` and ``lang`` are not read (the model has no key for them).
    """
    font: dict = {}
    if r_pr is None:
        return font
    try:
        if r_pr.get('sz'):
            font["size"] = _number(round(int(r_pr.get('sz')) / 100, 2))
    except ValueError:
        pass
    for attr, key in (('b', "bold"), ('i', "italic")):
        if r_pr.get(attr) is not None:
            font[key] = r_pr.get(attr) in ('1', 'true')
    color = _solid_color(r_pr, theme_colors, color_mapping)
    if color:
        font["color"] = color.upper()
    latin = r_pr.find('a:latin', _NS)
    if latin is not None and latin.get('typeface'):
        font["family"] = latin.get('typeface')
    return font


def _drop_default(font: dict, default: dict) -> dict:
    """The keys of ``font`` that differ from ``default``."""
    return {k: v for k, v in font.items() if default.get(k) != v}


def _alpha(parent) -> float | int | None:
    """The opacity of ``parent``'s ``a:solidFill`` colour (its ``a:alpha``), or ``None``."""
    alpha = parent.find('a:solidFill/*/a:alpha', _NS) if parent is not None else None
    if alpha is None:
        return None
    try:
        return _number(round(int(alpha.get('val')) / 100000, 2))
    except (TypeError, ValueError):
        return None


def _read_ln(ln, theme_colors=None, color_mapping=None):
    """A border from an ``a:ln``: ``None`` (none drawn: no ``a:ln``, no colour, or width 0
    (``w`` missing or 0, the builder's own bar border)), ``"none"`` (``a:noFill``) or
    ``{"color", "width", "dash"}``."""
    if ln is None:
        return None
    if ln.find('a:noFill', _NS) is not None:
        return "none"
    color = _solid_color(ln, theme_colors, color_mapping)
    width = _width_pt(ln)
    if not color or width is None:
        return None
    dash = ln.find('a:prstDash', _NS)
    name = dash_from_ooxml(dash.get('val')) if dash is not None else None
    return {"color": color.upper(), "width": width, "dash": name or "solid"}


def _read_box(sp_pr, theme_colors=None, color_mapping=None) -> dict:
    """A fill-and-line ``c:spPr`` read raw: ``fill`` (a colour; ``a:noFill`` is no key),
    ``opacity`` (below 1) and ``border`` (``_read_ln``)."""
    box: dict = {}
    if sp_pr is None:
        return box
    if sp_pr.find('a:noFill', _NS) is None:
        fill = _solid_color(sp_pr, theme_colors, color_mapping)
        if fill:
            box["fill"] = fill.upper()
            alpha = _alpha(sp_pr)
            if alpha is not None and alpha < 1:
                box["opacity"] = alpha
    border = _read_ln(sp_pr.find('a:ln', _NS), theme_colors, color_mapping)
    if border is not None:
        box["border"] = border
    return box


def _border_over(border, base_keys: dict, default_color) -> dict:
    """The fewest ``line`` / ``lineWidth`` / ``dashStyle`` keys that, laid over ``base_keys``
    (what a point inherits from its series), draw ``border``. ``{}`` when it inherits it."""
    if resolve_border(base_keys, default_color) == border:
        return {}
    if border is None or border == "none":
        return {"line": "none"}
    shortest = minimal_border(border["color"], border["width"], border["dash"], default_color)
    for keys in ({k: v for k, v in shortest.items() if base_keys.get(k) != v}, shortest):
        if keys and resolve_border({**base_keys, **keys}, default_color) == border:
            return keys
    keys = {"line": border["color"], "lineWidth": border["width"], "dashStyle": border["dash"]}
    for n in (1, 2):
        for combo in itertools.combinations(keys, n):
            subset = {k: keys[k] for k in combo}
            if resolve_border({**base_keys, **subset}, default_color) == border:
                return subset
    return keys


def _border_json(border, default_color) -> dict:
    """A series' read border as its shortest keys (``minimal_border``); ``{}`` when none is drawn."""
    if border is None:
        return {}
    if border == "none":
        return {"line": "none"}
    return minimal_border(border["color"], border["width"], border["dash"], default_color)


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
    """A line or radar series' ``lineWidth`` (≠ 2.5 pt), ``dashStyle`` (≠ solid) and ``line: "none"``."""
    ln = ser_el.find('c:spPr/a:ln', _NS)
    if ln is None:
        return
    if ln.find('a:noFill', _NS) is not None:
        s["line"] = "none"
    width = _width_pt(ln)
    if width is not None and width != 2.5:
        s["lineWidth"] = width
    dash = ln.find('a:prstDash', _NS)
    name = dash_from_ooxml(dash.get('val')) if dash is not None else None
    if name and name != "solid":
        s["dashStyle"] = name


def _read_axes(chart, kind: str, defaults=None, theme_colors=None, color_mapping=None) -> dict:
    """``xAxis`` / ``yAxis`` read through the builder's ``axes_by_position``.

    ``title`` is the axis title's text (radar has none) and ``titleFont`` its first
    run's text. Numeric axes give ``min`` / ``max`` / ``majorUnit``; ``gridlines`` is
    written only when it differs from the axis' default; ``line: "none"`` and
    ``tickMark: "none"`` on both axes (radar ``xAxis`` reads neither gridlines nor
    line). ``tickLabels``: ``font`` (``c:txPr``), ``numberFormat`` (value axes, not
    linked to the source), ``rotation`` and ``position`` (not ``nextTo``). Text keys
    equal to ``defaults(place)`` are dropped. An empty axis is omitted.
    """
    defaults = defaults or (lambda place: {})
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
                    font = _drop_default(_read_font(_run_rpr(rich), theme_colors, color_mapping),
                                         defaults("axisTitle"))
                    if font:
                        info["titleFont"] = font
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
        try:
            tick_labels = _read_tick_labels(axis._element, name, kind, roles[name] == "value",
                                            defaults("tickLabels"), theme_colors, color_mapping)
            if tick_labels:
                info["tickLabels"] = tick_labels
        except Exception:
            pass
        if info:
            result[name] = info
    return {name: result[name] for name in ("xAxis", "yAxis") if name in result}


def _read_tick_labels(axis_el, name: str, kind: str, numeric: bool, default_font: dict,
                      theme_colors=None, color_mapping=None) -> dict:
    """An axis' ``tickLabels``: the keys that differ from what the builder writes by default."""
    out: dict = {}
    if applies(f"{name}.tickLabels.font", kind):
        font = _drop_default(_read_font(axis_el.find('c:txPr/a:p/a:pPr/a:defRPr', _NS), theme_colors,
                                        color_mapping), default_font)
        if font:
            out["font"] = font
    num_fmt = axis_el.find('c:numFmt', _NS)
    if (numeric and applies(f"{name}.tickLabels.numberFormat", kind) and num_fmt is not None
            and num_fmt.get('sourceLinked') == '0' and num_fmt.get('formatCode')):
        out["numberFormat"] = num_fmt.get('formatCode')
    body_pr = axis_el.find('c:txPr/a:bodyPr', _NS)
    if applies(f"{name}.tickLabels.rotation", kind) and body_pr is not None and body_pr.get('rot'):
        try:
            rot = int(body_pr.get('rot'))
        except ValueError:
            rot = None
        if rot is not None and rot % 60000 == 0 and is_rotation(rot // 60000) and rot:
            out["rotation"] = rot // 60000
    pos = axis_el.find('c:tickLblPos', _NS)
    position = pos.get('val') if pos is not None else None
    if (applies(f"{name}.tickLabels.position", kind) and position in TICK_LABEL_POSITIONS
            and position != "nextTo"):
        out["position"] = position
    return out


def _point_fills(ser_el, kind: str, theme_colors, color_mapping, series_color=None) -> dict:
    """Bar, pie and donut point colours and gradients from a series' ``c:dPt/c:spPr``.

    A point with no fill or ``a:noFill`` is skipped, and so is a bar point filled with
    its series colour (a point that only changes its border or opacity). Opacity is
    read by ``_point_looks`` / ``_slice_looks``.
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
            if kind in _BAR_KINDS and series_color and fill["fill"].upper() == series_color.upper():
                continue
            overrides[index] = {"color": fill["fill"]}
    return overrides


_BAR_KINDS = ("bar", "barHorizontal", "barStacked", "barStackedHorizontal")
_BORDER_KEYS = ("line", "lineWidth", "dashStyle")


def _is_gradient_point(dpt) -> bool:
    return dpt.find('c:spPr/a:gradFill', _NS) is not None


def _point_looks(ser_el, s: dict, theme_colors, color_mapping) -> dict:
    """Bar points' border and opacity (``c:dPt/c:spPr``) where they differ from the series'.

    A point's border is the fewest keys that, over the series' border keys, draw it
    again (default colour: the series ``color``).
    """
    base = {k: s[k] for k in _BORDER_KEYS if k in s}
    overrides = {}
    for dpt in ser_el.findall('c:dPt', _NS):
        index = _idx(dpt)
        sp_pr = dpt.find('c:spPr', _NS)
        if index is None or sp_pr is None:
            continue
        keys = _border_over(_read_ln(sp_pr.find('a:ln', _NS), theme_colors, color_mapping), base, s.get("color"))
        if not _is_gradient_point(dpt):
            opacity = _alpha(sp_pr)
            opacity = 1 if opacity is None else opacity
            if opacity != s.get("opacity", 1):
                keys["opacity"] = opacity
        if keys:
            overrides[index] = keys
    return overrides


def _slice_looks(ser_el, s: dict, theme_colors, color_mapping, background: str) -> dict:
    """Pie and donut slices' border, opacity and explosion (``c:dPt``).

    A border or opacity every slice shares goes on the series (``s``), else on each
    point. The border's default colour is the slide background.
    """
    slices = []
    for dpt in ser_el.findall('c:dPt', _NS):
        index = _idx(dpt)
        if index is None:
            continue
        sp_pr = dpt.find('c:spPr', _NS)
        border = _read_ln(sp_pr.find('a:ln', _NS), theme_colors, color_mapping) if sp_pr is not None else None
        opacity = None
        if sp_pr is not None and not _is_gradient_point(dpt):
            opacity = _alpha(sp_pr)
            opacity = 1 if opacity is None else opacity
        explosion = None
        ex = dpt.find('c:explosion', _NS)
        try:
            explosion = int(ex.get('val')) if ex is not None else None
        except (TypeError, ValueError):
            explosion = None
        slices.append((index, border, opacity, explosion))
    overrides: dict = {}
    if not slices:
        return overrides
    borders = [b for _, b, _, _ in slices]
    if all(b == borders[0] for b in borders):
        s.update(_border_json(borders[0], background))
    else:
        for index, border, _, _ in slices:
            keys = _border_json(border, background)
            if keys:
                overrides.setdefault(index, {}).update(keys)
    opacities = [o for _, _, o, _ in slices if o is not None]
    shared = opacities and all(o == opacities[0] for o in opacities)
    if shared and opacities[0] != 1:
        s["opacity"] = opacities[0]
    for index, _, opacity, explosion in slices:
        if not shared and opacity is not None and opacity != 1:
            overrides.setdefault(index, {})["opacity"] = opacity
        if is_explosion(explosion) and explosion:
            overrides.setdefault(index, {})["explosion"] = explosion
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
        if raw.get("fill") not in (None, "none") and raw.get("alpha", 1) != s.get("opacity", 1):
            override["opacity"] = raw.get("alpha", 1)
        if override:
            overrides[index] = override
    return overrides


def _point_labels(ser_el, plot_el, kind: str, default_font=None, theme_colors=None, color_mapping=None) -> dict:
    """Point ``dataLabel`` values from a series' ``c:dLbls/c:dLbl`` (§6.3).

    Series labels on, point off → ``false``. Series off, point on → the keys that
    differ from the kind's defaults, or ``true``. Both on → the keys that differ
    from the series' label (none: nothing is written). Both off → nothing.
    """
    series_label = _read_label(_series_label_el(ser_el, plot_el), kind, theme_colors, color_mapping)
    dlbls = ser_el.find('c:dLbls', _NS)
    labels = {}
    for dlbl in dlbls.findall('c:dLbl', _NS) if dlbls is not None else []:
        index = _idx(dlbl)
        if index is None:
            continue
        label = _read_label(dlbl, kind, theme_colors, color_mapping)
        if label is None:
            if series_label is not None:
                labels[index] = False
        elif series_label is None:
            labels[index] = _label_json(label, kind, default_font)
        else:
            differs = _label_diff(label, series_label)
            if differs:
                labels[index] = differs
    return labels


def _read_point_overrides(ser_el, plot_el, kind: str, s: dict, theme_colors, color_mapping,
                          index_map: dict | None = None, *, label_font=None, background="#FFFFFF") -> dict:
    """A series' ``pointOverrides``: fills, borders and opacity (bar kinds, pie, donut;
    explosion on pie and donut), markers (line, radar, scatter) and data labels (every
    kind). Each is read in its own ``try``. Pie and donut slices put a border or
    opacity every slice shares on the series ``s``.

    ``index_map`` maps a scatter chart's ``c:pt idx`` to the JSON index of its point;
    an index outside it is dropped. ``label_font`` is the data labels' default text.
    """
    overrides: dict[int, dict] = {}
    readers = []
    if kind in _MARKER_KINDS:
        readers.append(lambda: _point_markers(ser_el, s, theme_colors, color_mapping))
    elif applies("point.color", kind) or applies("point.gradient", kind):
        readers.append(lambda: _point_fills(ser_el, kind, theme_colors, color_mapping, s.get("color")))
    if kind in _BAR_KINDS:
        readers.append(lambda: _point_looks(ser_el, s, theme_colors, color_mapping))
    elif kind in ("pie", "donut"):
        readers.append(lambda: _slice_looks(ser_el, s, theme_colors, color_mapping, background))
    for read in readers:
        try:
            for index, override in read().items():
                overrides.setdefault(index, {}).update(override)
        except Exception:
            pass
    if applies("point.dataLabel", kind):
        try:
            for index, label in _point_labels(ser_el, plot_el, kind, label_font, theme_colors,
                                              color_mapping).items():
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


def _text_places(elem: dict) -> list[tuple]:
    """The text places a chart has, as paths to their text object (``hoist_text_defaults``)."""
    kind = chart_kind(elem)
    places = []
    if elem.get("title"):
        places.append(("style", "titleFont"))
    if kind is not None and kind not in ("pie", "donut"):
        for name in ("xAxis", "yAxis"):
            axis = elem.get(name)
            if isinstance(axis, dict) and axis.get("title"):
                places.append((name, "titleFont"))
            places.append((name, "tickLabels", "font"))
    if elem.get("legend") is True:
        places.append(("style", "legendFont"))
    if elem.get("dataLabels") is True or isinstance(elem.get("dataLabels"), dict):
        places.append(("dataLabels", "font"))
    lines = elem.get("centerLabel")
    for i, row in enumerate(lines if isinstance(lines, list) else []):
        if isinstance(row, dict):
            places.append(("centerLabel", i, "font"))
    return places


def _at(elem: dict, path: tuple) -> dict:
    """The text object at ``path`` (``{}`` when a step is missing)."""
    node = elem
    for step in path:
        if isinstance(step, int):
            node = node[step] if isinstance(node, list) and step < len(node) else None
        else:
            node = node.get(step) if isinstance(node, dict) else None
        if node is None:
            return {}
    return node if isinstance(node, dict) else {}


def _drop_empty_text(elem: dict) -> None:
    """Remove emptied text objects and the objects they leave empty (``tickLabels``, an
    axis, ``style``); a chart ``dataLabels`` left ``{}`` becomes ``true``."""
    style = elem.get("style")
    if isinstance(style, dict):
        for key in ("titleFont", "legendFont", "font"):
            if style.get(key) == {}:
                del style[key]
    for name in ("xAxis", "yAxis"):
        axis = elem.get(name)
        if not isinstance(axis, dict):
            continue
        if axis.get("titleFont") == {}:
            del axis["titleFont"]
        tick_labels = axis.get("tickLabels")
        if isinstance(tick_labels, dict):
            if tick_labels.get("font") == {}:
                del tick_labels["font"]
            if not tick_labels:
                del axis["tickLabels"]
        if not axis:
            del elem[name]
    labels = elem.get("dataLabels")
    if isinstance(labels, dict):
        if labels.get("font") == {}:
            del labels["font"]
        if not labels:
            elem["dataLabels"] = True
    for row in elem.get("centerLabel") or []:
        if isinstance(row, dict) and row.get("font") == {}:
            del row["font"]
    if style == {}:
        del elem["style"]


def hoist_text_defaults(elem: dict) -> dict:
    """Put a text key every text place of the chart shares on ``style.font``.

    The places counted are the ones the chart has: the title, each axis title, both
    axes' tick labels (kinds with axes), the legend when shown, the chart's
    ``dataLabels`` and each ``centerLabel`` line. A key moves to ``style.font``, and
    off every place, only when all of them have the same value; the title's ``size``
    does not take ``style.font.size``, so the title is not counted for ``size``.
    Emptied text objects, ``tickLabels``, axes and ``style`` are removed, and a chart
    ``dataLabels`` left ``{}`` becomes ``true``. A series' label text is not counted
    and stays. Mutates and returns ``elem``.
    """
    places = _text_places(elem)
    hoisted: dict = {}
    for key in FONT_KEYS:
        counted = [p for p in places if not (key == "size" and p == ("style", "titleFont"))]
        if not counted:
            continue
        values = [_at(elem, p).get(key, _MISSING) for p in counted]
        if values[0] is _MISSING or not all(v == values[0] for v in values):
            continue
        hoisted[key] = values[0]
        for p in counted:
            _at(elem, p).pop(key, None)
    if hoisted:
        style = elem.setdefault("style", {})
        style["font"] = {**hoisted, **(style.get("font") or {})}
    _drop_empty_text(elem)
    return elem


def _without_inherited(labels, inherited: dict):
    """A label value with the ``font`` keys it inherits dropped (``{}`` becomes ``true``)."""
    if not isinstance(labels, dict) or not isinstance(labels.get("font"), dict):
        return labels
    font = {k: v for k, v in labels["font"].items() if inherited.get(k) != v}
    out = {k: v for k, v in labels.items() if k != "font"}
    if font:
        out["font"] = font
    return out or True


def _minimize_label_fonts(elem: dict, default_font: dict) -> None:
    """Drop the series' and points' label text keys they inherit (``hoist_text_defaults`` first).

    The series and point labels are read with their whole text; a key equal to what
    the level inherits (the default text → ``style.font`` → the chart's
    ``dataLabels.font`` → the series' ``dataLabels.font``) is dropped, so the JSON
    builds the same text again.
    """
    style = elem.get("style") if isinstance(elem.get("style"), dict) else {}
    base = {**default_font, **(style.get("font") if isinstance(style.get("font"), dict) else {})}
    chart_labels = elem.get("dataLabels")
    if isinstance(chart_labels, dict) and isinstance(chart_labels.get("font"), dict):
        base.update(chart_labels["font"])
    for s in elem.get("series", []):
        if not isinstance(s, dict):
            continue
        series_font = base
        if isinstance(s.get("dataLabels"), dict) and isinstance(s["dataLabels"].get("font"), dict):
            series_font = {**base, **s["dataLabels"]["font"]}
            s["dataLabels"] = _without_inherited(s["dataLabels"], base)
        for override in (s.get("pointOverrides") or {}).values():
            if isinstance(override, dict) and "dataLabel" in override:
                override["dataLabel"] = _without_inherited(override["dataLabel"], series_font)


def _read_center_label(chart, defaults, theme_colors=None, color_mapping=None):
    """The donut's ``centerLabel`` from the chart's drawing part (§6.7).

    Returns ``(lines, user_shapes)``: the lines of the ``sdpm-centerLabel`` text box
    (``text`` and the first run's text keys that differ from ``defaults``), and the
    drawing XML without that box (``None`` when nothing else is left). ``(None,
    blob)`` when the drawing has no such box.
    """
    from lxml import etree as _et
    from sdpm.utils import xml_safe

    blob = None
    for rel in chart.part.rels.values():
        if rel.reltype.endswith('/chartUserShapes'):
            blob = rel.target_part.blob
            break
    if blob is None:
        return None, None
    text = blob.decode('utf-8')
    root = xml_safe.fromstring(blob)
    anchor = None
    for el in root:
        name = el.find('cdr:sp/cdr:nvSpPr/cdr:cNvPr', _NS)
        if name is not None and name.get('name') == CENTER_LABEL_NAME:
            anchor = el
            break
    if anchor is None:
        return None, text
    lines = []
    for para in anchor.findall('cdr:sp/cdr:txBody/a:p', _NS):
        line_text = "".join(t.text or "" for t in para.iter(f"{{{_NS['a']}}}t"))
        if not line_text:
            continue
        line: dict = {"text": line_text}
        font = _drop_default(_read_font(para.find('a:r/a:rPr', _NS), theme_colors, color_mapping), defaults)
        if font:
            line["font"] = font
        lines.append(line)
    root.remove(anchor)
    rest = None
    if len(root):
        rest = _et.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True).decode('utf-8')
    return lines or None, rest


def extract_chart_element(shape, theme_colors=None, color_mapping=None, *, builder_text_color=None,
                          slide_background=None):
    """Extract chart element from a GraphicFrame containing a chart.

    ``builder_text_color`` (the first master's ``tx1``) and ``slide_background`` (the
    slide's background, else the first master's ``bg1``) give the default text
    colours (``default_text``) and the slices' default border colour; without them
    ``#000000`` and ``#FFFFFF``.
    """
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

    # The defaults the builder writes (default_text): the converter knows the text
    # colour and the slide background, not the deck's half-width font.
    text_hex = builder_text_color or "#000000"
    background = slide_background or "#FFFFFF"

    def defaults(place):
        return default_text(place, elem, text_hex, background, None)

    style: dict = {}
    # Title: its first run's text (else the paragraph's), and a top-left position
    if chart.has_title:
        try:
            elem["title"] = chart.chart_title.text_frame.text
            title_el = chart._chartSpace.find('c:chart/c:title', _NS)
            font = _drop_default(_read_font(_run_rpr(title_el.find('c:tx/c:rich', _NS)), theme_colors,
                                            color_mapping), defaults("title"))
            if font:
                style["titleFont"] = font
            manual = title_el.find('c:layout/c:manualLayout', _NS)
            if manual is not None and all(
                    (manual.find(f'c:{tag}', _NS) is not None
                     and manual.find(f'c:{tag}', _NS).get('val') == val)
                    for tag, val in (("xMode", "edge"), ("yMode", "edge"))) and all(
                    manual.find(f'c:{tag}', _NS) is not None
                    and _float(manual.find(f'c:{tag}', _NS).get('val')) == 0 for tag in ("x", "y")):
                style["titlePosition"] = "topLeft"
        except Exception:
            pass
    # Chart and plot area (the builder's a:noFill only is not written)
    for key, sp_pr in (("chartArea", chart._chartSpace.find('c:spPr', _NS)),
                       ("plotArea", chart._chartSpace.find('c:chart/c:plotArea/c:spPr', _NS))):
        try:
            area = _box_json(_read_box(sp_pr, theme_colors, color_mapping))
            if area:
                style[key] = area
        except Exception:
            pass
    if style:
        elem["style"] = style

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
            elif chart_type in ("line", "radar"):
                # python-pptx's line.color turns a line without a solid fill into one (a:noFill → a:solidFill)
                if series._element.find('c:spPr/a:ln/a:solidFill', _NS) is not None:
                    rgb = series.format.line.color.rgb
                    s["color"] = f"#{rgb}"
                else:
                    # A hidden line (line: "none"): the marker border carries the colour
                    color = _solid_color(series._element.find('c:marker/c:spPr/a:ln', _NS), theme_colors,
                                         color_mapping)
                    if color:
                        s["color"] = color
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
                raw = _marker_raw(ser_el.find('c:marker', _NS), theme_colors, color_mapping)
                marker = _read_marker(raw)
                if marker:
                    s["marker"] = marker
                # A line, radar or scatter series' opacity is its marker fill's
                if raw.get("fill") not in (None, "none") and raw.get("alpha", 1) != 1:
                    s["opacity"] = raw["alpha"]
            except Exception:
                pass
        if kind in ("line", "radar"):
            try:
                _read_line(ser_el, s)
            except Exception:
                pass
        elif kind in _BAR_KINDS or kind == "area":
            try:
                sp_pr = ser_el.find('c:spPr', _NS)
                s.update(_border_json(_read_ln(sp_pr.find('a:ln', _NS) if sp_pr is not None else None,
                                               theme_colors, color_mapping), s.get("color")))
                opacity = _alpha(sp_pr)
                if opacity is not None and opacity != 1:
                    s["opacity"] = opacity
            except Exception:
                pass
        if applies("series.dataLabels", kind):
            try:
                # The label text is kept whole here; _minimize_label_fonts drops what it inherits
                labels = _read_data_labels(_series_label_el(ser_el, plot._element), kind, None,
                                           theme_colors, color_mapping)
                if labels is not None:
                    s["dataLabels"] = labels
            except Exception:
                pass
        if applies("series.pointOverrides", kind):
            index_map = None
            if chart_type == "scatter":
                index_map = {idx: j for j, idx in enumerate(sorted(xs.keys() & ys.keys()))}
            overrides = _read_point_overrides(ser_el, plot._element, kind, s, theme_colors, color_mapping,
                                              index_map, background=background)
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
        elem.update(_read_axes(chart, kind, defaults, theme_colors, color_mapping))
    except Exception:
        pass

    # Legend, its text, and the series it leaves out
    elem["legend"] = chart.has_legend
    if elem["legend"]:
        try:
            font = _drop_default(_read_font(chart._chartSpace.find('.//c:legend/c:txPr/a:p/a:pPr/a:defRPr', _NS),
                                            theme_colors, color_mapping), defaults("legend"))
            if font:
                elem.setdefault("style", {})["legendFont"] = font
        except Exception:
            pass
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

    # Donut hole size
    if chart_type == "donut":
        try:
            hs = chart._chartSpace.find('.//c:holeSize', _NS)
            if hs is not None:
                elem["holeSize"] = int(hs.get('val'))
        except Exception:
            pass

    hoist_series_defaults(elem)

    # The donut's centre label comes out of the chart's drawing part (the builder
    # writes it from centerLabel); the drawing's other text boxes stay as they are
    user_shapes = None
    try:
        lines, user_shapes = _read_center_label(chart, defaults("centerLabel"), theme_colors, color_mapping)
        if lines and kind == "donut":
            elem["centerLabel"] = lines
        elif lines:
            user_shapes = next(rel.target_part.blob.decode('utf-8') for rel in chart.part.rels.values()
                               if rel.reltype.endswith('/chartUserShapes'))
    except Exception:
        user_shapes = next((rel.target_part.blob.decode('utf-8') for rel in chart.part.rels.values()
                            if rel.reltype.endswith('/chartUserShapes')), None)

    labels = elem.get("dataLabels")
    if isinstance(labels, dict) and isinstance(labels.get("font"), dict):
        labels["font"] = _drop_default(labels["font"], defaults("dataLabels"))
    hoist_text_defaults(elem)
    _minimize_label_fonts(elem, defaults("dataLabels"))

    # Preserve full chart XML for perfect roundtrip
    try:
        from lxml import etree as _et
        elem["_chartXml"] = _et.tostring(chart._chartSpace, encoding='unicode')
        if not rebuildable:
            elem["_chartRebuildable"] = False
        # Save chartUserShapes (text overlays on chart)
        if user_shapes:
            elem["_chartUserShapes"] = user_shapes
        # Lets the builder tell an edited chart from an unedited one; last, on
        # the final element, so an imported chart is unedited.
        elem["_chartFingerprint"] = chart_fingerprint(elem)
    except Exception:
        pass

    return elem
