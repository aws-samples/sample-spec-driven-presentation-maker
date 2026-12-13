# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Shape-type routing, raw passthrough, and group recursion."""
import contextlib
import contextvars
import sys

from pptx.enum.shapes import MSO_SHAPE_TYPE

from sdpm.engine.accessibility import read_element_metadata
from sdpm.engine.builder.formatting import TEXT_WARPS, warp_guide_names
from ..constants import _NS, get_emu_per_px, _base_element, _hex
from ..xml_helpers import _extract_fill_from_xml
from .shapes import extract_line_element, extract_freeform_element, extract_shape_element
from .textbox import extract_textbox_element
from .media import (extract_video_element, extract_picture_element,
                    _extract_blipfill_image, _save_referenced_images,
                    _image_ext, _save_image_part)

#: Where a group reports which element each of its children became, while a slide is
#: being read (see ``collecting_group_children``). None: nobody is asking.
_GROUP_CHILDREN = contextvars.ContextVar("sdpm_group_children", default=None)


@contextlib.contextmanager
def collecting_group_children(pairs):
    """While open, every group extracted appends ``(source shape id, element)`` to
    ``pairs`` for each child it keeps, at any depth.

    An animation names its target by shape id, and the import turns that into a logical
    ``id`` on the JSON node that builds the shape again. For a shape on the slide the
    caller of ``_dispatch_shape`` has both halves. For a shape inside a group only the
    group has them, and this is how it hands them over: the extractors' signatures are
    a frozen surface (tests/test_converter_elements.py), so the pairs do not travel as
    an argument.
    """
    token = _GROUP_CHILDREN.set(pairs)
    try:
        yield pairs
    finally:
        _GROUP_CHILDREN.reset(token)


def _shape_needs_raw_passthrough(shape):
    """WordArt-class decoration the JSON schema can't express.

    - prstTxWarp: warped text (arch / circle / wave WordArt)
    - run-level blipFill: characters painted with a picture
    """
    try:
        x_el = shape._element
        warp = x_el.find(f'.//{{{_NS["a"]}}}prstTxWarp')
        # A warp the builder can write comes back as the element's own
        # textWarp, below. Only one it cannot — a geometry guide that is not a
        # plain value, which `adjustments` has no field for — still needs the
        # whole shape kept verbatim.
        if warp is not None and warp.get('prst') not in (None, 'textNoShape') \
                and (_read_text_warp(shape) is None
                     or _warped_text_is_styled(
                         x_el, shape.shape_type == MSO_SHAPE_TYPE.TEXT_BOX)):
            return True
        tx_body = x_el.find(f'.//{{{_NS["p"]}}}txBody')
        if tx_body is not None:
            for rpr in tx_body.iter(f'{{{_NS["a"]}}}rPr'):
                if rpr.find(f'{{{_NS["a"]}}}blipFill') is not None:
                    return True
    except Exception:
        pass
    return False


def _warped_text_is_styled(x_el, through_text_pipeline):
    """Whether a warped shape carries WordArt styling no slide-JSON key holds.

    A warp used to send the whole shape down the verbatim path, so everything on
    it survived. Reading the warp back as a key routes the shape through the
    ordinary extractor, which drops what it has no field for.

    ``through_text_pipeline`` is whether this shape comes back as a ``textbox``
    (a ``txBox="1"`` shape). That is the only path that carries a run's own
    properties back, and the only one this condition enumerates for. Measured on
    the other paths (a plain ``p:sp``, a ``freeform``), a run loses
    ``gradFill``, ``pattFill``, ``effectLst``, ``effectDag``, ``uFill``,
    ``uLn``, ``latin``, ``ea``, ``sym`` and the ``strike``, ``cap`` and ``kern``
    attributes — twelve things, where naming them one at a time has already
    missed some three times. So a warped shape that is not a textbox keeps its
    own XML, exactly as it did before the warp became a key.

    On the textbox path the shape still goes verbatim when it carries:

    - ``rPr/a:ln``, an outline around the characters;
    - ``bodyPr/a:scene3d`` or ``a:sp3d``, 3-D WordArt.

    A run-level ``a:effectLst`` (a glow, a shadow) is not listed there: the text
    pipeline does bring it back.
    """
    if not through_text_pipeline:
        return True
    body_pr = x_el.find(f'.//{{{_NS["a"]}}}bodyPr')
    if body_pr is not None and any(body_pr.find(f'{{{_NS["a"]}}}{tag}') is not None
                                   for tag in ('scene3d', 'sp3d')):
        return True
    tx_body = x_el.find(f'.//{{{_NS["p"]}}}txBody')
    if tx_body is None:
        return False
    return any(rpr.find(f'{{{_NS["a"]}}}ln') is not None
               for rpr in tx_body.iter(f'{{{_NS["a"]}}}rPr'))


