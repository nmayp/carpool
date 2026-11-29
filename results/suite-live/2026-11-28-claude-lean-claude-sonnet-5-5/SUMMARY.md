# Benchmark suite: live results

**Measured live** through Claude Code (`claude -p`, lean harness: no tools, one-line system prompt), Claude Sonnet 5.5, with Claude Haiku 5.5 as the cheap model for routing. USD is the list price Claude Code reported, not an invoice. Each plan's prompts carry their own run tag, so no plan was served from another plan's cache (`provenance.cache_isolation`). Spend for this run: $10.10.

Run 2026-11-28T13:11:10Z · carpool 0.3.0 · thresholds: quality ≥ direct, unresolved ≤ 5%, elapsed ≤ 3x direct, ≥ 30 held-out records, ≥ 5% saving · backends: claude-lean:claude-sonnet-5-5 (cheap: claude-lean:claude-haiku-5-5)

| workload | kind | held out | recommendation | cost per correct vs direct | quality (direct → rec.) | unresolved | retries | elapsed s (direct → rec.) |
|---|---|---|---|---|---|---|---|---|
| invoices | bulk extraction | 84 | routed | -98.9% | 100.0% → 100.0% | 0 | 0 | 44.6 → 10.9 |
| tickets | classification | 99 | direct (fallback) | — | 90.9% → 90.9% | 0 | 0 | 55.3 → 55.3 |
| contracts | long-context extraction | 36 | routed | -96.4% | 100.0% → 100.0% | 0 | 0 | 20.1 → 7.2 |
| agent-fanout | agent fan-out | 63 | routed | -98.8% | 100.0% → 100.0% | 0 | 0 | 32.9 → 7.1 |
| lean-api | control: little to share | 67 | routed | -98.0% | 100.0% → 100.0% | 0 | 0 | 32.6 → 7.2 |

Cost per correct record against direct calls, per plan (quality in brackets; – means no correct records or not run):

| plan | invoices | tickets | contracts | agent-fanout | lean-api |
|---|---|---|---|---|---|
| direct | +0% (100%) | +0% (91%) | +0% (100%) | +0% (100%) | +0% (100%) |
| direct-unchecked | -0% (100%) | +0% (91%) | +0% (100%) | +0% (100%) | -0% (100%) |
| plain | -82% (100%) | -86% (88%) | -33% (100%) | -82% (100%) | -67% (100%) |
| grouped | -81% (100%) | -84% (87%) | -32% (100%) | -80% (100%) | -66% (100%) |
| grouped+dedup | -81% (100%) | -92% (89%) | -32% (100%) | -80% (100%) | -66% (100%) |
| grouped+cache [cold] | -81% (100%) | -84% (88%) | -32% (100%) | -80% (100%) | -66% (100%) |
| grouped+cache [warm] | -93% (100%) | -91% (87%) | -92% (100%) | -91% (100%) | -92% (100%) |
| routed | -99% (100%) | -99% (89%) | -96% (100%) | -99% (100%) | -98% (100%) |
| grouped+compiled | -96% (100%) | – | – | – | – |

Per-workload reports (every row, provenance, verdicts): `<workload>.json` in this directory.
