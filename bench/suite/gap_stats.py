"""Summarise direct vs direct-unchecked over several replay reports: per-run gap D = direct - unchecked, a t
interval on the mean, a sign test, and how often each record flips. Usage: gap_stats.py OUT.json REPORT.json..."""
import json, math, statistics, sys
from collections import Counter

T975 = {1: 12.706, 2: 4.303, 3: 3.182, 4: 2.776, 5: 2.571, 6: 2.447}
out, files = sys.argv[1], sys.argv[2:]
runs, flips = [], Counter()
for f in files:
    d = json.load(open(f))
    row = {r["plan"]: r for r in d["rows"] if r["cache_state"] == "none"}
    a, b = row["direct"], row["direct-unchecked"]
    runs.append({"file": f.split("/")[-1], "direct": a["correct"], "unchecked": b["correct"], "D": a["correct"] - b["correct"],
                 "direct_retry_requests": a["retry_requests"], "direct_unresolved": a["unresolved"],
                 "unchecked_unresolved": b["unresolved"], "cost_usd": round(a["cost_usd"] + b["cost_usd"], 4)})
    for rid in b["regressions"] + b["improvements"]:
        flips[rid] += 1
D = [r["D"] for r in runs]
n, m = len(D), statistics.mean(D)
sd = statistics.stdev(D)
h = T975[n - 1] * sd / math.sqrt(n)
sc = [r[k] for r in runs for k in ("direct", "unchecked")]
res = {"runs": runs, "D": D, "mean_D": round(m, 2), "sd_D": round(sd, 2), "t95_interval_mean_D": [round(m - h, 2), round(m + h, 2)],
       "n_positive": sum(x > 0 for x in D), "n_negative": sum(x < 0 for x in D),
       "single_plan_scores": {"direct": [r["direct"] for r in runs], "unchecked": [r["unchecked"] for r in runs],
                              "sd_all": round(statistics.stdev(sc), 2), "range_all": [min(sc), max(sc)]},
       "records_differing_between_plans_in_runs": dict(flips.most_common())}
json.dump(res, open(out, "w"), indent=1)
print(json.dumps(res, indent=1))
