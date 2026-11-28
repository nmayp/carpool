# Benchmark suite: live results

Run 2026-11-28T15:33:01Z · carpool 0.3.0 · thresholds: quality ≥ direct, unresolved ≤ 5%, elapsed ≤ 3x direct, ≥ 30 held-out records, ≥ 5% saving · backends: anthropic:claude-sonnet-5-5

| workload | kind | held out | recommendation | cost per correct vs direct | quality (direct → rec.) | unresolved | retries | elapsed s (direct → rec.) |
|---|---|---|---|---|---|---|---|---|
| invoices | bulk extraction | 84 | routed | -98.1% | 100.0% → 100.0% | 0 | 0 | 13.2 → 4.0 |
| tickets | classification | 99 | grouped+dedup | -78.3% | 90.9% → 90.9% | 0 | 0 | 15.5 → 4.2 |
| contracts | long-context extraction | 36 | routed | -95.0% | 100.0% → 100.0% | 0 | 0 | 5.4 → 2.2 |
| agent-fanout | agent fan-out | 63 | routed | -96.9% | 100.0% → 100.0% | 0 | 0 | 8.6 → 1.9 |
| lean-api | control: little to share | 67 | routed | -95.5% | 100.0% → 100.0% | 0 | 0 | 8.7 → 3.0 |

Cost per correct record against direct calls, per plan (quality in brackets; – means no correct records or not run):

| plan | invoices | tickets | contracts | agent-fanout | lean-api |
|---|---|---|---|---|---|
| direct | +0% (100%) | +0% (91%) | +0% (100%) | +0% (100%) | +0% (100%) |
| direct-unchecked | +0% (100%) | -0% (91%) | +0% (100%) | -3% (100%) | +0% (100%) |
| plain | -73% (100%) | -76% (91%) | -12% (100%) | -62% (100%) | -35% (100%) |
| grouped | -71% (100%) | -61% (90%) | -10% (100%) | -55% (100%) | -31% (100%) |
| grouped+dedup | -71% (100%) | -78% (91%) | -10% (100%) | -55% (100%) | -30% (100%) |
| grouped+cache [cold] | -70% (100%) | -67% (91%) | -10% (100%) | -56% (100%) | -31% (100%) |
| grouped+cache [warm] | -79% (100%) | -66% (91%) | -10% (100%) | -56% (100%) | -31% (100%) |
| routed | -98% (100%) | -97% (89%) | -95% (100%) | -97% (100%) | -96% (100%) |
| grouped+compiled | -94% (100%) | – | – | – | – |

Per-workload reports (every row, provenance, verdicts): `<workload>.json` in this directory.
