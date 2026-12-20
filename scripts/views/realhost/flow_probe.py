# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""The comment and outline flows of the generated deck viewer on Kiro CLI's real page
(design.md 10.4), at 1400 px, against a copy of the sample deck (COPY): the comment tool on,
a frame dragged on the slide, its words, Enter, a note in the tray and "Request changes" (the
new reviews/<id>.json and the line Kiro's input shows are the evidence); then one claim edited
on its outline row and "Send changes" (specs/outline.md changes, and Kiro's input shows the
line). Each message waiting in Kiro's input is dropped with Backspace in the tmux pane, so no
agent turn starts.

Selectors are the DOM contract of design.md 10.3 (tests/deck_surface_dom.py); a button is found
by its role and name. Keys sent through CDP are only the ones the surface takes (Enter in the
comment card, Enter on an outline row and in its field); text goes through Input.insertText.

usage: flow_probe.py   -> /tmp/sdpm-realhost-runs/flow/result.json (needs the agent
sdpm-realhost-surface of README.md)
"""
import hashlib
import json
import shutil
import sys
import time
from pathlib import Path

from kirohost import DECK, DECKS, READY, RUNS, Kiro, chrome, counts

OUT = RUNS / "flow"
OUT.mkdir(parents=True, exist_ok=True)
COPY = Path(f"{DECKS}/realhost-flow-check")
VARIANT = "surface"
ENTER = 13
PENDING = "Enter sends it"
# design.md 10.3 (tests/deck_surface_dom.py)
ROOT = '[data-surface="root"]'
STAGE = '[data-surface="stage"]'
CARD = '[data-surface="card"]'
TRAY = '[data-surface="tray"]'
OUTLINE_PANEL = '[data-surface="panel"][data-tab="outline"]'
OUTLINE_TAB = '[data-surface="tab"][data-tab="outline"]'
ROW = '[data-surface="outline-row"]'
PROBE = '[data-probe="target"]'


def mark(v, name: str, scope: str = ROOT, among: str = "button") -> bool:
    """Mark (data-probe) the first of ``among`` in ``scope`` whose name starts with ``name``."""
    return v.vjson(
        "document.querySelectorAll('[data-probe]').forEach(function(n){n.removeAttribute('data-probe')});"
        f"var s=document.querySelector({json.dumps(scope)});if(!s)return false;"
        f"var b=Array.prototype.find.call(s.querySelectorAll({json.dumps(among)}),function(n){{"
        f"return (n.getAttribute('aria-label')||n.textContent).trim().indexOf({json.dumps(name)})===0}});"
        "if(!b||b.disabled)return false;b.setAttribute('data-probe','target');return true")


def press(v, name: str, scope: str = ROOT, among: str = "button") -> bool:
    return mark(v, name, scope, among) and v.click_on(PROBE)


def pending(kiro: Kiro) -> list[str]:
    """The lines of Kiro's input area that speak of a message waiting for Enter."""
    tail = kiro.pane().rstrip().splitlines()[-14:]
    return [line.rstrip() for line in tail if "from the show_deck view" in line or PENDING in line]


def wait_pending(kiro: Kiro, seconds: float = 25) -> list[str]:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        lines = pending(kiro)
        if any(PENDING in line for line in lines):
            return lines
        time.sleep(0.5)
    return pending(kiro)


def drop(kiro: Kiro) -> dict:
    """Backspace in the pane drops the pending message (no agent turn starts)."""
    for _ in range(2):
        if not pending(kiro):
            break
        kiro.keys("BSpace")
        time.sleep(1.2)
    left = pending(kiro)
    return {"dropped": not left, "left": left}


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:16]


if COPY.exists():
    shutil.rmtree(COPY)