def _rebased_group_xml(group_xml, off_x, off_y, ch_off_x, ch_off_y, scale_x, scale_y):
    """``group_xml`` with its own ``grpSpPr/xfrm/off`` taken out of the space it was written in.

    A group kept verbatim carries its ``off`` in the child coordinate space of the group that
    holds it. Once that group is taken apart, the offset has to become the one its siblings
    just got — ``off + (own off - chOff) * scale`` — or the whole group lands ``chOff - off``
    away. Read and written in EMU, where the value is still exact.

    Only the group's position changes: ``chOff`` and both extents stay, so the shapes inside
    keep their coordinates and the whole group moves, which is what a group's ``off`` means.
    """
    from lxml import etree as _et
    try:
        el = _et.fromstring(group_xml.encode('utf-8'))
        off = el.find(f'{{{_NS["p"]}}}grpSpPr/{{{_NS["a"]}}}xfrm/{{{_NS["a"]}}}off')
        if off is None:
            return group_xml
        own_x, own_y = int(off.get('x')), int(off.get('y'))
        off.set('x', str(round(off_x + (own_x - ch_off_x) * scale_x)))
        off.set('y', str(round(off_y + (own_y - ch_off_y) * scale_y)))
        return _et.tostring(el, encoding='unicode')
    except Exception:
        return group_xml


def _extract_raw_shape(shape, output_dir, slide_idx, img_counter):
    """Save shape XML verbatim (plus referenced images) for lossless rebuild."""
    from lxml import etree as _et
    elem = _base_element(shape, "rawShape")
    elem["_shapeXml"] = _et.tostring(shape._element, encoding='unicode')
    rid_map, img_counter = _save_referenced_images(shape, output_dir, slide_idx, img_counter, "raw")
    if rid_map:
        elem["_shapeImages"] = rid_map
    return elem, img_counter


