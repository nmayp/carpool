"""Does a shared helper's bill per task grow with the task's position? (batch-growth check)

Model from the theory paper: in a helper that does k tasks in a row, the task at position p (0-based) re-reads the p
earlier tasks on each of its calls, so its bill is r + b*p, and the first task also pays the start-up F. Averaged over
the k tasks, the bill per task is c(k) = F/k + r + a*(k-1) with a = b/2, which is smallest at k* = sqrt(F/a).

This module estimates b (and r, F, a, k*) from saved batched sessions, per arm, with a bootstrap over whole sessions.
Positions 1.. fit the line; position 0 gives F as its excess over the line's value at 0. Aggregates only."""
from __future__ import annotations

import argparse
import json
import math
import random
from pathlib import Path

from bench.optimizer_lab.price_weighted import WEIGHTS, cost


def _line(points):
    """Least-squares line through (x, y) points: returns (intercept, slope)."""
    n = len(points)
    mx = sum(x for x, _ in points) / n
    my = sum(y for _, y in points) / n
    sxx = sum((x - mx) ** 2 for x, _ in points)
    if sxx == 0:
        raise ValueError("need at least two distinct positions")
    slope = sum((x - mx) * (y - my) for x, y in points) / sxx
    return my - slope * mx, slope


def fit(sessions, w=WEIGHTS):
    """`sessions`: list of lists of task rows. Returns the model's parameters in bill units."""
    later = [(r["position"], cost(r, w)) for s in sessions for r in s if r["position"] > 0]
    first = [cost(r, w) for s in sessions for r in s if r["position"] == 0]
    r0, b = _line(later)
    reads = _line([(r["position"], r["cache_read"] / r["calls"]) for s in sessions for r in s])[1]
    F = sum(first) / len(first) - r0
    a = b / 2
    k_star = math.sqrt(F / a) if a > 0 and F > 0 else None
    return {"r": r0, "b": b, "a": a, "F": F, "k_star": k_star, "reads_per_call_slope": reads}


def per_task(F, r, a, k):
    return F / k + r + a * (k - 1)


def check(result, boot=4000, seed=0, w=WEIGHTS):
    out = {}
    rng = random.Random(seed)
    for arm in sorted({r["arm"] for r in result["per_task_run"]}):
        by_session = {}
        for r in result["per_task_run"]:
            if r["arm"] == arm:
                by_session.setdefault(r["session"], []).append(r)
        sessions = list(by_session.values())
        point = fit(sessions, w)
        draws = {"b": [], "reads_per_call_slope": [], "k_star": []}
        for _ in range(boot):
            sample = [rng.choice(sessions) for _ in sessions]
            try:
                f = fit(sample, w)
            except ValueError:
                continue
            for key in draws:
                draws[key].append(f[key] if f[key] is not None else math.inf)

        def q(xs, p):
            xs = sorted(xs)
            return xs[min(len(xs) - 1, int(p * len(xs)))]

        positions = sorted({r["position"] for s in sessions for r in s})
        mean_by_pos = {p: sum(cost(r, w) for s in sessions for r in s if r["position"] == p)
                       / sum(1 for s in sessions for r in s if r["position"] == p) for p in positions}
        k = len(positions)
        measured = sum(mean_by_pos.values()) / k
        out[arm] = {
            "sessions": len(sessions),
            "tasks_per_session": k,
            "bill_by_position": {str(p): round(v, 1) for p, v in mean_by_pos.items()},
            "fit": {key: (round(v, 3) if v is not None else None) for key, v in point.items()},
            "b_90_interval": [round(q(draws["b"], 0.05), 1), round(q(draws["b"], 0.95), 1)],
            "reads_per_call_slope_90_interval": [round(q(draws["reads_per_call_slope"], 0.05), 1),
                                                 round(q(draws["reads_per_call_slope"], 0.95), 1)],
            "k_star_90_interval": [round(q(draws["k_star"], 0.05), 2), round(q(draws["k_star"], 0.95), 2)],
            "model_per_task_at_k": round(per_task(point["F"], point["r"], point["a"], k), 1),
            "measured_per_task_at_k": round(measured, 1),
            "model_curve": {str(j): round(per_task(point["F"], point["r"], point["a"], j), 1) for j in range(1, 13)},
        }
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("result", help="a batched-session result file with per_task_run rows")
    ap.add_argument("--out")
    ap.add_argument("--boot", type=int, default=4000)
    args = ap.parse_args(argv)
    result = json.loads(Path(args.result).read_text())
    report = {"label": "offline model check on saved live sessions; bill weights " + json.dumps(WEIGHTS),
              "source": args.result, "bootstrap_unit": "whole session", "bootstrap_draws": args.boot,
              "per_arm": check(result, args.boot)}
    text = json.dumps(report, indent=1)
    if args.out:
        Path(args.out).write_text(text + "\n")
    print(text)


if __name__ == "__main__":
    main()
