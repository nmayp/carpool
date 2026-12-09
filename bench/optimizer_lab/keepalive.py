"""Replay of a keep-alive policy: while idle, re-send the previous request with max_tokens 0 shortly before its cache entry
expires, and stop after K = floor(w / r) pings (ski rental), so a gap that outlasts the pings costs at most about twice the
miss it tried to avoid.

Replay estimate on saved traces: for each gap longer than the lifetime of the previous call's cache writes, the rewrite
actually paid at the next call is counted as avoided when the pings needed fit in K. Pings bill cache reads only (no
uncached input, no output); their read tokens and a price-weighted net are reported separately. The requests the model
answers are unchanged, so the model's inputs and outputs are not affected. Only aggregates are written.

    python -m bench.optimizer_lab.keepalive TRANSCRIPT [TRANSCRIPT ...] --out results/keepalive-x.json
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

try:
    from . import cache_breaks as cb
    from . import session_tokens as st
except ImportError:  # run as a script
    import cache_breaks as cb
    import session_tokens as st

READ_MULTIPLIERS = {"generic_0.1": 0.1, "opus_sonnet_5.5_0.05": 0.05, "fable_5.2_0.025": 0.025}
OUTPUT_MULTIPLIER = 5.0
MARGIN_SECONDS = 60


def write_kind(usage):
    breakdown = usage.get("cache_creation") or {}
    if breakdown.get("ephemeral_1h_input_tokens"):
        return 3600, 2.0
    if breakdown.get("ephemeral_5m_input_tokens") or usage.get("cache_creation_input_tokens"):
        return 300, 1.25
    return None


def call_cost(usage, read_multiplier):
    breakdown = usage.get("cache_creation") or {}
    one_hour = breakdown.get("ephemeral_1h_input_tokens", 0)
    five_min = usage.get("cache_creation_input_tokens", 0) - one_hour
    return (usage.get("input_tokens", 0) + 2.0 * one_hour + 1.25 * max(0, five_min)
            + read_multiplier * usage.get("cache_read_input_tokens", 0) + OUTPUT_MULTIPLIER * usage.get("output_tokens", 0))


def session(path):
    calls = cb.load(path)
    rows, _, _ = st.analyse(calls)
    uncached = sum(r["fresh"] + r["written"] + r["out"] for r in rows)
    out = {"uncached": uncached, "gaps_over_lifetime": 0, "misses_after_such_gaps": 0, "gap_hours": [],
           "by_read": {name: {"avoided_events": 0, "avoided_rewrite": 0, "pings": 0, "ping_read_tokens": 0,
                              "baseline_cost": 0.0, "cost_change": 0.0} for name in READ_MULTIPLIERS}}
    for name, r in READ_MULTIPLIERS.items():
        out["by_read"][name]["baseline_cost"] = sum(call_cost(c["usage"], r) for c in calls)
    lifetime, write_multiplier = 3600, 2.0
    for i in range(1, len(calls)):
        kind = write_kind(calls[i - 1]["usage"])
        if kind:
            lifetime, write_multiplier = kind
        if rows[i]["reset"]:
            continue
        before, now = calls[i - 1]["time"], calls[i]["time"]
        if not before or not now:
            continue
        gap = (now - before).total_seconds()
        if gap <= lifetime:
            continue
        out["gaps_over_lifetime"] += 1
        out["gap_hours"].append(gap / 3600)
        rewrite = rows[i]["rewrite"]
        out["misses_after_such_gaps"] += rewrite > 0
        needed = math.ceil(gap / (lifetime - MARGIN_SECONDS)) - 1
        context = rows[i - 1]["total"]
        for name, r in READ_MULTIPLIERS.items():
            entry = out["by_read"][name]
            cap = math.floor(write_multiplier / r)
            pings = min(needed, cap)
            entry["pings"] += pings
            entry["ping_read_tokens"] += pings * context
            entry["cost_change"] += pings * context * r
            if needed <= cap and rewrite > 0:
                entry["avoided_events"] += 1
                entry["avoided_rewrite"] += rewrite
                entry["cost_change"] -= rewrite * (write_multiplier - r)
    return out


def pool(sessions):
    total = sum(s["uncached"] for s in sessions) or 1
    hours = sorted(h for s in sessions for h in s["gap_hours"])
    report = {"sessions": len(sessions), "uncached_total": total,
              "gaps_over_lifetime": sum(s["gaps_over_lifetime"] for s in sessions),
              "misses_after_such_gaps": sum(s["misses_after_such_gaps"] for s in sessions),
              "gap_hours_quartiles": [round(hours[int(q * (len(hours) - 1))], 2) for q in (0, 0.25, 0.5, 0.75, 1)] if hours else None,
              "by_read_multiplier": {}}
    for name in READ_MULTIPLIERS:
        entries = [s["by_read"][name] for s in sessions]
        avoided = sum(e["avoided_rewrite"] for e in entries)
        baseline = sum(e["baseline_cost"] for e in entries) or 1
        report["by_read_multiplier"][name] = {
            "avoided_events": sum(e["avoided_events"] for e in entries),
            "avoided_rewrite_tokens": avoided,
            "u_saved_share": round(avoided / total, 4),
            "pings": sum(e["pings"] for e in entries),
            "ping_read_tokens": sum(e["ping_read_tokens"] for e in entries),
            "price_weighted_saving_share": round(-sum(e["cost_change"] for e in entries) / baseline, 4)}
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("transcripts", nargs="+")
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    result = pool([session(p) for p in args.transcripts])
    Path(args.out).write_text(json.dumps(result, indent=1) + "\n")
    print(json.dumps(result, indent=1))


if __name__ == "__main__":
    main()
