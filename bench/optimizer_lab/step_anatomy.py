"""Where each arm's U goes by step kind, from a gpu_arms work directory (local-model measurement, aggregates only).

A step's cost is its output plus what the next request writes (its output re-entering and its tool results); the first
request's write is the opening (task text, and the attachments of arm K). The costs add up to the episode's U at p = 0.
Step kinds: read (only read_file/search), change (any write_file/edit_file/replace_lines), test (only run_tests), final
(no tool call), other. Also reported, for the stack2 predictions:
  own_test_runs_per_episode      the agent's run_tests calls
  test_after_auto_report         changes whose auto-report (arm V) was followed by a run_tests call at the next step
  k_rereads                      arm K episodes whose first step reads a file that was attached
  whole_file_write_share         share of U in steps with a write_file call (the W revisit rule of the w-probe result)

    python -m bench.optimizer_lab.step_anatomy WORK [WORK ...] --out bench/optimizer_lab/results/step-anatomy-x.json
"""
from __future__ import annotations

import argparse
import json
from collections import defaultdict
from pathlib import Path

CHANGE = {"write_file", "edit_file", "replace_lines"}


def kind(tools):
    if not tools:
        return "final"
    names = set(tools)
    if names & CHANGE:
        return "change"
    if names <= {"read_file", "search"}:
        return "read"
    if names == {"run_tests"}:
        return "test"
    return "other"


def episode_costs(result):
    """(opening write, [(kind, cost)]) with cost = output + the next request's write."""
    rows, calls = result["cache"], result["calls"]
    opening = rows[0]["written"] if rows else 0
    steps = []
    for i, call in enumerate(calls):
        nxt = rows[i + 1]["written"] if i + 1 < len(rows) else 0
        steps.append((kind(call["tools"]), rows[i]["out"] + nxt))
    return opening, steps


def anatomy(results):
    by_arm = defaultdict(list)
    for r in results:
        by_arm[r["arm"]].append(r)
    out = {}
    for arm, rs in sorted(by_arm.items()):
        cost = defaultdict(float)
        total = 0.0
        auto = auto_then_test = rereads = k_eps = 0
        for r in rs:
            opening, steps = episode_costs(r)
            cost["opening"] += opening
            for k, c in steps:
                cost[k] += c
            total += r["u_p0"]
            calls = r["calls"]
            for i, c in enumerate(calls):
                if c.get("auto_test_tokens"):
                    auto += 1
                    auto_then_test += i + 1 < len(calls) and "run_tests" in calls[i + 1]["tools"]
            if "K" in arm:
                k_eps += 1
                rereads += bool(calls) and calls[0]["tools"][:1] == ["read_file"]
        whole = sum(c for r in rs for (k, c), call in zip(episode_costs(r)[1], r["calls"]) if "write_file" in call["tools"])
        out[arm] = {"episodes": len(rs), "u_p0": total,
                    "share_pct": {k: round(100 * v / total, 1) for k, v in sorted(cost.items())} if total else {},
                    "check_sum_pct": round(100 * sum(cost.values()) / total, 2) if total else None,
                    "own_test_runs_per_episode": round(sum(r["test_runs"] for r in rs) / len(rs), 2),
                    "auto_reports": auto, "test_after_auto_report": auto_then_test,
                    "k_episodes": k_eps, "k_rereads": rereads,
                    "whole_file_write_share_pct": round(100 * whole / total, 1) if total else None}
    return out


def load(work):
    return [json.loads(p.read_text()) for p in sorted(Path(work).glob("*/result.json"))]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("work", nargs="+")
    parser.add_argument("--out")
    args = parser.parse_args()
    result = {"label": "local-model measurement; U at p = 0 split by step kind (step output plus the next request's write)",
              "families": {Path(w).name: anatomy([r for r in load(w) if not r.get("incomplete")]) for w in args.work}}
    text = json.dumps(result, indent=1)
    if args.out:
        Path(args.out).write_text(text + "\n")
    print(text)


if __name__ == "__main__":
    main()
