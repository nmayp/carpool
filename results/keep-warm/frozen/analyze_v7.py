"""Analyze the keep-warm test (v7) by the frozen rule: paired bootstrap lower bounds per family and overall, lost passes.
A chat's cost: Claude Code's list price from its last result before the grade message, plus keep-warm's refreshes
logged before that message, at Sonnet 5.6 list rates (Claude Code's result leaves them out)."""
import json
import random
from collections import defaultdict
from pathlib import Path

B = Path(__file__).resolve().parent
R = [json.loads(l) for l in open(B / "results-v7.jsonl")]
RATE = {"in": 2e-6, "read": 0.10e-6, "w1h": 4e-6, "w5m": 2.5e-6, "out": 10e-6}  # Sonnet 5.6 list, per token


def refreshes(r):
    out = []
    for l in r["log"]:
        x = json.loads(l)
        if "read" in x and x["at"] < r["t_grade"]:
            out.append(x)
    return out


def refresh_cost(r):
    return sum(x["in"] * RATE["in"] + x["read"] * RATE["read"] + x["write"] * RATE["w5m"] + x["out"] * RATE["out"]
               for x in refreshes(r))


def cost(r):
    return sum(v["cost"] for v in r["steps"].values()) + refresh_cost(r)


def check(r):
    tok = sum(sum(v[k] * RATE[k] for k in RATE) for v in r["steps"].values())
    c = sum(v["cost"] for v in r["steps"].values())
    return abs(tok - c) <= 0.01 * c + 1e-6


def passes(r):
    return {json.loads(l)["task"]: json.loads(l)["pass"] for l in r["grade_text"]}


pairs = defaultdict(dict)
for r in R:
    pairs[r["pair"]]["base" if r["arm"] == r["base"] else "all"] = r
full = {k: v for k, v in pairs.items() if len(v) == 2}


def stats(keys, draws=10_000, seed=7):
    def agg(ks):
        cb = sum(cost(full[k]["base"]) for k in ks); ca = sum(cost(full[k]["all"]) for k in ks)
        pb = sum(sum(passes(full[k]["base"]).values()) for k in ks); pa = sum(sum(passes(full[k]["all"]).values()) for k in ks)
        s = 1 - ca / cb
        cpp = 1 - (ca / pa) / (cb / pb) if pa and pb else float("nan")
        return s, cpp, cb, ca, pb, pa
    s, cpp, cb, ca, pb, pa = agg(keys)
    rng = random.Random(seed)
    bs, bc = [], []
    for _ in range(draws):
        ks = [rng.choice(keys) for _ in keys]
        x = agg(ks); bs.append(x[0]); bc.append(x[1])
    bs.sort(); bc.sort()
    lost = [(k, t) for k in keys for t, ok in passes(full[k]["base"]).items() if ok and not passes(full[k]["all"])[t]]
    gained = [(k, t) for k in keys for t, ok in passes(full[k]["all"]).items() if ok and not passes(full[k]["base"])[t]]
    return {"pairs": len(keys), "saving": round(s, 4), "low95": round(bs[int(0.05 * draws)], 4),
            "cpp": round(cpp, 4), "cpp_low95": round(bc[int(0.05 * draws)], 4), "base_usd": round(cb, 2),
            "all_usd": round(ca, 2), "refresh_usd": round(sum(refresh_cost(full[k]["all"]) for k in keys), 4),
            "passes_base": pb, "passes_all": pa, "lost": lost, "gained": gained}


out = {"rows": len(R), "pairs": len(full), "token_check_failed": [r["chat"] for r in R if not check(r)],
       "hold_failed": [r["chat"] for r in R if r["hold_failed"]],
       "refreshes": {r["chat"]: [(x["n"], x["read"], x["write"]) for x in refreshes(r)] for r in R if r["arm"] != r["base"]},
       "families": {}}
for fam in ("lean-long", "lean-short"):
    ks = sorted(k for k in full if full[k]["base"]["family"] == fam)
    if ks:
        out["families"][fam] = stats(ks)
out["overall"] = stats(sorted(full))
n = sum(len(full[k]["base"]["tasks"]) for k in full)
out["exercise_pairs"] = n
out["lost_bound_alone"] = round(1 - 0.05 ** (1 / n), 4) if n else None
out["lost_bound_pooled_v4_v6"] = round(1 - 0.05 ** (1 / (n + 320)), 4)
fams = [v for v in out["families"].values()] + [out["overall"]]
out["meets_rule"] = len(out["families"]) == 2 and all(v["low95"] >= 0.15 and v["cpp_low95"] >= 0.15 and not v["lost"] for v in fams)
print(json.dumps(out, indent=1))
