---
name: mathematical-modeling
description: Derive and check mathematical models for Carpool decisions about grouping, routing, evidence selection, cache use, and retries. Use when turning a measured bottleneck into variables, constraints, a bound, or an algorithm.
---

# Mathematical modeling

1. State the decision, observables, unknowns, and units. Write down what can be known before a run. Identify outcomes that require measurement and avoid using them to choose an action in advance.
2. Select a model based on the bottleneck. Use dependency graphs for grouping, constrained optimization for trading effort against acceptance, and queueing models when waiting and arrival rates matter. Use a simple model first and write down where it breaks.
3. Derive a concrete decision rule. Show intermediate reasoning, sufficient conditions, and the difference between a guarantee and a result that depends on an estimated parameter.
4. Calculate a bound or exact answer on a small instance. Compare the candidate and a simple heuristic against the exact result. Try counterexamples, boundary cases, scaling, and sensitivity to the least reliable assumptions.
5. Turn the derivation into a testable prediction on a named task family. Report the conditions where the method should win, the conditions where it should abstain, and which observation would disprove the model.

## Worked example

Let `h` be the repeated instruction and tool-schema overhead per call, `n` the number of tasks, `d` the extra shared-call coordination cost, `q_i` the probability task `i` needs a retry, and `r_i` the tokens in that retry. With other content held constant and one retry at most, grouping has lower expected use when

```text
(n - 1) h > d + sum_i(q_i * r_i)
```

This follows by subtracting a single shared overhead plus expected retry costs from `n` separate overheads. Summing retry costs uses linearity of expectation, so it does not require independent failures. The estimate still depends on the assumptions about content and retries. Track shared or cached input separately and add terms for unequal content, multiple retries, or failed baseline calls when those matter. A dependency edge or an unsupported answer remains a quality problem even when the inequality favors grouping.

Model a dependency as a directed edge from prerequisite to consumer. A possible round of grouping only draws from ready tasks. If some ready tasks also compete for resources or incompatible context, represent those conflicts separately and test the grouping algorithm against exhaustive feasible partitions on small graphs.

Output the model, derivation, limiting cases, counterexample or falsifier, and a measurement plan. For symbolic or formal checks, use an available solver to check a specific claim and record exactly what it verified.
