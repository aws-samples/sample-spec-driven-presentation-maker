# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0
"""The real-host measurement (design.md 11.5, 11.6): collect what series.py wrote under
/tmp/sdpm-realhost-runs and judge the +100 ms gate by the rule fixed before measuring.
usage: summary.py <out dir> <series> [<series> …]
  -> <out dir>/summary.json, <out dir>/summary.txt, <out dir>/series/<series>/<run>.json
     (each run's info.json; the screenshots stay in /tmp)

A series counts when it is complete (7 runs of each variant, every one opened with the
1-minute load average under 8.0, every one reached READY). Rule (11.6), for the generated
view (surface) against the hand-written view before the switch (current):
  main value  median of all runs of the counted series (surface) - the same (current)
  met         main value <= +100 ms AND at least 4 of 5 counted series have
              median(surface) - median(current) <= +100 ms
  not settled fewer than 5 counted series
"""
import json
import statistics as st
import sys
from pathlib import Path

R = Path("/tmp/sdpm-realhost-runs")  # nosec B108 - fixed local measuring path; CI never runs it
GATE_MS = 100
NEEDED = 5
CALM_LOAD = 8.0
VARIANTS = ("current", "surface")
COMPARED = ("surface",)
COUNTS = ("csp_violations", "other_issues", "console_errors", "console_warnings", "exceptions", "console_other")


def med(values):
    values = [v for v in values if v is not None]
    return st.median(values) if values else None


def row_of(runs: list[dict]) -> dict:
    ready = [r["ready_ms"] for r in runs]
    later = [r["ready_ms"] for r in runs if not r.get("session_first")]
    load1 = [round(r["loadavg"][0], 2) for r in runs]
    row = {
        "n": len(runs), "runs": [r["run"] for r in runs], "session_first_runs": [r["run"] for r in runs if r.get("session_first")],
        "opened_at": [r.get("opened_at") for r in runs],
        "ready_ms": ready, "ready_median": med(ready), "ready_min": min(v for v in ready if v is not None), "ready_max": max(v for v in ready if v is not None),
        "ready_missing": sum(1 for v in ready if v is None),
        "ready_median_without_session_first": med(later),
        "frame_attached_ms": [r["frame_attached_ms"] for r in runs], "attached_median": med([r["frame_attached_ms"] for r in runs]),
        "frame_now_at_ready": [r.get("frame_now_at_ready") for r in runs], "frame_now_median": med([r.get("frame_now_at_ready") for r in runs]),
        "decodedBodySize": runs[0]["frame_perf"]["decodedBodySize"],
        "loadavg_1min": load1, "loadavg_1min_median": med(load1), "loadavg_1min_range": [min(load1), max(load1)],
        "calm_wait_s": [r.get("calm_wait_s") for r in runs], "calm_wait_open_s": [r.get("calm_wait_open_s") for r in runs],
        "load_counts": {k: sum(r["counts_load"][k] for r in runs) for k in COUNTS},
        "memory_frame_heap_used": [r["memory"]["frame"].get("heap_used") for r in runs],
        "memory_frame_heap_used_median": med([r["memory"]["frame"].get("heap_used") for r in runs]),
        "memory_frame_nodes_median": med([r["memory"]["frame"].get("nodes") for r in runs]),
        "frame_height": sorted({r["frame"]["h"] for r in runs}), "sandbox": runs[0]["frame"]["sandbox"],
        "tab": runs[0]["frame_perf"]["tab"], "lang": runs[0]["frame_perf"]["lang"],
        "state": runs[0]["frame_perf"].get("state"),
    }
    return row


out_dir = Path(sys.argv[1])
names = sys.argv[2:]
out: dict = {
    "host": "Kiro CLI, fresh headless Chrome per launch URL, 1400x900, prefers-color-scheme dark, deck /tmp/sdpm-shots/decks/route53-restore (7 slides)",
    "ready_expression": {
        "current": "#stage > iframe, #stage > img >= 1 and #stage not busy",
        "surface": '[data-surface="stage"] svg, [data-surface="stage"] img >= 1 (the first slide\'s drawing is in the document)',
        "clock": "Page.navigate -> READY, 50 ms polling",
    },
    "rule": {
        "gate_ms": GATE_MS, "series_needed": NEEDED, "calm": f"every run opened with the 1-minute load average under {CALM_LOAD}",
        "met": f"pooled median delta <= +{GATE_MS} ms and at least {NEEDED - 1} of {NEEDED} counted series with a median delta <= +{GATE_MS} ms",
    },
    "series_order": names, "series": {},
}
for name in names:
    series: dict = {}
    every: list[float] = []
    for v in VARIANTS:
        runs = []
        for d in sorted((R / name).glob(f"ready-{v}-[0-9]*/info.json"), key=lambda p: int(p.parent.name.rsplit("-", 1)[1])):
            run = json.loads(d.read_text())
            run["run"] = int(d.parent.name.rsplit("-", 1)[1])
            (out_dir / "series" / name).mkdir(parents=True, exist_ok=True)
            (out_dir / "series" / name / f"{d.parent.name}.json").write_text(d.read_text(), encoding="utf-8")
            if "frame_perf" in run:
                runs.append(run)
            else:
                series.setdefault("failed_runs", []).append({"variant": v, "run": run["run"], "why": run.get("page_text", "no view frame")})
        if runs:
            series[v] = row_of(runs)
            every += series[v]["loadavg_1min"]
    meta = R / name / "series.json"
    if meta.exists():
        series["meta"] = json.loads(meta.read_text())
    log = R / f"series-{name}.log"
    if log.exists():
        (out_dir / "series" / name).mkdir(parents=True, exist_ok=True)
        (out_dir / "series" / name / "series.log").write_text(log.read_text(), encoding="utf-8")
    series["loadavg_1min_median"] = med(every)
    series["loadavg_1min_range"] = [min(every), max(every)] if every else None
    why = []
    for v in VARIANTS:
        row = series.get(v)
        if not row or row["n"] != 7:
            why.append(f"{v}: {row['n'] if row else 0} of 7 runs")
        elif row["ready_missing"]:
            why.append(f"{v}: {row['ready_missing']} runs without READY")
    if every and max(every) >= CALM_LOAD:
        why.append(f"a run was opened at load {max(every)}")
    if (series.get("meta") or {}).get("gave_up"):
        why.append("given up: " + series["meta"]["gave_up"])
    series["counted"] = not why
    series["not_counted_because"] = why
    current = series.get("current")
    for v in COMPARED:
        if v not in series or not current:
            continue
        delta = series[v]["ready_median"] - current["ready_median"]
        series[f"delta_{v}"] = {
            "delta_ms": delta, "within_gate": delta <= GATE_MS,
            "delta_without_session_first_ms": series[v]["ready_median_without_session_first"] - current["ready_median_without_session_first"],
            # For reading the gate: the view's own clock (the frame's navigation start -> READY) and the
            # host's part (Page.navigate -> the frame exists), which does not depend on the view.
            "in_frame_delta_ms": series[v]["frame_now_median"] - current["frame_now_median"],
            "frame_attached_delta_ms": series[v]["attached_median"] - current["attached_median"],
            "median_ms": series[v]["ready_median"], "current_median_ms": current["ready_median"],
        }
    out["series"][name] = series

