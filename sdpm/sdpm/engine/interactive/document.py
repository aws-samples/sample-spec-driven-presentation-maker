# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""From a block's source file to the one self-contained document PowerPoint runs.

A source file is one of two things.

- **A complete document** (it starts with ``<!doctype`` or ``<html``): used byte for byte.
  This is what an import writes, so a block made elsewhere comes back out as it went in.
  Nothing is added to it, so it carries no policy of sdpm's. The build says so for a
  document that has no ``Content-Security-Policy`` of its own, unless the file came from
  an import.
- **A fragment**: one root element, the *stage*, with its ``<style>`` and ``<script>``
  inside or beside it. The build wraps it, and the wrapper is where everything PowerPoint's
  web view does differently from a browser tab is dealt with once (measured in PowerPoint
  for the web, 2026-12-10):

  - the view is not the size of the block. PowerPoint was seen laying a full-slide block
    out at 800x450 and scaling it up. The stage keeps its own px size (the element's width
    and height) and is scaled to whatever box it gets; ``block.ratio`` keeps a canvas from
    being drawn smaller than the stage;
  - the view takes no font from a ``data:`` or ``blob:`` URL, so an ``@font-face`` rule
    never loads. Each rule that names a deck file is taken out of the CSS and its font is
    handed to ``FontFace`` as bytes, which does load;
  - nothing reaches the network. Images, stylesheets, scripts and the bundled chart
    libraries are put into the document, and the policy the wrapper gives it (``CSP``)
    allows nothing else. That policy is a check the build makes, not what holds a block
    in PowerPoint: it is in force where the document is loaded as a document, which is
    where the build takes its picture, so a block that reaches for the network is
    reported then. PowerPoint for the web runs a block under a policy of its own and not
    the document's (``eval`` ran in a wrapped block); there a fetch, an image and a
    script from other hosts were refused for a fragment and a complete document alike;
  - a block is built before its slide is on screen and nothing tells it when the slide
    appears. ``block.onShow`` is called at the start and again when the view starts being
    painted after a pause, until somebody has operated the block.

  ``#sdpm-check`` in the address is how the poster is taken (``block.still``): the first
  state, with nothing moving, the same convention the HTML deck check uses.
