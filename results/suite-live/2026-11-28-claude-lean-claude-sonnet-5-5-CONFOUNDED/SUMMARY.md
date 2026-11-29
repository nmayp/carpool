# Benchmark suite: live results

Run 2026-11-28T12:55:14Z · carpool 0.3.0 · thresholds: quality ≥ direct, unresolved ≤ 5%, elapsed ≤ 3x direct, ≥ 30 held-out records, ≥ 5% saving · backends: claude-lean:claude-sonnet-5-5

| workload | kind | held out | recommendation | cost per correct vs direct | quality (direct → rec.) | unresolved | retries | elapsed s (direct → rec.) |
|---|---|---|---|---|---|---|---|---|
| invoices | bulk extraction | 84 | routed | -98.9% | 100.0% → 100.0% | 0 | 0 | 48.2 → 12.7 |
| tickets | classification | 99 | routed | -98.8% | 89.9% → 89.9% | 0 | 0 | 65.6 → 14.4 |
| contracts | long-context extraction | 36 | routed | -83.7% | 100.0% → 100.0% | 0 | 0 | 21.0 → 6.2 |
| agent-fanout | agent fan-out | 63 | routed | -98.8% | 100.0% → 100.0% | 0 | 0 | 33.9 → 6.2 |
| lean-api | control: little to share | 67 | routed | -98.0% | 100.0% → 100.0% | 0 | 0 | 38.0 → 6.9 |

Cost per correct record against direct calls, per plan (quality in brackets; – means no correct records or not run):

| plan | invoices | tickets | contracts | agent-fanout | lean-api |
|---|---|---|---|---|---|
| direct | +0% (100%) | +0% (90%) | +0% (100%) | +0% (100%) | +0% (100%) |
| direct-unchecked | -73% (100%) | -55% (91%) | +0% (100%) | -56% (100%) | -61% (100%) |
| plain | -82% (100%) | -86% (87%) | +201% (100%) | -82% (100%) | -67% (100%) |
| grouped | -81% (100%) | -84% (88%) | -62% (100%) | -80% (100%) | -66% (100%) |
| grouped+dedup | -93% (100%) | -92% (89%) | -62% (100%) | -91% (100%) | -92% (100%) |
| grouped+cache [cold] | -93% (100%) | -91% (89%) | -62% (100%) | -91% (100%) | -92% (100%) |
| grouped+cache [warm] | -93% (100%) | -91% (88%) | -62% (100%) | -91% (100%) | -92% (100%) |
| routed | -99% (100%) | -99% (90%) | -84% (100%) | -99% (100%) | -98% (100%) |
| grouped+compiled | -96% (100%) | – | – | – | – |

Per-workload reports (every row, provenance, verdicts): `<workload>.json` in this directory.
