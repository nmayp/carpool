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
