# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""What a pack's style HTML may hold.

A style is shown in the Web UI's preview frame. The frame runs no scripts, but the browser
still loads what CSS ``url()``, ``@import``, links and image sources point at, so a style
from outside the organisation could make every viewer's browser contact a third party.
A pack style may therefore hold no element that runs or loads anything (``<script>``,
``<iframe>``, ``<link>``, ``<meta http-equiv>`` and the like), no event-handler attribute,
and no URL other than a fragment (``#…``) or an inline image (``data:image/…``), in an
attribute or in CSS. The bundled styles all pass these rules.
"""

from __future__ import annotations

import re

import lxml.html
from lxml import etree

_TAGS = frozenset({"script", "iframe", "frame", "object", "embed", "link", "base", "form", "portal"})
_URL_ATTRS = ("href", "src", "xlink:href", "srcset", "action", "formaction", "poster")
_DATA_IMAGE = re.compile(r"data:image/(png|jpeg|svg\+xml)[;,]", re.IGNORECASE)
_ESCAPE = re.compile(r"\\(?:([0-9a-fA-F]{1,6})\s?|(.))")
_URL_CALL = re.compile(r"url\(([^)]*)")
_SHOWN = 80


def _url_ok(value: str) -> bool:
    value = value.strip()
    return value.startswith("#") or bool(_DATA_IMAGE.match(value))


def _srcset_urls(value: str) -> list[str]:
    """The URL of each image candidate in a ``srcset`` value, as a browser splits it.

    A candidate's URL runs to the next whitespace, so a ``data:`` URL keeps its commas.
    """
    urls, i, n = [], 0, len(value)
    while i < n:
        while i < n and (value[i].isspace() or value[i] == ","):
            i += 1
        start = i
        while i < n and not value[i].isspace():
            i += 1
        url = value[start:i]
        if url.endswith(","):
            url = url.rstrip(",")
        else:
            depth = 0
            while i < n and (value[i] != "," or depth):
                if value[i] == "(":
                    depth += 1
                elif value[i] == ")" and depth:
                    depth -= 1
                i += 1
        if url:
            urls.append(url)
    return urls


def _strip_comments(css: str) -> str:
    """``css`` without its ``/* … */`` comments; quoted strings are kept as they are."""
    out, i, n = [], 0, len(css)
    while i < n:
        ch = css[i]
        if ch in "\"'":
            end = i + 1
            while end < n and css[end] != ch:
                end += 2 if css[end] == "\\" else 1
            out.append(css[i:end + 1])
            i = end + 1
        elif ch == "\\":
            out.append(css[i:i + 2])
            i += 2
        elif css.startswith("/*", i):
            end = css.find("*/", i + 2)
            i = n if end < 0 else end + 2
        else:
            out.append(ch)
            i += 1
    return "".join(out)


def _unescape(match: re.Match) -> str:
    if match.group(2) is not None:
        return match.group(2)
    code = int(match.group(1), 16)
    return chr(code) if 0 < code <= 0x10FFFF else "\ufffd"


def _css_problems(css: str, where: str) -> list[str]:
    css = _strip_comments(css)
    css = _ESCAPE.sub(_unescape, css).lower()
    problems = []
    if "@import" in css:
        problems.append(f"{where}: @import is not accepted")
    if "expression(" in css:
        problems.append(f"{where}: expression() is not accepted")
    if "javascript:" in css:
        problems.append(f"{where}: javascript: is not accepted")
    for match in _URL_CALL.finditer(css):
        target = match.group(1).strip().strip("\"'").strip()
        if not (target.startswith("#") or target.startswith("data:image/")):
            problems.append(f"{where}: url({target[:_SHOWN]}): only #… and data:image/ URLs are accepted")
    return problems


def style_problems(html: str) -> list[str]:
    """Every reason the style HTML ``html`` is refused; empty when it is accepted."""
    try:
        root = lxml.html.document_fromstring(html)
    except (etree.LxmlError, ValueError) as error:
        return [f"could not be read as HTML: {error}"]
    problems: list[str] = []
    for element in root.iter():
        if not isinstance(element.tag, str):
            continue
        tag = element.tag.lower()
        if tag in _TAGS:
            problems.append(f"<{tag}> is not accepted")
        elif tag == "meta" and "http-equiv" in (name.lower() for name in element.attrib):
            problems.append("<meta http-equiv> is not accepted")
        for name, value in element.attrib.items():
            lowered = name.lower()
            if lowered.startswith("on"):
                problems.append(f"<{tag}> {lowered}: event handler attributes are not accepted")
            elif lowered in _URL_ATTRS:
                urls = _srcset_urls(value) if lowered == "srcset" else [value]
                for url in urls:
                    if not _url_ok(url):
                        shown = url.strip()[:_SHOWN]
                        problems.append(f'<{tag}> {lowered}="{shown}": only #… and data:image/ URLs are accepted')
            elif lowered == "style":
                problems += _css_problems(value, f"<{tag}> style")
        if tag == "style":
            problems += _css_problems(element.text_content(), "<style>")
    return list(dict.fromkeys(problems))
