# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""The chart frame: text, fill and line, the title, the legend font, the chart and
plot areas, and the donut's centre label.

Every text the chart builder writes (title, axis titles, tick labels, legend, data
labels, centre label) goes through ``apply_text`` / ``apply_run_text``, and every
fill-and-line object (chart area, plot area, label box) through ``apply_area``.
"""
import sys

from lxml import etree
from pptx.dml.color import RGBColor
from pptx.oxml.ns import qn
from pptx.util import Pt

from sdpm.engine.schema.chart_model import (
    DASH_TO_OOXML,
    LEGEND_POSITIONS,
    center_label_geometry,
    center_label_lines,
    is_opacity,
    resolve_border,
    valid_area,
)
from sdpm.utils import xml_safe
from sdpm.utils.text import needs_ja_lang

_CHARTSPACE_AFTER_SPPR = (
    "c:txPr",
    "c:externalData",
    "c:printSettings",
    "c:userShapes",
    "c:extLst",
)
_PLOTAREA_AFTER_SPPR = ("c:extLst",)

_CDR = "http://schemas.openxmlformats.org/drawingml/2006/chartDrawing"
_C = "http://schemas.openxmlformats.org/drawingml/2006/chart"
_A = "http://schemas.openxmlformats.org/drawingml/2006/main"

#: The name that marks the centre label's text box in the chart's drawing part.
CENTER_LABEL_NAME = "sdpm-centerLabel"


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


def _set_east_asian_font(r_pr, typeface: str | None) -> None:
    """``a:ea typeface`` right after ``a:latin`` (the order of CT_TextCharacterProperties)."""
    if not typeface:
        return
    ea = r_pr.find(qn("a:ea"))
    if ea is None:
        ea = etree.Element(qn("a:ea"))
        latin = r_pr.find(qn("a:latin"))
        if latin is not None:
            latin.addnext(ea)
        else:
            r_pr.append(ea)
    ea.set("typeface", typeface)


def apply_text(font, resolved: dict, *, ea: str | None = None) -> None:
    """Write a resolved text object to a python-pptx ``Font`` (an ``a:defRPr`` or ``a:rPr``).

    ``size`` (pt), ``bold``, ``italic``, ``color`` (``#RRGGBB``) and ``family``
    (``a:latin``) as far as ``resolved`` has them; then ``a:ea`` (``ea``) after ``a:latin``.
    """
    if "size" in resolved:
        font.size = Pt(resolved["size"])
    if "bold" in resolved:
        font.bold = resolved["bold"]
    if "italic" in resolved:
        font.italic = resolved["italic"]
    if "color" in resolved:
        font.color.rgb = RGBColor.from_string(resolved["color"].lstrip("#"))
    if "family" in resolved:
        font.name = resolved["family"]
    _set_east_asian_font(font._rPr, ea)


def apply_run_text(run, resolved: dict, *, ea: str | None = None) -> None:
    """``apply_text`` on a run's ``a:rPr``, tagged ``lang="ja-JP"`` when the run is Japanese."""
    apply_text(run.font, resolved, ea=ea)
    if needs_ja_lang(run.text):
        run.font._rPr.set("lang", "ja-JP")


def _solid_fill(parent, hex_color: str, opacity=None):
    fill = etree.SubElement(parent, qn("a:solidFill"))
    clr = etree.SubElement(fill, qn("a:srgbClr"))
    clr.set("val", hex_color.lstrip("#").upper())
    set_alpha(clr, opacity)
    return fill


def set_alpha(clr, opacity) -> None:
    """An ``a:alpha`` on a colour element for an opacity below 1 (none for 1 or an invalid value)."""
    for old in clr.findall(qn("a:alpha")):
        clr.remove(old)
    if is_opacity(opacity) and opacity < 1:
        etree.SubElement(clr, qn("a:alpha")).set("val", str(int(round(opacity * 100000))))


def write_border(sp_pr, border) -> None:
    """Replace the ``a:ln`` of a ``c:spPr`` with a resolved border (``chart_model.resolve_border``).

    ``None`` removes it, ``"none"`` writes ``a:ln/a:noFill``, a dict its width, colour and dash.
    """
    for old in sp_pr.findall(qn("a:ln")):
        sp_pr.remove(old)
    if border is None:
        return
    ln = etree.Element(qn("a:ln"))
    if border == "none":
        etree.SubElement(ln, qn("a:noFill"))
    else:
        ln.set("w", str(int(round(border["width"] * 12700))))
        _solid_fill(ln, border["color"])
        if border["dash"] != "solid":
            etree.SubElement(ln, qn("a:prstDash")).set("val", DASH_TO_OOXML[border["dash"]])
    # CT_ShapeProperties: the fill comes before a:ln, effects and the rest after it
    after = {qn(t) for t in ("a:effectLst", "a:effectDag", "a:scene3d", "a:sp3d", "a:extLst")}
    for idx, child in enumerate(sp_pr):
        if child.tag in after:
            sp_pr.insert(idx, ln)
            return
    sp_pr.append(ln)


def apply_area(sp_pr, keys: dict, *, default_fill: str | None = None) -> None:
    """Write a fill-and-line object into a ``c:spPr``, emptying it first.

    ``keys`` holds the valid ``fill`` / ``opacity`` / ``line`` / ``lineWidth`` /
    ``dashStyle``; ``fill`` falls back to ``default_fill`` (``"none"`` writes
    ``a:noFill``, ``None`` no fill). The border has no default colour: it is drawn
    only with a ``line``.
    """
    for child in list(sp_pr):
        sp_pr.remove(child)
    fill = keys.get("fill", default_fill)
    if fill == "none":
        etree.SubElement(sp_pr, qn("a:noFill"))
    elif fill:
        _solid_fill(sp_pr, fill, keys.get("opacity"))
    write_border(sp_pr, resolve_border(keys, None))


def write_title(chart, title: str, text: tuple[dict, str | None], position: str | None) -> None:
    """The chart title: one paragraph per ``\\n`` line, the resolved text on every run.

    ``position`` ``"topLeft"`` puts it at the frame's top left: python-pptx's empty
    ``c:title/c:layout`` becomes a ``c:manualLayout`` (``edge`` x 0, y 0) and
    ``c:overlay`` is ``0``.
    """
    resolved, ea = text
    chart.has_title = True
    text_frame = chart.chart_title.text_frame
    text_frame.text = title
    for paragraph in text_frame.paragraphs:
        for run in paragraph.runs:
            apply_run_text(run, resolved, ea=ea)
    if position != "topLeft":
        return
    title_el = chart._chartSpace.find(f"{qn('c:chart')}/{qn('c:title')}")
    layout = etree.Element(qn("c:layout"))
    manual = etree.SubElement(layout, qn("c:manualLayout"))
    for tag, val in (("xMode", "edge"), ("yMode", "edge"), ("x", "0"), ("y", "0")):
        etree.SubElement(manual, qn(f"c:{tag}")).set("val", val)
    old = title_el.find(qn("c:layout"))
    if old is not None:
        title_el.replace(old, layout)
    else:
        title_el.find(qn("c:tx")).addnext(layout)
    overlay = title_el.find(qn("c:overlay"))
    if overlay is None:
        overlay = etree.Element(qn("c:overlay"))
        layout.addnext(overlay)
    overlay.set("val", "0")


def write_areas(chart, style: dict) -> None:
    """``style.chartArea`` / ``style.plotArea`` into ``c:chartSpace/c:spPr`` / ``c:plotArea/c:spPr``.

    A fill that is not written stays ``a:noFill`` (the transparent chart of today).
    """
    sp_pr = _insert_in_order(chart._chartSpace, "c:spPr", _CHARTSPACE_AFTER_SPPR)
    apply_area(sp_pr, valid_area(style.get("chartArea")), default_fill="none")
    plot_area = chart._chartSpace.find(f".//{qn('c:plotArea')}")
    if plot_area is not None:
        pa_sp_pr = _insert_in_order(plot_area, "c:spPr", _PLOTAREA_AFTER_SPPR)
        apply_area(pa_sp_pr, valid_area(style.get("plotArea")), default_fill="none")


def _center_label_anchor(geometry: dict, lines: list[tuple[str, dict, str | None]], shape_id: int):
    """The ``cdr:relSizeAnchor`` text box of the centre label."""
    x0, y0, x1, y1 = geometry["box"]
    anchor = etree.Element(f"{{{_CDR}}}relSizeAnchor", nsmap={"cdr": _CDR, "a": _A})
    for tag, (x, y) in (("from", (x0, y0)), ("to", (x1, y1))):
        corner = etree.SubElement(anchor, f"{{{_CDR}}}{tag}")
        etree.SubElement(corner, f"{{{_CDR}}}x").text = f"{x:.4f}"
        etree.SubElement(corner, f"{{{_CDR}}}y").text = f"{y:.4f}"
    sp = etree.SubElement(anchor, f"{{{_CDR}}}sp", macro="", textlink="")
    nv = etree.SubElement(sp, f"{{{_CDR}}}nvSpPr")
    etree.SubElement(nv, f"{{{_CDR}}}cNvPr", id=str(shape_id), name=CENTER_LABEL_NAME)
    etree.SubElement(nv, f"{{{_CDR}}}cNvSpPr", txBox="1")
    sp_pr = etree.SubElement(sp, f"{{{_CDR}}}spPr")
    xfrm = etree.SubElement(sp_pr, f"{{{_A}}}xfrm")
    etree.SubElement(xfrm, f"{{{_A}}}off", x="0", y="0")
    etree.SubElement(xfrm, f"{{{_A}}}ext", cx="0", cy="0")
    geom = etree.SubElement(sp_pr, f"{{{_A}}}prstGeom", prst="rect")
    etree.SubElement(geom, f"{{{_A}}}avLst")
    etree.SubElement(sp_pr, f"{{{_A}}}noFill")
    ln = etree.SubElement(sp_pr, f"{{{_A}}}ln")
    etree.SubElement(ln, f"{{{_A}}}noFill")
    body = etree.SubElement(sp, f"{{{_CDR}}}txBody")
    etree.SubElement(body, f"{{{_A}}}bodyPr", wrap="square", lIns="0", tIns="0", rIns="0", bIns="0",
                     anchor="ctr")
    etree.SubElement(body, f"{{{_A}}}lstStyle")
    for text, resolved, ea in lines:
        p = etree.SubElement(body, f"{{{_A}}}p")
        etree.SubElement(p, f"{{{_A}}}pPr", algn="ctr")
        r = etree.SubElement(p, f"{{{_A}}}r")
        r_pr = etree.SubElement(r, f"{{{_A}}}rPr")
        if needs_ja_lang(text):
            r_pr.set("lang", "ja-JP")
        if "size" in resolved:
            r_pr.set("sz", str(int(round(resolved["size"] * 100))))
        for key, attr in (("bold", "b"), ("italic", "i")):
            if key in resolved:
                r_pr.set(attr, "1" if resolved[key] else "0")
        if "color" in resolved:
            _solid_fill(r_pr, resolved["color"])
        if "family" in resolved:
            etree.SubElement(r_pr, f"{{{_A}}}latin", typeface=resolved["family"])
        _set_east_asian_font(r_pr, ea)
        etree.SubElement(r, f"{{{_A}}}t").text = text
    return anchor


def _write_plot_layout(chart, plot: tuple) -> None:
    """The plot area as a fixed inner square: ``c:plotArea/c:layout/c:manualLayout`` (first child)."""
    plot_area = chart._chartSpace.find(f".//{qn('c:plotArea')}")
    if plot_area is None:
        return
    layout = etree.Element(qn("c:layout"))
    manual = etree.SubElement(layout, qn("c:manualLayout"))
    x, y, w, h = plot
    for tag, val in (("layoutTarget", "inner"), ("xMode", "edge"), ("yMode", "edge"),
                     ("x", f"{x:.4f}"), ("y", f"{y:.4f}"), ("w", f"{w:.4f}"), ("h", f"{h:.4f}")):
        etree.SubElement(manual, qn(f"c:{tag}")).set("val", val)
    old = plot_area.find(qn("c:layout"))
    if old is not None:
        plot_area.replace(old, layout)
    else:
        plot_area.insert(0, layout)


def write_center_label(chart, elem: dict, user_shapes_xml: str | None, *, text, size: tuple,
                       rebuild: bool) -> str | None:
    """The donut's ``centerLabel``: the drawing part XML to attach (§5.6).

    The text box (``cdr:relSizeAnchor``, named ``sdpm-centerLabel``) sits on the
    hole of the plot square ``center_label_geometry`` gives; on the rebuild path
    the plot area is fixed to that square too (a restored chart keeps the layout
    of its ``_chartXml``). The box is added to ``user_shapes_xml`` (the chart's
    other text boxes), or makes a new drawing. ``text(line)`` gives the resolved
    text and ``a:ea`` of a line. Returns ``user_shapes_xml`` unchanged when there
    is no valid line, or when ``user_shapes_xml`` cannot be read (with a warning).
    """
    lines = center_label_lines(elem)
    if not lines:
        return user_shapes_xml
    style = elem.get("style") if isinstance(elem.get("style"), dict) else {}
    position = style.get("legendPosition")
    position = position if isinstance(position, str) and position in LEGEND_POSITIONS else "bottom"
    geometry = center_label_geometry(size[0], size[1], bool(elem.get("legend", True)), position,
                                     elem.get("holeSize"))
    if user_shapes_xml:
        try:
            root = xml_safe.fromstring(user_shapes_xml.encode("utf-8"))
        except Exception as err:
            print(f"Warning: chart user shapes could not be read, centerLabel skipped: {err}", file=sys.stderr)
            return user_shapes_xml
    else:
        root = etree.Element(f"{{{_C}}}userShapes", nsmap={"c": _C, "cdr": _CDR, "a": _A})
    if rebuild:
        _write_plot_layout(chart, geometry["plot"])
    ids = [int(el.get("id")) for el in root.iter(f"{{{_CDR}}}cNvPr") if (el.get("id") or "").isdigit()]
    rows = [(line_text, *text(i)) for i, line_text in lines]
    root.append(_center_label_anchor(geometry, rows, max(ids, default=1) + 1))
    return etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True).decode("utf-8")
