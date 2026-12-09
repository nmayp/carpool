# Does a per-workload plan choice hold on fresh records? (planner-holdout, started 29 Nov 2026)

Pre-registration. Written and committed **before any live call** of this study. Nothing below is changed after the first call.

## Question

The routing-modifier study (`../routing-modifier/README.md`) found that no single Haiku variant passes on all four sets, but every set
is passed by some variant. Picking the variant per set after seeing those numbers is selection on the test records. carpool's planner
does choose per workload, so the test is: **does a per-workload choice, fixed by a rule, hold on records that were never used to
choose it and never used as examples?**

## The rule (derived by a script from saved summaries, no model calls)

Candidates: (a) plain Haiku 5.5 single-record (`direct` on Haiku, default effort), (b) `direct+shots:4`, (c) `direct+shots:12`.
Per set: among the candidates whose correct count was within 2 of Sonnet 5.5 direct in **both** saved runs on the old held-out records
(`../routing-modifier/x2-shots/summary.json` and `x2-shots/repeat1/summary.json`; the plain candidate is the `direct` row of those same
two runs), choose the one with the largest saving (mean of the two runs). If none qualifies, the planner keeps direct.
Script `bench/suite/planner_rule.py`, output `rule.json` (committed with this file).

Result of the rule, checked against the expectation written down before running it (CLINC150 gets (a), the others get (b)):

| set | (a) plain, loss in both runs | (b) shots:4 | (c) shots:12 | choice |
|---|---|---|---|---|
| CLINC150 | 2, 2 (94.2%) **qualifies** | 3, 4 no | 1, 3 no | **(a) plain Haiku** |
| BFCL | 6, 7 no | 1, 1 (85.0%) qualifies | 1, 2 (71.7%) qualifies | **(b) shots:4** |
| CUAD | 4, 3 no | 1, -2 (81.3%) qualifies | -1, -2 (61.0%) qualifies | **(b) shots:4** |
| Banking77 | 3, 4 no | -6, -6 (93.3%) qualifies | -8, -7 (92.0%) qualifies | **(b) shots:4** |

The saved numbers give exactly the expected choice. The rule is not tuned after this.

## Fresh records

- **Evaluation records:** the old tuning split (hash `sha256(0:id)/2^32 >= 0.7`, `--holdout 0.7 --seed 0`), which no earlier variant was
  scored on: CLINC150 62, BFCL 45, CUAD 48, Banking77 54 records.
- **Example pool for `shots:k`:** the old held-out records with their gold answers (138 / 105 / 102 / 96), disjoint from the evaluation
  records by construction (the two halves of one split; asserted by `bench/suite/planner_holdout_score.py`). The old held-out records
  are the ones the plan was chosen on. **In production the examples would have to come from reviewed logs**, not from a benchmark's gold labels.
- Mechanism: `bench/suite/planner_holdout_run.py` runs `carpool replay` with the two halves of the split swapped; nothing else changes
  (same prompts, checks, retries, one record per request).
- **Not extended.** The converters (`bench/suite/real_*.py`) could in principle draw more records from the same public sources, but that
  needs downloads and a re-seeded selection that changes the record set, and Sonnet direct alone would cost about $0.7 more per
  doubling. The user approved about $2 (hard stop $3). Decided before running: use the 45-62 records. **This test is weak at that size:** a
  2-record tolerance is 3-4% of the set, and one record moves a verdict. Treat a pass or a fail by 1-2 records as inside the noise.
- Sonnet 5.5 direct is **run fresh on the evaluation records, once** (the saved direct runs do not cover them). Its own run-to-run spread
  is 1-3 records (`../NOISE.md`) and is inside the reference; it is not repeated.

## Success criterion

The planner's choice **works on a set** if, on the evaluation records, in **each of two runs** of the chosen Haiku plan:
1. its correct count is within 2 records of the fresh Sonnet direct count (net loss at most 2), AND
2. its cost is at least 60% below the fresh Sonnet direct cost (`bench/suite/prices.anthropic.json`, every call counted).

**The planner works overall if it works on all four sets.** A failing set is reported with the number of records and the direction;
the other sets are still run. The other two candidates are run on the same records in both Haiku runs (cents) and reported, labelled
as not part of the criterion. Scored by `bench/suite/planner_holdout_score.py` into `summary.json`.

## Budget

Approved about $2, hard stop $3 in total. Each run's estimate is printed first (no `--yes`). Estimated before the first call:
Sonnet direct on 209 records about $0.7 (from the saved per-record costs: $0.0032 / 0.0019 / 0.0044 / 0.0034 per record); Haiku
runs (three plans, twice) about $0.1-0.2.

## What this does and does not show (written in advance)

Fresh records, but the **same four datasets, the same two models**, and labelled examples are required for plans (b). One split, 45-62
records per set. It cannot show that the rule transfers to other datasets or models. A positive result would mean the choice made on
one half of a split held on the other half; a negative result would mean it was fit to the first half.

## Running total

