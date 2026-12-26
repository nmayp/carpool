# CLINC150 with a 30-example few-shot prefix: provider caching and the Batches API on real data (Sonnet 5.5, raw API, 28 Nov 2026)

Workload `bench/suite/data/clinc150-fewshot/` (`bench/suite/real_clinc150_fewshot.py`; CC BY 3.0, Larson et al. 2019, attribution in its
`LICENSE.md`). Same utterances and gold labels as `clinc150`; 30 labelled examples (3 `oos`) taken only from the
tuning split are written into the instructions and removed from the records, so the 138 held-out records are exactly
those of the earlier CLINC150 run. Shared prefix: **1,905 tokens** (`count_tokens`; instructions + 151-label schema + examples),
about 1,250 of which are the label list alone. One run, `clinc150-fewshot.json`, cost **$1.233** (estimate printed: $1.98, which
prices cache rows at full input and each cache plan twice).
Plans: `direct,direct+cache,grouped,grouped+cache,grouped+batch,grouped+cache+batch`; the grammar accepts the last.
Batch plans use `--batch-backend anthropic-batch:claude-sonnet-5-5`.

| plan | correct | cost | vs direct | requests | cached input / input tokens | elapsed |
|---|---|---|---|---|---|---|
| direct | 131/138 | $0.6212 | — | 138 | 0 | 21 s |
| direct+cache, cold | 132/138 | $0.1560 | −74.9% | 138 | 250,380 / 270,920 | 22 s |
| direct+cache, warm | 133/138 | $0.1124 | −81.9% | 138 | 265,788 / 270,920 | 22 s |
| grouped (10) | 133/138 | $0.1121 | −82.0% | 14 | 0 | 6.5 s |
| grouped+cache, cold | 132/138 | $0.0829 | −86.7% | 14 | 11,562 / 30,498 | 3.8 s |
| grouped+cache, warm | 133/138 | $0.0460 | −92.6% | 14 | 26,978 / 30,498 | 4.1 s |
| grouped+batch | 130/138 | $0.0543 | −91.3% | 14 | 0 | 543 s |
| grouped+cache+batch, cold | 130/138 | $0.0252 | −96.0% | 14 | 25,064 / 30,512 | 332 s |
| grouped+cache+batch, warm | 130/138 | $0.0229 | −96.3% | 14 | 26,992 / 30,512 | 362 s |

Planner: recommends `grouped+cache` (cold; −86.8% per correct record, 132 vs 131). Rejected: both batch plans, for quality (130 against
direct's 131, zero drop allowed); warm rows are excluded by default.

What this shows, losses included:

- **Caching works on a long prefix, and gives most of the saving on its own.** Even without grouping, `direct+cache` cost 75% less cold. Grouped
  and cached together, 87% cold and 93% warm. Cold grouped+cache read only 38% of its input from cache: with 14 requests sent 8 at a time, the first 8
  all wrote the prefix before any could read it. That is a real cost of concurrency, not in the model.
- **Batching is cheap and slow.** `grouped+batch` was half the price of `grouped` ($0.0543 vs $0.1121 is a 52% drop) and took 543 s against 6.5 s (84×;
  the batch queue, not the model). Cache hits inside a batch were best-effort but happened (25,064 of 30,512 tokens cold).
- **Quality is within noise but batch plans were 3 records lower.** `grouped`, `grouped+cache` and `grouped+batch` send the same prompts, yet scored 133, 132 and 130;
  `direct` and `direct+cache` (same prompts) scored 131 and 132. The 3-record spread between identical prompts is sampling noise; do not read the batch plans as worse. The few-shot block did not clearly help
  (grouped 133 here against 130 without it, direct 131 against 132, both inside that noise).
- Cost per correct record uses 131–133 correct; the saving column above is per total cost (the same ratio within 1 point).

## The savings model, out of sample

`results/model/fewshot-predictions.json` was committed (8d8f070) before this run. The model used only the chars/4 prefix with the
synthetic-fitted constant (1.417), and r and o from the earlier no-few-shot CLINC150 direct run. Comparison:
`results/model/fewshot-out-of-sample.json` (`bench/suite/compare_fewshot.py`).

| plan | predicted saving | measured | error (pts) | with the base run's grouped/direct output ratio (0.52) |
|---|---|---|---|---|
| direct+cache, cold | 72.4% | 74.9% | −2.5 | – |
| grouped | 69.1% | 82.0% | −12.9 | 76.2% (−5.8) |
| grouped+cache, cold | 75.8% | 86.7% | −10.9 | 83.0% (−3.7) |
| grouped+batch | 84.5% | 91.3% | −6.7 | 88.1% (−3.1) |
| grouped+cache+batch | 87.9% | 96.0% | −8.0 | 91.5% (−4.5) |

Direct's absolute cost was predicted to within 0.2% ($0.6198 vs $0.6212). The ordering of plans was predicted correctly.
Every saving was **under**-predicted: mean absolute error 8.2 points (4.3 with the output ratio, a number not known beforehand, and the measured ratio was 0.64). Causes visible in the data: the model's F estimate was 1,726 tokens against 1,905 measured and
its r was 188 against 57, and grouping again shortened outputs. Warm-cache cost was over-predicted for the same reason ($0.1673 predicted for direct+cache warm, $0.1124 measured).
The model's quality is not predicted: it says nothing about the 130–133 spread.