counted = [n for n in names if out["series"][n]["counted"]]
pooled: dict = {"series": counted}
for v in VARIANTS:
    rows = [out["series"][n][v] for n in counted]
    ready = [x for row in rows for x in row["ready_ms"]]
    later = [x for row in rows for x, k in zip(row["ready_ms"], row["runs"]) if k not in row["session_first_runs"]]
    inner = [x for row in rows for x in row["frame_now_at_ready"] if x is not None]
    attached = [x for row in rows for x in row["frame_attached_ms"] if x is not None]
    heap = [x for row in rows for x in row["memory_frame_heap_used"] if x is not None]
    load = [x for row in rows for x in row["loadavg_1min"]]
    if ready:
        pooled[v] = {
            "n": len(ready), "ready_median": med(ready), "ready_min": min(ready), "ready_max": max(ready),
            "ready_median_without_session_first": med(later), "frame_now_median": med(inner), "attached_median": med(attached),
            "heap_used_median": med(heap), "loadavg_1min_median": med(load), "loadavg_1min_range": [min(load), max(load)],
            "load_counts": {k: sum(row["load_counts"][k] for row in rows) for k in COUNTS},
        }
for v in COMPARED:
    if v in pooled and "current" in pooled:
        pooled[v]["delta_ms"] = pooled[v]["ready_median"] - pooled["current"]["ready_median"]
        pooled[v]["delta_without_session_first_ms"] = pooled[v]["ready_median_without_session_first"] - pooled["current"]["ready_median_without_session_first"]
        pooled[v]["in_frame_delta_ms"] = pooled[v]["frame_now_median"] - pooled["current"]["frame_now_median"]
        pooled[v]["frame_attached_delta_ms"] = pooled[v]["attached_median"] - pooled["current"]["attached_median"]
out["pooled"] = pooled

out["verdict"] = {}
for v in COMPARED:
    deltas = {n: out["series"][n][f"delta_{v}"]["delta_ms"] for n in counted}
    within = sum(1 for d in deltas.values() if d <= GATE_MS)
    main = pooled.get(v, {}).get("delta_ms")
    if len(counted) < NEEDED:
        verdict = "not settled"
    else:
        verdict = "met" if main <= GATE_MS and within >= NEEDED - 1 else "missed"
    out["verdict"][v] = {"verdict": verdict, "main_value_ms": main, "series_counted": len(counted), "series_within_gate": within, "series_deltas_ms": deltas}

out_dir.mkdir(parents=True, exist_ok=True)
(out_dir / "summary.json").write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")

lines = []
for name in names:
    s = out["series"][name]
    meta = s.get("meta") or {}
    lines.append(f"== {name}: {meta.get('started')} - {meta.get('ended')} load 1-min median {s['loadavg_1min_median']} {s['loadavg_1min_range']}"
                 f" {'counted' if s['counted'] else 'NOT COUNTED: ' + '; '.join(s['not_counted_because'])}")
    for v in VARIANTS:
        if v not in s:
            continue
        row = s[v]
        lines.append(f"  {v:11} n {row['n']} ready {row['ready_median']} {row['ready_ms']} | w/o first {row['ready_median_without_session_first']}"
                     f" | attached {row['attached_median']} in-frame {row['frame_now_median']}"
                     f" | heap {row['memory_frame_heap_used_median']} | load {row['loadavg_1min']} | {row['load_counts']}")
    for v in COMPARED:
        if f"delta_{v}" in s:
            lines.append(f"  delta {v}: {s[f'delta_{v}']}")
    for f in s.get("failed_runs", []):
        lines.append(f"  FAILED {f}")
lines.append("pooled: " + json.dumps(pooled))
lines.append("verdict: " + json.dumps(out["verdict"]))
(out_dir / "summary.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
print("\n".join(lines))
