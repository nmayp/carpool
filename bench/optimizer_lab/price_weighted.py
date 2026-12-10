"""Price-weighted cost per accepted task for saved live runs, cache reads included.

The goal metric U (input + cache write + output) leaves cache reads out. Independent tests of coding-agent token-saving
tools report billed cost, where cache reads are priced (a tenth of input on most Anthropic models, a twentieth on Claude
Opus 5.5 and Sonnet 5.5, the model the live tests ran on). This module
re-scores saved live results with relative weights, so the two can be compared on the same basis. Weights are ratios to
base input price and are inputs, not facts this module checks.

Units and the bootstrap are the gate's (`live_pilot._units_compare`): whole sessions for batched runs, runs within task
for one-task runs. One-task rows do not keep input apart from cache write; their U minus output is priced as cache write
(input is a few tokens per call)."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from bench.optimizer_lab import live_pilot as lp

WEIGHTS = {"input": 1.0, "cache_write": 1.25, "cache_read": 0.1, "output": 5.0}
# Claude Opus 5.5 list prices per million tokens: $4 input, $5 5-minute cache write, $0.20 cache read, $20 output
# (platform.claude.com/docs/en/about-claude/pricing, read 2026-12-10).
OPUS_5_5 = WEIGHTS | {"cache_read": 0.05}


def cost(row, w=WEIGHTS):
    """Weighted cost of one usage row, in units of one base input token."""
    if "cache_write" in row:
        return (w["input"] * row["input"] + w["cache_write"] * row["cache_write"] + w["cache_read"] * row["cache_read"]
                + w["output"] * row["output"])
    return w["cache_write"] * (row["U"] - row["output"]) + w["cache_read"] * row["cache_read"] + w["output"] * row["output"]


def one_task_units(result, arm, w=WEIGHTS):
    return [{"U": cost(r, w), "accepted": {r["task"]: [r["accepted"]]}, "stratum": r["task"]}
            for r in result["per_run"] if r["arm"] == arm]


def batched_units(result, launches, arm, w=WEIGHTS):
    """`launches`: {session: launch-turn usage row}. A session's cost is its launch turn plus its tasks."""
    units = {}
    for r in result["per_task_run"]:
        if r["arm"] != arm:
            continue
        u = units.setdefault(r["session"], {"U": cost(launches[r["session"]], w), "accepted": {}, "stratum": arm})
        u["U"] += cost(r, w)
        u["accepted"].setdefault(r["task"], []).append(r["accepted"])
    return list(units.values())


def read_share(rows, w=WEIGHTS):
    """Share of weighted cost that is cache reads."""
    total = sum(cost(r, w) for r in rows)
    return round(w["cache_read"] * sum(r["cache_read"] for r in rows) / total, 4) if total else None


def compare(base, other, boot=4000, seed=0):
    c = lp._units_compare(base, other, boot, seed)
    return {"saving": c["saving"], "saving_lower_90": c["saving_lower_90"], "regressions": c["regressions"]}


def launches_from_transcripts(runs, root: Path):
    """Launch-turn usage per session, re-read from saved transcripts (aggregates only)."""
    out = {}
    for r in runs:
        seg = lp.segments(r["transcript"], [(t, str(root / lp.folder(t, r["session"]))) for t in r["tasks"]], launch=True)
        out[r["session"]] = seg["launch"]
    return out


def report(one_task, batched=None, launches=None, batched_baseline=None, weights=None):
    """`one_task`: {name: session_report result}. `batched`: a multi_session_report result, with `launches` and the
    one-task result it is compared against (`batched_baseline`)."""
    weights = weights or {"base": WEIGHTS}
    out = {"label": "re-scoring of saved live measurements (Claude Code subagents); weights are assumed price ratios",
           "weights": weights, "one_task": {}, "batched": {}}
    for name, res in one_task.items():
        rows = {a: [r for r in res["per_run"] if r["arm"] == a] for a in ("default", "low")}
        out["one_task"][name] = {
            "read_share": {a: read_share(rows[a]) for a in rows},
            **{k: compare(one_task_units(res, "default", w), one_task_units(res, "low", w)) for k, w in weights.items()}}
    if batched:
        base_rows = [r for r in batched_baseline["per_run"] if r["arm"] == "default"]
        out["batched"] = {
            "launch_usage": launches,
            "read_share": {a: read_share([r for r in batched["per_task_run"] if r["arm"] == a]
                                         + [launches[s] for s in {r["session"] for r in batched["per_task_run"]
                                                                  if r["arm"] == a}]) for a in ("default", "low")},
            "one_task_default_read_share": read_share(base_rows)}
        for k, w in weights.items():
            base = one_task_units(batched_baseline, "default", w)
            out["batched"][k] = {"low_vs_one_task_default": compare(base, batched_units(batched, launches, "low", w)),
                                 "default_vs_one_task_default": compare(base, batched_units(batched, launches, "default", w)),
                                 "low_vs_default": compare(batched_units(batched, launches, "default", w),
                                                           batched_units(batched, launches, "low", w))}
    return out


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--one-task", nargs="+", type=Path, required=True, help="session-report results (one task per session)")
    p.add_argument("--batched", type=Path, help="multi-session-report result")
    p.add_argument("--batched-baseline", type=Path, help="one-task result the batched run is compared against")
    p.add_argument("--runs", type=Path, help="batched runs file with transcripts, to re-read launch turns")
    p.add_argument("--root", type=Path, help="workspace root of the batched runs")
    p.add_argument("--out", type=Path)
    a = p.parse_args()
    weights = {"base": WEIGHTS, "write_1h": WEIGHTS | {"cache_write": 2.0}, "output_4": WEIGHTS | {"output": 4.0},
               "opus_5_5": OPUS_5_5}
    one = {f.stem: json.loads(f.read_text()) for f in a.one_task}
    launches = launches_from_transcripts(json.loads(a.runs.read_text()), a.root) if a.batched else None
    res = report(one, json.loads(a.batched.read_text()) if a.batched else None, launches,
                 json.loads(a.batched_baseline.read_text()) if a.batched_baseline else None, weights)
    if a.out:
        a.out.write_text(json.dumps(res, indent=1) + "\n")
    print(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()
