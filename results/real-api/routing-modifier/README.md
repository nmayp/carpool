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
| X2 retrieved shots, run 1 (4 sets x 3 plans) | $0.55 |
| X2 repeat (same) | $0.56 |
| X4 confidence gate (tuning + held-out, 4 sets; no separate estimate was printed, expected about $0.1-0.15 from X1's per-plan costs) | $0.16 |
| X5 Sonnet verifier on the shots:4 answers (verifier calls only; Haiku answers reused) | $1.10 |
| X3 effort low / high with shots:4 (4 sets) | $0.43 |
| **total** | **$3.10** (limit $10) |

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

## X2. Haiku with retrieved few-shot examples (`shots:k`): **works on 3 of 4 sets, twice**

`x2-shots/` (run 1) and `x2-shots/repeat1/` (repeat): reports `<set>.json`, per-record answers `<set>-answers.json`, scored
`summary.json`. Plan `direct+shots:k` on Haiku 5.5 (default effort), one record per request, k nearest labelled records of the
**tuning split** (TF-IDF cosine, `carpool/shots.py`; tuning split 62 / 45 / 48 / 54 records, held-out records never used as
examples; no held-out record has an exact-text twin in the tuning split). Each plan's `direct` row (Haiku, no shots) is a second
measurement of Haiku-medium and is in the table too. Correct records, run 1 / repeat; saving is against saved Sonnet direct's cost:

| set (n) | Sonnet direct | plain routed | Haiku, no shots (X1, run, repeat) | **shots:4** | saving | **shots:12** | saving |
|---|---|---|---|---|---|---|---|
| CLINC150 (138) | 132 | 129 | 130, 130, 130 | 129 / 128 | 93.5% | 131 / 129 | 92.5% |
| BFCL (105) | 100 | 93 | 96, 94, 93 | **99 / 99** | 85% | **99 / 98** | 71.8% |
| CUAD (102) | 62 | 57 | 60, 58, 59 | **61 / 64** | 81% | **63 / 64** | 60.8-61.3% |
| Banking77 (96) | 68 | 65 | 64, 65, 64 | **74 / 74** | 93.4% | **76 / 75** | 92.0% |

Against the pre-registered criterion (net loss at most 2 **and** saving at least 60%):

- **shots:4 meets it on BFCL, CUAD and Banking77 in both runs, and misses CLINC150 in both (-3, -4).**
- **shots:12 meets it on BFCL, CUAD and Banking77 in both runs; on CLINC150 it met it once (131, -1) and missed once (129, -3).**
- So both "work overall" by the pre-registered rule (3 of 4 datasets, each confirmed by the repeat). **shots:4 is the one to use**: same
  three sets, 81-93% cheaper, against shots:12's 61% on CUAD, which clears the 60% bar by 1 percentage point in both runs and would not
  survive a slightly longer output. k=12 buys nothing measurable over k=4 on these sets.

What this does and does not show:

- The comparison is **Haiku with examples against Sonnet without examples**. On Banking77 Haiku + shots is 6-8 records *above* direct: the examples carry the
  dataset's label conventions (the single nearest example already has the gold label for 59 of 96 held-out records), which a zero-shot
  model cannot know. So "within 2 records of direct" is met, but part of it is "examples help any model". **Sonnet with the same examples was not run**, so how much a
  few-shot direct would gain is not measured. Against a zero-shot direct, which is what the user runs today, the claim stands.
- Net parity hides churn: against direct, shots:4 lost 4-10 records and gained 3-10 per set (e.g. BFCL lost 5 / gained 4, then 4 / 3;
  CUAD 10 / 9, then 6 / 8). It is not the same records; it is a similar count.
- CLINC150 does not work: 150 intents and a 62-record tuning split mean the nearest examples are seldom the right intent (the nearest
  neighbour's label equals the gold in 26 of 138 records), so the examples help little and Haiku stays 2-4 below direct. A bigger tuning split may help; not tested.
- Haiku's own repeat noise is 1-3 records (BFCL 93-96, CUAD 58-60 without shots), so single-run differences of 1-2 records, in
  either direction, are not findings. The criterion was set with that in mind and every pass above holds in both runs.
- The tuning examples are from the dataset's labelled records. In production they would have to come from logged answers that someone reviewed;
  an unreviewed log would teach Haiku its own mistakes.

## X4. Haiku's own confidence as a gate: **no (2 of 4 sets pass, and those by luck, not by the gate)**

`x4-confidence/<set>.json` (per-record answers and confidences for the tuning and held-out records, metrics; script
`bench/suite/confidence_gate.py`). Haiku 5.5 (default effort, one record per request, no examples) adds `confidence` (low, medium,
high) to its answer; the cut (flag at or below low, or at or below medium) is chosen on the tuning split by Youden's J and applied to
the held-out records; flagged records are re-answered by Sonnet (simulated with its saved direct answer, cost = direct's cost per
request). "A" here = this run's Haiku wrong where saved Sonnet direct is right, so the pool differs from the earlier anatomy's (which used the grouped routed run).

| set | Haiku / Sonnet correct | AUROC tuning | AUROC held-out | cut (from tuning) | flagged | wrong caught | A caught | correct after escalation | saving vs direct |
|---|---|---|---|---|---|---|---|---|---|
| CLINC150 | 129 / 132 | 0.53 | 0.78 | low | 6 | 1 / 9 | 1 / 3 | 130 | 89% |
| BFCL | 95 / 100 | 0.74 | 0.67 | medium | 20 | 5 / 10 | 3 / 6 | 97 | 72% |
| CUAD | 62 / 62 | 0.54 | 0.64 | low | 3 | 2 / 40 | 1 / 7 | 63 | 88% |
| Banking77 | 64 / 68 | 0.77 | 0.81 | medium | 62 | 31 / 32 | 5 / 5 | 68 | 29% |

Against the criterion: **2 of 4 sets pass numerically, so it does not work overall.** CLINC150 (130 vs 132, 89% saving) and CUAD (63 vs 62, 88%) meet it, but the gate
caught only 1 of 9 and 2 of 40 wrong answers there: those scores are Haiku's own (X1 had 130 and 60 with no gate), not the gate's doing. BFCL ends 3 short (97 vs 100, fails on quality). Banking77 reaches direct's 68 only by flagging 62 of 96 records
(Haiku says "medium" or "low" about two thirds of the time), which costs 71% of direct and fails the 60% saving bar (29% saving).
So the verbalized confidence is weakly informative (AUROC 0.64-0.81 held-out) and, on the tuning splits of 45-62 records, the
learned cut is unstable (tuning AUROC as low as 0.53). With 3-7 "A" records per set, a gate that catches 1 of 3 or 5 of 5 proves little either way; the
whole-pool numbers (wrong caught) say the same thing. The simulation uses one run, no repeat (it failed the criterion on every set).

## Verdict against the pre-registered criterion

- **Works overall: `direct+shots:4` on Haiku 5.5** (and `shots:12`, at a higher price). It meets the criterion on BFCL, CUAD and Banking77 in both runs (3 of 4 sets,
  each repeated). It does not work on CLINC150 (128-129 against direct's 132).
- **Does not work:** reasoning effort alone (X1, 2 of 4 sets at best, not consistently); Haiku's confidence as a gate (X4, 2 of 4 sets, with the gate catching almost nothing there).
- **Not run:** X3 (effort plus examples; X1 showed no gain to combine) and X5 (Sonnet as verifier), neither for lack of budget ($1.57 of $10 spent).
  Whether a verifier would fix CLINC150, where examples do not help, is open.
- **Limits:** one held-out split per dataset (seed 0), two runs per modifier; direct is the saved Sonnet run, not re-run (its noise is about 1-3 records); examples come from the datasets' own labelled
  tuning records; the comparison is few-shot Haiku against zero-shot Sonnet, and Sonnet with examples was not measured; the plan with escalation (`direct+routed+shots:4`) is tested offline only.
- **Records won back (the "A" pool: Haiku wrong, Sonnet right, 3 / 9 / 12 / 7 per set in `../routing-anatomy.json`):** shots:4 won back 1 / 4 / 7 / 4 in run 1 and 0 / 5 / 8 / 4 in the repeat; shots:12 1 / 5 / 7 / 5 and 1 / 4 / 9 / 4;
  X1 medium 1 / 4 / 8 / 2. The counts understate the effect: shots:4 also loses 4-10 records per set that direct got right and gains 1-10 that direct got wrong (`x2-shots/**/summary.json`), so parity is a net of two changing sets.

## X5. Sonnet as verifier of Haiku's shots:4 answers: **fails the cost bar on every set** (`x5-verify/`)

Quality holds (net vs direct 0, −1, +1, +2 on CLINC150, BFCL, CUAD, Banking77), but the verifier alone costs $0.17 to $0.56 per set, about as much as
Sonnet's own direct call ($0.20 to $0.45). Total saving against direct: 55% (CLINC150), −4% (BFCL), −43% (CUAD), 35% (Banking77). Full table and reasons in
`x5-verify/README.md`. The verifier is a quality check that costs what it checks; with the same Sonnet price, checking is not a saving.

## X3. Reasoning effort combined with examples: **no gain** (`x3-effort-shots/`)

shots:4 at low effort passes BFCL, CUAD and Banking77 in one run (98, 60, 75), the same three sets as shots:4 at medium; at high effort it passes CUAD and Banking77 and misses BFCL (97). Neither
beats medium, so effort adds nothing to examples. Details in `x3-effort-shots/README.md`.

## Where this leaves the goal

- **Pre-registered goal met:** `direct+shots:4` on Haiku 5.5 works overall (3 of 4 sets, each in two runs), at 81–93% lower cost than direct.
- **Still open:** CLINC150 (intent classification with 150 labels and 62 tuning examples). Examples do not help there, a Sonnet verifier matches direct (132) but is too expensive, and Haiku's own confidence is too weak to gate on.
- **Not tried:** a verifier that runs only on records Haiku is unsure of (this is the escalation idea, which the earlier study found did not hold quality at a useful saving), and a larger tuning split for CLINC150.
