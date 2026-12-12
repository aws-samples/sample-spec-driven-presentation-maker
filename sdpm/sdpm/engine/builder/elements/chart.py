# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Chart element."""
from pptx.dml.color import RGBColor

from sdpm.engine.builder.elements.chart_axes import write_axes
from sdpm.engine.builder.elements.chart_frame import (
    _insert_in_order,
    apply_text,
    write_areas,
    write_center_label,
    write_title,
)
from sdpm.engine.builder.elements.chart_series import (
    write_data_labels,
    write_legend_entries,
    write_point_overrides,
    write_series_look,
    write_slice_looks,
    write_slice_palette,
)
from sdpm.engine.schema.chart import is_xy_point, restores_chart_xml
from sdpm.engine.schema.chart_model import (
    DASH_STYLES,
    DASH_TO_OOXML,
    LEGEND_POSITIONS,
    TITLE_POSITIONS,
    chart_kind,
    default_text,
    east_asian_font,
    is_hex_color,
    is_int,
    is_line_width,
    muted_text,
    resolve_text,
)
from sdpm.utils import xml_safe

_XL_TYPES = {
    "bar": "COLUMN_CLUSTERED",
    "barStacked": "COLUMN_STACKED",
    "barHorizontal": "BAR_CLUSTERED",
    "barStackedHorizontal": "BAR_STACKED",
    # Markers are drawn or hidden per series (c:symbol), so line and radar
    # always use the marker type.
    "line": "LINE_MARKERS",
    "pie": "PIE",
    "donut": "DOUGHNUT",
    "radar": "RADAR_MARKERS",
    "area": "AREA",
    "scatter": "XY_SCATTER",
}

_BAR_KINDS = ("bar", "barHorizontal", "barStacked", "barStackedHorizontal")
_CLUSTERED_BAR_KINDS = ("bar", "barHorizontal")


def _style_value(style: dict, key: str, valid, default):
    """``style[key]`` when ``valid`` accepts it, else ``default`` (an invalid key falls back alone)."""
    value = style.get(key)
    return value if valid(value) else default


def _spaced_series(series_def, normalize):
    """A copy of a series with ``normalize`` applied to its name and its point label texts."""
    if not isinstance(series_def, dict):
        return series_def
    out = dict(series_def)
    if isinstance(out.get("name"), str):
        out["name"] = normalize(out["name"])
    overrides = out.get("pointOverrides")
    if isinstance(overrides, dict):
        spaced = {}
        for key, override in overrides.items():
            label = override.get("dataLabel") if isinstance(override, dict) else None
            if isinstance(label, dict) and isinstance(label.get("text"), str):
                override = {**override, "dataLabel": {**label, "text": normalize(label["text"])}}
            spaced[key] = override
        out["pointOverrides"] = spaced
    return out


def _spaced_center_label(elem: dict, normalize) -> dict:
    """A copy of ``elem`` with ``normalize`` applied to its ``centerLabel`` texts."""
    lines = elem.get("centerLabel")
    if not isinstance(lines, list):
        return elem
    spaced = [{**row, "text": normalize(row["text"])} if isinstance(row, dict) and isinstance(row.get("text"), str)
              else row for row in lines]
    return {**elem, "centerLabel": spaced}


_BARCHART_AFTER_OVERLAP = ("c:serLines", "c:axId", "c:extLst")
_BARCHART_AFTER_GAPWIDTH = ("c:overlap", *_BARCHART_AFTER_OVERLAP)


