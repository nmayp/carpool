"""The stack-confirm goal gate per task family, from `local_paired_report` outputs (local-model measurement).

A stack arm meets the goal in a family if, on the same task-seed pairs as A: acceptance is at least 90%; U per accepted task
at p = 0 is at least 25% below A's (point estimate; 90% interval reported); and it has 0 paired regressions against A.
C (A reseeded) is reported as the null. A family where A accepts under 90% is flagged: the strict count is not meaningful.

    python -m bench.optimizer_lab.stack_gate --family bugfix=R1.json --family implement=R2.json --family large=R3.json \
        --out bench/optimizer_lab/results/stack-gate.json
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

MIN_ACCEPT, MIN_SAVING = 0.90, 25.0


def family_gate(report):
    rows = {}
    a = report["A"]
    for arm in report["arms"]:
        if arm == "A":
            continue
        tag = arm + ("_null" if arm == "C" else "")
        paired, saving = report[f"paired_{tag}_vs_A"], report[f"{tag}_saving_vs_A"]
        x = report[arm]
        pct = saving["u_p0_per_accepted"]["pct"]
        row = {"acceptance": x["acceptance"], "accepted": x["accepted"], "episodes": x["episodes"],
               "u_per_accepted": x["u_p0_per_accepted"], "saving_per_accepted_pct": pct,
               "saving_interval_90": saving["u_p0_per_accepted"]["interval_90"],
               "saving_accepted_in_both_pct": saving["u_p0_accepted_in_both"]["pct"],
               "regressions": len(paired["regressions"]), "improvements": len(paired["improvements"]),
               "regressed_pairs": paired["regressions"], "sign_p": paired["sign_test_p_harm"],
               "thinking_per_episode": round(x["thinking_tokens"] / x["episodes"], 1),
               "stop_hook_nudges": x.get("stop_hook_nudges"), "capped_chars": x.get("capped_chars")}
        if arm != "C":
            row["meets_goal"] = (x["acceptance"] >= MIN_ACCEPT and pct is not None and pct >= MIN_SAVING
                                 and not paired["regressions"])
        rows[arm] = row
    return {"A": {"acceptance": a["acceptance"], "accepted": a["accepted"], "episodes": a["episodes"],
                  "u_per_accepted": a["u_p0_per_accepted"], "thinking_per_episode": round(a["thinking_tokens"] / a["episodes"], 1)},
            "baseline_below_90": a["acceptance"] < MIN_ACCEPT, "incomplete_runs_left_out": report.get("incomplete_runs_left_out"),
            "arms": rows}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--family", action="append", required=True, help="NAME=REPORT.json")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    fams = {}
    for spec in args.family:
        name, path = spec.split("=", 1)
        fams[name] = family_gate(json.loads(Path(path).read_text()))
    arms = sorted({a for f in fams.values() for a in f["arms"] if a != "C"})
    result = {"label": "local-model measurement (paired, open model), not replay", "min_acceptance": MIN_ACCEPT,
              "min_saving_pct": MIN_SAVING, "families": fams,
              "meets_goal_in_every_family": {a: all(f["arms"].get(a, {}).get("meets_goal") for f in fams.values()) for a in arms}}
    text = json.dumps(result, indent=1)
    if args.out:
        args.out.write_text(text + "\n")
    for name, f in fams.items():
        print(f"{name}: A {f['A']['accepted']}/{f['A']['episodes']}, U/acc {f['A']['u_per_accepted']}")
        for arm, r in f["arms"].items():
            print(f"  {arm:5s} {r['accepted']}/{r['episodes']} saving {r['saving_per_accepted_pct']}% {r['saving_interval_90']} "
                  f"reg {r['regressions']} imp {r['improvements']} think/ep {r['thinking_per_episode']} "
                  f"nudges {r['stop_hook_nudges']} goal {r.get('meets_goal')}")
    print("meets goal in every family:", result["meets_goal_in_every_family"])


if __name__ == "__main__":
    main()
