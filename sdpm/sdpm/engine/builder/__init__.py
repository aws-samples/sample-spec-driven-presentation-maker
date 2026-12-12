# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""PPTX Builder - Core PPTX generation from JSON.

PPTXBuilder is composed from mixin classes:
- FormattingMixin: fill, line, opacity, unit conversion, text styling
- PlaceholderMixin: title, content, section placeholder fills
- TextboxMixin, ShapeMixin, ImageMixin, LineMixin, ChartMixin, TableMixin, GroupMixin
"""
from pathlib import Path

import copy
import json
import sys
from functools import lru_cache

from sdpm.utils.io import read_json

from pptx import Presentation
from pptx.util import Emu, Pt  # noqa: F401
from pptx.dml.color import RGBColor  # noqa: F401
from pptx.enum.shapes import MSO_SHAPE  # noqa: F401
from pptx.enum.shapes import MSO_CONNECTOR  # noqa: F401

from sdpm.utils.text import (  # noqa: F401
    is_fullwidth, normalize_spacing, parse_styled_text,
    _parse_non_link_styles, _expand_styled_newlines,
)
from sdpm.utils.svg import (  # noqa: F401
    _recolor_svg, get_svg_dimensions, generate_qr_svg, add_svg_to_slide,
)
from sdpm.utils.image import resolve_deck_path, resolve_image_path, apply_image_effects  # noqa: F401
from sdpm.utils.effects import apply_effects  # noqa: F401
from sdpm.knowledge.assets import (  # noqa: F401
    ICON_DIR, ICON_LOCAL_DIR, resolve_icon_path, check_icon_exists,
    resolve_asset_path, check_asset_exists,
    _assets_not_installed_error,
)

from sdpm.engine.accessibility import write_document_properties, write_element_metadata
from sdpm.engine.builder.constants import ARCH_GROUP_DEFS  # noqa: F401
from sdpm.engine.builder.document_properties import is_bundled_template, reset_document_properties
from sdpm.engine.builder.formatting import FormattingMixin
from sdpm.engine.builder.placeholder import PlaceholderMixin
from sdpm.engine.builder.shape_ids import (  # noqa: F401
    RAW_XML_KEYS, free_shape_ids, is_raw_xml_element, raw_xml_shape_ids,
)
from sdpm.engine.builder.elements.textbox import TextboxMixin
from sdpm.engine.builder.elements.shape import ShapeMixin
from sdpm.engine.builder.elements.image import ImageMixin
from sdpm.engine.builder.elements.line import LineMixin
from sdpm.engine.builder.elements.chart import ChartMixin
from sdpm.engine.builder.elements.table import TableMixin
from sdpm.engine.builder.elements.group import GroupMixin, takes_element_metadata
from sdpm.engine.builder.elements.interactive import InteractiveMixin
from sdpm.engine.schema.comments import is_comment_element

# Re-export effect presets for backward compatibility
from sdpm.utils.effects import (  # noqa: E402, F401
    SHADOW_PRESETS, GLOW_PRESETS, REFLECTION_PRESETS,
    BEVEL_PRESETS, ROTATION3D_PRESETS,
)


class PPTXBuilder(
    FormattingMixin,
    PlaceholderMixin,
    TextboxMixin,
    ShapeMixin,
    ImageMixin,
    LineMixin,
    ChartMixin,
    TableMixin,
    GroupMixin,
    InteractiveMixin,
):
    """Generate PowerPoint presentations from JSON definitions."""

    # Default slide dimensions (1920x1080 basis)
    SLIDE_WIDTH = 12192000
    SLIDE_HEIGHT = 6858000
    EMU_PER_PX = 6350

    def __init__(self, template_path: Path, custom_template: bool = False,
                 fonts: dict = None, base_dir: Path = None, keep_empty_placeholders: bool = False,
                 default_text_color: str = None, auto_spacing: bool = True,
                 default_background: str = None, write_notes: bool = True,
                 animations_enabled: bool = False,
                 transitions_enabled: bool = False):
        """Initialize PPTXBuilder.

        Args:
            template_path: Path to the PowerPoint template file.
            custom_template: Whether the template is user-provided (vs built-in default).
            fonts: Font configuration dict with "fullwidth" and "halfwidth" keys.
                   Required. Set via presentation.json "fonts" field.
            base_dir: Base directory for resolving relative paths in slide JSON.
            default_text_color: Default color for text and icons (e.g. "#FFFFFF").
                   Required. Set via presentation.json "defaultTextColor" field.
            default_background: Solid background applied to every slide that does
                   not set its own "background" (deck.json "defaultBackground").
                   None keeps the template background.
            write_notes: Write each slide's "notes" as speaker notes. False leaves
                   them out of the .pptx (deck.json "speakerNotes" "markdown").
            animations_enabled: Write object-animation timing (deck.json
                   "animations.enabled" after caller override). False still
                   preserves media timing required for video playback.
            transitions_enabled: Write slide transitions (deck.json
                   "transitions.enabled" after caller override).

        Raises:
            ValueError: If fonts or default_text_color is not provided.
        """
        if fonts is None:
            raise ValueError(
                "'fonts' is required. Set 'fonts' in presentation.json "
                '(e.g. {"fullwidth": "メイリオ", "halfwidth": "Calibri"}). '
                "Run analyze_template to detect fonts from your template."
            )
        if default_text_color is None:
            raise ValueError(
                "'defaultTextColor' is required. Set 'defaultTextColor' in presentation.json "
                '(e.g. "defaultTextColor": "#FFFFFF"). '
                "This color is used as the default for text and icon colors."
            )
        self.prs = Presentation(str(template_path))
        reset_document_properties(self.prs, bundled=is_bundled_template(template_path))
        self.theme_colors, self.is_dark = self._extract_theme_colors(template_path)
        self.theme_colors["text"] = default_text_color
        self.default_background = default_background
        if default_background:
            # The deck ground replaces the template's: auto-colours (tables,
            # icon theme) must judge dark/light against it, not the template.
            self.theme_colors["background"] = default_background
            self.is_dark = self._is_dark_hex(default_background)
        # What an element could not do as written, for the caller to pass on with the
        # build's other warnings ("page03(slug) includes/x.html: …").
        self.build_warnings: list[str] = []
        self.master_idx = 0
        from sdpm.engine import emu_per_px as _emu_per_px
        self.EMU_PER_PX = _emu_per_px(int(self.prs.slide_width))
        self.custom_template = custom_template
        self.fonts = fonts
        self.auto_spacing = auto_spacing  # CJK↔Latin spacing; False = keep source text verbatim
        self.write_notes = write_notes  # False: slide "notes" stay out of the .pptx
        self.keep_empty_placeholders = keep_empty_placeholders
        self.layouts = self._build_layout_map()
        self.invalid_layouts: list[dict] = []  # {"slug", "attempted", "used", "available"}
        self.animations_enabled = animations_enabled
        self.transitions_enabled = transitions_enabled
        # Logical element id -> real shape id, per slide, for animation targets.
        self.identity_registries: dict[str, object] = {}
        self.timing_reports: list[dict] = []
        self.transition_reports: list[dict] = []
        # Raw sidecar manifests already loaded and validated, keyed by their
        # deck-relative path: one deck shares one manifest across its slides.
        self._raw_manifests: dict[str, dict] = {}
        self._base_dir = base_dir if base_dir is not None else Path(".")
        self._list_styles = self._load_list_styles()
        self._clear_slides()

    @staticmethod
    def _is_dark_hex(color: str) -> bool:
        h = color.lstrip('#')
        r, g, b = int(h[:2], 16), int(h[2:4], 16), int(h[4:6], 16)
        return (0.299 * r + 0.587 * g + 0.114 * b) < 128

    @staticmethod
    def _extract_theme_colors(template_path):
        """Extract theme colors from template's clrScheme + clrMap."""
        from sdpm.engine.analyzer import _extract_theme_colors_raw
        return _extract_theme_colors_raw(template_path)

    def _build_layout_map(self):
        """Build layout name → index mapping from template's slide layouts."""
        layouts = {}
        for i, layout in enumerate(self.prs.slide_masters[self.master_idx].slide_layouts):
            name = layout.name if layout.name else f"layout-{i+1:02d}"
            layouts[name] = i
        return layouts

    def _load_list_styles(self):
        """Load bullet/numbering definitions from slide master's bodyStyle."""
        from pptx.oxml.ns import qn
        master = self.prs.slide_masters[self.master_idx]
        tx_styles = master._element.find(qn('p:txStyles'))
        if tx_styles is None:
            return {}
        body_style = tx_styles.find(qn('p:bodyStyle'))
        if body_style is None:
            return {}
        styles = {}
        for i, lvl in enumerate(body_style):
            bu_char = lvl.find(qn('a:buChar'))
            bu_font = lvl.find(qn('a:buFont'))
            bu_auto_num = lvl.find(qn('a:buAutoNum'))
            entry = {
                'marL': lvl.get('marL'),
                'indent': lvl.get('indent'),
            }
            if bu_char is not None:
                entry['buChar'] = bu_char.get('char')
            if bu_font is not None:
                entry['buFont'] = bu_font.get('typeface')
            if bu_auto_num is not None:
                entry['buAutoNum'] = bu_auto_num.get('type')
            styles[i] = entry
        return styles

    def _clear_slides(self):
        while len(self.prs.slides) > 0:
            rId = self.prs.slides._sldIdLst[0].rId
            self.prs.part.drop_rel(rId)
            del self.prs.slides._sldIdLst[0]

    def _get_layout(self, layout_name: str):
        if layout_name not in self.layouts:
            raise ValueError(f"Unknown layout: {layout_name}. Available: {list(self.layouts.keys())}")
        layout_idx = self.layouts[layout_name]
        return self.prs.slide_masters[self.master_idx].slide_layouts[layout_idx]

    def _registry_key(self, slide_slug: str) -> str:
        """Return a collision-free key for one slide's identity registry.

        Slides are keyed by slug for callers that look one up by name, but a
        slug is optional and may repeat, and two slides sharing a key would
        silently discard the first registry (and with it every animation target
        the first slide resolved). Ambiguous keys therefore get a positional
        suffix.
        """
        key = slide_slug or f"#slide{len(self.identity_registries)}"
        if key not in self.identity_registries:
            return key
        return f"{key}#{len(self.identity_registries)}"

    def add_slide(self, slide_def: dict):
        layout_name = slide_def.get("layout")
        if not layout_name:
            raise ValueError(f"'layout' is required. Available layouts: {list(self.layouts.keys())}")
        master_idx = slide_def.get("masterIndex", self.master_idx)
        self._slide_slug = str(slide_def.get("id") or "")  # for warnings that name the slide

        # Search layout in specified master, fallback to default master
        layout = None
        for mi in ([master_idx, self.master_idx] if master_idx != self.master_idx else [self.master_idx]):
            for i, sl in enumerate(self.prs.slide_masters[mi].slide_layouts):
                if (sl.name or f"layout-{i+1:02d}") == layout_name:
                    layout = sl
                    break
            if layout:
                break
        if layout is None:
            # Fallback to keep the build from aborting. Prefer the standard
            # "Blank" layout; otherwise use the first available one. The
            # caller can inspect self.invalid_layouts to surface errors to
            # the responsible composer without breaking the whole run.
            fallback_name = "Blank" if "Blank" in self.layouts else next(iter(self.layouts))
            fallback_idx = self.layouts[fallback_name]
            layout = self.prs.slide_masters[self.master_idx].slide_layouts[fallback_idx]
            self.invalid_layouts.append({
                "slug": slide_def.get("id", ""),
                "attempted": layout_name,
                "used": fallback_name,
                "available": list(self.layouts.keys()),
            })
        slide = self.prs.slides.add_slide(layout)

        # Hidden slide (round-trips PowerPoint's Hide Slide flag)
        if slide_def.get("hidden"):
            slide._element.set("show", "0")

        # Hide Background Graphics (round-trips showMasterSp="0")
        if slide_def.get("hideMasterShapes"):
            slide._element.set("showMasterSp", "0")

        # Animation identity: logical slide JSON ids are registered as the
        # shapes are created, so the timing writer can resolve every target
        # after the whole slide exists (REQ-6.1).
        from sdpm.engine.timing.identity import ShapeIdentityRegistry

        slide_slug = str(slide_def.get("id") or "")
        motion_on = self.animations_enabled or self.transitions_enabled
        registry = ShapeIdentityRegistry(
            slide_slug,
            # Ordinary decks get no extra shape metadata at all: identity is
            # only recorded when a motion feature is switched on.
            write_metadata=motion_on,
            # ...and with both switches off an `id` or `morphId` the registry
            # would refuse does not stop the build, which read neither key
            # before this feature. The shapes are still recorded: a video's
            # play node is restored by its `id` even with animations off.
            enforce=motion_on,
        )
        self.identity_registries[self._registry_key(slide_slug)] = registry

        # The ids this slide's raw XML will bring with it, which every shape the
        # build creates has to stay off (free_shape_ids). Read from the elements
        # as the build will see them: an include is one entry with no XML in it
        # until it is replaced by what its file holds, and an imported group can
        # be one of those. The placeholders cloned from the layout are already in
        # the tree, so they are moved off here — before the registry below reads
        # their ids. An effect that targets a placeholder is written against the
        # id the registry recorded, so a placeholder moved after that would leave
        # the effect on the id it gave up, which is the raw shape's.
        expanded = expand_includes(slide_def.get("elements", []), self._base_dir)
        reserved_ids = raw_xml_shape_ids(expanded)
        free_shape_ids(slide.shapes._spTree, list(slide.shapes._spTree), reserved_ids)

        # Placeholders are registered before they are filled, because filling
        # can delete one (an empty title is removed) and a registered-then-
        # detached shape produces the precise "produced no shape" target error
        # instead of a misleading "unknown target".
        self._register_placeholder_identity(slide, slide_def, registry)

        self._fill_placeholders(slide, slide_def)

        # Per-slide theme override (save/restore around element processing)
        saved_text = self.theme_colors["text"]
        saved_bg = self.theme_colors["background"]
        saved_is_dark = self.is_dark

        bg_color = slide_def.get("background") or self.default_background
        if bg_color:
            from pptx.dml.color import RGBColor
            bg = slide.background
            fill = bg.fill
            fill.solid()
            fill.fore_color.rgb = RGBColor.from_string(bg_color.lstrip('#'))
            self.theme_colors["background"] = bg_color
            self.is_dark = self._is_dark_hex(bg_color)

        slide_text_color = slide_def.get("defaultTextColor")
        if slide_text_color:
            self.theme_colors["text"] = slide_text_color

        # Process elements
        # Z-order: OOXML renders spTree children in document order, and
        # placeholders (from the layout) always precede appended elements.
        # sendToBack moves an element BEFORE the placeholders so e.g. a
        # full-width decorative image no longer covers the title. Multiple
        # sendToBack elements keep their relative order.
        sp_tree = slide.shapes._spTree
        back_cursor = 0
        for child in sp_tree:
            tag = child.tag.split('}')[-1]
            if tag in ('nvGrpSpPr', 'grpSpPr'):
                back_cursor += 1
            else:
                break

        for elem_index, elem in enumerate(expanded):
            if is_comment_element(elem):
                continue  # comment-only entries (section markers, layout regions) are not elements
            n_before = len(sp_tree)
            elem_type = elem.get("type")
            if elem_type == "group":
                self._add_group(
                    slide, elem, registry, f"elements[{elem_index}]", reserved=reserved_ids,
                )
            elif elem_type == "arch-group":
                self._add_arch_group(slide, elem)
            elif elem_type == "table":
                self._add_table(slide, elem)
            elif elem_type == "textbox":
                ph_idx = elem.get("_phIdx")
                if ph_idx is not None:
                    for ph in slide.placeholders:
                        if ph.placeholder_format.idx == ph_idx:
                            paras = elem.get("paragraphs")
                            text = elem.get("text", "")
                            if paras:
                                # Write each paragraph as separate <a:p> to preserve inherited bullets
                                tf = ph.text_frame
                                for pi, para_item in enumerate(paras):
                                    para_text = para_item.get("text", "") if isinstance(para_item, dict) else str(para_item)
                                    if pi == 0:
                                        p = tf.paragraphs[0]
                                    else:
                                        p = tf.add_paragraph()
                                    self._apply_styled_text(p, para_text, no_default_color=True, no_default_font=True)
                                    # Restore bullet and indent from JSON
                                    if isinstance(para_item, dict):
                                        if para_item.get("bullet") is True:
                                            from pptx.oxml.ns import qn as _qn
                                            from lxml import etree as _et
                                            pPr = p._element.get_or_add_pPr()
                                            if para_item.get("marL") is not None:
                                                pPr.set('marL', str(para_item["marL"]))
                                            if para_item.get("indent") is not None:
                                                pPr.set('indent', str(para_item["indent"]))
                                            # Remove buNone if present, add buChar
                                            for bn in pPr.findall(_qn('a:buNone')):
                                                pPr.remove(bn)
                                            if para_item.get("buFont"):
                                                bf = _et.SubElement(pPr, _qn('a:buFont'))
                                                bf.set('typeface', para_item["buFont"])
                                            bc = _et.SubElement(pPr, _qn('a:buChar'))
                                            bc.set('char', '•')
                            elif text.strip():
                                val = text
                                if elem.get("align"):
                                    val = {"text": text, "align": elem["align"]}
                                self._fill_placeholder(ph, val)
                            # Apply position from elem x/y/width/height
                            pos_val = {}
                            if elem.get("x") is not None:
                                pos_val["_x"] = elem["x"]
                            if elem.get("y") is not None:
                                pos_val["_y"] = elem["y"]
                            if elem.get("width") is not None:
                                pos_val["_width"] = elem["width"]
                            if elem.get("height") is not None:
                                pos_val["_height"] = elem["height"]
                            if pos_val:
                                self._apply_placeholder_position(ph, pos_val)
                            break
                else:
                    self._add_textbox(slide, elem)
            elif elem_type == "image":
                self._add_image(slide, elem)
            elif elem_type == "shape":
                self._add_shape(slide, elem)
            elif elem_type == "freeform":
                self._add_freeform_shape(slide, elem)
            elif elem_type == "line":
                self._add_line(slide, elem)
            elif elem_type == "chart":
                self._add_chart(slide, elem)
            elif elem_type == "video":
                self._add_video(slide, elem)
            elif elem_type == "interactive":
                self._add_interactive(slide, elem)
            elif elem_type == "rawShape":
                self._add_raw_shape(slide, elem)
            else:
                import sys as _sys
                print(f"Warning: unknown element type {elem_type!r} skipped "
                      f"(slide {slide_def.get('id', '?')})", file=_sys.stderr)

            # PowerPoint drops out-of-order spPr children (e.g. a:ln after
            # a:effectLst) — normalize every new node to schema order.
            from sdpm.engine.builder.formatting import normalize_sppr_order
            new_nodes = list(sp_tree)[n_before:]
            for node in new_nodes:
                for sp_pr_el in node.iter():
                    if sp_pr_el.tag.split('}')[-1] == 'spPr':
                        normalize_sppr_order(sp_pr_el)

            if not is_raw_xml_element(elem):
                free_shape_ids(sp_tree, list(sp_tree)[n_before:], reserved_ids)

            # alt / decorative belong to the element's own shape (an image
            # label is a second node). A group has its own p:grpSp, so the
            # group's alt lands on the group and each child keeps its own.
            if len(sp_tree) > n_before and takes_element_metadata(sp_tree[n_before], elem):
                write_element_metadata(sp_tree[n_before], elem)

            # Primary target rule: when one element builder creates several
            # shapes (e.g. an image plus its label textbox), the first root
            # node it appended is the animation target and the rest are
            # recorded as extra shapes of the same logical element.
            if elem.get("id") is not None or elem.get("morphId") is not None:
                target_nodes = new_nodes
                if not target_nodes and elem.get("_phIdx") is not None:
                    target_nodes = [
                        ph._element for ph in slide.placeholders
                        if ph.placeholder_format.idx == elem["_phIdx"]
                    ]
                registry.register(
                    elem.get("id"),
                    target_nodes,
                    kind=str(elem_type),
                    source_path=f"elements[{elem_index}]",
                    morph_id=elem.get("morphId"),
                )

            if elem.get("sendToBack"):
                new_nodes = list(sp_tree)[n_before:]
                for node in new_nodes:
                    sp_tree.remove(node)
                    sp_tree.insert(back_cursor, node)
                    back_cursor += 1

        if "notes" in slide_def and self.write_notes:
            self._write_notes(slide, slide_def["notes"], slide_def.get("id"))

        # Remove empty placeholders
        if not self.keep_empty_placeholders:
            for ph in list(slide.placeholders):
                if ph.has_text_frame and not ph.text_frame.text.strip():
                    registry.mark_removed(ph._element)
                    slide.shapes._spTree.remove(ph._element)
                elif not ph.has_text_frame and ph.placeholder_format.type == 18:  # PICTURE
                    registry.mark_removed(ph._element)
                    slide.shapes._spTree.remove(ph._element)

        # Restore per-slide theme override
        self.theme_colors["text"] = saved_text
        self.theme_colors["background"] = saved_bg
        self.is_dark = saved_is_dark

        if slide_def.get("hidden"):
            slide._element.set("show", "0")

        # Transition and timing come last: every shape, note, placeholder and
        # media object now exists, and empty placeholders are gone (REQ-6.1).
        # Each feature is written from whichever representation the slide
        # carries — semantic JSON or a preserved raw fragment.
        self.transition_reports.append(self._write_transition(slide, slide_def, registry, slide_slug))
        self.timing_reports.append(self._write_timing(slide, slide_def, registry, slide_slug))

        return slide

    # -- motion: semantic or preserved raw --------------------------------
    def _write_transition(self, slide, slide_def: dict, registry, slide_slug: str) -> dict:
        """Write the slide's transition from semantic JSON or a raw sidecar."""
        from sdpm.engine.timing.transition import (
            TransitionWriteError, remove_transition, write_slide_transition,
        )

        reference = slide_def.get("_rawTransition")
        if isinstance(reference, dict) and slide_def.get("transition") is not None:
            raise TransitionWriteError(
                f"slide {slide_slug!r}: the slide carries both a semantic transition and a "
                "preserved _rawTransition; sdpm will not apply either rather than guess which "
                "one the deck means (REQ-5.6). Remove one of them."
            )
        if not isinstance(reference, dict):
            return write_slide_transition(
                slide._element,
                slide_def.get("transition"),
                transitions_enabled=self.transitions_enabled,
                slide_slug=slide_slug,
            )
        if not self.transitions_enabled:
            # Transitions off removes transition content and nothing else.
            return {"transition": False, "raw": True, "removed": remove_transition(slide._element)}
        self._replay_raw(slide, reference, registry, kind="transition", slide_slug=slide_slug)
        return {
            "transition": True,
            "raw": True,
            "sidecar": str(reference.get("sidecar", "")),
            "removed": 0,
        }

    def _write_timing(self, slide, slide_def: dict, registry, slide_slug: str) -> dict:
        """Write the slide's timing from semantic JSON or a raw sidecar.

        A slide whose motion was preserved raw has to regenerate *with* that
        motion: ignoring the reference would drop every animation the import
        deliberately kept (REQ-5.5, REQ-6.4). With animations disabled the
        media-only tree recorded at import is replayed instead, and an
        unclassifiable media/object boundary fails here — before the package
        is saved (REQ-5.4).
        """
        from sdpm.engine.timing.writer import (
            TimingWriteError, TimingWriter, insert_in_schema_order, media_timing_nodes, reparse,
            write_slide_timing,
        )

        reference = slide_def.get("_rawTiming")
        if isinstance(reference, dict) and slide_def.get("animations") is not None:
            raise TimingWriteError(
                f"slide {slide_slug!r}: the slide carries both a semantic animations timeline and "
                "a preserved _rawTiming; sdpm will not apply either rather than drop one silently "
                "(REQ-5.6). Remove one of them."
            )
        if not isinstance(reference, dict):
            return write_slide_timing(
                slide._element, slide_def, registry, animations_enabled=self.animations_enabled,
            )
        # Harvested before the replay removes the existing representation:
        # media_timing_nodes returns copies, so they survive it.
        media_nodes = media_timing_nodes(slide._element)
        node = self._replay_raw(slide, reference, registry, kind="timing", slide_slug=slide_slug)
        report = {
            "timing": node is not None,
            "raw": True,
            "animationsEnabled": self.animations_enabled,
            "sidecar": str(reference.get("sidecar", "")),
            "mediaNodes": len(media_nodes),
        }
        if node is None and media_nodes:
            # The preserved tree carried no media of its own, so this build's
            # own media timing is what keeps video playable (REQ-1.4).
            timing = TimingWriter(registry, slide_slug=slide_slug).build(None, media_nodes)
            if timing is not None:
                insert_in_schema_order(slide._element, reparse(timing), "timing")
                report["timing"] = True
                report["mediaOnlyRebuilt"] = True
        return report

    def _replay_raw(self, slide, reference: dict, registry, *, kind: str, slide_slug: str):
        """Replay one preserved fragment into the slide being generated."""
        from sdpm.engine.timing.raw import apply_raw_fragment

        what = f"raw {kind} of slide {slide_slug!r}"
        manifest, root = self._raw_manifest(reference)
        return apply_raw_fragment(
            slide._element,
            reference,
            root=root,
            resolve_shape=lambda logical: registry.resolve(logical, context=what),
            resolve_relationship=self._raw_relationship_resolver(slide, manifest, root, what),
            # Only timing distinguishes object animation from media; a
            # transition fragment is governed by transitions_enabled above.
            animations_enabled=self.animations_enabled or kind != "timing",
            manifest=manifest,
        )

    def _raw_manifest(self, reference: dict) -> tuple[dict, Path]:
        """Load and validate the sidecar manifest that owns one raw reference.

        Returns the manifest and the root its own relative paths resolve
        against. A manifest's paths are relative to the directory owning its
        ``animations/`` subtree, which is the deck root for an active deck and
        the bundle's deck root for a bundle-relative reference. The root is
        therefore derived from the reference, exactly as the remote workspace
        derives it, so the two sides cannot disagree about where a declared
        part lives.

        Validation runs against that root, so a sidecar or media part the
        manifest declares but the deck no longer holds — or whose bytes
        changed — fails before any output is written (REQ-5.5, REQ-6.4).
        """
        from sdpm.engine.timing.raw import (
            MANIFEST_PATH, load_raw_manifest, resolve_within, validate_raw_manifest,
        )

        relative = reference.get("manifest") or MANIFEST_PATH
        if relative not in self._raw_manifests:
            path = resolve_within(self._base_dir, relative, what="raw manifest path")
            root = path.parent.parent
            manifest = load_raw_manifest(path)
            validate_raw_manifest(manifest, root=root)
            self._raw_manifests[relative] = (manifest, root)
        return self._raw_manifests[relative]

    def _raw_relationship_resolver(self, slide, manifest: dict, root: Path, what: str):
        """Return the callable that recreates one copied package part.

        Only a part the validated manifest declares is copied, and only with
        the relationship and content type it recorded, so replay can never
        pull an undeclared file into the package or emit a dangling rId
        (REQ-5.7, security boundary).
        """
        from pptx.opc.package import Part

        from sdpm.engine.timing.raw import (
            RawReplayError, check_relationship, resolve_within, sha256_hex,
        )

        declared = {
            str(part.get("path")): part
            for part in manifest.get("parts") or []
            if isinstance(part, dict)
        }

        def resolve(part_path: str, relationship_type: str, content_type: str) -> str:
            record = declared.get(part_path)
            if record is None:
                raise RawReplayError(
                    f"{what}: the dependency manifest does not declare part {part_path!r}, so sdpm "
                    "will not copy it into the package"
                )
            check_relationship(relationship_type, content_type, what=what)
            blob = resolve_within(root, part_path, what="raw relationship part").read_bytes()
            if sha256_hex(blob) != record.get("sha256"):
                raise RawReplayError(
                    f"{what}: part {part_path!r} does not match the digest the manifest recorded"
                )
            package = slide.part.package
            # The part name is ours to choose, so the recorded path only
            # contributes a conservative extension.
            suffix = Path(part_path).suffix.lstrip(".").lower()
            extension = suffix if suffix.isalnum() else "bin"
            part = Part(package.next_media_partname(extension), content_type, package, blob)
            return slide.part.relate_to(part, relationship_type)

        return resolve

    def _write_notes(self, slide, notes: str, slug: str | None = None) -> None:
        """Write a slide's speaker notes, into a body placeholder added for them when the
        template's notes master gives the notes slide none (``_notes_body``)."""
        try:
            frame = _notes_body(slide.notes_slide).text_frame
        except Exception as exc:  # a build never fails over notes, and never drops them unsaid
            where = f"slide {self.prs.slides.index(slide) + 1}" + (f" ({slug})" if slug else "")
            print(f"Warning: speaker notes of {where} not written: its notes slide has no "
                  f"body placeholder and one could not be added ({exc})", file=sys.stderr)
            return
        frame.clear()
        # The notes page has its own ground and its own text colour, from the notes master.
        # The deck's text colour is for its slides: on a dark deck it is white, and notes
        # written in it print white on the white notes page.
        self._apply_styled_text(frame.paragraphs[0], notes, no_default_color=True)

    def save(self, output_path: Path, title: str | None = None, language: str | None = None):
        _declare_notes_master(self.prs)
        write_document_properties(self.prs, title=title, language=language)
        self.prs.save(str(output_path))


