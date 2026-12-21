# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

"""Make an uploaded SVG safe to store and show as an image.

Active content (scripts, event handlers, script URLs, CSS escapes) is refused. References
that only reach outside the document (external images, ``@import``, ``url()`` other than
``#id``) and editor leftovers (comments, metadata, foreign namespaces) are removed, and the
report says what went and whether the picture may look different. The output is checked
again with the same rules before it is returned.
"""

from __future__ import annotations

import re

from lxml import etree

from sdpm.utils.xml_safe import fromstring

from .rules import AssetRejected

SVG_NS = "http://www.w3.org/2000/svg"
XLINK_NS = "http://www.w3.org/1999/xlink"
XML_NS = "http://www.w3.org/XML/1998/namespace"
_KEPT_NAMESPACES = frozenset({SVG_NS, XLINK_NS, XML_NS})

#: CSS functions that load a resource from a string argument (no url() needed).
#: Matched against a lowercased copy of the CSS. sdpm.tools.attachment.source uses it too.
CSS_RESOURCE_FUNCTION = re.compile(r"(?<![\w-])(?:-webkit-)?(?:image-set|image|cross-fade|src)\(")

_ACTIVE_ELEMENTS = frozenset({"script", "foreignobject", "iframe", "embed", "object", "handler", "listener"})
_ANIMATION_ELEMENTS = frozenset({"set", "animate", "animatetransform", "animatemotion", "animatecolor"})
_FONT_FACE_ELEMENTS = frozenset({"font-face", "font-face-src", "font-face-uri"})
_SAFE_DATA_IMAGE = re.compile(r"data:image/(?:png|jpeg|gif|webp);")
_SCRIPT_URL_PREFIXES = ("javascript:", "vbscript:", "data:")
_URL_NOISE = re.compile(r"[\x00-\x20\x7f-\x9f]")
_CSS_IMPORT = re.compile(r"@import[^;]*;?", re.IGNORECASE)
_CSS_URL = re.compile(r"(?<![\w-])url\(\s*(['\"]?)(.*?)\1\s*\)", re.IGNORECASE | re.DOTALL)
_CSS_URL_START = re.compile(r"(?<![\w-])url\(\s*['\"]?\s*(.)?", re.DOTALL)
_LENGTH = re.compile(r"\s*([0-9]*\.?[0-9]+(?:[eE][-+]?[0-9]+)?)\s*(?:px)?\s*")

# Removal kinds; the visual ones may change how the picture looks.
_VISUAL = frozenset({"external_href", "css_import", "css_url", "font_face"})


def _local(name: str) -> str:
    return name.rsplit("}", 1)[-1].lower()


def _namespace(name: str) -> str | None:
    return name[1:].split("}", 1)[0] if name.startswith("{") else None


def _node_kind(node: etree._Element) -> str:
    if isinstance(node, etree._Comment):
        return "comment"
    if isinstance(node, etree._ProcessingInstruction):
        return "processing_instruction"
    return "entity"


def _active(message: str) -> AssetRejected:
    return AssetRejected("svg_active_content", f"SVG contains active content: {message}")


def _check_css_active(value: str) -> None:
    lowered = value.lower()
    if "\\" in lowered:
        raise _active("a CSS escape")
    if "expression(" in lowered or "javascript:" in lowered:
        raise _active("a script in CSS")


def _clean_css(value: str, removed: set[str]) -> str:
    """``value`` with @import statements removed and url() other than #id replaced by none."""
    _check_css_active(value)
    if "@import" in value.lower():
        value = _CSS_IMPORT.sub("", value)
        removed.add("css_import")

    def replace(match: re.Match) -> str:
        if match.group(2).strip().startswith("#"):
            return match.group(0)
        removed.add("css_url")
        return "none"

    if "url(" in value.lower():
        value = _CSS_URL.sub(replace, value)
    lowered = value.lower()
    if CSS_RESOURCE_FUNCTION.search(lowered):
        raise AssetRejected("svg_external_css", "SVG CSS loads an external resource (image-set(), image(), src() ...)")
    if "@import" in lowered or any(m.group(1) != "#" for m in _CSS_URL_START.finditer(lowered)):
        raise _active("an external CSS reference")
    return value


def _href_target(value: str) -> str:
    return _URL_NOISE.sub("", value).lower()


