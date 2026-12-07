# carpool

**trying to make LLM calls cheaper while preserving quality :)**

### start here

enable carpool once, keep working in your usual coding session, and check how the run went.
[start with the live status line](docs/guides/connections.md#claude-code-quick-start)
or [try the offline demo](#try-it).

<details>
<summary>tools at a glance</summary>

- **Make fewer calls.** Group tasks, deduplicate identical inputs, run exact lookups, and try compiled functions.
- **Spend less on context.** Use prompt caching and compression, trim system prompts and history, or send focused file excerpts.
- **Try cheaper settings.** Use provider batches, compare models and reasoning effort, or add examples to a cheaper plan.
- **Check what holds up.** Audit spend, replay with the same checks, verify answers, retry or fall back, and watch for drift during rollout.

</details>

<details>
<summary>plugins and connections</summary>

- **Coding agents.** [Claude Code plugin](docs/guides/connections.md#claude-code-plugin) · [Claude Code MCP](docs/guides/connections.md#claude-code-mcp) · [Codex](docs/guides/connections.md#codex) · [Cursor](docs/guides/connections.md#cursor) · [Gemini CLI](docs/guides/connections.md#gemini-cli) · [OpenCode](docs/guides/connections.md#opencode) · [Windsurf, Cline, and Claude Desktop](docs/guides/connections.md#other-mcp-clients) · [Other chats and agents](docs/guides/connections.md#other-chats-and-agents)
- **Apps and gateways.** [Python](docs/guides/get-started.md#use-it-from-python) · [OpenAI-compatible proxy](docs/guides/SERVE.md) · [Anthropic Messages proxy](docs/guides/SERVE.md#cache-repeated-anthropic-system-prompts) · [LiteLLM SDK and proxy](docs/guides/GATEWAY.md)
- **Model backends.** [Signed-in Claude Code, Codex, and Gemini CLIs](docs/guides/connections.md#signed-in-clis) · [Anthropic API](docs/guides/connections.md#anthropic-api) · [Anthropic Batches](docs/guides/connections.md#anthropic-batches) · [OpenAI-compatible API](docs/guides/connections.md#openai-compatible-api) · [Gemini API](docs/guides/connections.md#gemini-api) · [Ollama](docs/guides/connections.md#ollama) · [Custom commands](docs/guides/connections.md#custom-commands)
- **Logs and extensions.** [OTLP, Langfuse, Helicone, and LangSmith imports](docs/guides/connections.md#import-usage-logs) · [Replay plugins](docs/guides/REPLAY.md#levers-are-plugins) · [LLMLingua](docs/guides/connections.md#llmlingua)
- **Subscription sessions.** [Measure tokens and compare quality in Codex CLI or Claude Code](docs/guides/session-measurement.md).

</details>

<details>
<summary>use carpool and check your savings</summary>

<details>
<summary>work like you normally do</summary>

- turn on the [skill, plugin, or mcp tools](docs/guides/connections.md#coding-agents) once and keep using your usual chat. carpool is useful when there are independent items to batch.
- to see if it kicked in, look for a grouped prompt and a verification call. if the agent only follows the skill, you might see it group the work without a named tool call.

</details>

<details>
<summary>check usage during a session</summary>

- **terminal client** — use `/statusline` to show the built-in counters. carpool can read the local log afterward.
- **transcript-based client** — carpool can read the local transcript. the opt-in live status line shows usage while you work.

</details>

<details>
<summary>check whether you saved</summary>

1. pick one task to benchmark. do it once with your usual setup and once with carpool, starting at the same commit with the same model, effort, and similar cache conditions.
2. run the same checks on both results. use `carpool session check` for tests or record a manual check.
3. use `carpool session measure` on each log, then `carpool session compare` on the two reports. look at the change in usage and any checks that regressed.

you only need to repeat the tasks you want to benchmark. the [quick walkthrough](docs/guides/session-measurement.md#measure-usage-and-quality) has the commands.

![mock carpool terminal output showing 18% less usage, all 6 checks passed, and zero regressions](docs/images/session-savings-example.png)

*illustration with mock data. [rerun the paired example on a signed-in client](examples/session-comparison/README.md).*

</details>

<details>
<summary>see the results where you work</summary>

- **terminal** — use the comparison for supported local logs.
- **in your client** — use the compact summary, live status line and plugin command, session-end hook, local mcp tool, or editor status bar. custom app server clients can hand carpool their usage stream.
- **in hosted chats** — you can use the carpool workflow and see it group work. measuring that thread still needs a supported usage export. mcp can show reports from runs you already measured.

</details>

</details>

## try it

```bash
pip install carpool-agents
carpool bench
```

The demo runs offline with a mock model. It needs no API key.

## pick a path

- [Batch similar calls](docs/guides/EXTRACT.md)
- [Try the proxy on an existing app](docs/guides/SERVE.md)
- [See what saved money in real tests](docs/README.md#results-and-limits)

[All guides and repo map](docs/README.md) · [Contribute](CONTRIBUTING.md) · [MIT license](LICENSE)
