# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Common shape formatting: fill, line, opacity, unit conversion, text styling."""
import sys

from pptx.dml.color import RGBColor
from pptx.util import Emu, Pt
from sdpm.engine.schema.chart_model import is_hex_color, is_number
from sdpm.engine.schema.defaults import GRADIENT_DEFAULTS
from sdpm.utils.image import resolve_image_path
from sdpm.utils.text import is_east_asian_font, is_fullwidth, needs_ja_lang, parse_styled_text

# CT_ShapeProperties child order per the OOXML schema. PowerPoint silently
# IGNORES children that appear out of sequence (LibreOffice is lenient, so
# the breakage only shows up in PowerPoint — e.g. an <a:ln> appended after
# <a:effectLst/> loses its color, width and arrowheads there).
_SPPR_ORDER = [
    'xfrm', 'custGeom', 'prstGeom',
    'noFill', 'solidFill', 'gradFill', 'blipFill', 'pattFill', 'grpFill',
    'ln', 'effectLst', 'effectDag', 'scene3d', 'sp3d', 'extLst',
]
# CT_LineProperties child order: the builders append arrowheads and system
# dashes, which put tailEnd before headEnd or prstDash after both.
_LN_ORDER = [
    'noFill', 'solidFill', 'gradFill', 'pattFill', 'prstDash', 'custDash',
    'round', 'bevel', 'miter', 'headEnd', 'tailEnd', 'extLst',
]


#: The eight ``ST_TextShapeType`` presets whose geometry defines two
#: adjustment handles, named ``adj1`` and ``adj2``.
_TWO_HANDLE_WARPS = frozenset({
    'textArchUpPour', 'textArchDownPour', 'textCirclePour', 'textButtonPour',
    'textWave1', 'textWave2', 'textWave4', 'textDoubleWave1',
})
#: Every ``ST_TextShapeType`` value. The enumeration is closed and short, so a
#: name outside it is caught here rather than written: PowerPoint offers to
#: repair a file carrying one. The remaining presets define a single handle
#: named ``adj``; ``textNoShape`` defines none.
TEXT_WARPS = _TWO_HANDLE_WARPS | frozenset({
    'textNoShape', 'textPlain', 'textStop', 'textTriangle', 'textTriangleInverted',
    'textChevron', 'textChevronInverted', 'textRingInside', 'textRingOutside',
    'textArchUp', 'textArchDown', 'textCircle', 'textButton', 'textCurveUp',
    'textCurveDown', 'textCanUp', 'textCanDown', 'textInflate', 'textDeflate',
    'textInflateBottom', 'textDeflateBottom', 'textInflateTop', 'textDeflateTop',
    'textDeflateInflate', 'textDeflateInflateDeflate', 'textFadeRight',
    'textFadeLeft', 'textFadeUp', 'textFadeDown', 'textSlantUp', 'textSlantDown',
    'textCascadeUp', 'textCascadeDown',
})


def warp_guide_names(preset: str) -> tuple[str, ...]:
    """The ``a:gd`` names *preset*'s own geometry defines, in order.

    A guide the preset does not define is ignored by the renderer, so the warp
    draws at its default and the adjustment is lost without a word. The names
    are fixed per preset, not by how many values an author happens to give.
    """
    if preset == 'textNoShape':
        return ()
    return ('adj1', 'adj2') if preset in _TWO_HANDLE_WARPS else ('adj',)


