# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Group and arch-group elements."""
import sys

from sdpm.engine.accessibility import write_element_metadata
from sdpm.engine.builder.constants import ARCH_GROUP_DEFS
from sdpm.engine.builder.shape_ids import free_shape_ids, is_raw_xml_element
from sdpm.engine.schema.comments import is_comment_element
from sdpm.utils import xml_safe
from sdpm.utils.image import resolve_image_path

_A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
_P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"

#: Where each kind of shape node keeps its own transform. A ``p:graphicFrame``
#: (chart, table) carries ``p:xfrm`` directly; everything else nests one
#: ``a:xfrm`` under its properties element.
_XFRM_PATHS = (f"{_P}spPr/{_A}xfrm", f"{_P}xfrm", f"{_P}grpSpPr/{_A}xfrm")


def takes_element_metadata(node, elem):
    """Whether *node* is the shape that carries *elem*'s own ``alt`` / ``decorative``.

    A group's description is of the whole figure, so it belongs on the
    group's own ``p:grpSp``. When no child carried a transform there is no
    box to measure and no group is written (see ``_wrap_in_group_shape``);
    the first child then sits at the group's index, and describing the
    figure there would replace that child's own description.
    """
    if elem.get("type") != "group":
        return True
    return node.tag == f"{_P}grpSp"


def _node_rect(node):
    """``(x, y, cx, cy)`` in EMU for one shape node, or ``None`` without a transform.

    Read from the node's own ``a:off`` / ``a:ext``, which is slide space for
    everything the builder writes. A rotated child's painted area reaches
    outside this rectangle; the group box is not a clip, so the difference
    only shows when someone resizes the group in PowerPoint.
    """
    for path in _XFRM_PATHS:
        xfrm = node.find(path)
        if xfrm is None:
            continue
        off, ext = xfrm.find(f"{_A}off"), xfrm.find(f"{_A}ext")
        if off is None or ext is None:
            continue
        try:
            return (int(off.get("x", 0)), int(off.get("y", 0)),
                    int(ext.get("cx", 0)), int(ext.get("cy", 0)))
        except (TypeError, ValueError):
            return None
    return None


