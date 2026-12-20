# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""What a pack's style HTML may hold.

A style is shown in the Web UI's preview frame. The frame runs no scripts, but the browser
still loads what CSS ``url()``, ``@import``, links and image sources point at, so a style
from outside the organisation could make every viewer's browser contact a third party.
A pack style may therefore hold no element that runs or loads anything (``<script>``,
``<iframe>``, ``<link>``, ``<meta http-equiv>`` and the like), no event-handler attribute,
and no URL other than a fragment (``#…``) or an inline image (``data:image/…``), in an
attribute or in CSS. Beyond ``url()`` and the link and source attributes, that rule also
covers the quoted URLs of CSS ``image-set()`` and ``-webkit-image-set()`` and the legacy
``background`` attribute, which browsers still load.

Two readings of the HTML are checked, and an element either one finds counts. The first
is lxml's tree. The second is a tokenizer pass over every start tag, because lxml's tree can
differ from a browser's: lxml drops what follows ``</html>``, which a browser still shows,
and reads the content of ``<style>``, ``<title>``, ``<textarea>`` and the like as text even
inside ``<svg>`` or ``<math>``, where a browser parses it as markup and decodes its
character references. The second pass therefore scans such text again as markup, and the
CSS of a ``<style>`` is checked both as written and with its character references decoded.
The bundled styles all pass these rules.
"""

from __future__ import annotations

import html as html_text
import re
from html.parser import HTMLParser
from typing import Iterable

import lxml.html
from lxml import etree

_TAGS = frozenset({"script", "iframe", "frame", "object", "embed", "link", "base", "form", "portal"})
_URL_ATTRS = ("href", "src", "xlink:href", "srcset", "action", "formaction", "poster", "background")
_MARKUP = re.compile(r"<[A-Za-z/!?]")
_MAX_DEPTH = 8
_DATA_IMAGE = re.compile(r"data:image/(png|jpeg|svg\+xml)[;,]", re.IGNORECASE)
_ESCAPE = re.compile(r"\\(?:([0-9a-fA-F]{1,6})\s?|(.))")
_URL_CALL = re.compile(r"url\(([^)]*)")
_IMAGE_SET = re.compile(r"image-set\(")
_TYPE_CALL = re.compile(r"type\(\s*(?:\"[^\"]*\"|'[^']*')\s*\)")
_STRING = re.compile(r"\"([^\"]*)\"|'([^']*)'")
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


def _image_set_urls(css: str) -> list[str]:
    """The quoted URLs inside each ``image-set(…)`` of ``css``; ``type("…")`` strings are not URLs."""
    urls = []
    for match in _IMAGE_SET.finditer(css):
        i, depth = match.end(), 1
        while i < len(css) and depth:
            depth += {"(": 1, ")": -1}.get(css[i], 0)
            i += 1
        body = _TYPE_CALL.sub("", css[match.end():i])
        urls += [m.group(1) if m.group(1) is not None else m.group(2) for m in _STRING.finditer(body)]
    return urls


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
    for url in _image_set_urls(css):
        target = url.strip()
        if not (target.startswith("#") or target.startswith("data:image/")):
            problems.append(f'{where}: image-set("{target[:_SHOWN]}"): only #… and data:image/ URLs are accepted')
    return problems


def _element_problems(tag: str, attrs: Iterable[tuple[str, str]]) -> list[str]:
    """Every reason the element ``tag`` with the attributes ``attrs`` is refused."""
    attrs = [(name.lower(), value or "") for name, value in attrs]
    problems = []
    if tag in _TAGS:
        problems.append(f"<{tag}> is not accepted")
    elif tag == "meta" and any(name == "http-equiv" for name, _value in attrs):
        problems.append("<meta http-equiv> is not accepted")
    for name, value in attrs:
        if name.startswith("on"):
            problems.append(f"<{tag}> {name}: event handler attributes are not accepted")
        elif name in _URL_ATTRS:
            for url in _srcset_urls(value) if name == "srcset" else [value]:
                if not _url_ok(url):
                    problems.append(f'<{tag}> {name}="{url.strip()[:_SHOWN]}": only #… and data:image/ URLs are accepted')
        elif name == "style":
            problems += _css_problems(value, f"<{tag}> style")
    return problems


def _style_text_problems(css: str) -> list[str]:
    """Every reason the CSS of a ``<style>`` is refused, as written and with references decoded."""
    problems = _css_problems(css, "<style>")
    decoded = html_text.unescape(css)
    if decoded != css:
        problems += _css_problems(decoded, "<style>")
    return problems


class _TagScan(HTMLParser):
    """Every start tag of a document as a tokenizer reads it, wherever a tree would put it.

    Text that holds markup (the content of ``<style>``, or of ``<title>`` and the like where
    the tokenizer reads it as text) is scanned again as markup, up to ``_MAX_DEPTH`` deep.
    """

    def __init__(self, depth: int):
        super().__init__(convert_charrefs=False)
        self.depth = depth
        self.problems: list[str] = []

    def handle_starttag(self, tag, attrs):
        self.problems += _element_problems(tag, attrs)

    handle_startendtag = handle_starttag

    def handle_data(self, data):
        if getattr(self, "cdata_elem", None) == "style":
            self.problems += _style_text_problems(data)
        if _MARKUP.search(data):
            if self.depth >= _MAX_DEPTH:
                self.problems.append(f"markup nested more than {_MAX_DEPTH} deep in element text is not accepted")
            else:
                self.problems += _scan(data, self.depth + 1)


def _scan(html: str, depth: int = 0) -> list[str]:
    scan = _TagScan(depth)
    scan.feed(html)
    scan.close()
    return scan.problems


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
        problems += _element_problems(tag, element.attrib.items())
        if tag == "style":
            problems += _style_text_problems(element.text_content())
    problems += _scan(html)
    return list(dict.fromkeys(problems))
