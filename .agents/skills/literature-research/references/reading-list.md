# Starter reading list

These papers address different parts of the problem. Use them to find newer variants and choose credible baselines for a specific experiment.

- **Grouping.** Study how the authors share one request across independent inputs and how they measure cost and quality. Test separately whether the result carries over when the agent has an editable repository and tools. [Batch Prompting](https://arxiv.org/abs/2301.08721)
- **Evidence selection.** Compare learned prompt compression with exact filtering and a full-evidence baseline. Check whether removed evidence changes code or test outcomes. [LLMLingua-2](https://arxiv.org/abs/2403.12968)
- **Routing.** Examine how a router chooses between models using preference data. Ask whether preferences predict acceptance by the coding-task checks and whether gains persist on unseen workloads. [RouteLLM](https://arxiv.org/abs/2406.18665)
- **Context retrieval.** An example of evaluating retrieval for coding agents. Use it to ask whether a reduction in context removes evidence that the final patch needs. [ContextBench](https://arxiv.org/abs/2602.05892)
- **Repeated evaluation.** Adaptive reuse can leak information about the holdout into the choice of candidate. Review the assumptions before borrowing the formal method. Reserve a separate final evaluation in the initial experiment. [Generalization in Adaptive Data Analysis and Holdout Reuse](https://arxiv.org/abs/1506.02629)

## Search record

Record query, index, search date, date range, and inclusion and exclusion criteria. For each included paper, record the identifier, version, primary source, evidence location, reproduced result when available, and transfer assumption. For an unresolved disagreement, state an experiment that could resolve it.
