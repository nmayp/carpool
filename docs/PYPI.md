# Junyir: make LLM calls cheaper while preserving quality

Junyir makes LLM calls cheaper while preserving quality. In Claude Code it makes every new chat start about 6,000 tokens smaller, and it
answers several small independent tasks in one request, checking each answer. Use it as a Claude Code plugin, from Codex, or as a Python
library. Its savings are measured for the Claude Code plugin; the other integrations are not measured.

In Claude Code:

```text
/plugin install junyir --marketplace nmayp/junyir
```

It saves most on a setup with many unused connectors: 46.9% lower cost in 310 paired chats, with no pass lost. A lean setup saves 1.4 to 4.4%.

## Measure a session

Inspect a previous session with `junyir savings --latest` or start one with `junyir code "explain how retries work"`.
Live tasks use your signed-in Claude Code CLI, can edit files, and consume quota.

```bash
pip install junyir-agents
junyir savings --demo
```

The demo reads a synthetic transcript offline. A report shows recorded usage and estimates the cost of
doing later tasks in fresh chats. If you already use one chat, you already get that reuse.
To compare startup trimming and shorter cache writes against your existing workflow,
install `junyir-agents[experiment]` and read the [local trial guide](https://github.com/nmayp/junyir/blob/main/docs/guides/session-measurement.md#local-experiment).

With no tasks, `junyir code` starts Claude Code directly and reports usage on exit. Only
`--keepalive` enables paid idle resends. Use `--raw-output` for literal test and search results.

Junyir also provides a Python library, task batching, checks and MCP tools.
[GitHub](https://github.com/nmayp/junyir) · [Evidence and limits](https://github.com/nmayp/junyir#results)
