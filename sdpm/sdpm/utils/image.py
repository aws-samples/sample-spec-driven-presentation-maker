# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Image utilities: deck file path resolution and image effects."""
from pathlib import Path

from sdpm.knowledge.assets import resolve_asset_path
from sdpm.utils import xml_safe

# When True, every deck file path (image, video, include) must resolve inside
# the deck directory. MCP Remote turns it on at startup: its build runs in a
# per-request working directory, and only files placed there belong to the deck.
# Local keeps absolute paths: there the agent and the user read local files anyway.
_confine_to_base_dir = False


def confine_paths_to_base_dir(enabled: bool = True) -> None:
    """Require deck file paths to resolve inside ``base_dir`` (process-wide)."""
    global _confine_to_base_dir
    _confine_to_base_dir = enabled


def resolve_deck_path(src: str, base_dir: Path | None = None, kind: str = "File") -> Path:
    """Resolve a file path an element names (image, video, include) to a file.

    ``~`` is expanded; a relative path is taken from ``base_dir`` (the deck
    directory) when given. ``..`` segments are refused. With
    :func:`confine_paths_to_base_dir` on, the resolved path (symlinks followed)
    must also lie inside the resolved ``base_dir``.

    Raises:
        ValueError: The path does not follow these rules.
        FileNotFoundError: The file does not exist.
    """
    if ".." in Path(src).parts:
        raise ValueError(f"{kind} path must not contain '..': {src}")
    path = Path(src).expanduser()
    if not path.is_absolute() and base_dir is not None:
        path = Path(base_dir) / path
    path = path.resolve()
    if _confine_to_base_dir:
        if base_dir is None or not path.is_relative_to(Path(base_dir).resolve()):
            raise ValueError(f"{kind} path must be inside the deck directory: {src}")
    if not path.exists():
        raise FileNotFoundError(f"{kind} not found: {src}")
    return path


def resolve_image_path(src: str, theme: str = "light", base_dir: Path | None = None) -> Path:
    """Resolve image source to file path.

    ``icons:``/``assets:`` references go to the asset lookup, which refuses
    ``..`` segments itself. Any other value is a file path, resolved by
    :func:`resolve_deck_path`.
    """
    if src.startswith("icons:") or src.startswith("assets:"):
        return resolve_asset_path(src, theme)
    return resolve_deck_path(src, base_dir, kind="Image")


def _add_blip_effect(blip, tag):
    """Add a blip effect before a:extLst, which CT_Blip requires to come last (SVG blips carry one)."""
    from lxml import etree
    from pptx.oxml.ns import qn

    effect = etree.Element(qn(tag))
    ext_lst = blip.find(qn('a:extLst'))
    if ext_lst is not None:
        ext_lst.addprevious(effect)
    else:
        blip.append(effect)
    return effect


