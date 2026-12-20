# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Shared pieces of the real-host measurements of the deck viewer (design.md 10.4, 11.5, 11.6):
one Kiro CLI chat in a tmux session (agent sdpm-realhost-<variant>, started from /tmp/sdpm-probe)
and a headless Chrome on the launch URL Kiro prints for a view. See README.md; CI never runs these.
Run with `cd <checkout> && uv run --frozen python scripts/views/realhost/<script>.py …`.

Keys: in this headless Chrome a key sent through CDP that no listener calls preventDefault on
makes the page `hidden` and deaf to pointer and keys (a measuring artefact, not a finding).
Send only keys the view handles, text through `insert`, and open a fresh page otherwise.
"""
import base64
import contextlib
import json
import os
import re
import subprocess
import time
from pathlib import Path

from sdpm.engine.html import browser
from sdpm.engine.html.browser import find_browser
from sdpm.engine.html.cdp import CdpConnection

RUNS = Path("/tmp/sdpm-realhost-runs")  # nosec B108 - fixed local measuring path; CI never runs it
URL = re.compile(r"http://127\.0\.0\.1:[0-9]+/mcp-app/[^ ]+")
DECKS = "/tmp/sdpm-shots/decks"  # nosec B108 - fixed local measuring path; CI never runs it
DECK = f"{DECKS}/route53-restore"
# current: today's hand-written view (sdpm/sdpm/tools/apps/views/deck-viewer.html).
# surface: the generated view (views/built/deck-viewer.html), served with SDPM_DECK_VIEWER=surface.
VARIANTS = ("current", "surface")
STAGE = '[data-surface="stage"] svg, [data-surface="stage"] img'

# READY means the same for both variants: the first slide's drawing is in the document.
# current: the expression the earlier measurements used, unchanged. surface: the stage's slide by
# the DOM contract of design.md 10.3 (tests/deck_surface_dom.py STAGE).
READY = {
    "current": ("(function(){var s=document.querySelector('#stage');return !!s&&"
                "document.querySelectorAll('#stage > iframe, #stage > img').length>=1&&s.dataset.busy!=='true'})()"),
    "surface": f"document.querySelectorAll({json.dumps(STAGE)}).length>=1",
}

# Calm conditions (design.md 11.5): a run is opened only while the 1-minute load average is
# under CALM_LOAD; it is looked at every 10 s, and after CALM_WAIT_S the series is given up.
CALM_LOAD = 8.0
CALM_WAIT_S = 600
CALM_EXIT = 3


def wait_calm(limit: float = CALM_LOAD, seconds: float = CALM_WAIT_S) -> tuple[bool, float, float]:
    """(calm, seconds waited, the 1-minute load average at the end)."""
    start = time.monotonic()
    while True:
        load = os.getloadavg()[0]
        if load < limit:
            return True, time.monotonic() - start, load
        if time.monotonic() - start >= seconds:
            return False, time.monotonic() - start, load
        time.sleep(10)


def tmux(*a: str) -> str:
    return subprocess.run(["tmux", *a], capture_output=True, text=True).stdout


class Kiro:
    """One `kiro-cli chat` in a tmux session named sdpm-realhost-<tag>."""

    def __init__(self, variant: str, tag: str) -> None:
        self.session = f"sdpm-realhost-{tag}"
        self.variant = variant
        self.seen: set[str] = set()

    def start(self) -> None:
        tmux("kill-session", "-t", self.session)
        tmux("new-session", "-d", "-s", self.session, "-x", "220", "-y", "60", "-c", "/tmp/sdpm-probe",  # nosec B108 - fixed local measuring path; CI never runs it
             f"SDPM_DECK_ROOT={DECKS} kiro-cli chat --agent sdpm-realhost-{self.variant}")
        time.sleep(14)

    def pane(self) -> str:
        return tmux("capture-pane", "-p", "-J", "-t", self.session, "-S", "-8000")

    def say(self, text: str) -> None:
        tmux("send-keys", "-t", self.session, "-l", text)
        time.sleep(0.3)
        tmux("send-keys", "-t", self.session, "Enter")

    def keys(self, *names: str) -> None:
        tmux("send-keys", "-t", self.session, *names)

    def show_deck(self, deck: str = DECK, wait: int = 120) -> str | None:
        """Ask for one show_deck and return the launch URL Kiro prints for it (the newest view only)."""
        self.say(f"Call the sdpm show_deck tool once with deck_id {deck}, then reply only with the word done.")
        for _ in range(wait):
            time.sleep(1)
            found = [u for u in URL.findall(self.pane()) if u not in self.seen]
            if found:
                self.seen.add(found[-1])
                return found[-1]
        return None

    def quit(self) -> None:
        self.say("/quit")
        time.sleep(3)
        tmux("kill-session", "-t", self.session)


def frame_messages(events: list[dict], fs: str) -> list[dict]:
    msgs = []
    for e in events:
        if e.get("sessionId") != fs:
            continue
        m, p = e.get("method"), e.get("params", {})
        if m == "Runtime.consoleAPICalled":
            msgs.append({"console": p.get("type"), "text": " ".join(str(a.get("value", a.get("description", ""))) for a in p.get("args", []))[:300]})
        elif m == "Runtime.exceptionThrown":
            d = p.get("exceptionDetails", {})
            msgs.append({"exception": ((d.get("exception") or {}).get("description") or d.get("text", ""))[:300]})
        elif m == "Audits.issueAdded":
            iss = p.get("issue", {})
            det = iss.get("details", {}).get("contentSecurityPolicyIssueDetails") or {}
            one = {"issue": iss.get("code"), "violated": det.get("violatedDirective"), "type": det.get("contentSecurityPolicyViolationType")}
            if not det:
                one["details"] = json.dumps(iss.get("details", {}))[:400]
            msgs.append(one)
        elif m == "Log.entryAdded":
            en = p.get("entry", {})
            msgs.append({"log": en.get("source"), "level": en.get("level"), "text": en.get("text", "")[:300]})
    return msgs


def counts(msgs: list[dict]) -> dict:
    """The numbers the report gives: CSP violations, console errors, exceptions, other lines."""
    return {
        "csp_violations": sum(1 for m in msgs if "issue" in m and "ContentSecurityPolicy" in str(m.get("issue"))),
        "other_issues": sum(1 for m in msgs if "issue" in m and "ContentSecurityPolicy" not in str(m.get("issue"))),
        "console_errors": sum(1 for m in msgs if m.get("console") == "error" or m.get("level") == "error"),
        "console_warnings": sum(1 for m in msgs if m.get("console") in ("warning", "warn") or m.get("level") == "warning"),
        "exceptions": sum(1 for m in msgs if "exception" in m),
        "console_other": sum(1 for m in msgs if "console" in m and m.get("console") not in ("error", "warning", "warn")),
    }


class View:
    """The host page (session `s`) and the view's frame (session `fs`) of one launch URL."""

    def __init__(self, cdp: CdpConnection, s: str) -> None:
        self.cdp, self.s, self.fs = cdp, s, None
        self.start = 0.0
        self.attached_ms: int | None = None
        self.load_before: list[float] | None = None

    def open(self, url: str, scheme: str = "dark", calm: bool = False) -> None:
        """``calm``: with the page prepared, wait for calm conditions (wait_calm) and navigate on
        the very reading that passed, so ``load_before`` is the load the rule was checked on.
        Raises TimeoutError when they do not come."""
        cdp, s = self.cdp, self.s
        cdp.send("Page.enable", session=s)
        cdp.send("Runtime.enable", session=s)
        cdp.send("Emulation.setEmulatedMedia", {"features": [{"name": "prefers-color-scheme", "value": scheme}]}, session=s)
        cdp.take_events()
        self.calm_wait_s = None
        if calm:
            start = time.monotonic()
            while True:
                load = list(os.getloadavg())
                if load[0] < CALM_LOAD:
                    break
                if time.monotonic() - start >= CALM_WAIT_S:
                    raise TimeoutError(f"not calm before opening after {time.monotonic() - start:.0f}s (load {load[0]:.2f})")
                time.sleep(10)
            self.calm_wait_s = round(time.monotonic() - start, 1)
            self.load_before = load
        else:
            self.load_before = list(os.getloadavg())
        self.start = time.monotonic()
        cdp.send("Page.navigate", {"url": url}, session=s)

    def attach(self) -> bool:
        """Attach to the view's frame once its target exists (the first iframe target: the
        view's own sample-slide frames come later and stay in its process)."""
        if self.fs is not None:
            return True
        frames = [x for x in self.cdp.send("Target.getTargets")["targetInfos"] if x.get("type") == "iframe"]
        if not frames:
            return False
        self.fs = self.cdp.send("Target.attachToTarget", {"targetId": frames[0]["targetId"], "flatten": True})["sessionId"]
        for domain in ("Runtime", "Log", "Audits"):
            self.cdp.send(f"{domain}.enable", session=self.fs)
        self.attached_ms = round((time.monotonic() - self.start) * 1000)
        return True

    def wait_frame(self, seconds: float = 30) -> bool:
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            if self.attach():
                return True
            time.sleep(0.05)
        return False

    def host(self, expr: str):
        return self.cdp.evaluate(self.s, expr)

    def view(self, expr: str):
        return self.cdp.evaluate(self.fs, expr)

    def vjson(self, body: str):
        out = self.view("JSON.stringify((function(){" + body + "})())")
        return json.loads(out) if out else None

    def until(self, expr: str, seconds: float = 20) -> bool:
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            try:
                if self.view(expr):
                    return True
            except Exception:  # noqa: BLE001
                pass
            time.sleep(0.1)
        return False

    def messages(self) -> list[dict]:
        return frame_messages(self.cdp.take_events(), self.fs)

    def memory(self) -> dict:
        """Heap and node counts of the view's frame; of the host page where the frame refuses."""
        out: dict = {}
        for name, session in (("frame", self.fs), ("page", self.s)):
            one: dict = {}
            try:
                heap = self.cdp.send("Runtime.getHeapUsage", session=session)
                one["heap_used"], one["heap_total"] = round(heap["usedSize"]), round(heap["totalSize"])
            except Exception as e:  # noqa: BLE001
                one["heap_error"] = f"{type(e).__name__}: {e}"[:200]
            try:
                self.cdp.send("Performance.enable", session=session)
                metrics = {m["name"]: m["value"] for m in self.cdp.send("Performance.getMetrics", session=session)["metrics"]}
                one["js_heap_used"] = round(metrics.get("JSHeapUsedSize", 0))
                one["js_heap_total"] = round(metrics.get("JSHeapTotalSize", 0))
                one["nodes"] = round(metrics.get("Nodes", 0))
                one["documents"] = round(metrics.get("Documents", 0))
                one["listeners"] = round(metrics.get("JSEventListeners", 0))
            except Exception as e:  # noqa: BLE001
                one["metrics_error"] = f"{type(e).__name__}: {e}"[:200]
            out[name] = one
        return out

    # --- geometry: the frame's place in the host page, and a view element's box in page px ---
    def frame_at(self) -> dict:
        return json.loads(self.host(
            "JSON.stringify((function(){var f=document.querySelector('iframe'),r=f.getBoundingClientRect();"
            "return {x:r.left,y:r.top,w:r.width,h:r.height,vw:innerWidth,vh:innerHeight,sy:scrollY,"
            "ph:document.documentElement.scrollHeight,pw:document.documentElement.scrollWidth,"
            "sandbox:f.getAttribute('sandbox'),allow:f.getAttribute('allow'),"
            "visibility:document.visibilityState}})())"))

    def box(self, selector: str) -> list[float] | None:
        """[left, top, right, bottom] of a view element in the view's own px."""
        return self.vjson("var n=document.querySelector(" + json.dumps(selector) + ");if(!n)return null;"
                          "var b=n.getBoundingClientRect();return [b.left,b.top,b.right,b.bottom]")

    def page_box(self, selector: str) -> list[float] | None:
        b, at = self.box(selector), self.frame_at()
        return None if b is None else [at["x"] + b[0], at["y"] + b[1], at["x"] + b[2], at["y"] + b[3]]

    def scroll_to(self, selector: str) -> None:
        """Bring a view element into the host's window (the host page scrolls, as a reader's wheel does)."""
        b, at = self.page_box(selector), self.frame_at()
        if b is None:
            return
        middle = (b[1] + b[3]) / 2
        if middle < 60 or middle > at["vh"] - 60:
            self.host(f"window.scrollBy(0, {round(middle - at['vh'] / 2)});0")
            time.sleep(0.4)

    # --- the reader's own pointer and keys, sent to the host page ---
    def mouse(self, kind: str, x: float, y: float, buttons: int) -> None:
        moving = kind == "mouseMoved"
        self.cdp.send("Input.dispatchMouseEvent", {
            "type": kind, "x": x, "y": y, "buttons": buttons,
            "button": "none" if moving and not buttons else "left", "clickCount": 0 if moving else 1}, session=self.s)

    def click(self, x: float, y: float) -> None:
        self.mouse("mouseMoved", x, y, 0)
        self.mouse("mousePressed", x, y, 1)
        self.mouse("mouseReleased", x, y, 0)

    def click_on(self, selector: str) -> bool:
        if self.box(selector) is None:
            return False
        self.scroll_to(selector)
        self.click(*self.centre(selector))
        return True

    def drag(self, a: tuple[float, float], b: tuple[float, float], steps: int = 8, release: bool = True) -> None:
        self.mouse("mouseMoved", a[0], a[1], 0)
        self.mouse("mousePressed", a[0], a[1], 1)
        for i in range(1, steps + 1):
            self.mouse("mouseMoved", a[0] + (b[0] - a[0]) * i / steps, a[1] + (b[1] - a[1]) * i / steps, 1)
            time.sleep(0.02)
        if release:
            self.mouse("mouseReleased", b[0], b[1], 0)

    def key(self, key: str, code: int, text: str | None = None, modifiers: int = 0) -> None:
        """Only for keys the view handles with preventDefault (see the module note)."""
        for kind in ("keyDown", "keyUp"):
            p = {"type": kind, "key": key, "code": key, "windowsVirtualKeyCode": code, "nativeVirtualKeyCode": code, "modifiers": modifiers}
            if text and kind == "keyDown":
                p["text"] = text
            self.cdp.send("Input.dispatchKeyEvent", p, session=self.s)

    def insert(self, text: str) -> None:
        self.cdp.send("Input.insertText", {"text": text}, session=self.s)

    def centre(self, selector: str) -> tuple[float, float]:
        b = self.page_box(selector)
        return (b[0] + b[2]) / 2, (b[1] + b[3]) / 2

    def shot(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(base64.b64decode(self.cdp.send("Page.captureScreenshot", {"format": "png"}, session=self.s)["data"]))


@contextlib.contextmanager
def chrome(w: int = 1400, h: int = 900, page_width: int | None = None):
    """A fresh headless Chrome; yields a View on its first page (not yet navigated).
    ``page_width``: lay the page out this wide from before it loads (a headless window is
    never narrower than 500 px)."""
    browser._FLAGS = ("--headless", "--disable-gpu", "--no-first-run", "--no-default-browser-check", "--disable-extensions")
    with browser.local_browser(find_browser(), w, h) as ep, CdpConnection(ep.url, ep.headers) as cdp:
        t = next(x for x in cdp.send("Target.getTargets")["targetInfos"] if x.get("type") == "page")
        s = cdp.send("Target.attachToTarget", {"targetId": t["targetId"], "flatten": True})["sessionId"]
        if page_width:
            cdp.send("Emulation.setDeviceMetricsOverride", {"width": page_width, "height": h, "deviceScaleFactor": 1, "mobile": False}, session=s)
        yield View(cdp, s)
