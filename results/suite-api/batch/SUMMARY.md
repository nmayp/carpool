# Benchmark suite: live results

Run 2026-11-28T15:36:54Z · carpool 0.3.0 · thresholds: quality ≥ direct, unresolved ≤ 5%, elapsed ≤ 3x direct, ≥ 30 held-out records, ≥ 5% saving · backends: anthropic:claude-sonnet-5-5

| workload | kind | held out | recommendation | cost per correct vs direct | quality (direct → rec.) | unresolved | retries | elapsed s (direct → rec.) |
|---|---|---|---|---|---|---|---|---|
| tickets | classification | 99 | direct (fallback) | — | 90.9% → 90.9% | 0 | 0 | 12.3 → 12.3 |
| lean-api | control: little to share | 67 | direct (fallback) | — | 100.0% → 100.0% | 0 | 0 | 8.1 → 8.1 |

Cost per correct record against direct calls, per plan (quality in brackets; – means no correct records or not run):

| plan | tickets | lean-api |
|---|---|---|
| direct | +0% (91%) | +0% (100%) |
| grouped+batch | -77% (91%) | -66% (100%) |

Per-workload reports (every row, provenance, verdicts): `<workload>.json` in this directory.
