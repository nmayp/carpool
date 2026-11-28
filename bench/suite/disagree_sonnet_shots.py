"""X7: disagreement gate, Sonnet 5.5 answers escalated records with the same 4 tuning-split examples as Haiku.
Pre-registered in results/real-api/routing-modifier/x7-disagree-sonnet-shots/README.md.

Haiku answers are the saved runs (no new Haiku calls). Sonnet is called only on escalated records.

    PYTHONPATH=. python bench/suite/disagree_sonnet_shots.py --estimate
    ANTHROPIC_API_KEY=... PYTHONPATH=. python bench/suite/disagree_sonnet_shots.py --runs 2 --yes
"""
from __future__ import annotations

import argparse
import json
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from carpool.backends import estimate_tokens, make_backend
from carpool.extract import Schema, same_value
from carpool.pricing import PriceTable
from carpool.replay import split
from carpool.shots import ShotIndex, with_shots
from carpool.types import CachedPrompt
from carpool.workload import load_workload

SETS = ["clinc150", "bfcl-simple", "cuad", "banking77"]
PLAIN = Path("results/real-api/routing-modifier/x1-effort")
SHOTS = Path("results/real-api/routing-modifier/x2-shots")
AGREE = Path("results/real-api/agree")
OUT = Path("results/real-api/routing-modifier/x7-disagree-sonnet-shots")
OUT_DIR = OUT
K = 4  # examples for Sonnet on escalated records; X8 uses --k 1
SONNET = "anthropic:claude-sonnet-5-5"


def prompt_for(w, idx, rec, k=None) -> CachedPrompt:
    prefix = (f"{w.instructions.strip()}\n\nOutput schema (JSON Schema) for the record:\n{Schema(w.schema).text()}\n\n"
              "Answer the record below with one JSON object matching the schema. Reply with JSON only.")
    return CachedPrompt(prefix, "\n\n" + with_shots(idx, rec.text, k or K) + "\n")


def parse(text: str):
    m = re.search(r"\{.*\}", text, re.S)
    try:
        return json.loads(m.group(0)) if m else None
    except json.JSONDecodeError:
        return None


def data_of(ans, i):
    r = ans.get(i)
    return r["data"] if r and r.get("ok") else None


def plan_run(name: str):
    w = load_workload(f"bench/suite/data/{name}/workload.json")
    tune, held = split(w.records, 0.7, 0)
    idx = ShotIndex(tune)
    plain = json.loads((PLAIN / f"{name}-answers.json").read_text())["plans"]["direct"]
    shots = json.loads((SHOTS / f"{name}-answers.json").read_text())["plans"]["direct+shots:4"]
    fields = list(next(iter(w.expected.values())).keys())
    esc, keep = [], {}
    for r in held:
        a, b = data_of(plain, r.id), data_of(shots, r.id)
        if a is not None and b is not None and all(same_value(a.get(f), b.get(f)) for f in fields):
            keep[r.id] = b
        else:
            esc.append(r)
    return w, idx, held, keep, esc


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--estimate", action="store_true")
    ap.add_argument("--runs", type=int, default=2)
    ap.add_argument("--yes", action="store_true")
    ap.add_argument("--k", type=int, default=K)
    ap.add_argument("--out", default=str(OUT))
    a = ap.parse_args()
    global OUT_DIR
    OUT_DIR = Path(a.out)
    prices = PriceTable.load("bench/suite/prices.anthropic.json")
    sonnet = prices.get("claude-sonnet-5-5")
    if a.estimate:
        tot = 0.0
        for name in SETS:
            w, idx, held, keep, esc = plan_run(name)
            inp = sum(estimate_tokens(prompt_for(w, idx, r, a.k).prefix + prompt_for(w, idx, r, a.k).suffix) for r in esc)
            usd = a.runs * (inp * sonnet.input + len(esc) * 60 * sonnet.output) / 1e6
            tot += usd
            print(f"{name:12s} escalated {len(esc):3d} of {len(held)}  ~{inp:,} input tokens per run  ~${usd:.3f} for {a.runs} runs")
        print(f"estimated total ~${tot:.3f} (no cache; the shared prefix is cacheable)")
        return 0
    if not a.yes:
        print("re-run with --yes to spend it")
        return 2
    backend = make_backend(SONNET)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    total = 0.0
    summary = []
    for name in SETS:
        w, idx, held, keep, esc = plan_run(name)
        gold = w.expected
        direct = json.loads((AGREE / f"{name}-answers.json").read_text())["plans"]["direct"]
        d_cost = next(r["cost_usd"] for r in json.loads((AGREE / f"{name}.json").read_text())["rows"] if r["plan"] == "direct")
        plain_cost = next(r["cost_usd"] for r in json.loads((PLAIN / f"{name}.json").read_text())["rows"] if r["plan"] == "direct")
        shots_cost = next(r["cost_usd"] for r in json.loads((SHOTS / f"{name}.json").read_text())["rows"] if r["plan"] == "direct+shots:4")
        runs = []
        for run in range(1, a.runs + 1):
            with ThreadPoolExecutor(8) as ex:
                res = list(ex.map(lambda r: (r, backend(prompt_for(w, idx, r, a.k))), esc))
            sonnet_usd, final, bad = 0.0, dict(keep), 0
            for r, c in res:
                sonnet_usd += prices.cost(c, "claude-sonnet-5-5")[0] or 0.0
                d = parse(c.text)
                if d is None:
                    bad += 1
                    d = data_of(direct, r.id)  # fall back to saved Sonnet direct answer
                final[r.id] = d
            ok = {i for i in held_ids(held) if correct(final.get(i), gold[i])}
            d_ok = {i for i in held_ids(held) if correct(data_of(direct, i), gold[i])}
            cost = plain_cost + shots_cost + sonnet_usd
            total += sonnet_usd
            runs.append({"run": run, "correct": len(ok), "direct_correct": len(d_ok), "net": len(ok) - len(d_ok),
                         "escalated": len(esc), "parse_failures": bad, "sonnet_usd": round(sonnet_usd, 5),
                         "gate_cost_usd": round(cost, 5), "direct_cost_usd": round(d_cost, 5),
                         "saving": round(1 - cost / d_cost, 4),
                         "passes": bool(len(d_ok) - len(ok) <= 2 and 1 - cost / d_cost >= 0.60),
                         "answers": {i: final.get(i) for i in held_ids(held)}})
        summary.append({"set": name, "n": len(held), "runs": [{k: v for k, v in x.items() if k != "answers"} for x in runs]})
        (OUT_DIR / f"{name}.json").write_text(json.dumps({"runs": runs}, indent=1) + "\n")
        for x in runs:
            print(f"{name:12s} run {x['run']}: gate {x['correct']} vs direct {x['direct_correct']} (net {x['net']:+d})  "
                  f"escalated {x['escalated']}  saving {x['saving']:.1%}  parse failures {x['parse_failures']}  "
                  f"{'PASS' if x['passes'] else 'fail'}")
    (OUT_DIR / "summary.json").write_text(json.dumps(summary, indent=1) + "\n")
    print(f"spend ${total:.4f}")
    return 0


def held_ids(held):
    return [r.id for r in held]


def correct(data, g):
    return data is not None and all(same_value(data.get(f), g.get(f)) for f in g)


if __name__ == "__main__":
    raise SystemExit(main())
