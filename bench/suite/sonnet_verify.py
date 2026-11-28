"""X5: Sonnet as verifier. Haiku's answer (the saved `direct+shots:4` answers of x2-shots run 1, so no new Haiku calls)
goes to Sonnet 5.5 with the record. Sonnet replies `ok` or a corrected answer. The final answer is Haiku's when Sonnet says
ok, Sonnet's correction otherwise. Scored on the same held-out records as direct. The shared prefix (instructions and
schema) is sent as a cacheable block, so the cache can serve it after the first record.

    PYTHONPATH=. python bench/suite/sonnet_verify.py --estimate
    ANTHROPIC_API_KEY=... PYTHONPATH=. python bench/suite/sonnet_verify.py --out DIR --yes
"""
from __future__ import annotations

import argparse
import json
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from carpool.backends import estimate_tokens, make_backend
from carpool.extract import Schema, build_prefix, build_prompt, same_value
from carpool.pricing import PriceTable
from carpool.replay import split
from carpool.types import CachedPrompt
from carpool.workload import load_workload

SETS = ["clinc150", "bfcl-simple", "cuad", "banking77"]
SAVED = Path("results/real-api/routing-modifier/x2-shots")
PLAN = "direct+shots:4"
VERIFIER = "anthropic:claude-sonnet-5-5"
MAX_LOSS, MIN_SAVING = 2, 0.60


def correct(data, gold):
    return bool(data is not None and all(same_value(data.get(f), gold.get(f)) for f in gold))


def parse_reply(text: str):
    m = re.search(r"\{.*\}", text, re.S)
    try:
        return json.loads(m.group(0)) if m else None
    except json.JSONDecodeError:
        return None


def verify_prompt(w, rec, haiku_data) -> CachedPrompt:
    sch = Schema(w.schema)
    prefix = (f"A cheaper model answered a classification or extraction task. Check its answer for this record.\n\n"
              f"Task given to the cheaper model:\n{w.instructions.strip()}\n\nOutput schema:\n{sch.text()}\n\n"
              'Reply with JSON only. If the answer is right, reply {"verdict": "ok"}. If it is wrong, reply '
              '{"verdict": "fix", "answer": <the corrected object matching the schema>}.')
    suffix = (f"\nRecord:\n{rec.text}\n\nCheaper model's answer:\n{json.dumps(haiku_data, ensure_ascii=False)}\n")
    return CachedPrompt(prefix, suffix)


def run_set(name: str, backend, prices: PriceTable, workers: int = 8) -> dict:
    w = load_workload(f"bench/suite/data/{name}/workload.json")
    tune, held = split(w.records, 0.7, 0)
    saved = json.loads((SAVED / f"{name}-answers.json").read_text())["plans"][PLAN]
    haiku = {r.id: (saved.get(r.id) or {}).get("data") for r in held}

    def one(rec):
        h = haiku[rec.id]
        c = backend(verify_prompt(w, rec, h))
        return rec.id, c

    with ThreadPoolExecutor(workers) as ex:
        results = list(ex.map(one, held))
    final, rows, cost, parse_fail, changed = {}, [], 0.0, 0, 0
    for rid, c in results:
        cost += prices.cost(c, "claude-sonnet-5-5")[0] or 0.0
        rep = parse_reply(c.text)
        if rep is None:
            parse_fail += 1
            final[rid] = haiku[rid]
            continue
        if rep.get("verdict") == "fix" and isinstance(rep.get("answer"), dict):
            final[rid] = rep["answer"]
            changed += 1
        else:
            final[rid] = haiku[rid]
    gold = w.expected
    h_ok = {r.id for r in held if correct(haiku[r.id], gold[r.id])}
    f_ok = {r.id for r in held if correct(final[r.id], gold[r.id])}
    direct = json.loads(Path(f"results/real-api/agree/{name}-answers.json").read_text())["plans"]["direct"]
    s_ok = {r.id for r in held if correct((direct.get(r.id) or {}).get("data"), gold[r.id])}
    return {"set": name, "n": len(held), "haiku_shots4_correct": len(h_ok), "verified_correct": len(f_ok),
            "sonnet_direct_correct": len(s_ok), "sonnet_changed": changed, "parse_failures": parse_fail,
            "net_vs_direct": len(f_ok) - len(s_ok), "won_back": len(f_ok - h_ok) , "broke": len(h_ok - f_ok),
            "verifier_cost_usd": round(cost, 5), "answers": {rid: final[rid] for rid in final}, "verdicts": {rid: c.text[:200] for rid, c in results}}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="results/real-api/routing-modifier/x5-verify")
    ap.add_argument("--sets", default=",".join(SETS))
    ap.add_argument("--estimate", action="store_true")
    ap.add_argument("--yes", action="store_true")
    a = ap.parse_args()
    prices = PriceTable.load("bench/suite/prices.anthropic.json")
    if a.estimate:
        tot = 0.0
        for name in a.sets.split(","):
            w = load_workload(f"bench/suite/data/{name}/workload.json")
            _, held = split(w.records, 0.7, 0)
            sonnet = prices.get("claude-sonnet-5-5")
            inp = out = 0
            for r in held:
                t = estimate_tokens(verify_prompt(w, r, {}).prefix) + estimate_tokens(verify_prompt(w, r, {}).suffix) + 150
                inp += t
                out += 10
            usd = (inp * sonnet.input + out * sonnet.output) / 1e6
            tot += usd
            print(f"{name:12s} {len(held)} verifications, ~{inp:,} input tokens (prefix cached after the first), ~${usd:.3f} (no cache)")
        print(f"estimated total ~${tot:.3f} (upper bound: cache reads are cheaper)")
        return 0
    if not a.yes:
        print("re-run with --yes to spend it")
        return 2
    backend = make_backend(VERIFIER)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    total = 0.0
    for name in a.sets.split(","):
        r = run_set(name, backend, prices)
        total += r["verifier_cost_usd"]
        (out / f"{name}.json").write_text(json.dumps(r, indent=1) + "\n")
        print(f"{name:12s} haiku+shots4 {r['haiku_shots4_correct']}/{r['n']}  verified {r['verified_correct']}  sonnet direct {r['sonnet_direct_correct']}  "
              f"changed {r['sonnet_changed']}  net {r['net_vs_direct']:+d}  won {r['won_back']} broke {r['broke']}  verifier ${r['verifier_cost_usd']:.4f}")
    print(f"spend ${total:.4f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
