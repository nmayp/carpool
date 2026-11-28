# What grouping saves, and how to know before you spend (`savings model`)

Grouping puts several records in one request. It removes the shared part of the prompt (instructions plus schema)
from all but one of them, so what it saves depends on how large that shared part is next to the records.

## The model

Per record, with `F` the shared prefix in tokens, `r` the rest of one request, `o` the output tokens per record,
`k` the records per request, and `p_in`, `p_out` the model's input and output prices:

```
one call per record   (F + r) * p_in + o * p_out
groups of k           (F / k + r) * p_in + o * p_out
predicted saving      1 - grouped / direct
```

Two consequences:
- The most grouping can save on the input side is `F / (F + r)` of the input cost, however large `k` is. When `F` is small next to
  the records (CUAD: 483 prefix tokens against 1,051 for the rest of the request), expect little (the model predicted 18–19% for CUAD; 7–12% was measured). When it is large (CLINC150: 1,123 against 188), expect a lot.
- The model has nothing to say about quality. Grouping can lower accuracy independently of cost
  (see "What it does not cover").

`carpool audit` uses this formula for its "per-item fan-out" estimate and shows it as a share of the
workflow's spend (`evidence.share_of_workflow_spend`), so a small prefix reads as a small saving.

## Tested against the live replays on record

`bench/suite/savings_model.py` reads the replays in `results/` and predicts each one. The one fitted constant (real tokens per
chars/4 estimate of the prefix, 1.417) was fitted on the **five synthetic** workloads only, whose
prefix lengths were measured with `count_tokens` (`results/suite-api/cache-prefix-tokens.json`), and then applied unchanged to the
**real** workloads, which are therefore scored blind. Output tokens per record come from the direct run and are assumed equal in both arms. Source:
[`results/model/savings-model.json`](../results/model/savings-model.json).

| workload | kind | records per request | shared prefix F (tokens) | rest of request r | predicted saving | measured saving | error | output tokens grouped / direct |
|---|---|---|---|---|---|---|---|---|
| invoices | synthetic | 9.33 | 1564 | 237 | 65.5% | 71.4% | -5.9 pts | 0.90 |
| tickets | synthetic | 9.9 | 339 | 43 | 44.6% | 61.9% | -17.3 pts | 0.65 |
| contracts | synthetic | 5.14 | 289 | 2138 | 8.6% | 10.0% | -1.5 pts | 0.95 |
| agent-fanout | synthetic | 9.0 | 276 | 139 | 40.7% | 54.9% | -14.2 pts | 0.76 |
| lean-api | synthetic | 9.57 | 232 | 457 | 23.7% | 30.9% | -7.2 pts | 0.80 |
| cuad run 1 | real | 9.27 | 483 | 1051 | 19.3% | 12.0% | +7.3 pts | 1.27 |
| cuad run 2 | real | 9.27 | 483 | 1061 | 18.3% | 10.2% | +8.2 pts | 1.28 |
| cuad run 3 | real | 9.27 | 483 | 1061 | 18.4% | 6.9% | +11.5 pts | 1.38 |
| clinc150 | real | 9.86 | 1123 | 188 | 61.4% | 80.1% | -18.7 pts | 0.52 |
| bfcl run 1 | real | 9.55 | 378 | 268 | 35.8% | 37.0% | -1.2 pts | 0.94 |
| bfcl run 2 | real | 9.55 | 378 | 269 | 35.6% | 37.2% | -1.7 pts | 0.93 |
| bfcl run 3 | real | 9.55 | 378 | 274 | 35.2% | 38.2% | -3.0 pts | 0.90 |

Mean absolute error: **9.2 points on the synthetic** workloads (the fit set) and
**7.4 points on the real** ones (blind). If the measured change in output length is put into the same formula,
the errors fall to 3.4 and 2.1 points.

## What it does not cover

- **Output length changes under grouping and nothing free predicts it.** It was 0.52x on CLINC150 and 1.27x–1.38x on CUAD
  (the model writes longer spans in a group). This is the main remaining error, so the model can miss in either direction
  and its input-side maximum is not a hard ceiling (CLINC150 beat it).
- **Quality.** Grouping lost records on the two fine-grained classification sets (Banking77, CLINC150: 3 each), was level on CUAD
  and BFCL, and held on the synthetic sets. The model cannot see this; only a replay can.
- **Few points.** Twelve runs of eight workloads (five synthetic, three real), one fitted constant, one model family (Claude on the Anthropic API).
  Treat the errors as indicative, not as a guarantee.
- Banking77 is not in the table: its replay ran through the Claude Code CLI, which adds a ~1,100-token harness to every call.
  WildChat triage is left out because its workload is committed as script and hashes only, so its prefix cannot be rebuilt offline.

Reproduce: `PYTHONPATH=. python bench/suite/savings_model.py --out results/model/savings-model.json`.