def apply_text_warp(text_frame, elem) -> bool:
    """Write ``bodyPr/a:prstTxWarp`` from *elem*'s ``textWarp``. True when written.

    ``preset`` is an OOXML ``ST_TextShapeType`` name, checked against the
    enumeration. Each ``adjustments`` value is written as ``value * 100000``
    into one of the guides the preset itself defines, in that guide's own unit
    — a percentage for some, an angle in 60000ths of a degree for the arch and
    circle ones, so the scale of a usable value differs per preset.

    ``a:prstTxWarp`` is the FIRST child of ``CT_TextBodyProperties``, before the
    autofit choice, so it is inserted at the front rather than appended.

    A warp and autofit fight each other — PowerPoint re-flows the text and then
    warps the result — so a warped frame is pinned to ``a:noAutofit``. The
    extents are then the author's, which is also what keeps the file from
    moving when PowerPoint reopens it.
    """
    from lxml import etree
    from pptx.oxml.ns import qn

    warp = elem.get("textWarp")
    if not warp or text_frame is None:
        return False
    preset = warp.get("preset") if isinstance(warp, dict) else warp
    if not preset:
        print("Warning: textWarp without preset ignored", file=sys.stderr)
        return False
    if preset not in TEXT_WARPS:
        print(f"Warning: textWarp preset {preset!r} is not an OOXML warp name — ignored",
              file=sys.stderr)
        return False

    body_pr = text_frame._txBody.find(qn('a:bodyPr'))
    if body_pr is None:
        return False
    for existing in body_pr.findall(qn('a:prstTxWarp')):
        body_pr.remove(existing)
    for tag in ('a:spAutoFit', 'a:normAutofit', 'a:noAutofit'):
        for existing in body_pr.findall(qn(tag)):
            body_pr.remove(existing)

    prst = etree.Element(qn('a:prstTxWarp'))
    prst.set('prst', preset)
    av_lst = etree.SubElement(prst, qn('a:avLst'))
    adjustments = (warp.get("adjustments") if isinstance(warp, dict) else None) or []
    names = warp_guide_names(preset)
    if len(adjustments) > len(names):
        print(f"Warning: textWarp {preset!r} has {len(names)} adjustment(s), "
              f"{len(adjustments)} given — the extra one(s) ignored", file=sys.stderr)
    for name, value in zip(names, adjustments):
        try:
            scaled = int(round(float(value) * 100000))
        except (TypeError, ValueError):
            print(f"Warning: textWarp adjustment {value!r} is not a number — ignored",
                  file=sys.stderr)
            continue
        gd = etree.SubElement(av_lst, qn('a:gd'))
        gd.set('name', name)
        gd.set('fmla', f'val {scaled}')
    body_pr.insert(0, prst)
    body_pr.append(etree.Element(qn('a:noAutofit')))
    return True


#: The widest line OOXML allows (``ST_LineWidth``, 20116800 EMU), in points.
_MAX_LINE_WIDTH_PT = 1584


def text_outline_problem(outline) -> str | None:
    """Say why *outline* cannot be written as ``textOutline``, or None when it can.

    The builder, the linter and the importer all ask here, so they agree on what the key
    holds.

    Args:
        outline: The value of the key: ``{"color": "#RRGGBB", "width": points}`` with an
            optional ``opacity`` from 0 to 1. A ``width`` of 0 is the thinnest line there is.
    """
    if not isinstance(outline, dict):
        return f"{outline!r} is not an object with color and width"
    if not is_hex_color(outline.get("color")):
        return f"color {outline.get('color')!r} is not #RRGGBB"
    width, opacity = outline.get("width"), outline.get("opacity", 1)
    if not is_number(width) or not 0 <= width <= _MAX_LINE_WIDTH_PT:
        return f"width {width!r} is not a number of points from 0 to {_MAX_LINE_WIDTH_PT}"
    if not is_number(opacity) or not 0 <= opacity <= 1:
        return f"opacity {opacity!r} is not a number from 0 to 1"
    return None


#: ``lineCap`` values and the ``a:ln/@cap`` each one writes. OOXML spells the
#: square cap ``sq`` and the round one ``rnd``; ``flat`` is both names.
LINE_CAPS = {"flat": "flat", "round": "rnd", "square": "sq"}

#: ``lineJoin`` values. Each writes an empty child of ``a:ln`` rather than an
#: attribute, which is why ``_LN_ORDER`` has to place them.
LINE_JOINS = ("round", "bevel", "miter")


def apply_line_cap_and_join(ln, elem, default_cap=None) -> None:
    """Write ``@cap`` and the join child of *ln* from *elem*'s public keys.

    ``lineCap`` is the public key; ``_lineCap`` is what an import used to leave
    behind and still resolves, so a deck extracted before this is unchanged.
    *default_cap* is the family's own default — ``flat`` for a shape or a
    freeform, and ``None`` for a ``line``, which wrote no ``cap`` at all and
    keeps taking the OOXML default.

    An unknown value is ignored rather than written: ``@cap`` is an enumeration,
    and PowerPoint repairs a file that carries a value outside it.
    """
    from lxml import etree
    from pptx.oxml.ns import qn

    if ln is None:
        return
    cap = elem.get("lineCap") or elem.get("_lineCap") or default_cap
    if cap:
        # An import leaves the OOXML spelling in _lineCap, so accept both.
        written = LINE_CAPS.get(cap, cap if cap in LINE_CAPS.values() else None)
        if written:
            ln.set("cap", written)
        else:
            print(f"Warning: lineCap {cap!r} is not one of "
                  f"{'|'.join(LINE_CAPS)} — ignored", file=sys.stderr)

    join = elem.get("lineJoin")
    if join:
        if join in LINE_JOINS:
            for name in LINE_JOINS:
                for existing in ln.findall(qn(f"a:{name}")):
                    ln.remove(existing)
            etree.SubElement(ln, qn(f"a:{join}"))
            _sort_children(ln, _LN_ORDER)
        else:
            print(f"Warning: lineJoin {join!r} is not one of "
                  f"{'|'.join(LINE_JOINS)} — ignored", file=sys.stderr)


