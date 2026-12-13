# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Chart series and points: colour, line, border and opacity, marker, data labels,
legend entries and point overrides."""
from lxml import etree
from pptx.chart.datalabel import DataLabels
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_DATA_LABEL_POSITION, XL_MARKER_STYLE
from pptx.enum.dml import MSO_LINE_DASH_STYLE
from pptx.oxml import parse_xml
from pptx.oxml.ns import nsdecls, qn
from pptx.util import Pt

from sdpm.engine.builder.elements.chart_frame import (
    _insert_in_order,
    apply_area,
    apply_run_text,
    apply_text,
    set_alpha,
    write_border,
)
from sdpm.engine.builder.formatting import _build_grad_fill_element
from sdpm.engine.schema.chart_model import (
    AREA_KEYS,
    DASH_TO_OOXML,
    LABEL_POSITION_TO_OOXML,
    applies,
    is_explosion,
    is_gradient,
    is_hex_color,
    is_opacity,
    legend_entry_index,
    plotted_index,
    point_index_limit,
    resolve_border,
    resolve_data_labels,
    resolve_marker,
    resolve_series_value,
)

# CT_BarSer and CT_AreaSer order a series' dPt* before dLbls, trendline, errBars, cat and val.
_SERIES_AFTER_DPT = (
    'c:dLbls', 'c:trendline', 'c:errBars', 'c:cat', 'c:val', 'c:shape', 'c:extLst',
)

# CT_DLbl: the children a c:numFmt / c:spPr / c:separator comes before.
_DLBL_AFTER_SPPR = (
    'c:txPr', 'c:dLblPos', 'c:showLegendKey', 'c:showVal', 'c:showCatName', 'c:showSerName',
    'c:showPercent', 'c:showBubbleSize', 'c:separator', 'c:extLst',
)
_DLBL_AFTER_NUMFMT = ('c:spPr', *_DLBL_AFTER_SPPR)
_DLBL_AFTER_SEPARATOR = ('c:extLst',)
# CT_DLbls: the same for a series' c:dLbls.
_DLBLS_AFTER_SPPR = (*_DLBL_AFTER_SPPR[:-1], 'c:showLeaderLines', 'c:leaderLines', 'c:extLst')
_DLBLS_AFTER_SEPARATOR = ('c:showLeaderLines', 'c:leaderLines', 'c:extLst')
# CT_DPt: the children a c:explosion comes before.
_DPT_AFTER_EXPLOSION = ('c:spPr', 'c:pictureOptions', 'c:extLst')
_BORDER_KEYS = ("line", "lineWidth", "dashStyle")

_SHOW_TAGS = (("value", "c:showVal"), ("category", "c:showCatName"), ("series", "c:showSerName"),
              ("percent", "c:showPercent"))

_MARKER_KINDS = ("line", "radar", "scatter")


def _insert_point_in_order(series_el, dpt_el) -> None:
    """Insert a `c:dPt` where the schema puts it, after any the series already has (#700).

    `_insert_in_order` returns an existing child of the tag, which is right for a
    singleton like `c:spPr` and wrong here: a series carries one `c:dPt` per point,
    so appending put the gradient point after `c:cat` and `c:val`.
    """
    before = {qn(t) for t in _SERIES_AFTER_DPT}
    for idx, child in enumerate(series_el):
        if child.tag in before:
            series_el.insert(idx, dpt_el)
            return
    series_el.append(dpt_el)


def _rgb(hex_str: str) -> RGBColor:
    return RGBColor.from_string(hex_str.lstrip("#"))


def _opacity(*levels):
    """The valid ``opacity`` of the lowest level that writes one (point → series), else ``None``."""
    for obj in levels:
        if isinstance(obj, dict) and is_opacity(obj.get("opacity")):
            return obj["opacity"]
    return None


def _border_keys(*levels) -> dict:
    """``line`` / ``lineWidth`` / ``dashStyle`` laid key by key, upper level first (series, then point)."""
    keys: dict = {}
    for obj in levels:
        if isinstance(obj, dict):
            keys.update({k: obj[k] for k in _BORDER_KEYS if obj.get(k) is not None})
    return keys


def _fill_color_el(parent):
    """The ``a:srgbClr`` of an element's ``c:spPr/a:solidFill`` (or ``None``)."""
    return parent.find(f"{qn('c:spPr')}/{qn('a:solidFill')}/{qn('a:srgbClr')}")


def _write_marker(marker, resolved: dict, border: RGBColor, opacity=None) -> None:
    """A resolved marker on a python-pptx ``Marker`` (a series' or a point's).

    The border is ``border`` at the resolved ``lineWidth``; the fill is ``"none"``
    (no fill), the resolved colour, or else the border colour, at ``opacity``.
    """
    marker.style = XL_MARKER_STYLE.from_xml(resolved["shape"])
    if resolved["shape"] == "none":
        return
    marker.size = resolved["size"]
    fill = resolved.get("fill")
    if fill == "none":
        marker.format.fill.background()
    else:
        marker.format.fill.solid()
        marker.format.fill.fore_color.rgb = _rgb(fill) if fill else border
        clr = _fill_color_el(marker._element.find(qn("c:marker")))
        if clr is not None:
            set_alpha(clr, opacity)
    marker.format.line.color.rgb = border
    marker.format.line.width = Pt(resolved["lineWidth"])


def write_series_look(series, kind: str, elem: dict, series_def: dict, rgb: RGBColor) -> None:
    """The series' own drawing: line and marker (line, radar, scatter) or fill and border (bar, area).

    A line or radar series' ``line: "none"`` hides its line. A bar or area series
    takes its ``opacity`` on the fill and its border (``line`` / ``lineWidth`` /
    ``dashStyle``, the series colour by default); without border keys it keeps
    today's border of its own colour at width 0. Pie and donut slices are written
    by ``write_slice_looks``.
    """
    opacity = _opacity(series_def)
    if kind in ("line", "radar"):
        series.format.line.color.rgb = rgb
        series.format.line.width = Pt(resolve_series_value("lineWidth", elem, series_def, kind))
        dash = resolve_series_value("dashStyle", elem, series_def, kind)
        if dash != "solid":
            series.format.line.dash_style = MSO_LINE_DASH_STYLE.from_xml(DASH_TO_OOXML[dash])
        if series_def.get("line") == "none":
            series.format.line.fill.background()
    if kind in _MARKER_KINDS:
        # A scatter series keeps python-pptx's no-fill line: markers only
        _write_marker(series.marker, resolve_marker(elem, series_def), rgb, opacity)
    elif kind not in ("pie", "donut"):
        series.format.fill.solid()
        series.format.fill.fore_color.rgb = rgb
        set_alpha(_fill_color_el(series._element), opacity)
        border = resolve_border(_border_keys(series_def), f"#{rgb}")
        if border is None:
            # Subtle border on bars for definition
            series.format.line.color.rgb = rgb
            series.format.line.width = Pt(0)
        else:
            write_border(series._element.find(qn("c:spPr")), border)


def write_slice_palette(series, palette: list[str]) -> None:
    """Colour every slice of a pie or donut series from the palette (``RRGGBB``)."""
    for j, point in enumerate(series.points):
        point.format.fill.solid()
        point.format.fill.fore_color.rgb = RGBColor.from_string(palette[j % len(palette)])


def _dpt(ser_el, index: int):
    return next((p for p in ser_el.findall(qn("c:dPt"))
                 if p.find(qn("c:idx")) is not None and p.find(qn("c:idx")).get("val") == str(index)), None)


def _write_point_look(dpt, series_def: dict, override: dict | None, default_color: str) -> None:
    """The resolved border and opacity (point → series) on a ``c:dPt``'s ``c:spPr``.

    A point's ``c:spPr`` does not inherit the series' border (V31), so every
    ``c:dPt`` carries them whole.
    """
    sp_pr = dpt.find(qn("c:spPr"))
    if sp_pr is None:
        return
    border = resolve_border(_border_keys(series_def, override), default_color)
    if border is not None:
        write_border(sp_pr, border)
    clr = sp_pr.find(f"{qn('a:solidFill')}/{qn('a:srgbClr')}")
    if clr is not None:
        set_alpha(clr, _opacity(override, series_def))


def write_slice_looks(series, series_def: dict, background: str) -> None:
    """Every pie or donut slice's border, opacity and explosion (``c:dPt``).

    The border defaults to the slide background (the slice separator); a point
    override's keys lie over the series' key by key.
    """
    overrides = series_def.get("pointOverrides")
    overrides = overrides if isinstance(overrides, dict) else {}
    ser_el = series._element
    for dpt in ser_el.findall(qn("c:dPt")):
        idx = dpt.find(qn("c:idx"))
        override = overrides.get(idx.get("val")) if idx is not None else None
        override = override if isinstance(override, dict) else None
        _write_point_look(dpt, series_def, override, background)
        explosion = override.get("explosion") if override else None
        if is_explosion(explosion) and explosion:
            el = _insert_in_order(dpt, "c:explosion", _DPT_AFTER_EXPLOSION)
            el.set("val", str(explosion))


def _write_label_box(parent, labels: dict, after: tuple) -> None:
    """A resolved label's box (``fill`` / ``opacity`` / border) into the label's ``c:spPr``."""
    box = {k: labels[k] for k in AREA_KEYS if k in labels}
    if box.get("fill") is None and resolve_border(box, None) is None:
        return  # no fill and no border (a border needs its `line`)
    apply_area(_insert_in_order(parent, "c:spPr", after), box)


def _write_separator(parent, labels: dict, after: tuple) -> None:
    if "separator" not in labels:
        return
    el = _insert_in_order(parent, "c:separator", after)
    el.text = labels["separator"]


def write_data_labels(series, kind: str, elem: dict, series_def: dict, text: tuple) -> None:
    """The series' data labels (``c:ser/c:dLbls``), resolved chart → series.

    python-pptx creates a series' ``c:dLbls`` with every ``show*`` off, so each is
    set. The same element on a scatter series too (python-pptx's ``XySeries`` has
    no ``data_labels``). ``text`` is the labels' resolved text and ``a:ea``.
    """
    labels = resolve_data_labels(elem, series_def)
    if labels is None:
        return
    data_labels = DataLabels(series._element.get_or_add_dLbls())
    content = labels["content"]
    data_labels.show_value = "value" in content
    data_labels.show_category_name = "category" in content
    data_labels.show_series_name = "series" in content
    data_labels.show_percentage = "percent" in content
    if "numberFormat" in labels:
        data_labels.number_format = labels["numberFormat"]
        data_labels.number_format_is_linked = False
    if "position" in labels:
        data_labels.position = XL_DATA_LABEL_POSITION.from_xml(LABEL_POSITION_TO_OOXML[labels["position"]])
    resolved, ea = text
    apply_text(data_labels.font, resolved, ea=ea)
    dlbls = data_labels._element
    _write_label_box(dlbls, labels, _DLBLS_AFTER_SPPR)
    _write_separator(dlbls, labels, _DLBLS_AFTER_SEPARATOR)
    if "leaderLines" in labels:
        leader = dlbls.find(qn("c:showLeaderLines"))
        if leader is not None:
            leader.set("val", "1" if labels["leaderLines"] else "0")


def write_legend_entries(chart, kind: str, series_defs: list) -> None:
    """A ``c:legendEntry`` that deletes the entry of every series with ``legend: false``.

    Written right after ``c:legendPos`` (``CT_Legend``), indexed by ``legend_entry_index``.
    """
    if not applies("series.legend", kind):
        return
    legend = chart._chartSpace.find(f".//{qn('c:legend')}")
    count = len(chart.plots[0].series)
    hidden = sorted(legend_entry_index(kind, i, count) for i, s in enumerate(series_defs[:count])
                    if isinstance(s, dict) and s.get("legend") is False)
    if legend is None or not hidden:
        return
    anchor = legend.find(qn("c:legendPos"))
    for index in hidden:
        entry = etree.Element(qn("c:legendEntry"))
        etree.SubElement(entry, qn("c:idx")).set("val", str(index))
        etree.SubElement(entry, qn("c:delete")).set("val", "1")
        if anchor is None:
            legend.insert(0, entry)
        else:
            anchor.addnext(entry)
        anchor = entry


def _point_keys(overrides: dict, limit: int) -> list[tuple[int, dict]]:
    """The ``pointOverrides`` entries the builder draws, in index order.

    A key is a point index written in ASCII digits, below ``limit``; its value an object.
    """
    entries = []
    for key, value in overrides.items():
        if isinstance(key, str) and key.isascii() and key.isdigit() and isinstance(value, dict):
            index = int(key)
            if index < limit:
                entries.append((index, value))
    return sorted(entries, key=lambda entry: entry[0])


def _gradient_point(index: int, gradient: dict):
    """A ``c:dPt`` whose ``c:spPr`` holds the gradient fill."""
    dpt = parse_xml(f'<c:dPt {nsdecls("c")}><c:idx val="{index}"/><c:spPr/></c:dPt>')
    dpt.find(qn("c:spPr")).append(_build_grad_fill_element(gradient))
    return dpt


def _write_point_fill(series, ser_el, kind: str, index: int, override: dict, series_def: dict,
                      rgb: RGBColor) -> None:
    """A bar, pie or donut point's fill (a gradient, else a colour), and on a bar its
    border and opacity (point → series). A bar point with only a border or an
    opacity gets a ``c:dPt`` filled with the series colour."""
    gradient = override.get("gradient")
    color = override.get("color")
    written = False
    if applies("point.gradient", kind) and is_gradient(gradient):
        try:
            dpt = _gradient_point(index, gradient)
        except Exception:  # a stop or angle _build_grad_fill_element cannot write
            dpt = None
        if dpt is not None:
            # A point that already has a c:dPt (a slice colour) gets the gradient one in its slot (#745)
            old = _dpt(ser_el, index)
            if old is not None:
                ser_el.replace(old, dpt)
            else:
                _insert_point_in_order(ser_el, dpt)
            written = True
    if not written and applies("point.color", kind) and is_hex_color(color):
        try:
            fill = series.points[index].format.fill
        except IndexError:  # past this series' categories
            return
        fill.solid()
        fill.fore_color.rgb = _rgb(color)
        written = True
    if kind in ("pie", "donut"):
        return  # write_slice_looks writes every slice's border and opacity
    look = ((applies("point.opacity", kind) and _opacity(override) is not None)
            or any(override.get(k) is not None for k in _BORDER_KEYS if applies(f"point.{k}", kind)))
    if not written and look:
        try:
            fill = series.points[index].format.fill
        except IndexError:
            return
        fill.solid()
        fill.fore_color.rgb = rgb
        written = True
    dpt = _dpt(ser_el, index) if written else None
    if dpt is not None:
        _write_point_look(dpt, series_def, override, f"#{rgb}")


def _write_point_marker(series, k: int, elem: dict, series_def: dict, override: dict, rgb: RGBColor) -> None:
    """A line, radar or scatter point's marker (``c:dPt/c:marker``), written whole.

    Only a point with a ``color``, a ``marker`` or an ``opacity`` gets one. Its border
    is the point's ``color``, else the series colour; the rest is the marker resolved
    point → series → chart, its fill at the opacity resolved point → series. A point
    whose resolved shape is ``none`` draws nothing: it gets a ``c:symbol val="none"``
    only when it hides the marker its series draws.
    """
    color = override.get("color")
    marker = override.get("marker")
    has_color = is_hex_color(color)
    if not has_color and not isinstance(marker, dict) and _opacity(override) is None:
        return
    resolved = resolve_marker(elem, series_def, override)
    if resolved["shape"] == "none":
        own_none = isinstance(marker, dict) and marker.get("shape") == "none"
        if own_none and resolve_marker(elem, series_def)["shape"] != "none":
            series.points[k].marker.style = XL_MARKER_STYLE.NONE
        return
    _write_marker(series.points[k].marker, resolved, _rgb(color) if has_color else rgb,
                  _opacity(override, series_def))


def _point_dlbl(series, k: int):
    """The point's ``c:dLbl`` in the series' ``c:dLbls``, made by python-pptx in index order."""
    return series._element.get_or_add_dLbls().get_or_add_dLbl_for_point(k)


def _set_number_format(dlbl, number_format: str) -> None:
    """Put a ``c:numFmt`` (not linked to the source) where ``CT_DLbl`` orders it."""
    for old in dlbl.findall(qn("c:numFmt")):
        dlbl.remove(old)
    num_fmt = etree.Element(qn("c:numFmt"))
    num_fmt.set("formatCode", number_format)
    num_fmt.set("sourceLinked", "0")
    before = {qn(t) for t in _DLBL_AFTER_NUMFMT}
    for i, child in enumerate(dlbl):
        if child.tag in before:
            dlbl.insert(i, num_fmt)
            return
    dlbl.append(num_fmt)


def _write_point_label(series, k: int, labels: dict | None, series_labels: dict | None,
                       text: tuple, series_text: tuple) -> None:
    """A point's ``c:dLbl`` when its resolved labels or text differ from the series'.

    A point without labels on a series with labels keeps only ``c:idx`` and
    ``c:delete val="1"``. Any other point label is written whole (a ``c:dLbl`` does
    not inherit the series' ``c:dLbls``): its text with the resolved text on every
    run, or its ``show*``, ``c:numFmt`` and text; its position, box and separator.
    """
    if labels == series_labels and (labels is None or text == series_text):
        return
    if labels is None:
        if series_labels is None:
            return
        dlbl = _point_dlbl(series, k)
        for child in list(dlbl):
            if child.tag != qn("c:idx"):
                dlbl.remove(child)
        etree.SubElement(dlbl, qn("c:delete")).set("val", "1")
        return
    resolved, ea = text
    data_label = series.points[k].data_label
    if "text" in labels:
        text_frame = data_label.text_frame
        text_frame.text = labels["text"]
        for paragraph in text_frame.paragraphs:
            for run in paragraph.runs:
                apply_run_text(run, resolved, ea=ea)
        dlbl = _point_dlbl(series, k)
    else:
        apply_text(data_label.font, resolved, ea=ea)
        dlbl = _point_dlbl(series, k)
        content = labels["content"]
        for name, tag in _SHOW_TAGS:
            show = dlbl.find(qn(tag))
            if show is None:
                show = etree.SubElement(dlbl, qn(tag))
            show.set("val", "1" if name in content else "0")
        if "numberFormat" in labels:
            _set_number_format(dlbl, labels["numberFormat"])
    if "position" in labels:
        data_label.position = XL_DATA_LABEL_POSITION.from_xml(LABEL_POSITION_TO_OOXML[labels["position"]])
    _write_label_box(dlbl, labels, _DLBL_AFTER_SPPR)
    _write_separator(dlbl, labels, _DLBL_AFTER_SEPARATOR)


def write_point_overrides(series, kind: str, elem: dict, series_def: dict, rgb: RGBColor, series_index: int,
                          text) -> None:
    """The ``pointOverrides`` of a series.

    Bar kinds, pie and donut: the point's fill (a gradient, else a colour) and on
    bars its border and opacity. Line, radar and scatter: the point's marker. Every
    kind: the point's data label. A scatter override's JSON index is mapped to the
    plotted point (``plotted_index``); an override of a point that is not plotted is
    skipped. ``text(place, **where)`` gives a resolved text and its ``a:ea``.
    """
    overrides = series_def.get("pointOverrides")
    if not isinstance(overrides, dict):
        return
    ser_el = series._element
    plotted = plotted_index(series_def.get("points")) if kind == "scatter" else None
    series_labels = resolve_data_labels(elem, series_def)
    series_text = text("dataLabels", series=series_index)
    for index, override in _point_keys(overrides, point_index_limit(elem, series_def)):
        k = index if plotted is None else plotted.get(index)
        if k is None:
            continue
        if kind in _MARKER_KINDS:
            _write_point_marker(series, k, elem, series_def, override, rgb)
        else:
            _write_point_fill(series, ser_el, kind, k, override, series_def, rgb)
        if "dataLabel" in override:
            try:
                _write_point_label(series, k, resolve_data_labels(elem, series_def, override), series_labels,
                                   text("dataLabels", series=series_index, point=index), series_text)
            except IndexError:  # past this series' categories
                continue