def apply_image_effects(pic_element, elem_def):
    """Apply image-specific effects (crop, mask, brightness/contrast/saturation, duotone)."""
    from lxml import etree
    from pptx.oxml.ns import qn

    crop = elem_def.get("crop")
    mask = elem_def.get("mask")
    mask_adj = elem_def.get("maskAdjustments")
    brightness = elem_def.get("brightness")
    contrast = elem_def.get("contrast")
    saturation = elem_def.get("saturation")
    duotone = elem_def.get("duotone")
    blip_effects = elem_def.get("_blipEffects")

    if not any([crop, mask, brightness is not None, contrast is not None, saturation is not None, duotone, blip_effects]):
        return

    if crop:
        blip_fill = pic_element.find(qn('p:blipFill'))
        if blip_fill is None:
            blip_fill = pic_element.find(qn('pic:blipFill'))
        if blip_fill is not None:
            for sr in blip_fill.findall(qn('a:srcRect')):
                blip_fill.remove(sr)
            src_rect = etree.Element(qn('a:srcRect'))
            if crop.get("left"):
                src_rect.set('l', str(int(crop["left"] * 1000)))
            if crop.get("top"):
                src_rect.set('t', str(int(crop["top"] * 1000)))
            if crop.get("right"):
                src_rect.set('r', str(int(crop["right"] * 1000)))
            if crop.get("bottom"):
                src_rect.set('b', str(int(crop["bottom"] * 1000)))
            blip = blip_fill.find(qn('a:blip'))
            if blip is not None:
                blip.addnext(src_rect)
            else:
                blip_fill.insert(0, src_rect)

    if mask:
        sp_pr = pic_element.find(qn('p:spPr'))
        if sp_pr is None:
            sp_pr = pic_element.find(qn('pic:spPr'))
        if sp_pr is not None:
            for pg in sp_pr.findall(qn('a:prstGeom')):
                sp_pr.remove(pg)
            mask_map = {
                "circle": "ellipse", "oval": "ellipse", "ellipse": "ellipse",
                "rounded_rectangle": "roundRect", "roundRect": "roundRect",
                "hexagon": "hexagon", "triangle": "triangle",
                "diamond": "diamond", "pentagon": "pentagon",
                "star_5_point": "star5", "heart": "heart",
            }
            prst = mask_map.get(mask, mask)
            geom = etree.SubElement(sp_pr, qn('a:prstGeom'))
            geom.set('prst', prst)
            av_lst = etree.SubElement(geom, qn('a:avLst'))
            if mask_adj:
                if prst == "roundRect":
                    # Historical JSON semantics: 0–1 of full rounding.
                    gd = etree.SubElement(av_lst, qn('a:gd'))
                    gd.set('name', 'adj')
                    gd.set('fmla', f'val {int(mask_adj[0] * 50000)}')
                else:
                    # Generic presets: raw OOXML fractions (val = adj*100000).
                    # Single-adjust presets (round1Rect, …) use gd name 'adj';
                    # multi-adjust presets (round2SameRect, snip2SameRect, …)
                    # use adj1..adjN.
                    for i, val in enumerate(mask_adj):
                        gd = etree.SubElement(av_lst, qn('a:gd'))
                        gd.set('name', 'adj' if len(mask_adj) == 1 else f'adj{i + 1}')
                        gd.set('fmla', f'val {int(val * 100000)}')

    if brightness is not None or contrast is not None:
        blip_fill = pic_element.find(qn('p:blipFill'))
        if blip_fill is None:
            blip_fill = pic_element.find(qn('pic:blipFill'))
        if blip_fill is not None:
            blip = blip_fill.find(qn('a:blip'))
            if blip is not None:
                for lum in blip.findall(qn('a:lum')):
                    blip.remove(lum)
                lum = _add_blip_effect(blip, 'a:lum')
                if brightness is not None:
                    lum.set('bright', str(int(brightness * 1000)))
                if contrast is not None:
                    lum.set('contrast', str(int(contrast * 1000)))

    if saturation is not None:
        blip_fill = pic_element.find(qn('p:blipFill'))
        if blip_fill is None:
            blip_fill = pic_element.find(qn('pic:blipFill'))
        if blip_fill is not None:
            blip = blip_fill.find(qn('a:blip'))
            if blip is not None:
                # a:satMod is a colour transform, not a blip effect: CT_Blip
                # rejects it and renderers ignore it. -100 maps exactly to the
                # a:grayscl blip effect (ECMA-376 Part 1, CT_Blip in §20.1.8).
                # shortcut: other values write nothing (lint warns); a:hsl
                # could cover them once it is confirmed to render
                # in PowerPoint for Mac and LibreOffice.
                for old in blip.findall(qn('a:satMod')) + blip.findall(qn('a:grayscl')):
                    blip.remove(old)
                if saturation <= -100:
                    _add_blip_effect(blip, 'a:grayscl')

    if duotone and isinstance(duotone, list) and len(duotone) >= 2:
        blip_fill = pic_element.find(qn('p:blipFill'))
        if blip_fill is None:
            blip_fill = pic_element.find(qn('pic:blipFill'))
        if blip_fill is not None:
            blip = blip_fill.find(qn('a:blip'))
            if blip is not None:
                for dt in blip.findall(qn('a:duotone')):
                    blip.remove(dt)
                duo = _add_blip_effect(blip, 'a:duotone')
                for color in duotone[:2]:
                    srgb = etree.SubElement(duo, qn('a:srgbClr'))
                    srgb.set('val', color.lstrip("#"))

    if blip_effects:
        blip_fill = pic_element.find(qn('p:blipFill'))
        if blip_fill is None:
            blip_fill = pic_element.find(qn('pic:blipFill'))
        if blip_fill is not None:
            blip = blip_fill.find(qn('a:blip'))
            if blip is not None:
                for effect_xml in blip_effects:
                    effect_el = xml_safe.fromstring(effect_xml)
                    blip.insert(0, effect_el)
