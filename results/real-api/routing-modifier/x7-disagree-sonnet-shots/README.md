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
