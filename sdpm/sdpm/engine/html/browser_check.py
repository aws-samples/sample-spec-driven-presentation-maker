# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Browser check for HTML decks: load, render, measure, JS errors, PNG (design §9).

``check_deck`` opens the built ``output.html`` in a browser from
``sdpm.engine.html.browser.resolve_browser`` (local headless Chrome / Edge, or the source
an adapter registered) over the DevTools protocol (``sdpm.engine.html.cdp``):

1. attach to the page; enable Page / Runtime / Log; fail every http(s) / ws(s) request
   through the Fetch domain, navigations included (if the browser rejects that, the check
   fails before the deck loads); auto-attach targets the page opens paused, close the
   pages and block the frames / workers the same way; install the egress guard
   (``EGRESS_GUARD``, on every new document of the page and its frames) that removes
   WebRTC and ``WebTransport`` and makes ``window.open`` return null;
   set the viewport to the deck size;
2. load the deck: up to ``DIRECT_LIMIT`` UTF-8 bytes with ``Page.setDocumentContent`` on
   ``about:blank#sdpm-check``, larger in chunks into a ``blob:`` URL (CDP drops messages
   around 10–12 MB); wait for ``Reveal.isReady()``; turn margins, controls, transitions
   and the URL hash off; prove the guard (``EGRESS_PROBE``: the top window, a fresh
   iframe, a srcdoc iframe, ``window.open``) — a reachable WebRTC constructor fails the
   check before any slide runs. ``network_blocked`` then means requests fail through Fetch
   and WebRTC is removed (probed); DNS hints (``dns-prefetch``, ``preconnect``) are not covered;
