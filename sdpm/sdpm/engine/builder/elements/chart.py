# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Chart element."""
from pptx.dml.color import RGBColor
from pptx.util import Pt

from sdpm.engine.schema.chart import is_xy_point, restores_chart_xml
from sdpm.utils import xml_safe

# OOXML child elements that follow c:spPr / c:majorGridlines in each parent type.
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
_CHARTSPACE_AFTER_SPPR = (
    "c:txPr",
    "c:externalData",
    "c:printSettings",
    "c:userShapes",
    "c:extLst",
)
_PLOTAREA_AFTER_SPPR = ("c:extLst",)
_BARCHART_AFTER_OVERLAP = ("c:serLines", "c:axId", "c:extLst")
_BARCHART_AFTER_GAPWIDTH = ("c:overlap", *_BARCHART_AFTER_OVERLAP)


def _insert_in_order(parent, tag_name: str, before_tags: tuple[str, ...]):
    """Return existing child `tag_name`, or insert a new one before the first tag in `before_tags`."""
    from lxml import etree
    from pptx.oxml.ns import qn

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


# CT_BarSer and CT_AreaSer order a series' dPt* before dLbls, trendline, errBars, cat and val.
_SERIES_AFTER_DPT = (
    'c:dLbls', 'c:trendline', 'c:errBars', 'c:cat', 'c:val', 'c:shape', 'c:extLst',
)


def _insert_point_in_order(series_el, dpt_el) -> None:
    """Insert a `c:dPt` where the schema puts it, after any the series already has (#700).

    `_insert_in_order` returns an existing child of the tag, which is right for a
    singleton like `c:spPr` and wrong here: a series carries one `c:dPt` per point,
    so appending put the gradient point after `c:cat` and `c:val`.
    """
    from pptx.oxml.ns import qn

    before = {qn(t) for t in _SERIES_AFTER_DPT}
    for idx, child in enumerate(series_el):
        if child.tag in before:
            series_el.insert(idx, dpt_el)
            return
    series_el.append(dpt_el)


