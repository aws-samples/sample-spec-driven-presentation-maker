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
_VIEW_MARK = "__VIEW_HTML__"
_FULLSCREEN_MARK = "__FULLSCREEN_HEIGHT__"

_HOST_HTML = """<!DOCTYPE html>
<html lang="en">
<head><meta charset="utf-8"><title>host</title>
<style>html,body{margin:0;font:13px system-ui}iframe{display:block;width:100%;border:0}</style>
</head>
<body>
<iframe id="frame" height="320"></iframe>
<script>
(function () {
  var frame = document.getElementById("frame");
  var context = __HOST_CONTEXT__;
  window.hostLog = [];
  window.hostReady = false;
  window.hostSizes = [];

  function log(text) { window.hostLog.push(text); }
  function post(msg) { frame.contentWindow.postMessage(msg, "*"); }
  function reply(id, result) { post({ jsonrpc: "2.0", id: id, result: result }); }
  function changed() {
    post({ jsonrpc: "2.0", method: "ui/notifications/host-context-changed", params: context });
  }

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
  window.viewClick = function (selector) {
    var node = frame.contentDocument.querySelector(selector);
    if (!node || node.hidden) return false;
    log("click " + (node.textContent || selector).trim());
    node.click();
    return true;
  };
  window.frameHeight = function () { return frame.clientHeight; };
  window.contentHeight = function () { return frame.contentDocument.body.scrollHeight; };

  window.addEventListener("message", function (ev) {
    if (ev.source !== frame.contentWindow) return;
    var m = ev.data;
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
      if (context.displayMode !== "fullscreen") frame.height = m.params.height;
      return;
    }
    if (m.method === "ui/message") { log("message"); reply(m.id, {}); return; }
    if (m.method === "tools/call") {
      reply(m.id, { isError: true, content: [{ type: "text", text: "no data in this host" }] });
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

    def style(self, selector: str, prop: str) -> str:
        return self.eval(f"window.viewStyle({json.dumps(selector)},{json.dumps(prop)})")

    def value(self, selector: str) -> str:
        return self.eval(f"window.viewValue({json.dumps(selector)})")

    def choose(self, selector: str, value: str) -> str:
        return self.eval(f"window.viewSet({json.dumps(selector)},{json.dumps(value)})")

    def click(self, selector: str) -> bool:
        return self.eval(f"window.viewClick({json.dumps(selector)})")

    def context(self, **patch) -> None:
        self.eval(f"window.hostContext({json.dumps(patch)});0")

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
            variables: dict | None = None) -> Iterator[Host]:
    """Write this host page around ``view_html`` and hand back the host, once the view is up."""
    page = (_HOST_HTML
            .replace(_CONTEXT_MARK, json.dumps(host_context(theme, variables)))
            .replace(_FULLSCREEN_MARK, str(FULLSCREEN_HEIGHT))
            .replace(_VIEW_MARK, _script_literal(view_html)))
    path = root / "host.html"
    path.write_text(page, encoding="utf-8")
    with browser.local_browser(find_browser(), 1000, 900) as endpoint, \
            CdpConnection(endpoint.url, endpoint.headers) as cdp:
        target = next(t for t in cdp.send("Target.getTargets")["targetInfos"] if t.get("type") == "page")
        session = cdp.send(
            "Target.attachToTarget", {"targetId": target["targetId"], "flatten": True})["sessionId"]
        cdp.send("Page.enable", session=session)
        cdp.send("Runtime.enable", session=session)
        cdp.send("Page.navigate", {"url": path.resolve().as_uri()}, session=session)
        host = Host(cdp, session)
        assert host.wait("window.hostReady === true"), "the view never finished the handshake"
        yield host