@lru_cache(maxsize=256)
def _include_elements(path: str, _stamp: tuple[int, int]) -> tuple:
    """The elements one include file names, cached against its own mtime.

    A build expands includes twice, deliberately: `_resolve_config` needs the
    element ids to lint a slide it must not alter, and `PPTXBuilder` needs the
    shapes themselves. Keeping one expanded copy for both would put expanded
    elements into `BuildConfig.slides`, which the layout-balance check and the
    per-slide summary also read — so the second pass stays and the file read is
    what gets shared.

    ``_stamp`` is the file's modification time and size, so an edited file is a
    different key rather than a stale hit. It is positional because
    :func:`functools.lru_cache` keys on the arguments it is given.

    One limit worth knowing rather than working around: a rewrite that keeps
    the same size, within the filesystem's timestamp granularity, is the same
    key and returns the old content until the process restarts. That needs
    one-second timestamps — HFS+, FAT, some network filesystems — while APFS
    and ext4 store nanoseconds.

    A read error is raised rather than cached, and :func:`expand_includes`
    turns it into a message naming the deck-relative ``src``: on the Remote
    server the resolved path is a materialised tmpdir, which tells the agent
    reading the error nothing.
    """
    data = read_json(Path(path))
    elements = data if isinstance(data, list) else data.get("elements", [])
    return tuple(elements)


