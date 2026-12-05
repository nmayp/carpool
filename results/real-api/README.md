# Real, labelled public data on the Anthropic API

Sonnet 5.5 (main) and Haiku 5.5 (cheap) through the raw Anthropic API, prices from
`bench/suite/prices.anthropic.json`, 28 Nov 2026, one run per configuration. Interpretation and the cross-dataset
table: [docs/reference/BENCHMARKS.md](../../docs/reference/BENCHMARKS.md#real-data-on-the-anthropic-api-28-nov-2026).

| directory | data (licence) | what ran | spend |
|---|---|---|---|
| [`cuad/`](cuad/README.md) | contract clause spans, CUAD (CC BY 4.0) | replay: direct, direct-unchecked, grouped, grouped+dedup, routed; a second direct run per record | $2.22 (+ $3.64 for two repeats) |
| [`clinc150/`](clinc150/README.md) | CLINC150 intents + out-of-scope (CC BY 3.0) | the same five plans | $1.10 |
| [`bfcl-simple/`](bfcl-simple/README.md) | BFCL v3 simple function calls (Apache 2.0) | the same five plans; per-record direct runs of Sonnet and Haiku | $0.88 (+ $1.34 for two repeats, + $0.96 for a discarded run, see its README) |
| [`wildchat/`](wildchat/README.md) | WildChat-1M traffic (ODC-BY 1.0), not committed, hashes only | audit; conversation replay (40); triage replay; rollout; drift check | about $6.9, of which about $2.9 is an estimate for unmetered judge calls |

Run-to-run noise (CUAD and BFCL repeated): [NOISE.md](NOISE.md), $4.98 more, plus $0.85 for the paired retry measurement. Total about $18. Estimates printed before each run were low by 15–30% on the replays that printed one (CUAD
$1.08 vs $1.77 actual, CLINC150 $0.90 vs $1.10, BFCL $0.57 vs $0.66, triage $0.46 vs $0.72); `convo-replay` and
`rollout run` print no dollar estimate, so those two were estimated by hand.

Reproduce a dataset: `python bench/suite/real_cuad.py` (or `real_clinc150.py`, `real_bfcl.py`,
`real_wildchat.py`), then `carpool replay <workload> ... --yes`. Each README gives the exact plans.
