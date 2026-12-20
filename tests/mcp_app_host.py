# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""A host for the MCP Apps views, in a real browser, for the view tests.

``mounted(view_html, root)`` writes one page that puts the view in a frame and plays the
host's side of the handshake: ``ui/initialize`` with a theme and a palette, display-mode
requests granted, ``host-context-changed`` on demand, and every size the view reports
written to a log and applied to the frame — the way a host panel sizes it. ``tools/call``
comes back as an error, so a view draws its chrome and says it has no data; these tests are
about the frame, not the deck.

The view is the frame's ``srcdoc``, so it is one file and the browser needs no server (the
check's browser has no network at all, loopback included). A srcdoc frame inherits its
parent's origin, which a real host's null-origin frame does not: that is the test
affordance, and it is what lets a test read the view's computed style and use its controls.
The bridge still answers nothing but ``window.parent``.
"""

from __future__ import annotations

import base64
import contextlib
import json
import time
from collections.abc import Iterator
from pathlib import Path

from sdpm.engine.html import browser
from sdpm.engine.html.browser import find_browser
from sdpm.engine.html.cdp import CdpConnection

# The spec's McpUiStyleVariableKey colours, with the values Kiro Crew sends for each theme.
# --color-background-info arrives as a color-mix() expression, which is why it is here.
DARK = {
    "--color-background-primary": "#0d1117",
    "--color-background-secondary": "#161b22",
    "--color-text-primary": "#e6edf3",
    "--color-text-secondary": "#9198a1",
    "--color-border-primary": "#3d444d",
    "--color-background-info": "color-mix(in srgb, #0891b2 12%, transparent)",
}
LIGHT = {
    "--color-background-primary": "#ffffff",
    "--color-background-secondary": "#f1f3f5",
    "--color-text-primary": "#1d1d1f",
    "--color-text-secondary": "#636c76",
    "--color-border-primary": "#d0d7de",
}
# What this host grows the frame to in fullscreen: taller than either view's content here.
FULLSCREEN_HEIGHT = 700
_CONTEXT_MARK = "__HOST_CONTEXT__"
_SCHEME_MARK = "__HOST_SCHEME__"
_VIEW_MARK = "__VIEW_HTML__"
_FULLSCREEN_MARK = "__FULLSCREEN_HEIGHT__"
_ANSWERS_MARK = "__TOOL_ANSWERS__"

# What ``mounted(..., watch=True)`` runs first in every document of the page, the view's
# included: what the browser refused it (its policy), an uncaught error or rejection, and a
# console.error, each as "kind: text" in ``window.__viewProblems``. DevTools puts it in before
# the document's own scripts, and no policy of the document applies to it.
_PROBLEMS = """(function () {
  var problems = [];
  Object.defineProperty(window, "__viewProblems", { value: problems });
  function add(kind, text) { problems.push(kind + ": " + String(text).slice(0, 300)); }
  document.addEventListener("securitypolicyviolation", function (e) {
    add("refused", e.effectiveDirective + " " + e.blockedURI);
  }, true);
  window.addEventListener("error", function (e) {
    add("error", e.message || (e.target && e.target.tagName) || "error");
  }, true);
  window.addEventListener("unhandledrejection", function (e) {
    var why = e.reason;
    add("rejection", why && (why.stack || why.message) || why);
  });
  var said = console.error;
  console.error = function () {
    add("console.error", Array.prototype.map.call(arguments, String).join(" "));
    return said.apply(this, arguments);
  };
})();"""

_HOST_HTML = """<!DOCTYPE html>
<html lang="en" style="color-scheme:__HOST_SCHEME__">
<head><meta charset="utf-8"><title>host</title>
<style>html,body{margin:0;font:13px system-ui}iframe{display:block;width:100%;border:0;background:transparent}</style>
</head>
<body>
<iframe id="frame" height="320"></iframe>
<script>
(function () {
  var frame = document.getElementById("frame");
  var context = __HOST_CONTEXT__;
  var answers = __TOOL_ANSWERS__;
  window.hostLog = [];
  window.hostReady = false;
  window.hostSizes = [];
  // The arguments of every app_action, so a test can read what the view would send and not
  // only that it asked.
  window.hostArgs = [];
  // The params of every ui/message, so a test can read what the view put into the chat.
  window.hostMessages = [];
  // Every message from the view's window that is not the MCP Apps protocol bridge.js speaks
  // (its six messages, and answers to the host's requests), cut to 300 characters. A host
  // that drops what it does not read would never show a view that posts something else.
  window.hostForeign = [];
  var PROTOCOL = ["ui/initialize", "ui/notifications/initialized", "tools/call", "ui/message",
                  "ui/request-display-mode", "ui/notifications/size-changed"];
  function spoken(m) {
    if (!m || m.jsonrpc !== "2.0") return false;
    if (typeof m.method === "string") return PROTOCOL.indexOf(m.method) >= 0;
    return m.id != null && m.method === undefined;
  }
  function foreign(m) {
    var text;
    try { text = JSON.stringify(m); } catch (e) { text = String(m); }
    window.hostForeign.push(String(text).slice(0, 300));
  }

  function log(text) { window.hostLog.push(text); }
  function post(msg) { frame.contentWindow.postMessage(msg, "*"); }
  function reply(id, result) { post({ jsonrpc: "2.0", id: id, result: result }); }
  function changed() {
    post({ jsonrpc: "2.0", method: "ui/notifications/host-context-changed", params: context });
  }

  // What this host answers a tools/call with can change while the view is up: a reload that
  // fails after a load that worked, a server that comes back. null takes an answer away.
  window.hostAnswers = function (patch) {
    Object.keys(patch).forEach(function (k) {
      if (patch[k] === null) delete answers[k];
      else answers[k] = patch[k];
    });
  };
  // How long this host takes to answer a tools/call, in ms. Against a host that answers at
  // once, what a view shows while something is on its way lasts no time at all.
  // One call ("slide_preview:<slug>") may be given a delay of its own.
  var delay = 0, delays = {};
  window.hostDelay = function (ms, key) { if (key) delays[key] = ms; else delay = ms; };
  // The tallest this host makes the frame, in px (0: as tall as the view says). A host panel
  // has one: a view that asks for more is cut off at it, and has to scroll what is under it.
  var ceiling = 0;
  window.hostCeiling = function (px) {
    ceiling = px;
    if (ceiling && Number(frame.height) > ceiling) frame.height = ceiling;
  };

  window.hostContext = function (patch) {
    Object.keys(patch).forEach(function (k) { context[k] = patch[k]; });
    // A host that takes the view into fullscreen sizes the frame itself. Coming back it
    // does not: the frame stays as tall as it was until the view reports a size.
    if (patch.displayMode === "fullscreen") frame.height = __FULLSCREEN_HEIGHT__;
    changed();
  };
  window.viewStyle = function (selector, property) {
    var node = frame.contentDocument.querySelector(selector);
    return node ? getComputedStyle(node)[property] : null;
  };
  window.viewValue = function (selector) {
    var node = frame.contentDocument.querySelector(selector);
    return node === null ? null : String(node.value);
  };
  window.viewSet = function (selector, value) {
    var node = frame.contentDocument.querySelector(selector);
    node.value = value;
    node.dispatchEvent(new Event("change", { bubbles: true }));
    return String(node.value);
  };
  // Typing into a field, which is what a reader does: an "input" event, not the "change" a
  // <select> fires. A field the view redraws as it is typed in only hears this one.
  window.viewType = function (selector, value) {
    var node = frame.contentDocument.querySelector(selector);
    if (!node) return null;
    node.value = value;
    node.dispatchEvent(new Event("input", { bubbles: true }));
    return String(node.value);
  };
  window.viewClick = function (selector) {
    var node = frame.contentDocument.querySelector(selector);
    if (!node || node.hidden) return false;
    log("click " + (node.textContent || selector).trim());
    node.click();
    return true;
  };
  // What one of the view's own colour tokens resolves to, as a colour: a probe painted with
  // it inside the view, so light-dark() and color-mix() come back resolved.
  window.tokenColour = function (name) {
    var doc = frame.contentDocument;
    var probe = doc.createElement("div");
    probe.style.background = "var(" + name + ")";
    doc.body.appendChild(probe);
    var colour = getComputedStyle(probe).backgroundColor;
    probe.remove();
    return colour;
  };

  // Paint the page behind the frame, and say where to look through the view at it.
  window.paintSurface = function (colour) {
    document.documentElement.style.background = colour;
    document.body.style.background = colour;
    var box = frame.getBoundingClientRect();
    return JSON.stringify([Math.round(box.left + 2), Math.round(box.top + 2)]);
  };
  window.frameHeight = function () { return frame.clientHeight; };
  window.contentHeight = function () { return frame.contentDocument.body.scrollHeight; };

  // The result of the tool call this view was mounted for, which is what hands it the deck.
  window.toolResult = function (params) {
    post({ jsonrpc: "2.0", method: "ui/notifications/tool-result", params: params });
  };
  window.viewRect = function (selector) {
    var node = frame.contentDocument.querySelector(selector);
    if (!node) return null;
    var box = node.getBoundingClientRect();
    return JSON.stringify([box.width, box.height]);
  };
  // Where one of the view's elements sits, in the host page's own coordinates: the four
  // edges, so a test can see that two things share a row, or that one of them reaches
  // outside the view.
  window.viewBox = function (selector) {
    var node = frame.contentDocument.querySelector(selector);
    if (!node) return null;
    var box = node.getBoundingClientRect();
    return JSON.stringify([box.left, box.top, box.right, box.bottom]);
  };
  // The same four edges on the host page itself, where the browser's pointer is aimed: the
  // view's frame is not at the page's corner.
  window.viewPageBox = function (selector) {
    var node = frame.contentDocument.querySelector(selector);
    if (!node) return null;
    var box = node.getBoundingClientRect(), at = frame.getBoundingClientRect();
    var left = at.left + frame.clientLeft, top = at.top + frame.clientTop;
    return JSON.stringify([left + box.left, top + box.top, left + box.right, top + box.bottom]);
  };
  window.viewCount = function (selector) {
    return frame.contentDocument.querySelectorAll(selector).length;
  };
  // The width of the panel the view sits in, as a host panel the reader drags narrower.
  window.setWidth = function (px) {
    frame.style.width = px === null ? "100%" : px + "px";
    return frame.clientWidth;
  };
  // ``[scrollWidth, clientWidth]`` of one of the view's elements: the first above the second
  // is content the panel cannot show without scrolling sideways.
  window.viewOverflow = function (selector) {
    var node = frame.contentDocument.querySelector(selector);
    return node ? JSON.stringify([node.scrollWidth, node.clientWidth]) : null;
  };
  // Whether one of the view's elements is holding more than it shows, down its own scroll.
  window.viewScrolls = function (selector) {
    var node = frame.contentDocument.querySelector(selector);
    return !!node && node.scrollHeight > node.clientHeight + 1;
  };
  // An attribute of one of the view's elements. A frame the view sandboxes has no document to
  // read from here, any more than it does in a real host, so what it was given to draw is read
  // off its srcdoc instead.
  window.viewAttr = function (selector, name) {
    var node = frame.contentDocument.querySelector(selector);
    return node ? node.getAttribute(name) : null;
  };
  window.viewText = function (selector) {
    var node = frame.contentDocument.querySelector(selector);
    return node ? node.textContent.trim() : null;
  };
  // A key pressed with the view in hand, which is where a host's keys reach it: the view
  // listens on its own document, and a real reader has clicked inside the frame first.
  window.viewKey = function (key) {
    var doc = frame.contentDocument;
    var target = doc.activeElement && doc.activeElement !== doc.body ? doc.activeElement : doc.body;
    target.dispatchEvent(new frame.contentWindow.KeyboardEvent(
      "keydown", { key: key, bubbles: true, cancelable: true }));
    return true;
  };
  // Which thumbnails the strip is actually showing, by slug: a test may only expect the view
  // to have drawn these. Read on both axes, since the strip is a row under the slide in a
  // narrow view and a rail beside it in a wide one.
  // The strip is the thumbnails' nearest scrolling ancestor (design §10.3: data-surface="thumb",
  // named by data-slide).
  window.thumbsInView = function () {
    var doc = frame.contentDocument, view = frame.contentWindow;
    var thumbs = doc.querySelectorAll('[data-surface="thumb"]');
    if (!thumbs.length) return "[]";
    var strip = thumbs[0].parentElement;
    while (strip && strip !== doc.body) {
      var style = view.getComputedStyle(strip);
      if (/(auto|scroll)/.test(style.overflowX + " " + style.overflowY)) break;
      strip = strip.parentElement;
    }
    if (!strip || !strip.offsetParent) return "[]";
    var band = strip.getBoundingClientRect();
    var seen = [];
    thumbs.forEach(function (b) {
      var box = b.getBoundingClientRect();
      if (box.right > band.left && box.left < band.right
          && box.bottom > band.top && box.top < band.bottom) seen.push(b.dataset.slide);
    });
    return JSON.stringify(seen);
  };

  // What a frame inside the view says of itself: {said: <name>, ...}, posted to the top
  // window. A frame the view sandboxes (an HTML block) has no document to read from here,
  // so a test's block reports what it holds this way. Counted as well: a count that goes up
  // is a frame that is running, and one that stays is a frame that has stopped.
  window.frameSays = {};
  window.frameSpoke = {};
  window.addEventListener("message", function (ev) {
    var said = ev.data;
    if (ev.source === frame.contentWindow || !said || typeof said.said !== "string") return;
    window.frameSays[said.said] = said;
    window.frameSpoke[said.said] = (window.frameSpoke[said.said] || 0) + 1;
  });

  window.addEventListener("message", function (ev) {
    if (ev.source !== frame.contentWindow) return;
    var m = ev.data;
    if (!spoken(m)) foreign(m);
    if (!m || m.jsonrpc !== "2.0") return;
    if (m.method === "ui/initialize") {
      log("ui/initialize answered");
      reply(m.id, {
        protocolVersion: "2026-01-26",
        hostCapabilities: { serverTools: {}, message: {}, requestDisplayMode: {} },
        hostContext: context
      });
      return;
    }
    if (m.method === "ui/notifications/initialized") { window.hostReady = true; return; }
    if (m.method === "ui/request-display-mode") {
      context.displayMode = m.params.mode === "fullscreen" ? "fullscreen" : "inline";
      log("display mode " + context.displayMode);
      if (context.displayMode === "fullscreen") frame.height = __FULLSCREEN_HEIGHT__;
      reply(m.id, { mode: context.displayMode });
      changed();
      return;
    }
    if (m.method === "ui/notifications/size-changed") {
      window.hostSizes.push(m.params.height);
      log("size " + m.params.height + " in " + (context.displayMode || "inline"));
      if (context.displayMode !== "fullscreen") {
        frame.height = ceiling ? Math.min(m.params.height, ceiling) : m.params.height;
      }
      return;
    }
    if (m.method === "ui/message") { log("message"); window.hostMessages.push(m.params); reply(m.id, {}); return; }
    if (m.method === "tools/call") {
      // A host with no canned answers errors, so a view draws its chrome and says it has no
      // data. Given answers, it serves them: keyed by the action, and a slide_preview by
      // "slide_preview:<slug>" where one slide is answered differently from another. Every
      // call is logged, so a test can count what the view asked for.
      var args = m.params && m.params.arguments || {};
      log("tools/call " + (args.action || m.params.name) + (args.slug ? " " + args.slug : ""));
      window.hostArgs.push(args);
      var answer = answers[args.action + ":" + args.slug];
      if (answer === undefined) answer = answers[args.action];
      var result = answer === undefined
        ? { isError: true, content: [{ type: "text", text: "no data in this host" }] }
        : { structuredContent: answer, content: [{ type: "text", text: "ok" }] };
      var wait = delays[args.action + ":" + args.slug];
      if (wait === undefined) wait = delay;
      if (wait) setTimeout(function () { reply(m.id, result); }, wait);
      else reply(m.id, result);
      return;
    }
    if (m.id != null) reply(m.id, {});
  });

  frame.srcdoc = __VIEW_HTML__;
})();
</script>
</body>
</html>
"""


class Host:
    """The host page over CDP: read the view, use its controls, see what it reported."""

    def __init__(self, cdp: CdpConnection, session: str) -> None:
        self._cdp = cdp
        self._session = session

    def eval(self, expression: str):
        return self._cdp.evaluate(self._session, expression)

    def wait(self, expression: str, timeout: float = 10.0):
        """The value of ``expression`` once it is truthy, or its last value at the timeout."""
        end = time.monotonic() + timeout
        while True:
            value = self.eval(expression)
            if value or time.monotonic() > end:
                return value
            time.sleep(0.05)

    def settle(self, seconds: float = 0.6) -> None:
        """Wait out what an animation frame or a short timer in the view still owes."""
        time.sleep(seconds)

    def log(self) -> list[str]:
        return json.loads(self.eval("JSON.stringify(window.hostLog)"))

    def sizes(self) -> list[int]:
        return json.loads(self.eval("JSON.stringify(window.hostSizes)"))

    def foreign(self) -> list[str]:
        """What the view's window posted that is not the MCP Apps protocol (``window.hostForeign``)."""
        return json.loads(self.eval("JSON.stringify(window.hostForeign)"))

    def view_problems(self) -> list[str]:
        """What went wrong in the view's document so far: refusals, errors, rejections and
        console errors (``mounted(..., watch=True)``)."""
        out = self.eval("JSON.stringify(frame.contentWindow.__viewProblems || null)")
        problems = json.loads(out) if out else None
        assert problems is not None, "nothing records the view's problems: mount it with watch=True"
        return problems

    def style(self, selector: str, prop: str) -> str:
        return self.eval(f"window.viewStyle({json.dumps(selector)},{json.dumps(prop)})")

    def token(self, name: str) -> str:
        """What one of the view's colour tokens (``--bg``, ``--fg``) resolves to."""
        return self.eval(f"window.tokenColour({json.dumps(name)})")

    def value(self, selector: str) -> str:
        return self.eval(f"window.viewValue({json.dumps(selector)})")

    def choose(self, selector: str, value: str) -> str:
        return self.eval(f"window.viewSet({json.dumps(selector)},{json.dumps(value)})")

    def click(self, selector: str) -> bool:
        return self.eval(f"window.viewClick({json.dumps(selector)})")

    def tool_result(self, params: dict) -> None:
        """Hand the view the result of the tool it was mounted for, which starts it."""
        self.eval(f"window.toolResult({json.dumps(params)})")

    def rect(self, selector: str) -> tuple[float, float] | None:
        """``(width, height)`` of one of the view's elements as laid out, in CSS px."""
        out = self.eval(f"window.viewRect({json.dumps(selector)})")
        return tuple(json.loads(out)) if out else None

    def box(self, selector: str) -> tuple[float, float, float, float] | None:
        """``(left, top, right, bottom)`` of one of the view's elements, as laid out."""
        out = self.eval(f"window.viewBox({json.dumps(selector)})")
        return tuple(json.loads(out)) if out else None

    def page_box(self, selector: str) -> tuple[float, float, float, float] | None:
        """``(left, top, right, bottom)`` of one of the view's elements on the host page: where
        ``click_at`` and ``drag`` aim."""
        out = self.eval(f"window.viewPageBox({json.dumps(selector)})")
        return tuple(json.loads(out)) if out else None

    def count(self, selector: str) -> int:
        return self.eval(f"window.viewCount({json.dumps(selector)})")

    def set_width(self, px: int | None) -> int:
        """Make the panel ``px`` wide, as a reader dragging it narrower does. Returns the width."""
        return self.eval(f"window.setWidth({json.dumps(px)})")

    def overflow(self, selector: str) -> int:
        """How much of one of the view's elements the panel cannot show, in px (0 when it fits)."""
        scroll, client = json.loads(self.eval(f"window.viewOverflow({json.dumps(selector)})"))
        return max(0, scroll - client)

    def attr(self, selector: str, name: str) -> str | None:
        return self.eval(f"window.viewAttr({json.dumps(selector)},{json.dumps(name)})")

    def text(self, selector: str) -> str | None:
        return self.eval(f"window.viewText({json.dumps(selector)})")

    def press(self, key: str) -> bool:
        """Send a keydown to the view, as a host does once the reader has clicked inside it."""
        return self.eval(f"window.viewKey({json.dumps(key)})")

    # --- the reader's own pointer and keys ------------------------------------------------
    # Input sent to the browser, which decides where it goes as it does for a person: to the
    # frame under the pointer, and to whatever has the focus. A frame the view sandboxes can
    # be reached no other way.

    def _mouse(self, kind: str, x: float, y: float, held: bool) -> None:
        moving = kind == "mouseMoved"
        self._cdp.send("Input.dispatchMouseEvent", {
            "type": kind, "x": x, "y": y, "buttons": 1 if held else 0,
            "button": "none" if moving and not held else "left", "clickCount": 0 if moving else 1,
        }, session=self._session)

    def move_pointer(self, x: float, y: float) -> None:
        """Move the pointer to a point of the host page, with no button held."""
        self._mouse("mouseMoved", x, y, False)

    def click_at(self, x: float, y: float) -> None:
        self.move_pointer(x, y)
        self._mouse("mousePressed", x, y, True)
        self._mouse("mouseReleased", x, y, False)

    def drag(self, start: tuple[float, float], end: tuple[float, float], steps: int = 8) -> None:
        """Press at ``start``, move to ``end`` and let go there (points of the host page)."""
        self.move_pointer(*start)
        self._mouse("mousePressed", *start, True)
        for step in range(1, steps + 1):
            self._mouse("mouseMoved", start[0] + (end[0] - start[0]) * step / steps,
                        start[1] + (end[1] - start[1]) * step / steps, True)
            time.sleep(0.02)
        self._mouse("mouseReleased", *end, False)

    def type_key(self, key: str, code: int) -> None:
        """A key pressed and let go, sent to whatever has the focus (``code``: its virtual key code)."""
        for kind in ("keyDown", "keyUp"):
            self._cdp.send("Input.dispatchKeyEvent", {
                "type": kind, "key": key, "code": key, "windowsVirtualKeyCode": code, "nativeVirtualKeyCode": code,
            }, session=self._session)

    def insert_text(self, text: str) -> None:
        """Text typed into whatever has the focus, as an input method commits it."""
        self._cdp.send("Input.insertText", {"text": text}, session=self._session)

    def messages(self) -> list[dict]:
        """The params of every ``ui/message`` the view sent, in order."""
        return json.loads(self.eval("JSON.stringify(window.hostMessages)"))

    def frame_says(self, name: str) -> dict | None:
        """What the frame that calls itself ``name`` last said of itself (``window.frameSays``)."""
        out = self.eval(f"JSON.stringify(window.frameSays[{json.dumps(name)}] || null)")
        return json.loads(out) if out else None

    # What a frame holds is waited for, never read after a pause of a fixed length: a browser
    # may run the timers of a frame as seldom as once a second (chrome-headless-shell 159 was
    # measured doing so for a block started as the view is unfolded), so "said nothing for
    # 0.4 s" is not "stopped", and what a frame said 0.3 s after a drag may be from before it.

    def frame_said(self, name: str, test: str = "true", timeout: float = 8.0) -> dict | None:
        """What the frame that calls itself ``name`` says once ``test`` holds of it (a JS
        expression over ``said``), or None when it never does within ``timeout`` seconds."""
        held = f"(function (said) {{ return !!said && !!({test}); }})(window.frameSays[{json.dumps(name)}])"
        return self.frame_says(name) if self.wait(held, timeout) else None

    def _frame_spoke(self, name: str) -> int:
        return self.eval(f"window.frameSpoke[{json.dumps(name)}] || 0")

    def frame_speaks(self, name: str, timeout: float = 5.0) -> dict | None:
        """What the frame that calls itself ``name`` says next, from now on: it is running.
        None when it says nothing within ``timeout`` seconds."""
        spoke = self._frame_spoke(name)
        heard = self.wait(f"(window.frameSpoke[{json.dumps(name)}] || 0) > {spoke}", timeout)
        return self.frame_says(name) if heard else None

    def frame_silent(self, name: str, seconds: float = 1.6) -> bool:
        """Whether the frame that calls itself ``name`` says nothing for ``seconds`` from now:
        it has stopped. Longer than the second a throttled frame may leave between two timers."""
        spoke = self._frame_spoke(name)
        time.sleep(seconds)
        return self._frame_spoke(name) == spoke

    def thumbs_in_view(self) -> list[str]:
        return json.loads(self.eval("window.thumbsInView()"))

    def calls(self, action: str) -> list[str]:
        """The slugs this host was asked for, in order, for one ``app_action`` action."""
        head = f"tools/call {action}"
        return [line[len(head):].strip() for line in self.log() if line.startswith(head)]

    def scrolls(self, selector: str) -> bool:
        """True where one of the view's elements holds more than it shows."""
        return self.eval(f"window.viewScrolls({json.dumps(selector)})")

    def call_args(self, action: str) -> list[dict]:
        """The arguments of every call of one ``app_action`` action, in order."""
        return [a for a in json.loads(self.eval("JSON.stringify(window.hostArgs)"))
                if a.get("action") == action]

    def type(self, selector: str, value: str) -> str:
        """Type ``value`` into one of the view's fields, as a reader does."""
        return self.eval(f"window.viewType({json.dumps(selector)},{json.dumps(value)})")

    def context(self, **patch) -> None:
        self.eval(f"window.hostContext({json.dumps(patch)});0")

    def answers(self, patch: dict) -> None:
        """Change what this host answers a ``tools/call`` with from here on, keyed as
        ``mounted(answers=...)`` is. ``None`` takes an answer away, so the call errors."""
        self.eval(f"window.hostAnswers({json.dumps(patch)});0")

    def ceiling(self, px: int) -> None:
        """Make the frame at most ``px`` tall from here on, whatever size the view reports
        (0: no ceiling, as at first). A frame already taller is cut down to it."""
        self.eval(f"window.hostCeiling({int(px)});0")

    def slow(self, ms: int, key: str | None = None) -> None:
        """Answer every ``tools/call`` ``ms`` later from here on (0: at once, as at first), or
        only the one ``key`` names, keyed as ``mounted(answers=...)`` is (``"slide_preview:plain"``)."""
        self.eval(f"window.hostDelay({int(ms)}, {json.dumps(key)});0")

    def view_width(self) -> int:
        """How wide the view's own document is laid out: the frame's width, less a scrollbar
        of the view's own where one is drawn and takes room."""
        return self.eval("document.getElementById('frame').contentDocument.documentElement.clientWidth")

    def screenshot(self):
        """The host page as drawn, as a PIL image in device px."""
        from io import BytesIO

        from PIL import Image

        shot = self._cdp.send("Page.captureScreenshot", {"format": "png"}, session=self._session)
        return Image.open(BytesIO(base64.b64decode(shot["data"]))).convert("RGB")

    def surface_pixel(self, colour: str = "rgb(1, 2, 3)") -> tuple[tuple[int, int, int], str]:
        """Paint the page behind the frame ``colour``, then read the screen where the frame's
        own padding is. A view that paints no document of its own lets that colour through, so
        the pixel is what the reader actually sees — not what a stylesheet says."""
        from io import BytesIO

        from PIL import Image

        x, y = json.loads(self.eval(f"window.paintSurface({json.dumps(colour)})"))
        time.sleep(0.2)
        shot = self._cdp.send("Page.captureScreenshot", {"format": "png"}, session=self._session)
        image = Image.open(BytesIO(base64.b64decode(shot["data"]))).convert("RGB")
        scale = image.width / self.eval("window.innerWidth")
        pixel = image.getpixel((int(x * scale), int(y * scale)))
        return pixel, colour

    def frame_height(self) -> int:
        return self.eval("window.frameHeight()")

    def content_height(self) -> int:
        return self.eval("window.contentHeight()")


