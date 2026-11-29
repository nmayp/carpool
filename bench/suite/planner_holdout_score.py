"""Score the planner-holdout study (results/real-api/planner-holdout/README.md) from saved answers and reports.

Layout of the results directory: `sonnet/<set>{,-answers}.json` (fresh Sonnet direct), `haiku-run1/` and `haiku-run2/` (the three
candidate plans on Haiku), `rule.json` (the pre-registered choice). Evaluation records = the old tuning split; the example pool is
the old held-out split. The criterion applies to the chosen plan only: correct within 2 of fresh Sonnet direct AND cost at least
60% below Sonnet direct's cost, in both Haiku runs. Works overall = works on all four sets.

    PYTHONPATH=. python bench/suite/planner_holdout_score.py results/real-api/planner-holdout [--out summary.json]
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from bench.suite.modifier_score import SETS, correct_ids
from carpool.replay import split
from carpool.workload import load_workload

MAX_LOSS, MIN_SAVING = 2, 0.60


def _costs(report: dict) -> dict:
    return {r["plan"]: r["cost_usd"] for r in report["rows"] if r["cache_state"] != "warm"}


def score(directory: Path, sets=tuple(SETS)) -> dict:
    rule = json.loads((directory / "rule.json").read_text())["choice"]
    out = {"sets": {}, "max_loss": MAX_LOSS, "min_saving": MIN_SAVING}
    for s in sets:
        w = load_workload(f"bench/suite/data/{SETS[s][0]}/workload.json")
        tune, held = split(w.records, 0.7, 0)
        ev = {r.id for r in tune}
        assert not ev & {r.id for r in held}, "evaluation and example pool overlap"
        son = json.loads((directory / "sonnet" / f"{s}-answers.json").read_text())["plans"]["direct"]
        son_cost = _costs(json.loads((directory / "sonnet" / f"{s}.json").read_text()))["direct"]
        son_ok = correct_ids(son, w) & ev
        row = {"n_eval": len(ev), "n_pool": len(held), "sonnet_correct": len(son_ok), "sonnet_cost_usd": son_cost,
               "choice": rule[s]["choice"], "runs": {}}
        for run in ("haiku-run1", "haiku-run2"):
            if not (directory / run / f"{s}-answers.json").exists():
                continue          # run missing (e.g. the API key stopped working): reported as incomplete, not scored
            ans = json.loads((directory / run / f"{s}-answers.json").read_text())["plans"]
            cost = _costs(json.loads((directory / run / f"{s}.json").read_text()))
            plans = {}
            for plan, a in ans.items():
                ok = correct_ids(a, w) & ev
                loss, saving = len(son_ok) - len(ok), 1 - cost[plan] / son_cost
                plans[plan] = {"correct": len(ok), "cost_usd": cost[plan], "net_loss_vs_sonnet": loss, "saving": round(saving, 4),
                               "lost": len(son_ok - ok), "gained": len(ok - son_ok),
                               "meets": bool(loss <= MAX_LOSS and saving >= MIN_SAVING)}
            row["runs"][run] = plans
        ch = row["choice"]
        if ch in row["runs"]["haiku-run1"]:
            vals = [row["runs"][r][ch]["meets"] for r in row["runs"]]
            row["works"] = False if not all(vals) else (True if len(vals) == 2 else "incomplete (one run only)")
        else:
            row["works"] = None       # planner kept direct: nothing cheaper to test
        out["sets"][s] = row
    out["works_overall"] = all(v["works"] is True for v in out["sets"].values())
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("directory")
    ap.add_argument("--out")
    a = ap.parse_args()
    res = score(Path(a.directory))
    for s, r in res["sets"].items():
        print(f"{s}: n_eval {r['n_eval']} (pool {r['n_pool']}), Sonnet direct {r['sonnet_correct']} ${r['sonnet_cost_usd']:.4f}, choice {r['choice']}, works {r['works']}")
        for run, plans in r["runs"].items():
            for p, x in plans.items():
                star = "*" if p == r["choice"] else " "
                print(f"  {run} {star}{p:16s} correct {x['correct']:3d} loss {x['net_loss_vs_sonnet']:3d} saving {x['saving']:.1%} cost ${x['cost_usd']:.4f} {'meets' if x['meets'] else 'no'}")
    print("works overall:", res["works_overall"])
    if a.out:
        Path(a.out).write_text(json.dumps(res, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
