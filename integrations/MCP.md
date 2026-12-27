# junyir as an MCP server

One server works in every MCP client. It uses only the standard library and talks over stdio.

```bash
pip install "junyir-agents @ git+https://github.com/nmayp/junyir.git"
```

| tool | what it does | model calls |
|---|---|---|
| `junyir_prompt` | turns N independent questions into one grouped prompt with stable IDs, using compact evidence where one source clearly wins | 0 (your agent answers the prompt in a single pass) |
| `junyir_verify` | checks the grouped reply and lists which tasks to redo individually, and why | 0 |
| `junyir_run` | full pipeline through `JUNYIR_BACKEND` (`claude-code`, `codex`, `openai:<model>`, `gemini:<model>`, `ollama:<model>`) | 1 + retries |
| `junyir_lookup` | exact get/count over `.jsonl` / `.json` / `.csv`, with a contract check (unique keys, required fields) | 0 |
| `junyir_savings` | what a Claude Code conversation saved against one fresh conversation per task, as a 90% range in API dollars and plan usage, from its log; no arguments: the last `junyir code` run, `log`: one transcript, `folder`: its newest conversation. With the Claude Code plugin installed, it adds the plugin hook's counts for that conversation. Returns token-derived numbers and notes, no text from the log ([what was tested](../results/savings/README.md)) | 0 |

## Claude Code

```bash
claude mcp add junyir -- junyir-mcp
```

## Cursor / Windsurf / Cline / Claude Desktop

Add to the client's MCP config (`~/.cursor/mcp.json`, `claude_desktop_config.json`, …):

```json
{
  "mcpServers": {
    "junyir": { "command": "junyir-mcp" }
  }
}
```

## Codex CLI

`~/.codex/config.toml`:

```toml
[mcp_servers.junyir]
command = "junyir-mcp"
```

## Gemini CLI

`~/.gemini/settings.json`:

```json
{ "mcpServers": { "junyir": { "command": "junyir-mcp" } } }
```

To let `junyir_run` call a model itself, add an env entry, e.g. `"env": {"JUNYIR_BACKEND": "ollama:qwen3"}`.
Without one, use `junyir_prompt`, answer the prompt, then `junyir_verify`. That needs no keys, because the agent you're already talking to answers the prompt.

Tested live with Claude Code: `junyir_lookup` answered a status lookup and a count from a CSV without reading the file into context. The other client configs follow each client's documented MCP format but have not been run here.

## Show a session comparison

To expose `junyir_session_status`, set `JUNYIR_SESSION_REPORT_DIR` in the
local server's environment to an absolute directory containing finished
`baseline.json` and `candidate.json` reports. Restart the client after editing its configuration.
The tool takes no arguments and returns a compact token and quality summary from the two
configured reports. See the [measurement guide](../docs/guides/session-measurement.md).

For JSON-based MCP configuration, add this entry inside the `junyir` server object:

```json
"env": { "JUNYIR_SESSION_REPORT_DIR": "/absolute/path/to/reports" }
```

For Codex TOML configuration:

```toml
[mcp_servers.junyir.env]
JUNYIR_SESSION_REPORT_DIR = "/absolute/path/to/reports"
```