def _dispatch_shape(shape, theme_colors=None, color_mapping=None, theme_styles=None, output_dir=None, slide_idx=0, img_counter=0, builder_text_color=None, pptx_path=None, *, slide_background=None):
    """Dispatch shape extraction by type. Returns (elem, img_counter)."""
    elem = None
    if shape.shape_type in (MSO_SHAPE_TYPE.TEXT_BOX, MSO_SHAPE_TYPE.AUTO_SHAPE,
                            MSO_SHAPE_TYPE.FREEFORM) and _shape_needs_raw_passthrough(shape):
        return _extract_raw_shape(shape, output_dir, slide_idx, img_counter)
    if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
        elem, img_counter = extract_group_element(shape, theme_colors, color_mapping, theme_styles, output_dir, slide_idx, img_counter, builder_text_color=builder_text_color, slide_background=slide_background)
    elif shape.shape_type == MSO_SHAPE_TYPE.TEXT_BOX:
        elem = _extract_blipfill_image(shape, output_dir, slide_idx, img_counter)
        if elem:
            img_counter += 1
        else:
            elem = extract_textbox_element(shape, theme_colors, color_mapping, theme_styles, builder_text_color=builder_text_color)
    elif shape.shape_type == MSO_SHAPE_TYPE.PICTURE:
        elem = extract_picture_element(shape, output_dir, slide_idx, img_counter, theme_colors, color_mapping)
        if elem:
            img_counter += 1
    elif shape.shape_type == MSO_SHAPE_TYPE.PLACEHOLDER and shape._element.tag.endswith('}pic'):
        elem = extract_picture_element(shape, output_dir, slide_idx, img_counter, theme_colors, color_mapping)
        if elem:
            img_counter += 1
    elif shape.shape_type == MSO_SHAPE_TYPE.TABLE:
        from ..table import extract_table_element
        elem = extract_table_element(shape, theme_colors, color_mapping, pptx_path)
    elif hasattr(shape, 'has_chart') and shape.has_chart:
        from ..chart import extract_chart_element
        elem = extract_chart_element(shape, theme_colors, color_mapping, builder_text_color=builder_text_color,
                                     slide_background=slide_background)
    elif shape.shape_type == MSO_SHAPE_TYPE.LINE:
        elem = extract_line_element(shape, theme_colors, color_mapping, theme_styles)
    elif shape.shape_type == 16:  # MEDIA (video)
        elem = extract_video_element(shape, output_dir, slide_idx, img_counter)
        if elem:
            img_counter += 1
    elif shape.shape_type in (MSO_SHAPE_TYPE.AUTO_SHAPE, MSO_SHAPE_TYPE.FREEFORM):
        # A picture fill the builder can write comes back as the shape's own
        # imageFill, below. Flattening it into an image element is for the
        # fills it cannot — a crop, an alpha, a duotone — where the shape would
        # otherwise come back without what it carried.
        elem = (None if _image_fill_kind(shape)
                else _extract_blipfill_image(shape, output_dir, slide_idx, img_counter))
        if elem:
            img_counter += 1
            elem.update(read_element_metadata(shape._element))
            return elem, img_counter
        if shape.shape_type == MSO_SHAPE_TYPE.FREEFORM:
            elem = extract_freeform_element(shape, theme_colors, color_mapping, builder_text_color=builder_text_color)
        if not elem:
            # Check if AUTO_SHAPE is actually a line (prst=line)
            try:
                prst = shape._element.spPr.find(f'.//{{{_NS["a"]}}}prstGeom')
                if prst is not None and prst.get('prst') == 'line':
                    elem = extract_line_element(shape, theme_colors, color_mapping, theme_styles)
            except Exception:
                pass
        if not elem:
            elem = extract_shape_element(shape, theme_colors, color_mapping, theme_styles, builder_text_color=builder_text_color)
    # Every kind of shape, a group included, carries its own alt / decorative
    # on its own cNvPr. The builder writes a group as a real p:grpSp, so a
    # group's alt is rebuilt from here rather than dropped.
    if elem:
        elem.update(read_element_metadata(shape._element))
    if elem and elem.get("type") in ("shape", "freeform"):
        image_fill, img_counter = _read_image_fill(shape, output_dir, slide_idx, img_counter)
        if image_fill:
            elem["imageFill"] = image_fill
            # The picture is the surface now; a fill colour read off the same
            # spPr would be the one the picture replaced.
            elem.pop("fill", None)
    if elem and elem.get("type") in ("textbox", "shape", "freeform"):
        warp = _read_text_warp(shape)
        if warp:
            elem["textWarp"] = warp
    return elem, img_counter


def _image_fill_kind(shape):
    """``"stretch"`` / ``"tile"`` when the shape's picture fill is one the builder writes.

    ``None`` for anything else, which includes having no picture fill at all.
    A ``srcRect`` crop, an alpha or a duotone on the blip has no ``imageFill``
    field to come back to, so a shape carrying one is left to the paths that
    keep it whole rather than returned shorn of what it had.
    """
    sp_pr = getattr(shape._element, "spPr", None)
    blip_fill = sp_pr.find(f'{{{_NS["a"]}}}blipFill') if sp_pr is not None else None
    if blip_fill is None:
        return None
    kinds = [child.tag.split('}')[-1] for child in blip_fill]
    if kinds not in (["blip", "stretch"], ["blip", "tile"]):
        return None
    blip = blip_fill.find(f'{{{_NS["a"]}}}blip')
    if len(blip) or blip.get("cstate"):
        return None
    return kinds[1]


def _read_image_fill(shape, output_dir, slide_idx, img_counter):
    """``({"src", "fit"?}, counter)`` for a shape filled with a picture."""
    kind = _image_fill_kind(shape)
    if kind is None or output_dir is None:
        return None, img_counter
    r_ns = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
    blip = shape._element.spPr.find(f'{{{_NS["a"]}}}blipFill/{{{_NS["a"]}}}blip')
    rid = blip.get(f'{{{r_ns}}}embed')
    if not rid:
        return None, img_counter
    try:
        part = shape.part.rels[rid].target_part
        name = f"slide{slide_idx + 1}_fill{img_counter + 1}.{_image_ext(part)}"
        src = _save_image_part(part, output_dir, name)
    except Exception as error:
        print(f"Warning: could not save a shape's picture fill: {error}", file=sys.stderr)
        return None, img_counter
    fill = {"src": src}
    if kind == "tile":
        fill["fit"] = "tile"
    return fill, img_counter + 1


