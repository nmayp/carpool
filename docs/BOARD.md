# Results board

## Claude Code

[Measure your own settings](guides/session-measurement.md#local-experiment) · [Replication form](../.github/ISSUE_TEMPLATE/claude-code-comparison.yml)

## Replay workloads

Replays submitted with `junyir submit` (see docs/guides/EVALUATE.md). Each row is one workload: what the planner recommended against direct calls on held-out records. Synthetic and real data are marked. Failures are as useful as wins.

| task | kind | data | model / backend | held out | recommendation | cost per correct vs direct [95%] | quality direct → rec. | regressions (≤95%) | by | file |
|---|---|---|---|---|---|---|---|---|---|---|
| Banking77 intent classification (77 labels) | classification | real, public (PolyAI/banking77, CC BY 4.0) | claude-lean:claude-sonnet-5-5 | 96 | direct | — (kept direct) | 73% → 73% | 0 (≤4%) | junyir maintainers | [2026-11-28-banking77-claude-code.json](../results/community/2026-11-28-banking77-claude-code.json) |
| junyir suite: agent-fanout | agent-fanout | synthetic (bench/suite) | claude-lean:claude-sonnet-5-5 | 63 | routed | −99% | 100% → 100% | 0 (≤6%) | junyir maintainers | [2026-11-28-suite-agent-fanout-claude-code.json](../results/community/2026-11-28-suite-agent-fanout-claude-code.json) |
| junyir suite: contracts | long-context | synthetic (bench/suite) | claude-lean:claude-sonnet-5-5 | 36 | routed | −96% | 100% → 100% | 0 (≤10%) | junyir maintainers | [2026-11-28-suite-contracts-claude-code.json](../results/community/2026-11-28-suite-contracts-claude-code.json) |
| junyir suite: contracts, LLMLingua-2 | long-context | synthetic (bench/suite) | claude-lean:claude-sonnet-5-5 | 36 | grouped+compress | −67% | 100% → 100% | 0 (≤10%) | junyir maintainers | [2026-11-28-suite-contracts-llmlingua-claude-code.json](../results/community/2026-11-28-suite-contracts-llmlingua-claude-code.json) |
| junyir suite: invoices | extraction | synthetic (bench/suite) | claude-lean:claude-sonnet-5-5 | 84 | routed | −99% | 100% → 100% | 0 (≤4%) | junyir maintainers | [2026-11-28-suite-invoices-claude-code.json](../results/community/2026-11-28-suite-invoices-claude-code.json) |
| junyir suite: lean-api | extraction | synthetic (bench/suite) | claude-lean:claude-sonnet-5-5 | 67 | routed | −98% | 100% → 100% | 0 (≤5%) | junyir maintainers | [2026-11-28-suite-lean-api-claude-code.json](../results/community/2026-11-28-suite-lean-api-claude-code.json) |
| junyir suite: tickets | classification | synthetic (bench/suite) | claude-lean:claude-sonnet-5-5 | 99 | direct | — (kept direct) | 91% → 91% | 0 (≤4%) | junyir maintainers | [2026-11-28-suite-tickets-claude-code.json](../results/community/2026-11-28-suite-tickets-claude-code.json) |
