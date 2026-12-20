# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""One series of the real-host measurement (design.md 11.5, 11.6): 7 runs of each variant, each
variant with two session-first turns: current 1-4, surface 1-4, then surface 5-7, current 5-7. Every run waits for calm conditions (ready_session.py with SDPM_CALM=1: 1-minute
load average under 8.0); when one does not get them in 10 minutes the series is given up and
series.json says so.
usage: series.py <series name>   -> /tmp/sdpm-realhost-runs/<series name>/"""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

from kirohost import CALM_EXIT, CALM_LOAD, RUNS

name = sys.argv[1]
here = Path(__file__).resolve().parent
base = RUNS / name
base.mkdir(parents=True, exist_ok=True)
ORDER = (("current", 4, 1), ("surface", 4, 1), ("surface", 3, 5), ("current", 3, 5))
meta = {"series": name, "started": time.strftime("%Y-%m-%dT%H:%M:%S"), "loadavg_start": list(os.getloadavg()),
        "calm_rule": f"each run opened with the 1-minute load average under {CALM_LOAD}",
        "order": [f"{v} {first}-{first + n - 1}" for v, n, first in ORDER], "gave_up": None}
env = {**os.environ, "SDPM_CALM": "1"}
for variant, n, first in ORDER:
    done = subprocess.run([sys.executable, str(here / "ready_session.py"), name, variant, str(n), str(first)], cwd=here, check=False, env=env)
    if done.returncode == CALM_EXIT:
        meta["gave_up"] = f"{variant} {first}-{first + n - 1}: no calm conditions within 10 minutes"
        break
meta["ended"] = time.strftime("%Y-%m-%dT%H:%M:%S")
meta["loadavg_end"] = list(os.getloadavg())
(base / "series.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
print("done" if not meta["gave_up"] else "GAVE UP", name, meta["loadavg_start"], meta["loadavg_end"], meta["gave_up"] or "", flush=True)
