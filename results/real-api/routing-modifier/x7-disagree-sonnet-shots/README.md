# X7: disagreement gate with Sonnet answering the escalated records *with the same examples* (pre-registered)

Written and committed before any live call in this experiment.

## Why this variant
X6 (disagreement gate, Sonnet answers escalated records without examples) passed CLINC150 and Banking77 but lost records on BFCL:
Sonnet without examples was wrong on escalated records where Haiku with examples was right. X7 changes only the model that answers
escalated records: Sonnet 5.5 gets the same four nearest tuning-split examples that Haiku got.

## The rule (fixed now)
1. Haiku 5.5, one record per request, plain answer (`x1-effort/<set>-answers.json`, plan `direct`, medium effort) and Haiku 5.5 with the
   four nearest tuning-split examples (`x2-shots/<set>-answers.json`, plan `direct+shots:4`, run 1). Both are saved; they are reused, not re-run.
2. If the two Haiku answers agree on every schema field, the answer is the shots answer. Escalation does not happen.
3. If they disagree, or either fails the schema, the record goes to **Sonnet 5.5 with the same four examples** (built by `carpool/shots.py`
   from the tuning split only), one record per request. Sonnet's answer is final.
4. Held-out records: `--holdout 0.7 --seed 0`, the same records as every other run in this study.
5. Cost = both saved Haiku runs + the measured cost of the Sonnet calls. Direct is the saved Sonnet direct run
   (`results/real-api/agree/`). The saving is against direct's cost on those records.
6. The run is repeated once for every set (a second Sonnet call on each escalated record). A set passes only if both runs pass.

## Criterion (the study's, unchanged)
A set passes if the gate's correct count is within 2 records of direct's count on the same records (net loss at most 2) **and** the gate
costs at least 60% less than direct. The modifier works overall if it passes on all four sets, each in both runs.
Note: this criterion is stricter than the earlier "3 of 4" statement, because the user asked for all four datasets.

## Budget
Sonnet calls only on escalated records (about 41 per run from X6's simulation: CLINC150 5, BFCL 3, CUAD 22, Banking77 11), each with
the shot examples, so tens of thousands of input tokens per set. Estimate printed before spending; hard stop at the approved budget ($8; $3.10 spent so far).

## Result (run 1 and repeat, both live, $0.66 for all four sets and both runs)

| set (n) | direct | X7 gate, run 1 / repeat | net | escalated | saving | criterion |
|---|---|---|---|---|---|---|
| CLINC150 (138) | 132 | 130 / 130 | −2 / −2 | 5 | 83% / 86% | **pass, both runs** |
| BFCL (105) | 100 | 98 / 98 | −2 / −2 | 3 | 70% / 70% | **pass, both runs** |
| CUAD (102) | 62 | 65 / 65 | +3 / +3 | 22 | 11% / 11% | **fail (cost), both runs** |
| Banking77 (96) | 68 | 74 / 74 | +6 / +6 | 11 | 77% / 83% | **pass, both runs** |

Per-record answers: `<set>.json` (`runs[].answers`). Summary: `summary.json`. Zero unparseable Sonnet replies.

**Verdict: X7 passes three of four sets in both runs. It does not work on all four.** The failure is cost, not quality, on CUAD: the
gate needs two Haiku passes (about 26% of direct's cost on CUAD's long records) and escalates 22% of records to Sonnet, each with four
long examples. Quality is fine there (+3). We did not change the rule for CUAD after seeing this; the pre-registration stands.

Why CUAD is structurally expensive for this gate: each record is about 3,000 characters, so the two Haiku passes plus Sonnet on the
escalated share cost more than the saving allows. Cheaper variants (fewer examples, truncated records, dropping the second Haiku pass)
would each need their own pre-registration and a new live run before they could count.
