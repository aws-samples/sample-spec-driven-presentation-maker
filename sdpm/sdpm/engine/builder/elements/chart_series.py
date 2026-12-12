"""Chart series and points: colour, line, marker, data labels, legend entries and point overrides."""
from lxml import etree
from pptx.chart.datalabel import DataLabels
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_DATA_LABEL_POSITION, XL_MARKER_STYLE
from pptx.enum.dml import MSO_LINE_DASH_STYLE
from pptx.oxml import parse_xml
from pptx.oxml.ns import nsdecls, qn
from pptx.util import Pt

from sdpm.engine.builder.elements.chart_axes import write_font
from sdpm.engine.builder.formatting import _build_grad_fill_element
from sdpm.engine.schema.chart_model import (
    DASH_TO_OOXML,
    LABEL_POSITION_TO_OOXML,
    applies,
    is_gradient,
    is_hex_color,
    legend_entry_index,
    plotted_index,
    point_index_limit,
    resolve_data_labels,
    resolve_marker,
    resolve_series_value,
)

# CT_BarSer and CT_AreaSer order a series' dPt* before dLbls, trendline, errBars, cat and val.
_SERIES_AFTER_DPT = (
    'c:dLbls', 'c:trendline', 'c:errBars', 'c:cat', 'c:val', 'c:shape', 'c:extLst',
)

# CT_DLbl: the children a c:numFmt comes before.
_DLBL_AFTER_NUMFMT = (
    'c:spPr', 'c:txPr', 'c:dLblPos', 'c:showLegendKey', 'c:showVal', 'c:showCatName', 'c:showSerName',
    'c:showPercent', 'c:showBubbleSize', 'c:separator', 'c:extLst',
)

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


def _write_marker(marker, resolved: dict, border: RGBColor) -> None:
    """A resolved marker on a python-pptx ``Marker`` (a series' or a point's).

    The border is ``border`` at the resolved ``lineWidth``; the fill is ``"none"``
    (no fill), the resolved colour, or else the border colour.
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
    marker.format.line.color.rgb = border
    marker.format.line.width = Pt(resolved["lineWidth"])


def write_series_look(series, kind: str, elem: dict, series_def: dict, rgb: RGBColor) -> None:
    """The series' own drawing: line and marker (line, radar, scatter) or fill (bar, area)."""
    if kind in ("line", "radar"):
        series.format.line.color.rgb = rgb
        series.format.line.width = Pt(resolve_series_value("lineWidth", elem, series_def, kind))
        dash = resolve_series_value("dashStyle", elem, series_def, kind)
        if dash != "solid":
            series.format.line.dash_style = MSO_LINE_DASH_STYLE.from_xml(DASH_TO_OOXML[dash])
    if kind in _MARKER_KINDS:
        # A scatter series keeps python-pptx's no-fill line: markers only
        _write_marker(series.marker, resolve_marker(elem, series_def), rgb)
    elif kind not in ("pie", "donut"):
        series.format.fill.solid()
        series.format.fill.fore_color.rgb = rgb
        # Subtle border on bars for definition
        series.format.line.color.rgb = rgb
        series.format.line.width = Pt(0)


def write_slice_palette(series, palette: list[str]) -> None:
    """Colour every slice of a pie or donut series from the palette (``RRGGBB``)."""
    for j, point in enumerate(series.points):
        point.format.fill.solid()
        point.format.fill.fore_color.rgb = RGBColor.from_string(palette[j % len(palette)])


def write_data_labels(series, kind: str, elem: dict, series_def: dict, font: dict) -> None:
    """The series' data labels (``c:ser/c:dLbls``), resolved chart → series.

    python-pptx creates a series' ``c:dLbls`` with every ``show*`` off, so each is
    set. The same element on a scatter series too (python-pptx's ``XySeries`` has
    no ``data_labels``).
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
    if font:
        write_font(data_labels.font, font)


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


def _write_point_fill(series, ser_el, kind: str, index: int, override: dict) -> None:
    """A bar, pie or donut point's fill: a gradient, else a colour."""
    gradient = override.get("gradient")
    if applies("point.gradient", kind) and is_gradient(gradient):
        try:
            dpt = _gradient_point(index, gradient)
        except Exception:  # a stop or angle _build_grad_fill_element cannot write
            dpt = None
        if dpt is not None:
            # A point that already has a c:dPt (a slice colour) gets the gradient one in its slot (#745)
            old = next((p for p in ser_el.findall(qn("c:dPt"))
                        if p.find(qn("c:idx")) is not None
                        and p.find(qn("c:idx")).get("val") == str(index)), None)
            if old is not None:
                ser_el.replace(old, dpt)
            else:
                _insert_point_in_order(ser_el, dpt)
            return
    color = override.get("color")
    if applies("point.color", kind) and is_hex_color(color):
        try:
            fill = series.points[index].format.fill
        except IndexError:  # past this series' categories
            return
        fill.solid()
        fill.fore_color.rgb = _rgb(color)


