# X6: disagreement gate between two cheap Haiku passes (offline, no new API calls)

Idea: Haiku answers each record twice, plain and with 4 retrieved examples (`shots:4`). Where the two answers agree, keep Haiku's
shots answer; where they disagree, send the record to Sonnet (its saved direct answer). Simulated from saved answers only:
Haiku plain (`../x1-effort/`, medium), Haiku shots:4 run 1 (`../x2-shots/`), Sonnet direct (`results/real-api/agree/`). Escalated records
score exactly like direct. Cost = both Haiku runs + escalations x direct's cost per record (the same approximation as the escalation study).
Same held-out records (seed 0, holdout 0.7) and the same pre-registered criterion as the rest of the study: net loss at most 2 records and at least 60% cheaper.

| set (n) | direct | gate | net | escalated | saving | criterion |
|---|---|---|---|---|---|---|
| CLINC150 (138) | 132 | 131 | −1 | 5 (4%) | 84% | pass |
| BFCL (105) | 100 | 97 | −3 | 3 (3%) | 73% | fail (quality) |
| CUAD (102) | 62 | 65 | +3 | 22 (22%) | 52% | fail (cost) |
| Banking77 (96) | 68 | 66 | −2 | 11 (12%) | 76% | pass |

**Two of four sets pass; the gate does not work overall.** Two things are visible in the table:

- Where the gate fails on BFCL, the cause is the escalated records: Sonnet's answer was wrong on some records where Haiku-shots was right (direct itself gets 100, but these were its errors). So escalation is not free: a second model can lose records too.
- On CUAD the disagreement rate is 22%, which makes the saving fall to 52%. It is also the only set where the gate beats direct (+3), which is within the spread of direct's own runs (56–65), so it is not evidence of anything.

We did not choose a gate per dataset after seeing these numbers (for example by using the gate on CLINC150 and Banking77 and `shots:4` on the others). That would be a post-hoc rule, and it would not be a result. A rule that passes on all four would need a new pre-registration and a live repeat; this is an exploratory, single-run simulation and should be read as such.