def host_context(theme: str, variables: dict | None) -> dict:
    """What this host's ``hostContext`` carries. ``theme=""`` sends none; ``variables={}``
    is a host whose own palette did not resolve."""
    context = {
        "displayMode": "inline",
        "availableDisplayModes": ["inline", "fullscreen"],
        "styles": {"variables": (DARK if theme == "dark" else LIGHT) if variables is None else variables},
    }
    if theme:
        context["theme"] = theme
    return context


def _script_literal(html: str) -> str:
    """``html`` as a JS string literal that cannot end the script element it sits in."""
    return json.dumps(html).replace("</", "<\\/")


@contextlib.contextmanager
def mounted(view_html: str, root: Path, *, theme: str = "dark",
            variables: dict | None = None, answers: dict | None = None,
            window: tuple[int, int] = (1000, 900), watch: bool = False) -> Iterator[Host]:
    """Write this host page around ``view_html`` and hand back the host, once the view is up.

    ``answers`` is what this host returns for ``tools/call``, keyed by the ``action`` argument
    (``"deck"``, ``"slide_preview"``), or by ``"slide_preview:<slug>"`` to answer one slide
    differently. Each value is the call's ``structuredContent``. Without it every call is an
    error, which is what the tests about the frame itself want. ``window`` is the browser's
    ``(width, height)``: a panel wider than it runs off the screen. ``watch`` records what goes
    wrong in the view from its first script on (``Host.view_problems``).
    """
    # A host declares its own colour scheme, as Kiro Crew's dashboard and Claude both do.
    # Without that, a frame whose scheme does not match its embedder's is given an opaque
    # backdrop by the browser, and nothing of the host's surface reaches the view.
    page = (_HOST_HTML
            .replace(_SCHEME_MARK, theme if theme in ("light", "dark") else "light dark")
            .replace(_CONTEXT_MARK, json.dumps(host_context(theme, variables)))
            .replace(_FULLSCREEN_MARK, str(FULLSCREEN_HEIGHT))
            .replace(_ANSWERS_MARK, json.dumps(answers or {}).replace("</", "<\\/"))
            .replace(_VIEW_MARK, _script_literal(view_html)))
    path = root / "host.html"
    path.write_text(page, encoding="utf-8")
    with browser.local_browser(find_browser(), *window) as endpoint, \
            CdpConnection(endpoint.url, endpoint.headers) as cdp:
        target = next(t for t in cdp.send("Target.getTargets")["targetInfos"] if t.get("type") == "page")
        session = cdp.send(
            "Target.attachToTarget", {"targetId": target["targetId"], "flatten": True})["sessionId"]
        cdp.send("Page.enable", session=session)
        cdp.send("Runtime.enable", session=session)
        if watch:
            cdp.send("Page.addScriptToEvaluateOnNewDocument", {"source": _PROBLEMS}, session=session)
        cdp.send("Page.navigate", {"url": path.resolve().as_uri()}, session=session)
        host = Host(cdp, session)
        assert host.wait("window.hostReady === true"), "the view never finished the handshake"
        yield host