def _write_point_marker(series, k: int, elem: dict, series_def: dict, override: dict, rgb: RGBColor) -> None:
    """A line, radar or scatter point's marker (``c:dPt/c:marker``), written whole.

    Only a point with a ``color`` or a ``marker`` gets one. Its border is the point's
    ``color``, else the series colour; the rest is the marker resolved point →
    series → chart. A point whose resolved shape is ``none`` draws nothing: it gets
    a ``c:symbol val="none"`` only when it hides the marker its series draws.
    """
    color = override.get("color")
    marker = override.get("marker")
    has_color = is_hex_color(color)
    if not has_color and not isinstance(marker, dict):
        return
    resolved = resolve_marker(elem, series_def, override)
    if resolved["shape"] == "none":
        own_none = isinstance(marker, dict) and marker.get("shape") == "none"
        if own_none and resolve_marker(elem, series_def)["shape"] != "none":
            series.points[k].marker.style = XL_MARKER_STYLE.NONE
        return
    _write_marker(series.points[k].marker, resolved, _rgb(color) if has_color else rgb)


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


def _write_point_label(series, k: int, labels: dict | None, series_labels: dict | None, font: dict) -> None:
    """A point's ``c:dLbl`` when its resolved labels differ from the series'.

    A point without labels on a series with labels keeps only ``c:idx`` and
    ``c:delete val="1"``. Any other point label is written whole (a ``c:dLbl`` does
    not inherit the series' ``c:dLbls``): its text with ``font`` on every run, or
    its ``show*``, ``c:numFmt`` and ``font``; and its position.
    """
    if labels == series_labels:
        return
    if labels is None:
        dlbl = _point_dlbl(series, k)
        for child in list(dlbl):
            if child.tag != qn("c:idx"):
                dlbl.remove(child)
        etree.SubElement(dlbl, qn("c:delete")).set("val", "1")
        return
    data_label = series.points[k].data_label
    if "text" in labels:
        text_frame = data_label.text_frame
        text_frame.text = labels["text"]
        for paragraph in text_frame.paragraphs:
            for run in paragraph.runs:
                write_font(run.font, font)
        dlbl = _point_dlbl(series, k)
    else:
        write_font(data_label.font, font)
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


def write_point_overrides(series, kind: str, elem: dict, series_def: dict, rgb: RGBColor, label_font: dict) -> None:
    """The ``pointOverrides`` of a series.

    Bar kinds, pie and donut: the point's fill (a gradient, else a colour). Line,
    radar and scatter: the point's marker. Every kind: the point's data label. A
    scatter override's JSON index is mapped to the plotted point (``plotted_index``);
    an override of a point that is not plotted is skipped.
    """
    overrides = series_def.get("pointOverrides")
    if not isinstance(overrides, dict):
        return
    ser_el = series._element
    plotted = plotted_index(series_def.get("points")) if kind == "scatter" else None
    series_labels = resolve_data_labels(elem, series_def)
    for index, override in _point_keys(overrides, point_index_limit(elem, series_def)):
        k = index if plotted is None else plotted.get(index)
        if k is None:
            continue
        if kind in _MARKER_KINDS:
            _write_point_marker(series, k, elem, series_def, override, rgb)
        else:
            _write_point_fill(series, ser_el, kind, k, override)
        if "dataLabel" in override:
            try:
                _write_point_label(series, k, resolve_data_labels(elem, series_def, override),
                                   series_labels, label_font)
            except IndexError:  # past this series' categories
                continue