def _read_text_warp(shape):
    """``{"preset", "adjustments"?}`` for a warp the builder can write back.

    ``None`` when the shape has no warp, has one whose preset is outside the
    OOXML enumeration, or has guides the builder cannot reproduce from a list
    of numbers: a formula that refers to another guide, a name the preset does
    not define, or a name out of the preset's own order. Reading one of those
    back would hand the rebuild a warp it writes differently, so the shape
    keeps its verbatim XML instead.
    """
    body_pr = shape._element.find(f'.//{{{_NS["a"]}}}bodyPr')
    warp = body_pr.find(f'{{{_NS["a"]}}}prstTxWarp') if body_pr is not None else None
    preset = warp.get('prst') if warp is not None else None
    if not preset or preset == 'textNoShape' or preset not in TEXT_WARPS:
        return None
    out = {"preset": preset}
    names = warp_guide_names(preset)
    adjustments = []
    for index, gd in enumerate(warp.findall(f'{{{_NS["a"]}}}avLst/{{{_NS["a"]}}}gd')):
        if index >= len(names) or gd.get('name') != names[index]:
            return None
        fmla = gd.get('fmla') or ''
        if not fmla.startswith('val '):
            return None
        try:
            adjustments.append(round(int(fmla[4:]) / 100000, 5))
        except ValueError:
            return None
    if adjustments:
        out["adjustments"] = adjustments
    return out

def _scale_table_tracks(elem, sx, sy):
    """Scale a table's colWidths/rowHeights with its frame.

    The builder sizes columns and rows from these lists, not from width/height,
    so a table in a scaled group (ext != chExt) must carry them in slide space.
    """
    if elem.get("type") != "table":
        return
    if elem.get("colWidths"):
        elem["colWidths"] = [round(w * sx) for w in elem["colWidths"]]
    if elem.get("rowHeights"):
        elem["rowHeights"] = [round(h * sy) for h in elem["rowHeights"]]