"""

from __future__ import annotations

import base64
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Mapping

from lxml import etree
from lxml import html as lxml_html

from sdpm.engine.html.assemble import (
    _INLINE_TAG,
    _Resolver,
    _escape_css_text,
    _process_media,
    inline_js,
)
from sdpm.engine.html.check import url_kind
from sdpm.engine.html.slide_js import LIBRARIES, is_slide_script, library_script
from sdpm.engine.html.template import css_string

_FONT_FACE_RE = re.compile(r"@font-face\s*\{(?P<body>[^{}]*)\}", re.IGNORECASE)
_URL_RE = re.compile(r"url\(\s*(?P<q>['\"]?)(?P<url>.*?)(?P=q)\s*\)", re.IGNORECASE | re.DOTALL)
_HEX_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")
# @font-face descriptors FontFace takes, by its own option name.
_FONT_DESCRIPTORS = {"font-weight": "weight", "font-style": "style", "font-stretch": "stretch",
                     "unicode-range": "unicodeRange", "font-feature-settings": "featureSettings",
                     "font-display": "display"}
MAX_FONT_BYTES = 2 * 1024 * 1024

# Nothing from anywhere: the document holds everything it uses. In force where the document
# is loaded as a document (the browser that takes the picture, and any reader that does the
# same); PowerPoint for the web applies its own policy and not this one (module docstring).
CSP = ("default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
       "img-src data: blob:; media-src data: blob:; font-src 'none'")

RUNTIME = r"""(function(){
var W=__W__,H=__H__,FONTS=__FONTS__;
var still=/(^#|&)sdpm-check(&|$)/.test(location.hash);
var stage=null,scripts=[],shows=[],ran=false,touched=false,frames=0,last=0,inView=true,shownAt=0;
function later(e){setTimeout(function(){throw e;});}
function call(fn){try{fn();}catch(e){later(e);}}
var block=window.block={width:W,height:H,still:still,scale:1,ratio:1,
 onShow:function(fn){shows.push(fn);if(ran)call(fn);}};
window.__sdpmBlock=function(fn){scripts.push(fn);};
function fit(){
 var w=window.innerWidth||W,h=window.innerHeight||H,s=Math.min(w/W,h/H)||1;
 block.scale=s;
 block.ratio=Math.max(1,Math.min(2,s*(window.devicePixelRatio||1)));
 stage.style.transform='translate('+(w-W*s)/2+'px,'+(h-H*s)/2+'px) scale('+s+')';
}
function shown(){
 var now=Date.now();
 if(!ran||still||touched||now-shownAt<1000)return;
 shownAt=now;shows.forEach(call);
}
function tick(ms){if(frames++>2&&ms-last>400)shown();last=ms;requestAnimationFrame(tick);}
function fonts(){
 var all=FONTS.map(function(f){
  try{var bin=atob(f[2]),n=bin.length,buf=new Uint8Array(n);
   for(var i=0;i<n;i++)buf[i]=bin.charCodeAt(i);
   var face=new FontFace(f[0],buf.buffer,f[1]);document.fonts.add(face);
   return face.load().catch(function(){});}
  catch(e){return null;}});
 var loaded=Promise.all(all).then(function(){return document.fonts.ready;});
 return Promise.race([loaded,new Promise(function(r){setTimeout(r,3000);})]);
}
function start(){
 stage=document.querySelector('[data-sdpm-stage]');
 fit();window.addEventListener('resize',fit);
 ['pointerdown','keydown','wheel'].forEach(function(k){
  window.addEventListener(k,function(){touched=true;},true);});
 scripts.forEach(function(fn){try{fn(stage,block);}catch(e){later(e);}});
 ran=true;shownAt=Date.now();shows.forEach(call);
 if(still)return;
 requestAnimationFrame(tick);
 try{new IntersectionObserver(function(es){es.forEach(function(e){
  if(e.isIntersecting&&!inView)shown();inView=e.isIntersecting;});}).observe(document.documentElement);}
 catch(e){}
}
window.__sdpmBlockReady=new Promise(function(resolve){
 function go(){fonts().then(function(){start();resolve(1);});}
 if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',go);else go();
});
})();"""


class BlockSourceError(ValueError):
    """The source file cannot be made into a block; the message names the fix."""


@dataclass
class BuiltDocument:
    html: str
    wrapped: bool  # False: a complete document, used as written
    warnings: list[str] = field(default_factory=list)


def is_document(text: str) -> bool:
    """True when *text* is a complete HTML document, not a fragment: after white space and
    comments it starts with ``<!doctype`` or ``<html``.

    Read with an index, not a pattern: the file is whatever an author or an imported deck
    holds, and a pattern over repeated comments backtracks without bound.
    """
    text = text or ""
    at, end = 0, len(text)
    while True:
        while at < end and text[at].isspace():
            at += 1
        if not text.startswith("<!--", at):
            break
        close = text.find("-->", at + 4)
        if close < 0:
            return False
        at = close + 3
    head = text[at:at + 9].lower()
    if head.startswith("<!doctype"):
        return True
    following = text[at + 5:at + 6]
    return head.startswith("<html") and not (following.isalnum() or following in ("-", "_"))


def _stage_and_extras(text: str) -> tuple[etree._Element, list[etree._Element]]:
    """The stage and the top-level ``<style>`` / ``<script>`` beside it, in file order."""
    try:
        fragments = lxml_html.fragments_fromstring(text or "")
    except (etree.ParserError, ValueError) as exc:
        raise BlockSourceError(f"cannot parse the HTML ({exc})") from exc
    roots, extras = [], []
    for frag in fragments:
        if isinstance(frag, str):
            if frag.strip():
                raise BlockSourceError("text outside the root element; move it inside")
            continue
        if not isinstance(frag.tag, str):  # a comment
            continue
        if frag.tail and frag.tail.strip():
            raise BlockSourceError("text outside the root element; move it inside")
        (extras if frag.tag in ("style", "script", "link") else roots).append(frag)
    if len(roots) != 1:
        raise BlockSourceError(f"expected exactly one root element (the stage), found {len(roots)}; "
                               "put everything the block shows inside one <div>")
    return roots[0], extras


def _take_fonts(css: str, resolver: _Resolver, where: str, warn) -> tuple[str, list[list]]:
    """Take every ``@font-face`` rule that names a deck file out of *css*.

    Returns the CSS without them and one ``[family, descriptors, base64]`` row per font.
    """
    rows: list[list] = []

    def repl(m: re.Match) -> str:
        decls = {}
        for decl in m.group("body").split(";"):
            name, sep, value = decl.partition(":")
            if sep:
                decls[name.strip().lower()] = value.strip()
        family = decls.get("font-family", "").strip().strip("'\"")
        urls = [u.group("url") for u in _URL_RE.finditer(decls.get("src", ""))]
        if not family or not urls:
            return m.group(0)
        for url in urls:
            if url_kind(url) != "relative":
                continue
            path = resolver.path(url, where)
            if path is None:
                continue
            data = path.read_bytes()
            if len(data) > MAX_FONT_BYTES:
                warn(f"{where}: font {url} is {len(data) / 1048576:.1f} MB and goes into the block whole; "
                     "cut it down to the characters the block uses")
            descriptors = {option: decls[name] for name, option in _FONT_DESCRIPTORS.items() if name in decls}
            rows.append([family, descriptors, base64.b64encode(data).decode("ascii")])
            return ""
        warn(f"{where}: @font-face {family!r} names no file of the deck, so the font does not load in "
             "PowerPoint; put the font file in the deck and name it in src")
        return ""

    return _FONT_FACE_RE.sub(repl, css), rows


def _root_css(theme: Mapping[str, str], fonts: Mapping[str, str] | None, style_root: str) -> str:
    stack = [css_string(name) for name in dict.fromkeys(
        (fonts or {}).get(key) for key in ("halfwidth", "fullwidth")) if name]
    decls = [f"--sdpm-font:{', '.join([*stack, 'sans-serif'])}"]
    decls += [f"--sdpm-theme-{role}:{color}" for role, color in sorted(theme.items())
              if isinstance(color, str) and _HEX_RE.match(color) and re.fullmatch(r"[A-Za-z0-9]+", role)]
    return f"{style_root}:root{{{';'.join(decls)}}}"


def frame_warning(where: str) -> str:
    """What the build says of a block that holds a frame, in its file or once it has run."""
    return (f"{where}: the block holds a frame (<iframe>); PowerPoint for the web replaced a block that "
            "added one with an error text, so draw the content in the block itself")


def has_policy(text: str) -> bool:
    """True when a complete document carries a ``Content-Security-Policy`` meta of its own.

    Only one in ``<head>`` counts: a browser ignores the policy of a meta anywhere else.
    """
    try:
        root = lxml_html.document_fromstring(text)
    except (etree.ParserError, ValueError):
        return False
    head = root.find("head")
    if head is None:
        return False
    return any((meta.get("http-equiv") or "").strip().lower() == "content-security-policy"
               and (meta.get("content") or "").strip() for meta in head.iter("meta"))


# How the wrapper's runtime opens (``RUNTIME``), with the stage's size as the build wrote it.
_STAGE_SIZE = re.compile(r"var W=(\d+),H=(\d+),FONTS=")


def stage_size(html: str) -> tuple[int, int] | None:
    """The stage's size in px that a document ``build_document`` wrapped carries, else None.

    The size is in the document and not in the file around it, so it is still there after
    PowerPoint has given the block another box: what an import reads back to tell the two
    apart.
    """
    if "data-sdpm-stage" not in html:
        return None
    found = _STAGE_SIZE.search(html)
    return (int(found.group(1)), int(found.group(2))) if found else None


def build_document(text: str, *, deck_dir: Path, where: str, width: int, height: int,
                   theme: Mapping[str, str], fonts: Mapping[str, str] | None = None,
                   style_root: str = "", dark: bool = False, imported: bool = False) -> BuiltDocument:
    """The document a block runs, from the text of its source file.

    Args:
        deck_dir: the deck directory; a path the fragment names is relative to it.
        where: how warnings name the block (``page03(latency) element[2]``).
        width, height: the stage's size in px: what the fragment is laid out at. The view
            PowerPoint gives the block is another size, and the stage is scaled into it.
        theme: the slide's theme colours by role; each becomes ``--sdpm-theme-<role>``.
        fonts: the deck's ``fonts`` (``halfwidth`` / ``fullwidth``), given as ``--sdpm-font``.
        style_root: the style's own ``:root{…}`` block, so its tokens work in the block.
        imported: the file came out of an imported deck. A complete document is then not
            warned about: it was in the deck before sdpm saw it, and it stays as it was.

    Raises:
        BlockSourceError: A fragment that is not one root element.
    """
    if is_document(text):
        warnings = []
        if not imported and not has_policy(text):
            warnings.append(
                f"{where}: a complete document is used as written, with no policy of sdpm's, so what it "
                "may load is left to PowerPoint's web view; write a fragment (one root element), or give "
                "the document a Content-Security-Policy meta of its own")
        return BuiltDocument(text, wrapped=False, warnings=warnings)

    warnings: list[str] = []
    stage, extras = _stage_and_extras(text)
    resolver = _Resolver(Path(deck_dir), "dark" if dark else "light",
                         lambda message: warnings.append(message.replace("output.html", "the block")))
    styles: list[str] = []
    globals_js: list[str] = []
    scripts: list[str] = []

    def text_of(ref: str) -> str | None:
        """The text of a deck file the fragment names, or None (said by the caller)."""
        path = resolver.path(ref, where) if url_kind(ref) == "relative" else None
        if path is None:
            return None
        try:
            return path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            return None

    def take(el) -> None:
        if el.tag == "style":
            styles.append(el.text or "")
        elif el.tag == "link":
            href = el.get("href") or ""
            css = text_of(href) if "stylesheet" in (el.get("rel") or "").lower().split() else None
            if css is not None:
                styles.append(css)
            else:
                warnings.append(f"{where}: <link href={href!r}> is not a stylesheet of the deck and was left "
                                "out; a block runs offline")
        elif el.get("src") is not None:
            src = el.get("src") or ""
            code = text_of(src)
            if code is not None:
                globals_js.append(code)
            else:
                warnings.append(f"{where}: <script src={src!r}> is not a file of the deck and was left out; "
                                "a block runs offline (ECharts, D3 and the world land map come with data-libs)")
        elif is_slide_script(el):
            scripts.append(el.text or "")
        else:
            return  # a data block (type="application/json" …) stays where it is
        if el.getparent() is not None:
            el.drop_tree()

    for el in extras:
        take(el)
    for el in [e for e in stage.iter("style", "script", "link")]:
        take(el)

    libs = [name for name in dict.fromkeys((stage.get("data-libs") or "").lower().split())]
    for name in libs:
        if name not in LIBRARIES:
            warnings.append(f"{where}: data-libs names {name!r}, which is not bundled "
                            f"(bundled: {', '.join(sorted(LIBRARIES))})")
    libs = [name for name in libs if name in LIBRARIES]
    if any(True for _ in stage.iter("iframe", "frame")):
        warnings.append(frame_warning(where))

    inline: dict[str, str] = {}
    _process_media(stage, 0, resolver, where, inline)
    stage.set("data-sdpm-stage", "")
    body = lxml_html.tostring(stage, encoding="unicode", method="html", with_tail=False)
    for key, svg in inline.items():
        body = body.replace(f'<{_INLINE_TAG} data-k="{key}"></{_INLINE_TAG}>', svg, 1)

    font_rows: list[list] = []
    css_parts: list[str] = []
    for css in styles:
        css, rows = _take_fonts(css, resolver, where, warnings.append)
        font_rows += rows
        css_parts.append(resolver.css(css, where))

    base_css = (
        "html,body{margin:0;width:100%;height:100%;overflow:hidden;background:var(--sdpm-theme-background,#fff)}"
        f"[data-sdpm-stage]{{position:absolute!important;left:0!important;top:0!important;"
        f"width:{width}px!important;height:{height}px!important;margin:0!important;"
        "transform-origin:0 0!important;box-sizing:border-box;overflow:hidden;"
        "font-family:var(--sdpm-font);color:var(--sdpm-theme-text,#000)}"
    )
    runtime = (RUNTIME.replace("__W__", str(int(width))).replace("__H__", str(int(height)))
               .replace("__FONTS__", json.dumps(font_rows, ensure_ascii=True)))
    head = [
        '<meta charset="utf-8">',
        f'<meta http-equiv="Content-Security-Policy" content="{CSP}">',
        f"<style>{_escape_css_text(_root_css(theme, fonts, style_root) + base_css)}</style>",
        *(f"<style>{_escape_css_text(css)}</style>" for css in css_parts if css.strip()),
        f"<script>{inline_js(runtime)}</script>",
        *(f"<script>{inline_js(library_script(name))}</script>" for name in libs),
        *(f"<script>{inline_js(code)}</script>" for code in globals_js),
    ]
    tail = [f"<script>{inline_js(f'__sdpmBlock(function(stage,block){{{chr(10)}{code}{chr(10)}}});')}</script>"
            for code in scripts]
    html = ("<!DOCTYPE html>\n<html><head>" + "".join(head) + "</head><body>" + body + "".join(tail)
            + "</body></html>\n")
    return BuiltDocument(html, wrapped=True, warnings=warnings)


__all__ = ["BlockSourceError", "BuiltDocument", "CSP", "build_document", "has_policy", "is_document",
           "stage_size"]
