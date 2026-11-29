"""A free predictor for what grouping saves, tested against the live replays on record.

Model (all quantities a usage log gives you, plus the shared prefix):

    per-record cost, one call per record:  (F + r) * p_in + o * p_out
    per-record cost, groups of k:          (F / k + r) * p_in + o * p_out
    predicted saving:                      1 - grouped / direct

F is the shared prefix (instructions + schema) in tokens, r the rest of one request, o the output tokens per
record, k the records per request. F comes from the prompt as carpool builds it (chars / 4) times one calibration
constant, because chars / 4 undercounts real tokens.

WildChat triage is left out: its workload is committed as script and hashes only, so its prefix cannot be rebuilt offline.

Protocol (so the test is not circular): the constant is fitted on the five SYNTHETIC suite workloads, whose
true prefix lengths were measured with count_tokens (results/suite-api/cache-prefix-tokens.json), and then
applied unchanged to the REAL workloads. Real workloads are scored blind. Output tokens per record are taken from the
direct run in both arms (the model assumes grouping does not change them; the table shows how wrong that is).

    python bench/suite/savings_model.py --out results/model/savings-model.json
"""
from __future__ import annotations

import argparse
import json
import statistics
from pathlib import Path

from carpool.backends import estimate_tokens
from carpool.extract import build_prefix
from carpool.pricing import PriceTable
from carpool.schema import Schema
from carpool.workload import load_workload

RUNS = [  # (label, kind, report)
    ("invoices", "synthetic", "results/suite-api/invoices.json"),
    ("tickets", "synthetic", "results/suite-api/tickets.json"),
    ("contracts", "synthetic", "results/suite-api/contracts.json"),
    ("agent-fanout", "synthetic", "results/suite-api/agent-fanout.json"),
    ("lean-api", "synthetic", "results/suite-api/lean-api.json"),
    ("cuad run 1", "real", "results/real-api/cuad/cuad.json"),
    ("cuad run 2", "real", "results/real-api/cuad/cuad-repeat1.json"),
    ("cuad run 3", "real", "results/real-api/cuad/cuad-repeat2.json"),
    ("clinc150", "real", "results/real-api/clinc150/clinc150.json"),
    ("bfcl run 1", "real", "results/real-api/bfcl-simple/bfcl-simple.json"),
    ("bfcl run 2", "real", "results/real-api/bfcl-simple/bfcl-simple-repeat1.json"),
    ("bfcl run 3", "real", "results/real-api/bfcl-simple/bfcl-simple-repeat2.json"),
]
PREFIX_TOKENS = "results/suite-api/cache-prefix-tokens.json"


def rows(rep: dict) -> tuple:
    d = next(x for x in rep["rows"] if x["plan"] == "direct" and x["cache_state"] == "none")
    g = next(x for x in rep["rows"] if x["plan"] == "grouped" and x["cache_state"] == "none")
    return d, g


def prefix_chars_tokens(workload_file: str) -> float:
    w = load_workload(workload_file)
    return estimate_tokens(build_prefix(w.instructions, Schema(w.schema)))


def predict(F: float, d: dict, g: dict, p_in: float, p_out: float, out_ratio: float = 1.0) -> dict:
    n = d["n"]
    k = n / g["requests"]
    din, dout = d["input_tokens"] / n, d["output_tokens"] / n
    r = din - F
    direct = din * p_in + dout * p_out
    grouped = (F / k + r) * p_in + dout * out_ratio * p_out
    return {"k": round(k, 2), "F_tokens": round(F), "r_tokens": round(r), "o_tokens": round(dout, 1),
            "pred_saving": round(1 - grouped / direct, 4)}