def _clean(root: etree._Element, removed: set[str]) -> None:
    """Refuse active content in the tree under ``root`` and remove what only reaches outside it."""
    doomed: list[etree._Element] = []
    for element in root.iter():
        if not isinstance(element.tag, str):
            # Comments, processing instructions, entity nodes.
            doomed.append(element)
            removed.add(_node_kind(element))
            continue
        local = _local(element.tag)
        if local in _ACTIVE_ELEMENTS:
            raise _active(f"<{local}>")
        namespace = _namespace(element.tag)
        if namespace is not None and namespace not in _KEPT_NAMESPACES:
            doomed.append(element)
            removed.add("foreign_namespace")
            continue
        if local == "metadata":
            doomed.append(element)
            removed.add("metadata")
            continue
        if local in _FONT_FACE_ELEMENTS:
            doomed.append(element)
            removed.add("font_face")
            continue
        if local in _ANIMATION_ELEMENTS:
            animated = element.get("attributeName", "").rsplit(":", 1)[-1].strip().lower()
            if animated == "href" or animated.startswith("on"):
                raise _active(f"<{local}> animating {animated}")
        for name, value in list(element.attrib.items()):
            attr = _local(name)
            if attr.startswith("on"):
                raise _active(f"the {attr} attribute")
            attr_ns = _namespace(name)
            if attr == "href":
                target = _href_target(value)
                if target.startswith(_SCRIPT_URL_PREFIXES) and not _SAFE_DATA_IMAGE.match(target):
                    raise _active("a script URL in href")
                if not target.startswith("#") and not _SAFE_DATA_IMAGE.match(target):
                    del element.attrib[name]
                    removed.add("link_href" if local == "a" else "external_href")
                continue
            if attr_ns == XML_NS and attr == "base":
                del element.attrib[name]
                removed.add("xml_base")
                continue
            if attr_ns is not None and attr_ns not in _KEPT_NAMESPACES:
                del element.attrib[name]
                removed.add("foreign_namespace")
                continue
            if attr_ns not in (None, SVG_NS):
                continue
            cleaned = _clean_css(value, removed)
            if cleaned != value:
                element.set(name, cleaned)
        if local == "style":
            text = "".join(element.itertext())
            cleaned = _clean_css(text, removed)
            if cleaned != text:
                for child in list(element):
                    element.remove(child)
                element.text = cleaned
    for element in doomed:
        parent = element.getparent()
        if parent is None:
            continue
        # Keep the text that follows the removed node.
        if element.tail:
            previous = element.getprevious()
            if previous is not None:
                previous.tail = (previous.tail or "") + element.tail
            else:
                parent.text = (parent.text or "") + element.tail
        parent.remove(element)


def _parse(data: bytes) -> etree._Element:
    try:
        root = fromstring(data, allow_doctype=True)
    except (etree.XMLSyntaxError, ValueError) as error:
        raise AssetRejected("svg_invalid", f"SVG is not well-formed or safe XML: {error}")
    if root.tag != f"{{{SVG_NS}}}svg":
        raise AssetRejected("svg_invalid", "The root element is not <svg> in the SVG namespace")
    return root


def _length(value: str | None) -> float | None:
    if value is None:
        return None
    match = _LENGTH.fullmatch(value)
    if not match:
        return None
    number = float(match.group(1))
    return number if number > 0 else None


def svg_dimensions(root: etree._Element) -> tuple[float | None, float | None]:
    """Width and height from the viewBox, then from unitless or px width/height."""
    box = root.get("viewBox")
    if box:
        parts = re.split(r"[\s,]+", box.strip())
        if len(parts) == 4:
            try:
                width, height = float(parts[2]), float(parts[3])
            except ValueError:
                width = height = 0.0
            if width > 0 and height > 0:
                return width, height
    return _length(root.get("width")), _length(root.get("height"))


def sanitize_svg_sized(data: bytes) -> tuple[bytes, dict, tuple[float | None, float | None]]:
    """:func:`sanitize_svg` plus the picture's width and height (``None`` when unknown)."""
    root = _parse(data)
    removed: set[str] = set()
    if root.getroottree().docinfo.doctype:
        removed.add("doctype")
    for sibling in (*root.itersiblings(preceding=True), *root.itersiblings()):
        removed.add(_node_kind(sibling))
    _clean(root, removed)
    etree.cleanup_namespaces(root)
    output = etree.tostring(root, xml_declaration=True, encoding="UTF-8")

    # The output must pass the same rules with nothing left to remove.
    again: set[str] = set()
    try:
        _clean(_parse(output), again)
    except AssetRejected as error:
        raise _active(f"left after cleaning ({error.code})")
    if again:
        raise _active(f"left after cleaning ({', '.join(sorted(again))})")

    report = {
        "changed": bool(removed),
        "visual": bool(removed & _VISUAL),
        "removed": sorted(removed),
    }
    return output, report, svg_dimensions(root)


def sanitize_svg(data: bytes) -> tuple[bytes, dict]:
    """The SVG to store and ``{"changed", "visual", "removed"}``; raises AssetRejected.

    Codes: ``svg_invalid`` (not well-formed, external entity, root not an SVG ``<svg>``),
    ``svg_active_content`` (scripts, event handlers, script URLs, CSS escapes),
    ``svg_external_css`` (CSS resource functions such as ``image-set(``).
    """
    output, report, _ = sanitize_svg_sized(data)
    return output, report
