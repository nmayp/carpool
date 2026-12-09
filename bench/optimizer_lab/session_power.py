"""How many sessions per arm does a live effort test need? (diary 2026-12-09 session-power)

setup-live found that tasks inside one Claude Code session are not independent: a session keeps its own verbosity. This
estimates the session effect and the task noise from pairs of default-effort sessions that did the same tasks in the same run
(saved live results), then simulates multi-session designs: the chance that a run passes a pooled saving of at least 25%
and full separation (every low session cheaper per task than every default session) for a given true saving. Offline
simulation; neither replay nor a live measurement.

    python -m bench.optimizer_lab.session_power --pairs results/live-effort-confirm-bugfix_large.json:default:repeat \
        results/setup-live.json:default:repeat --out results/session-power.json
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

import numpy as np


def task_logs(result, arm):
    return {x["task"]: math.log(x["U"]) for x in result["per_task"] if x["arm"] == arm}


def estimate(pairs):
    """pairs: [(result, arm_a, arm_b)], same tasks, same run. Returns (session SD, task SD, task-size SD) on the log scale."""
    within, means, ns, sizes = [], [], [], []
    for result, a, b in pairs:
        la, lb = task_logs(result, a), task_logs(result, b)
        r = np.array([lb[t] - la[t] for t in la])
        within.append(r.var(ddof=1))
        means.append(r.mean())
        ns.append(len(r))
        sizes += list(la.values())
    task_var = float(np.mean(within)) / 2                  # var(e_b - e_a) = 2 task variance
    sess_var = max(0.0, (float(np.mean(np.square(means))) - 2 * task_var / float(np.mean(ns))) / 2)
    return math.sqrt(sess_var), math.sqrt(task_var), float(np.std(sizes, ddof=1))


def simulate(saving, sessions, tasks, sd_session, sd_task, sd_size, draws=20000, gate=0.25, seed=0):
    rng = np.random.default_rng(seed)
    size = rng.normal(0, sd_size, (draws, 1, tasks))
    arm = {"default": 0.0, "low": math.log(1 - saving)}
    u = {k: np.exp(size + v + rng.normal(0, sd_session, (draws, sessions, 1)) + rng.normal(0, sd_task, (draws, sessions, tasks)))
         for k, v in arm.items()}
    pooled = 1 - u["low"].sum(axis=(1, 2)) / u["default"].sum(axis=(1, 2))
    per_session = {k: v.mean(axis=2) for k, v in u.items()}
    separated = per_session["low"].max(axis=1) < per_session["default"].min(axis=1)
    a, b = pooled >= gate, separated
    return {"pass_saving": round(float(a.mean()), 4), "pass_separation": round(float(b.mean()), 4),
            "pass_both": round(float((a & b).mean()), 4), "median_pooled_saving": round(float(np.median(pooled)), 4)}


def pooled_one_task(saving, tasks, per_task, sd_session, sd_task, sd_size, draws=20000, seed=0):
    """One task per session: each of `tasks` tasks is done by `per_task` sessions per arm. Pooled saving per draw."""
    rng = np.random.default_rng(seed)
    size = rng.normal(0, sd_size, (draws, tasks, 1))
    u = {k: np.exp(size + v + rng.normal(0, sd_session, (draws, tasks, per_task)) + rng.normal(0, sd_task, (draws, tasks, per_task)))
         for k, v in {"default": 0.0, "low": math.log(1 - saving)}.items()}
    return 1 - u["low"].sum(axis=(1, 2)) / u["default"].sum(axis=(1, 2))


def one_task_design(tasks, per_task, sd_s, sd_t, sd_z, false_pass=0.10):
    """The pooled-saving threshold that a true 25% saving passes `false_pass` of the time, and the power at 30% and 35%."""
    thr = float(np.quantile(pooled_one_task(0.25, tasks, per_task, sd_s, sd_t, sd_z, seed=2), 1 - false_pass))
    power = {f"power_{s:.2f}": round(float((pooled_one_task(s, tasks, per_task, sd_s, sd_t, sd_z, seed=3 + k) >= thr).mean()), 4)
             for k, s in enumerate((0.30, 0.35))}
    return {"runs_per_arm": tasks * per_task, "threshold": round(thr, 4)} | power


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--pairs", nargs="+", required=True, help="RESULT.json:ARM_A:ARM_B (same tasks, same run)")
    ap.add_argument("--out", type=Path)
    args = ap.parse_args(argv)
    pairs = []
    for spec in args.pairs:
        path, a, b = spec.rsplit(":", 2)
        pairs.append((json.loads(Path(path).read_text()), a, b))
    sd_s, sd_t, sd_z = estimate(pairs)
    out = {"label": "offline simulation from live default-session pairs (not replay, not a live measurement)",
           "pairs": [p.rsplit(":", 2)[0].split("/")[-1] for p in args.pairs],
           "sd_session_log": round(sd_s, 4), "sd_task_log": round(sd_t, 4), "sd_task_size_log": round(sd_z, 4), "designs": {}}
    for sessions in (2, 3, 4, 5, 6):
        for tasks in (4, 6):
            out["designs"][f"{sessions}x{tasks}"] = {f"saving_{s:.2f}": simulate(s, sessions, tasks, sd_s, sd_t, sd_z)
                                                     for s in (0.25, 0.30, 0.35)}
    out["one_task_per_session"] = {f"{t}x{m}": one_task_design(t, m, sd_s, sd_t, sd_z) for t, m in ((6, 2), (6, 3), (6, 4))}
    text = json.dumps(out, indent=1)
    if args.out:
        args.out.write_text(text + "\n")
    print(text)


if __name__ == "__main__":
    main()
