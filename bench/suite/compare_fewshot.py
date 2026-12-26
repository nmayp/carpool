"""Compare the savings model's pre-registered few-shot predictions (results/model/fewshot-predictions.json,
committed before the live run) with the live replay.

    python bench/suite/compare_fewshot.py results/real-api/clinc150-fewshot/clinc150-fewshot.json \
        results/model/fewshot-predictions.json --out results/model/fewshot-out-of-sample.json
"""
import json
import sys
from pathlib import Path

PLAN = {"direct": ("direct", "none"), "direct+cache (cold)": ("direct+cache", "cold"), "grouped": ("grouped", "none"),
        "grouped+cache (cold)": ("grouped+cache", "cold"), "grouped+batch": ("grouped+batch", "none"),
        "grouped+cache+batch (cache hits best effort)": ("grouped+cache+batch", "cold")}


def main(rep_file, pred_file, out=None):
    rep, pred = json.loads(Path(rep_file).read_text()), json.loads(Path(pred_file).read_text())
    rows = {(r["plan"], r["cache_state"]): r for r in rep["rows"]}
    ref = rows[("direct", "none")]["cost_usd"]
    out_rows, e1, e2 = [], [], []
    for name, p in pred["plans"].items():
        m = rows[PLAN[name]]
        meas = 1 - m["cost_usd"] / ref
        row = {"plan": name, "predicted_cost_usd": p["cost_usd"], "measured_cost_usd": m["cost_usd"],
               "predicted_saving": p["saving_vs_direct"], "measured_saving": round(meas, 4),
               "error_pts": round(100 * (p["saving_vs_direct"] - meas), 1)}
        if "saving_with_base_output_ratio" in p:
            row["predicted_saving_with_base_output_ratio"] = p["saving_with_base_output_ratio"]
            row["error_with_base_output_ratio_pts"] = round(100 * (p["saving_with_base_output_ratio"] - meas), 1)
            e2.append(abs(row["error_with_base_output_ratio_pts"]))
        if name != "direct":
            e1.append(abs(row["error_pts"]))
        row["measured_correct"] = f'{m["correct"]}/{m["n"]}'
        out_rows.append(row)
    d, g = rows[("direct", "none")], rows[("grouped", "none")]
    res = {"rows": out_rows, "mean_abs_error_pts_all_plans_but_direct": round(sum(e1) / len(e1), 1),
           "mean_abs_error_pts_grouped_plans_with_base_output_ratio": round(sum(e2) / len(e2), 1),
           "measured_output_ratio_grouped_over_direct": round(g["output_tokens"] / d["output_tokens"], 3),
           "measured_input_tokens_per_direct_request": round(d["input_tokens"] / d["n"]),
           "source": [rep_file, pred_file]}
    for r in out_rows:
        print(r)
    print({k: v for k, v in res.items() if k != "rows"})
    if out:
        Path(out).write_text(json.dumps(res, indent=2) + "\n")


if __name__ == "__main__":
    a = sys.argv[1:]
    main(a[0], a[1], a[a.index("--out") + 1] if "--out" in a else None)
