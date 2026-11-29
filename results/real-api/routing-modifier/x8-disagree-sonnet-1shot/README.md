# X8: X7 with one example for Sonnet on escalated records (pre-registered, before any call)

## Why
X7 passes CLINC150, BFCL and Banking77 in both runs, and fails CUAD on cost (11% saving). The cost is mostly Sonnet's input on the
22 escalated CUAD contracts, each with four long examples. Four examples are about 4x the input of one. This variant changes only that.

## The rule (same for all four sets, fixed now)
1. Haiku plain and Haiku with four examples: saved answers, no new Haiku calls (as in X7).
2. Agree on every schema field: keep the Haiku shots answer. Disagree or unparseable: escalate.
3. Escalated records go to Sonnet 5.5 with **one** example: the nearest tuning-split record (`carpool/shots.py`, k=1). Nothing else changes.
4. Same held-out records, criterion, and cost accounting as X7. Two runs of the Sonnet calls per set (the second run is the repeat).

## Criterion (unchanged)
Net loss at most 2 records against direct, and at least 60% cheaper, on each set in both runs. Works overall = all four sets pass in both runs.

## Budget
Estimated under $0.3 for both runs of all four sets (X7 was $0.66, and CUAD dominates it). The estimate is printed before the run.

## Result (live, two runs, $0.37)

| set (n) | direct | X8 run 1 / run 2 | net | saving | criterion |
|---|---|---|---|---|---|
| CLINC150 (138) | 132 | 130 / 130 | −2 / −2 | 83% / 86% | pass, both |
| BFCL (105) | 100 | 97 / 98 | −3 / −2 | 72% / 72% | **fail** (run 1 is net −3) |
| CUAD (102) | 62 | 64 / 64 | +2 / +2 | 44% / 44% | **fail** (cost) |
| Banking77 (96) | 68 | 74 / 73 | +6 / +5 | 74% / 81% | pass, both |

Verdict: **X8 passes two of four sets (CLINC150 and Banking77). It is worse than X7 (three of four).** One example instead of four cut
Sonnet's cost on CUAD (saving 44%, not the 52–60% the estimate suggested) and, on BFCL, one run lost 3 records against direct. The
rule is not kept, since it was pre-registered for all four sets and does not pass. One Sonnet reply on CUAD (run 1) was unparseable
and was replaced by the saved direct answer.