class GroupMixin:
    """Mixin providing group element methods."""

    def _wrap_in_group_shape(self, slide, nodes):
        """Move *nodes* into a real ``p:grpSp`` and return it, or ``None``.

        ``chOff`` / ``chExt`` are set equal to ``off`` / ``ext`` so a child's
        coordinates stay slide coordinates: the children are written by the
        ordinary element paths before they are moved in here, and a child
        coordinate space of its own would shift every one of them.

        Returns ``None`` when no node carries a transform to measure, in which
        case the nodes are left where they are rather than wrapped in a group
        whose box says nothing.
        """
        rects = [rect for rect in (_node_rect(node) for node in nodes) if rect]
        if not rects:
            return None
        left = min(x for x, _, _, _ in rects)
        top = min(y for _, y, _, _ in rects)
        right = max(x + cx for x, _, cx, _ in rects)
        bottom = max(y + cy for _, y, _, cy in rects)

        sp_tree = slide.shapes._spTree
        # Appended at the end of the tree; removing the nodes below slides it
        # back to the index they occupied, so the group keeps their z-order.
        group = slide.shapes.add_group_shape()
        group_el = group._element
        for node in nodes:
            sp_tree.remove(node)
            group_el.append(node)

        xfrm = group_el.find(f"{_P}grpSpPr/{_A}xfrm")
        for tag, first, second in (("off", "x", "y"), ("chOff", "x", "y")):
            node = xfrm.find(f"{_A}{tag}")
            node.set(first, str(left))
            node.set(second, str(top))
        for tag in ("ext", "chExt"):
            node = xfrm.find(f"{_A}{tag}")
            node.set("cx", str(right - left))
            node.set("cy", str(bottom - top))
        return group_el

    def _add_group(self, slide, elem, registry=None, source_path="", reserved=frozenset()):
        """Add group element to slide as a real ``p:grpSp``, or inject raw XML.

        ``registry`` is the slide's :class:`ShapeIdentityRegistry`. With it, an ``id`` or
        ``morphId`` on a child names the shape that child produced, exactly as one on a
        top-level element does, so an effect can target a member of the group and not
        only the group as a whole. ``source_path`` is this group's place in the slide
        JSON (``elements[3]``), for the messages the registry writes.

        ``reserved`` is the slide's set of raw-XML shape ids; a child built here
        is moved off one of them the way a top-level element is (``free_shape_ids``
        in ``add_slide``), since python-pptx numbers it from what the slide holds
        at that moment and the raw XML is appended later.
        """
        # If raw group XML is available, inject directly for lossless roundtrip
        group_xml = elem.get("_groupXml")
        if group_xml:
            from pptx.oxml.ns import qn
            grp_el = xml_safe.fromstring(group_xml)
            # Re-attach images referenced from inside the group: the source
            # rIds are meaningless in this package, so add each saved image
            # as a part of the new slide and rewrite r:embed/r:link.
            self._reattach_xml_images(slide, grp_el, elem.get("_groupImages"))
            self._apply_text_pipeline_to_injected_xml(grp_el)
            spTree = slide._element.find(qn('p:cSld')).find(qn('p:spTree'))
            spTree.append(grp_el)
            self._register_kept_group_members(grp_el, elem, registry, source_path)
            return
        sp_tree = slide.shapes._spTree
        group_start = len(sp_tree)
        for sub_index, sub_elem in enumerate(elem.get("elements", [])):
            if is_comment_element(sub_elem):
                continue
            n_before = len(sp_tree)
            sub_type = sub_elem.get("type")
            sub_path = f"{source_path}.elements[{sub_index}]"
            if sub_type == "group":
                self._add_group(slide, sub_elem, registry, sub_path, reserved)
            elif sub_type == "arch-group":
                self._add_arch_group(slide, sub_elem)
            elif sub_type == "textbox":
                self._add_textbox(slide, sub_elem)
            elif sub_type == "image":
                self._add_image(slide, sub_elem)
            elif sub_type == "shape":
                self._add_shape(slide, sub_elem)
            elif sub_type == "freeform":
                self._add_freeform_shape(slide, sub_elem)
            elif sub_type == "line":
                self._add_line(slide, sub_elem)
            elif sub_type == "chart":
                self._add_chart(slide, sub_elem)
            elif sub_type == "table":
                self._add_table(slide, sub_elem)
            elif sub_type == "video":
                self._add_video(slide, sub_elem)
            elif sub_type == "interactive":
                # A block is one object PowerPoint places itself; it was not tried inside a group.
                self.build_warnings.append(
                    f"{self._block_where(sub_elem.get('src'))}: an interactive element cannot be inside a "
                    "group; put it on the slide — the block is MISSING from the slide")
            elif sub_type == "rawShape":
                self._add_raw_shape(slide, sub_elem)
            else:
                import sys
                print(f"Warning: unknown element type {sub_type!r} inside group skipped",
                      file=sys.stderr)
            # alt / decorative go on the child's own shape (see add_slide). A
            # nested group has one of its own now, so it is no exception.
            if len(sp_tree) > n_before and takes_element_metadata(sp_tree[n_before], sub_elem):
                write_element_metadata(sp_tree[n_before], sub_elem)

            # The group's own p:grpSp is moved off a reserved id by whoever called
            # this group, the way any other new node is.
            if not is_raw_xml_element(sub_elem):
                free_shape_ids(sp_tree, list(sp_tree)[n_before:], reserved)

            # After the move above, never before: the registry records the shape id
            # it reads here, and an effect is written against that record.
            #
            # The child's shapes are still at the end of the tree here; the wrap below
            # moves the same nodes into the group, so what is registered stays what it
            # names. A nested group has wrapped itself by now, and its id names its
            # own p:grpSp. First node is the target, as for a top-level element.
            if registry is not None and (
                sub_elem.get("id") is not None or sub_elem.get("morphId") is not None
            ):
                registry.register(
                    sub_elem.get("id"),
                    list(sp_tree)[n_before:],
                    kind=str(sub_type),
                    source_path=sub_path,
                    morph_id=sub_elem.get("morphId"),
                )

        self._wrap_in_group_shape(slide, list(sp_tree)[group_start:])

    @staticmethod
    def _register_kept_group_members(group_el, elem, registry, source_path):
        """Register the members of a group written back from its own XML.

        The group's children were not built, so nothing registered them. The ids an
        effect needs are on the group instead (``GROUP_MEMBER_IDS_KEY``), keyed by the
        shape id each member has inside that XML. A key that names no shape in it is
        registered as a target that produced no shape, so an effect aimed at it stops
        the build with that reason and is not written against nothing.
        """
        from pptx.oxml.ns import qn

        from sdpm.engine.timing.identity import GROUP_MEMBER_IDS_KEY

        member_ids = elem.get(GROUP_MEMBER_IDS_KEY)
        if registry is None or not isinstance(member_ids, dict):
            return
        shapes = {}
        for props in group_el.iter(qn("p:cNvPr")):
            holder = props.getparent()
            shape = holder.getparent() if holder is not None else None
            if shape is not None:
                shapes.setdefault(props.get("id"), shape)
        for shape_id, logical_id in member_ids.items():
            shape = shapes.get(str(shape_id))
            registry.register(
                logical_id,
                [shape] if shape is not None else [],
                kind="group-member",
                source_path=f"{source_path}.{GROUP_MEMBER_IDS_KEY}[{str(shape_id)!r}]",
            )

    
    def _sanitize_injected_xml(self, xml_el):
        """Replace OLE graphicFrames in injected raw XML with their fallback picture.

        Embedded OLE objects carry an r:id pointing at an oleObject part that
        does not exist in the rebuilt package — PowerPoint then reports the
        presentation as damaged and strips the slide. The mc:Fallback branch
        holds a plain picture of the object, so swap the whole graphicFrame
        for that pic (its r:embed is remapped by _reattach_xml_images).
        """
        ns_p = 'http://schemas.openxmlformats.org/presentationml/2006/main'
        ns_a = 'http://schemas.openxmlformats.org/drawingml/2006/main'
        for gf in list(xml_el.iter(f'{{{ns_p}}}graphicFrame')):
            if gf.find(f'.//{{{ns_p}}}oleObj') is None:
                continue
            parent = gf.getparent()
            if parent is None:
                continue
            pic = gf.find(f'.//{{{ns_p}}}pic')
            if pic is None:
                parent.remove(gf)
                continue
            # Position: the graphicFrame's p:xfrm is authoritative
            frame_xfrm = gf.find(f'{{{ns_p}}}xfrm')
            sp_pr = pic.find(f'{{{ns_p}}}spPr')
            if frame_xfrm is not None and sp_pr is not None:
                from lxml import etree
                a_xfrm = sp_pr.find(f'{{{ns_a}}}xfrm')
                if a_xfrm is None:
                    a_xfrm = etree.Element(f'{{{ns_a}}}xfrm')
                    sp_pr.insert(0, a_xfrm)
                for tag in ('off', 'ext'):
                    src = frame_xfrm.find(f'{{{ns_a}}}{tag}')
                    dst = a_xfrm.find(f'{{{ns_a}}}{tag}')
                    if src is not None:
                        if dst is None:
                            dst = etree.SubElement(a_xfrm, f'{{{ns_a}}}{tag}')
                        for k, v in src.attrib.items():
                            dst.set(k, v)
            parent.replace(gf, pic)

    def _apply_text_pipeline_to_injected_xml(self, xml_el):
        """Apply the spacing and run-language steps to text inside injected XML.

        A rotated group, a group holding freeforms or sub-pixel children, and a
        group whose fill is a gradient are kept as the whole ``p:grpSp`` string
        (``converter/elements/dispatch.py``) and appended verbatim. That string
        is the copy PowerPoint renders: the group's children are extracted into
        the slide JSON as well, but ``_add_group`` returns before it reads them.
        Verbatim means the text never reaches ``_apply_styled_text``, where
        CJK/Latin spacing and the ``ja-JP`` run language are applied — so
        without this pass ``autoSpacing`` has no effect on these shapes, and a
        Japanese run keeps the source deck's language, which stops PowerPoint
        applying kinsoku to it (LibreOffice applies kinsoku whatever the
        language, so a PDF rendered through it hides that).

        Text is rewritten on the parsed element, so no other part of the
        injected XML is re-serialised. Only ``a:r`` text is touched: a field's
        cached ``a:t`` is PowerPoint's to rewrite.
        """
        from lxml import etree
        from pptx.oxml.ns import qn

        from sdpm.utils.text import needs_ja_lang, spacing_points

        xml_space = '{http://www.w3.org/XML/1998/namespace}space'
        auto_spacing = getattr(self, 'auto_spacing', True)
        for para in xml_el.iter(qn('a:p')):
            pairs = []
            for run in para.iter(qn('a:r')):
                t_el = run.find(qn('a:t'))
                if t_el is not None:
                    pairs.append((run, t_el))
            if not pairs:
                continue

            if auto_spacing:
                # One paragraph is one string for the spacing rule: a boundary
                # that falls between two runs has to be found on the joined
                # text, and the space then goes at the end of the run before
                # it, keeping that run's formatting.
                texts = [t_el.text or '' for _, t_el in pairs]
                points = set(spacing_points(''.join(texts)))
                if points:
                    base = 0
                    for (_, t_el), text in zip(pairs, texts):
                        chunk = []
                        for offset, ch in enumerate(text):
                            chunk.append(ch)
                            if base + offset in points:
                                chunk.append(' ')
                        spaced = ''.join(chunk)
                        if spaced != text:
                            t_el.text = spaced
                            if spaced != spaced.strip():
                                t_el.set(xml_space, 'preserve')
                        base += len(text)

            for run, t_el in pairs:
                if not needs_ja_lang(t_el.text or ''):
                    continue
                r_pr = run.find(qn('a:rPr'))
                if r_pr is None:
                    r_pr = etree.Element(qn('a:rPr'))
                    run.insert(0, r_pr)  # CT_RegularTextRun: rPr?, then t
                # An East-Asian language already on the run is the source
                # deck's own and already gets kinsoku; replacing zh-CN or
                # ko-KR with ja-JP would be a guess about the text.
                current = r_pr.get('lang') or ''
                if not current.lower().startswith(('ja', 'zh', 'ko')):
                    r_pr.set('lang', 'ja-JP')

    def _reattach_xml_images(self, slide, xml_el, images_map):
        """Rewrite r:embed/r:link ids in injected XML to freshly added parts."""
        self._sanitize_injected_xml(xml_el)
        if not images_map:
            return
        r_ns = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
        new_rids = {}
        for old_rid, rel_path in images_map.items():
            try:
                img_path = resolve_image_path(rel_path, base_dir=self._base_dir)
                image_part, rid = slide.part.get_or_add_image_part(str(img_path))
                new_rids[old_rid] = rid
            except ValueError as e:
                print(f"Warning: {e} — image skipped", file=sys.stderr)
            except Exception:
                continue
        for el_ref in xml_el.iter():
            for attr in (f'{{{r_ns}}}embed', f'{{{r_ns}}}link'):
                old = el_ref.get(attr)
                if old and old in new_rids:
                    el_ref.set(attr, new_rids[old])

    def _add_raw_shape(self, slide, elem):
        """Inject a verbatim shape XML (WordArt-class passthrough)."""
        shape_xml = elem.get("_shapeXml")
        if not shape_xml:
            return
        from pptx.oxml.ns import qn
        sp_el = xml_safe.fromstring(shape_xml)
        self._reattach_xml_images(slide, sp_el, elem.get("_shapeImages"))
        self._apply_text_pipeline_to_injected_xml(sp_el)
        spTree = slide._element.find(qn('p:cSld')).find(qn('p:spTree'))
        spTree.append(sp_el)

    def _add_arch_group(self, slide, elem):
        """Add AWS architecture group with predefined styling."""
        group_type = elem.get("groupType", "generic")
        x = elem.get("x", 0)
        y = elem.get("y", 0)
        w = elem.get("width", 300)
        h = elem.get("height", 200)
        label = elem.get("label", "")
        icon_size = elem.get("iconSize", 60)
    
        if group_type == "custom":
            color = elem.get("color", "#7D8998")
            dash = elem.get("dashStyle")
            icon_src = elem.get("icon")
            icon_pos = "top-left" if icon_src else None
            label_align = "left" if icon_src else "center"
        else:
            defn = ARCH_GROUP_DEFS.get(group_type, ARCH_GROUP_DEFS["generic"])
            color, dash, icon_src, icon_pos, label_align = defn
            # Theme-aware border color for aws-cloud
            if group_type == "aws-cloud" and not self.is_dark:
                color = "#232F3E"
    
        # Theme-aware label color
        label_color = self.theme_colors["text"]
    
        # Build shape element for the border
        shape_elem = {
            "type": "shape", "shape": "rectangle",
            "x": x, "y": y, "width": w, "height": h,
            "fill": "none", "line": color, "lineWidth": 1.2,
        }
        if dash:
            shape_elem["dashStyle"] = dash
    
        # Add label as shape text
        if label:
            styled_label = f"{{{{{label_color}:{label}}}}}"
            shape_elem["text"] = styled_label
            shape_elem["fontSize"] = 12
            shape_elem["verticalAlign"] = "top"
            # Scale marginLeft proportionally to icon size (px)
            icon_margin = round(79.2 * icon_size / 60)
            if label_align == "left":
                shape_elem["align"] = "left"
                shape_elem["marginLeft"] = icon_margin
                shape_elem["marginTop"] = 14
            elif label_align == "left-no-icon":
                shape_elem["align"] = "left"
                shape_elem["marginTop"] = 14
            elif label_align == "center" and icon_pos == "top-center":
                shape_elem["align"] = "center"
                shape_elem["marginTop"] = icon_margin
            else:
                shape_elem["align"] = "center"
                shape_elem["marginTop"] = 14
    
        self._add_shape(slide, shape_elem)
    
        # Add icon
        if icon_src and icon_pos:
            icon_elem = {"type": "image", "src": icon_src, "width": icon_size, "height": icon_size}
            if icon_pos == "top-left":
                icon_elem["x"] = x + 1
                icon_elem["y"] = y + 1
            elif icon_pos == "top-center":
                icon_elem["x"] = x + (w - icon_size) / 2
                icon_elem["y"] = y + 1
            self._add_image(slide, icon_elem)
    

