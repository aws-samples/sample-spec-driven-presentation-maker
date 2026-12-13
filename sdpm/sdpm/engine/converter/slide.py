# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Slide extraction."""
import sys
import defusedxml
defusedxml.defuse_stdlib()

import xml.etree.ElementTree as ET




from .constants import _NS, get_emu_per_px, _extract_autofit_props, _position_diff
from .color import _resolve_scheme_color
from .text import _extract_styled_text
from .elements import (extract_textbox_element, extract_picture_element, _dispatch_shape)
from .elements.dispatch import collecting_group_children

#: ``a:graphicData/@uri`` of a SmartArt frame.
_DIAGRAM_URI = "http://schemas.openxmlformats.org/drawingml/2006/diagram"

def detect_layout(slide):
    """Detect slide layout type."""
    # Check layout name first
    try:
        name = slide.slide_layout.name.lower()
        if 'thank' in name:
            return "thankyou"
        if 'agenda' in name:
            return "agenda"
        if 'section' in name:
            if 'sub' in name:
                return "subsection"
            return "section"
        if 'left line' in name:
            return "content"
    except Exception:
        pass

    for shape in slide.shapes:
        if not shape.is_placeholder:
            continue
        ph_type = shape.placeholder_format.type
        if ph_type == 3:  # SUBTITLE
            return "title"
        if ph_type == 4:  # CENTER_TITLE subtitle
            return "title"

    has_title = False
    has_content = False
    for shape in slide.shapes:
        if shape.is_placeholder:
            ph_type = shape.placeholder_format.type
            if ph_type == 1:
                has_title = True
            elif ph_type in (2, 7):  # BODY, OBJECT
                has_content = True

    # Distinguish content from title_only by checking for left line decoration
    if has_title and not has_content:
        try:
            name = slide.slide_layout.name.lower()
            if 'content' in name or 'bulleted' in name or 'subtitle' in name:
                return "content"
        except Exception:
            pass
        # Check for left accent line (content layout marker)
        for shape in slide.shapes:
            emu_px = get_emu_per_px()
            if not shape.is_placeholder and shape.left < 50 * emu_px:
                if shape.width < 20 * emu_px and shape.height > 500 * emu_px:
                    return "content"
        return "title_only"

    if has_title and has_content:
        return "content"
    return "title_only"

def _resolve_inherited_styles(elements, slide, theme_colors, color_mapping):
    """Resolve inherited text color, fontSize, fontFamily from shape's lstStyle/defRPr."""
    emu_per_px = get_emu_per_px()
    if not theme_colors or not color_mapping:
        return
    for elem in elements:
        if elem.get("type") not in ("textbox", "shape"):
            continue
        if not elem.get("text") and not elem.get("paragraphs") and not elem.get("items"):
            continue
        for shape in slide.shapes:
            if not shape.has_text_frame:
                continue
            if round(shape.left / emu_per_px) == elem.get("x") and round(shape.top / emu_per_px) == elem.get("y"):
                elem.update(_extract_autofit_props(shape))
                defRPr = shape.text_frame._txBody.find(f'.//{{{_NS["a"]}}}lstStyle//{{{_NS["a"]}}}defRPr')
                if defRPr is not None:
                    if not elem.get("_lstStyle"):
                        sz = defRPr.get('sz')
                        if sz and not elem.get("fontSize"):
                            all_sizes = [r.font.size for p in shape.text_frame.paragraphs for r in p.runs if r.font.size]
                            if not all_sizes:
                                elem["fontSize"] = int(sz) // 100
                    if not elem.get("fontColor") and not elem.get("_phIdx"):
                        # Skip for placeholders (theme handles color) and inline-colored text
                        all_runs_have_color = all(
                            r.font.color.type is not None
                            for p in shape.text_frame.paragraphs for r in p.runs if r.text.strip()
                        )
                        if not all_runs_have_color:
                            scheme = defRPr.find(f'.//{{{_NS["a"]}}}schemeClr')
                            if scheme is not None:
                                resolved = _resolve_scheme_color(scheme.get('val'), theme_colors, color_mapping)
                                if resolved:
                                    elem["fontColor"] = resolved
                if not elem.get("fontFamily"):
                    run_fonts = set()
                    all_have_font = True
                    for p in shape.text_frame.paragraphs:
                        for r in p.runs:
                            if r.font.name:
                                run_fonts.add(r.font.name)
                            elif r.text.strip():
                                all_have_font = False
                    if len(run_fonts) == 1 and all_have_font:
                        elem["fontFamily"] = run_fonts.pop()
                break

