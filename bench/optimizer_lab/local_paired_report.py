"""Aggregate a local_paired work directory into the paired report (aggregates only; task IDs are public fixture names).

    python -m bench.optimizer_lab.local_paired_report WORK --out bench/optimizer_lab/results/local-thinking-drop.json
"""
from __future__ import annotations

import argparse
import json
import math
import random
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path


def load(work: Path):
    """Finished runs by (task, seed, arm). Runs cut off by a deadline are left out, so pairs involving them drop out."""
    runs = {}
    for path in sorted(work.glob("*/result.json")):
        r = json.loads(path.read_text())
        if not r.get("incomplete"):
            runs[(r["task"], r["seed"], r["arm"])] = r | {"_dir": str(path.parent)}
    return runs


def carpool_compare(baseline: list[Path], candidate: list[Path], relabel: dict | None = None):
    """Run `carpool session compare`; relabel rewrites task IDs (for same-arm seed pairs) in temporary copies."""
    with tempfile.TemporaryDirectory() as tmp:
        def prepared(paths, side):
            out = []
            for k, p in enumerate(paths):
                report = json.loads(Path(p).read_text())
                if relabel:
                    report["task"] = relabel[report["task"]]
                target = Path(tmp) / f"{side}-{k}.json"
                target.write_text(json.dumps(report))
                out.append(target)
            return out
        args = [sys.executable, "-m", "carpool.cli", "session", "compare"]
        for p in prepared(baseline, "b"):
            args += ["--baseline", str(p)]
        for p in prepared(candidate, "c"):
            args += ["--candidate", str(p)]
        done = subprocess.run(args, capture_output=True, text=True)
        return json.loads(done.stdout) if done.returncode == 0 else {"error": done.stderr.strip()[-300:]}


