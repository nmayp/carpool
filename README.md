<div align="center">

# carpool

**trying to make LLM calls cheaper while preserving quality (especially in Claude Code) :)**

[![PyPI version](https://img.shields.io/pypi/v/carpool-agents?label=PyPI&labelColor=202020&color=1840FF)](https://pypi.org/project/carpool-agents/)
[![CI](https://github.com/nmayp/carpool/actions/workflows/ci.yml/badge.svg)](https://github.com/nmayp/carpool/actions/workflows/ci.yml)
[![MIT license](https://img.shields.io/badge/license-MIT-1840FF?labelColor=202020)](LICENSE)

**[start here](#start-here)** · [Claude Code results](#results) · [theory](#the-theory-behind-carpool) · [connections](#agent-compatibility) · [docs](docs/README.md)

</div>

Carpool gives coding agents (especially Claude Code) tools to group independent requests, run exact lookups locally, and check answers. See your token use in the status line where supported, then compare the same task with and without Carpool. [See what we measured](#results)

## start here

With [uv](https://docs.astral.sh/uv/) installed on macOS or Linux, install the CLI and enable Carpool.

```bash
uv tool install git+https://github.com/nmayp/carpool.git
carpool setup --agent claude --status-line
```

Start a new Claude Code session to see your recorded tokens. Try an exact lookup or give the agent several independent questions and ask it to group and verify them. For several related coding tasks, the skill has Claude send them to one low-effort helper in turn instead of one helper each; with the plugin, `/carpool:helper` asks for it directly. You don't add a flag per call or per session.

[Try a tool](docs/guides/connections.md#try-an-mcp-tool) · [Install the plugin](docs/guides/connections.md#claude-code-plugin) · [Windows and custom status lines](docs/guides/connections.md#claude-code-quick-start) · [Compare a task and share the result](docs/guides/session-measurement.md#share-a-comparison)

## results

### public benchmark checks

We ran real Claude Code sessions (`claude -p`, Claude Code 2.1.341, Claude Opus 5.5) on 12 public [SWE-bench Verified](https://huggingface.co/datasets/princeton-nlp/SWE-bench_Verified) issues, with and without the Carpool plugin. The issues were the six SymPy 1.5 and six Django 3.0 issues rated "<15 min fix" with the lowest IDs. Each session got the six issues of one project and the same prompt, and each arm had 8 sessions.

| | Without the plugin | With the plugin |
| --- | ---: | ---: |
| Issues resolved | 40/48 | 40/48 |
| Cost per resolved issue, at list price | $0.0527 | $0.0525 |
| Helpers launched | 0 | 0 |

The plugin did not change the cost or the result. Cost was 0.3% lower with it, and the bootstrap's 10th–90th percentile range runs from 13.9% higher to 13.6% lower. Both arms resolved the same issues. No session in either arm launched a helper: Claude Code fixed all six issues in its main conversation, so the plugin had nothing to replace. In a pilot, adding "You may use subagents if that helps" to the prompt did not change that. So the savings below apply only when coding tasks would otherwise go to one helper each. On these public issues, Claude Code did not do that by itself. Grading used venvs, not the official Docker harness. In those venvs, the official fixes resolve all 12 issues and an empty change resolves none. [Results](bench/optimizer_lab/results/public-plugin-test.json) · [Plan and gate](bench/optimizer_lab/PLAN-public-plugin-test.md)

We then asked for the helpers directly, on the same 12 issues with 8 sessions per arm. Without the plugin, the prompt asked for one subagent per issue. With the plugin, the same prompt went to `/carpool:helper`, which sends the issues one at a time to one low-effort helper.

| | One subagent per issue | `/carpool:helper` |
| --- | ---: | ---: |
| Issues resolved | 40/48 | 40/48 |
| Cost per resolved issue, at list price | $0.1692 | $0.1312 |
| Helpers launched per session | 6 | 1 |

Cost per resolved issue was **22.5% lower** with `/carpool:helper` (10th–90th percentile: 19.7% to 25.0%), with the same issues resolved. That misses the 25% gate we set before the run. Uncached + output tokens fell 36.6%. The helpers cost 53.4% less, but the main conversation cost 22.8% more, because it makes a round trip for every issue. [Results](bench/optimizer_lab/results/public-helper-schedule.json) · [Research diary](bench/optimizer_lab/DIARY.md)

### live Claude Code subagent tests

These are paired research runs on a Claude Code subscription. **Estimated cost** prices every token, including cache reads. **Uncached + output** counts new input, cache writes, and output tokens. Both columns are per accepted task.

| What changed | Estimated cost | Uncached + output | Accepted | Evidence |
| --- | ---: | ---: | --- | --- |
| Implementation · six tasks per low-effort helper vs one per default-effort helper | **35.7% lower** | 60.4% fewer | 24/24 each | [Shared-helper runs](bench/optimizer_lab/results/seq-sessions-implement.json) |
| Implementation · six tasks per default-effort helper vs one per default-effort helper | 23.5% lower | 40.6% fewer | 24/24 each | [Batching alone](bench/optimizer_lab/results/seq-sessions-implement.json) |
| Implementation · low vs default effort with six tasks per helper in both arms | 15.9% lower | 33.3% fewer | 24/24 each | [Effort within a batch](bench/optimizer_lab/results/seq-sessions-implement.json) |
| Large bug fixes · low vs default effort with one task per helper | 17.9% lower | 35.8% fewer | 24/24 each | [One-task bug fixes](bench/optimizer_lab/results/one-task-sessions.json) |
| Implementation · low vs default effort with one task per helper | 1.4% lower | 13.1% fewer | 24/24 each | [One-task implementation](bench/optimizer_lab/results/one-task-implement.json) |

We tested six authored tasks per family, with four repetitions per task and zero observed paired regressions in these comparisons. The shared-helper runs used warm launches. The one-task baselines came from earlier runs on the same fixtures, and the cold primers were reported separately. The **35.7%** estimate has a **31.2%** one-sided 90% lower bound. These figures count the helpers' tokens only, not the session that sent them their tasks. The public check above counts every call.

The figures use Claude Opus 5.5's list prices relative to new input: 1.25× for cache writes, 0.05× for cache reads, and 5× for output ([pricing](https://platform.claude.com/docs/en/about-claude/pricing)). At the 0.1× read price most other models have, the shared-helper saving would be 28.6% (lower bound 23.7%) and low effort alone would raise the one-task implementation cost by 5.6%. The one-task estimates price combined new input and writes at the write rate because the saved reports combine those counts. Every live run used Claude Code 2.1.340 with Claude Opus 5.5, as recorded in the saved session logs. [Scorecard for every live test](bench/optimizer_lab/results/claude-code-scorecard.json) · [Price-weighted calculations](bench/optimizer_lab/results/price-weighted.json) · [Research diary](bench/optimizer_lab/DIARY.md)

The shared-helper schedule was first tested in the research harness. The skill and `/carpool:helper` describe the same schedule. On public issues, with every call counted, `/carpool:helper` cost 22.5% less than one subagent per issue (above). Without a request for subagents, no session launched any, so the schedule never came into play. [Research protocol](bench/optimizer_lab/PROTOCOL.md)

<details>
<summary>earlier live pilots and repeat controls</summary>

| Test | Result | Evidence |
| --- | --- | --- |
| First one-helper-per-task pilot | Paused after 6 of 48 planned runs. Starting a helper could write about 65,000 tokens of fixed context. | [Initial pilot](bench/optimizer_lab/DIARY.md#2026-12-09-1240-utc--result-partial--pause--live-effort-pilot-after-6-of-48-runs-each-subagents-fixed-context-write-is-about-65000-tokens-and-claude-barely-thinks-on-these-tasks-paused-to-re-plan-with-nmayp) |
| Six large fixes in one helper · early low-effort pilot | 6/6 in both arms. Including setup, 29.5% fewer uncached + output tokens and 18.8% lower estimated cost. One session per arm. | [Sequential pilot](bench/optimizer_lab/results/live-effort-seq.json) |
| Low effort vs default and a default repeat | 6/6 in each arm for both families. With comparable warm setup, uncached + output fell 16.8% on large fixes and 32.0% on implementation, but estimated cost fell only 1.6% on large fixes and 21.3% on implementation. Default repeats differed by 0.8% and 1.8%. | [Large fixes](bench/optimizer_lab/results/live-effort-confirm-bugfix_large.json) · [Implementation](bench/optimizer_lab/results/live-effort-confirm-implement.json) · [Warm-cache adjustment](bench/optimizer_lab/DIARY.md) |
| Reuse an identical launch across helpers | All three warmed launches recorded zero writes. Low used 24.2% fewer uncached + output tokens and cost an estimated 7.3% less, and a default repeat used 26.0% more tokens than the first default. The pilot missed the noise gate. | [Launch control](bench/optimizer_lab/results/setup-live.json) |
| Six large fixes per warm helper | The first attempt hit the usage limit. The rerun covered the first task in eight sessions and part of the second. The planned six-task comparison is incomplete. | [Stopped batching trial](bench/optimizer_lab/DIARY.md#2026-12-09-1920-utc--stopped--seq-sessions-bugfix_large3-the-rerun-was-stopped-by-nmayp-after-task-1-all-8-sessions-and-part-of-task-2-nmayp-asked-for-no-more-subagent-runs) |

With one session per arm, these pilots have no confidence bound. Their estimated cost adds the setup write at 1.25× and leaves out setup cache reads, which were not saved. [Per-pilot scorecard](bench/optimizer_lab/results/claude-code-scorecard.json)

</details>

<details>
<summary>installed plugin checks and lean Claude Code baselines</summary>

These earlier runs did not record the Claude Code version or model. Their write-up names Claude Sonnet 5.5 as the default model at the time. [Setup and limits](docs/RESULTS.md)

- **Ticket triage and counting:** both arms got all 20 tickets and the counts right. The warm runs gave no measurable cost improvement when Claude Code already handled the work in one pass. [Plugin trial](results/e2e-tickets-claude-code.json)
- **Fan-out and hook controls:** all large-module runs found 10/10 bugs. Controls without a hook fanned out in 6 of 8 runs. Runs with any hook, including a no-op, fanned out in 1 of 14. The small sample and no-op result leave the cause open. [Fan-out trial](docs/RESULTS.md#8-does-the-fan-out-hook-change-what-an-agent-does) · [No-op control](results/e2e-noophook-large-claude-code.json)
- **Lean one-call-per-item baseline:** the first grouped runs cost about 83% less per accepted answer on 24 short ops tasks and 78% less on 48 SQuAD questions. Strict checks passed 24/24 in both ops arms and went from 42/48 to 46/48 on SQuAD, with zero paired regressions. These are explicit per-item fan-out workloads with tools disabled in the baseline. [Ops runs](results/ops24-claude-lean.json) · [SQuAD runs](results/squad48-holdout-claude-lean.json) · [Comparison method](docs/RESULTS.md#11-against-a-fair-baseline-one-lean-call-per-task)
- **Already-cached Claude Code reviews:** both reviews passed their answer checks. Carpool preserved all eight cache-marked requests, which recorded 51,569 cache-read input tokens. [Cache checks](results/dev-workflows/existing-cache.json)

</details>

<details>
<summary>offline experiments, public trace estimates, and SDK runs</summary>

The optimizer lab also includes local-model checks, simulations, public trace replays, and incomplete trials. The trace and local-model values estimate or test mechanisms under their own conditions. [Lab results and fixture checks](bench/optimizer_lab/RESULTS.md) · [Full experiment diary](bench/optimizer_lab/DIARY.md) · [Saved trial data](bench/optimizer_lab/results/) · [Automated tests](tests/)

The separate Anthropic SDK benchmark used list-price cost per completed task.

| Workload | Result | Evidence |
| --- | --- | --- |
| Developer tasks with a cold cache · Sonnet 5.5 | 36.1% lower cost per completed task, 32/32 completed in both runs | [Saved comparison](results/dev-workflows/sonnet-conversation-cache.json) |
| Developer tasks with a cold cache · Haiku 5.5 | 23.3% lower cost per completed task, 31/32 completed in both runs | [Saved comparison](results/dev-workflows/haiku-conversation-cache.json) |
| SDK clients that already cache | 220 requests passed through with zero rewrites | [Saved cache checks](results/dev-workflows/existing-cache.json) |

[SDK benchmark methods](docs/guides/DEV-TRAFFIC.md) · [Earlier benchmarks](docs/RESULTS.md) · [Full results index](results/README.md)

</details>

### watch the demo

This terminal replay shows one Click repair from the Anthropic SDK benchmark.

<div align="center">
  <a href="docs/assets/carpool-click-repair.mp4"><img src="docs/assets/carpool-click-repair.gif" alt="Saved Click parser repair with Claude Sonnet 5.5. The direct run used 36,366 input tokens across five model calls. The Carpool run used 18,397 across three calls. Both passed the same behavioral checks." width="820"></a>
  <br><sub><a href="docs/assets/carpool-click-repair.mp4">play the video (MP4)</a> · <a href="examples/click-repair/README.md">recorded Click repair</a> · <a href="examples/token-demo.md">offline walkthrough</a></sub>
</div>

### try it

Run the mock benchmark offline.

```bash
pip install carpool-agents
carpool bench
```

## what it does

The Claude Code skill and MCP tools help you send less repeated work to the model. The same building blocks can also run through Python or the proxy. [Agent tools](docs/guides/connections.md#coding-agents) · [Python](docs/guides/EXTRACT.md) · [Proxy](docs/guides/SERVE.md)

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

## the theory behind carpool

Why grouping saves tokens, where retries eat into the savings, and how to check for quality regressions.

<a href="docs/paper/carpool-theory.pdf"><img src="docs/paper/carpool-theory-cover.png" alt="Theory paper first page, credited to nmayp and sam claude, with the two cover images" width="370"></a>

[Read the theory paper (PDF)](docs/paper/carpool-theory.pdf) · [Read the Markdown](docs/reference/PAPER.md)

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
