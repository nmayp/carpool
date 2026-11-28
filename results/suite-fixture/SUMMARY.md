# Benchmark suite: fixture results

**Simulated.** These come from `carpool/mockllm.py` under the assumptions in each workload's
`provenance.mock`. They show that the harness measures and decides as designed. They are not
evidence that any plan saves money on a real model.

Run 2026-11-28T13:07:55Z · carpool 0.3.0 · thresholds: quality ≥ direct, unresolved ≤ 5%, elapsed ≤ 3x direct, ≥ 30 held-out records, ≥ 5% saving · backends: simulated (carpool.mockllm)

| workload | kind | held out | recommendation | cost per correct vs direct | quality (direct → rec.) | unresolved | retries | elapsed s (direct → rec.) |
|---|---|---|---|---|---|---|---|---|
| invoices | bulk extraction | 84 | grouped+compiled | -95.5% | 100.0% → 100.0% | 0 | 0 | 16.5 → 6.1 |
| tickets | classification | 99 | grouped+dedup | -89.3% | 96.0% → 97.0% | 0 | 0 | 19.2 → 3.0 |
| contracts | long-context extraction | 36 | routed | -80.4% | 97.2% → 100.0% | 0 | 4 | 7.4 → 4.2 |
| agent-fanout | agent fan-out | 63 | grouped+cache [cold] | -96.6% | 100.0% → 100.0% | 0 | 0 | 12.2 → 2.8 |
| lean-api | control: little to share | 67 | grouped+routed:threshold | -73.0% | 100.0% → 100.0% | 0 | 10 | 13.6 → 6.2 |

Cost per correct record against direct calls, per plan (quality in brackets; – means no correct records or not run):

| plan | invoices | tickets | contracts | agent-fanout | lean-api |
|---|---|---|---|---|---|
| direct | +0% (100%) | +0% (96%) | +0% (97%) | +0% (100%) | +0% (100%) |
| direct-unchecked | +0% (100%) | +0% (95%) | +0% (97%) | +0% (97%) | -0% (93%) |
| plain | -81% (99%) | -81% (94%) | -19% (97%) | -88% (97%) | -34% (90%) |
| grouped | -75% (100%) | -74% (95%) | -15% (100%) | -89% (100%) | -22% (99%) |
| grouped:k=auto | -80% (100%) | -83% (93%) | -15% (100%) | -90% (100%) | -32% (100%) |
| grouped+dedup | -75% (100%) | -89% (97%) | -15% (100%) | -89% (100%) | -22% (99%) |
| grouped+cache [cold] | -86% (100%) | -74% (95%) | -15% (100%) | -97% (100%) | -22% (99%) |
| grouped+cache [warm] | -87% (100%) | -74% (95%) | -15% (100%) | -98% (100%) | -22% (99%) |
| grouped+batch | -87% (100%) | -87% (95%) | -58% (100%) | -94% (100%) | -61% (99%) |
| routed | -85% (99%) | -83% (88%) | -80% (100%) | -88% (100%) | -82% (94%) |
| grouped+routed:threshold | -87% (96%) | -84% (90%) | -80% (100%) | -88% (100%) | -73% (100%) |
| grouped+compress | -75% (100%) | -74% (95%) | -56% (100%) | -89% (100%) | -46% (99%) |
| grouped+compiled | -95% (100%) | – | – | – | – |

Per-workload reports (every row, provenance, verdicts): `<workload>.json` in this directory.