def totals(rs):
    keys = ("u_p0", "output_tokens", "thinking_tokens", "steps", "retry_steps", "forced", "test_runs",
            "retrieval_tokens", "verification_tokens", "unparsed_calls")
    out = {k: sum(r[k] for r in rs) for k in keys}
    for k in ("capped_chars", "cap_naive_tokens", "stop_hook_nudges", "escalated", "failed_test_runs", "auto_test_runs",
              "auto_test_tokens", "repaired_calls", "tolerant_edits", "no_think_steps", "pause_requests", "guard_refusals",
              "failure_signals"):  # newer runners only
        if rs and k in rs[0]:
            out[k] = sum(r[k] for r in rs)
    if rs and "cache_breaks" in rs[0]:  # arm F: requests charged as a messages cache break
        out["cache_breaks"] = sum(len(r["cache_breaks"]) for r in rs)
    if rs and "stop_hook_nudges" in rs[0]:  # accepted only after a stop-hook nudge
        out["accepted_after_nudge"] = sum(r["accepted"] and r["stop_hook_nudges"] > 0 for r in rs)
    if rs and "escalated_at_step" in rs[0]:  # thinking before escalation (all steps of an episode that never escalated)
        pre = [c for r in rs for c in r["calls"] if not r["escalated_at_step"] or c["step"] <= r["escalated_at_step"]]
        out["steps_before_escalation"] = len(pre)
        out["thinking_before_escalation"] = sum(c["thinking_tokens"] for c in pre)
        out["episodes_with_harness_v2_change"] = sum(r.get("repaired_calls", 0) + r.get("tolerant_edits", 0) > 0 for r in rs)
        where = sorted(r["escalated_at_step"] / r["steps"] for r in rs if r["escalated_at_step"] and r["steps"])
        out["escalation_position_median"] = round(where[len(where) // 2], 3) if where else None
    out["stop_reasons"] = dict(sorted(Counter(r.get("stop_reason") for r in rs).items(), key=lambda kv: str(kv[0])))
    for name in rs[0]["expected_u"] if rs else []:
        out[f"expected_u_{name}"] = round(sum(r["expected_u"][name] for r in rs), 1)
    accepted = sum(r["accepted"] for r in rs)
    out.update({"episodes": len(rs), "accepted": accepted, "acceptance": round(accepted / len(rs), 3) if rs else None,
                "reached_step_3": sum(r["reached_step_3"] for r in rs)})
    for k in [k for k in out if k.startswith("u_p0") or k.startswith("expected_u")]:
        out[f"{k}_per_accepted"] = round(out[k] / accepted, 1) if accepted else None
    return out


def noise_floor(per_task, n_seeds):
    """Regressions a neutral arm would show by chance: per task, p = pooled acceptance of A and C (unbiased p(1-p)), each
    task-seed pair regresses with probability p(1-p). Returns the expected count and P(0) (independent pairs)."""
    expected, p_zero = 0.0, 1.0
    for row in per_task.values():
        if "C" not in row:
            return None
        n = 2 * n_seeds
        p = (row["A"] + row["C"]) / n
        q = p * (1 - p) * n / (n - 1)
        expected += n_seeds * q
        p_zero *= (1 - q) ** n_seeds
    return {"expected_neutral_regressions": round(expected, 2), "p_zero_regressions": round(p_zero, 4)}


def sign_test(regressions, improvements):
    """One-sided P(at least this many regressions | discordant pairs, no effect)."""
    n = regressions + improvements
    return round(sum(math.comb(n, k) for k in range(regressions, n + 1)) / 2 ** n, 4) if n else 1.0


def saving_interval(runs, pairs, arm, draws=2000, seed=0):
    """Point and 90% bootstrap interval (over task-seed pairs) of the arm's saving against A, in percent: tokens per
    accepted task (U at p = 0 and expected U at each miss rate), and U on pairs accepted in both arms."""
    keys = ["u_p0"] + [f"expected_u:{n}" for n in runs[(pairs[0][0], pairs[0][1], "A")]["expected_u"]] if pairs else []

    def value(r, k):
        return r["expected_u"][k.split(":")[1]] if k.startswith("expected_u:") else r[k]

    def stats(sample):
        out = {}
        for k in keys:
            ua = sum(value(runs[(t, s, "A")], k) for t, s in sample)
            ux = sum(value(runs[(t, s, arm)], k) for t, s in sample)
            na = sum(runs[(t, s, "A")]["accepted"] for t, s in sample)
            nx = sum(runs[(t, s, arm)]["accepted"] for t, s in sample)
            both = [(t, s) for t, s in sample if runs[(t, s, "A")]["accepted"] and runs[(t, s, arm)]["accepted"]]
            ba = sum(value(runs[(t, s, "A")], k) for t, s in both)
            bx = sum(value(runs[(t, s, arm)], k) for t, s in both)
            out[f"{k}_per_accepted"] = (1 - (ux / nx) / (ua / na)) * 100 if na and nx and ua else None
            out[f"{k}_accepted_in_both"] = (1 - bx / ba) * 100 if ba else None
            if k == "u_p0" and "cap_naive_tokens" in runs[(sample[0][0], sample[0][1], "A")]:
                naive = sum(runs[(t, s, "A")]["cap_naive_tokens"] for t, s in both)
                # measured saving as a share of what a cap would save with no change in behaviour (the replay's credit)
                out["cap_realisation_accepted_in_both"] = (ba - bx) / naive * 100 if naive else None
        return out

    point = stats(pairs)
    rng = random.Random(seed)
    boots = [stats([rng.choice(pairs) for _ in pairs]) for _ in range(draws)]
    result = {}
    for name, v in point.items():
        vals = sorted(b[name] for b in boots if b[name] is not None)
        lo, hi = (vals[int(0.05 * len(vals))], vals[int(0.95 * len(vals)) - 1]) if vals else (None, None)
        result[name] = {"pct": round(v, 2) if v is not None else None,
                        "interval_90": [round(lo, 2), round(hi, 2)] if vals else None}
    return result


def paired(runs, pairs, arm):
    regress = [f"{t}-s{s}" for t, s in pairs if runs[(t, s, "A")]["accepted"] and not runs[(t, s, arm)]["accepted"]]
    improve = [f"{t}-s{s}" for t, s in pairs if not runs[(t, s, "A")]["accepted"] and runs[(t, s, arm)]["accepted"]]
    both = [(t, s) for t, s in pairs if runs[(t, s, "A")]["accepted"] and runs[(t, s, arm)]["accepted"]]
    steps_a = sum(runs[(t, s, "A")]["steps"] for t, s in both)
    return {"regressions": regress, "improvements": improve, "sign_test_p_harm": sign_test(len(regress), len(improve)),
            "pairs_that_diverged": sum(runs[(t, s, "A")]["reached_step_3"] for t, s in pairs),
            # steps the arm took per step of A on the same task-seed, where both arms solved it (information only)
            "steps_ratio_accepted_in_both": round(sum(runs[(t, s, arm)]["steps"] for t, s in both) / steps_a, 4) if steps_a else None}


def report(work: Path, label="local-model measurement (Qwen3-1.7B ONNX q4, CPU), not replay"):
    runs = load(work)
    seeds = sorted({s for _, s, _ in runs})
    arms = sorted({a for _, _, a in runs} - {"A"})
    result = {"label": label, "seeds": seeds, "arms": ["A"] + arms,
              "incomplete_runs_left_out": sum(bool(json.loads(p.read_text()).get("incomplete")) for p in work.glob("*/result.json"))}
    all_a = [(t, s) for (t, s, a) in runs if a == "A"]
    result["A"] = totals([runs[(t, s, "A")] for t, s in all_a])
    for arm in arms:
        arm_pairs = [(t, s) for t, s in all_a if (t, s, arm) in runs]
        tag = arm + ("_null" if arm == "C" else "")
        result[arm] = totals([runs[(t, s, arm)] for t, s in arm_pairs])
        result[f"paired_{tag}_vs_A"] = paired(runs, arm_pairs, arm) | {"pairs": len(arm_pairs)}
        result[f"{tag}_saving_vs_A"] = saving_interval(runs, arm_pairs, arm)
        result[f"carpool_compare_{tag}_vs_A"] = carpool_compare([Path(runs[(t, s, "A")]["_dir"]) / "measure.json" for t, s in arm_pairs],
                                                                [Path(runs[(t, s, arm)]["_dir"]) / "measure.json" for t, s in arm_pairs])
    # independent-sampling null: A at seed s against A at the next seed, same task (flips from sampling alone, from step 1)
    if len(seeds) >= 2:
        flips = {"pairs": 0, "s_pass_next_fail": 0, "s_fail_next_pass": 0}
        for t in sorted({t for t, _ in all_a}):
            for s0, s1 in zip(seeds, seeds[1:]):
                if (t, s0, "A") in runs and (t, s1, "A") in runs:
                    x, y = runs[(t, s0, "A")]["accepted"], runs[(t, s1, "A")]["accepted"]
                    flips["pairs"] += 1
                    flips["s_pass_next_fail"] += x and not y
                    flips["s_fail_next_pass"] += y and not x
        result["null_A_vs_A_next_seed"] = flips
    result["per_task_acceptance"] = {
        t: {a: sum(runs[(t, s, a)]["accepted"] for s in seeds if (t, s, a) in runs) for a in ["A"] + arms}
        for t in sorted({t for t, _ in all_a})}
    floor = noise_floor(result["per_task_acceptance"], len(seeds))
    if floor:  # how informative a zero-regression gate is in this family (from A's and C's per-task rates)
        result["noise_floor"] = floor
    for c in [k for k in result if k.startswith("carpool_compare_")]:
        if c in result and "quality" in result[c]:
            q = result[c]["quality"]
            q["regressions"] = [x["task"] for x in q["regressions"]]
            q["improvements"] = [x["task"] for x in q["improvements"]]
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("work", type=Path)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--label", default="local-model measurement (Qwen3-1.7B ONNX q4, CPU), not replay")
    args = parser.parse_args()
    result = report(args.work, args.label)
    text = json.dumps(result, indent=1)
    if args.out:
        args.out.write_text(text + "\n")
    print(text)


if __name__ == "__main__":
    main()