def _kept_groups(elements):
    """Split a slide's elements by how the build treats them.

    Returns ``(unbuilt, kept)``. ``unbuilt`` holds the ``id()`` of every element dict
    under a group kept as its own XML (``_groupXml``): the build writes that XML back
    and reads none of them, so none is a node that recreates a shape. ``kept`` lists
    those groups, outermost only, which is where the build looks for their members.
    """
    unbuilt, kept = set(), []

    def mark(children):
        for child in children:
            if isinstance(child, dict):
                unbuilt.add(id(child))
                mark(child.get("elements") or ())

    def walk(children):
        for element in children:
            if not isinstance(element, dict) or element.get("type") != "group":
                continue
            if element.get("_groupXml") is not None:
                kept.append(element)
                mark(element.get("elements") or ())
            else:
                walk(element.get("elements") or ())

    walk(elements)
    return unbuilt, kept


def _kept_group_members(kept):
    """Map the id of each shape in a kept group's XML to that group's element.

    The group's own id is in the map too. It is never looked up here: the group is an
    element of its own, and an element is asked before this map is.
    """
    from sdpm.utils import xml_safe

    members = {}
    for group in kept:
        try:
            root = xml_safe.fromstring(group["_groupXml"])
        except Exception:  # an unreadable string names no member
            continue
        for props in root.iter(f'{{{_NS["p"]}}}cNvPr'):
            shape_id = props.get("id")
            if shape_id and shape_id.isdigit():
                members.setdefault(int(shape_id), group)
    return members


#: Why a shape the file holds as ``mc:AlternateContent`` produced no node: the import
#: carries such a shape over as the picture kept beside it, and this one has none.
_NO_PICTURE_BESIDE_IT = (
    "is an equation, ink or another shape kept without a picture of it, "
    "which the import does not carry over"
)


def _why_left_out(shape):
    """Finish the sentence "<name> ..." for a shape that produced no JSON node."""
    data = shape._element.find(f'.//{{{_NS["a"]}}}graphicData')
    if data is not None and data.get("uri") == _DIAGRAM_URI:
        return "is a SmartArt, which the import does not carry over"
    return "is a kind of shape the import does not carry over"