def _sort_children(el, order) -> None:
    """Reorder el's children into the given tag sequence (stable within a tag)."""
    rank = {tag: i for i, tag in enumerate(order)}
    children = list(el)
    ordered = sorted(children, key=lambda c: rank.get(c.tag.split('}')[-1], len(rank)))
    if ordered != children:
        for c in children:
            el.remove(c)
        for c in ordered:
            el.append(c)


def normalize_sppr_order(sp_pr) -> None:
    """Reorder spPr children, and those of its a:ln, into schema sequence."""
    _sort_children(sp_pr, _SPPR_ORDER)
    for ln in sp_pr:
        if ln.tag.split('}')[-1] == 'ln':
            _sort_children(ln, _LN_ORDER)


def _gradient_angle_to_ooxml(angle_deg: float) -> int:
    """Convert JSON gradient angle (degrees) to OOXML angle units.

    JSON convention matches PowerPoint UI: 0°=right(3 o'clock), clockwise.
    0°=left→right, 90°=top→bottom, 180°=right→left, 270°=bottom→top.
    OOXML uses 60000 units per degree with the same direction.
    """
    return int((angle_deg % 360) * 60000)


def _build_grad_fill_element(gradient: dict):
    """Build an <a:gradFill> XML element from a gradient dict.

    Returns an lxml Element ready to insert into spPr, ln, or tcPr.
    """
    from lxml import etree
    from pptx.oxml.ns import qn

    grad_fill = etree.Element(qn('a:gradFill'))
    if gradient.get('rotWithShape', GRADIENT_DEFAULTS['rotWithShape']):
        grad_fill.set('rotWithShape', '1')
    if gradient.get('flip'):
        grad_fill.set('flip', gradient['flip'])

    gs_lst = etree.SubElement(grad_fill, qn('a:gsLst'))
    for stop in gradient.get("stops", []):
        gs = etree.SubElement(gs_lst, qn('a:gs'))
        gs.set('pos', str(int(stop.get("position", 0) * 100000)))
        srgb = etree.SubElement(gs, qn('a:srgbClr'))
        srgb.set('val', stop.get("color", "#FFFFFF").lstrip("#").upper())
        if stop.get("opacity") is not None and stop["opacity"] < 1:
            alpha = etree.SubElement(srgb, qn('a:alpha'))
            alpha.set('val', str(int(stop["opacity"] * 100000)))

    grad_type = gradient.get("type", GRADIENT_DEFAULTS["type"])
    if grad_type in ("circle", "rect", "shape"):
        path_el = etree.SubElement(grad_fill, qn('a:path'))
        path_el.set('path', grad_type)
        ftr = gradient.get("fillToRect")
        if ftr:
            ft = etree.SubElement(path_el, qn('a:fillToRect'))
            for k in ('l', 't', 'r', 'b'):
                if ftr.get(k, 0) != 0:
                    ft.set(k, str(ftr[k]))
        tr = gradient.get("tileRect")
        if tr:
            tile = etree.SubElement(grad_fill, qn('a:tileRect'))
            for k in ('l', 't', 'r', 'b'):
                if tr.get(k, 0) != 0:
                    tile.set(k, str(tr[k]))
    else:
        lin = etree.SubElement(grad_fill, qn('a:lin'))
        lin.set('ang', str(_gradient_angle_to_ooxml(gradient.get("angle", 90))))
        # scaled=1: angle is stretched to the fill region (PowerPoint UI
        # behavior, historical default here). scaled=False in the JSON keeps
        # the true geometric angle — imported decks rely on this.
        lin.set('scaled', '0' if gradient.get("scaled") is False else '1')

    return grad_fill


