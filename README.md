# carpool

**trying to make LLM calls cheaper while preserving quality :)**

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
