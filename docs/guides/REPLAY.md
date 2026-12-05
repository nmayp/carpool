# Replay and optimization planning (`carpool replay`)

`carpool replay` runs one workload under several execution plans, on the same held-out records, and
recommends the cheapest plan per correct record that meets your quality and latency thresholds. When no
plan qualifies, or the evidence is too thin, it recommends direct calls.

```bash
# offline, simulated model: tests the harness, not the savings
carpool replay bench/suite/data/invoices/workload.json --backend mock \
    --plans direct,direct-unchecked,plain,grouped,grouped+cache,grouped+routed,grouped+batch \
    --max-elapsed-ratio 3 --json replay.json

# real calls: prints the estimated cost and stops until you add --yes
carpool replay workload.json --backend anthropic:claude-sonnet-5-5 --cheap-backend anthropic:claude-haiku-5-5 \
    --plans direct,grouped,grouped+cache,routed --prices prices.json
```

A workload is a JSON file with instructions, a schema, checks and records (format in
`carpool/workload.py`; `carpool audit --export-workload` writes one from your logs).

## Plans

| plan | what runs | validation and retries |
|---|---|---|
| `direct` | one request per record, `workers` at a time | yes (same as grouped) |
| `direct-unchecked` | one request per record; whatever parses is kept | none: the usual loop |
| `plain` | positional batch prompting, no IDs (Cheng et al. 2023) | none: the technical baseline |
| `grouped[:k=N]` | N records per request (default 10); `k=auto` picks N on the tuning split | yes |
| `+dedup` | identical records extracted once (exact match) | yes |
| `+cache` | shared prefix marked for provider prompt caching; reported as a cold and a warm row | yes |
| `+batch` | sent through an asynchronous batch API (`--batch-backend`) | yes |
| `+routed` | cheap model first (`--cheap-backend`), records that fail escalate to the primary model | yes, on both |
| `+routed:threshold` | as above, and records longer than a length learned on the tuning split go straight to the primary model | yes |
| `+routed:agree` | the cheap model answers each record twice (grouped, then alone); the primary model re-answers, one record per request, only those where the two answers differ or failed. Needs a grouped base. Catches wrong answers that pass every check, but not errors both cheap passes share | yes |
| `+shots:k` | the k labelled tuning-split records nearest to each record (TF-IDF cosine) go into its request as input-output examples (default k=4). Tuning split only: in production the examples must come from logged answers someone reviewed. Combine with a cheap model, e.g. `direct+backend:cheap+shots:4` or `direct+routed+shots:4`. Needs labelled tuning records (`--holdout` below 1) | yes, retries use the original text |
| `+compress` | record text compressed for the first attempt (extractive baseline, or LLMLingua) | yes, retries use the original text |
| `+compiled` | compiled code answers first (`--compiled file.py`), its answers validated like the model's | yes |

`routed`, `cached`, `compressed`, `compiled`, `dedup`, `batched` alone mean `grouped+` that modifier.
The direct plan is always run, as the fallback and the reference for regressions.

## Levers are plugins

Every modifier above is a lever registered in `carpool/levers.py`, and teams can add their own:

```python
from carpool.levers import lever

@lever("finetuned", help="answer with our fine-tuned model")
def finetuned(ctx, arg):            # ctx.backend, ctx.kwargs (for carpool.extract), ctx.backends.extra, ...
    ctx.backend = ctx.backends.extra["finetuned"]()
```

```bash
carpool replay w.json --plans direct,grouped,grouped+finetuned --levers mypkg.levers \
    --extra-backend finetuned=openai:ft:my-model
carpool levers --levers mypkg.levers           # what is available
```

Plugins load from `--levers`, from `CARPOOL_LEVERS`, or from the `carpool.levers` entry-point group of
an installed package. The built-in `backend:<name>` lever runs a plan on any `--extra-backend`, for
example a different provider, with no code at all. An Anthropic backend spec can name its reasoning effort:
`anthropic:claude-haiku-5-5,effort=low` (sent as `output_config.effort`). Examples: `examples/levers/my_levers.py`.

## What makes the comparison controlled

- Same records: a deterministic split by `sha256(seed:id)`; `--holdout 0.7` holds out 70%. The rest is the
  tuning split, used only by `k=auto` and `routed:threshold`, whose calibration spend is reported per row.
- Same rules: direct and grouped plans share one validation and retry policy (`retries=2`, one record per
  retry request, the same checks). Only the unchecked baselines differ, and they say so.
- Isolated caches: for live backends, every plan's prompts start with their own run tag, so a provider that
  caches prompts on its own (Claude Code caches whole prompts for an hour) cannot serve one plan from
  another plan's, or an earlier run's, cache. Without this, the first live run made unchecked direct calls
  look 73% cheaper than checked ones. The setting is in each report's `provenance.cache_isolation`.
- Fresh backends: every plan starts from a new backend instance. A real provider may still hold a cached
  prefix from an earlier run inside its TTL; run plans in a different order or wait out the TTL to check.
- Cold and warm are separate rows. The warm row reuses the cold run's backend right away, so the cache is
  full. It is excluded from recommendations unless `--allow-warm` (only when production traffic keeps that
  cache warm).
