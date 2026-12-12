# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Chart axes: find them by position and write the ``xAxis`` / ``yAxis`` fields.

``xAxis`` is the axis that runs across the plot (``c:axPos`` b/t) and ``yAxis``
the one that runs up (l/r), whatever kind of axis OOXML calls it: on a horizontal
bar ``xAxis`` holds the values. The converter finds the axes with the same
``axes_by_position``, so both sides agree on which JSON key an axis is.
"""
from lxml import etree
from pptx.chart.axis import CategoryAxis, DateAxis, ValueAxis
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_TICK_MARK
from pptx.oxml.ns import qn
from pptx.util import Pt

from sdpm.engine.schema.chart_model import applies, axis_roles, is_number
from sdpm.utils.text import needs_ja_lang, normalize_spacing

# OOXML child elements that follow c:spPr / c:majorGridlines in each axis type.
_AXIS_AFTER_SPPR = (
    "c:txPr",
    "c:crossAx",
    "c:crosses",
    "c:crossesAt",
    "c:auto",
    "c:lblAlgn",
    "c:lblOffset",
    "c:tickLblSkip",
    "c:tickMarkSkip",
    "c:noMultiLvlLbl",
    "c:crossBetween",
    "c:majorUnit",
    "c:minorUnit",
    "c:dispUnits",
    "c:extLst",
)
_AXIS_AFTER_MAJOR_GRIDLINES = (
    "c:minorGridlines",
    "c:title",
    "c:numFmt",
    "c:majorTickMark",
    "c:minorTickMark",
    "c:tickLblPos",
    "c:spPr",
    *_AXIS_AFTER_SPPR,
)

_AXIS_CLASSES = {qn("c:catAx"): CategoryAxis, qn("c:valAx"): ValueAxis, qn("c:dateAx"): DateAxis}


def _insert_in_order(parent, tag_name: str, before_tags: tuple[str, ...]):
    """Return existing child `tag_name`, or insert a new one before the first tag in `before_tags`."""
    tag = qn(tag_name)
    existing = parent.find(tag)
    if existing is not None:
        return existing
    el = etree.Element(tag)
    before = {qn(t) for t in before_tags}
    for idx, child in enumerate(parent):
        if child.tag in before:
            parent.insert(idx, el)
            return el
    parent.append(el)
    return el


def axes_by_position(chart) -> dict:
    """The chart's axes keyed ``xAxis`` (``c:axPos`` b/t) and ``yAxis`` (l/r).

    Each is python-pptx's ``CategoryAxis`` / ``ValueAxis`` / ``DateAxis`` around the
    axis element, so the scale and gridline API works on the axis the JSON key
    names. ``{}`` for a chart without axes (pie, donut); the first axis at a
    position wins when a chart has more than one there.
    """
    plot_area = chart._chartSpace.find(f".//{qn('c:plotArea')}")
    axes: dict = {}
    if plot_area is None:
        return axes
    for el in plot_area:
        axis_class = _AXIS_CLASSES.get(el.tag)
        if axis_class is None:
            continue
        pos = el.find(qn("c:axPos"))
        key = "xAxis" if pos is not None and pos.get("val") in ("b", "t") else "yAxis"
        axes.setdefault(key, axis_class(el))
    return axes


def write_font(font, spec: dict) -> None:
    """Write a resolved text object (``size`` pt, ``color`` ``#RRGGBB``, ``family``) to a python-pptx Font."""
    if "size" in spec:
        font.size = Pt(spec["size"])
    if "color" in spec:
        font.color.rgb = RGBColor.from_string(spec["color"].lstrip("#"))
    if "family" in spec:
        font.name = spec["family"]


def kind_axis_roles(kind: str) -> dict | None:
    """``axis_roles`` for a chart kind (one of ``chart_model.KINDS``)."""
    horizontal = kind in ("barHorizontal", "barStackedHorizontal")
    return axis_roles("bar" if kind.startswith("bar") else kind, horizontal)


def default_gridlines(kind: str, axis_name: str) -> bool:
    """Whether an axis draws major gridlines when its ``gridlines`` is not written.

    The value axis does; on a scatter chart, where both axes hold values, only
    ``yAxis`` does. The category axis does not.
    """
    if kind == "scatter":
        return axis_name == "yAxis"
    roles = kind_axis_roles(kind)
    return bool(roles) and roles[axis_name] == "value"


def _numeric_scale(axis_def: dict) -> dict:
    """The valid ``min`` / ``max`` / ``majorUnit`` of an axis object.

    Each must be a finite number and ``majorUnit`` positive; when both bounds are
    valid but ``min`` is not below ``max``, neither is written (the axis scales itself).
    """
    scale = {k: axis_def[k] for k in ("min", "max") if is_number(axis_def.get(k))}
    if "min" in scale and "max" in scale and scale["min"] >= scale["max"]:
        scale = {}
    if is_number(axis_def.get("majorUnit")) and axis_def["majorUnit"] > 0:
        scale["majorUnit"] = axis_def["majorUnit"]
    return scale


def write_axis_title(axis, name: str, title: str, font: dict) -> None:
    """Write an axis title: one paragraph per ``\n`` line, ``font`` on every run.

    A ``yAxis`` title runs up the axis: Japanese text stands upright in a vertical
    line (``vert="eaVert"``), other text is turned 90° (``rot="-5400000"``,
    ``vert="horz"``, the form PowerPoint writes).
    """
    text_frame = axis.axis_title.text_frame
    text_frame.text = title
    for paragraph in text_frame.paragraphs:
        for run in paragraph.runs:
            write_font(run.font, font)
    if name != "yAxis":
        return
    body_pr = text_frame._txBody.find(qn("a:bodyPr"))
    if needs_ja_lang(title):
        body_pr.attrib.pop("rot", None)
        body_pr.set("vert", "eaVert")
    else:
        body_pr.set("rot", "-5400000")
        body_pr.set("vert", "horz")


def _set_line(axis_el, build) -> None:
    """Replace the axis line (``c:spPr/a:ln``) with a new one filled by ``build(ln)``."""
    sp_pr = _insert_in_order(axis_el, "c:spPr", _AXIS_AFTER_SPPR)
    for old in sp_pr.findall(qn("a:ln")):
        sp_pr.remove(old)
    build(etree.SubElement(sp_pr, qn("a:ln")))


def write_axes(chart, elem: dict, kind: str, look: dict) -> None:
    """Write ``xAxis`` / ``yAxis`` on a chart with axes.

    ``look`` holds the validated drawing values: ``gridlineColor`` / ``axisColor``
    (``RRGGBB``), ``gridlineWidth`` / ``axisWidth`` (EMU strings), ``gridlineDash``
    (an ``a:prstDash`` value), ``themeAxisLine`` (draw today's subtle axis line),
    ``tickFont`` (the tick-label text object), ``axisTitleFont`` (axis name → the
    title's text object) and ``autoSpacing`` (space CJK and Latin in the titles).
    """
    axes = axes_by_position(chart)
    roles = kind_axis_roles(kind)
    for name, axis in axes.items():
        axis_def = elem.get(name)
        axis_def = axis_def if isinstance(axis_def, dict) else {}
        axis_el = axis._element
        numeric = roles[name] == "value"

        if numeric:
            scale = _numeric_scale(axis_def) if applies(f"{name}.min", kind) else {}
            if "min" in scale:
                axis.minimum_scale = scale["min"]
            if "max" in scale:
                axis.maximum_scale = scale["max"]
            if "majorUnit" in scale and isinstance(axis, ValueAxis):
                axis.major_unit = scale["majorUnit"]

        if applies(f"{name}.gridlines", kind):
            gridlines = axis_def.get("gridlines")
            if not isinstance(gridlines, bool):
                gridlines = default_gridlines(kind, name)
            if gridlines:
                major = _insert_in_order(axis_el, "c:majorGridlines", _AXIS_AFTER_MAJOR_GRIDLINES)
                gl_sp_pr = major.find(qn("c:spPr"))
                if gl_sp_pr is None:
                    gl_sp_pr = etree.SubElement(major, qn("c:spPr"))
                for child in list(gl_sp_pr):
                    gl_sp_pr.remove(child)
                ln = etree.SubElement(gl_sp_pr, qn("a:ln"))
                ln.set("w", look["gridlineWidth"])
                etree.SubElement(etree.SubElement(ln, qn("a:solidFill")), qn("a:srgbClr")).set(
                    "val", look["gridlineColor"])
                etree.SubElement(ln, qn("a:prstDash")).set("val", look["gridlineDash"])
            else:
                for gl in axis_el.findall(qn("c:majorGridlines")):
                    axis_el.remove(gl)

        # Axis line: subtle solid (kept from the extracted XML for a round trip)
        if look["themeAxisLine"]:
            def _theme_line(ln):
                ln.set("w", look["axisWidth"])
                etree.SubElement(etree.SubElement(ln, qn("a:solidFill")), qn("a:srgbClr")).set(
                    "val", look["axisColor"])
            _set_line(axis_el, _theme_line)
        # An explicit "no axis line" always wins (independent of theming)
        if applies(f"{name}.line", kind) and axis_def.get("line") == "none":
            _set_line(axis_el, lambda ln: etree.SubElement(ln, qn("a:noFill")))

        title = axis_def.get("title")
        if applies(f"{name}.title", kind) and isinstance(title, str) and title:
            if look.get("autoSpacing"):
                title = normalize_spacing(title)
            write_axis_title(axis, name, title, look["axisTitleFont"][name])
        else:
            axis.has_title = False
        if look["tickFont"]:
            write_font(axis.tick_labels.font, look["tickFont"])

        if applies(f"{name}.tickMark", kind) and axis_def.get("tickMark") == "none":
            axis.major_tick_mark = XL_TICK_MARK.NONE
            axis.minor_tick_mark = XL_TICK_MARK.NONE

        if numeric:
            minor = axis_el.find(qn("c:minorGridlines"))
            if minor is not None:
                axis_el.remove(minor)