def _extract_motion(slide, slide_dict, slide_slug, element_targets, placeholder_targets, sidecar_writer,
                    group_xml_kept=True, absent=None, warnings=None):
    """Recover this slide's animations and transition into the slide JSON.

    Returns the per-slide detection flags the deck switches are derived from
    (REQ-1.2). Failures are deliberately **not** swallowed the way the rest of
    this extractor tolerates odd packages: an unmappable animation target or an
    uncopyable relationship has to stop the import rather than silently produce
    a deck whose motion is gone (REQ-5.7, REQ-6.4).

    ``absent`` maps the source id of every shape this extractor produced no
    node for to an :class:`~sdpm.engine.timing.reader.AbsentShape`. Motion
    addressed to one of those is dropped and described in ``warnings`` instead
    of stopping the import: the shape is not in the imported deck either way.
    """
    from sdpm.engine.timing.reader import (
        MotionReadError,
        apply_motion_to_slide_json,
        drop_absent_targets,
        read_slide_motion,
    )

    absent = absent or {}
    motion = read_slide_motion(
        slide._element, slide_slug=slide_slug, part=slide.part, absent=absent,
    )
    # The one exception to "stop rather than lose motion": a shape this
    # extractor produced no node for. Its animation has nothing to animate in
    # the imported deck, so it is taken out and reported, and the import goes
    # on. A target missing for any other reason still stops it below.
    motion, dropped = drop_absent_targets(motion, absent, slide_slug=slide_slug)
    if warnings is not None:
        warnings.extend(dropped)
    references: dict[str, dict] = {}
    for key, fragment in (("_rawTiming", motion.raw_timing), ("_rawTransition", motion.raw_transition)):
        if fragment is None:
            continue
        if sidecar_writer is None:
            raise MotionReadError(
                f"slide {slide_slug!r} carries {fragment.kind} XML sdpm cannot decode "
                f"({'; '.join(fragment.reasons) or 'unknown content'}) and no import bundle is "
                "available to preserve it; converting it would lose the setting"
            )
        references[key] = sidecar_writer.add_fragment(slide_slug, fragment)
    for asset in motion.assets:
        if sidecar_writer is None:
            raise MotionReadError(
                f"slide {slide_slug!r} references the sound asset {asset.path!r} and no import "
                "bundle is available to copy it into"
            )
        sidecar_writer.add_asset(asset)
    # A child of a group is a node like any other, unless the group is kept as its
    # own XML: then the XML is what is built, and a name has to go on the group.
    # A caller that drops that XML afterwards (``group_xml_kept=False``) is left with
    # the children as the only nodes, so there they take the names themselves.
    kept_members = {}
    if group_xml_kept and (motion.element_ids or motion.morph_ids):
        unbuilt, kept = _kept_groups(slide_dict.get("elements") or ())
        if kept:
            element_targets = [pair for pair in element_targets if id(pair[1]) not in unbuilt]
            kept_members = _kept_group_members(kept)
    apply_motion_to_slide_json(
        slide_dict,
        motion,
        element_targets=element_targets,
        placeholder_targets=placeholder_targets,
        kept_group_members=kept_members,
        raw_references=references,
    )
    return {
        "animations": motion.has_object_animation,
        "transitions": motion.has_transition,
    }