class FormattingMixin:
    """Mixin providing shape formatting and text styling methods."""

    def _apply_shape_formatting(self, shape, elem, slide=None):
        """Apply fill, gradient, picture fill and line formatting to a shape.

        *slide* is needed only for a picture fill, which has to add the image
        as a part of that slide; the line-only call below passes none.
        """
        gradient = elem.get("gradient")
        fill_color = elem.get("fill")

        # Source had no effects: write an empty effectLst so the theme
        # shadow referenced by python-pptx's default <p:style> effectRef
        # doesn't apply.
        if elem.get("_noEffects"):
            from lxml import etree as _et_fx
            from pptx.oxml.ns import qn as _qn_fx
            sp_pr = shape._element.spPr
            if sp_pr.find(_qn_fx('a:effectLst')) is None:
                _et_fx.SubElement(sp_pr, _qn_fx('a:effectLst'))
        
        if gradient:
            self._apply_gradient_fill(shape, gradient)
        elif fill_color == "none":
            shape.fill.background()
        elif fill_color:
            shape.fill.solid()
            hex_color = fill_color.lstrip("#")
            shape.fill.fore_color.rgb = RGBColor(
                int(hex_color[0:2], 16), int(hex_color[2:4], 16), int(hex_color[4:6], 16)
            )
            opacity = elem.get("opacity")
            if opacity is not None and 0 <= opacity < 1:
                self._set_fill_opacity(shape, opacity)

        # A pattern replaces whatever fill was just applied. Freeforms reach
        # pattern fills only here — _add_shape applies its own.
        pattern_fill = elem.get("patternFill")
        if pattern_fill:
            self._apply_pattern_fill(shape, pattern_fill)

        # A picture is the last word on the surface, so it is applied after the
        # others: `fill` stays usable as the colour behind a picture that fails
        # to resolve. It needs the slide to own the image part.
        image_fill = elem.get("imageFill")
        if image_fill and slide is not None:
            self._apply_image_fill(slide, shape, image_fill)

        line_color = elem.get("line")
        line_width = elem.get("lineWidth", 1)
        line_gradient = elem.get("lineGradient")

        # Default: no line for shapes/textboxes/freeforms (override style lnRef)
        if line_color is None and not line_gradient:
            line_color = "none"

        if line_gradient:
            from lxml import etree
            from pptx.oxml.ns import qn
            sp_pr = shape._element.spPr
            ln = sp_pr.find(qn('a:ln'))
            if ln is None:
                # a:ln must precede a:effectLst (PowerPoint drops
                # out-of-order children — the outline vanished).
                ln = etree.Element(qn('a:ln'))
                eff = sp_pr.find(qn('a:effectLst'))
                if eff is not None:
                    eff.addprevious(ln)
                else:
                    sp_pr.append(ln)
            apply_line_cap_and_join(ln, elem, default_cap="flat")
            if elem.get("_lineWidthEmu") is not None:
                ln.set('w', str(elem["_lineWidthEmu"]))
            elif elem.get("lineWidth") is not None:
                ln.set('w', str(int(line_width * 12700)))
            # Remove existing fill
            for child in list(ln):
                if child.tag.endswith('}solidFill') or child.tag.endswith('}noFill') or child.tag.endswith('}gradFill'):
                    ln.remove(child)
            grad = _build_grad_fill_element(line_gradient)
            ln.append(grad)
        elif line_color and line_color != "none":
            shape.line.fill.solid()
            hex_color = line_color.lstrip("#")
            shape.line.color.rgb = RGBColor(
                int(hex_color[0:2], 16), int(hex_color[2:4], 16), int(hex_color[4:6], 16)
            )
            shape.line.width = Pt(line_width)
            # A freeform's stroke is flat-capped unless it asks otherwise.
            try:
                from pptx.oxml.ns import qn
                apply_line_cap_and_join(shape._element.spPr.find(qn('a:ln')), elem,
                                        default_cap="flat")
            except Exception:
                pass
            # Apply line opacity
            line_opacity = elem.get("lineOpacity")
            if line_opacity is not None and 0 <= line_opacity < 1:
                self._set_line_opacity(shape, line_opacity)
        elif line_color == "none":
            shape.line.fill.background()
            if elem.get("_lineWidthEmu") is not None:
                from pptx.oxml.ns import qn as _qn
                ln = shape._element.spPr.find(_qn('a:ln'))
                if ln is not None:
                    ln.set('w', str(elem["_lineWidthEmu"]))
            elif line_width is not None:
                from pptx.oxml.ns import qn as _qn
                ln = shape._element.spPr.find(_qn('a:ln'))
                if ln is not None:
                    ln.set('w', str(int(line_width * 12700)))
    
    def _replace_fill(self, shape, fill_el):
        """Put *fill_el* in place of whatever fill the shape carries.

        ``CT_ShapeProperties`` is an ordered sequence: the fill must come
        BEFORE ``a:ln`` / ``a:effectLst``. PowerPoint silently ignores a fill
        that appears out of order (LibreOffice is lenient, so renders hid the
        bug), so this anchors on the geometry element rather than appending.
        """
        from pptx.oxml.ns import qn
        sp_pr = shape._element.spPr
        for tag in ('a:noFill', 'a:solidFill', 'a:gradFill', 'a:blipFill', 'a:pattFill'):
            for el in sp_pr.findall(qn(tag)):
                sp_pr.remove(el)
        anchor = None
        for tag in ('a:prstGeom', 'a:custGeom', 'a:xfrm'):
            el = sp_pr.find(qn(tag))
            if el is not None:
                anchor = el
                break
        if anchor is not None:
            anchor.addnext(fill_el)
        else:
            sp_pr.insert(0, fill_el)

    def _apply_pattern_fill(self, shape, pattern_fill):
        """Replace the shape's fill with an <a:pattFill> (hatch, grid, dots)."""
        from lxml import etree
        from pptx.oxml.ns import qn
        patt = etree.Element(qn('a:pattFill'))
        patt.set('prst', pattern_fill.get("pattern", "dkDnDiag"))
        fg = etree.SubElement(patt, qn('a:fgClr'))
        fg_srgb = etree.SubElement(fg, qn('a:srgbClr'))
        fg_srgb.set('val', pattern_fill.get("fgColor", "#FFFFFF").lstrip("#"))
        bg = etree.SubElement(patt, qn('a:bgClr'))
        bg_srgb = etree.SubElement(bg, qn('a:srgbClr'))
        bg_srgb.set('val', pattern_fill.get("bgColor", "#000000").lstrip("#"))
        self._replace_fill(shape, patt)

    def _apply_image_fill(self, slide, shape, image_fill):
        """Replace the shape's fill with an <a:blipFill> — a picture as the surface.

        The shape keeps its own geometry, outline, text and effects, which is
        what an ``image`` element with a ``mask`` cannot do: that one replaces
        the picture's geometry with a preset and carries nothing else. A
        ``freeform``'s ``custGeom`` reaches a picture only this way.

        ``src`` is resolved by :func:`resolve_image_path`, the same call
        ``_add_image`` makes, so ``icons:`` / ``assets:`` and a deck-relative
        file mean exactly what they mean on an ``image`` and nothing new can be
        addressed. An unresolvable ``src`` leaves the shape's other fill alone
        and says so, rather than writing a relationship to nothing.
        """
        from lxml import etree
        from pptx.oxml.ns import qn

        src = (image_fill or {}).get("src")
        if not src:
            print("Warning: imageFill without src ignored", file=sys.stderr)
            return
        theme = "dark" if self.is_dark else "light"
        try:
            if src.startswith("icons:") or src.startswith("assets:"):
                img_path = resolve_image_path(src, theme)
            else:
                img_path = resolve_image_path(src, theme, base_dir=self._base_dir)
        except (ValueError, FileNotFoundError) as error:
            print(f"Warning: imageFill {error} — fill left as it was", file=sys.stderr)
            return
        if img_path.suffix.lower() == ".svg":
            # python-pptx has no SVG image part; _add_image rasterises first,
            # and a fill has no size of its own to rasterise against.
            print(f"Warning: imageFill cannot take an SVG ({src}) — use a PNG",
                  file=sys.stderr)
            return

        _, rid = slide.part.get_or_add_image_part(str(img_path))
        blip_fill = etree.Element(qn('a:blipFill'))
        blip = etree.SubElement(blip_fill, qn('a:blip'))
        blip.set(qn('r:embed'), rid)
        if image_fill.get("fit") == "tile":
            etree.SubElement(blip_fill, qn('a:tile'))
        else:
            etree.SubElement(etree.SubElement(blip_fill, qn('a:stretch')), qn('a:fillRect'))
        self._replace_fill(shape, blip_fill)

    def _px_to_emu(self, px):
        """Convert pixels (1920x1080 basis) to EMU."""
        return Emu(int(px * self.EMU_PER_PX))
    
    def _apply_gradient_fill(self, shape, gradient):
        """Apply gradient fill (linear or path) to a shape via direct XML."""
        from pptx.oxml.ns import qn

        sp_pr = shape._element.spPr
        for tag in ('a:noFill', 'a:solidFill', 'a:gradFill'):
            for el in sp_pr.findall(qn(tag)):
                sp_pr.remove(el)

        grad_fill = _build_grad_fill_element(gradient)

        # CT_ShapeProperties is an ordered sequence (fill before a:ln /
        # a:effectLst). PowerPoint silently ignores out-of-order fills, so
        # anchor on the geometry element rather than appending.
        anchor = None
        for tag in ('a:prstGeom', 'a:custGeom', 'a:xfrm'):
            el = sp_pr.find(qn(tag))
            if el is not None:
                anchor = el
                break
        if anchor is not None:
            anchor.addnext(grad_fill)
        else:
            ln_el = sp_pr.find(qn('a:ln'))
            if ln_el is not None:
                sp_pr.insert(list(sp_pr).index(ln_el), grad_fill)
            else:
                sp_pr.insert(0, grad_fill)
    
    def _set_fill_opacity(self, shape, opacity):
        """Set fill opacity using low-level XML manipulation.
        
        Args:
            shape: Shape object
            opacity: 0.0 (fully transparent) to 1.0 (fully opaque)
        """
        from lxml import etree
        # alpha value in OOXML is percentage * 1000 (e.g., 50% = 50000)
        alpha_val = int(opacity * 100000)
        solidFill = shape.fill._xPr.solidFill
        if solidFill is not None:
            srgbClr = solidFill.srgbClr
            if srgbClr is not None:
                # Remove existing alpha if present
                nsmap = {'a': 'http://schemas.openxmlformats.org/drawingml/2006/main'}
                for existing in srgbClr.findall('a:alpha', nsmap):
                    srgbClr.remove(existing)
                # Add alpha element
                alpha_elem = etree.SubElement(srgbClr, '{http://schemas.openxmlformats.org/drawingml/2006/main}alpha')
                alpha_elem.set('val', str(alpha_val))

    def _set_line_opacity(self, shape, opacity):
        """Set line opacity (0.0 = fully transparent, 1.0 = fully opaque) via XML."""
        from lxml import etree
        from pptx.oxml.ns import qn

        ln = shape._element.spPr.find(qn('a:ln'))
        if ln is None:
            return
        solid_fill = ln.find(qn('a:solidFill'))
        if solid_fill is None:
            return
        srgb_clr = solid_fill.find(qn('a:srgbClr'))
        if srgb_clr is None:
            return
        for existing in srgb_clr.findall(qn('a:alpha')):
            srgb_clr.remove(existing)
        alpha_elem = etree.SubElement(srgb_clr, qn('a:alpha'))
        alpha_elem.set('val', str(int(opacity * 100000)))
    

    def _apply_styled_text(self, paragraph, text, default_color=None, default_font_size=None, font_family=None, no_default_color=False, no_default_font=False):
        """Apply styled text to a paragraph.
        
        Supports:
        - {{bold:text}}
        - {{italic:text}}
        - {{#RRGGBB:text}}
        - {{NNpt:text}}
        - {{font=NAME:text}} - the Latin face (and the East Asian one, for a CJK family)
        - {{eafont=NAME:text}} - the East Asian face
        - {{link:URL:text}} - hyperlink
        
        Args:
            font_family: If specified, use this font for halfwidth chars (e.g., 'Lucida Console' for code)
        """
        segments = parse_styled_text(text, auto_spacing=getattr(self, 'auto_spacing', True))
        paragraph.clear()
        from lxml import etree
        from pptx.oxml.ns import qn
        
        for seg in segments:
            if font_family:
                sub_runs = self._split_by_width(seg["text"], halfwidth_font=font_family)
            else:
                sub_runs = self._split_by_width(seg["text"])
            
            for sub_text, font_name in sub_runs:
                # Handle line breaks (\n and \u000b)
                lines = sub_text.replace('\u000b', '\n').split('\n')
                for li, line in enumerate(lines):
                    if li > 0:
                        br = etree.SubElement(paragraph._p, qn('a:br'))
                        # Copy styles to br rPr
                        br_rPr = etree.SubElement(br, qn('a:rPr'))
                        if seg.get("bold"):
                            br_rPr.set('b', '1')
                        if seg.get("underline"):
                            br_rPr.set('u', 'sng')
                    run = paragraph.add_run()
                    run.text = line
                    # PowerPoint's East-Asian line breaking (kinsoku, trailing
                    # punctuation compression) keys off the run language —
                    # without it borderline Japanese lines wrap mid-sentence.
                    if needs_ja_lang(line):
                        run._r.get_or_add_rPr().set('lang', 'ja-JP')
                    # The font this run gets with no marker on it: the deck's,
                    # by character width. None where the font is inherited on
                    # purpose (placeholders, imported lstStyle).
                    deck_font = (None if no_default_font else font_name) or None
                    run.font.name = seg.get("fontName") or deck_font
                    # python-pptx writes only a:latin, which covers Latin
                    # script alone — CJK glyphs resolve through a:ea. Name the
                    # East Asian font on every run the deck fonts, or its
                    # fullwidth font is dropped for Japanese text (measured:
                    # LibreOffice fell back to Noto Sans for a deck that asked
                    # for Noto Serif JP).
                    #
                    # ``font=`` reaches a:ea only for a family that sets CJK
                    # text. It used to for any family, and a Latin face on
                    # Japanese text (an imported run whose text was then
                    # translated, say) became the East Asian font: it has no
                    # such glyphs, so the renderer chose a face itself. That
                    # text now stays in the deck's font, ``eafont=`` names
                    # another, and an inherited run keeps inheriting its own.
                    marked = seg.get("fontName")
                    self._set_east_asian_font(
                        run, seg.get("eaFontName")
                        or (marked if is_east_asian_font(marked) else None)
                        or (self.fonts.get("fullwidth") if deck_font else None))
                    # Set sym font for symbol fonts (Wingdings etc)
                    actual_font = run.font.name
                    if actual_font and actual_font.startswith(('Wingdings', 'Symbol', 'Webdings')):
                        from lxml import etree as _et
                        from pptx.oxml.ns import qn as _qn
                        rPr = run._r.get_or_add_rPr()
                        sym = _et.SubElement(rPr, _qn('a:sym'))
                        sym.set('typeface', actual_font)
                    if seg.get("baseline") is not None:
                        run._r.get_or_add_rPr().set('baseline', str(seg["baseline"]))
                    if seg.get("highlight"):
                        # a:highlight must precede a:latin in CT_TextCharacterProperties
                        from lxml import etree as _et_hl
                        from pptx.oxml.ns import qn as _qn_hl
                        rPr_hl = run._r.get_or_add_rPr()
                        hl = _et_hl.Element(_qn_hl('a:highlight'))
                        srgb_hl = _et_hl.SubElement(hl, _qn_hl('a:srgbClr'))
                        srgb_hl.set('val', seg["highlight"].lstrip('#').upper())
                        latin_hl = rPr_hl.find(_qn_hl('a:latin'))
                        if latin_hl is None:
                            # ``eafont=`` alone leaves a:ea with no a:latin
                            # before it, and a:highlight precedes that too.
                            latin_hl = rPr_hl.find(_qn_hl('a:ea'))
                        if latin_hl is not None:
                            latin_hl.addprevious(hl)
                        else:
                            rPr_hl.append(hl)
                    # Apply all styles per run so multi-line labels render consistently
                    font_size = seg.get("fontSize") or default_font_size
                    if font_size:
                        run.font.size = Pt(font_size)
                    if "color" in seg:
                        hex_color = seg["color"].lstrip("#")
                        run.font.color.rgb = RGBColor(int(hex_color[0:2], 16), int(hex_color[2:4], 16), int(hex_color[4:6], 16))
                    elif "link" not in seg and not no_default_color:
                        tc = self.theme_colors["text"].lstrip("#")
                        run.font.color.rgb = default_color or RGBColor.from_string(tc)
                    if seg.get("bold"):
                        run.font.bold = True
                    if seg.get("italic"):
                        run.font.italic = True
                    if seg.get("underline"):
                        run.font.underline = True
                    if "link" in seg:
                        run.hyperlink.address = seg["link"]
                        run.font.underline = True
    
    def _apply_text_gradient(self, shape, gradient):
        """Apply gradient fill to text in a shape."""
        from lxml import etree
        from pptx.oxml.ns import qn
        
        stops = gradient.get("stops", [])
        angle = gradient.get("angle", 0)
        
        # Find all run elements and apply gradient
        tx_body = shape._element.find(qn('p:txBody'))
        if tx_body is None:
            return
        
        for r in tx_body.findall('.//' + qn('a:r')):
            rPr = r.find(qn('a:rPr'))
            if rPr is None:
                rPr = etree.Element(qn('a:rPr'))
                r.insert(0, rPr)
            
            # Remove existing solidFill and gradFill
            for sf in rPr.findall(qn('a:solidFill')):
                rPr.remove(sf)
            for gf in rPr.findall(qn('a:gradFill')):
                rPr.remove(gf)
            
            # Create gradFill element
            grad_fill = etree.Element(qn('a:gradFill'))
            gs_lst = etree.SubElement(grad_fill, qn('a:gsLst'))
            
            for stop_info in stops:
                pos = int(stop_info.get("position", 0) * 100000)
                color_hex = stop_info.get("color", "#FFFFFF").lstrip("#")
                stop_opacity = stop_info.get("opacity")
                
                gs = etree.SubElement(gs_lst, qn('a:gs'))
                gs.set('pos', str(pos))
                srgb_clr = etree.SubElement(gs, qn('a:srgbClr'))
                srgb_clr.set('val', color_hex.upper())
                
                # Add opacity if specified
                if stop_opacity is not None and stop_opacity < 1:
                    alpha = etree.SubElement(srgb_clr, qn('a:alpha'))
                    alpha.set('val', str(int(stop_opacity * 100000)))
            
            # Add linear gradient with angle
            lin = etree.SubElement(grad_fill, qn('a:lin'))
            lin.set('ang', str(_gradient_angle_to_ooxml(angle)))
            lin.set('scaled', '0')
            
            # Insert gradFill at the beginning of rPr (before latin, ea, cs)
            rPr.insert(0, grad_fill)

    def _apply_text_gradient_runs(self, shape, grad_runs):
        """Apply gradient fill only to runs matching specified text."""
        from lxml import etree
        from pptx.oxml.ns import qn

        grad_map = {gr["text"]: gr["gradient"] for gr in grad_runs}
        tx_body = shape._element.find(qn('p:txBody'))
        if tx_body is None:
            return
        for r in tx_body.findall('.//' + qn('a:r')):
            t = r.find(qn('a:t'))
            if t is None or t.text not in grad_map:
                continue
            gradient = grad_map[t.text]
            rPr = r.find(qn('a:rPr'))
            if rPr is None:
                rPr = etree.Element(qn('a:rPr'))
                r.insert(0, rPr)
            for sf in rPr.findall(qn('a:solidFill')):
                rPr.remove(sf)
            grad_fill = etree.Element(qn('a:gradFill'))
            gs_lst = etree.SubElement(grad_fill, qn('a:gsLst'))
            for stop in gradient.get("stops", []):
                gs = etree.SubElement(gs_lst, qn('a:gs'))
                gs.set('pos', str(int(stop["position"] * 100000)))
                srgb = etree.SubElement(gs, qn('a:srgbClr'))
                srgb.set('val', stop["color"].lstrip("#").upper())
            lin = etree.SubElement(grad_fill, qn('a:lin'))
            lin.set('ang', str(_gradient_angle_to_ooxml(gradient.get("angle", 0))))
            lin.set('scaled', '0')
            rPr.insert(0, grad_fill)

    def _apply_text_outline(self, shape, outline) -> None:
        """Draw an outline around the letters of every run in *shape*.

        ``a:ln`` is the first child of ``CT_TextCharacterProperties``, ahead of the text
        fill, so this runs after the gradients, which insert their fill at the front too.

        Args:
            shape: The shape whose text gets the outline.
            outline: The value of ``textOutline``, see :func:`text_outline_problem`. One
                that cannot be written is reported and left out.
        """
        from lxml import etree
        from pptx.oxml.ns import qn

        problem = text_outline_problem(outline)
        if problem:
            print(f"Warning: textOutline {problem} — ignored", file=sys.stderr)
            return
        opacity = outline.get("opacity", 1)
        for r in shape._element.iter(qn('a:r')):
            rPr = r.find(qn('a:rPr'))
            if rPr is None:
                rPr = etree.Element(qn('a:rPr'))
                r.insert(0, rPr)
            ln = etree.Element(qn('a:ln'))
            ln.set('w', str(round(outline["width"] * 12700)))
            color = etree.SubElement(etree.SubElement(ln, qn('a:solidFill')), qn('a:srgbClr'))
            color.set('val', outline["color"][1:7].upper())
            if opacity < 1:
                etree.SubElement(color, qn('a:alpha')).set('val', str(round(opacity * 100000)))
            rPr.insert(0, ln)

    def _set_east_asian_font(self, run, typeface):
        """Name the run's East Asian typeface (<a:ea>), beside <a:latin>.

        PowerPoint picks the font per script: a:latin for Latin text, a:ea for
        CJK. python-pptx writes only a:latin, so this must be set for Japanese
        text to use the font the deck asked for. No typeface, nothing written.
        """
        if not typeface:
            return
        from lxml import etree
        from pptx.oxml.ns import qn
        rPr = run._r.get_or_add_rPr()
        ea = rPr.find(qn('a:ea'))
        if ea is None:
            # CT_TextCharacterProperties is an ordered sequence: a:ea follows
            # a:latin (and precedes a:cs / a:sym, which other styling adds).
            ea = etree.Element(qn('a:ea'))
            latin = rPr.find(qn('a:latin'))
            if latin is not None:
                latin.addnext(ea)
            else:
                rPr.append(ea)
        ea.set('typeface', typeface)

    def _split_by_width(self, text, halfwidth_font=None):
        """Split text into runs by character width (fullwidth/halfwidth).

        Args:
            text: Text string to split.
            halfwidth_font: Font to use for halfwidth characters (default: self.fonts["halfwidth"]).

        Returns:
            list: List of (text, font_name) tuples.
        """
        if not text:
            return []

        fw_font = self.fonts["fullwidth"]
        hw_font = halfwidth_font or self.fonts["halfwidth"]
        runs = []
        current = []
        current_is_full = is_fullwidth(text[0])

        for char in text:
            char_is_full = is_fullwidth(char)
            if char_is_full == current_is_full:
                current.append(char)
            else:
                runs.append(("".join(current), fw_font if current_is_full else hw_font))
                current = [char]
                current_is_full = char_is_full

        if current:
            runs.append(("".join(current), fw_font if current_is_full else hw_font))

        return runs
    