def expand_includes(elements, base_dir: Path) -> list:
    """Replace every ``include`` element with the elements it names.

    One implementation for two readers. The build needs it to produce the
    shapes; the storyboard needs it to know which element ids exist on a slide,
    and inventorying the unexpanded form reported an animation that targets an
    included element as an unknown target.

    A missing include file is skipped rather than raised, which is the build's
    existing behaviour: ``check_includes`` reports it as a warning so one bad
    path does not stop a deck from building. The path goes through
    ``resolve_deck_path``, so an include follows the same rules as an image and
    a video — relative to the deck directory, ``~`` expanded, no ``..``
    segments, and inside the build directory on the Remote server. A path that
    does not pass is skipped with a warning, the way a refused image is.
    """
    expanded: list = []
    for elem in elements or ():
        if not isinstance(elem, dict):
            expanded.append(elem)
            continue
        if elem.get("type") != "include":
            expanded.append(elem)
            continue
        src = elem.get("src", "")
        try:
            include_path = resolve_deck_path(src, base_dir, kind="Include")
        except FileNotFoundError:
            continue  # check_includes reports it before the build
        except ValueError as error:
            print(f"Warning: {error} — include skipped", file=sys.stderr)
            continue
        try:
            stat = include_path.stat()
        except OSError:
            continue
        try:
            included = _include_elements(
                str(include_path), (stat.st_mtime_ns, stat.st_size)
            )
        except (json.JSONDecodeError, ValueError) as error:
            # Named by `src`, the way the deck refers to it. The resolved path
            # is a materialised tmpdir on the Remote server.
            raise ValueError(f"Invalid JSON in include file {src}: {error}")
        # Copied, because the caller may edit what it gets back and the cache
        # hands the same objects to the next reader.
        expanded.extend(copy.deepcopy(element) for element in included)
    return expanded


