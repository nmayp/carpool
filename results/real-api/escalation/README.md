# Can a rule or an audit keep routing's quality? (offline replay of saved answers, 28 Nov 2026)

Question: Haiku 5.5 routing saves 92–98% but loses records; can an escalation rule send just the risky records to Sonnet, or an
audit catch the loss, so that quality equals direct's at a real saving? Answer on these four sets: **no rule or audit tested did, and the
random-audit baseline shows why.**

Method (`bench/suite/escalation_study.py`, study in `study.json`, spend $0.024):

- Haiku answered each dataset's **tuning split** (live, `*-tuning-haiku.json`; 62 / 45 / 48 / 54 records), so rules learn only from tuning data and are scored on the
  held-out records, as `carpool replay` does.
- Held-out Haiku answers are the saved `routed` answers and Sonnet's are the saved `direct` answers (`results/real-api/agree/*-answers.json`).
  Escalating a record means taking Sonnet's one-record answer, which is what an escalation request returns. Cost = the routed run's cost plus
  escalations times direct's cost per request. This is a simulation: nothing was re-run live, and Sonnet's own run-to-run noise (about ±1–3 records) is in the numbers.

## Rules learned on the tuning split

| run (direct correct) | Haiku only | length rule | risky-answer rule | length or risky | agree (for reference) |
|---|---|---|---|---|---|
| CLINC150 (132) | 129, −98.5% | none learned → 129 | none learned → 129 | 129 | 130, −91% |
| BFCL (100) | 93, −94% | none learned → 93 | none learned → 93 | 93 | 96, −79% |
| BFCL repeat (99) | 92, −93% | none → 92 | none → 92 | 92 | 94, −82% |
| CUAD (62) | 57, −92% | cut at 2,071 chars: 98 of 102 escalated → 62, **+3%** | 30 escalated → 59, −63% | 62, +3% | 60, −55% |
| Banking77 (68) | 65, −98% | cut at 23 chars: 92 of 96 escalated → 68, **−2%** | 8 escalated → 67, −90% | 68, −1% | 66, −75% |
| Banking77 repeat (70) | 64, −98% | 92 of 96 → 70, −2% | 8 → 66, −90% | 70, −1% | 66, −78% |

Cost is against direct's, per run. The **length rule** (the existing `routed:threshold` logic: learn a length above which the cheap
model fails more than 30%) either finds nothing (CLINC150, BFCL: the errors are not about length) or finds a cut so low that
it sends almost everything to Sonnet (CUAD, Banking77), which restores quality by giving up the saving. The **risky-answer rule** (escalate when Haiku's answer has a signature that was wrong at least half the time in tuning: the
label itself for classification, the null pattern otherwise) found nothing on CLINC150 and BFCL, and on Banking77 and CUAD escalated
8 and 30 records, all 8 and 21 of them Haiku errors. It added 1–2 correct on Banking77 (67 and 66 against direct's 68 and 70)
and 2 on CUAD (59 against 62): better than a random choice of the same size (65.2 / 64.5 / 58.5 expected), but still 1–4 below direct, learned from 54 or 48 records, and on one run each.

## Random audit: the cost of buying quality back blindly

If Sonnet re-answers a random share p of Haiku's answers (`random_audit_expected` in `study.json`), the expected correct count rises
roughly linearly from Haiku's to direct's, and cost from −98% to about direct's:

| run | p = 0.25 | p = 0.5 | p = 0.75 | p = 1 |
|---|---|---|---|---|
| CLINC150 (Haiku 129, direct 132) | 129.8, −74% | 130.5, −49% | 131.2, −24% | 132, +2% |
| BFCL (93, 100) | 94.8, −69% | 96.5, −44% | 98.2, −19% | 100, +6% |
| CUAD (57, 62) | 58.2, −68% | 59.5, −43% | 60.8, −18% | 62, +7% |
| Banking77 (65, 68) | 65.8, −73% | 66.5, −48% | 67.2, −23% | 68, +2% |

Reaching direct's quality by random checking costs as much as direct. The rules above beat this line a little on classification and not at all on BFCL.

## Audit as a go/no-go gate

Sample m records, have Sonnet re-answer them, adopt routing only if the Wilson 95% upper bound on Haiku-Sonnet disagreement is at most 5%.
Over 2,000 random samples per run, routing was adopted **0% of the time** at m = 30 and m = 60 on every run: the real disagreement
was 2.2% (CLINC150), 10–12% (BFCL), 31% (CUAD), 12–16% (Banking77). So the gate refuses routing correctly, but m = 30 already costs 22–31% of a full
direct run, and m = 60 costs 43–63%, so the audit is not much cheaper than the replay that `carpool replay` already does.
(CLINC150's 2.2% disagreement is real but the bound with 30–60 samples cannot show it is under 5%.)

## What this does and does not show

- On these four sets and these two models, no escalation rule or audit gave **direct's quality at a large saving**. The best case, the risky-answer rule on Banking77, saved about 90%
  and ended 1–4 records below direct. That is inside noise of direct's own run-to-run spread, but it is also the same size as the loss we are trying to remove, so it is not proof of parity.
- Not tested: a middle-tier model, Sonnet verifying Haiku's answers rather than re-answering, learned scores richer than the two rules above, or larger tuning splits (these have 45–62 records).
  Any of those could do better; none was run.
- Quality here is against gold labels that direct Sonnet itself misses often (6 / 5 / 40 / 28 of the held-out records), so part of any gap is label noise rather than cheap-model error.
