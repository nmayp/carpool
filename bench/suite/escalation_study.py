"""Can a rule or an audit keep routing's quality? Replays escalation policies from saved answers.

    # 1. Haiku on each dataset's TUNING split (live, about $0.03 in all), saved for the rules to learn from:
    ANTHROPIC_API_KEY=... python bench/suite/escalation_study.py collect results/real-api/escalation
    # 2. offline: learn each rule on the tuning answers, replay it on the held-out records
    python bench/suite/escalation_study.py analyse results/real-api/escalation --out results/real-api/escalation/study.json

Held-out inputs are the per-record answers saved by replay_capture.py (results/real-api/agree/): `routed` is Haiku
grouped by 10, `direct` is Sonnet one record per request. Escalating a record means taking Sonnet's saved direct answer,
which is what a one-record escalation request produces; escalation cost is Sonnet requests times direct's cost per request.
Quality is correct records against the gold labels, compared with direct's in the same run.
"""
from __future__ import annotations

import json
import random
import sys
from pathlib import Path

from carpool.extract import extract, same_value
from carpool.pricing import PriceTable
from carpool.replay import _price, split
from carpool.workload import load_workload

RUNS = [("clinc150", "clinc150"), ("bfcl-simple", "bfcl-simple"), ("bfcl-simple-repeat1", "bfcl-simple"),
        ("cuad", "cuad"), ("banking77", "banking77"), ("banking77-repeat1", "banking77")]
AGREE = Path("results/real-api/agree")


def right(rec, gold):
    return bool(rec["ok"] and rec["data"] is not None and all(same_value(rec["data"].get(f), gold.get(f)) for f in gold))


def collect(outdir):
    from carpool.backends import make_backend
    prices = PriceTable.load("bench/suite/prices.anthropic.json")
    Path(outdir).mkdir(parents=True, exist_ok=True)
    total = 0.0
    for ds in ("clinc150", "bfcl-simple", "cuad", "banking77"):
        w = load_workload(f"bench/suite/data/{ds}/workload.json")
        tune, _ = split(w.records, 0.7, 0)
        res = extract(tune, w.instructions, w.schema, make_backend("anthropic:claude-haiku-5-5"), checks=w.checks,
                      group_key=w.group_key, max_batch=10, retries=2)
        usd, _ = _price(res, prices)
        total += usd or 0
        out = {i: {"data": r.data, "ok": r.ok, "len": len(next(x.text for x in tune if x.id == i)),
                   "gold": w.expected[i]} for i, r in res.records.items()}
        Path(outdir, f"{ds}-tuning-haiku.json").write_text(json.dumps({"cost_usd": usd, "records": out}, indent=1, default=str))
        print(ds, len(tune), "tuning records, haiku cost", usd)
    print("total", round(total, 4))


def sig(data, fields):
    """What a cheap answer looks like, coarsely: the value itself for one field, which fields are null otherwise."""
    if data is None:
        return "none"
    if len(fields) == 1:
        return json.dumps(data.get(fields[0]), sort_keys=True)
    return "|".join("N" if data.get(f) is None else "V" for f in fields)


def learn_len(rows, max_fail=0.3):  # same rule as carpool.replay.calibrate_threshold
    rows = sorted(rows)
    for i in range(len(rows)):
        tail = rows[i:]
        if len(tail) >= 3 and sum(f for _, f in tail) / len(tail) > max_fail:
            return rows[i][0]
    return None


