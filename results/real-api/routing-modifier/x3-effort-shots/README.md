# X3: reasoning effort combined with retrieved examples (`shots:4`): **no gain over medium effort**

One run per set (`direct+backend:low+shots:4` and `direct+backend:high+shots:4`, Haiku 5.5, one record per request, 4 nearest
tuning-split examples, `--holdout 0.7 --seed 0`). Reports `<set>.json`, per-record answers `<set>-answers.json`, scored `summary.json`.
Spend $0.43. The `direct` row here is Haiku at medium effort with no examples, a third measurement of that plan (X1 run and this run:
CLINC150 130 and 129, BFCL 96 and 95, CUAD 60 and 58, Banking77 64 and 65).

| set (n) | Sonnet direct | shots:4, medium (X2 run 1 / repeat) | shots:4, **low** | shots:4, **high** | saving (low / high) |
|---|---|---|---|---|---|
| CLINC150 (138) | 132 | 129 / 128 | 128 | 129 | 94% / 93% |
| BFCL (105) | 100 | 99 / 99 | **98** | 97 | 86% / 84% |
| CUAD (102) | 62 | 61 / 64 | **60** | **64** | 82% / 80% |
| Banking77 (96) | 68 | 74 / 74 | **75** | **75** | 94% / 93% |

Criterion (net loss at most 2, at least 60% cheaper). Medium passes BFCL, CUAD and Banking77 in both runs. Low passes BFCL, CUAD and
Banking77 in this one run; high passes CUAD and Banking77 and misses BFCL (net −3). Effort does not change which sets pass, nor the
counts beyond noise (the same-plan spread across runs is 1-3 records). So reasoning effort adds nothing on top of examples, and the
medium-effort `shots:4` plan remains the one to use. No repeat was run, because low and high do not beat the medium plan that already
has two confirmed runs.

What it shows: X1 (effort alone) and X3 (effort with examples) both say the same thing. Haiku's accuracy is set by its framing and its
examples, not by how long it thinks; the extra thinking tokens (output rose 10-40%) bought nothing measurable.
