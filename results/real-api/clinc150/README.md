# CLINC150: real intent classification with out-of-scope queries (Sonnet 5.5 direct API, Haiku 5.5 cheap)

Workload: `bench/suite/data/clinc150/` (`bench/suite/real_clinc150.py`; CC BY 3.0, Larson et al. 2019).
200 utterances from the `plus` test split: 160 in-scope across 150 intents and 40 `oos` (20%), 151 labels in
the schema, `one_of` check. 138 held out, 62 for tuning. Report: `clinc150.json` (run 2026-11-28).
Cost of the replay: $1.10 (the pre-run estimate was $0.90).

| plan | correct | unresolved | requests | retry requests | cost | cost per correct vs direct [95%] | regressions / improvements vs direct |
|---|---|---|---|---|---|---|---|
| direct | 132/138 (95.7%) | 0 | 138 | 0 | $0.454 | — | — |
| direct-unchecked | 133/138 | 0 | 138 | 0 | $0.451 | −1.3% [−4%, +1%] | 1 / 2 |
| grouped (10) | 129/138 (93.5%) | 0 | 14 | 0 | $0.090 | −79.7% [−80%, −79%] | 5 / 2 |
| grouped+dedup | 130/138 (94.2%) | 0 | 14 | 0 | $0.100 | −77.6% [−78%, −77%] | 4 / 2 |
| routed (Haiku first) | 129/138 (93.5%) | 0 | 14 | 0 | $0.0067 | −98.5% [−99%, −98%] | 4 / 1 |

**Recommendation: keep direct calls.** Every cheaper plan scored 2–3 records (1.4–2.2 points) below direct,
which fails the default zero-drop rule. With 138 records the differences are inside the noise (95% intervals
overlap, regressions 4–5 against improvements 1–2), but all three point the same way.

## Does Banking77 generalise?

Partly. Banking77 (results/suite-live/banking77-claude-code.json): grouping −85% cost, 3 points lower
accuracy (67 vs 70 of 96), routing −99% and 6 points lower; planner kept direct. CLINC150, on the raw API: grouping
−78 to −80% cost, 2–3 points lower, routing −98.5% and 2 points lower; planner kept direct. Same
direction and same decision on both datasets, and every grouping/routing difference is within sampling noise on
both. The routing loss is smaller here, plausibly because CLINC150 is much easier for Haiku (direct is 96%
against 73% on Banking77). Different runners (Claude Code vs raw API), so the cost percentages are not
comparable. We did not run Banking77 on the raw API.

## Validation and retries

None fired: 0 retry requests and 0 unresolved records across all five plans, with the 151-label `one_of`
check active. Both models always returned a label from the list, so the check had nothing to reject.
For a closed label set, validation protects against nothing here; it would only matter for a weaker model.
The `oos` class is where the labels are noisiest (e.g. "is there a fee for cancelling a flight i've booked" is
gold `oos`); per-record outputs were not saved in this run, so we cannot say how many of the misses are `oos`.
