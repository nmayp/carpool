<div align="center">

# carpool

**trying to make LLM calls cheaper while preserving quality :)**

[![PyPI version](https://img.shields.io/pypi/v/carpool-agents?label=PyPI&labelColor=202020&color=1840FF)](https://pypi.org/project/carpool-agents/)
[![CI](https://github.com/nmayp/carpool/actions/workflows/ci.yml/badge.svg)](https://github.com/nmayp/carpool/actions/workflows/ci.yml)
[![MIT license](https://img.shields.io/badge/license-MIT-1840FF?labelColor=202020)](LICENSE)

**[start here](#start-here)** · [demo](#watch-the-demo) · [results](#results) · [theory](#the-theory-behind-carpool) · [connections](#agent-compatibility) · [docs](docs/README.md)

</div>

Use your usual coding agent or LLM app. Carpool groups independent work, trims context, and checks whether the answers hold up.
In one cold-cache Sonnet benchmark, it cut cost per completed task by **36.1%** with **32/32 tasks completed in both runs**. [See the results](#results).

**Built for Claude Code first.** The theory and the measurements behind Carpool come from Claude Code. The other plugins below still work, but apart from one earlier Codex study we have not measured their savings. [Read the theory paper](docs/paper/carpool-theory.pdf).

## start here

### i use Claude Code

With [uv](https://docs.astral.sh/uv/) installed on macOS or Linux, install the CLI and enable Carpool.

```bash
uv tool install git+https://github.com/nmayp/carpool.git
carpool setup --agent claude --status-line
```

Start a new Claude Code session. Carpool's tools are available as you work, and the status line shows your recorded tokens.

[Setup, including Windows and existing status lines](docs/guides/connections.md#claude-code-quick-start) · [Compare a task and share the result](docs/guides/session-measurement.md#share-a-comparison) · [Codex setup](docs/guides/connections.md#codex)

### try it

Run the mock benchmark offline.

```bash
pip install carpool-agents
carpool bench
```

[Use Carpool from Python](docs/guides/get-started.md#use-it-from-python) · [Put the proxy in front of an existing app](docs/guides/SERVE.md)

### watch the demo

<div align="center">
  <a href="docs/assets/carpool-click-repair.mp4"><img src="docs/assets/carpool-click-repair.gif" alt="Saved Click parser repair with Claude Sonnet 5.5. The direct run used 36,366 input tokens across five model calls. The Carpool run used 18,397 across three calls. Both passed the same behavioral checks." width="820"></a>
  <br><sub><a href="docs/assets/carpool-click-repair.mp4">play the video (MP4)</a> · <a href="examples/click-repair/README.md">recorded Click repair</a> · <a href="examples/token-demo.md">offline demo</a></sub>
</div>

## what it does

Use the [plugin or MCP tools](docs/guides/connections.md#coding-agents) in your coding agent, or connect an app through [Python](docs/guides/EXTRACT.md) or the [proxy](docs/guides/SERVE.md).

<details>
<summary>tools at a glance</summary>

- **Make fewer calls.** Batching, deduplication, exact lookups, and compiled functions.
- **Send less context.** Caching, compression, prompt and history trimming, and focused file excerpts.
- **Try cheaper settings.** Provider batches, model and effort comparisons, and examples.
- **Check quality.** Paired replays, answer verification, retries, fallbacks, and rollout checks.

</details>

## how it works

![Where carpool sits: your agent or app sends tasks to the carpool policy (exact work as code, group the rest, trim the evidence, check every answer, retry what failed), which makes one call to a model backend; honest accounting runs under every path](docs/assets/architecture.svg)

When tasks can share a request, Carpool groups them, checks each answer against its source, and retries failures. To measure a coding session, compare two runs with the same starting revision, model, effort, cache conditions, and checks.

[Run the paired example](examples/session-comparison/README.md) · [Measure your own logs](docs/guides/session-measurement.md#measure-usage-and-quality)

## results

| Workload | Result | Evidence |
| --- | --- | --- |
| Developer tasks with a cold cache · Sonnet 5.5 | **36.1% lower cost per completed task**, 32/32 completed in both runs | [Saved comparison](results/dev-workflows/sonnet-conversation-cache.json) |
| Developer tasks with a cold cache · Haiku 5.5 | **23.3% lower cost per completed task**, 31/32 completed in both runs | [Saved comparison](results/dev-workflows/haiku-conversation-cache.json) |
| SDK clients that already cache | **220 requests passed through**, with zero rewrites | [Saved cache checks](results/dev-workflows/existing-cache.json) |

These runs used specific Anthropic models and workloads. Costs use provider list prices.
[Read the methods and limits](docs/guides/DEV-TRAFFIC.md#compare-completed-developer-workflows) · [Browse all results](results/README.md)

<details>
<summary>what we measured in Claude Code</summary>

- Giving one helper agent six related tasks in a row, at low effort, used 60.4% fewer uncached and output tokens per passing task than one task per helper. On a price-weighted bill that also counts cache reads, the saving was 28.6%. All 24 tasks passed.
- Low effort on its own saved 36% of those tokens on large bug fixes but only 12.6% on the bill. On implementation tasks it raised the bill by 5.6%, because cache reads are most of the bill.
- This was a small test: 6 tasks per family, written and measured by us. The numbers come from [`seq-sessions-implement.json`](bench/optimizer_lab/results/seq-sessions-implement.json), [`one-task-sessions.json`](bench/optimizer_lab/results/one-task-sessions.json) and [`price-weighted.json`](bench/optimizer_lab/results/price-weighted.json). The [research diary](bench/optimizer_lab/DIARY.md) has the details and the limits.

</details>

## the theory behind carpool

Why grouping saves tokens, where retries eat into the savings, and how to check for quality regressions.

[Theory paper (PDF)](docs/paper/carpool-theory.pdf) · [Two-page technical note (PDF)](docs/reference/carpool-theory.pdf) · [Read the Markdown](docs/reference/PAPER.md)

## agent compatibility

[Claude Code](docs/guides/connections.md#claude-code-quick-start) has a plugin and live status line. [Codex CLI](docs/guides/connections.md#codex) can use MCP tools and a [terminal summary](docs/guides/session-measurement.md#codex-cli-terminal-summary).

<details>
<summary>see all plugins and connections</summary>

- **Coding agents** (savings measured on Claude Code, plus one earlier Codex study). [Claude Code plugin](docs/guides/connections.md#claude-code-plugin) · [Claude Code MCP](docs/guides/connections.md#claude-code-mcp) · [Codex](docs/guides/connections.md#codex) · [Cursor](docs/guides/connections.md#cursor) · [Gemini CLI](docs/guides/connections.md#gemini-cli) · [OpenCode](docs/guides/connections.md#opencode) · [Windsurf, Cline, and Claude Desktop](docs/guides/connections.md#other-mcp-clients) · [Other chats and agents](docs/guides/connections.md#other-chats-and-agents)
- **Apps and gateways.** [Python](docs/guides/get-started.md#use-it-from-python) · [OpenAI-compatible proxy](docs/guides/SERVE.md) · [Anthropic Messages proxy](docs/guides/SERVE.md#cache-repeated-anthropic-system-prompts) · [LiteLLM SDK and proxy](docs/guides/GATEWAY.md)
- **Model backends.** [Signed-in Claude Code, Codex, and Gemini CLIs](docs/guides/connections.md#signed-in-clis) · [Anthropic API](docs/guides/connections.md#anthropic-api) · [Anthropic Batches](docs/guides/connections.md#anthropic-batches) · [OpenAI-compatible API](docs/guides/connections.md#openai-compatible-api) · [Gemini API](docs/guides/connections.md#gemini-api) · [Ollama](docs/guides/connections.md#ollama) · [Custom commands](docs/guides/connections.md#custom-commands)
- **Logs and extensions.** [OTLP, Langfuse, Helicone, and LangSmith imports](docs/guides/connections.md#import-usage-logs) · [Replay plugins](docs/guides/REPLAY.md#levers-are-plugins) · [LLMLingua](docs/guides/connections.md#llmlingua)
- **Session reports.** [Terminal and status line](docs/guides/session-measurement.md#show-carpool-in-your-terminal) · [Plugin and MCP clients](docs/guides/session-measurement.md#claude-code-plugin-and-mcp-clients) · [Codex App Server](docs/guides/session-measurement.md#codex-app-server-clients) · [VS Code status bar](docs/guides/session-measurement.md#vs-code-status-bar)

</details>

## docs

[All guides and repo map](docs/README.md) · [Benchmark suite and datasets](docs/reference/BENCHMARKS.md) · [Changelog](CHANGELOG.md)

## contributing

Tried Carpool? [Open an issue](https://github.com/nmayp/carpool/issues/new/choose) with your client, the task, and which checks passed.

[Contributing guide](CONTRIBUTING.md) · [MIT license](LICENSE)