| run | spend |
|---|---|
| Sonnet 5.5 direct, 4 sets (209 records, once) | $0.705 |
| Haiku, 3 plans x 4 sets, run 1 | $0.260 |
| Haiku, 3 plans x 3 sets (CLINC150, BFCL, CUAD), run 2 | $0.222 |
| Haiku, Banking77 run 2 (only the plain `direct` row paid, $0.011; the shots rows made no successful request) | $0.011 |
| **total** | **$1.20** (approved about $2, hard stop $3) |

An earlier attempt of the first batch exited with `ModuleNotFoundError: anthropic` before any request (no cost); `pip install anthropic` fixed it.

# Results (run 29 Nov 2026)

Scored by `bench/suite/planner_holdout_score.py` into `summary.json`; per-record answers for every run are in `sonnet/`, `haiku-run1/`,
`haiku-run2/` (`<set>-answers.json`, with `<set>.json` reports holding cost and provenance).

## What was not completed: Banking77, run 2

During Banking77 run 2 **every request of the two shots plans failed with zero tokens and no cost, and a rerun failed for all three
plans.** A single probe then returned `401 authentication_error: invalid x-api-key` (request ID `[request ID omitted]`): the workspace
key stopped being accepted partway through the run. Per the study's rule we stopped, made no further calls, and did not substitute anything.
The failed outputs are kept in `haiku-run2/failed-attempt-banking77/` (attempt 1 has a valid plain-Haiku row, 35/54, and two all-unresolved
shots rows; `attempt2/` is all-unresolved). They are not scored. **Banking77's criterion needs two runs; it has one, so its verdict is incomplete.**

## Per set (evaluation records = old tuning split; Sonnet direct fresh, once)

| set (n eval) | Sonnet direct | chosen plan (rule) | run 1 correct (saving) | run 2 correct (saving) | verdict |
|---|---|---|---|---|---|
| CLINC150 (62) | 56 | (a) plain Haiku | 57 (94.5%) | 59 (94.2%) | **works** (Haiku +1, +3) |
| BFCL (45) | 43 | (b) shots:4 | 39 (85.7%) | 38 (85.6%) | **fails on quality**: 4 and 5 records short (limit 2) |
| CUAD (48) | 33 | (b) shots:4 | 38 (82.0%) | 37 (82.0%) | **works** (Haiku +5, +4) |
| Banking77 (54) | 38 | (b) shots:4 | 44 (93.7%) | not obtained (key rejected) | **incomplete**: run 1 passes (+6); no repeat |

**Works overall: no.** It works on 2 of 4 sets (CLINC150, CUAD) in both runs, fails on BFCL (short by 4-5 records, direction: Haiku worse; cost was fine), and
Banking77 is untested for the second run (run 1 passes). Even if Banking77's second run had passed, BFCL's failure keeps the answer "no".

## The other candidates on the same records (not part of the criterion)

| set | plain Haiku, run 1 / 2 | shots:4 | shots:12 |
|---|---|---|---|
| CLINC150 (Sonnet 56) | 57 / 59 | 57 / 56 | 57 / 57 |
| BFCL (Sonnet 43) | 39 / 39 | 39 / 38 | 39 / 40 (72.5% saving) |
| CUAD (Sonnet 33) | 32 / 34 | 38 / 37 | 38 / 38 (62.5% saving) |
| Banking77 (Sonnet 38) | 34 / 35 (plain run 2 from the failed attempt) | 44 / n.a. | 42 / n.a. |

No candidate passes BFCL on these records (shots:12 in run 2, 40 vs 43, is still 3 short). So the BFCL miss is not a choice error among the three candidates.

## Reading

- The rule's choices held for CLINC150 and CUAD and, in its one run, Banking77; they did not hold for BFCL. BFCL on the old held-out records was 99 of
  100 for shots:4; on fresh records Sonnet direct got 43/45 and Haiku 38-39. At 45 records, 4-5 records is 9-11%; the earlier "within 2" on 105 records was
  a looser fraction (about 2%), so part of the difference is that the same absolute tolerance is tighter in relative terms here, and part is likely noise in a set this small.
  The evidence cannot separate "the choice was overfit to the first half" from "this half is harder for Haiku": Sonnet's own score is 43/45 (96%) here against 100/105 (95%) before, so
  Sonnet did not find these records harder; Haiku's did drop (99/105 = 94% before, 38-39/45 = 84-87% now). That favours a real, if small-sample, regression for shots:4 on BFCL.
- Savings held on every set (82-95%), so cost was never the failing criterion.
- Banking77 and CUAD pass by a wide margin because Haiku with examples beats zero-shot Sonnet (+4 to +6 records), as in the earlier study: examples carry label conventions.
  Sonnet with the same examples was not run.
- Sonnet direct's own run-to-run spread (1-3 records) is inside the reference; it was run once. CLINC150 Sonnet 56/62 = 90% here against 132/138 = 96% before:
  the fresh half is harder for Sonnet there, which makes CLINC150's pass easier.

## What this test does and does not show

Fresh records and disjoint examples, but the same four datasets, the same two models, labelled examples needed (here from the benchmark's gold labels; in production from
reviewed logs), 45-62 records per set, one split, Banking77 incomplete. It shows the per-set rule held on 2 of 4 sets in both runs and failed on 1; it does not show that it transfers to other data or models,
and a 2-record tolerance is 3-4% at this size.
