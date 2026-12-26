"""Where real sessions think relative to failure: the share of thinking (and of U) before a task's k-th failure signal.
Replay estimate on saved Claude Code traces (aggregates only); no quality claim.

A low default thinking level that escalates after FAIL_ESCALATE failure signals (gpu_arms arms X and Y) can only cut the
thinking spent before the escalation. A failure signal is a tool result marked as an error (a failed command, a missing
file, a rejected edit). A task is the run of calls between typed user messages (`escalation_cost.tasks`). Thinking per
call is `session_tokens.call_output_parts` (measured where the usage reports it, else output minus visible text and
arguments), counted twice when the call's output re-enters the next prompt. The `_real` shares weight each call's thinking
as `sizing` does for share_real: generated, first written, and rewritten whenever a cache miss rewrites the prompt tail that
holds it (the tail is charged in prompt order; each thinking segment keeps the call that produced it).

    python -m bench.optimizer_lab.failure_phase --data DIR --out bench/optimizer_lab/results/failure-phase.json
"""
from __future__ import annotations

import argparse
import glob
import json
from pathlib import Path

from collections import defaultdict

from bench.optimizer_lab import session_tokens as st
from bench.optimizer_lab import sizing as sz
from bench.optimizer_lab.escalation_cost import tasks

THRESHOLDS = (1, 2, 3)


def signals_before(calls):
    """Call index -> failure signals seen earlier in its task."""
    seen = {}
    for s, e in tasks(calls):
        signals = 0
        for i in range(s, e):
            seen[i] = signals
            signals += sum(1 for b in calls[i]["after"] if b.get("type") == "tool_result" and b.get("is_error"))
    return seen


def _take_tail(segments, tokens):
    taken = defaultdict(float)
    for category, size, origin in reversed(segments):
        if tokens <= 0:
            break
        part = min(size, tokens)
        taken[(category, origin)] += part
        tokens -= part
    return taken


def thinking_real(calls):
    """(call index -> thinking U it produced incl. first write and rewrites, uncached total), as sizing attributes it."""
    rows, interval, _ = st.analyse(calls)
    ratio = st.fit_ratio(rows, interval)
    charge, segments = defaultdict(float), []
    for i, call in enumerate(calls):
        row = rows[i]
        charge[i] += st.call_output_parts(call)[0]
        if row["reset"]:
            segments = [("base_prompt", row["total"], None)]
            continue
        for (category, origin), tokens in _take_tail(segments, row["rewrite"] + row.get("switch_write", 0)).items():
            if category == "thinking":
                charge[origin] += tokens
        previous = st.call_output_parts(calls[i - 1])
        items = [("thinking", previous[0], i - 1), ("tool_call_arguments", previous[2], None),
                 ("assistant_prose", previous[1], None)]
        items += [(sz.group_of(k), v * ratio, None) for k, v in interval[i].items() if st.is_user_side(k)]
        explained = sum(t for _, t, _ in items)
        scale = row["new"] / explained if explained else 0.0
        for category, tokens, origin in items:
            segments.append((category, tokens * scale, origin))
            if category == "thinking":
                charge[origin] += tokens * scale
        if not explained and row["new"]:
            segments.append(("unattributed", row["new"], None))
    return charge, sum(r["fresh"] + r["written"] + r["out"] for r in rows)


def session(path):
    calls = st.load(path)
    u = lambda c: sum(c["usage"].get(k, 0) for k in ("input_tokens", "cache_creation_input_tokens", "output_tokens"))
    out = {"uncached": sum(u(c) for c in calls), "thinking": 0.0, "tasks": 0}
    for k in THRESHOLDS:
        out[f"thinking_before_{k}"] = 0.0
        out[f"tasks_reaching_{k}"] = 0
    for s, e in tasks(calls):
        out["tasks"] += 1
        signals = 0
        reached = set()
        for i in range(s, e):
            th = st.call_output_parts(calls[i])[0] * (2 if i + 1 < len(calls) else 1)
            out["thinking"] += th
            for k in THRESHOLDS:
                if signals < k:
                    out[f"thinking_before_{k}"] += th
            signals += sum(1 for b in calls[i]["after"] if b.get("type") == "tool_result" and b.get("is_error"))
            reached |= {k for k in THRESHOLDS if signals >= k}
        for k in reached:
            out[f"tasks_reaching_{k}"] += 1
    charge, uncached_real = thinking_real(calls)
    seen = signals_before(calls)
    out["uncached_real"], out["thinking_real"] = uncached_real, sum(charge.values())
    for k in THRESHOLDS:
        out[f"thinking_real_before_{k}"] = sum(v for i, v in charge.items() if seen.get(i, 0) < k)
    return out


def pool(name, files):
    rows = [session(f) for f in files]
    total, thinking = sum(r["uncached"] for r in rows), sum(r["thinking"] for r in rows)
    res = {"set": name, "sessions": len(rows), "tasks": sum(r["tasks"] for r in rows),
           "thinking_share_of_u_pct": round(100 * thinking / total, 2) if total else None}
    for k in THRESHOLDS:
        before = sum(r[f"thinking_before_{k}"] for r in rows)
        res[f"before_{k}_share_of_thinking_pct"] = round(100 * before / thinking, 2) if thinking else None
        res[f"before_{k}_share_of_u_pct"] = round(100 * before / total, 2) if total else None
        res[f"tasks_reaching_{k}_pct"] = round(100 * sum(r[f"tasks_reaching_{k}"] for r in rows) / res["tasks"], 1) if res["tasks"] else None
    real, real_total = sum(r["thinking_real"] for r in rows), sum(r["uncached_real"] for r in rows)
    res["thinking_share_real_pct"] = round(100 * real / real_total, 2) if real_total else None
    for k in THRESHOLDS:
        before = sum(r[f"thinking_real_before_{k}"] for r in rows)
        res[f"before_{k}_share_of_thinking_real_pct"] = round(100 * before / real, 2) if real else None
    return res


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", required=True, help="directory with data/cc, data/wisp_split, data/wisp_heldout_split, lead_now.jsonl")
    parser.add_argument("--out")
    args = parser.parse_args()
    d = args.data
    sets = [("set1", sorted(glob.glob(f"{d}/data/cc/*.jsonl"))), ("set2", sorted(glob.glob(f"{d}/data/wisp_split/*.jsonl"))),
            ("heldout_short", sorted(glob.glob(f"{d}/data/wisp_heldout_split/*.jsonl"))), ("lead", [f"{d}/lead_now.jsonl"])]
    result = {"label": "replay estimate: share of thinking before a task's k-th failure signal; no quality claim",
              "sets": [pool(n, [f for f in fs if Path(f).exists()]) for n, fs in sets]}
    text = json.dumps(result, indent=1)
    if args.out:
        Path(args.out).write_text(text + "\n")
    print(text)


if __name__ == "__main__":
    main()
