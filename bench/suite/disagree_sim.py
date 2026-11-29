"""Disagreement gate, offline: two cheap Haiku answers on each held-out record (plain, and with 4 retrieved examples),
no new API calls. Where the two disagree, the record goes to Sonnet, whose answer is the saved direct answer
(so an escalated record scores exactly like direct). Cost = both saved Haiku runs + escalations x direct's cost per record.

    PYTHONPATH=. python bench/suite/disagree_sim.py --out results/real-api/routing-modifier/x6-disagree
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from carpool.extract import same_value
from carpool.workload import load_workload

SETS = ["clinc150", "bfcl-simple", "cuad", "banking77"]
PLAIN = Path("results/real-api/routing-modifier/x1-effort")   # Haiku medium, no examples: plan "direct"
SHOTS = Path("results/real-api/routing-modifier/x2-shots")    # Haiku medium + shots:4 (run 1): plan "direct+shots:4"
AGREE = Path("results/real-api/agree")                        # saved Sonnet direct: plan "direct"
MAX_LOSS, MIN_SAVING = 2, 0.60


def data_of(ans, i):
    r = ans.get(i)
    return r["data"] if r and r["ok"] else None


def same(a, b, fields):
    return a is not None and b is not None and all(same_value(a.get(f), b.get(f)) for f in fields)


def run(name: str) -> dict:
    w = load_workload(f"bench/suite/data/{name}/workload.json")
    gold = w.expected
    fields = list(gold[next(iter(gold))].keys())
    plain = json.loads((PLAIN / f"{name}-answers.json").read_text())
    shots = json.loads((SHOTS / f"{name}-answers.json").read_text())
    direct = json.loads((AGREE / f"{name}-answers.json").read_text())["plans"]["direct"]
    rep_plain = json.loads((PLAIN / f"{name}.json").read_text())
    rep_shots = json.loads((SHOTS / f"{name}.json").read_text())
    cost_plain = next(r["cost_usd"] for r in rep_plain["rows"] if r["plan"] == "direct")
    cost_shots = next(r["cost_usd"] for r in rep_shots["rows"] if r["plan"] == "direct+shots:4")
    d_cost = next(r["cost_usd"] for r in json.loads((AGREE / f"{name}.json").read_text())["rows"] if r["plan"] == "direct")
    ids = [i for i in gold if i in shots["plans"]["direct+shots:4"]]
    n = len(ids)
    per_rec = d_cost / n

    def ok(data, i):
        return data is not None and all(same_value(data.get(f), gold[i].get(f)) for f in gold[i])

    d_ok = {i for i in ids if ok(data_of(direct, i), i)}
    esc = []
    final = {}
    for i in ids:
        a = data_of(plain["plans"]["direct"], i)
        b = data_of(shots["plans"]["direct+shots:4"], i)
        if same(a, b, fields):
            final[i] = b
        else:
            esc.append(i)
            final[i] = data_of(direct, i)  # Sonnet's saved answer
    f_ok = {i for i in ids if ok(final[i], i)}
    cost = cost_plain + cost_shots + len(esc) * per_rec
    return {"set": name, "n": n, "direct_correct": len(d_ok), "gate_correct": len(f_ok),
            "net_vs_direct": len(f_ok) - len(d_ok), "escalated": len(esc), "escalated_share": round(len(esc) / n, 3),
            "direct_cost_usd": round(d_cost, 5), "gate_cost_usd": round(cost, 5),
            "saving": round(1 - cost / d_cost, 4), "escalated_ids": esc}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="results/real-api/routing-modifier/x6-disagree")
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    rows = [run(s) for s in SETS]
    for r in rows:
        verdict = r["net_vs_direct"] >= -MAX_LOSS and r["saving"] >= MIN_SAVING
        r["meets_criterion"] = bool(verdict)
        print(f"{r['set']:12s} direct {r['direct_correct']:3d}  gate {r['gate_correct']:3d}  net {r['net_vs_direct']:+d}  "
              f"escalated {r['escalated']:3d} ({r['escalated_share']:.0%})  saving {r['saving']:.1%}  {'PASS' if verdict else 'fail'}")
    (out / "summary.json").write_text(json.dumps(rows, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