- Everything is in the cost: retries, cache writes (1.25x) and reads, every model a routed plan touched,
  batch discounts, and local processing time if you price it (`--local-usd-per-hour`).

## Metrics per row

`correct` (against expected answers; without them, records that passed schema and checks, labelled as not
accuracy), `unresolved`, `requests`, `retries`, input / cached / output tokens, cost and its basis
(reported, price table or unknown), cost per correct record, elapsed seconds (wall clock, or the simulated
provider latency when larger), and paired regressions and improvements against direct.

## How a plan is chosen

A plan qualifies when all of these hold (flags in brackets):

| rule | default |
|---|---|
| held-out records ≥ `--min-records` | 30 |
| quality ≥ direct's quality − `--max-quality-drop` | 0 points |
| quality ≥ `--min-quality` | off |
| regressions ≤ `--max-regressions` | off |
| unresolved share ≤ `--max-unresolved` | 5% |
| elapsed ≤ `--max-elapsed` seconds and ≤ `--max-elapsed-ratio` × direct | off |
| cost per correct record ≤ (1 − `--min-saving`) × direct's | 5% saving |
| not a warm-cache row, unless `--allow-warm` | |

The recommendation is the qualifying plan with the lowest cost per correct record. Otherwise: direct, with
the reason, and every rejected plan with its reasons.

### Opt-in paired accuracy checks

Use `--noninferiority-margin 0.02` to replace the minimum sample-size and observed-quality-drop rules with a paired test of a 2-percentage-point accuracy margin. Set the margin before the replay. Every held-out record needs an expected answer. The planner requires both Newcombe's and Tango's one-sided bounds to clear the margin and divides `--noninferiority-alpha` (default 0.05) across the candidate plans it can recommend. The other thresholds still apply. The existing recommendation rules apply when the flag is omitted.

```bash
carpool replay workload.json --backend mock --plans direct,grouped --noninferiority-margin 0.02 --json replay.json
carpool certify replay.json --margins 0.02,0.03,0.05
```

`carpool certify` reads a saved report and compares each plan with the uncached direct run. It requires a report with complete label coverage (`labeled_n`) and explicit regression and improvement IDs that reconcile with both correctness totals. Earlier reports without label coverage need a fresh replay. Cost-related estimates are omitted when the available costs cannot support them.

The saved-report command gives per-plan bounds. Choose a margin in advance and use an independent holdout before deploying a plan picked from multiple exploratory runs. A certificate describes accuracy on a labeled population within the chosen margin. Repeated replays help measure variability between model runs. [Saved study summaries](../../results/theory-checks/README.md).

## Uncertainty

Every row carries:

- `quality_ci`: a 95% Wilson interval for quality;
- `regression_rate_upper`: a 95% upper bound on the share of records that would regress (zero regressions
  in 48 records still allows about 7%);
- `saving_ci`: a 95% paired-bootstrap interval for the saving per correct record against direct.

These measure uncertainty from which records happened to come out right, with costs held fixed. Run the
replay more than once to see cost variance. `--use-bounds` judges on the bounds instead of the point
estimates: the saving's lower bound must clear `--min-saving`, and with `--max-regression-rate` the
regression rate's upper bound must stay below it.

## Cost before you spend

With a real backend, `carpool replay` first prints an estimate (it builds every first-attempt prompt
without sending it, assumes 5% retries, prices it with `--prices`) and stops unless `--yes` is given.
`--estimate` prints the estimate and exits. It is an estimate: tokens are chars/4.

## Techniques and their references

| technique | here | reference |
|---|---|---|
| routing | cascade (cheap first, escalate what fails validation) and a length threshold learned on the tuning split | [RouteLLM](https://github.com/lm-sys/RouteLLM) learns routers from preference data; any `strong_first(record)` function plugs in |
| compression | `carpool.compress.extractive` (no model) and LLMLingua-2 via `--compressor llmlingua` (optional install; measured live once, see [benchmark results](../reference/BENCHMARKS.md)) | [LLMLingua](https://github.com/microsoft/LLMLingua) |
| caching | exact deduplication of identical records, and provider prompt caching of the shared prefix | [GPTCache](https://github.com/zilliztech/GPTCache) also does semantic caching; carpool does not, because a near-match from a different record is a wrong answer for an extraction job |
| async batching | `+batch` through `anthropic-batch:<model>` or any backend with a `map` method | provider batch APIs (about 50% off, results within hours) |
| compiled code | `carpool compile` output, run in its subprocess runner | [RESULTS.md §12–13](../RESULTS.md#12-compiling-logged-calls-into-code-carpool-compile) |

To compile code for a workload: write `{"input": text, "output": {...}}` lines from your logged records
(the expected answers, or production outputs) and run `carpool compile calls.jsonl --task "..." --out
solve.py`. The function is called with the record text and returns a dict (or JSON) or None.

## Limits

- The simulated backends (`--backend mock`, `carpool/mockllm.py`) exist to test the harness. Their error
  rates, latencies and prices are assumptions, written into every report's provenance. They are not evidence.
- Elapsed time for real backends is wall clock on your machine and network; batch APIs can take hours.
- Quality without expected answers is the check pass rate, which cannot see wrong-but-plausible values.
