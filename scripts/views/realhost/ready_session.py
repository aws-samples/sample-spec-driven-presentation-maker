# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""One Kiro CLI chat of a variant (agent sdpm-realhost-<variant>);
n turns, each one show_deck of the sample deck, each launch URL probed at once by
ready_probe.py in a fresh headless Chrome.
usage: ready_session.py <series> <variant> <n> <first run number> [w h scheme]
  -> /tmp/sdpm-realhost-runs/<series>/ready-<variant>-<k>/{info.json,shot.png}

With SDPM_CALM=1 (series.py sets it; design.md 11.5): before each turn wait until the 1-minute
load average is under 8.0 (looked at every 10 s); ready_probe.py waits the same way once more
with its Chrome up, immediately before it navigates. If either does not get calm conditions
within 10 minutes the session ends with exit code 3 and the series is given up; the waits and
the load at the navigation are written to the run's info.json."""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

from kirohost import CALM_EXIT, DECK, RUNS, Kiro, wait_calm

series, variant, n, first = sys.argv[1], sys.argv[2], int(sys.argv[3]), int(sys.argv[4])
extra = sys.argv[5:]
here = Path(__file__).resolve().parent
base = RUNS / series
base.mkdir(parents=True, exist_ok=True)
calm_rule = os.environ.get("SDPM_CALM") == "1"
gave_up = False
kiro = Kiro(variant, f"ready-{variant}")
kiro.start()
try:
    for k in range(first, first + n):
        waited = 0.0
        if calm_rule:
            calm, waited, load = wait_calm()
            if not calm:
                print(f"{series} {variant}-{k}: not calm before the turn after {waited:.0f}s (load {load:.2f}); the series is given up", flush=True)
                gave_up = True
                break
        url = kiro.show_deck(DECK)
        if not url:
            print(f"{variant}-{k}: no new URL", flush=True)
            (base / f"ready-{variant}-{k}-tui-fail.txt").write_text(kiro.pane())
            continue
        time.sleep(1)
        out = base / f"ready-{variant}-{k}"
        done = subprocess.run([sys.executable, str(here / "ready_probe.py"), variant, url, str(out), *extra],
                              capture_output=True, text=True, cwd=here)
        (base / f"ready-{variant}-{k}.log").write_text(done.stdout + done.stderr)
        if done.returncode == CALM_EXIT:
            print(f"{series} {variant}-{k}: {done.stdout.strip()}; the series is given up", flush=True)
            gave_up = True
            break
        try:
            d = json.loads((out / "info.json").read_text())
            d["session_first"] = k == first
            d["calm_wait_s"] = round(waited, 1)
            d["opened_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
            (out / "info.json").write_text(json.dumps(d, indent=1), encoding="utf-8")
            print(f"{series} {variant}-{k}", "load", [round(x, 1) for x in d.get("loadavg") or []], "attached", d.get("frame_attached_ms"),
                  "ready", d.get("ready_ms"), "in-frame", d.get("frame_now_at_ready"), d.get("counts_load"), flush=True)
        except Exception as e:  # noqa: BLE001
            print(f"{variant}-{k}: {e!r}", flush=True)
    (base / f"ready-{variant}-{first}-tui.txt").write_text(kiro.pane())
finally:
    kiro.quit()
if gave_up:
    sys.exit(CALM_EXIT)
