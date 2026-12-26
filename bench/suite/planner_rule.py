"""The per-workload plan rule of the planner-holdout study, derived from saved summaries (no model calls).

Rule (fixed before any live call of the study, results/real-api/planner-holdout/README.md): per set, among the candidate plans
(a) plain Haiku single-record (`direct` on Haiku), (b) `direct+shots:4`, (c) `direct+shots:12`, keep those whose correct count
was within MAX_LOSS records of Sonnet direct in BOTH saved runs; choose the one with the largest saving (mean of the two runs).
If none qualifies, keep direct.

    PYTHONPATH=. python bench/suite/planner_rule.py --out results/real-api/planner-holdout/rule.json
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

RUNS = ("results/real-api/routing-modifier/x2-shots/summary.json",
        "results/real-api/routing-modifier/x2-shots/repeat1/summary.json")
CANDIDATES = {"direct": "a: plain Haiku single-record", "direct+shots:4": "b: direct+shots:4",
              "direct+shots:12": "c: direct+shots:12"}
MAX_LOSS = 2


def choose(runs: list[list[dict]], max_loss: int = MAX_LOSS) -> dict:
    sets = list(dict.fromkeys(r["set"] for r in runs[0]))
    out = {}
    for s in sets:
        cand = {}
        for plan in CANDIDATES:
            rows = [next(r for r in run if r["set"] == s and r["plan"] == plan) for run in runs]
            losses = [r["net_loss_vs_direct"] for r in rows]
            sav = sum(r["saving_vs_direct"] for r in rows) / len(rows)
            cand[plan] = {"correct": [r["correct"] for r in rows], "direct_correct": rows[0]["direct_correct"],
                          "net_loss": losses, "mean_saving": round(sav, 4), "qualifies": all(x <= max_loss for x in losses)}
        ok = [p for p in CANDIDATES if cand[p]["qualifies"]]
        pick = max(ok, key=lambda p: (cand[p]["mean_saving"], -list(CANDIDATES).index(p))) if ok else None
        out[s] = {"choice": pick or "keep direct (Sonnet)", "label": CANDIDATES.get(pick, "none qualified"), "candidates": cand}
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out")
    a = ap.parse_args()
    res = choose([json.loads(Path(p).read_text()) for p in RUNS])
    for s, v in res.items():
        print(f"{s:12s} -> {v['choice']}")
        for p, c in v["candidates"].items():
            print(f"    {p:16s} correct {c['correct']} vs direct {c['direct_correct']}  loss {c['net_loss']}  saving {c['mean_saving']:.1%}  {'qualifies' if c['qualifies'] else 'no'}")
    if a.out:
        Path(a.out).write_text(json.dumps({"rule": "per set: candidates within max_loss of Sonnet direct in both runs; largest mean saving; else keep direct",
                                          "inputs": list(RUNS), "max_loss": MAX_LOSS, "choice": res}, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