def plan_cost(n: int, k: int, F: float, r: float, o: float, price, cache: bool = False, batch: bool = False,
              writers: int = 1, warm: bool = False, out_ratio: float = 1.0) -> float:
    """USD for n records in requests of k records: the shared prefix F is written once per `writers` concurrent
    first requests (cold) and read afterwards; batch takes `batch_discount` off everything. Cache hits inside a
    batch are best effort, so a cache+batch figure is the optimistic end."""
    reqs = -(-n // k)
    usd = 0.0
    for i in range(reqs):
        recs = min(k, n - i * k)
        pref_rate = price.input
        if cache:
            pref_rate = price.read if (warm or i >= writers) else price.write
        usd += (F * pref_rate + recs * r * price.input + recs * o * out_ratio * price.output) / 1e6
    return usd * (1 - price.batch_discount) if batch else usd


def predict_fewshot(out: str, prices_file: str, base_report: str, workload_file: str, n: int = 138, k: int = 10,
                    calibration_file: str = "results/model/savings-model.json") -> dict:
    """Predict every plan of the few-shot CLINC150 replay BEFORE it runs. F is chars/4 times the calibration fitted
    on the synthetic suite; r and o come from the existing clinc150 direct run (same utterances, no few-shot
    block), so nothing from the new workload's own run is used."""
    pt = PriceTable.load(prices_file).get("claude-sonnet-5-5")
    price = type("P", (), {"input": pt.input, "output": pt.output, "read": pt.cache_read if pt.cache_read is not None else 0.1 * pt.input,
                           "write": pt.cache_write if pt.cache_write is not None else 1.25 * pt.input,
                           "batch_discount": pt.batch_discount})
    c = json.loads(Path(calibration_file).read_text())["calibration"]["tokens_per_estimated_token"]
    base = json.loads(Path(base_report).read_text())
    d, g = rows(base)
    F_old = prefix_chars_tokens(base["provenance"]["workload_file"]) * c
    r = d["input_tokens"] / d["n"] - F_old
    o = d["output_tokens"] / d["n"]
    o_ratio = (g["output_tokens"] / g["n"]) / o
    F = prefix_chars_tokens(workload_file) * c
    plans = {
        "direct": dict(k=1), "direct+cache (cold)": dict(k=1, cache=True),
        "grouped": dict(k=k), "grouped+cache (cold)": dict(k=k, cache=True),
        "grouped+batch": dict(k=k, batch=True), "grouped+cache+batch (cache hits best effort)": dict(k=k, cache=True, batch=True),
    }
    res = {"inputs": {"F_tokens": round(F), "r_tokens": round(r), "o_tokens_per_record": round(o, 1), "k": k, "n": n,
                      "calibration": c, "r_o_from": base_report, "output_ratio_grouped_over_direct_in_base_run": round(o_ratio, 3),
                      "price": {"input": price.input, "output": price.output, "cache_read": price.read,
                                "cache_write": price.write, "batch_discount": price.batch_discount}},
           "plans": {}}
    ref = plan_cost(n, 1, F, r, o, price)
    for name, kw in plans.items():
        kk = kw.get("k", 1)
        base_kw = {x: v for x, v in kw.items() if x != "k"}
        row = {"cost_usd": round(plan_cost(n, kk, F, r, o, price, **base_kw), 4)}
        row["saving_vs_direct"] = round(1 - row["cost_usd"] / ref, 4)
        if kk > 1:  # the model as published assumes output per record is unchanged by grouping; the second figure carries the base run's output ratio
            row["cost_usd_with_base_output_ratio"] = round(plan_cost(n, kk, F, r, o, price, out_ratio=o_ratio, **base_kw), 4)
            ref_r = ref
            row["saving_with_base_output_ratio"] = round(1 - row["cost_usd_with_base_output_ratio"] / ref_r, 4)
        if base_kw.get("cache"):
            row["cost_usd_if_8_requests_write_the_cache"] = round(plan_cost(n, kk, F, r, o, price, writers=8, **base_kw), 4)
            row["cost_usd_warm"] = round(plan_cost(n, kk, F, r, o, price, warm=True, **base_kw), 4)
        res["plans"][name] = row
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    Path(out).write_text(json.dumps(res, indent=2) + "\n")
    return res


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--predict-fewshot", metavar="OUT", help="write predictions for the few-shot CLINC150 replay and exit")
    ap.add_argument("--prices", default="bench/suite/prices.anthropic.json")
    ap.add_argument("--out")
    a = ap.parse_args()
    if a.predict_fewshot:
        res = predict_fewshot(a.predict_fewshot, a.prices, "results/real-api/clinc150/clinc150.json",
                              "bench/suite/data/clinc150-fewshot/workload.json")
        print(json.dumps(res, indent=1))
        return 0
    price = PriceTable.load(a.prices).get("claude-sonnet-5-5")
    p_in, p_out = price.input, price.output
    truth = json.loads(Path(PREFIX_TOKENS).read_text())
    reps = {lab: json.loads(Path(f).read_text()) for lab, _, f in RUNS}
    est = {lab: prefix_chars_tokens(reps[lab]["provenance"]["workload_file"]) for lab, _, _ in RUNS}
    # calibration fitted on the synthetic workloads only
    ratios = [truth[lab]["claude-sonnet-5-5"] / est[lab] for lab, kind, _ in RUNS if kind == "synthetic"]
    c = statistics.median(ratios)
    out = {"calibration": {"tokens_per_estimated_token": round(c, 3), "fitted_on": "the 5 synthetic workloads",
                           "ratios": [round(x, 3) for x in ratios]}, "prices": {"input": p_in, "output": p_out}, "rows": []}
    print(f"calibration (count_tokens / chars-over-4), median of 5 synthetic: {c:.3f}  ratios {[round(x, 2) for x in ratios]}")
    print(f"{'workload':18s} {'kind':9s} {'k':>5s} {'F':>6s} {'r':>6s} {'out/rec':>7s}  {'predicted':>9s} {'measured':>9s} {'error':>7s} {'output tokens grouped/direct':>28s}")
    for lab, kind, f in RUNS:
        d, g = rows(reps[lab])
        F = est[lab] * c
        pr = predict(F, d, g, p_in, p_out)
        meas = 1 - (g["cost_usd"] / g["n"]) / (d["cost_usd"] / d["n"])
        oratio = (g["output_tokens"] / g["n"]) / (d["output_tokens"] / d["n"])
        with_out = predict(F, d, g, p_in, p_out, oratio)["pred_saving"]
        row = {"workload": lab, "kind": kind, **pr, "measured_saving": round(meas, 4), "error": round(pr["pred_saving"] - meas, 4),
               "output_ratio_grouped_over_direct": round(oratio, 3), "pred_saving_with_measured_output": with_out,
               "error_with_measured_output": round(with_out - meas, 4), "report": f}
        out["rows"].append(row)
        print(f"{lab:18s} {kind:9s} {pr['k']:5.1f} {pr['F_tokens']:6d} {pr['r_tokens']:6d} {pr['o_tokens']:7.1f}  {pr['pred_saving']:9.1%} {meas:9.1%} {row['error']:+7.1%} {oratio:28.2f}")
    for kind in ("synthetic", "real"):
        es = [abs(r["error"]) for r in out["rows"] if r["kind"] == kind]
        e2 = [abs(r["error_with_measured_output"]) for r in out["rows"] if r["kind"] == kind]
        out[f"mae_{kind}"] = round(statistics.mean(es), 4)
        out[f"mae_{kind}_with_measured_output"] = round(statistics.mean(e2), 4)
        print(f"{kind}: mean absolute error {statistics.mean(es):.1%}  (with the measured output change: {statistics.mean(e2):.1%})")
    if a.out:
        Path(a.out).parent.mkdir(parents=True, exist_ok=True)
        Path(a.out).write_text(json.dumps(out, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