shutil.copytree(DECK, COPY)
res: dict = {"deck": str(COPY), "variant": VARIANT}
reviews = COPY / "reviews"
before_files = sorted(p.name for p in reviews.glob("*.json")) if reviews.exists() else []
outline_before = sha(COPY / "specs/outline.md")
kiro = Kiro(VARIANT, "flow-surface")
kiro.start()
try:
    url = kiro.show_deck(str(COPY))
    if not url:
        (OUT / "tui-fail.txt").write_text(kiro.pane())
        raise RuntimeError("no launch URL")
    time.sleep(2)
    with chrome(1400, 900) as v:
        v.open(url)
        res["loadavg"] = v.load_before
        assert v.wait_frame(), "no view frame"
        assert v.until(READY[VARIANT], 30), "no slide was drawn"
        time.sleep(2)
        res["load"] = counts(v.messages())

        # --- comment: tool on, drag a frame, write, save, a note, send ---
        assert press(v, "Comment", among="button[aria-pressed]"), "no comment tool"
        time.sleep(0.5)
        left, top, right, bottom = v.page_box(STAGE)
        w, h = right - left, bottom - top
        v.drag((left + w * 0.2, top + h * 0.3), (left + w * 0.45, top + h * 0.6))
        assert v.until(f"!!document.querySelector({json.dumps(CARD + ' textarea')})", 5), "no comment card"
        res["focus_in_card"] = v.until("!!document.activeElement&&document.activeElement.tagName==='TEXTAREA'", 3)
        v.insert("実機のコメント: make this larger")
        time.sleep(0.3)
        v.key("Enter", ENTER)
        time.sleep(0.6)
        assert mark(v, "Note for the whole request", scope=TRAY, among="textarea"), "no note field in the tray"
        v.click_on(PROBE)
        time.sleep(0.3)
        v.insert("flow probe: please do not change anything")
        time.sleep(0.3)
        assert press(v, "Request changes", scope=TRAY), "no Request changes"
        sent_file = None
        for _ in range(60):
            time.sleep(0.5)
            new = sorted(p for p in reviews.glob("*.json") if p.name not in before_files) if reviews.exists() else []
            if new:
                sent_file = new[-1]
                break
        lines = wait_pending(kiro)
        (OUT / "tui-comment.txt").write_text(kiro.pane())
        time.sleep(0.5)
        res["comment"] = {
            "review_file": str(sent_file) if sent_file else None,
            "review": json.loads(sent_file.read_text()) if sent_file else None,
            "kiro_input_lines": lines,
            "id_in_kiro_input": bool(sent_file and any(sent_file.stem in line for line in lines)),
            "tray": v.view(f"(document.querySelector({json.dumps(TRAY)})||{{}}).textContent||null"),
        }
        res["comment"]["backspace"] = drop(kiro)
        res["console_comment"] = counts(v.messages())

        # --- outline: one claim edited on its row, sent ---
        v.host("window.scrollTo(0,0);0")
        time.sleep(0.4)
        assert v.click_on(OUTLINE_TAB), "no Outline tab"
        assert v.until(f"!!document.querySelector({json.dumps(OUTLINE_PANEL + ' ' + ROW)})", 10), "no outline rows"
        time.sleep(0.8)
        slug = v.view(f"document.querySelector({json.dumps(ROW)}).dataset.slug")
        row_button = f'{ROW}[data-slug="{slug}"] button'
        v.click_on(row_button)
        time.sleep(0.4)
        v.key("Enter", ENTER)
        caret = v.until("!!document.activeElement&&document.activeElement.tagName==='TEXTAREA'", 5)
        v.view("(function(){var f=document.activeElement;if(f&&f.setSelectionRange)f.setSelectionRange(f.value.length,f.value.length);return 0})()")
        v.insert(" EDITED-IN-VIEW")
        time.sleep(0.3)
        v.key("Enter", ENTER)
        time.sleep(0.6)
        assert press(v, "Send changes", scope=OUTLINE_PANEL), "no Send changes"
        changed = False
        for _ in range(40):
            time.sleep(0.5)
            if sha(COPY / "specs/outline.md") != outline_before:
                changed = True
                break
        lines = wait_pending(kiro)
        (OUT / "tui-outline.txt").write_text(kiro.pane())
        res["outline"] = {
            "slug": slug, "caret_in_field": caret, "outline_md_changed": changed,
            "edited_line_written": "EDITED-IN-VIEW" in (COPY / "specs/outline.md").read_text(encoding="utf-8"),
            "kiro_input_lines": lines, "message_waits_in_kiro": any(PENDING in line for line in lines),
        }
        res["outline"]["backspace"] = drop(kiro)
        seen = v.messages()
        res["console_end"] = counts(seen)
        res["issues"] = [m for m in seen if "issue" in m][:10]
        res["memory_after_flow"] = v.memory()["frame"]
    (OUT / "tui-end.txt").write_text(kiro.pane())
except Exception as e:  # noqa: BLE001 - what breaks is the result
    res["error"] = f"{type(e).__name__}: {e}"[:600]
    (OUT / "tui-error.txt").write_text(kiro.pane())
finally:
    if pending(kiro):
        drop(kiro)
    res["pending_at_quit"] = pending(kiro)
    kiro.quit()
    (OUT / "result.json").write_text(json.dumps(res, indent=1, ensure_ascii=False, default=str), encoding="utf-8")
print(json.dumps({k: res.get(k) for k in ("error", "focus_in_card", "comment", "outline", "load", "console_end", "pending_at_quit")},
                 ensure_ascii=False, default=str)[:4000], flush=True)
sys.exit(1 if res.get("error") else 0)
