# CUAD: real contract clauses (Sonnet 5.5 direct API, Haiku 5.5 as the cheap model)

Workload: `bench/suite/data/cuad/` (built by `bench/suite/real_cuad.py`; CC BY 4.0, Hendrycks et al. 2021;
the SHA-256 of the exact source file is in `workload.json`). 150 excerpts of about 2,900 characters from
real SEC-filed contracts; four verbatim spans to extract (document name, agreement date, effective date,
governing law); gold = the lawyers' annotated span, or null. Check: `grounded` on all four fields.
Scoring: exact match, case and spacing ignored. 102 held out, 48 for tuning.

The raw excerpts are generated locally. See [dataset provenance and reproduction instructions](../../../docs/reference/DATASETS.md).

Files: `cuad.json` (the `carpool replay` report, run 2026-11-28T16:32Z), `diagnostic-direct-sonnet.json`
(a second direct run, per record, from `bench/suite/diagnose.py`).

## Replay (`cuad.json`), cost $1.77

| plan | correct | unresolved | requests | retry requests | cost | cost per correct vs direct [95%] | regressions / improvements vs direct |
|---|---|---|---|---|---|---|---|
| direct | 62/102 (60.8%) | 0 | 103 | 1 | $0.455 | — | — |
| direct-unchecked | 56/102 | 1 | 102 | 0 | $0.463 | +12.6% [+3%, +25%] | 7 / 1 |
| grouped (10) | 61/102 | 0 | 11 | 0 | $0.400 | −10.6% [−19%, 0%] | 6 / 5 |
| grouped+dedup | 63/102 | 0 | 11 | 0 | $0.417 | −9.9% [−19%, +1%] | 6 / 7 |
| routed (Haiku first) | 59/102 | 0 | 12 | 1 | $0.034 | −92.2% [−93%, −91%] | 10 / 7 |

The planner recommended `grouped+dedup`. That recommendation is **not trustworthy**: it scored one record
above direct, its saving interval includes zero (−19% to +1%), and a rerun of direct alone (below) scored
59, three records below the first direct run. The run-to-run noise (about 3 records) is as large as every
difference between the quality columns. No plan was clearly better or worse on quality. Grouping saved only
about 10% because each 2,900-character excerpt dominates the request, so there is little fixed prompt to share.
Routing to Haiku cost 92% less and scored 59 against 62 (10 regressions, 7 improvements): a 3-point drop
that the default zero-drop rule rejects, and that the noise floor cannot distinguish from no drop.

## Validation and retries

- Retries fired, but rarely: 1 retry request in `direct`, 1 in `routed`, none in the grouped plans. The
  rerun (`diagnostic-direct-sonnet.json`) had 2 records retried and 1 unresolved after 3 attempts.
- Every rejected attempt that we can see was an **unparseable reply** (`rejected_errors` in the diagnostic:
  `attempt 1: unparseable reply`), not a `grounded` rejection. Sonnet 5.5 copied spans verbatim on every
  answer that parsed, so `grounded` caught nothing here. We did not capture the raw unparseable reply, and
  re-running the unresolved record alone succeeded, so the cause is not identified (transient or sampling).
- Recovery: retries recovered 1 of 2 records in the diagnostic run (the other was unresolved after 3 tries).
  The 6-record gap between `direct` and `direct-unchecked` in this run cannot be credited to validation (and later runs showed it was noise, see Update): one retry
  request in `direct` against one unresolved record in `direct-unchecked` explains at most 1 record, and
  direct reruns differ by 3 on their own.

## Where the wrong answers come from (`diagnostic-direct-sonnet.json`, 408 field answers, $0.44)

| outcome | fields |
|---|---|
| correct | 350 |
| verbatim, longer than gold | 19 |
| gave null where gold has a span | 19 |
| gave a value where gold has none | 11 |
| verbatim, shorter than gold | 7 |
| verbatim, different span | 2 |
| not verbatim (would fail `grounded`) | 0 |

Record accuracy is 59/102 because one record needs all four fields right. Nearly all misses are span
boundary or annotation disagreements, which no checker can see: a model's span can be verbatim and still not
the one the annotators chose. The `grounded` check protects against invented text, not against a differently
bounded span.

## Answer to the question

On this real data validation and retries **did fire** (1–2 records in 102), but they recovered about one
record and did not matter next to the sampling noise. The hard part of CUAD for a strong model is span
boundaries, where checks cannot help. Run cost so far for this dataset: $1.77 + $0.44 + about $0.01 (a
single-record check) = about $2.22.

## Update: repeats

Two more full replays (`cuad-repeat1.json`, `cuad-repeat2.json`) are summarised in
[`../NOISE.md`](../NOISE.md). They change two statements above: routing lost records in all three runs (−3, −2,
−7), so the 3-point drop is probably real, and `direct` beat `direct-unchecked` in all three (+6, +1, +6). A paired measurement
on identical first attempts (`paired-retry-1.json`, `paired-retry-2.json`) shows retries rescue only 0–1 records
per run and that no check or schema failure occurs, so validation does not explain the gap; see NOISE.md.
The planner's pick differed in each run (`grouped+dedup`, `grouped`, `grouped`).

Later update: two more `direct,direct-unchecked` replays (`direct-vs-unchecked-1.json`, `direct-vs-unchecked-2.json`)
gave gaps of −9 and −1, so over five runs the gap is +0.6 records (95% interval −7.1 to +8.3,
`direct-vs-unchecked-summary.json`): noise, and run-to-run noise on one plan is larger than stated above
(56–65 of 102). The routing loss above is therefore not established either. See NOISE.md.
