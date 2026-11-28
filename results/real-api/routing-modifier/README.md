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

## Running total

| experiment | spend |
|---|---|
| probe (2 tiny calls) | $0.00 |
| X1 effort (4 sets x 3 plans) | $0.30 |
| **total** | **$0.30** (limit $10) |

## X1. Haiku single-record at effort low / medium / high: **no**

`x1-effort/` (reports `<set>.json`, per-record answers `<set>-answers.json`, scored summary `summary.json` by
`bench/suite/modifier_score.py`). Haiku 5.5 answers one record per request (plan `direct` on Haiku). Docs checked: Haiku 5.5
takes adaptive thinking only, `output_config.effort` low to max, default medium; thinking tokens are billed as output tokens
($0.50 per million). "medium" is therefore the model's default, and the saved plain routed run was also at the default effort
but grouped by 10. Correct records on the same held-out records, direct = saved Sonnet run:

| set (n) | Sonnet direct | plain routed (grouped) | Haiku single, medium | low | high | saving vs direct |
|---|---|---|---|---|---|---|
| CLINC150 (138) | 132 | 129 | 130 | 130 | 129 | 94% |
| BFCL (105) | 100 | 93 | 96 | 95 | 94 | 90-91% |
| CUAD (102) | 62 | 57 | 60 | 56 | 63 | 91-92% |
| Banking77 (96) | 68 | 65 | 64 | 64 | 65 | 94% |

Pre-registered criterion (net loss at most 2, saving at least 60%): medium passes CLINC150 (-2) and CUAD (-2) only; low passes
CLINC150 only; high passes CUAD only (+1). **No effort level passes 3 of 4 datasets, so none works overall and no repeat was run.**
Cost is never the problem (90-94% cheaper); quality is. What the data says:

- Effort moves output tokens by about 10-40% (CLINC150 12.3k / 15.4k / 17.0k for low / medium / high; CUAD 37k / 42k / 50k) but not
  accuracy in a consistent direction. CUAD went 56 / 60 / 63 for low / medium / high, which looks like a trend but sits inside CUAD's
  own run-to-run range (56-65 over ten identical direct-like runs, `../NOISE.md`); the other three sets show no gain from high effort
  (BFCL 96 / 95 / 94, Banking77 64 / 64 / 65, CLINC150 130 / 130 / 129).
- Single-record Haiku beats grouped Haiku on BFCL (+3) and CUAD (+3) and CLINC150 (+1) and loses 1 on Banking77, so part of
  routing's loss was grouping, not the model. It is still 4 records short of direct on BFCL and Banking77.
- Records won back of the "A" pool (Haiku wrong, Sonnet right; 3 / 9 / 12 / 7 records): medium 1/3, 4/9, 8/12, 2/7; low 0/3, 4/9,
  6/12, 3/7; high 0/3, 3/9, 8/12, 3/7. The A pool is small, so each count has a wide margin: 1 record on CLINC150 is one third.