class ChartMixin:
    """Mixin providing chart element methods."""

    def _add_chart(self, slide, elem):
        """Add a native PPTX chart element."""
        from lxml import etree
        from pptx.oxml.ns import qn
        from pptx.enum.chart import XL_CHART_TYPE, XL_LEGEND_POSITION, XL_MARKER_STYLE, XL_TICK_MARK
        from pptx.chart.data import CategoryChartData, XyChartData
    
        chart_type = elem.get("chartType", "bar")
        categories = elem.get("categories", [])
        series_defs = elem.get("series", [])
        stacked = elem.get("stacked", False)
        horizontal = elem.get("horizontal", False)
        show_legend = elem.get("legend", True)
        show_data_labels = elem.get("dataLabels", False)
        number_format = elem.get("numberFormat")
        markers = elem.get("markers", True)
        smooth = elem.get("smooth", False)
        title = elem.get("title")
        style = elem.get("style", {})
        if getattr(self, "auto_spacing", True):
            # Same CJK↔Latin spacing as slide text: title, category and series names.
            from sdpm.utils.text import normalize_spacing
            if isinstance(title, str):
                title = normalize_spacing(title)
            categories = [normalize_spacing(c) if isinstance(c, str) else c for c in categories]
            series_defs = [
                {**s, "name": normalize_spacing(s["name"])} if isinstance(s.get("name"), str) else s
                for s in series_defs
            ]
    
        # Style overrides (all optional, sensible defaults applied)
        style_gridline_color = style.get("gridlineColor")
        style_gridline_width = style.get("gridlineWidth")
        style_gridline_dash = style.get("gridlineDash")  # solid|dash|dot
        style_axis_color = style.get("axisColor")
        style_axis_width = style.get("axisWidth")
        style_font_color = style.get("fontColor")
        style_font_size = style.get("fontSize")
        style_legend_position = style.get("legendPosition")  # bottom|right|left|top
        style_gap_width = style.get("gapWidth")
        style_line_width = style.get("lineWidth")
        style_marker_size = style.get("markerSize")
    
        # Determine XL_CHART_TYPE
        type_map = {
            ("bar", False, False): XL_CHART_TYPE.COLUMN_CLUSTERED,
            ("bar", True, False): XL_CHART_TYPE.COLUMN_STACKED,
            ("bar", False, True): XL_CHART_TYPE.BAR_CLUSTERED,
            ("bar", True, True): XL_CHART_TYPE.BAR_STACKED,
            ("line", False, False): XL_CHART_TYPE.LINE_MARKERS if markers else XL_CHART_TYPE.LINE,
            ("line", True, False): XL_CHART_TYPE.LINE_MARKERS if markers else XL_CHART_TYPE.LINE,
            ("pie", False, False): XL_CHART_TYPE.PIE,
            ("donut", False, False): XL_CHART_TYPE.DOUGHNUT,
            ("radar", False, False): XL_CHART_TYPE.RADAR_MARKERS if markers else XL_CHART_TYPE.RADAR,
            ("area", False, False): XL_CHART_TYPE.AREA,
            ("area", True, False): XL_CHART_TYPE.AREA_STACKED,
            ("scatter", False, False): XL_CHART_TYPE.XY_SCATTER,
        }
        xl_type = type_map.get((chart_type, stacked, horizontal))
        if xl_type is None:
            xl_type = type_map.get((chart_type, False, False), XL_CHART_TYPE.COLUMN_CLUSTERED)
    
        # Build chart data
        if chart_type == "scatter":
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
                self._attach_chart_user_shapes(chart.part, elem)
                return

        # Theme-aware design tokens (from template theme colors)
        tc = self.theme_colors
        text_hex = tc["text"].lstrip("#")
        bg_hex = tc["background"].lstrip("#")
        text_color_str = style_font_color.lstrip("#") if style_font_color else text_hex
        text_color = RGBColor.from_string(text_color_str)
        # Muted text: blend text toward background
        tr, tg, tb = int(text_hex[:2],16), int(text_hex[2:4],16), int(text_hex[4:6],16)
        br, bgg, bb = int(bg_hex[:2],16), int(bg_hex[2:4],16), int(bg_hex[4:6],16)
        mr, mg, mb = (tr+br)//2, (tg+bgg)//2, (tb+bb)//2
        muted_str = f"{mr:02X}{mg:02X}{mb:02X}"
        text_muted = RGBColor.from_string(muted_str)
        # Gridline/axis: subtle color near background
        default_gridline = f"#{(br+tr*1)//2:02X}{(bgg+tg*1)//2:02X}{(bb+tb*1)//2:02X}"
        gridline_color = (style_gridline_color or default_gridline).lstrip("#")
        axis_line_color = (style_axis_color or default_gridline).lstrip("#")
        gridline_width = str(int((style_gridline_width or 0.25) * 12700))  # pt to EMU
        gridline_dash = style_gridline_dash or "dash"
        axis_width = str(int((style_axis_width or 0.5) * 12700))
        tick_font_size = style_font_size or 10
        legend_font_size = style_font_size or 10
        # Default series colors (neutral palette, overridable per-series via JSON)
        default_series_colors = [tc[f"accent{i}"].lstrip("#") for i in range(1, 7)]
    
        # Title
        chart.has_title = bool(title)
        if title:
            tf = chart.chart_title.text_frame
            tf.paragraphs[0].text = title
            tf.paragraphs[0].font.size = Pt(elem.get("titleFontSize", 14))
            title_fc = elem.get("titleFontColor")
            if title_fc:
                tf.paragraphs[0].font.color.rgb = RGBColor.from_string(title_fc.lstrip("#"))
            elif elem.get("_chartFontSize") is None:
                tf.paragraphs[0].font.color.rgb = text_color
            tf.paragraphs[0].font.name = self.fonts["halfwidth"]
    
        # Transparent background (chartSpace + plotArea)
        for target in [chart._chartSpace]:
            sp_pr = _insert_in_order(target, 'c:spPr', _CHARTSPACE_AFTER_SPPR)
            for child in list(sp_pr):
                sp_pr.remove(child)
            etree.SubElement(sp_pr, qn('a:noFill'))
    
        plot_area = chart._chartSpace.find(f'.//{qn("c:plotArea")}')
        if plot_area is not None:
            pa_sp_pr = _insert_in_order(plot_area, 'c:spPr', _PLOTAREA_AFTER_SPPR)
            for child in list(pa_sp_pr):
                pa_sp_pr.remove(child)
            etree.SubElement(pa_sp_pr, qn('a:noFill'))
    
        # --- Axis & gridline styling (bar/line/area/radar/scatter: every chart with axes) ---
        if chart_type not in ("pie", "donut"):
            val_axis_def = elem.get("valueAxis", {})
            cat_axis_def = elem.get("categoryAxis", {})
            # A chart extracted from a PPTX carries its own tick-label font size
            # in ``_chartFontSize``; such a chart keeps the styling it came with.
            # Everything else (fresh JSON, agent JSON that only sets the scale, a
            # ``--minimal`` round trip that drops the ``_`` keys) gets theme styling,
            # regardless of whether ``valueAxis``/``categoryAxis`` are present.
            chart_font_sz = elem.get("_chartFontSize")
            theme_axis_style = chart_font_sz is None
            
            # Value axis scaling
            if val_axis_def.get("min") is not None:
                chart.value_axis.minimum_scale = val_axis_def["min"]
            if val_axis_def.get("max") is not None:
                chart.value_axis.maximum_scale = val_axis_def["max"]
            if val_axis_def.get("majorUnit") is not None:
                chart.value_axis.major_unit = val_axis_def["majorUnit"]
            
            # Gridlines. A scatter chart's X axis is a c:valAx too, so the
            # Y axis is taken from python-pptx rather than the first c:valAx.
            val_axis_el = chart.value_axis._element
            if val_axis_def.get("gridlines") is False:
                # Remove gridlines
                if val_axis_el is not None:
                    for gl in val_axis_el.findall(qn('c:majorGridlines')):
                        val_axis_el.remove(gl)
            elif val_axis_el is not None:
                major_gl = _insert_in_order(val_axis_el, 'c:majorGridlines', _AXIS_AFTER_MAJOR_GRIDLINES)
                gl_sp_pr = major_gl.find(qn('c:spPr'))
                if gl_sp_pr is None:
                    gl_sp_pr = etree.SubElement(major_gl, qn('c:spPr'))
                for child in list(gl_sp_pr):
                    gl_sp_pr.remove(child)
                ln = etree.SubElement(gl_sp_pr, qn('a:ln'))
                ln.set('w', gridline_width)
                solid = etree.SubElement(ln, qn('a:solidFill'))
                srgb = etree.SubElement(solid, qn('a:srgbClr'))
                srgb.set('val', gridline_color)
                prstDash = etree.SubElement(ln, qn('a:prstDash'))
                prstDash.set('val', gridline_dash)
    
            # Axis lines: subtle solid (kept from the extracted XML for a round trip)
            if theme_axis_style:
                for ax_el in (val_axis_el, chart.category_axis._element):
                    ax_sp_pr = _insert_in_order(ax_el, 'c:spPr', _AXIS_AFTER_SPPR)
                    for old_ln in ax_sp_pr.findall(qn('a:ln')):
                        ax_sp_pr.remove(old_ln)
                    ln = etree.SubElement(ax_sp_pr, qn('a:ln'))
                    ln.set('w', axis_width)
                    solid = etree.SubElement(ln, qn('a:solidFill'))
                    srgb = etree.SubElement(solid, qn('a:srgbClr'))
                    srgb.set('val', axis_line_color)
            # Explicit "no value-axis line" always wins (independent of theming)
            if val_axis_def.get("line") == "none":
                ax_sp_pr = _insert_in_order(val_axis_el, 'c:spPr', _AXIS_AFTER_SPPR)
                for old_ln in ax_sp_pr.findall(qn('a:ln')):
                    ax_sp_pr.remove(old_ln)
                ln = etree.SubElement(ax_sp_pr, qn('a:ln'))
                etree.SubElement(ln, qn('a:noFill'))

            # Tick labels: brand font, muted color (kept from extracted XML for a round trip)
            if theme_axis_style:
                for axis in [chart.value_axis, chart.category_axis]:
                    axis.has_title = False
                    axis.tick_labels.font.size = Pt(tick_font_size)
                    axis.tick_labels.font.color.rgb = text_muted
                    axis.tick_labels.font.name = self.fonts["halfwidth"]
            elif chart_font_sz:
                for axis in [chart.value_axis, chart.category_axis]:
                    axis.has_title = False
                    axis.tick_labels.font.size = Pt(chart_font_sz / 100)
            
            # Tick marks
            if val_axis_def.get("tickMark") == "none":
                chart.value_axis.major_tick_mark = XL_TICK_MARK.NONE
                chart.value_axis.minor_tick_mark = XL_TICK_MARK.NONE
            if cat_axis_def.get("tickMark") == "none":
                chart.category_axis.major_tick_mark = XL_TICK_MARK.NONE
                chart.category_axis.minor_tick_mark = XL_TICK_MARK.NONE
    
            # Remove minor gridlines
            if val_axis_el is not None:
                minor_gl = val_axis_el.find(qn('c:minorGridlines'))
                if minor_gl is not None:
                    val_axis_el.remove(minor_gl)
    
        # --- Bar-specific: gap width & overlap ---
        if chart_type == "bar":
            x_chart = plot_area.find(qn('c:barChart'))
            if x_chart is not None:
                # Gap width: tighter grouping
                gap_w = _insert_in_order(x_chart, 'c:gapWidth', _BARCHART_AFTER_GAPWIDTH)
                gap_w.set('val', str(elem.get("gapWidth") or style_gap_width or ('80' if not stacked else '60')))
                # Overlap for clustered
                if not stacked:
                    overlap = _insert_in_order(x_chart, 'c:overlap', _BARCHART_AFTER_OVERLAP)
                    overlap.set('val', str(elem.get("overlap", -10)))
    
        # --- Line-specific: smooth curves ---
        if chart_type == "line" and smooth:
            for line_chart in plot_area.findall(qn('c:lineChart')):
                for ser in line_chart.findall(qn('c:ser')):
                    sm = ser.find(qn('c:smooth'))
                    if sm is None:
                        sm = etree.SubElement(ser, qn('c:smooth'))
                    sm.set('val', '1')
    
        # --- Legend ---
        # Hide legend for single-series bar (categories shown on axis)
        if chart_type == "bar" and len(series_defs) <= 1:
            show_legend = elem.get("legend", False)
        chart.has_legend = show_legend
        if show_legend:
            legend_pos_map = {
                "bottom": XL_LEGEND_POSITION.BOTTOM,
                "right": XL_LEGEND_POSITION.RIGHT,
                "left": XL_LEGEND_POSITION.LEFT,
                "top": XL_LEGEND_POSITION.TOP,
            }
            chart.legend.position = legend_pos_map.get(style_legend_position, XL_LEGEND_POSITION.BOTTOM)
            chart.legend.include_in_layout = False
            chart.legend.font.size = Pt(legend_font_size)
            chart.legend.font.color.rgb = text_muted
            chart.legend.font.name = self.fonts["halfwidth"]
    
        # --- Series styling ---
        plot = chart.plots[0]
        for i, series in enumerate(plot.series):
            color_str = series_defs[i].get("color") if i < len(series_defs) else None
            if not color_str:
                color_str = default_series_colors[i % len(default_series_colors)]
            else:
                color_str = color_str.lstrip("#")
            rgb = RGBColor.from_string(color_str)
    
            if chart_type in ("pie", "donut"):
                s0 = series_defs[0] if series_defs else {}
                pc = s0.get("colors") or []
                # pointColors is what the converter emits for pie/donut
                pt_map = s0.get("pointColors") or {}
                for j, point in enumerate(series.points):
                    c = pc[j] if j < len(pc) else pt_map.get(str(j), pt_map.get(j))
                    c = c.lstrip("#") if c else default_series_colors[j % len(default_series_colors)]
                    point.format.fill.solid()
                    point.format.fill.fore_color.rgb = RGBColor.from_string(c)
            elif chart_type == "scatter":
                # Markers only: the series keeps python-pptx's no-fill line
                series.marker.style = XL_MARKER_STYLE.CIRCLE
                series.marker.size = style_marker_size or 8
                series.marker.format.fill.solid()
                series.marker.format.fill.fore_color.rgb = rgb
                series.marker.format.line.color.rgb = rgb
                series.marker.format.line.width = Pt(1.5)
            elif chart_type in ("line", "radar"):
                series.format.line.color.rgb = rgb
                series.format.line.width = Pt(style_line_width or 2.5)
                if markers:
                    series.marker.style = XL_MARKER_STYLE.CIRCLE
                    series.marker.size = style_marker_size or 8
                    series.marker.format.fill.solid()
                    series.marker.format.fill.fore_color.rgb = rgb
                    # White marker border for polish
                    series.marker.format.line.color.rgb = rgb
                    series.marker.format.line.width = Pt(1.5)
            else:
                series.format.fill.solid()
                series.format.fill.fore_color.rgb = rgb
                # Subtle border on bars for definition
                series.format.line.color.rgb = rgb
                series.format.line.width = Pt(0)
                # Per-point colors
                point_colors = series_defs[i].get("pointColors") if i < len(series_defs) else None
                point_xml = series_defs[i].get("_pointXml") if i < len(series_defs) else None
                if point_colors:
                    for pt_idx_str, pt_color in point_colors.items():
                        pt_idx = int(pt_idx_str)
                        try:
                            series.points[pt_idx].format.fill.solid()
                            series.points[pt_idx].format.fill.fore_color.rgb = RGBColor.from_string(pt_color.lstrip("#"))
                        except Exception:
                            pass
                if point_xml:
                    # Apply raw XML for gradient points
                    ser_el = series._element
                    for pt_idx_str, xml_str in point_xml.items():
                        pt_idx = int(pt_idx_str)
                        try:
                            dPt = etree.Element(qn('c:dPt'))
                            idx_el = etree.SubElement(dPt, qn('c:idx'))
                            idx_el.set('val', str(pt_idx))
                            spPr = xml_safe.fromstring(xml_str)
                            dPt.append(spPr)
                            # A point also in pointColors already has a c:dPt; the gradient one takes its slot (#745)
                            old = next((p for p in ser_el.findall(qn('c:dPt'))
                                        if p.find(qn('c:idx')) is not None
                                        and p.find(qn('c:idx')).get('val') == str(pt_idx)), None)
                            if old is not None:
                                ser_el.replace(old, dPt)
                            else:
                                _insert_point_in_order(ser_el, dPt)
                        except Exception:
                            pass
    
        # --- Data labels (a scatter plot has no c:dLbls of its own) ---
        if show_data_labels and chart_type != "scatter":
            plot.has_data_labels = True
            dl = plot.data_labels
            chart_font_sz = elem.get("_chartFontSize")
            if chart_font_sz is None:
                dl.font.size = Pt(style_font_size or 10)
                dl.font.color.rgb = text_color
                dl.font.name = self.fonts["halfwidth"]
            elif chart_font_sz:
                dl.font.size = Pt(chart_font_sz / 100)
            if chart_type in ("pie", "donut"):
                nf = number_format or "0%"
                dl.number_format = nf
                dl.show_percentage = ("%" in nf)
                dl.show_value = ("%" not in nf)
                dl.show_category_name = False
            elif number_format:
                dl.number_format = number_format
    
        # Donut hole size
        if chart_type == "donut" and elem.get("holeSize") is not None:
            from pptx.oxml.ns import qn
            doughnut = chart._chartSpace.find('.//' + qn('c:doughnutChart'))
            if doughnut is not None:
                hs = doughnut.find(qn('c:holeSize'))
                if hs is not None:
                    hs.set('val', str(elem["holeSize"]))

        # Text drawn over the chart (kept when the chart is built from its JSON too)
        self._attach_chart_user_shapes(chart.part, elem)

    def _attach_chart_user_shapes(self, chart_part, elem):
        """Attach ``_chartUserShapes`` (a chartDrawing part) to the chart part."""
        if not elem.get("_chartUserShapes"):
            return
        from lxml import etree
        from pptx.opc.package import Part
        from pptx.opc.packuri import PackURI
        from pptx.oxml.ns import qn
        drawing_xml = elem["_chartUserShapes"].encode('utf-8')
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
    

