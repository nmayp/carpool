# Routing modifiers that keep quality (study started 28 Nov 2026)

Question: routing to Haiku 5.5 saves 92-98% against Sonnet 5.5 direct but loses records (BFCL -7 to -8 of 105, CLINC150 -3 of 138,
Banking77 -3 to -6 of 96, CUAD about -5 of 102, noisy). Can a **modifier that makes the cheap answer itself better**, with no
detector, close that gap? Where the loss comes from: `results/real-api/routing-anatomy.json` (records Haiku gets wrong and Sonnet
gets right, "A": CLINC150 3, BFCL 9-10, CUAD 12, Banking77 7).

## Pre-registered success criterion (written before the first live run of this study)

A modifier **works on a dataset** if, on the same held-out records (`--holdout 0.7 --seed 0`, bench/suite/data/*/workload.json),
both hold:

1. **Quality:** its correct count is within 2 records of the direct Sonnet 5.5 count (net loss at most 2).
2. **Cost:** its cost is at least 60% below direct's cost on the same records.

It **works overall** if it works on at least 3 of the 4 datasets (clinc150, bfcl-simple, cuad, banking77) **and** it works again on a
repeat run of each dataset where it passed. Cost is the replay row's `cost_usd` at `bench/suite/prices.anthropic.json` prices,
including every model call the variant made; a variant that needs an extra model call per record (a verifier) counts that call.

Fixed in advance:

- **Comparison base.** Direct is the saved run in `results/real-api/agree/*-answers.json` (`direct` plan): CLINC150 132/138,
  BFCL 100/105, CUAD 62/102, Banking77 68/96 (repeat runs: BFCL 99, Banking77 70). Haiku variants are run on the same held-out
  records and not compared with a fresh direct, to save money. Direct's own run-to-run spread is about 1-3 records
  (`results/real-api/NOISE.md`: CUAD sd 1.0-2.1 over three runs, range 56-65 over ten direct-like runs), so "within 2" is inside
  direct's own noise on CUAD and is a real constraint only on CLINC150, BFCL and Banking77. This is the tolerance the user set, not
  a claim that 2 records is no difference.
- **Plain routing baseline** is the saved `routed` plan (Haiku, grouped by 10, default effort): CLINC150 129, BFCL 93 (repeat 92),
  CUAD 57, Banking77 65 (repeat 64).
- **Budget.** About $8 approved, hard stop at $10 in total, cheapest experiment first; every run's estimate is printed before it
  is paid for and the running total is in this file.
- **Experiments (cheapest first, a failing branch is stopped):** X1 Haiku single-record at effort low / medium / high;
  X2 retrieved few-shot (k=4, k=12) from the tuning split; X3 X1 and X2 combined, only if both help; X4 Haiku's own confidence as a
  gate; X5 Sonnet as verifier, only if budget remains and something looks promising.
- **No post-hoc changes** to the criterion. A variant that misses it is reported as missing it, with how far.

## Log
(filled in as experiments run)
