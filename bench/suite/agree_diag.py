"""Diagnose `grouped+routed:agree` from the answers saved by replay_capture.py.

    python bench/suite/agree_diag.py results/real-api/agree --out results/real-api/agree/diagnostic.json

Per dataset: correct counts, the escalation share, an estimated cost split, how many of the records plain `routed`
got wrong that `agree` got right, and how many wrong answers were accepted because both cheap passes gave the same
value (an accepted record's data is the grouped pass's; accepted means the single pass matched it on every field).
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from carpool.extract import same_value
from carpool.workload import load_workload

AGREE = "grouped+routed:agree"
DATASETS = ["clinc150", "bfcl-simple", "cuad", "banking77", "bfcl-simple-repeat1", "banking77-repeat1"]


def right(rec: dict, gold: dict) -> bool:
    return bool(rec["ok"] and rec["data"] is not None and all(same_value(rec["data"].get(f), gold.get(f)) for f in gold))


def short(v, n=110):
    s = json.dumps(v, ensure_ascii=False)
    return s if len(s) <= n else s[: n - 1] + "…"


def diagnose(dirp: Path, name: str, examples: int = 5) -> dict:
    ans = json.loads((dirp / f"{name}-answers.json").read_text())["plans"]
    rep = json.loads((dirp / f"{name}.json").read_text())
    w = load_workload(rep["provenance"]["workload_file"])
    text = {r.id: r.text for r in w.records}
    gold = {i: e for i, e in w.expected.items() if i in ans["direct"]}
    ok = {p: {i: right(ans[p][i], gold[i]) for i in gold} for p in ans}
    rows = {(x["plan"], x["cache_state"]): x for x in rep["rows"]}
    ag, ro, di = ans[AGREE], ok["routed"], ok["direct"]
    n = len(gold)
    accepted = [i for i in gold if ag[i]["route"] == "agree"]
    escalated = [i for i in gold if ag[i]["route"] == "escalated"]
    routed_wrong = [i for i in gold if not ro[i]]
    fixed = [i for i in routed_wrong if ok[AGREE][i]]
    shared_wrong = [i for i in accepted if not ok[AGREE][i]]
    esc_wrong = [i for i in escalated if not ok[AGREE][i]]
    new_loss = [i for i in gold if ro[i] and not ok[AGREE][i]]
    # models in each plan's request count: Sonnet requests in the agree plan are one-record escalations
    a = rows[(AGREE, "none")]
    d = rows[("direct", "none")]
    per_strong = d["cost_usd"] / d["requests"]  # one-record Sonnet call, as in direct
    strong_n = a["models"].get("claude-sonnet-5-5", 0)
    strong_usd = strong_n * per_strong
    out = {
        "dataset": name, "n": n,
        "correct": {p: sum(ok[p].values()) for p in ("direct", "grouped", "routed", AGREE)},
        "cost_usd": {p: rows[(p, "none")]["cost_usd"] for p in ("direct", "grouped", "routed", AGREE)},
        "cost_per_correct_vs_direct": {
            p: round(rows[(p, "none")]["cost_per_correct"] / d["cost_per_correct"] - 1, 4)
            for p in ("grouped", "routed", AGREE)},
        "recommendation": rep["recommendation"].get("plan") if isinstance(rep.get("recommendation"), dict) else rep.get("recommendation"),
        "accepted_by_agreement": len(accepted), "escalated": len(escalated),
        "escalation_rate": round(len(escalated) / n, 4),
        "escalation_rate_assumed_by_estimator": 0.2,
        "requests": {"total": a["requests"], "haiku": a["models"].get("claude-haiku-5-5", 0), "sonnet": strong_n,
                     "retry_requests": a["retry_requests"]},
        "cost_split_estimate_usd": {"escalations_sonnet": round(strong_usd, 4),
                                    "cheap_passes_haiku": round(a["cost_usd"] - strong_usd, 4),
                                    "basis": "escalation cost = Sonnet requests x direct's cost per request"},
        "routed_wrong": len(routed_wrong), "fixed_by_agree": len(fixed),
        "routed_wrong_still_wrong_in_agree": len(routed_wrong) - len(fixed),
        "wrong_accepted_shared_by_both_cheap_passes": len(shared_wrong),
        "wrong_after_escalation_to_sonnet": len(esc_wrong),
        "routed_right_but_agree_wrong": len(new_loss),
        "direct_wrong": sum(not v for v in di.values()),
        "shared_wrong_also_wrong_in_direct": sum(1 for i in shared_wrong if not di[i]),
        "escalated_and_sonnet_wrong_in_direct_too": sum(1 for i in esc_wrong if not di[i]),
        "examples_shared_wrong": [{"id": i, "text": text[i][:160], "gold": short(gold[i]),
                                   "both_cheap_passes_said": short(ag[i]["data"]),
                                   "direct_sonnet_said": short(ans["direct"][i]["data"])} for i in shared_wrong[:examples]],
        "examples_fixed": [{"id": i, "text": text[i][:160], "gold": short(gold[i]), "routed_said": short(ans["routed"][i]["data"]),
                            "agree_final": short(ag[i]["data"]), "route": ag[i]["route"]} for i in fixed[:3]],
    }
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("dir")
    ap.add_argument("--out")
    a = ap.parse_args()
    res = [diagnose(Path(a.dir), n) for n in DATASETS if (Path(a.dir) / f"{n}-answers.json").exists()]
    for r in res:
        print(r["dataset"], r["correct"], "esc", r["escalation_rate"], "routed_wrong", r["routed_wrong"], "fixed", r["fixed_by_agree"],
              "shared_wrong", r["wrong_accepted_shared_by_both_cheap_passes"], "esc_wrong", r["wrong_after_escalation_to_sonnet"],
              "new_loss", r["routed_right_but_agree_wrong"])
    if a.out:
        Path(a.out).write_text(json.dumps(res, indent=1, ensure_ascii=False) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