def resolve_override(slide_def, id_map, visited=None):
    """Resolve override chain and merge elements."""
    if visited is None:
        visited = set()

    override_id = slide_def.get("override")
    if not override_id:
        return slide_def

    if override_id in visited:
        chain = " -> ".join(visited) + f" -> {override_id}"
        raise ValueError(f"Circular override detected: {chain}")

    if override_id not in id_map:
        raise ValueError(f"Override target '{override_id}' not found")

    visited.add(override_id)
    base = resolve_override(id_map[override_id], id_map, visited)

    base_elements = list(base.get("elements", []))
    override_elements = slide_def.get("elements", [])

    result = dict(slide_def)
    result["elements"] = base_elements + override_elements
    result.pop("override", None)

    return result


def validate_icons_in_json(data: dict) -> list:
    """Validate all icons in JSON and return list of missing icons."""
    missing = []
    slides = data.get("slides", [])

    def check_elements(elements):
        if not elements:
            return
        for elem in elements:
            if elem.get("type") == "image":
                src = elem.get("src") or elem.get("path", "")
                if src.startswith("icons:") or src.startswith("assets:"):
                    if not check_asset_exists(src):
                        missing.append(src)
            elif elem.get("type") == "group":
                check_elements(elem.get("elements", []))

    for slide in slides:
        check_elements(slide.get("elements", []))

    return list(set(missing))


