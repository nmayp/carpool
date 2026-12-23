# Carpool: lower token usage in Claude Code

Carpool makes every new Claude Code chat start about 6,000 tokens smaller, and answers several small independent tasks in one request.
Use it as a Claude Code plugin, from Codex, or as a Python library.

In Claude Code:

```text
/plugin install carpool --marketplace nmayp/carpool
```

It saves most if you open many short chats: 10 to 20% lower cost in our tests, about 1% in a very long one.

## Measure a session

Inspect a previous session with `carpool savings --latest` or start one with `carpool code "explain how retries work"`.
Live tasks use your signed-in Claude Code CLI, can edit files, and consume quota.

```bash
pip install carpool-agents
carpool savings --demo
```

The demo reads a synthetic transcript offline. A report shows recorded usage and estimates the cost of
doing later tasks in fresh chats. If you already use one chat, you already get that reuse.
To compare startup trimming and shorter cache writes against your existing workflow,
install `carpool-agents[experiment]` and read the [local trial guide](https://github.com/nmayp/carpool/blob/main/docs/guides/session-measurement.md#local-experiment).

With no tasks, `carpool code` starts Claude Code directly and reports usage on exit. Only
`--keepalive` enables paid idle resends. Use `--raw-output` for literal test and search results.

Carpool also provides a Python library, task batching, checks and MCP tools.
[GitHub](https://github.com/nmayp/carpool) · [Evidence and limits](https://github.com/nmayp/carpool#results)