class ChartMixin:
    """Mixin providing chart element methods."""

    def _add_chart(self, slide, elem):
        """Add a native PPTX chart element."""
        from lxml import etree
        from pptx.oxml.ns import qn
        from pptx.enum.chart import XL_CHART_TYPE, XL_LEGEND_POSITION
        from pptx.chart.data import CategoryChartData, XyChartData

        # Unknown chartType values are built as a clustered bar (lint reports them)
        kind = chart_kind(elem) or "bar"
        categories = elem.get("categories", [])
        series_defs = elem.get("series", [])
        show_legend = elem.get("legend", True)
        smooth = elem.get("smooth", False)
        title = elem.get("title")
        style = elem.get("style")
        style = style if isinstance(style, dict) else {}
        # The JSON the text is written from (the fingerprint uses elem itself)
        spaced_elem = elem
        if getattr(self, "auto_spacing", True):
            # Same CJK↔Latin spacing as slide text: title, category and series names.
            from sdpm.utils.text import normalize_spacing
            if isinstance(title, str):
                title = normalize_spacing(title)
            categories = [normalize_spacing(c) if isinstance(c, str) else c for c in categories]
            series_defs = [_spaced_series(s, normalize_spacing) for s in series_defs]
            spaced_elem = _spaced_center_label(elem, normalize_spacing)

        xl_type = getattr(XL_CHART_TYPE, _XL_TYPES[kind])
        # A stacked area is the one stacked variant chart_kind does not name.
        if kind == "area" and elem.get("stacked") in (True,):
            xl_type = XL_CHART_TYPE.AREA_STACKED

        # Build chart data
        if kind == "scatter":
            # A scatter series is [x, y] points; it has no categories.
            # A point that is not two numbers is skipped (lint reports it).
            chart_data = XyChartData()
            for s in series_defs:
                xy_series = chart_data.add_series(s.get("name", ""))
                points = s.get("points")
                for pt in points if isinstance(points, list) else []:
                    if is_xy_point(pt):
                        xy_series.add_data_point(pt[0], pt[1])
        else:
            chart_data = CategoryChartData()
            # Generate dummy categories if missing (e.g. donut charts)
            if not categories and series_defs:
                max_vals = max(len(s.get("values", [])) for s in series_defs)
                categories = [f"Cat{i+1}" for i in range(max_vals)]
            chart_data.categories = categories
            for s in series_defs:
                chart_data.add_series(s.get("name", ""), s.get("values", []))

        # Add chart to slide
        x = self._px_to_emu(elem.get("x", 192))
        y = self._px_to_emu(elem.get("y", 216))
        w = self._px_to_emu(elem.get("width", 1536))
        h = self._px_to_emu(elem.get("height", 700))
        graphic_frame = slide.shapes.add_chart(xl_type, x, y, w, h, chart_data)
        chart = graphic_frame.chart

        # Theme-aware design tokens (from template theme colors)
        tc = self.theme_colors
        text_hex = tc["text"]
        bg_hex = tc["background"]
        halfwidth = self.fonts["halfwidth"]
        fullwidth = self.fonts.get("fullwidth")

        def text(place, **instance):
            """The resolved text object at ``place`` and the ``a:ea`` typeface beside its family."""
            resolved = {**default_text(place, elem, text_hex, bg_hex, halfwidth),
                        **resolve_text(place, elem, **instance)}
            ea = east_asian_font(resolved["family"], fullwidth) if "family" in resolved else None
            return resolved, ea

        def center_label(user_shapes_xml, rebuild):
            if kind != "donut":
                return user_shapes_xml
            return write_center_label(chart, spaced_elem, user_shapes_xml, size=(w, h), rebuild=rebuild,
                                      text=lambda line: text("centerLabel", line=line))

        # Restore original chart styling for perfect roundtrip, unless the
        # structured fields were edited since extraction (fingerprint differs)
        # and the chart is one its JSON describes (see sdpm.engine.schema.chart).
        if restores_chart_xml(elem):
            try:
                orig = xml_safe.fromstring(elem["_chartXml"])
                ns_c = {'c': 'http://schemas.openxmlformats.org/drawingml/2006/chart',
                        'r': 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'}

                # Get python-pptx's Excel relationship ID
                xlsx_rid = None
                for rel_key, rel in chart.part.rels.items():
                    if 'oleObject' in rel.reltype or 'package' in rel.reltype:
                        xlsx_rid = rel_key
                        break

                # Update externalData r:id to match python-pptx's rels
                ext_data = orig.find('c:externalData', ns_c)
                if ext_data is not None and xlsx_rid:
                    ext_data.set(f'{{{ns_c["r"]}}}id', xlsx_rid)
                elif ext_data is not None:
                    orig.remove(ext_data)

                # Remove userShapes ref (re-added with the new rId below)
                user_shapes_el = orig.find('c:userShapes', ns_c)
                if user_shapes_el is not None:
                    orig.remove(user_shapes_el)

                # Replace entire chart XML
                chart.part._element = orig
            except Exception as _chart_err:
                import sys
                print(f"Warning: chart XML restore failed: {_chart_err}", file=sys.stderr)
            else:
                # The centre label lives outside _chartXml (in the chart's drawing part)
                self._attach_chart_user_shapes(chart.part, center_label(elem.get("_chartUserShapes"), False))
                return

        # Gridline/axis: subtle color between text and background
        default_line = muted_text(text_hex, bg_hex).lstrip("#")
        # Each style key is checked before use; an invalid one takes its default.
        gridline_dash = style.get("gridlineDash")
        look = {
            "gridlineColor": _style_value(style, "gridlineColor", is_hex_color, default_line).lstrip("#"),
            "gridlineWidth": str(int(_style_value(style, "gridlineWidth", is_line_width, 0.25) * 12700)),
            "gridlineDash": DASH_TO_OOXML[gridline_dash]
            if isinstance(gridline_dash, str) and gridline_dash in DASH_STYLES else "dash",
            "axisColor": _style_value(style, "axisColor", is_hex_color, default_line).lstrip("#"),
            "axisWidth": str(int(_style_value(style, "axisWidth", is_line_width, 0.5) * 12700)),
            # A chart extracted from a PPTX carries its own tick-label font size in
            # ``_chartFontSize``; such a chart keeps the axis line it came with.
            "themeAxisLine": elem.get("_chartFontSize") is None,
        }

        # Default series colors (neutral palette, overridable per-series via JSON)
        default_series_colors = [tc[f"accent{i}"].lstrip("#") for i in range(1, 7)]

        # Title
        chart.has_title = bool(title)
        if title:
            write_title(chart, title, text("title"),
                        _style_value(style, "titlePosition", lambda v: isinstance(v, str) and v in TITLE_POSITIONS,
                                     "top"))

        # Chart and plot area (transparent unless style fills them)
        write_areas(chart, style)
        plot_area = chart._chartSpace.find(f'.//{qn("c:plotArea")}')

        # --- Axes (every chart with axes) ---
        if kind not in ("pie", "donut"):
            look["text"] = text
            look["autoSpacing"] = getattr(self, "auto_spacing", True)
            write_axes(chart, elem, kind, look)

        # --- Bar-specific: gap width & overlap ---
        if kind in _BAR_KINDS:
            x_chart = plot_area.find(qn('c:barChart'))
            if x_chart is not None:
                gap_width = elem.get("gapWidth")
                if not (is_int(gap_width) and 0 <= gap_width <= 500):
                    gap_width = 80 if kind in _CLUSTERED_BAR_KINDS else 60
                gap_w = _insert_in_order(x_chart, 'c:gapWidth', _BARCHART_AFTER_GAPWIDTH)
                gap_w.set('val', str(gap_width))
                # Overlap for clustered (a stacked bar keeps python-pptx's 100)
                if kind in _CLUSTERED_BAR_KINDS:
                    overlap_val = elem.get("overlap")
                    if not (is_int(overlap_val) and -100 <= overlap_val <= 100):
                        overlap_val = -10
                    overlap = _insert_in_order(x_chart, 'c:overlap', _BARCHART_AFTER_OVERLAP)
                    overlap.set('val', str(overlap_val))

        # --- Line-specific: smooth curves ---
        if kind == "line" and smooth:
            for line_chart in plot_area.findall(qn('c:lineChart')):
                for ser in line_chart.findall(qn('c:ser')):
                    sm = ser.find(qn('c:smooth'))
                    if sm is None:
                        sm = etree.SubElement(ser, qn('c:smooth'))
                    sm.set('val', '1')

        # --- Legend ---
        # Hide legend for single-series bar (categories shown on axis)
        if kind in _BAR_KINDS and len(series_defs) <= 1:
            show_legend = elem.get("legend", False)
        chart.has_legend = show_legend
        if show_legend:
            legend_pos_map = {
                "bottom": XL_LEGEND_POSITION.BOTTOM,
                "right": XL_LEGEND_POSITION.RIGHT,
                "left": XL_LEGEND_POSITION.LEFT,
                "top": XL_LEGEND_POSITION.TOP,
            }
            legend_position = _style_value(style, "legendPosition",
                                           lambda v: isinstance(v, str) and v in LEGEND_POSITIONS, "bottom")
            chart.legend.position = legend_pos_map[legend_position]
            chart.legend.include_in_layout = False
            resolved, ea = text("legend")
            apply_text(chart.legend.font, resolved, ea=ea)
            write_legend_entries(chart, kind, series_defs)

        # --- Series styling ---
        plot = chart.plots[0]
        for i, series in enumerate(plot.series):
            series_def = series_defs[i] if i < len(series_defs) and isinstance(series_defs[i], dict) else {}
            color_str = series_def.get("color")
            if not color_str:
                color_str = default_series_colors[i % len(default_series_colors)]
            else:
                color_str = color_str.lstrip("#")
            rgb = RGBColor.from_string(color_str)

            if kind in ("pie", "donut"):
                write_slice_palette(series, default_series_colors)
            write_series_look(series, kind, elem, series_def, rgb)
            write_data_labels(series, kind, elem, series_def, text("dataLabels", series=i))
            write_point_overrides(series, kind, elem, series_def, rgb, i, text)
            if kind in ("pie", "donut"):
                write_slice_looks(series, series_def, bg_hex)

        # Donut hole size (10–90; otherwise python-pptx's 50 stays)
        hole_size = elem.get("holeSize")
        if kind == "donut" and is_int(hole_size) and 10 <= hole_size <= 90:
            doughnut = chart._chartSpace.find('.//' + qn('c:doughnutChart'))
            if doughnut is not None:
                hs = doughnut.find(qn('c:holeSize'))
                if hs is not None:
                    hs.set('val', str(hole_size))

        # Text drawn over the chart (kept when the chart is built from its JSON too),
        # with the donut's centre label
        self._attach_chart_user_shapes(chart.part, center_label(elem.get("_chartUserShapes"), True))

    def _attach_chart_user_shapes(self, chart_part, drawing_xml):
        """Attach a chartDrawing part (``_chartUserShapes``, the centre label) to the chart part."""
        if not drawing_xml:
            return
        from lxml import etree
        from pptx.opc.package import Part
        from pptx.opc.packuri import PackURI
        from pptx.oxml.ns import qn
        drawing_xml = drawing_xml.encode('utf-8')
        chart_num = chart_part.partname.split('chart')[-1].replace('.xml', '')
        drawing_pn = PackURI(f'/ppt/drawings/drawing{chart_num}.xml')
        drawing_part = Part(
            drawing_pn,
            'application/vnd.openxmlformats-officedocument.drawingml.chartshapes+xml',
            chart_part.package,
            drawing_xml,
        )
        us_rid = chart_part.relate_to(drawing_part, 'http://schemas.openxmlformats.org/officeDocument/2006/relationships/chartUserShapes')
        # c:userShapes comes last in c:chartSpace, before c:extLst
        chart_space = chart_part._element
        us_el = etree.Element(qn('c:userShapes'))
        us_el.set(qn('r:id'), us_rid)
        ext_lst = chart_space.find(qn('c:extLst'))
        if ext_lst is not None:
            ext_lst.addprevious(us_el)
        else:
            chart_space.append(us_el)
    

