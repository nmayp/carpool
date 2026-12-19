# carpool docs

Run `carpool savings --latest` in an existing Claude Code project or `carpool code "explain how retries work"` for a live task that uses your account. Try `carpool savings --demo` offline first. The estimate compares later tasks with fresh chats. If you already use one chat, see the [local trial](guides/session-measurement.md#local-experiment) to compare settings on that same workflow.

[Session measurement](guides/session-measurement.md) · [The band and the plan](guides/claude-code-band.md) · [Reference](reference/)

## start here

- [Try the offline demo](guides/get-started.md).
- [Use a plugin or connect a coding agent, app, or model](guides/connections.md).
- [Batch similar calls](guides/EXTRACT.md), such as pulling the same fields from lots of documents.
- [Put carpool in front of an existing LLM app](guides/SERVE.md) and try a policy on one workflow.

## go deeper

<details>
<summary>Find where you're spending and test a cheaper option</summary>

- [Audit usage logs](guides/AUDIT.md) to find repeated prompts and costly workflows.
- [Replay a workload](guides/REPLAY.md) on held-out examples with the same checks for every plan.
- [Test chat, retrieval, and agent sessions](guides/CONVERSATIONS.md), or [capture real developer traffic](guides/DEV-TRAFFIC.md).
- [Set up a paired evaluation for your own app](guides/EVALUATE.md).

</details>

<details>
<summary>Run exact work locally and roll out what passes</summary>

- [Turn repeated calls into a checked function](guides/compile.md).
- [Set up an SDK or LiteLLM gateway and roll out a plan](guides/GATEWAY.md).
- [Check a deployed workflow for drift](guides/DRIFT.md).

</details>

## results and limits

- [Claude Code results](CLAUDE-CODE-RESULTS.md) cover the queue defaults, helper comparisons and the limits of session estimates.
- [Batching and compiled-code results](RESULTS.md), with the baselines and regressions.
- [Developer workflow results](guides/DEV-TRAFFIC.md#run-repairs-and-local-verification), including small repairs checked by tests. [Already-cached sessions](guides/DEV-TRAFFIC.md#check-clients-that-already-cache) have their own results.
- [Benchmark suite and datasets](reference/BENCHMARKS.md), [dataset credits](reference/DATASETS.md), and the [results board](BOARD.md).
- [How the savings estimate works](reference/SAVINGS-MODEL.md) and [related work](reference/RELATED-WORK.md).

Savings depend on the workload. Read the quality checks and the comparison baseline before applying a result to your app.

## find things in the repo

| folder | what's there |
| --- | --- |
| [`carpool/`](../carpool/) | Python package, command line, and proxy |
| [`examples/`](../examples/) | Runnable examples, including offline extraction and rollout |
| [`integrations/`](../integrations/) | Editor and gateway setup |
| [`bench/`](../bench/README.md) | Benchmark runners and task sets |
| [`results/`](../results/README.md) | Saved measurements and reports |
| [`tests/`](../tests/) | Automated checks |

[Contribute a fix or benchmark](../CONTRIBUTING.md) · [Changelog](../CHANGELOG.md) · [Citation](../CITATION.cff)