def _notes_body(notes_slide):
    """The notes slide's body placeholder, added when the notes master gave it none.

    A notes slide gets its placeholders from the notes master when it is created, and a
    master may hold none: PowerPoint writes the body placeholder onto the notes slide
    itself when notes are typed, so a deck can carry a whole script over an empty notes
    master, and a template taken from that deck has the master and not the slides.
    python-pptx then has no frame to write into (``notes_text_frame`` is None). This adds
    the placeholder PowerPoint would have: ``<p:ph type="body" idx="1"/>``, placed in the
    lower part of the notes page since no master says where it goes.
    """
    from pptx.enum.shapes import PP_PLACEHOLDER
    from pptx.oxml.simpletypes import ST_Direction, ST_PlaceholderSize

    body = notes_slide.notes_placeholder
    if body is not None:
        return body
    shapes = notes_slide.shapes
    taken = {ph.placeholder_format.idx for ph in notes_slide.placeholders}
    idx = 1 if 1 not in taken else max(taken) + 1
    shape_id = shapes._next_shape_id
    shapes._spTree.add_placeholder(
        shape_id, shapes._next_ph_name(PP_PLACEHOLDER.BODY, shape_id, ST_Direction.HORZ),
        PP_PLACEHOLDER.BODY, ST_Direction.HORZ, ST_PlaceholderSize.FULL, idx,
    )
    body = notes_slide.notes_placeholder
    size = notes_slide.part.package.presentation_part.presentation._element.find(
        "{http://schemas.openxmlformats.org/presentationml/2006/main}notesSz")
    if size is not None:
        # Where the notes master of the bundled blank-dark puts it: the lower 39% of the
        # page, with a tenth of the width on either side.
        width, height = int(size.get("cx")), int(size.get("cy"))
        body.left, body.top = round(width * 0.1), round(height * 0.48125)
        body.width, body.height = round(width * 0.8), round(height * 0.39375)
    return body


def _declare_notes_master(prs) -> None:
    """List the notes master in presentation.xml when python-pptx left it out.

    The first ``slide.notes_slide`` makes python-pptx create a notes master and
    relate it to the presentation part, but it does not add
    ``<p:notesMasterIdLst>`` to presentation.xml. PowerPoint repairs that silently;
    Keynote rejects the file ("the file format is invalid") and Quick Look hangs on
    it. The element goes right after ``<p:sldMasterIdLst>``, as the schema orders it.
    """
    from pptx.opc.constants import RELATIONSHIP_TYPE as RT
    from pptx.oxml.ns import qn

    pres = prs.part._element
    if pres.find(qn("p:notesMasterIdLst")) is not None:
        return
    rId = next((rel.rId for rel in prs.part.rels.values() if rel.reltype == RT.NOTES_MASTER), None)
    if rId is None:
        return
    lst = pres.makeelement(qn("p:notesMasterIdLst"), {})
    entry = lst.makeelement(qn("p:notesMasterId"), {qn("r:id"): rId})
    lst.append(entry)
    pres.find(qn("p:sldMasterIdLst")).addnext(lst)
