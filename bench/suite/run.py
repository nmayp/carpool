"""Run the benchmark suite: every workload, every plan, one report per workload plus a summary.

    python bench/suite/generate.py                                   # fixtures (already committed)
    python bench/suite/run.py --mode fixture                          # simulated model, free, ~10 s
    python bench/suite/run.py --mode live --backend anthropic:claude-sonnet-5-5 \\
        --cheap-backend anthropic:claude-haiku-5-5 --batch-backend anthropic-batch:claude-sonnet-5-5 \\
        --prices bench/suite/prices.anthropic.json --budget 5          # prints the estimate; add --yes to spend it

Fixture results go to results/suite-fixture/ and are SIMULATED: they test that the harness measures what it
should, under the error, latency and price assumptions in each workload's provenance. Live results go to
results/suite-live/<date>-<backend>/ and are the only ones that say anything about real savings.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from carpool.compress import extractive  # noqa: E402
from carpool.pricing import PriceTable  # noqa: E402
from carpool.replay import Backends, Thresholds, estimate, load_compiled_fn, mock_backends, parse_plan, replay  # noqa: E402
from carpool.workload import load_workload  # noqa: E402

DATA = Path(__file__).resolve().parent / "data"
WORKLOADS = ["invoices", "tickets", "contracts", "agent-fanout", "lean-api"]
FIXTURE_PLANS = ["direct", "direct-unchecked", "plain", "grouped", "grouped:k=auto", "grouped+dedup", "grouped+cache",
                 "grouped+batch", "routed", "grouped+routed:threshold", "grouped+compress"]
LIVE_PLANS = ["direct", "direct-unchecked", "plain", "grouped", "grouped+dedup", "grouped+cache", "routed"]
COMPILED = {"invoices": Path(__file__).resolve().parent / "compiled" / "invoices.py"}
THRESHOLDS = Thresholds(max_elapsed_ratio=3.0)  # interactive-ish: at most 3x direct's elapsed time


def plans_for(name: str, base: list[str]) -> list[str]:
    return base + (["grouped+compiled"] if name in COMPILED else [])


def live_backends(a, w) -> Backends:
    from carpool.workload import make_extract_backend

    return Backends(primary=lambda: make_extract_backend(a.backend, w),
                    cheap=(lambda: make_extract_backend(a.cheap_backend, w)) if a.cheap_backend else None,
                    batch=(lambda: make_extract_backend(a.batch_backend, w)) if a.batch_backend else None,
                    describe={"kind": "live", "primary": a.backend, "cheap": a.cheap_backend, "batch": a.batch_backend,
                              "settings": "carpool backend defaults (max_tokens 16000; provider-default effort)"})


def summarise(name: str, rep: dict) -> dict:
    rows = rep["rows"]
    d = next(r for r in rows if r["plan"] == "direct" and r["cache_state"] == "none")
    rec = rep["recommendation"]
    best = next(r for r in rows if r["plan"] == rec["plan"] and r["cache_state"] == rec["cache_state"])
    per_plan = {}
    for r in rows:
        key = r["plan"] + ("" if r["cache_state"] == "none" else f" [{r['cache_state']}]")
        per_plan[key] = {
            "quality": r["quality"], "unresolved": r["unresolved"], "retry_requests": r["retry_requests"],
            "requests": r["requests"], "cost_usd": r["cost_usd"], "cost_per_correct": r["cost_per_correct"],
            "vs_direct": (r["cost_per_correct"] / d["cost_per_correct"] - 1)
            if r["cost_per_correct"] and d["cost_per_correct"] else None,
            "elapsed_seconds": r["elapsed_seconds"], "regressions": len(r["regressions"]),
            "improvements": len(r["improvements"])}
    return {"workload": name, "kind": rep["provenance"]["dataset"].get("kind"), "held_out": rep["records"]["held_out"],
            "recommendation": rec["plan"] + ("" if rec["cache_state"] == "none" else f" [{rec['cache_state']}]"),
            "fallback": rec["fallback"], "reason": rec["reason"],
            "direct": per_plan["direct"], "recommended": per_plan[rec["plan"] + (
                "" if rec["cache_state"] == "none" else f" [{rec['cache_state']}]")],
            "best_cost_per_correct": best["cost_per_correct"], "plans": per_plan}


def markdown(summaries: list[dict], mode: str, meta: dict) -> str:
    L = [f"# Benchmark suite: {mode} results", ""]
    if mode == "fixture":
        L += ["**Simulated.** These come from `carpool/mockllm.py` under the assumptions in each workload's",
              "`provenance.mock`. They show that the harness measures and decides as designed. They are not",
              "evidence that any plan saves money on a real model.", ""]
    L += [f"Run {meta['run_at']} · carpool {meta['carpool']} · thresholds: quality ≥ direct, unresolved ≤ 5%, "
          f"elapsed ≤ 3x direct, ≥ 30 held-out records, ≥ 5% saving · backends: {meta['backends']}", "",
          "| workload | kind | held out | recommendation | cost per correct vs direct | quality (direct → rec.) | unresolved | retries | elapsed s (direct → rec.) |",
          "|---|---|---|---|---|---|---|---|---|"]
    for s in summaries:
        d, r = s["direct"], s["recommended"]
        vs = "—" if s["fallback"] or r["vs_direct"] is None else f"{r['vs_direct']:+.1%}"
        L.append(f"| {s['workload']} | {s['kind']} | {s['held_out']} | {s['recommendation']}{' (fallback)' if s['fallback'] else ''} "
                 f"| {vs} | {d['quality']:.1%} → {r['quality']:.1%} | {r['unresolved']} | {r['retry_requests']} "
                 f"| {d['elapsed_seconds']:.1f} → {r['elapsed_seconds']:.1f} |")
    plans = []
    for s in summaries:
        for k in s["plans"]:
            if k not in plans:
                plans.append(k)
    L += ["", "Cost per correct record against direct calls, per plan (quality in brackets; – means no correct records "
              "or not run):", "", "| plan | " + " | ".join(s["workload"] for s in summaries) + " |",
          "|---|" + "---|" * len(summaries)]
    for p in plans:
        cells = []
        for s in summaries:
            x = s["plans"].get(p)
            if not x or x["vs_direct"] is None:
                cells.append("–")
            else:
                cells.append(f"{x['vs_direct']:+.0%} ({x['quality']:.0%})")
        L.append(f"| {p} | " + " | ".join(cells) + " |")
    L += ["", "Per-workload reports (every row, provenance, verdicts): `<workload>.json` in this directory."]
    return "\n".join(L) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["fixture", "live"], default="fixture")
    ap.add_argument("--workloads", default=",".join(WORKLOADS))
    ap.add_argument("--plans", help="comma-separated; default depends on --mode")
    ap.add_argument("--backend")
    ap.add_argument("--cheap-backend")
    ap.add_argument("--batch-backend")
    ap.add_argument("--prices")
    ap.add_argument("--budget", type=float, default=5.0, help="live: refuse if the estimate is above this (USD)")
    ap.add_argument("--overhead", type=int, default=0,
                    help="live estimate: fixed tokens per request (about 1100 for claude-lean, 26000 for claude-code)")
    ap.add_argument("--yes", action="store_true")
    ap.add_argument("--out")
    ap.add_argument("--holdout", type=float, default=0.7)
    ap.add_argument("--seed", type=int, default=0)
    a = ap.parse_args(argv)
    names = [x for x in a.workloads.split(",") if x]
    base = (a.plans.split(",") if a.plans else (FIXTURE_PLANS if a.mode == "fixture" else LIVE_PLANS))
    now = datetime.now(timezone.utc)
    if a.mode == "live":
        if not (a.backend and a.prices):
            sys.exit("live mode needs --backend and --prices (for the estimate)")
        prices = PriceTable.load(a.prices)
        model = a.backend.split(":", 1)[1] if ":" in a.backend else a.backend
        cheap = a.cheap_backend.split(":", 1)[1] if a.cheap_backend and ":" in a.cheap_backend else None
        total = 0.0
        print("estimated cost (chars/4 tokens, 5% retries, cache plans run twice):")
        for n in names:
            w = load_workload(str(DATA / n / "workload.json"))
            pl = [x for x in (parse_plan(p) for p in plans_for(n, base))
                  if not (x.routed and not cheap) and not (x.batch and not a.batch_backend) and not x.compiled]
            est = estimate(w, pl, prices, model, cheap, holdout=a.holdout, seed=a.seed, overhead=a.overhead)
            total += est["total_usd"]
            print(f"  {n:14s} {est['held_out']:4d} held-out records  ~${est['total_usd']:.2f}")
        print(f"  total ~${total:.2f} (budget ${a.budget:.2f}); prices: {prices.source}")
        if total > a.budget:
            sys.exit(f"estimate ${total:.2f} is above --budget ${a.budget:.2f}")
        if not a.yes:
            print("nothing sent. Re-run with --yes to spend it.")
            return 2
        tag = re.sub(r"[^a-z0-9.-]+", "-", a.backend.lower())
        out = Path(a.out or ROOT / "results" / "suite-live" / f"{now:%Y-%m-%d}-{tag}")
    else:
        prices = None
        out = Path(a.out or ROOT / "results" / "suite-fixture")
    out.mkdir(parents=True, exist_ok=True)
    summaries = []
    for n in names:
        w = load_workload(str(DATA / n / "workload.json"))
        plans = [parse_plan(p) for p in plans_for(n, base)]
        if a.mode == "live":
            plans = [p for p in plans if not (p.routed and not a.cheap_backend) and not (p.batch and not a.batch_backend)]
            backends = live_backends(a, w)
        else:
            backends = mock_backends(w)
        compiled = load_compiled_fn(str(COMPILED[n])) if n in COMPILED and any(p.compiled for p in plans) else None
        rep = replay(w, plans, backends, holdout=a.holdout, seed=a.seed, prices=prices, thresholds=THRESHOLDS,
                     compiled=compiled, compressor=extractive(0.5))
        rep["mode"] = a.mode
        if compiled is not None:
            rep["provenance"]["compiled"] = f"{COMPILED[n].relative_to(ROOT)} (hand-written stand-in, not compiled)"
        (out / f"{n}.json").write_text(json.dumps(rep, indent=2) + "\n")
        s = summarise(n, rep)
        summaries.append(s)
        print(f"{n:14s} -> {s['recommendation']}{' (fallback)' if s['fallback'] else ''}: {s['reason']}")
    from carpool import __version__

    meta = {"run_at": f"{now:%Y-%m-%dT%H:%M:%SZ}", "carpool": __version__, "mode": a.mode,
            "backends": "simulated (carpool.mockllm)" if a.mode == "fixture" else a.backend,
            "thresholds": "quality >= direct, unresolved <= 5%, elapsed <= 3x direct, >= 30 records, >= 5% saving",
            "holdout": a.holdout, "seed": a.seed}
    (out / "summary.json").write_text(json.dumps({"meta": meta, "workloads": summaries}, indent=2) + "\n")
    (out / "SUMMARY.md").write_text(markdown(summaries, a.mode, meta))
    print(f"wrote {out}/SUMMARY.md, summary.json and one report per workload")
    return 0


if __name__ == "__main__":
    sys.exit(main())
