# Benchmark suite: live results

Run 2026-11-28T16:03:07Z · carpool 0.3.0 · thresholds: quality ≥ direct, unresolved ≤ 5%, elapsed ≤ 3x direct, ≥ 30 held-out records, ≥ 5% saving · backends: anthropic:claude-sonnet-5-5

| workload | kind | held out | recommendation | cost per correct vs direct | quality (direct → rec.) | unresolved | retries | elapsed s (direct → rec.) |
|---|---|---|---|---|---|---|---|---|
| invoices | bulk extraction | 84 | grouped+compiled | -93.6% | 100.0% → 100.0% | 0 | 0 | 12.7 → 6.5 |
| tickets | classification | 99 | direct (fallback) | — | 90.9% → 90.9% | 0 | 0 | 12.3 → 12.3 |
| contracts | long-context extraction | 36 | direct (fallback) | — | 100.0% → 100.0% | 0 | 0 | 5.6 → 5.6 |
| agent-fanout | agent fan-out | 63 | direct (fallback) | — | 100.0% → 100.0% | 0 | 0 | 8.4 → 8.4 |
| lean-api | control: little to share | 67 | direct (fallback) | — | 100.0% → 100.0% | 0 | 0 | 8.1 → 8.1 |

Cost per correct record against direct calls, per plan (quality in brackets; – means no correct records or not run):

| plan | invoices | tickets | contracts | agent-fanout | lean-api |
|---|---|---|---|---|---|
| direct | +0% (100%) | +0% (91%) | +0% (100%) | +0% (100%) | +0% (100%) |
| grouped+batch | -86% (100%) | -77% (91%) | -55% (100%) | -77% (100%) | -66% (100%) |
| grouped+compiled | -94% (100%) | – | – | – | – |

Per-workload reports (every row, provenance, verdicts): `<workload>.json` in this directory.