def analyse(outdir, out=None):
    study = []
    for name, ds in RUNS:
        w = load_workload(f"bench/suite/data/{ds}/workload.json")
        fields = list(w.schema["properties"])
        tun = json.loads(Path(outdir, f"{ds}-tuning-haiku.json").read_text())["records"]
        ans = json.loads((AGREE / f"{name}-answers.json").read_text())["plans"]
        rep = json.loads((AGREE / f"{name}.json").read_text())
        rows = {(x["plan"], x["cache_state"]): x for x in rep["rows"]}
        text = {r.id: r.text for r in w.records}
        ids = list(ans["direct"])
        gold = {i: w.expected[i] for i in ids}
        H = {i: right(ans["routed"][i], gold[i]) for i in ids}      # Haiku (cascade only on failures)
        S = {i: right(ans["direct"][i], gold[i]) for i in ids}      # Sonnet, one record per request
        n = len(ids)
        d = rows[("direct", "none")]
        per_strong = d["cost_usd"] / d["requests"]
        haiku_cost = rows[("routed", "none")]["cost_usd"]
        tune_fail = [(t["len"], (not t["ok"]) or not right(t, t["gold"])) for t in tun.values()]
        thr = learn_len(tune_fail)
        by = {}
        for t in tun.values():
            k = sig(t["data"], fields)
            c = by.setdefault(k, [0, 0]); c[0] += 1; c[1] += int(not right(t, t["gold"]))
        risky = {k for k, (m, bad) in by.items() if m >= 2 and bad / m >= 0.5}
        agree_esc = {i for i in ids if ans["grouped+routed:agree"][i]["route"] == "escalated"}
        rules = {
            "length rule (learned on tuning)": {i for i in ids if thr is not None and len(text[i]) >= thr},
            "risky-answer rule (learned on tuning)": {i for i in ids if sig(ans["routed"][i]["data"], fields) in risky},
            "agree (two Haiku passes)": agree_esc,
        }
        rules["length or risky answer"] = rules["length rule (learned on tuning)"] | rules["risky-answer rule (learned on tuning)"]
        rng = random.Random(0)

        def evaluate(esc):
            correct = sum(S[i] if i in esc else H[i] for i in ids)
            if "agree (two Haiku passes)" and esc is agree_esc:
                cost = rows[("grouped+routed:agree", "none")]["cost_usd"]
                correct = sum(1 for i in ids if ans["grouped+routed:agree"][i] and right(ans["grouped+routed:agree"][i], gold[i]))
            else:
                cost = haiku_cost + len(esc) * per_strong
            return correct, round(cost, 4)

        res = {"run": name, "n": n, "direct": {"correct": sum(S.values()), "cost_usd": d["cost_usd"]},
               "haiku_only": {"correct": sum(H.values()), "cost_usd": haiku_cost}, "threshold_chars": thr,
               "risky_answers": sorted(risky)[:10], "policies": {}}
        for label, esc in rules.items():
            c, usd = evaluate(esc)
            # random escalation of the same number of records, expected value (exact: each record equally likely)
            p = len(esc) / n
            rc = sum(p * S[i] + (1 - p) * H[i] for i in ids)
            res["policies"][label] = {"escalated": len(esc), "share": round(p, 3), "correct": c, "cost_usd": usd,
                                      "cost_vs_direct": round(usd / d["cost_usd"] - 1, 3),
                                      "random_escalation_same_share_expected_correct": round(rc, 1),
                                      "wrong_haiku_answers_it_escalated": sum(1 for i in esc if not H[i]),
                                      "haiku_wrong_total": sum(not v for v in H.values())}
        # random audit: Sonnet re-answers a fraction p of Haiku's answers, chosen at random
        res["random_audit_expected"] = []
        for p in (0.1, 0.25, 0.5, 0.75, 1.0):
            usd = haiku_cost + p * n * per_strong
            res["random_audit_expected"].append({"share_sonnet": p, "correct": round(sum(p * S[i] + (1 - p) * H[i] for i in ids), 1),
                                                 "cost_vs_direct": round(usd / d["cost_usd"] - 1, 3)})
        # audit as a go/no-go gate: sample m records, Sonnet re-answers, adopt routing only if Haiku disagrees with
        # Sonnet on at most `tol` of them (Wilson 95% upper bound below tol_ub). 2000 random samples.
        agree_hs = {i: same_value_rec(ans["routed"][i], ans["direct"][i]) for i in ids}
        res["audit_gate"] = {}
        for m in (30, 60):
            adopt, loss = 0, []
            for _ in range(2000):
                s = rng.sample(ids, min(m, n))
                dis = sum(not agree_hs[i] for i in s)
                if wilson_upper(dis, len(s)) <= 0.05:
                    adopt += 1
            res["audit_gate"][f"m={m}"] = {"share_of_samples_that_adopt_routing": round(adopt / 2000, 3),
                                           "true_disagreement_rate": round(sum(not v for v in agree_hs.values()) / n, 3),
                                           "audit_cost_vs_direct": round(m * per_strong / d["cost_usd"], 3)}
        study.append(res)
        print(name, "direct", res["direct"]["correct"], "haiku", res["haiku_only"]["correct"], "thr", thr,
              {k: (v["escalated"], v["correct"], v["cost_vs_direct"]) for k, v in res["policies"].items()})
    if out:
        Path(out).write_text(json.dumps(study, indent=1) + "\n")


def same_value_rec(a, b):
    if not (a["ok"] and b["ok"]) or a["data"] is None or b["data"] is None:
        return False
    return all(same_value(a["data"].get(f), b["data"].get(f)) for f in set(a["data"]) | set(b["data"]))


def wilson_upper(k, n, z=1.96):
    p = k / n
    den = 1 + z * z / n
    return (p + z * z / (2 * n) + z * (p * (1 - p) / n + z * z / (4 * n * n)) ** 0.5) / den


if __name__ == "__main__":
    cmd, outdir = sys.argv[1], sys.argv[2]
    if cmd == "collect":
        collect(outdir)
    else:
        analyse(outdir, sys.argv[sys.argv.index("--out") + 1] if "--out" in sys.argv else None)