3. per requested slug, in deck order: ``Reveal.slide(i, 0, 999)`` (every fragment
   shown), settle (1 frame → ``finish()`` every running animation, repeated while that
   starts new ones (``FINISH``) → 2 frames; the slide
   helper makes ``Reveal.isPrintView()`` true while slide code runs under
   ``#sdpm-check``), measure the placeholders, regions and blocks
   (``layout_judge.judge_slide``), and capture a PNG 1280 px on the long edge;
4. collect JS errors (``errors_from_events``): uncaught exceptions of the page, the slide
   helper's ``sdpm slide <slug>: …`` console errors, CSP violations.

A slide that navigates the page away stops the check (``navigated``); the whole check has
a deadline (``min(30 + 3 × slides, 110)`` s, below AgentCore Browser's 120 s session) that
includes starting the browser.
``check_deck`` never raises; every status but ``ok`` / ``issues`` carries a ``note``.
"""

from __future__ import annotations

import base64
import json
import logging
import re
import time
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

from sdpm.engine.html.browser import resolve_browser
from sdpm.engine.html.cdp import CdpConnection, CdpError, CdpTimeout
from sdpm.engine.html.layout_judge import judge_slide

logger = logging.getLogger(__name__)

DIRECT_LIMIT = 10_000_000  # UTF-8 bytes loaded with Page.setDocumentContent
CHUNK = 2_000_000  # characters per blob chunk
READY_TIMEOUT = 30.0
PNG_LONG_EDGE = 1280
NAVIGATED_MARK = "sdpm-check:navigated"
# After a failed page command, how long to read events for a navigation that explains it.
SETTLE_S = 0.5
_MAX_MESSAGE = 400
# URL patterns the check BLOCKS (Fetch.requestPaused → failRequest); nothing connects to them.
_BLOCKED = ["http://*", "https://*", "ws://*", "wss://*"]  # nosemgrep: javascript.lang.security.detect-insecure-websocket.detect-insecure-websocket
FETCH_BLOCK = {"patterns": [{"urlPattern": p} for p in _BLOCKED]}
_HELPER_SLUG_RE = re.compile(r"sdpm slide (\S+?): ")
_HASHES_RE = re.compile(r"script-src(?: 'sha256-[^']+')+")
_CSP_HINTS = ("Content Security Policy", "Refused to")
# Appended to a CSP violation: what the slide should do instead.
CSP_FIX = ("; the deck runs offline with inline code only: put data in the slide script and "
           "embed images (deck files, assets:)")

RAF1 = "new Promise(function(r){requestAnimationFrame(function(){r(1);});})"
RAF2 = "new Promise(function(r){requestAnimationFrame(function(){requestAnimationFrame(function(){r(1);});});})"
# Finishes every running animation, again and again while finishing starts new ones: a
# transition that ends can change a value another transition follows (a registered custom
# property inside a transform), and getAnimations() flushes styles, so the next one is there
# to finish. Infinite animations refuse finish() and do not count. Bounded by FINISH_ROUNDS.
FINISH_ROUNDS = 10
FINISH = ("(function(){var n=0;for(var i=0;i<%d;i++){var k=0;"
          "document.getAnimations().forEach(function(a){if(a.playState==='finished')return;"
          "try{a.finish();k++;}catch(e){}});n+=k;if(!k)break;}return n;})()" % FINISH_ROUNDS)
CONFIGURE = "Reveal.configure({margin:0,controls:false,progress:false,transition:'none',hash:false})"
SLUGS = "Array.prototype.map.call(Reveal.getSlides(),function(s){return s.getAttribute('data-slug');})"

# Egress the Fetch block does not see: WebRTC (ICE / STUN / TURN over UDP and TCP) and
# WebTransport. The guard runs before any script of every new document of the page and its
# frames: it removes these constructors from the window, seals every same-origin child
# window reached through contentWindow / contentDocument before it is returned, and makes
# window.open return null. EGRESS_PROBE proves it after the deck loaded.
_EGRESS_NAMES = ("RTCPeerConnection", "webkitRTCPeerConnection", "RTCDataChannel", "RTCIceTransport",
                 "RTCSctpTransport", "RTCDtlsTransport", "RTCRtpSender", "RTCRtpReceiver",
                 "RTCRtpTransceiver", "RTCIceCandidate", "RTCSessionDescription", "WebTransport")
EGRESS_GUARD = r"""(function(){
var N=%s;
function no(){return null;}
function lock(w,n,v){try{Object.defineProperty(w,n,{value:v,writable:false,configurable:false});}catch(e){}}
function seal(w){
 if(!w)return w;
 try{if(w.__sdpmSealed)return w;}catch(e){return w;}
 N.forEach(function(n){lock(w,n,undefined);});
 lock(w,'open',no);
 lock(w,'__sdpmSealed',true);
 return w;}
seal(window);
[window.HTMLIFrameElement,window.HTMLFrameElement,window.HTMLObjectElement].forEach(function(C){
 if(!C)return;var p=C.prototype;
 var cw=Object.getOwnPropertyDescriptor(p,'contentWindow');
 if(cw&&cw.get)Object.defineProperty(p,'contentWindow',{configurable:false,enumerable:cw.enumerable,
  get:function(){return seal(cw.get.call(this));}});
 var cd=Object.getOwnPropertyDescriptor(p,'contentDocument');
 if(cd&&cd.get)Object.defineProperty(p,'contentDocument',{configurable:false,enumerable:cd.enumerable,
  get:function(){var d=cd.get.call(this);if(d)seal(d.defaultView);return d;}});
});
})();""" % json.dumps(list(_EGRESS_NAMES))
# Resolves to the reachable "<where>.<name>" list (empty: the guard holds). window[n] of a
# fresh iframe is read before its contentWindow (whose getter seals it).
EGRESS_PROBE = r"""(function(){
var N=%s,out=[];
function check(w,where){if(!w)return;
 try{N.forEach(function(n){if(typeof w[n]!=='undefined')out.push(where+'.'+n);});}
 catch(e){out.push(where+' (unreadable)');}}
function frame(){var f=document.createElement('iframe');f.style.display='none';
 document.body.appendChild(f);return f;}
check(window,'top');
var f=frame();
check(window[window.length-1],'frame');
check(f.contentWindow,'iframe');
f.remove();
var p=null;
try{p=window.open('about:blank');}catch(e){}
check(p,'open');
try{if(p)p.close();}catch(e){}
return new Promise(function(resolve){
 var s=frame(),done=false;
 function fin(loaded){if(done)return;done=true;
  if(loaded){check(window[window.length-1],'srcdoc frame');check(s.contentWindow,'srcdoc');}
  else out.push('srcdoc (did not load)');
  s.remove();resolve(out);}
 s.onload=function(){fin(true);};
 setTimeout(function(){fin(false);},3000);
 s.srcdoc='<p>probe</p>';
});
})()""" % json.dumps(list(_EGRESS_NAMES))
_GUARD_PARAMS = {"source": EGRESS_GUARD, "runImmediately": True}

MEASURE = r"""(function(){
var s=Reveal.getCurrentSlide();if(!s)return null;
var r0=s.getBoundingClientRect();var f=r0.width?s.offsetWidth/r0.width:1;
var out=[],idx=new Map();
function skip(el){return el.matches('aside.notes,script,style,[data-sdpm-chrome]')||!!el.closest('[data-sdpm-chrome]');}
function text(el){var t=(el.textContent||'').replace(/\s+/g,' ').trim();return t.length>24?t.slice(0,24)+'…':t;}
function label(el,kind){
 if(kind==='ph')return 'data-ph="'+el.getAttribute('data-ph')+'"';
 if(kind==='region')return 'data-region="'+el.getAttribute('data-region')+'"';
 var tag='<'+el.tagName.toLowerCase()+'>',t=text(el);
 if(t)return tag+' "'+t+'"';
 var c=(el.getAttribute('class')||'').trim().split(/\s+/)[0];
 return c?'<'+el.tagName.toLowerCase()+' class="'+c+'">':tag;}
function regionOf(el){var p=el.parentElement&&el.parentElement.closest('[data-region]');
 return p&&s.contains(p)&&idx.has(p)?idx.get(p):undefined;}
function add(el,kind,region){
 if(idx.has(el)||skip(el))return;
 if(getComputedStyle(el).display==='none')return;
 var r=el.getBoundingClientRect();if(!r.width||!r.height)return;
 var e={kind:kind,label:label(el,kind),box:[(r.left-r0.left)*f,(r.top-r0.top)*f,r.width*f,r.height*f],
  scroll:[el.scrollWidth,el.scrollHeight,el.clientWidth,el.clientHeight]};
 if(region!==undefined)e.region=region;
 idx.set(el,out.length);out.push(e);}
s.querySelectorAll('[data-region]').forEach(function(el){add(el,'region',regionOf(el));});
s.querySelectorAll('[data-ph]').forEach(function(el){add(el,'ph',regionOf(el));});
s.querySelectorAll('[data-region]').forEach(function(reg){if(!idx.has(reg))return;
 Array.prototype.forEach.call(reg.children,function(el){add(el,'child',idx.get(reg));});});
Array.prototype.forEach.call(s.children,function(el){add(el,'free');});
return {width:s.offsetWidth,height:s.offsetHeight,elements:out};
})()"""

_NOISE = (
    re.compile(r"replaceState.*SecurityError|SecurityError.*replaceState", re.DOTALL),
    re.compile(r"Extension context invalidated\."),
)


def deadline_for(slide_count: int) -> float:
    """The whole check's time budget in seconds."""
    return float(min(30 + 3 * slide_count, 110))


# ── JS errors (pure) ──────────────────────────────────────────────────────

def _slug_for_line(line: int | None, line_map) -> str | None:
    if line is None:
        return None
    for first, last, slug in line_map:
        if first <= line <= last:
            return slug
    return None


def _is_noise(message: str) -> bool:
    return any(p.search(message) for p in _NOISE)


def errors_from_events(events: Iterable[dict], line_map, main_contexts: set[int] | None,
                       current_slug: str | None, *, slugs: Iterable[str] | None = None) -> list[dict]:
    """JS errors of CDP events as diagnostics ``{slug, rule: "js-error", message, line?}``.

    Sources: main-world ``Runtime.exceptionThrown`` and helper console errors
    (``sdpm slide <slug>: …``) — ``main_contexts`` (None: any context) — and CSP violations
    from ``Log.entryAdded``. A slug comes from the helper prefix, else the line
    (``lineNumber + 1``) in ``line_map``, else ``current_slug``. With ``slugs``, errors of
    other slugs are dropped; unattributed ones are kept with slug None.
    """
    known = {slug for _, _, slug in line_map}
    wanted = set(slugs) if slugs is not None else None
    out: list[dict] = []

    def add(message: str, line: int | None, fix: str = "") -> None:
        message = message.strip()
        if not message or _is_noise(message):
            return
        m = _HELPER_SLUG_RE.match(message)
        slug = m.group(1) if m and (m.group(1) in known or not known) else None
        slug = slug or _slug_for_line(line, line_map) or current_slug
        if wanted is not None and slug is not None and slug not in wanted:
            return
        diag: dict[str, Any] = {"slug": slug, "rule": "js-error",
                                "message": f"JS error: {_HASHES_RE.sub('script-src …', message)[:_MAX_MESSAGE]}{fix}"}
        if line is not None:
            diag["line"] = line
        if not any(d["slug"] == diag["slug"] and d["message"] == diag["message"] for d in out):
            out.append(diag)

    def in_main(context_id) -> bool:
        return main_contexts is None or context_id is None or context_id in main_contexts

    for event in events:
        method, params = event.get("method"), event.get("params") or {}
        if method == "Runtime.exceptionThrown":
            details = params.get("exceptionDetails") or {}
            if not in_main(details.get("executionContextId")):
                continue
            text = (details.get("exception") or {}).get("description") or details.get("text") or ""
            line = details.get("lineNumber")
            add(text, line + 1 if isinstance(line, int) else None)
        elif method == "Runtime.consoleAPICalled":
            if params.get("type") != "error" or not in_main(params.get("executionContextId")):
                continue
            args = params.get("args") or []
            text = str((args[0] if args else {}).get("value", ""))
            if not text.startswith("sdpm slide "):
                continue
            frames = (params.get("stackTrace") or {}).get("callFrames") or []
            line = frames[0].get("lineNumber") if frames else None
            add(text, line + 1 if isinstance(line, int) else None)
        elif method == "Log.entryAdded":
            entry = params.get("entry") or {}
            text = entry.get("text") or ""
            if entry.get("level") != "error" or not any(h in text for h in _CSP_HINTS):
                continue
            line = entry.get("lineNumber")
            add(text, line + 1 if isinstance(line, int) else None, CSP_FIX)
    return out


# ── the check ─────────────────────────────────────────────────────────────

class _Navigated(Exception):
    pass


class _Deadline(Exception):
    pass


class _Run:
    """State of one check: the connection, events, timings and results."""

    def __init__(self, slugs: Sequence[str], line_map, limit: float) -> None:
        self.slugs = list(slugs)
        self.line_map = line_map
        self.started = time.monotonic()
        self.limit = limit
        self.end = self.started + limit
        self.cdp: CdpConnection | None = None
        self.session: str | None = None
        self.target_id: str | None = None
        self.frame_id: str | None = None
        self.loaded = False
        self.current: str | None = None
        self.main_contexts: set[int] = set()
        self.errors: list[dict] = []
        self.checked: list[str] = []
        self.findings: dict[str, list[dict]] = {}
        self.pngs: dict[str, str] = {}
        self.timings: dict[str, float] = {}
        self.navigated_at: str | None = None
        self.network_blocked: bool | None = None
        self.blocked_requests = 0
        # shoot_document only: answer alert / confirm / prompt as they open, and say which.
        # An unanswered dialog stops the page until the deadline.
        self.dismiss_dialogs = False
        self.dialogs: list[str] = []

    # time
    def left(self) -> float:
        return self.end - time.monotonic()

    def budget(self, timeout: float) -> float:
        left = self.left()
        if left <= 0:
            raise _Deadline()
        return max(min(timeout, left), 0.1)

    # CDP with the deadline and event pumping
    def send(self, method: str, params: dict | None = None, *, page: bool = True, timeout: float = 15.0) -> dict:
        assert self.cdp is not None
        try:
            return self.cdp.send(method, params, session=self.session if page else None,
                                 timeout=self.budget(timeout))
        except CdpError as exc:
            self.settle_after(exc)
            raise
        finally:
            self.pump()

    def js(self, expr: str, *, await_promise: bool = False, timeout: float = 15.0) -> Any:
        assert self.cdp is not None
        try:
            return self.cdp.evaluate(self.session, expr, await_promise=await_promise,
                                     timeout=self.budget(timeout))
        except CdpError as exc:
            self.settle_after(exc)
            raise
        finally:
            self.pump()

    def settle_after(self, exc: CdpError) -> None:
        """A page command failed: read events for up to SETTLE_S before the error stands.

        When a slide navigates, the browser can answer the pending command with an error
        ("context destroyed") before it sends the navigation events; ``watch`` / ``pump``
        then raise ``_Navigated`` here. A timeout or a lost connection is not waited on.
        """
        if (self.cdp is None or self.navigated_at is not None or isinstance(exc, CdpTimeout)
                or "connection closed" in str(exc) or "not connected" in str(exc)):
            return
        end = min(time.monotonic() + SETTLE_S, self.end)
        while time.monotonic() < end:
            try:
                self.cdp.send("Target.getTargets", timeout=max(end - time.monotonic(), 0.05))
            except CdpError:
                return
            self.pump()
            time.sleep(0.05)

    def is_navigation(self, event: dict) -> bool:
        """True for an event that says the deck page navigated away."""
        method, params = event.get("method"), event.get("params") or {}
        if event.get("sessionId") not in (None, self.session):
            return False
        if method == "Page.frameNavigated":
            frame = params.get("frame") or {}
            if frame.get("parentId") is None and (self.frame_id is None or frame.get("id") == self.frame_id):
                url = frame.get("url") or ""
                return self.loaded or not (url.startswith("blob:") or url.startswith("about:blank"))
        elif method == "Runtime.executionContextsCleared":
            return self.loaded
        elif method == "Runtime.consoleAPICalled":
            args = params.get("args") or []
            return bool(args) and args[0].get("value") == NAVIGATED_MARK
        return False

    def intercept(self, event: dict) -> None:
        """Answer request and target events as they arrive (also while a reply is awaited,
        so a paused navigation never stalls the check): fail every paused http(s) / ws(s)
        request (any session: the page, a frame, a worker); close a page the deck opens and
        give a frame or worker the same block before it runs. Both arrive paused."""
        method, params = event.get("method"), event.get("params") or {}
        if method == "Fetch.requestPaused":
            self.blocked_requests += 1
            self.cdp.post("Fetch.failRequest", {"requestId": params.get("requestId"),
                                                "errorReason": "BlockedByClient"}, session=event.get("sessionId"))
        elif method == "Page.javascriptDialogOpening" and self.dismiss_dialogs:
            self.dialogs.append(str(params.get("type") or "alert"))
            self.cdp.post("Page.handleJavaScriptDialog", {"accept": False}, session=event.get("sessionId"))
        elif method == "Target.attachedToTarget" and self.session and event.get("sessionId") == self.session:
            # Our own attachToTarget arrives without a sessionId and is not handled here.
            info = params.get("targetInfo") or {}
            if info.get("targetId") == self.target_id:
                return
            if info.get("type") == "page":
                self.cdp.post("Target.closeTarget", {"targetId": info.get("targetId")})
            else:
                self.cdp.post("Fetch.enable", FETCH_BLOCK, session=params.get("sessionId"))
                if info.get("type") == "iframe":
                    self.cdp.post("Page.addScriptToEvaluateOnNewDocument", _GUARD_PARAMS,
                                  session=params.get("sessionId"))
                self.cdp.post("Runtime.runIfWaitingForDebugger", session=params.get("sessionId"))

    def watch(self, event: dict) -> None:
        """``CdpConnection.on_event``: answer requests and targets, stop at once when the
        page navigates away."""
        self.intercept(event)
        if self.navigated_at is None and self.is_navigation(event):
            self.navigated_at = self.current or ""
            raise _Navigated()

    def pump(self) -> None:
        """Process events read so far: contexts, navigation, JS errors."""
        if self.cdp is None:
            return
        events = self.cdp.take_events()
        if not events:
            return
        navigated = False
        for event in events:
            method, params = event.get("method"), event.get("params") or {}
            if event.get("sessionId") not in (None, self.session):
                continue
            navigated = navigated or self.is_navigation(event)
            if method == "Runtime.executionContextCreated":
                ctx = params.get("context") or {}
                aux = ctx.get("auxData") or {}
                if aux.get("isDefault") and (self.frame_id is None or aux.get("frameId") == self.frame_id):
                    self.main_contexts.add(ctx.get("id"))
        self.errors.extend(e for e in errors_from_events(events, self.line_map, self.main_contexts or None,
                                                         self.current, slugs=self.slugs)
                           if not any(e["slug"] == d["slug"] and e["message"] == d["message"]
                                      for d in self.errors))
        if navigated and self.navigated_at is None:
            self.navigated_at = self.current or ""
            raise _Navigated()


def _page_setup(run: _Run, width: int, height: int) -> None:
    targets = run.send("Target.getTargets", page=False)["targetInfos"]
    page = next(t for t in targets if t.get("type") == "page")
    run.target_id = page["targetId"]
    run.session = run.send("Target.attachToTarget", {"targetId": page["targetId"], "flatten": True},
                           page=False)["sessionId"]
    for domain in ("Page.enable", "Runtime.enable", "Log.enable"):
        run.send(domain)
    run.frame_id = run.send("Page.getFrameTree")["frameTree"]["frame"]["id"]
    # Requests: the Fetch domain pauses every http(s) / ws(s) request of the page (top-level
    # navigations included — Network.setBlockedURLs lets those through in AgentCore Browser)
    # and pump() fails it. No Network.enable: its events carry whole data: URLs, and an
    # event over ~10 MB makes AgentCore Browser drop the automation stream.
    # Targets the page opens are auto-attached paused (popups closed, frames blocked too).
    try:
        run.send("Fetch.enable", FETCH_BLOCK)
        run.send("Target.setAutoAttach", {"autoAttach": True, "waitForDebuggerOnStart": True, "flatten": True})
    except CdpError as exc:
        # Fail closed: slide code never runs in a browser that may reach the network
        # (AgentCore Browser has internet access); the check fails with a note.
        run.network_blocked = False
        logger.warning("browser check: could not block network requests: %s", exc)
        raise RuntimeError(f"could not block network requests, so no slide was run ({exc})") from exc
    # WebRTC and WebTransport bypass Fetch: the guard removes them before deck code runs;
    # check_deck probes it after the load and only then sets network_blocked.
    try:
        run.send("Page.addScriptToEvaluateOnNewDocument", _GUARD_PARAMS)
    except CdpError as exc:
        run.network_blocked = False
        logger.warning("browser check: could not disable WebRTC: %s", exc)
        raise RuntimeError(f"could not disable WebRTC, so no slide was run ({exc})") from exc
    run.send("Emulation.setDeviceMetricsOverride",
             {"width": width, "height": height, "deviceScaleFactor": 1, "mobile": False})


def _set_document(run: _Run, html: str) -> None:
    """Put ``html`` in the page under ``#sdpm-check``: directly up to ``DIRECT_LIMIT``,
    larger in chunks into a ``blob:`` URL."""
    if len(html.encode("utf-8")) <= DIRECT_LIMIT:
        run.send("Page.navigate", {"url": "about:blank#sdpm-check"})
        time.sleep(0.1)
        run.send("Page.setDocumentContent", {"frameId": run.frame_id, "html": html}, timeout=60)
    else:
        run.send("Page.navigate", {"url": "about:blank"})
        time.sleep(0.1)
        run.js("window.__sdpmChunks=[];0")
        for i in range(0, len(html), CHUNK):
            run.js(f"window.__sdpmChunks.push({json.dumps(html[i:i + CHUNK], ensure_ascii=False)});0", timeout=60)
        run.js("location.href=URL.createObjectURL(new Blob(window.__sdpmChunks,"
               "{type:'text/html;charset=utf-8'}))+'#sdpm-check';0")


def _load(run: _Run, html: str) -> None:
    _set_document(run, html)
    ready_by = time.monotonic() + READY_TIMEOUT
    while True:
        try:
            if run.js("!!(window.Reveal&&Reveal.isReady&&Reveal.isReady())", timeout=5):
                break
        except CdpError:
            pass  # the document is being replaced
        if time.monotonic() > ready_by:
            raise CdpError(f"the deck did not become ready within {READY_TIMEOUT:g} s")
        time.sleep(0.05)
    run.loaded = True
    run.js(CONFIGURE + ";0")


def _slide(run: _Run, slug: str, index: int, *, width: int, height: int, decorations: list[dict],
           png_dir: Path | None) -> None:
    run.current = slug
    # __sdpmCheckRun: the slide shown first gets no ready / slidechanged event here.
    run.js(f"Reveal.slide({index},0,999);window.__sdpmCheckRun&&window.__sdpmCheckRun();0")
    run.js(RAF1, await_promise=True, timeout=10)
    run.js(FINISH)
    run.js(RAF2, await_promise=True, timeout=10)
    measured = run.js(MEASURE)
    findings = judge_slide(slug, measured or {}, decorations)
    if png_dir is not None:
        clip = {"x": 0, "y": 0, "width": width, "height": height, "scale": PNG_LONG_EDGE / max(width, height)}
        data = run.send("Page.captureScreenshot", {"format": "png", "clip": clip}, timeout=30)["data"]
        png_dir.mkdir(parents=True, exist_ok=True)
        path = png_dir / f"{slug}.png"
        path.write_bytes(base64.b64decode(data))
        run.pngs[slug] = str(path)
    run.checked.append(slug)
    if findings:
        run.findings[slug] = findings


def _rest_note(run: _Run) -> str:
    return (f"{len(run.checked)} of {len(run.slugs)} slide(s) checked; layout, JS errors and PNG "
            "previews of the rest are unknown")


def _timeout_cause(run: _Run) -> str:
    started_in = run.timings.get("acquire", 0.0)
    if started_in >= run.limit / 3:
        return f"The browser took {started_in:.1f} s of it to start."
    return "A slide script that never returns can cause this."


def check_deck(
    output_html: str | Path,
    slugs: Sequence[str],
    *,
    slide_size: tuple[int, int],
    line_map,
    layouts: Mapping[str, str],
    decorations: Mapping[str, list[dict]],
    png_dir: str | Path | None = None,
    deadline: float | None = None,
) -> dict[str, Any]:
    """Check ``slugs`` of a built deck in a browser. Never raises.

    Args:
        slide_size: canvas ``(width, height)`` in px (template.json ``slideSize``).
        line_map: the assembler's ``(first, last, slug)`` line ranges.
        layouts: slug → its ``data-layout``; decorations: layout → template decorations.
        png_dir: where ``<slug>.png`` goes (None: skip the PNG).
        deadline: the time budget in seconds (default ``deadline_for(len(slugs))``).

    Returns:
        ``{status, browser?, seconds?, slides, checked, findings: {slug: [diag]},
        errors: [diag], pngs: {slug: path}, timings?, network_blocked?, blocked_requests?, note?}``; status ``ok`` / ``issues``
        / ``skipped`` / ``navigated`` / ``timeout`` / ``failed``. ``network_blocked`` is True
        when http(s) / ws(s) requests failed through Fetch and WebRTC was removed (probed
        before the first slide ran); DNS hints are not covered.
    """
    slugs = list(dict.fromkeys(slugs))
    base: dict[str, Any] = {"slides": 0, "checked": [], "findings": {}, "errors": [], "pngs": {}}
    source, skip_note = resolve_browser()
    if source is None:
        return {"status": "skipped", **base, "note": skip_note}
    width, height = int(slide_size[0]), int(slide_size[1])
    limit = float(deadline) if deadline is not None else deadline_for(len(slugs))
    run = _Run(slugs, line_map, limit)
    name = getattr(source, "browser_name", "browser")
    status, note = "ok", None
    png_path = Path(png_dir) if png_dir is not None else None
    released = None
    try:
        html = Path(output_html).read_text(encoding="utf-8")
        t0 = time.monotonic()
        # the start shares the budget: a first start on a fresh machine can take tens of seconds
        with source(width, height, start_timeout=max(run.left(), 0.1)) as endpoint:
            name = endpoint.name
            run.timings["acquire"] = round(time.monotonic() - t0, 3)
            try:
                t1 = time.monotonic()
                with CdpConnection(endpoint.url, endpoint.headers) as cdp:
                    run.cdp = cdp
                    cdp.on_event = run.watch
                    _page_setup(run, width, height)
                    run.timings["connect"] = round(time.monotonic() - t1, 3)
                    t2 = time.monotonic()
                    _load(run, html)
                    run.timings["load"] = round(time.monotonic() - t2, 3)
                    reachable = run.js(EGRESS_PROBE, await_promise=True)
                    if reachable:
                        run.network_blocked = False
                        raise RuntimeError(f"could not disable WebRTC ({', '.join(map(str, reachable))}), "
                                           "so no slide was run")
                    run.network_blocked = True
                    order = run.js(SLUGS) or []
                    index = {}
                    for i, slug in enumerate(order):
                        index.setdefault(slug, i)
                    t3 = time.monotonic()
                    for slug in sorted((s for s in slugs if s in index), key=index.get):
                        _slide(run, slug, index[slug], width=width, height=height,
                               decorations=decorations.get(layouts.get(slug, ""), []), png_dir=png_path)
                    run.current = None
                    time.sleep(0.1)
                    run.send("Runtime.evaluate", {"expression": "0"})  # read the last events
                    run.timings["slides"] = round(time.monotonic() - t3, 3)
            except _Navigated:
                status = "navigated"
                where = f" while {run.navigated_at} was shown" if run.navigated_at else ""
                note = (f"Browser check stopped: a slide script navigated the page away{where} (location, "
                        f"reload, form submit…; the check blocks network requests, so it reached no "
                        f"site); {_rest_note(run)}. Remove the navigation (see the script-external warning).")
            except (_Deadline, CdpTimeout):
                status = "timeout"
                note = (f"Browser check did not finish within {limit:g} s; {_rest_note(run)}. "
                        f"{_timeout_cause(run)}")
            finally:
                run.cdp = None
                released = time.monotonic()
        run.timings["release"] = round(time.monotonic() - released, 3)
    except Exception as exc:  # acquisition / connection / CDP failure: reported, never raised
        status = "failed"
        note = (f"Browser check could not run ({name}): {type(exc).__name__}: {str(exc)[:300]}; "
                f"{_rest_note(run)}.")
        if released is not None:
            run.timings.setdefault("release", round(time.monotonic() - released, 3))
    if status == "ok" and (run.findings or run.errors):
        status = "issues"
    result: dict[str, Any] = {
        "status": status, "browser": name, "seconds": round(time.monotonic() - run.started, 1),
        "slides": len(run.checked), "checked": run.checked, "findings": run.findings,
        "errors": run.errors, "pngs": run.pngs, "timings": run.timings,
    }
    if run.network_blocked is not None:
        result["network_blocked"] = run.network_blocked
        result["blocked_requests"] = run.blocked_requests
    if note:
        result["note"] = note
    return result


# What a document's first state waits for: its own ready promise when it has one (an
# HTML block's wrapper sets it once fonts are in and its scripts have run), else the
# page's fonts. Resolves to "loading" while the document is still being replaced.
_FIRST_STATE = ("(function(){if(document.readyState==='loading')return 'loading';"
                "var p=window.__sdpmBlockReady||(document.fonts&&document.fonts.ready);"
                "return Promise.resolve(p).then(function(){return 'ready';});})()")
# Whether anything is there to draw (a document that reloaded itself here is an empty page),
# and how many frames it holds.
_HOLDS = ("(function(){var b=document.body;"
          "return {drawn:!!(b&&(b.childElementCount||b.textContent.trim())),"
          "frames:document.querySelectorAll('iframe,frame').length};})()")
SHOOT_DEADLINE = 40.0  # the whole call, the browser's start included
FIRST_STATE_TIMEOUT = 15.0  # of that, what a loaded document may take to reach its first state


def shoot_document(html: str, *, size: tuple[int, int], long_edge: int | None = None,
                   deadline: float = SHOOT_DEADLINE) -> dict[str, Any]:
    """Load one self-contained HTML document and take a PNG of its first state. Never raises.

    The same browser, the same network block and the same egress guard as ``check_deck``:
    the document's code runs with nothing reachable. It is loaded under ``#sdpm-check``,
    which is how a document knows to draw its first state without motion; running CSS
    animations are finished before the picture is taken, and so are the ones finishing them
    starts (``FINISH``).

    Args:
        size: the viewport ``(width, height)`` in px.
        long_edge: the PNG's long edge in px (default: the viewport's).
        deadline: the time budget in seconds, the browser start included.

    Returns:
        ``{status, png: bytes | None, errors: [diag], blocked_requests?, dialogs?, frames?,
        stuck?, browser?, seconds?, note?}``; status ``ok`` / ``issues`` (JS errors, the PNG
        is still there) / ``skipped`` / ``navigated`` / ``timeout`` / ``failed``. Every
        status but ``ok`` / ``issues`` carries a ``note``. ``blocked_requests`` counts the
        http(s) / ws(s) requests the document made while it was open; none of them left the
        machine. ``dialogs`` lists the alert / confirm / prompt dialogs it opened (each was
        dismissed), ``frames`` counts the frames it holds in its first state, and ``stuck``
        is True when the document itself is why there is no picture: it never reached a
        first state within ``FIRST_STATE_TIMEOUT``, or it left its own page.
    """
    source, skip_note = resolve_browser()
    if source is None:
        return {"status": "skipped", "png": None, "errors": [], "note": skip_note}
    width, height = int(size[0]), int(size[1])
    run = _Run([], [], float(deadline))
    run.dismiss_dialogs = True
    name = getattr(source, "browser_name", "browser")
    status, note, png = "ok", None, None
    stuck, frames = False, 0
    try:
        with source(width, height, start_timeout=max(run.left(), 0.1)) as endpoint:
            name = endpoint.name
            try:
                with CdpConnection(endpoint.url, endpoint.headers) as cdp:
                    run.cdp = cdp
                    cdp.on_event = run.watch
                    _page_setup(run, width, height)
                    # The browser is up. What is left of the time is the document's, and less
                    # of it: a script that never returns is already running while the
                    # document is being set, and would otherwise hold the whole deadline.
                    stuck = True
                    run.end = min(run.end, time.monotonic() + FIRST_STATE_TIMEOUT)
                    direct = len(html.encode("utf-8")) <= DIRECT_LIMIT
                    _set_document(run, html)
                    # From here on a navigation is the document's own doing: a reload, a
                    # form, a new location. (A larger document arrives by a blob: URL, a
                    # navigation of this check's, so it is watched only once it is ready.)
                    run.loaded = direct
                    while True:
                        try:
                            if run.js(_FIRST_STATE, await_promise=True, timeout=FIRST_STATE_TIMEOUT) == "ready":
                                break
                        except CdpTimeout:
                            raise
                        except CdpError:
                            pass  # the document is being replaced
                        time.sleep(0.05)
                    run.loaded = True
                    holds = run.js(_HOLDS) or {}
                    if not holds.get("drawn"):
                        raise _Navigated()  # nothing left of what was loaded
                    frames = int(holds.get("frames") or 0)
                    reachable = run.js(EGRESS_PROBE, await_promise=True)
                    if reachable:
                        raise RuntimeError(f"could not disable WebRTC ({', '.join(map(str, reachable))})")
                    run.js(RAF1, await_promise=True, timeout=10)
                    run.js(FINISH)
                    run.js(RAF2, await_promise=True, timeout=10)
                    clip = {"x": 0, "y": 0, "width": width, "height": height,
                            "scale": (long_edge or max(width, height)) / max(width, height)}
                    data = run.send("Page.captureScreenshot", {"format": "png", "clip": clip}, timeout=30)["data"]
                    png = base64.b64decode(data)
                    time.sleep(0.1)
                    run.send("Runtime.evaluate", {"expression": "0"})  # read the last events
            except _Navigated:
                status = "navigated"
                note = ("the document left its own page (a reload, a new location, a form submit…), so no "
                        "picture of it was taken; remove the navigation")
            except (_Deadline, CdpTimeout):
                status = "timeout"
                note = (f"the document did not reach its first state within {FIRST_STATE_TIMEOUT:g} s; a script "
                        "that never returns can cause this" if stuck else
                        f"the browser was not ready to take the picture within {deadline:g} s")
            finally:
                run.cdp = None
    except Exception as exc:  # acquisition / connection / CDP failure: reported, never raised
        status = "failed"
        note = f"the browser could not take the picture ({name}): {type(exc).__name__}: {str(exc)[:300]}"
    if status == "ok" and run.errors:
        status = "issues"
    result: dict[str, Any] = {"status": status, "png": png, "errors": run.errors, "browser": name,
                              "seconds": round(time.monotonic() - run.started, 1),
                              # http(s) / ws(s) requests the document made, each one failed here
                              "blocked_requests": run.blocked_requests,
                              "dialogs": run.dialogs, "frames": frames,
                              # the document itself is why there is no picture: the same
                              # document will not do better next time
                              "stuck": status == "navigated" or (status == "timeout" and stuck)}
    if note:
        result["note"] = note
    return result


__all__ = ["CHUNK", "DIRECT_LIMIT", "PNG_LONG_EDGE", "SHOOT_DEADLINE", "check_deck", "deadline_for",
           "errors_from_events", "shoot_document"]
