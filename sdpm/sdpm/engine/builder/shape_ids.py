# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Slide-local shape ids: keeping the ones raw XML brings with it to itself.

A slide's shapes are numbered in one id space (``p:cNvPr/@id``), and a reference to
a shape — an animation target, a connector endpoint, a hyperlink — names it by that
id, so no two shapes on a slide may share one. Most of a slide is built from JSON
and python-pptx numbers each shape as it is created, from the ids the slide holds at
that moment. A group or shape the import kept as verbatim XML is appended at the end
of that, carrying the ids it had in the source file, which the numbering could not
see. This module is what keeps the two apart.
"""

#: Element keys whose value is verbatim shape XML the build writes back unchanged.
#: Set by the import for a group or shape it could not express as JSON (a rotated
#: group, a group with a fill of its own, scaled vector art, WordArt).
RAW_XML_KEYS = ("_groupXml", "_shapeXml")


def raw_xml_shape_ids(elements) -> set[int]:
    """The shape ids the raw XML in *elements* brings with it.

    Those ids come from the source file and cannot be renumbered: references
    inside the same XML name shapes by them — a connector's ``a:stCxn`` /
    ``a:endCxn`` endpoints, and preserved animation timing. Every other shape on
    the slide is numbered by python-pptx as it is created, one past the highest id
    in the slide so far, which before the raw XML is appended does not include
    these. :meth:`PPTXBuilder.add_slide` reserves them for that reason.
    """
    from pptx.oxml.ns import qn

    from sdpm.utils import xml_safe

    found: set[int] = set()

    def walk(items) -> None:
        for item in items or ():
            if not isinstance(item, dict):
                continue
            for key in RAW_XML_KEYS:
                fragment = item.get(key)
                if not isinstance(fragment, str) or not fragment:
                    continue
                try:
                    root = xml_safe.fromstring(fragment)
                except Exception:  # unreadable XML fails at its own injection site
                    continue
                for props in root.iter(qn("p:cNvPr")):
                    raw = props.get("id")
                    if raw and raw.isdigit():
                        found.add(int(raw))
            walk(item.get("elements"))

    walk(elements)
    return found


def is_raw_xml_element(elem) -> bool:
    """Whether this element is written from verbatim XML rather than built from parts."""
    return any(isinstance(elem.get(key), str) and elem.get(key) for key in RAW_XML_KEYS)


_ALTERNATE_CONTENT = "{http://schemas.openxmlformats.org/markup-compatibility/2006}AlternateContent"


def _own_shape_props(node) -> list:
    """Every ``p:cNvPr`` that carries a node's own shape id.

    One for a shape. An ``mc:AlternateContent`` is not a shape: it holds the same shape
    twice, once for a reader that knows the content (``mc:Choice``) and once as what a
    reader that does not is shown instead (``mc:Fallback``), both under one id. Its ids
    are therefore one level further down, and there are two of each.
    """
    from pptx.oxml.ns import qn

    if node.tag == _ALTERNATE_CONTENT:
        return node.findall(f"./*/*/*/{qn('p:cNvPr')}")
    props = node.find(f"./*/{qn('p:cNvPr')}")
    return [] if props is None else [props]


def free_shape_ids(sp_tree, nodes, reserved) -> None:
    """Move the shape id of each node in *nodes* off a *reserved* id.

    Called for shapes the build creates, once each is in the tree, with the ids the
    slide's raw XML will bring with it (:func:`raw_xml_shape_ids`). A created shape
    is numbered from the ids in the slide at that moment, which do not yet include
    the raw XML's, and python-pptx numbers a group by filling the lowest gap — so
    without this two shapes end up sharing an id and an animation, a hyperlink or a
    connector aimed at one of them can land on the other.

    Only each node's own id is looked at. Its descendants are either shapes the
    build created, each already moved off by the call for the element that made it,
    or shapes inside raw XML, whose ids are the reserved ones and have to stay.

    The two branches of an ``mc:AlternateContent`` are one shape and move together,
    to one new id.

    A video takes its play node with it. python-pptx's ``add_movie`` writes that
    node into ``p:timing`` the moment the picture is created, naming the picture by
    the id it has then, so a picture moved here would leave the node behind — and
    the id left behind is by definition one the raw XML is about to bring, so the
    node would name that shape instead and the video would have no play control.
    Nothing else the build writes names a new shape by its id.

    Not resolved here: two raw fragments that bring the same id, such as an imported
    group duplicated in the slide's JSON. Neither can give way without the references
    inside its XML being renumbered with it.
    """
    if not reserved:
        return
    for node in nodes:
        moved: dict[str, str] = {}
        for props in _own_shape_props(node):
            current = props.get("id")
            if not (current and current.isdigit() and int(current) in reserved):
                continue
            if current not in moved:
                used = {int(value) for value in sp_tree.xpath("//@id") if value.isdigit()}
                moved[current] = str(max(used | set(reserved)) + 1)
            props.set("id", moved[current])
        if moved:
            _retarget_timing(sp_tree, moved)


def _retarget_timing(sp_tree, moved) -> None:
    """Point the slide's timing at the new id of a shape that was just moved.

    Every ``p:spTgt`` under ``p:timing`` that names an old id is the moved shape's
    own. The shape was numbered one past every id in the slide when it was created,
    so nothing in the slide could have named that id before it existed, and the
    raw XML that will bring the same id is not in the tree yet when this runs.
    """
    from pptx.oxml.ns import qn

    for timing in sp_tree.getroottree().getroot().iter(qn("p:timing")):
        for target in timing.iter(qn("p:spTgt")):
            new = moved.get(target.get("spid"))
            if new is not None:
                target.set("spid", new)
