# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""Open one Kiro CLI launch URL of the deck viewer in a fresh headless Chrome and time it.
usage: ready_probe.py <variant> <url> <outdir> [w h scheme]

READY (kirohost.READY): the first slide's drawing is in the document. current: the earlier
measurements' expression unchanged (`#stage > iframe, #stage > img` >= 1 and #stage not busy).
surface: `[data-surface="stage"] svg, [data-surface="stage"] img` >= 1 (design.md 10.3).
ready_ms is Page.navigate -> READY, polled every 50 ms.

With SDPM_CALM=1 (series.py sets it; design.md 11.5): with Chrome up and the page prepared,
wait until the 1-minute load average is under 8.0 (looked at every 10 s) and navigate on that
very reading (View.open), so the load written to info.json is the one the rule was checked on. Not calm within 10 minutes: exit
code 3 with nothing measured, and the series is given up.
"""
import json
import os
import sys
import time
from pathlib import Path

from kirohost import CALM_EXIT, READY, STAGE, chrome, counts

variant, url, out = sys.argv[1], sys.argv[2], Path(sys.argv[3])
w, h = (int(sys.argv[4]), int(sys.argv[5])) if len(sys.argv) > 5 else (1400, 900)
scheme = sys.argv[6] if len(sys.argv) > 6 else "dark"
out.mkdir(parents=True, exist_ok=True)
PERF = r"""JSON.stringify((function(){
  var n=performance.getEntriesByType('navigation')[0]||{};
  var marks={}; performance.getEntriesByType('mark').forEach(function(m){marks[m.name]=Math.round(m.startTime)});
  var q=function(s){return document.querySelectorAll(s).length};
  var tab=document.querySelector('[role=tab][aria-selected=true]');
  var root=document.querySelector('[data-surface="root"]');
  return {dcl:Math.round(n.domContentLoadedEventEnd||0), load:Math.round(n.loadEventEnd||0), marks:marks,
          decodedBodySize:n.decodedBodySize, encodedBodySize:n.encodedBodySize, transferSize:n.transferSize,
          tab:tab?(tab.dataset.tab||tab.textContent.trim()):null,
          stage_current:q('#stage > iframe, #stage > img'), stage_surface:q(__STAGE__),
          state:root?root.dataset.state||null:null,
          lang:document.documentElement.lang, theme:document.documentElement.dataset.theme||null,
          rootFont:getComputedStyle(document.documentElement).fontSize,
          innerWidth:innerWidth, innerHeight:innerHeight, nodes:document.getElementsByTagName('*').length};
})())""".replace("__STAGE__", json.dumps(STAGE))
info: dict = {"variant": variant, "size": [w, h], "scheme": scheme, "ready_ms": None}
with chrome(w, h) as v:
    try:
        v.open(url, scheme, calm=os.environ.get("SDPM_CALM") == "1")
    except TimeoutError as e:
        info["gave_up"] = str(e)
        (out / "gave-up.json").write_text(json.dumps(info, indent=1))
        print(info["gave_up"])
        sys.exit(CALM_EXIT)
    info["calm_wait_open_s"] = v.calm_wait_s
    info["loadavg"] = v.load_before
    while time.monotonic() - v.start < 30:
        if v.attach():
            try:
                if v.view(READY[variant]):
                    info["ready_ms"] = round((time.monotonic() - v.start) * 1000)
                    info["frame_now_at_ready"] = round(v.view("performance.now()"))
                    break
            except Exception:  # noqa: BLE001
                pass
        time.sleep(0.05)
    info["frame_attached_ms"] = v.attached_ms
    time.sleep(3)
    if v.fs is None:
        info["page_text"] = (v.host("document.body.innerText") or "")[:300]
        (out / "info.json").write_text(json.dumps(info, indent=1))
        sys.exit("no view frame")
    msgs = v.messages()
    info["console_load"] = msgs
    info["counts_load"] = counts(msgs)
    info["memory"] = v.memory()
    info["frame_perf"] = json.loads(v.view(PERF))
    info["frame"] = v.frame_at()
    info["loadavg_after"] = list(os.getloadavg())
    v.shot(out / "shot.png")
(out / "info.json").write_text(json.dumps(info, indent=1, default=str), encoding="utf-8")
print(json.dumps({k: info.get(k) for k in ("loadavg", "frame_attached_ms", "ready_ms", "frame_now_at_ready", "counts_load")}),
      json.dumps({k: info["frame_perf"][k] for k in ("dcl", "load", "marks", "decodedBodySize", "state")}),
      json.dumps(info["memory"]))
