---
name: hypothesis-generation
description: Generate independent, falsifiable explanations and competing Carpool changes from benchmark failures and research. Use before selecting a candidate, when observations contradict expectations, or when the loop keeps proposing variants of the same approach.
---

# Hypothesis generation

1. Write the observation with task IDs, baseline, metric, uncertainty, and missing evidence. Distinguish the observed failure from the explanation you suspect.
2. Generate explanations before choosing an intervention. Include a measurement artifact, a workload or model interaction, and a mechanism in the method when each is plausible. Derive predictions that would differ across explanations.
3. Propose candidates from genuinely different mechanisms. Start with a simple rule and an unchanged baseline, then consider exact preprocessing, grouping or scheduling, preserving more evidence, changing retries, or deliberately abstaining. Use the measured failure to select which mechanisms are relevant.
4. Borrow an idea from another field by mapping its objects and assumptions to the problem. State where the analogy breaks. Specify a small ablation that removes the borrowed mechanism while keeping the rest of the candidate fixed.
5. Before looking at evaluation results, write a candidate card for each serious proposal. Record the hypothesis, predicted win and failure case, comparison, disconfirming result, implementation effort, and first test. Prefer inexpensive experiments that distinguish competing explanations.
6. After testing, log which prediction failed and which alternative survived. Preserve negative results and update the next test from that evidence. Treat changes chosen after seeing a result as exploratory until they are tested on fresh cases.

Example rival explanations for a savings drop include greater retry cost, a warm baseline cache, and lost evidence that forces extra lookups. Each predicts a different pattern in retries, cache counts, and tool calls.

When several iterations revisit one mechanism, return to the failure itself.
Derive alternatives that change different parts of the computation, such as
what a model must communicate, what can be reconstructed locally, and what a
checker can observe. For each, identify its closest known method and a strong
simple implementation that might already capture its whole advantage. Write
down which experiment would distinguish them. Where a claim relies on an
unobservable choice, compute its oracle bound and test a choice made using
only information available at deployment. A small or negative result is a
reason to reconsider the mechanism before tuning it again.
