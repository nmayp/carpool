"""Replay of dropping the previous step's thinking inside tool loops, always or only when the observed miss rate makes it pay.

Cache mechanics assumed (see DIARY 2026-12-08 20:05 UTC): the previous assistant message's thinking must be sent once, at the
next call, where it is written; dropping it one step later is cache-compatible only with a marker just before the last
assistant message, which writes that step's tool call and result a second time. So dropping T(i-1) at call i+1:
  saves   |T(i-1)| for every later miss (rewrite or model-switch write) whose cache read is at or before T(i-1)'s position,
          up to the next reset (a compaction replaces the context);
  costs   |args(i-1)| + |results(i-1)|, written again once.
Policies: "always", and "miss_aware": drop if p_hat * R * |T| > |args| + |results|, where p_hat is the session's running miss rate
(prior 5% at the weight of 20 calls) and R the number of calls so far (at least 10). No lookahead. Replay estimate on usage
records; the model's inputs change, so quality is not covered here.

    python -m bench.optimizer_lab.thinking_drop TRANSCRIPT [TRANSCRIPT ...] --out results/thinking-drop-x.json
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

try:
    from . import session_tokens as st
except ImportError:  # run as a script
    import session_tokens as st

PRIOR_RATE, PRIOR_WEIGHT, MIN_HORIZON = 0.05, 20, 10
CAPPED_HORIZON = 20  # variant after the lead counterexample (DIARY 2026-12-08 20:20 UTC)


POLICIES = ("always", "miss_aware", "miss_aware_capped", "miss_aware_capped_after_keepalive")


def session(path, avoided=frozenset()):
    """avoided: indices of calls whose miss keep-alive removes; they are not credited to the capped-after-keepalive policy."""
    calls = st.load(path)
    rows, _, _ = st.analyse(calls)
    uncached = sum(r["fresh"] + r["written"] + r["out"] for r in rows)
    out = {"uncached": uncached, "loop_steps": 0, **{p: {"saved": 0, "cost": 0, "drops": 0} for p in POLICIES}}
    misses = [(k, rows[k]["read"]) for k in range(len(rows))
              if not rows[k]["reset"] and (rows[k]["rewrite"] > 0 or rows[k].get("switch_write", 0) > 0)]
    seen_calls = seen_misses = 0
    for i in range(1, len(calls)):
        row, previous = rows[i], rows[i - 1]
        seen_calls += 1
        if row["reset"]:
            continue
        thinking, prose, args, _ = st.call_output_parts(calls[i - 1])
        loop = any(b.get("type") == "tool_use" for b in calls[i - 1]["blocks"])
        if loop and thinking > 0:
            out["loop_steps"] += 1
            results = max(0.0, row["new"] - thinking - args - prose)
            position = previous["total"]  # T(i-1) enters the prompt right after call i-1's prompt
            end = next((k for k in range(i + 1, len(rows)) if rows[k]["reset"]), len(rows))  # compaction replaces the context
            later = sum(1 for k, read in misses if i < k < end and read <= position)
            later_kept = sum(1 for k, read in misses if i < k < end and read <= position and k not in avoided)
            cost = args + results
            p_hat = (PRIOR_RATE * PRIOR_WEIGHT + seen_misses) / (PRIOR_WEIGHT + seen_calls)
            capped = p_hat * CAPPED_HORIZON * thinking > cost
            decide = {"always": (True, later), "miss_aware": (p_hat * max(MIN_HORIZON, seen_calls) * thinking > cost, later),
                      "miss_aware_capped": (capped, later), "miss_aware_capped_after_keepalive": (capped, later_kept)}
            for policy, (drop, count) in decide.items():
                if drop:
                    out[policy]["saved"] += thinking * count
                    out[policy]["cost"] += cost
                    out[policy]["drops"] += 1
        seen_misses += row["rewrite"] > 0 or row.get("switch_write", 0) > 0
    return out


def keepalive_avoided(path, read_multiplier=0.1):
    """Indices of calls whose expiry miss keep-alive (as in stack.py) avoids at this read price."""
    import math
    try:
        from . import cache_breaks as cb, keepalive as ka
    except ImportError:
        import cache_breaks as cb
        import keepalive as ka
    calls = cb.load(path)
    rows, _, _ = st.analyse(calls)
    avoided, lifetime, write_multiplier = set(), 3600, 2.0
    for i in range(1, len(calls)):
        kind = ka.write_kind(calls[i - 1]["usage"])
        if kind:
            lifetime, write_multiplier = kind
        before, now = calls[i - 1]["time"], calls[i]["time"]
        gap = (now - before).total_seconds() if before and now else 0
        if not rows[i]["reset"] and gap > lifetime and rows[i]["rewrite"] > 0 and not rows[i].get("switch"):
            if math.ceil(gap / (lifetime - ka.MARGIN_SECONDS)) - 1 <= math.floor(write_multiplier / read_multiplier):
                avoided.add(i)
    return avoided


def pool(sessions):
    u = sum(s["uncached"] for s in sessions)
    result = {"sessions": len(sessions), "uncached": u, "loop_steps": sum(s["loop_steps"] for s in sessions)}
    for policy in POLICIES:
        saved = sum(s[policy]["saved"] for s in sessions)
        cost = sum(s[policy]["cost"] for s in sessions)
        result[policy] = {"drops": sum(s[policy]["drops"] for s in sessions), "saved_share": round(saved / u, 4) if u else 0.0,
                          "cost_share": round(cost / u, 4) if u else 0.0, "net_share": round((saved - cost) / u, 4) if u else 0.0,
                          "per_session_net": sorted((round((s[policy]["saved"] - s[policy]["cost"]) / s["uncached"], 3)
                                                     if s["uncached"] else 0.0) for s in sessions)[::-1]}
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("transcripts", nargs="+")
    parser.add_argument("--out")
    args = parser.parse_args()
    result = pool([session(p, keepalive_avoided(p)) for p in args.transcripts])
    text = json.dumps(result, indent=1)
    if args.out:
        Path(args.out).write_text(text + "\n")
    print(text)


if __name__ == "__main__":
    main()