def extract_slide(slide, theme_colors=None, color_mapping=None, theme_styles=None, master_idx=0, output_dir=None, slide_idx=0, pptx_path=None, use_layout_names=False, builder_text_color=None, builder_background=None, sidecar_writer=None, motion_out=None, group_xml_kept=True, warnings=None):
    """Extract slide content to dict.

    ``sidecar_writer`` is a :class:`sdpm.engine.timing.raw.RawSidecarWriter`
    for the deck being converted; it receives any timing/transition XML that
    cannot be decoded semantically plus the semantic sound assets. When
    ``motion_out`` is a dict it collects this slide's animation/transition
    detection flags, which :func:`pptx_to_json` turns into the deck switches.
    ``group_xml_kept`` is False when the caller strips ``_groupXml`` from the result
    (the minimal output): an animated member of such a group is then named on its
    own child node, which is the node that build reads. ``warnings`` is a list
    that receives one line for every piece of motion left out because its shape
    was (see :func:`_extract_motion`).
    """
    from sdpm.engine.timing.reader import AbsentShape

    emu_per_px = get_emu_per_px()
    #: source shape id -> why this slide has no JSON node for that shape.
    absent = {}
    #: (source spid, element dict) for every extracted element, so a recovered
    #: logical animation ID lands on the JSON node that recreates that shape.
    #: A group adds its children to it (collecting_group_children).
    element_targets = []
    placeholder_targets = {}
    if use_layout_names:
        layout_name = slide.slide_layout.name if slide.slide_layout.name else f"layout-{master_idx+1:02d}"
    else:
        layout_name = detect_layout(slide)
    slide_dict = {
        "layout": layout_name,
        "masterIndex": master_idx
    }
    # Hidden slide (right-click → Hide Slide in PowerPoint)
    if slide._element.get("show") == "0":
        slide_dict["hidden"] = True
    # Hide Background Graphics (master shapes suppressed on this slide).
    # Losing this made master decoration (e.g. a white cover shape) reappear
    # over the slide's own background fill.
    if slide._element.get("showMasterSp") == "0":
        slide_dict["hideMasterShapes"] = True
    
    # Extract slide background (if different from layout)
    bg_extra_element = None
    try:
        bg = slide.background._element.find(f'{{{_NS["p"]}}}bg')
        if bg is not None:
            bgPr = bg.find(f'{{{_NS["p"]}}}bgPr')
            if bgPr is not None:
                solid = bgPr.find(f'{{{_NS["a"]}}}solidFill')
                if solid is not None:
                    srgb = solid.find(f'{{{_NS["a"]}}}srgbClr')
                    scheme = solid.find(f'{{{_NS["a"]}}}schemeClr')
                    resolved = None
                    color_el = None
                    if srgb is not None:
                        resolved = f"#{srgb.get('val')}"
                        color_el = srgb
                    elif scheme is not None:
                        from .color import _resolve_color_with_transforms
                        resolved = _resolve_color_with_transforms(scheme, theme_colors, color_mapping)
                        color_el = scheme
                    if resolved:
                        # Semi-transparent background: approximate by blending
                        # toward white (the typical master background).
                        alpha_el = color_el.find(f'{{{_NS["a"]}}}alpha') if color_el is not None else None
                        if alpha_el is not None:
                            try:
                                a = int(alpha_el.get('val')) / 100000
                                rr = int(resolved[1:3], 16)
                                gg = int(resolved[3:5], 16)
                                bb = int(resolved[5:7], 16)
                                blend = lambda c: round(c * a + 255 * (1 - a))  # noqa: E731
                                resolved = f"#{blend(rr):02X}{blend(gg):02X}{blend(bb):02X}"
                            except Exception:
                                pass
                        slide_dict["background"] = resolved
                else:
                    # Gradient / image backgrounds: the builder only supports a
                    # solid slide background, so emit a full-slide element at
                    # the bottom of the z-order instead of dropping the fill.
                    try:
                        prs_obj = slide.part.package.presentation_part.presentation
                        slide_w = round(prs_obj.slide_width / emu_per_px)
                        slide_h = round(prs_obj.slide_height / emu_per_px)
                    except Exception:
                        slide_w, slide_h = 1920, 1080
                    grad = bgPr.find(f'{{{_NS["a"]}}}gradFill')
                    blip_fill = bgPr.find(f'{{{_NS["a"]}}}blipFill')
                    patt = bgPr.find(f'{{{_NS["a"]}}}pattFill')
                    if patt is not None:
                        # Pattern background (e.g. dotGrid graph paper): the
                        # builder supports patternFill on shapes, so emit a
                        # full-slide rectangle at the bottom of the z-order.
                        from .color import _resolve_color_with_transforms

                        def _patt_color(tag, default):
                            clr = patt.find(f'{{{_NS["a"]}}}{tag}')
                            if clr is None:
                                return default
                            srgb_c = clr.find(f'{{{_NS["a"]}}}srgbClr')
                            if srgb_c is not None:
                                return f"#{srgb_c.get('val')}"
                            scheme_c = clr.find(f'{{{_NS["a"]}}}schemeClr')
                            if scheme_c is not None:
                                return _resolve_color_with_transforms(
                                    scheme_c, theme_colors, color_mapping) or default
                            return default

                        bg_extra_element = {
                            "type": "shape",
                            "shape": "rectangle",
                            "x": 0, "y": 0, "width": slide_w, "height": slide_h,
                            "patternFill": {
                                "pattern": patt.get('prst', 'dotGrid'),
                                "fgColor": _patt_color('fgClr', '#D9D9D9'),
                                "bgColor": _patt_color('bgClr', '#FFFFFF'),
                            },
                            "line": "none",
                            "_noEffects": True,
                        }
                    elif grad is not None:
                        from .xml_helpers import _extract_fill_from_xml
                        fill_info = _extract_fill_from_xml(bgPr, theme_colors, color_mapping)
                        if fill_info.get("gradient"):
                            bg_extra_element = {
                                "type": "shape",
                                "shape": "rectangle",
                                "x": 0, "y": 0, "width": slide_w, "height": slide_h,
                                "gradient": fill_info["gradient"],
                                "line": "none",
                            }
                    elif blip_fill is not None and output_dir:
                        blip = blip_fill.find(f'{{{_NS["a"]}}}blip')
                        rid = blip.get(f'{{{_NS["r"]}}}embed') if blip is not None else None
                        if rid is None and blip is not None:
                            # SVG-only background: the raster embed is absent and
                            # the reference lives on the svgBlip extension.
                            svg_blip = blip.find(
                                './/{http://schemas.microsoft.com/office/drawing/2016/SVG/main}svgBlip')
                            if svg_blip is not None:
                                rid = svg_blip.get(f'{{{_NS["r"]}}}embed')
                        if rid:
                            img_part = slide.part.related_part(rid)
                            ext = img_part.content_type.split('/')[-1].replace('jpeg', 'jpg').replace('svg+xml', 'svg')
                            img_name = f"slide{slide_idx+1}_bg.{ext}"
                            img_dir = output_dir / "images"
                            img_dir.mkdir(parents=True, exist_ok=True)
                            (img_dir / img_name).write_bytes(img_part.blob)
                            bg_extra_element = {
                                "type": "image",
                                "src": f"images/{img_name}",
                                "x": 0, "y": 0, "width": slide_w, "height": slide_h,
                                "fit": "cover",
                                # keep artwork colors (SVG bg would otherwise be
                                # recolored to the theme text color)
                                "iconColor": "none",
                            }
    except Exception:
        pass
    
    # Extract placeholders by idx
    placeholders = {}
    dup_placeholder_ids = set()  # extras when one slide reuses a placeholder idx
    for shape in slide.shapes:
        if not shape.is_placeholder or not shape.has_text_frame or not shape.text_frame.text.strip():
            continue
        idx = shape.placeholder_format.idx
        ph_type = shape.placeholder_format.type
        # Skip system placeholders
        if ph_type in (10, 11, 12, 13, 14, 15, 16):  # DATE, SLIDE_NUMBER, FOOTER, HEADER, etc.
            continue
        str_idx = str(idx)
        # Orphaned placeholder: the layout has no placeholder with this idx
        # (idx 0xFFFFFFFF, or a slide that outlived its layout). The builder
        # can never match it, so rescue it as a positioned textbox instead.
        try:
            layout_idxs = {ph.placeholder_format.idx for ph in slide.slide_layout.placeholders}
        except Exception:
            layout_idxs = None
        if layout_idxs is not None and idx not in layout_idxs:
            dup_placeholder_ids.add(shape.shape_id)
            continue
        if str_idx in placeholders:
            # Duplicate placeholder idx on one slide (Google Slides exports do
            # this — e.g. two TITLE/idx=0 shapes). The dict can hold only one,
            # so rescue the extras as positioned textbox elements below.
            dup_placeholder_ids.add(shape.shape_id)
            continue
        text = shape.text
        # Styled text for title
        if shape == slide.shapes.title:
            default_tc = None
            if color_mapping:
                tx1 = color_mapping.get('tx1', 'dk1')
                if theme_colors and tx1 in theme_colors:
                    default_tc = theme_colors[tx1]
            paras = [p for p in shape.text_frame.paragraphs]
            if paras:
                # Style every paragraph, not just the first — multi-paragraph
                # titles (common in Google Slides exports) lost lines 2+.
                styled = "\n".join(
                    _extract_styled_text(p.runs, theme_colors, color_mapping, default_text_color=default_tc, paragraph=p)
                    for p in paras
                )
            else:
                styled = text
            text = styled if styled != shape.text else shape.text
        val = text
        # Check for explicit font size (all runs same size)
        all_runs = [r for p in shape.text_frame.paragraphs for r in p.runs]
        all_sizes = [r.font.size for r in all_runs]
        common_size = all_sizes[0] if all_sizes and all(s is not None for s in all_sizes) and len(set(all_sizes)) == 1 else None
        if common_size:
            from pptx.util import Pt
            val = {"text": text, "fontSize": round(common_size / Pt(1))}
        # Preserve position if different from layout
        try:
            for lph in slide.slide_layout.placeholders:
                if lph.placeholder_format.idx == idx:
                    diff = _position_diff(shape, lph)
                    if diff:
                        if isinstance(val, str):
                            val = {"text": val}
                        val.update(diff)
                    break
        except Exception:
            pass
        # Preserve alignment if explicit
        try:
            align = shape.text_frame.paragraphs[0].alignment
            if align is not None:
                align_map = {1: "left", 2: "center", 3: "right", 4: "justify"}
                a = align_map.get(int(align))
                if a:
                    if isinstance(val, str):
                        val = {"text": val}
                    val["align"] = a
        except Exception:
            pass
        placeholders[str_idx] = val
        placeholder_targets[shape.shape_id] = str_idx
    if placeholders:
        slide_dict["placeholders"] = placeholders
    
    # Extract speaker notes
    try:
        if slide.has_notes_slide and slide.notes_slide.notes_text_frame:
            notes_text = slide.notes_slide.notes_text_frame.text.strip()
            if notes_text:
                slide_dict["notes"] = notes_text
    except Exception:
        pass
    
    # Extract content from placeholders as textboxes (to preserve position)
    elements = []
    if bg_extra_element is not None:
        elements.append(bg_extra_element)
    
    for shape in slide.shapes:
        if shape.is_placeholder and shape.placeholder_format.type in (2, 7, 13):
            if shape.has_text_frame and shape.text.strip():
                elem = extract_textbox_element(shape, theme_colors, color_mapping, theme_styles, is_placeholder=True, builder_text_color=builder_text_color)
                if elem and (elem.get("text", "").strip() or elem.get("paragraphs")):
                    elem["_phIdx"] = shape.placeholder_format.idx
                    # Preserve lstStyle from layout placeholder or shape itself
                    layout_ph = None
                    try:
                        for lph in slide.slide_layout.placeholders:
                            if lph.placeholder_format.idx == shape.placeholder_format.idx:
                                layout_ph = lph
                                break
                    except Exception:
                        pass
                    src = layout_ph if layout_ph is not None else shape
                    lstStyle = src._element.find('.//{http://schemas.openxmlformats.org/drawingml/2006/main}lstStyle')
                    if lstStyle is not None and len(lstStyle) > 0:
                        # Merge spcBef/spcAft from master bodyStyle if missing
                        try:
                            master = slide.slide_layout.slide_master
                            txStyles = master.element.find('.//{http://schemas.openxmlformats.org/presentationml/2006/main}txStyles')
                            bodyStyle = txStyles.find(f'{{{_NS["p"]}}}bodyStyle') if txStyles is not None else None
                            if bodyStyle is not None:
                                for lvl in lstStyle:
                                    tag = lvl.tag.split('}')[1]
                                    master_lvl = bodyStyle.find(f'{{{_NS["a"]}}}{tag}')
                                    if master_lvl is not None:
                                        for spc_tag in ('spcBef', 'spcAft', 'lnSpc'):
                                            if lvl.find(f'{{{_NS["a"]}}}{spc_tag}') is None:
                                                master_spc = master_lvl.find(f'{{{_NS["a"]}}}{spc_tag}')
                                                if master_spc is not None:
                                                    from copy import deepcopy
                                                    lvl.append(deepcopy(master_spc))
                        except Exception:
                            pass
                        elem["_lstStyle"] = ET.tostring(lstStyle, encoding='unicode')
                    # Resolve color if all runs inherit
                    runs = [r for p in shape.text_frame.paragraphs for r in p.runs]
                    if runs and any(r.font.color.type is None for r in runs):
                        # Skip fontColor for _phIdx elements (theme handles it)
                        pass
                    # Apply spcAft from lstStyle to paragraphs (textbox doesn't inherit lstStyle spacing)
                    if elem.get("paragraphs") and elem.get("_lstStyle"):
                        try:
                            _lst = ET.fromstring(elem["_lstStyle"])
                            _lvl1 = _lst.find(f'{{{_NS["a"]}}}lvl1pPr')
                            if _lvl1 is not None:
                                _spcAft = _lvl1.find(f'{{{_NS["a"]}}}spcAft/{{{_NS["a"]}}}spcPts')
                                if _spcAft is not None:
                                    sa_val = int(_spcAft.get('val'))
                                    for p in elem["paragraphs"]:
                                        if isinstance(p, dict) and p.get("spaceAfter") is None:
                                            p["spaceAfter"] = sa_val
                                _lnSpc = _lvl1.find(f'{{{_NS["a"]}}}lnSpc/{{{_NS["a"]}}}spcPct')
                                if _lnSpc is not None:
                                    ls_val = int(_lnSpc.get('val'))
                                    for p in elem["paragraphs"]:
                                        if isinstance(p, dict) and p.get("lineSpacingPct") is None:
                                            p["lineSpacingPct"] = ls_val
                        except Exception:
                            pass
                    elem.update(_extract_autofit_props(shape))
                    element_targets.append((shape.shape_id, elem))
                    # Resolve bodyPr margins from master placeholder
                    if not elem.get("marginLeft") and not elem.get("marginRight"):
                        try:
                            for mph in slide.slide_layout.slide_master.placeholders:
                                if mph.placeholder_format.type in (2, 7):  # BODY, OBJECT
                                    mbp = mph._element.find('.//{http://schemas.openxmlformats.org/drawingml/2006/main}bodyPr')
                                    if mbp is not None:
                                        lIns = mbp.get('lIns')
                                        rIns = mbp.get('rIns')
                                        if lIns is not None:
                                            elem["marginLeft"] = round(int(lIns) / emu_per_px)
                                        if rIns is not None:
                                            elem["marginRight"] = round(int(rIns) / emu_per_px)
                                    break
                        except Exception:
                            pass
                    elements.append(elem)
    
    # Rescue duplicate-idx placeholders (recorded above) as positioned
    # textboxes — their text would otherwise be silently dropped.
    for shape in slide.shapes:
        if shape.shape_id not in dup_placeholder_ids:
            continue
        try:
            elem = extract_textbox_element(shape, theme_colors, color_mapping, theme_styles, is_placeholder=True, builder_text_color=builder_text_color)
            if elem and (elem.get("text", "").strip() or elem.get("paragraphs")):
                elem["x"] = round(shape.left / emu_per_px)
                elem["y"] = round(shape.top / emu_per_px)
                elem["width"] = round(shape.width / emu_per_px)
                elem["height"] = round(shape.height / emu_per_px)
                elements.append(elem)
                element_targets.append((shape.shape_id, elem))
        except Exception:
            pass

    # Extract placeholder images (PICTURE type or pic element)
    img_counter = 0
    for shape in slide.shapes:
        if shape.is_placeholder and (shape.placeholder_format.type == 18 or shape._element.tag.endswith('}pic')):
            try:
                img = shape.image
                ext = img.content_type.split('/')[-1].replace('jpeg', 'jpg')
                img_name = f"slide{slide_idx+1}_img{img_counter}.{ext}"
                if output_dir:
                    img_dir = output_dir / "images"
                    img_dir.mkdir(parents=True, exist_ok=True)
                    (img_dir / img_name).write_bytes(img.blob)
                elem = {
                    "type": "image",
                    "src": f"images/{img_name}",
                    "x": round(shape.left / emu_per_px),
                    "y": round(shape.top / emu_per_px),
                    "width": round(shape.width / emu_per_px),
                    "height": round(shape.height / emu_per_px),
                }
                elements.append(elem)
                element_targets.append((shape.shape_id, elem))
                img_counter += 1
            except Exception:
                pass
    
    # Extract non-placeholder elements
    # img_counter continues from placeholder images
    # Z-order: the builder fills placeholders first and appends elements
    # after, so a non-placeholder shape that came BEFORE a placeholder in the
    # original spTree would jump in front of it. Mark those sendToBack so the
    # builder restores the original stacking (e.g. a full-width decorative
    # image behind the title).
    _seen_placeholder = False
    _has_used_placeholder = any(
        s.is_placeholder and s.has_text_frame and s.text.strip()
        for s in slide.shapes
    )
    # The background the builder drew behind this slide (charts default their
    # muted text and slice borders to it): its own, else the first master's bg1
    slide_background = slide_dict.get("background") or builder_background
    for shape in slide.shapes:
        if shape.is_placeholder:
            _seen_placeholder = True
            continue
        
        try:
            with collecting_group_children(element_targets):
                elem, img_counter = _dispatch_shape(shape, theme_colors, color_mapping, theme_styles, output_dir, slide_idx, img_counter, builder_text_color=builder_text_color, pptx_path=pptx_path, slide_background=slide_background)
            if elem:
                # Skip tiny invisible connector stubs (e.g. w=20, h=0 decorative connectors)
                if elem.get("type") == "line":
                    dx = abs(elem.get("x2", 0) - elem.get("x1", 0))
                    dy = abs(elem.get("y2", 0) - elem.get("y1", 0))
                    if dx <= 30 and dy <= 30:
                        absent[shape.shape_id] = AbsentShape(
                            shape.name, "is a connector too short to draw, which the import leaves out")
                        continue
                if _has_used_placeholder and not _seen_placeholder:
                    elem["sendToBack"] = True
                elements.append(elem)
                element_targets.append((shape.shape_id, elem))
            else:
                absent[shape.shape_id] = AbsentShape(shape.name, _why_left_out(shape))
        except Exception as e:
            print(f"Warning: Failed to extract shape {shape.name}: {e}", file=sys.stderr)
            absent[shape.shape_id] = AbsentShape(shape.name, f"could not be imported ({e})")
    
    # Extract mc:AlternateContent fallback images (3D models, etc.)
    _mc_ns = 'http://schemas.openxmlformats.org/markup-compatibility/2006'
    block_counter = 0
    for ac in slide.element.find(f'.//{{{_NS["p"]}}}spTree').findall(f'{{{_mc_ns}}}AlternateContent'):
        # An interactive block comes back as one: its document and its picture go into
        # the deck, so a rebuild puts the same block on the slide, not a still of it.
        from sdpm.engine.interactive.extract import extract_interactive_block
        block_elem, _block_shape_id = extract_interactive_block(ac, slide, output_dir, slide_idx, block_counter)
        if block_elem is not None:
            block_counter += 1
            elements.append(block_elem)
            # A block is two shapes in the file, its web view and the picture shown where
            # that cannot run, under one id, and that id is what an animation on the block
            # names. Unrecorded, the id named no node and was not a shape left out, so a
            # deck sdpm itself built with an animated block could not be imported again.
            if _block_shape_id is not None:
                element_targets.append((_block_shape_id, block_elem))
            continue
        fb = ac.find(f'{{{_mc_ns}}}Fallback')
        pic = fb.find(f'{{{_NS["p"]}}}pic') if fb is not None else None
        why = _NO_PICTURE_BESIDE_IT
        if pic is not None:
            # There is a picture, so "kept without a picture" is not what happened if
            # nothing comes of it.
            why = "has a picture kept beside it that the import could not carry over"
            try:
                from pptx.shapes.picture import Picture
                pic_shape = Picture(pic, slide.part)
                elem = extract_picture_element(pic_shape, output_dir, slide_idx, img_counter, theme_colors, color_mapping)
                if elem:
                    img_counter += 1
                    elements.append(elem)
                    # The picture stands in for what the file holds beside it (a 3D model,
                    # anything this reader has no element for) and carries that shape's
                    # id, so an animation on the shape is an animation on this picture.
                    # Unrecorded, the id named no node and was not a shape left out
                    # either, which stopped the import of the whole deck.
                    element_targets.append((pic_shape.shape_id, elem))
                    continue
            except Exception as e:
                why = f"could not be imported ({e})"
        # Nothing came over for this shape: there is no picture beside it (an equation
        # keeps a shape with a picture fill there, not a picture; ink keeps nothing this
        # reader has an element for), or the picture could not be read. It is a shape
        # left out, by every id it goes by in the file, so an animation on it is dropped
        # with a warning like any other's instead of stopping the import as a target
        # that names nothing does.
        for named in ac.iter(f'{{{_NS["p"]}}}cNvPr'):
            ident = named.get("id") or ""
            if ident.isdigit():
                absent.setdefault(int(ident), AbsentShape(named.get("name") or "", why))

    # Resolve inherited text color and fontSize from shape's lstStyle/defRPr
    _resolve_inherited_styles(elements, slide, theme_colors, color_mapping)

    if elements:
        slide_dict["elements"] = elements

    # Animations and transitions are read last: every element and placeholder
    # the slide produced is now known, so a recovered animation target can be
    # mapped onto the JSON node that will recreate its shape.
    detected = _extract_motion(
        slide,
        slide_dict,
        f"slide-{slide_idx + 1:03d}",
        element_targets,
        placeholder_targets,
        sidecar_writer,
        group_xml_kept=group_xml_kept,
        absent=absent,
        warnings=warnings,
    )
    if motion_out is not None:
        motion_out.update(detected)

    return slide_dict
