"""X4: is Haiku's own confidence a usable gate? Haiku answers one record per request with an extra `confidence`
field (low / medium / high) on the tuning and the held-out records; the cut is learned on the tuning split, and the
held-out answers are scored for whether low confidence marks the wrong ones (AUROC) and the "A" records (Haiku wrong,
Sonnet right: saved direct answers in results/real-api/agree/). Escalation is simulated with Sonnet's saved answers.

    ANTHROPIC_API_KEY=... PYTHONPATH=. python bench/suite/confidence_gate.py --out results/real-api/routing-modifier/x4-confidence
"""
from __future__ import annotations

import argparse
import copy
import dataclasses
import json
from pathlib import Path

from carpool.backends import make_backend
from carpool.extract import extract, same_value
from carpool.pricing import PriceTable
from carpool.replay import split
from carpool.workload import load_workload

SETS = ["clinc150", "bfcl-simple", "cuad", "banking77"]
LEVEL = {"low": 0, "medium": 1, "high": 2}
ASK = ("\n\nAlso give `confidence`: how sure you are that your answer is exactly right, one of low, medium, high. "
       "Use low when you are guessing or the record is ambiguous.")


def auroc(scores: list[int], wrong: list[bool]) -> float | None:
    """P(a wrong answer has lower confidence than a right one); ties count half."""
    pos = [s for s, w in zip(scores, wrong) if w]
    neg = [s for s, w in zip(scores, wrong) if not w]
    if not pos or not neg:
        return None
    return sum((p < n) + 0.5 * (p == n) for p in pos for n in neg) / (len(pos) * len(neg))


def run(name: str, backend, prices: PriceTable, workers: int = 8) -> dict:
    w = load_workload(f"bench/suite/data/{name}/workload.json")
    schema = copy.deepcopy(w.schema)
    schema["properties"]["confidence"] = {"type": "string", "enum": ["low", "medium", "high"]}
    schema["required"] = list(schema.get("required", [])) + ["confidence"]
    w2 = dataclasses.replace(w, schema=schema, instructions=w.instructions + ASK)
    tune, held = split(w.records, 0.7, 0)
    out = {}
    cost = 0.0
    for tag, recs in (("tuning", tune), ("held", held)):
        res = extract(recs, w2.instructions, w2.schema, backend, checks=w.checks, group_key=w.group_key,
                      max_batch=1, retries=2, workers=workers)
        cost += sum(prices.cost(c)[0] for c in res.ledger.calls)
        rows = []
        for r in recs:
            e = res.records[r.id]
            gold = w.expected[r.id]
            ok = bool(e.ok and e.data is not None and all(same_value(e.data.get(f), gold.get(f)) for f in gold))
            rows.append({"id": r.id, "correct": ok, "confidence": (e.data or {}).get("confidence")})
        out[tag] = rows
    saved = json.loads(Path(f"results/real-api/agree/{name}-answers.json").read_text())["plans"]["direct"]
    gold = w.expected

    def sonnet_ok(i):
        r = saved.get(i)
        return bool(r and r["ok"] and r["data"] is not None and all(same_value(r["data"].get(f), gold[i].get(f)) for f in gold[i]))

    direct_cost = next(x["cost_usd"] for x in json.loads(Path(f"results/real-api/agree/{name}.json").read_text())["rows"]
                       if x["plan"] == "direct")
    t, h = out["tuning"], out["held"]
    lvl = lambda r: LEVEL.get(r["confidence"], 1)
    # cut: flag confidence <= c; pick c on the tuning split by Youden's J (caught-wrong rate minus flagged-right rate)
    best = None
    for c in (0, 1):
        tw = [r for r in t if not r["correct"]]
        tr = [r for r in t if r["correct"]]
        j = (sum(lvl(r) <= c for r in tw) / len(tw) if tw else 0) - (sum(lvl(r) <= c for r in tr) / len(tr) if tr else 0)
        if best is None or j > best[0]:
            best = (j, c)
    c = best[1]
    flagged = [r for r in h if lvl(r) <= c]
    wrong = [r for r in h if not r["correct"]]
    A = [r for r in wrong if sonnet_ok(r["id"])]
    caught = [r for r in wrong if lvl(r) <= c]
    after = sum(1 for r in h if (sonnet_ok(r["id"]) if lvl(r) <= c else r["correct"]))
    return {"set": name, "n_tuning": len(t), "n_held": len(h), "haiku_correct_held": sum(r["correct"] for r in h),
            "sonnet_direct_correct_held": sum(sonnet_ok(r["id"]) for r in h),
            "confidence_counts_held": {k: sum(r["confidence"] == k for r in h) for k in LEVEL},
            "auroc_tuning": auroc([lvl(r) for r in t], [not r["correct"] for r in t]),
            "auroc_held": auroc([lvl(r) for r in h], [not r["correct"] for r in h]),
            "cut_learned_on_tuning": f"confidence <= {['low', 'medium'][c]}", "tuning_youden_j": round(best[0], 3),
            "held_flagged": len(flagged), "held_wrong": len(wrong), "held_wrong_caught": len(caught),
            "A_total": len(A), "A_caught": sum(1 for r in A if lvl(r) <= c),
            "correct_after_escalating_flagged_to_sonnet": after,
            "cost_usd_this_run": round(cost, 5), "sonnet_direct_cost_usd": direct_cost,
            "simulated_cost_usd": None, "answers": {"tuning": t, "held": h}}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--prices", default="bench/suite/prices.anthropic.json")
    ap.add_argument("--sets", default=",".join(SETS))
    a = ap.parse_args()
    prices = PriceTable.load(a.prices)
    backend = make_backend("anthropic:claude-haiku-5-5,effort=medium")
    Path(a.out).mkdir(parents=True, exist_ok=True)
    total = 0.0
    for name in a.sets.split(","):
        r = run(name, backend, prices)
        # simulated total cost: this run's Haiku cost (held share) is small; the escalated records cost direct's per-request price
        per_req = r["sonnet_direct_cost_usd"] / r["n_held"]
        r["simulated_cost_usd"] = round(r["cost_usd_this_run"] * r["n_held"] / (r["n_held"] + r["n_tuning"])
                                        + r["held_flagged"] * per_req, 5)
        r["simulated_saving_vs_direct"] = round(1 - r["simulated_cost_usd"] / r["sonnet_direct_cost_usd"], 4)
        total += r["cost_usd_this_run"]
        (Path(a.out) / f"{name}.json").write_text(json.dumps(r, indent=1) + "\n")
        print(f"{name:12s} haiku {r['haiku_correct_held']}/{r['n_held']} sonnet {r['sonnet_direct_correct_held']} "
              f"AUROC held {r['auroc_held']} tuning {r['auroc_tuning']} cut {r['cut_learned_on_tuning']} "
              f"flagged {r['held_flagged']} wrong caught {r['held_wrong_caught']}/{r['held_wrong']} "
              f"A caught {r['A_caught']}/{r['A_total']} after {r['correct_after_escalating_flagged_to_sonnet']} "
              f"saving {r['simulated_saving_vs_direct']:.1%} ${r['cost_usd_this_run']:.4f}")
    print(f"spend ${total:.4f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
