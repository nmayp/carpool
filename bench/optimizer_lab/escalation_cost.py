"""What a mid-task thinking escalation would cost in real sessions if it breaks the messages cache. Replay estimate on
saved Claude Code traces (aggregates only); no quality claim.

Arm X (gpu_arms) raises the thinking budget inside a tool loop. Per the provider's caching rules a top-level thinking or
effort change between requests invalidates the cached messages (system prompt and tools stay cached), so the request that
carries the change writes the whole message history again. Here a task is the run of calls between two typed user
messages. For a task of n calls (n >= 2) escalating at relative position r, the change lands on call s + max(1, floor(r n)),
and the cost is that call's cache read minus the session's stable prefix (its smallest non-zero cache read, a proxy for
system plus tools). `share_if_all_pct` is the total cost if every multi-call task escalated once, as a share of the set's
U (uncached input plus cache writes plus output). The credit rule (diary, stack3) subtracts escalation rate x this share.

    python -m bench.optimizer_lab.escalation_cost --data DIR --out bench/optimizer_lab/results/escalation-cost.json
"""
from __future__ import annotations

import argparse
import glob
import json
from pathlib import Path

from bench.optimizer_lab import session_tokens as st

POSITIONS = (0.25, 0.5, 0.75)


def tasks(calls):
    """Index ranges [start, end) of the calls between typed user messages."""
    starts = [0] + [i for i in range(1, len(calls)) if any(b.get("type") == "text" for b in calls[i - 1]["after"])
                    and not any(b.get("type") == "tool_result" for b in calls[i - 1]["after"])]
    return list(zip(starts, starts[1:] + [len(calls)]))


def session(path):
    calls = st.load(path)
    u = lambda c: sum(c["usage"].get(k, 0) for k in ("input_tokens", "cache_creation_input_tokens", "output_tokens"))
    reads = [c["usage"].get("cache_read_input_tokens", 0) for c in calls]
    stable = min((r for r in reads if r > 0), default=0)
    out = {"uncached": sum(u(c) for c in calls), "tasks": 0, "multi_call_tasks": 0, "calls": len(calls)}
    for r in POSITIONS:
        out[f"cost_{r}"] = 0
    for s, e in tasks(calls):
        out["tasks"] += 1
        n = e - s
        if n < 2:
            continue
        out["multi_call_tasks"] += 1
        for r in POSITIONS:
            k = s + max(1, int(r * n))
            out[f"cost_{r}"] += max(0, reads[k] - stable)
    return out


def pool(name, files):
    rows = [session(f) for f in files]
    total = sum(x["uncached"] for x in rows)
    res = {"set": name, "sessions": len(rows), "calls": sum(x["calls"] for x in rows), "tasks": sum(x["tasks"] for x in rows),
           "multi_call_tasks": sum(x["multi_call_tasks"] for x in rows), "uncached": total}
    for r in POSITIONS:
        res[f"share_if_all_pct_at_{r}"] = round(100 * sum(x[f"cost_{r}"] for x in rows) / total, 2) if total else None
    return res


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", required=True, help="directory with data/cc, data/wisp_split, data/wisp_heldout_split, lead_now.jsonl")
    parser.add_argument("--out")
    args = parser.parse_args()
    d = args.data
    sets = [("set1", sorted(glob.glob(f"{d}/data/cc/*.jsonl"))), ("set2", sorted(glob.glob(f"{d}/data/wisp_split/*.jsonl"))),
            ("heldout_short", sorted(glob.glob(f"{d}/data/wisp_heldout_split/*.jsonl"))), ("lead", [f"{d}/lead_now.jsonl"])]
    result = {"label": "replay estimate: cost of one messages-cache break per multi-call task (mid-task escalation); no quality claim",
              "sets": [pool(n, [f for f in fs if Path(f).exists()]) for n, fs in sets]}
    text = json.dumps(result, indent=1)
    if args.out:
        Path(args.out).write_text(text + "\n")
    print(text)


if __name__ == "__main__":
    main()
