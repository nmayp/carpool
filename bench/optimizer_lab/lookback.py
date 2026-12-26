"""Do misses follow calls that appended more than 20 positions (the cache's lookback window)?

Positions appended before call i: the previous call's assistant blocks (a run of tool_use blocks counts as one) plus the
user-side blocks that followed it (a run of tool_result blocks counts as one, each text block one, and, in the "with
attachments" count, each attachment that renders into the prompt one). Misses are rewrites as in session_tokens; idle
expiries (class T of cache_breaks) are excluded. Only aggregates are written.

    python -m bench.optimizer_lab.lookback TRANSCRIPT [TRANSCRIPT ...] --out results/lookback-x.json
"""
from __future__ import annotations

import argparse
import json
from collections import defaultdict
from pathlib import Path

try:
    from . import cache_breaks as cb
    from . import session_tokens as st
except ImportError:  # run as a script
    import cache_breaks as cb
    import session_tokens as st

BINS = ((0, 10), (11, 20), (21, 30), (31, 10**9))
WINDOW = 20


def positions(call, with_attachments=True):
    count, previous = 0, None
    for block in call["blocks"]:
        kind = block.get("type")
        if kind == "tool_use" and previous == "tool_use":
            continue
        count += 1
        previous = kind
    previous = None
    for block in call["after"]:
        kind = block.get("type")
        if kind == "tool_result":
            if previous != "tool_result":
                count += 1
        elif kind == "attachment":
            if with_attachments and block.get("kind") in st.PROMPT_ATTACHMENTS:
                count += 1
        else:
            count += 1
        previous = kind
    return count


def session(path):
    calls = st.load(path)
    flags = cb.load(path)
    if len(calls) != len(flags):
        raise ValueError(f"{path}: call lists differ ({len(calls)} vs {len(flags)})")
    rows, _, _ = st.analyse(calls)
    labels = cb.classify(flags, rows)
    uncached = sum(r["fresh"] + r["written"] + r["out"] for r in rows)
    records = []
    for i in range(1, len(calls)):
        if labels[i] is None or labels[i][0] == "T":
            continue
        label, missed, rewrite = labels[i]
        records.append({"class": label, "missed": missed, "rewrite": rewrite,
                        "with": positions(calls[i - 1], True), "without": positions(calls[i - 1], False)})
    return {"uncached": uncached, "records": records}


def pool(sessions):
    total = sum(s["uncached"] for s in sessions) or 1
    records = [r for s in sessions for r in s["records"]]
    report = {"sessions": len(sessions), "calls": len(records), "uncached_total": total}
    for key in ("with", "without"):
        values = sorted(r[key] for r in records) or [0]
        bins = {}
        for low, high in BINS:
            chosen = [r for r in records if low <= r[key] <= high]
            misses = [r for r in chosen if r["missed"]]
            bins[f"{low}-{high if high < 10**9 else 'up'}"] = {
                "calls": len(chosen), "misses": len(misses),
                "miss_rate": round(len(misses) / len(chosen), 4) if chosen else None,
                "rewrite_share_of_u": round(sum(r["rewrite"] for r in misses) / total, 4)}
        over = [r for r in records if r[key] > WINDOW and r["missed"]]
        report[f"{key}_attachments"] = {
            "position_percentiles_50_90_99_max": [values[int(q * (len(values) - 1))] for q in (0.5, 0.9, 0.99, 1.0)],
            "bins": bins,
            "rewrite_over_window_share_of_u": round(sum(r["rewrite"] for r in over) / total, 4),
            "share_of_miss_rewrite_tokens_over_window": round(
                sum(r["rewrite"] for r in over) / max(1, sum(r["rewrite"] for r in records if r["missed"])), 4)}
    by_class = defaultdict(lambda: {"calls": 0, "misses": 0, "over_window_calls": 0, "over_window_misses": 0})
    for r in records:
        entry = by_class[r["class"]]
        entry["calls"] += 1
        entry["misses"] += r["missed"]
        entry["over_window_calls"] += r["with"] > WINDOW
        entry["over_window_misses"] += r["with"] > WINDOW and r["missed"]
    report["by_class_with_attachments"] = dict(by_class)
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