def extract_group_element(shape, theme_colors=None, color_mapping=None, theme_styles=None, output_dir=None, slide_idx=0, img_counter=0, builder_text_color=None, *, slide_background=None):
    """Extract group as element dict with nested elements.
    
    Note: python-pptx returns absolute slide coordinates for grouped shapes.
    """
    emu_per_px = get_emu_per_px()
    elem = _base_element(shape, "group", elements=[])
    # Move rotation after elements for consistent key order
    rot = elem.pop("rotation", None)
    if rot is not None:
        elem["rotation"] = rot

    # Save raw XML for groups that can't be losslessly flattened:
    # rotated groups, groups containing freeforms (recursively — vector
    # icon art nests them deep), and groups whose child coordinate space
    # is sub-pixel (px-rounded flattening collapses everything to 0x0).
    #
    # The last two only lose something when the group scales its children.
    # A group written from slide JSON, or one merely moved in PowerPoint,
    # keeps chExt equal to ext, so a child is read on the same terms as a
    # top-level element — and keeping that group verbatim is itself a loss,
    # because the builder then ignores `elements` and an edit to a child
    # never reaches the rebuilt deck. The terms are not quite identical: a
    # freeform inside a group loses `_pathLstXml` and its path is rebuilt
    # from px commands rounded to 0.1 px, which does not show at slide scale.
    def _has_freeforms(g):
        for child in g.shapes:
            if child.shape_type == 6 and _has_freeforms(child):
                return True
            if child._element.tag.endswith('}sp') and child.shape_type == 5:
                return True
        return False

    def _subpixel_children(g):
        xf = g._element.find(f'{{{_NS["p"]}}}grpSpPr/{{{_NS["a"]}}}xfrm')
        che = xf.find(f'{{{_NS["a"]}}}chExt') if xf is not None else None
        if che is None:
            return False
        # chExt in EMU: below ~1px per unit means children live in a
        # miniature coordinate system that px rounding destroys.
        try:
            return 0 < int(che.get('cx', '0')) < int(emu_per_px * 10) or \
                   0 < int(che.get('cy', '0')) < int(emu_per_px * 10)
        except Exception:
            return False

    def _unscaled(g):
        xf = g._element.find(f'{{{_NS["p"]}}}grpSpPr/{{{_NS["a"]}}}xfrm')
        if xf is None:
            return False
        ext = xf.find(f'{{{_NS["a"]}}}ext')
        che = xf.find(f'{{{_NS["a"]}}}chExt')
        if ext is None or che is None:
            return False
        return (ext.get('cx'), ext.get('cy')) == (che.get('cx'), che.get('cy'))

    def _group_carries_its_own(g):
        """Whether the group node itself holds something no child can carry.

        A flip or an effect belongs to the group, not to any one child, and
        nothing reads it back — so taking such a group apart drops it. These
        join rotation as reasons to keep the whole group verbatim, whatever
        its child space is.
        """
        grp_sp_pr = g._element.find(f'{{{_NS["p"]}}}grpSpPr')
        if grp_sp_pr is None:
            return False
        xf = grp_sp_pr.find(f'{{{_NS["a"]}}}xfrm')
        if xf is not None and (xf.get('flipH') or xf.get('flipV')):
            return True
        return any(grp_sp_pr.find(f'{{{_NS["a"]}}}{tag}') is not None
                   for tag in ('effectLst', 'effectDag', 'scene3d'))

    def _keeps_own_xml(g):
        """Whether this group would be kept verbatim if it were extracted on its own."""
        own_rot = g._element.find(f'{{{_NS["p"]}}}grpSpPr/{{{_NS["a"]}}}xfrm')
        own_rot = own_rot.get('rot') if own_rot is not None else None
        own_scaled = not _unscaled(g)
        return (own_rot is not None or _group_carries_its_own(g)
                or (own_scaled and (_has_freeforms(g) or _subpixel_children(g))))

    def _child_group_keeps_own_xml(g):
        """Whether any group below this one keeps its own XML.

        Such a child's XML holds its ``off`` in its parent's child space. Under a scale that
        offset cannot simply be re-based, because the child's interior would have to be
        scaled with it — and the XML is kept precisely because this code cannot rebuild it.
        So a scaled group with such a child is kept whole.
        """
        for sub in g.shapes:
            if sub.shape_type != MSO_SHAPE_TYPE.GROUP:
                continue
            if _keeps_own_xml(sub) or _child_group_keeps_own_xml(sub):
                return True
        return False

    scaled = not _unscaled(shape)
    if rot is not None or _group_carries_its_own(shape) \
            or (scaled and (_has_freeforms(shape) or _subpixel_children(shape)
                            or _child_group_keeps_own_xml(shape))):
        try:
            from lxml import etree as _et
            elem["_groupXml"] = _et.tostring(shape._element, encoding='unicode')
            # Save any images referenced from inside the group XML — see
            # _save_referenced_images for why the rId mapping is required.
            rid_map, img_counter = _save_referenced_images(shape, output_dir, slide_idx, img_counter, "grp")
            if rid_map:
                elem["_groupImages"] = rid_map
        except Exception:
            pass
    
    # Extract group fill (for grpFill inheritance)
    grp_fill_color = None
    grp_fill_gradient = None
    grp_sp_pr = shape._element.find('.//{http://schemas.openxmlformats.org/presentationml/2006/main}grpSpPr')
    if grp_sp_pr is not None:
        sf = grp_sp_pr.find(f'{{{_NS["a"]}}}solidFill')
        gf = grp_sp_pr.find(f'{{{_NS["a"]}}}gradFill')
        if sf is not None:
            srgb = sf.find(f'{{{_NS["a"]}}}srgbClr')
            scheme = sf.find(f'{{{_NS["a"]}}}schemeClr')
            if srgb is not None:
                grp_fill_color = _hex(srgb)
            elif scheme is not None:
                from ..color import _resolve_color_with_transforms
                grp_fill_color = _resolve_color_with_transforms(scheme, theme_colors, color_mapping)
        elif gf is not None:
            fill_info = _extract_fill_from_xml(grp_sp_pr, theme_colors, color_mapping)
            grp_fill_gradient = fill_info.get("gradient")
            # For gradient grpFill, preserve entire group XML for lossless roundtrip
            from lxml import etree as _et
            elem["_groupXml"] = _et.tostring(shape._element, encoding='unicode')
    
    child_pairs = _GROUP_CHILDREN.get()

    def _keep(sub_shape, sub_elem):
        elem["elements"].append(sub_elem)
        if child_pairs is not None:
            child_pairs.append((sub_shape.shape_id, sub_elem))

    # Extract each shape in the group
    for sub_shape in shape.shapes:
        try:
            sub_elem = None
            
            # Handle nested groups recursively
            sub_elem, img_counter = _dispatch_shape(sub_shape, theme_colors, color_mapping, theme_styles, output_dir, slide_idx, img_counter, builder_text_color=builder_text_color, slide_background=slide_background)
            
            if sub_elem:
                # Resolve grpFill: if sub-element has fill=none but XML has grpFill, use group fill
                if sub_elem.get("fill") in (None, "none"):
                    sub_sp = sub_shape._element.find(f'{{{_NS["p"]}}}spPr')
                    if sub_sp is not None and sub_sp.find(f'{{{_NS["a"]}}}grpFill') is not None:
                        if grp_fill_color:
                            sub_elem["fill"] = grp_fill_color
                        elif grp_fill_gradient:
                            sub_elem["gradient"] = grp_fill_gradient
                # Propagate grpFill to nested group children
                if sub_elem.get("type") == "group":
                    grp_sp = sub_shape._element.find(f'{{{_NS["p"]}}}grpSpPr')
                    if grp_sp is not None and grp_sp.find(f'{{{_NS["a"]}}}grpFill') is not None:
                        for child_el in sub_elem.get("elements", []):
                            if child_el.get("fill") in (None, "none"):
                                if grp_fill_color:
                                    child_el["fill"] = grp_fill_color
                                elif grp_fill_gradient:
                                    child_el["gradient"] = grp_fill_gradient

                # Transform coordinates from child coordinate system to slide coordinates
                grp_sp_pr = shape._element.find('.//{http://schemas.openxmlformats.org/presentationml/2006/main}grpSpPr')
                xfrm = grp_sp_pr.find('.//{http://schemas.openxmlformats.org/drawingml/2006/main}xfrm') if grp_sp_pr is not None else None
                
                if xfrm is not None:
                    off = xfrm.find('.//{http://schemas.openxmlformats.org/drawingml/2006/main}off')
                    ext = xfrm.find('.//{http://schemas.openxmlformats.org/drawingml/2006/main}ext')
                    ch_off = xfrm.find('.//{http://schemas.openxmlformats.org/drawingml/2006/main}chOff')
                    ch_ext = xfrm.find('.//{http://schemas.openxmlformats.org/drawingml/2006/main}chExt')
                    
                    if off is not None and ch_off is not None and ext is not None and ch_ext is not None:
                        group_off_x = int(off.get('x'))
                        group_off_y = int(off.get('y'))
                        group_ext_cx = int(ext.get('cx'))
                        group_ext_cy = int(ext.get('cy'))
                        ch_off_x = int(ch_off.get('x'))
                        ch_off_y = int(ch_off.get('y'))
                        ch_ext_cx = int(ch_ext.get('cx'))
                        ch_ext_cy = int(ch_ext.get('cy'))
                        
                        # Transform: abs = group_off + (child - chOff) * (group_ext / ch_ext)
                        child_x = sub_shape.left
                        child_y = sub_shape.top
                        
                        scale_x = group_ext_cx / ch_ext_cx if ch_ext_cx != 0 else 1
                        scale_y = group_ext_cy / ch_ext_cy if ch_ext_cy != 0 else 1
                        
                        abs_x = group_off_x + (child_x - ch_off_x) * scale_x
                        abs_y = group_off_y + (child_y - ch_off_y) * scale_y
                        
                        if sub_elem.get("type") == "line" and "x1" in sub_elem:
                            # Lines carry endpoints, not x/y/width/height —
                            # transform x1/y1/x2/y2 through the group xfrm.
                            def _gx(px_):
                                return round((group_off_x + (px_ * emu_per_px - ch_off_x) * scale_x) / emu_per_px)
                            def _gy(py_):
                                return round((group_off_y + (py_ * emu_per_px - ch_off_y) * scale_y) / emu_per_px)
                            for k in ("x1", "x2"):
                                if sub_elem.get(k) is not None:
                                    sub_elem[k] = _gx(sub_elem[k])
                            for k in ("y1", "y2"):
                                if sub_elem.get(k) is not None:
                                    sub_elem[k] = _gy(sub_elem[k])
                            _keep(sub_shape, sub_elem)
                            continue

                        sub_elem["x"] = round(abs_x / emu_per_px)
                        sub_elem["y"] = round(abs_y / emu_per_px)
                        # A child group kept verbatim carries its own ``off``, in THIS
                        # group's child space, and the builder injects that XML as it is. So
                        # the offset is re-based along with the x/y above.
                        if sub_elem.get("_groupXml"):
                            sub_elem["_groupXml"] = _rebased_group_xml(
                                sub_elem["_groupXml"], group_off_x, group_off_y,
                                ch_off_x, ch_off_y, scale_x, scale_y)
                        sub_elem["width"] = round(sub_shape.width * scale_x / emu_per_px)
                        sub_elem["height"] = round(sub_shape.height * scale_y / emu_per_px)
                        _scale_table_tracks(sub_elem, scale_x, scale_y)
                        # For freeform in group: drop raw path XML, let builder reconstruct
                        # from px coords (which match the group-scaled shape size)
                        if sub_elem.get("type") == "freeform":
                            sub_elem["_xEmu"] = round(abs_x)
                            sub_elem["_yEmu"] = round(abs_y)
                            sub_elem["_widthEmu"] = round(sub_shape.width * scale_x)
                            sub_elem["_heightEmu"] = round(sub_shape.height * scale_y)
                            sub_elem.pop("_pathLstXml", None)
                        
                        # For nested groups, also transform all children recursively
                        if sub_elem.get("type") == "group" and sub_elem.get("elements"):
                            def _apply_group_transform(elements, gox, goy, gcx, gcy, sx, sy):
                                for el in elements:
                                    if el.get("type") == "line" and "x1" in el:
                                        for k in ("x1", "x2"):
                                            if el.get(k) is not None:
                                                el[k] = round((gox + (el[k] * emu_per_px - gcx) * sx) / emu_per_px)
                                        for k in ("y1", "y2"):
                                            if el.get(k) is not None:
                                                el[k] = round((goy + (el[k] * emu_per_px - gcy) * sy) / emu_per_px)
                                        continue
                                    if "x" in el and "y" in el:
                                        old_x = el["x"] * emu_per_px
                                        old_y = el["y"] * emu_per_px
                                        new_x = gox + (old_x - gcx) * sx
                                        new_y = goy + (old_y - gcy) * sy
                                        el["x"] = round(new_x / emu_per_px)
                                        el["y"] = round(new_y / emu_per_px)
                                        # Same re-basing as above, one or more levels down:
                                        # a group kept verbatim is moved by its own ``off``,
                                        # not by the x/y just written.
                                        if el.get("_groupXml"):
                                            el["_groupXml"] = _rebased_group_xml(
                                                el["_groupXml"], gox, goy, gcx, gcy, sx, sy)
                                        if el.get("type") == "freeform":
                                            el["_xEmu"] = round(new_x)
                                            el["_yEmu"] = round(new_y)
                                    if "width" in el:
                                        el["width"] = round(el["width"] * sx)
                                    if "height" in el:
                                        el["height"] = round(el["height"] * sy)
                                    _scale_table_tracks(el, sx, sy)
                                    if el.get("type") == "freeform":
                                        if el.get("_widthEmu"):
                                            el["_widthEmu"] = round(el["_widthEmu"] * sx)
                                        else:
                                            el["_widthEmu"] = round(el["width"] * emu_per_px)
                                        if el.get("_heightEmu"):
                                            el["_heightEmu"] = round(el["_heightEmu"] * sy)
                                        else:
                                            el["_heightEmu"] = round(el["height"] * emu_per_px)
                                        el.pop("_pathLstXml", None)
                                    if el.get("type") == "group" and el.get("elements"):
                                        _apply_group_transform(el["elements"], gox, goy, gcx, gcy, sx, sy)
                            _apply_group_transform(sub_elem["elements"], group_off_x, group_off_y, ch_off_x, ch_off_y, scale_x, scale_y)
                    else:
                        # Fallback: use python-pptx coordinates as-is
                        pass
                
                # Propagate group rotation to child elements
                if shape.rotation != 0:
                    child_rot = sub_elem.get("rotation", 0)
                    sub_elem["rotation"] = round(child_rot + shape.rotation, 1)
                
                _keep(sub_shape, sub_elem)
        except Exception as e:
            print(f"Warning: Failed to extract grouped shape: {e}", file=sys.stderr)
    
    return elem, img_counter
