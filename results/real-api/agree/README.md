# `grouped+routed:agree` on real data (Sonnet 5.5 main, Haiku 5.5 cheap, raw Anthropic API, 28 Nov 2026)

Haiku answers every held-out record twice (grouped by 10, then one per request); a record is accepted only when both
answers agree on every field; Sonnet re-answers the rest, one record per request. Same workloads, held-out split
(`--holdout 0.7 --seed 0`), prices (`bench/suite/prices.anthropic.json`) and plans as the earlier runs:
`direct,grouped,routed,grouped+routed:agree`. Runs go through `bench/suite/replay_capture.py`, which saves each
plan's per-record answers (`*-answers.json`); `bench/suite/agree_diag.py` turns them into `diagnostic.json`.
Reports: `<dataset>.json`; repeats `bfcl-simple-repeat1.json`, `banking77-repeat1.json`.

## Result: agree recovers part of routing's losses and never all of them

Correct records (held-out n in brackets). `routed` = plain Haiku-first routing.

| dataset | direct | grouped | routed | **agree** | planner's pick | agree cost vs direct (per correct) |
|---|---|---|---|---|---|---|
| CLINC150 (138) | 132 | 130 | 129 | **130** | direct | −91.1% |
| BFCL simple (105), run 1 | 100 | 102 | 93 | **96** | grouped | −78.0% |
| BFCL simple, repeat | 99 | 101 | 92 | **94** | grouped | −80.6% |
| CUAD (102) | 62 | 63 | 57 | **60** | grouped | −53.9% |
| Banking77 (96), run 1 | 68 | 70 | 65 | **66** | grouped | −74.7% |
| Banking77, repeat | 70 | 71 | 64 | **66** | grouped | −76.5% |

**`agree` was never recommended and never reached direct's quality.** It was 2 to 5 records below direct in every run
(−2 CLINC150, −4/−5 BFCL, −2 CUAD, −2/−4 Banking77). Against `routed` it gained 1, 3, 2, 3, 1, 2 records.
Its saving is much smaller than routing's (−54% to −91% against −92% to −98%), because every record is answered twice.

## Escalation and where the money goes

The estimator assumes 20% escalation. Measured share of records in `escalated` route (Sonnet re-answered):

| dataset | escalated | cost, agree plan | of which Sonnet escalations (estimate) | of which Haiku passes |
|---|---|---|---|---|
| CLINC150 | 2/138 (1.4%) | $0.0391 | $0.0065 | $0.0326 |
| BFCL | 7/105 (6.7%); repeat 5/105 | $0.0419; $0.0365 | $0.0132; $0.0095 | $0.0287; $0.0271 |
| CUAD | 27/102 (26.5%) | $0.1991 | $0.1226 | $0.0765 |
| Banking77 | 12/96 (12.5%); repeat 10/96 | $0.0814; $0.0735 | $0.0414; $0.0346 | $0.0400; $0.0389 |

The split is derived: Sonnet requests in the plan times direct's cost per request (the report stores cost per plan, not per model).
CUAD's long excerpts and null-versus-span disagreements make it escalate most, so it saves least.

## The diagnostic: what survived because both cheap passes agreed

| dataset | routed wrong | fixed by agree | still wrong | routed right but agree wrong | wrong answers accepted because both Haiku passes agreed | wrong after Sonnet escalation |
|---|---|---|---|---|---|---|
| CLINC150 | 9 | 1 | 8 | 0 | 7 | 1 |
| BFCL | 12 | 4 | 8 | 1 | 7 | 2 |
| BFCL repeat | 13 | 4 | 9 | 2 | 9 | 2 |
| CUAD | 45 | 8 | 37 | 5 | 24 | 18 |
| Banking77 | 31 | 5 | 26 | 4 | 24 | 6 |
| Banking77 repeat | 32 | 4 | 28 | 2 | 25 | 5 |

The open question had an answer: **real Haiku errors are mostly shared across the two passes.** Agreement
fixed 1 of 9, 4 of 12, 4 of 13, 8 of 45, 5 of 31 and 4 of 32 of routing's errors (about 10–33%), and 7–25 wrong answers per dataset
were accepted with two matching votes. Most were also wrong in direct Sonnet, i.e. gold labels that a model
reads differently or strictly (`diagnostic.json`, field `shared_wrong_also_wrong_in_direct`: 5 of 7, 2 of 7, 3 of 9, 21 of 24, 22 of 24, 22 of 25), so
no cheap-model check could catch them. Those are label ambiguity (CLINC150, Banking77: neighbouring intents, `oos`) or
span-boundary/normalisation strictness (CUAD, BFCL). Agreement also added a few losses (`routed` right, `agree` wrong: 0, 1, 2, 5, 4, 2), when Sonnet's escalated answer was wrong where Haiku's had been right.

Examples (`diagnostic.json` has five per dataset, with the text, gold, both cheap passes' answer and direct Sonnet's):

- CLINC150, "is there a fee for cancelling a flight i've booked": gold `oos`, both Haiku passes and Sonnet said `cancel_reservation`.
- Banking77, "I topped up but it didn't complete": gold `pending_top_up`, both said `top_up_failed` (so did Sonnet).
- Banking77, "Can you explain your exchange rate policy? I don't think I received the correct amount of cash...": gold `wrong_exchange_rate_for_cash_withdrawal`, both Haiku passes `wrong_amount_of_cash_received`, Sonnet right.
- BFCL simple_113 (dice roll): both Haiku passes added an unrequested `die_sides: 6` argument, Sonnet did not.

## Cost of this experiment

Estimates printed before each run: $0.55 CLINC150, $0.34 BFCL, $0.65 CUAD, $0.35 Banking77. Actual (sum of the four plans' reported cost):
CLINC150 $0.580, BFCL $0.379, CUAD $1.109, Banking77 $0.500; repeats BFCL $0.377, Banking77 $0.497. Total $3.44.
Repeats were run for BFCL and Banking77 only (CUAD was not repeated: it costs $1.1 and its noise, about 3 records, is larger than agree's gain).
The BFCL and Banking77 repeats gave the same picture. One run of CLINC150 and CUAD each.
