# carpool as an MCP server

One server works in every MCP client. It uses only the standard library and talks over stdio.

```bash
pip install carpool-agents
```

| tool | what it does | model calls |
|---|---|---|
| `carpool_prompt` | turns N independent questions into one grouped prompt with stable IDs, using compact evidence where one source clearly wins | 0 (your agent answers the prompt in a single pass) |
| `carpool_verify` | checks the grouped reply and lists which tasks to redo individually, and why | 0 |
| `carpool_run` | full pipeline through `CARPOOL_BACKEND` (`claude-code`, `codex`, `openai:<model>`, `gemini:<model>`, `ollama:<model>`) | 1 + retries |
| `carpool_lookup` | exact get/count over `.jsonl` / `.json` / `.csv`, with a contract check (unique keys, required fields) | 0 |
| `carpool_savings` | what a Claude Code conversation saved against one fresh conversation per task, as a 90% range in API dollars and plan usage, from its log; no arguments: the last `carpool code` run, `log`: one transcript, `folder`: its newest conversation. With the Claude Code plugin installed, it adds the plugin hook's counts for that conversation. Returns token-derived numbers and notes, no text from the log ([what was tested](../results/savings/README.md)) | 0 |

## Claude Code

```bash
claude mcp add carpool -- carpool-mcp
```

## Cursor / Windsurf / Cline / Claude Desktop

Add to the client's MCP config (`~/.cursor/mcp.json`, `claude_desktop_config.json`, …):

```json
{
  "mcpServers": {
    "carpool": { "command": "carpool-mcp" }
  }
}
```

## Codex CLI

`~/.codex/config.toml`:

```toml
[mcp_servers.carpool]
command = "carpool-mcp"
```

## Gemini CLI

`~/.gemini/settings.json`:

```json
{ "mcpServers": { "carpool": { "command": "carpool-mcp" } } }
```

To let `carpool_run` call a model itself, add an env entry, e.g. `"env": {"CARPOOL_BACKEND": "ollama:qwen3"}`.
Without one, use `carpool_prompt`, answer the prompt, then `carpool_verify`. That needs no keys, because the agent you're already talking to answers the prompt.

Tested live with Claude Code: `carpool_lookup` answered a status lookup and a count from a CSV without reading the file into context. The other client configs follow each client's documented MCP format but have not been run here.

## Show a session comparison

To expose `carpool_session_status`, set `CARPOOL_SESSION_REPORT_DIR` in the
local server's environment to an absolute directory containing finished
`baseline.json` and `candidate.json` reports. Restart the client after editing its configuration.
The tool takes no arguments and returns a compact token and quality summary from the two
configured reports. See the [measurement guide](../docs/guides/session-measurement.md).

For JSON-based MCP configuration, add this entry inside the `carpool` server object:

```json
"env": { "CARPOOL_SESSION_REPORT_DIR": "/absolute/path/to/reports" }
```

For Codex TOML configuration:

```toml
[mcp_servers.carpool.env]
CARPOOL_SESSION_REPORT_DIR = "/absolute/path/to/reports"
```
