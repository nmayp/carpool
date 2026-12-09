"""Is a call's thinking carried in the next prompt, and is earlier-turn thinking dropped at a new user message?

Read from usage alone (no request bodies, no model).

T1 (within a tool loop): least squares through the origin of the new prompt tokens of a call on
    [output tokens of the previous call, user-side bytes]. The coefficient on previous output (alpha) is about 1 if
    thinking re-enters the prompt, and about the visible-output fraction if it does not.
T2 (at a new user message): D = previous prompt total + previous output + beta x user-side bytes - actual prompt total.
    If earlier thinking is dropped at a user message, D is about the thinking of the loop that just ended
    (rho_last = sum D / sum thinking of that loop); if it is carried, D is about 0.
Thinking tokens are the residual estimate (output minus visible text and arguments). Only aggregates are written.

    python -m bench.optimizer_lab.thinking_carry TRANSCRIPT [TRANSCRIPT ...] --out results/thinking-carry-x.json
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np

try:
    from . import cache_breaks as cb
    from . import session_tokens as st
except ImportError:  # run as a script
    import cache_breaks as cb
    import session_tokens as st

MIN_EARLIER_THINKING = 5000


def collect(path):
    calls = st.load(path)
    flags = cb.load(path)
    if len(calls) != len(flags):
        raise ValueError(f"{path}: call lists differ ({len(calls)} vs {len(flags)})")
    rows, interval, _ = st.analyse(calls)
    thinking = [st.call_output_parts(c)[0] for c in calls]
    new_user = [bool(f["user_text"]) for f in flags]
    t1, events = [], []
    last_boundary = 0
    for i in range(1, len(calls)):
        row, parts = rows[i], interval[i]
        user_bytes = sum(v for k, v in parts.items() if st.is_user_side(k))
        if new_user[i]:
            if not row["reset"]:
                events.append({"previous_total": rows[i - 1]["total"], "previous_output": row["prev_out"],
                               "user_bytes": user_bytes, "total": row["total"], "rewrite": row["rewrite"],
                               "thinking_last_loop": sum(thinking[last_boundary:i]), "thinking_all": sum(thinking[:i])})
            last_boundary = i
        elif not row["reset"] and not row["rewrite"] and not parts.get("schema_load_interval"):
            t1.append((row["prev_out"], user_bytes, row["new"]))
    uncached = sum(r["fresh"] + r["written"] + r["out"] for r in rows)
    return {"t1": t1, "events": events, "uncached": uncached}


def fit(samples):
    if len(samples) < 3:
        return None
    x = np.array([[a, b] for a, b, _ in samples], dtype=float)
    y = np.array([c for _, _, c in samples], dtype=float)
    coef, *_ = np.linalg.lstsq(x, y, rcond=None)
    return float(coef[0]), float(coef[1])


def pool(sessions, resamples=300, seed=0):
    samples = [s for session in sessions for s in session["t1"]]
    coefficients = fit(samples)
    alpha, beta = coefficients if coefficients else (None, None)
    interval = None
    if alpha is not None and len(sessions) > 1:
        rng = np.random.default_rng(seed)
        draws = []
        for _ in range(resamples):
            chosen = rng.integers(0, len(sessions), len(sessions))
            fitted = fit([s for j in chosen for s in sessions[j]["t1"]])
            if fitted:
                draws.append(fitted[0])
        if draws:
            interval = [round(float(np.percentile(draws, 5)), 3), round(float(np.percentile(draws, 95)), 3)]
    median_ratio = float(np.median([n / o for o, _, n in samples if o > 0])) if samples else None
    deficits, last, everything, per_event = 0.0, 0.0, 0.0, []
    strip_rewrite = 0
    crosstab = {"miss_strip_like": 0, "miss_not_strip_like": 0, "hit_strip_like": 0, "hit_not_strip_like": 0}
    events = [e for session in sessions for e in session["events"] if e["thinking_all"] >= MIN_EARLIER_THINKING]
    for e in events:
        deficit = e["previous_total"] + e["previous_output"] + (beta or 0.0) * e["user_bytes"] - e["total"]
        deficits += deficit
        last += e["thinking_last_loop"]
        everything += e["thinking_all"]
        if e["thinking_last_loop"] > 0:
            per_event.append(deficit / e["thinking_last_loop"])
            strip_like = deficit > 0.5 * e["thinking_last_loop"]
            strip_rewrite += e["rewrite"] if strip_like else 0
            crosstab[("miss_" if e["rewrite"] else "hit_") + ("strip_like" if strip_like else "not_strip_like")] += 1
    return {"sessions": len(sessions), "t1_intervals": len(samples),
            "alpha_previous_output": round(alpha, 3) if alpha is not None else None, "alpha_90pct_interval": interval,
            "beta_tokens_per_user_side_byte": round(beta, 3) if beta is not None else None,
            "median_new_over_previous_output": round(median_ratio, 3) if median_ratio is not None else None,
            "t2_events": len(events),
            "rho_last_loop": round(deficits / last, 3) if last else None,
            "rho_all_earlier_thinking": round(deficits / everything, 3) if everything else None,
            "median_event_rho_last_loop": round(float(np.median(per_event)), 3) if per_event else None,
            "events_with_deficit_over_half_of_last_loop_thinking": round(sum(1 for r in per_event if r > 0.5) / len(per_event), 3) if per_event else None,
            "event_rho_percentiles_10_25_50_75_90": [round(float(np.percentile(per_event, q)), 3) for q in (10, 25, 50, 75, 90)] if per_event else None,
            "secondary_user_message_calls_by_miss_and_deficit": crosstab,
            "secondary_rewrite_tokens_at_strip_like_user_message_calls_share_of_u": round(strip_rewrite / max(1, sum(s["uncached"] for s in sessions)), 4),
            "events_with_negative_deficit": round(sum(1 for r in per_event if r < 0) / len(per_event), 3) if per_event else None}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("transcripts", nargs="+")
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    result = pool([collect(p) for p in args.transcripts])
    Path(args.out).write_text(json.dumps(result, indent=1) + "\n")
    print(json.dumps(result, indent=1))


if __name__ == "__main__":
    main()
