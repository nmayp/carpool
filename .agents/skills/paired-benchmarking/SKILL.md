---
name: paired-benchmarking
description: Design and interpret paired performance and quality experiments for Carpool changes. Use when comparing baselines, investigating regressions, or checking whether results transfer across models and clients.
---

# Paired benchmarking

1. Define the primary comparison, the workload, and the quality floor. Record the minimum useful improvement, the comparison set, and the run budget before evaluating a candidate. If the agreed target is missed, retain the result and explain what remains unresolved.
2. Pair by task and starting revision. Within each condition keep the client, model, effort, check set, and other relevant settings fixed. Balance arm order when practical and record cache conditions, retries, failures, and interrupted runs. Keep check definitions and held-out task inputs outside the editable checkout.
3. Include the current behavior, a simple baseline, and the strongest relevant comparison you can reproduce fairly. Log why a method cannot be compared directly. Keep each client and model as its own comparison when calibrating transfer.
4. Report quality first. Use the matched check outcomes, named regressions, pass counts, and task acceptance. Include all attempted tasks in the use totals. Report total and uncached tokens, tokens per accepted task when defined, and latency when relevant. If the candidate accepts zero tasks, show that explicitly.
5. For uncertainty, choose the independent unit. If multiple seeds share a task, resample entire task blocks when estimating across-task uncertainty. Recompute the same paired statistic in every resample, including both numerator and denominator for ratios. With few tasks or zero accepted tasks in resamples, show per-pair results and the limitation. Treat missing data and quality failures as distinct outcomes.
6. Use development tasks for iteration. Run final comparisons on tasks held back from tuning. If repeated decisions already used that set, classify it as development data and use a fresh final set for the next claim. Carry a few positive, ambiguous, and negative cases into a matched frontier-model check when authorized.
7. Claim a win only when the evidence supports the chosen target and quality floor. Report uncertainty, regressions, and where the result reversed. If the run budget ends before the target, return the strongest supported result and the next discriminating experiment.

For supported local captures, use the existing `carpool session check`, `measure`, and `compare` commands. Save aggregate reports, immutable settings, and enough metadata to reproduce the experiment. Keep raw conversation data private.
