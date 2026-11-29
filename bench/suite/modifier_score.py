"""Score routing-modifier runs against the saved Sonnet direct answers.

Reads, per dataset, `<dir>/<set>-answers.json` (per-record answers of every plan, from bench/suite/replay_capture.py)
and `<dir>/<set>.json` (the replay report, for cost), and compares with direct's saved run in results/real-api/agree/.
It reports, for each plan: correct records, cost, cost versus direct, net loss versus direct, how many of the "A" records
(Haiku wrong, Sonnet right, results/real-api/routing-anatomy.json) it won back, and the pre-registered verdict
(net loss <= 2 and cost >= 60% below direct; see results/real-api/routing-modifier/README.md).

    PYTHONPATH=. python bench/suite/modifier_score.py results/real-api/routing-modifier/x1-effort [--out summary.json]
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from carpool.extract import same_value
from carpool.workload import load_workload

# set -> (workload dir, saved agree run prefix, anatomy set name)
SETS = {"clinc150": ("clinc150", "clinc150", "CLINC150"), "bfcl-simple": ("bfcl-simple", "bfcl-simple", "BFCL"),
        "cuad": ("cuad", "cuad", "CUAD"), "banking77": ("banking77", "banking77", "Banking77")}
AGREE = Path("results/real-api/agree")
MAX_LOSS, MIN_SAVING = 2, 0.60


def correct_ids(plan_answers: dict, w) -> set:
    out = set()
    for i, g in w.expected.items():
        r = plan_answers.get(i)
        if r and r["ok"] and r["data"] is not None and all(same_value(r["data"].get(f), g.get(f)) for f in g):
            out.add(i)
    return out


def score_set(directory: Path, name: str, anatomy: list) -> list[dict]:
    wl, prefix, aname = SETS[name]
    w = load_workload(f"bench/suite/data/{wl}/workload.json")
    mine = json.loads((directory / f"{name}-answers.json").read_text())["plans"]
    report = json.loads((directory / f"{name}.json").read_text())
    cost = {r["plan"]: r["cost_usd"] for r in report["rows"] if r["cache_state"] != "warm"}
    held = json.loads((AGREE / f"{prefix}-answers.json").read_text())["plans"]
    d_ok = correct_ids(held["direct"], w)
    h_ok = correct_ids(held["routed"], w)
    d_cost = next(r["cost_usd"] for r in json.loads((AGREE / f"{prefix}.json").read_text())["rows"] if r["plan"] == "direct")
    A = set(next(x for x in anatomy if x["set"] == aname)["A_ids"])
    rows = []
    for plan, ans in mine.items():
        ids = {i for i in ans if i in w.expected}
        ok = correct_ids(ans, w) & ids
        c = cost.get(plan)
        loss = len(d_ok & ids) - len(ok)
        saving = None if c is None else 1 - c / d_cost
        rows.append({"set": name, "plan": plan, "n": len(ids), "correct": len(ok), "direct_correct": len(d_ok),
                     "plain_routed_correct": len(h_ok), "net_loss_vs_direct": loss, "cost_usd": c,
                     "direct_cost_usd": d_cost, "saving_vs_direct": None if saving is None else round(saving, 4),
                     "A_total": len(A), "A_won_back": len(A & ok), "lost_vs_direct": len((d_ok & ids) - ok),
                     "gained_vs_direct": len(ok - d_ok),
                     "meets_criterion": bool(loss <= MAX_LOSS and saving is not None and saving >= MIN_SAVING)})
    return rows


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("directory")
    ap.add_argument("--out")
    ap.add_argument("--sets", default=",".join(SETS))
    a = ap.parse_args()
    anatomy = json.loads(Path("results/real-api/routing-anatomy.json").read_text())
    d = Path(a.directory)
    rows = []
    for s in a.sets.split(","):
        if (d / f"{s}-answers.json").exists():
            rows += score_set(d, s, anatomy)
    print(f"{'set':12s} {'plan':24s} {'n':>4s} {'correct':>7s} {'direct':>6s} {'plain':>5s} {'loss':>4s} {'cost$':>8s} {'saving':>7s} {'A won':>6s}  ok")
    for r in rows:
        print(f"{r['set']:12s} {r['plan']:24s} {r['n']:4d} {r['correct']:7d} {r['direct_correct']:6d} {r['plain_routed_correct']:5d} "
              f"{r['net_loss_vs_direct']:4d} {r['cost_usd']:8.4f} {r['saving_vs_direct']:7.1%} {r['A_won_back']:>3d}/{r['A_total']:<2d}  {'YES' if r['meets_criterion'] else 'no'}")
    if a.out:
        Path(a.out).write_text(json.dumps(rows, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
