# plugins and connections

[Measure token usage and quality](session-measurement.md) in a signed-in Codex CLI or Claude Code session.
View completed comparisons in the terminal, through MCP, or in the
[local VS Code extension](../../integrations/vscode/README.md).

## coding agents

### Claude Code quick start

With uv on macOS or Linux, install Carpool, enable it, then start a new Claude Code session.

```bash
uv tool install git+https://github.com/nmayp/carpool.git
carpool install            # add --trim for the shorter startup tool list
```

`carpool install` puts all of Carpool into plain `claude` sessions and their subagents. Restart Claude Code once
afterwards: the cache setting and the tool list are fixed when a session starts. It adds:

- the MCP tools, the skill and the live usage line;
- the tool-output and syntax hook;
- the grouping hints;
- an end-of-session hook. From each conversation's log, it decides whether the next sessions use the 5-minute
  prompt cache. Pauses of 5 to 60 minutes count against it.

Everything it adds is listed in `~/.carpool/claude-setup.json`, and `carpool uninstall` removes exactly that. A
cache variable you set yourself always wins. In a cloud session, use the setup script in the [README](claude-code-band.md#one-plan-from-your-own-history)
(it installs from this repository, as the PyPI package 0.3.0 has no `carpool install`), because the container's
settings do not last.

From a checkout, `python -m pip install .` is also supported. Use an environment you plan to keep so
Claude Code can find the installed commands after you restart it.

Setup installs the skill, registers the MCP tools, and enables the live usage line. It uses
`CLAUDE_CONFIG_DIR` when you work in a separate Claude Code profile.
The agent can use the skill and pick tools in a normal conversation. For example, it can count exact
matches with a lookup, or group independent questions and verify the answers. The plugin below can
also nudge the agent when a request looks suitable for grouping. Either way, the agent decides
whether to apply the workflow on a given turn.

The separate Python, proxy, and backend settings are for developers choosing how to run their own
pipeline. Within a grouped run, Carpool picks compact evidence when it is safe, checks the answers,
and retries failures. Start with one client setup unless you need those other integrations.

If you already have a custom status line, setup keeps it and installs the tools and skill. Add
Carpool to that display through the [status line guide](session-measurement.md#claude-code-status-line).
On Windows, run `carpool setup --agent claude` and configure the display manually.
To undo the setup above, run `carpool setup --agent claude --status-line --remove`.

[Try a tool](#try-an-mcp-tool) · [Compare a task and share your result](session-measurement.md#share-a-comparison)

### Claude Code plugin

Install the plugin from a terminal with Claude Code available.

```bash
claude plugin marketplace add nmayp/carpool
claude plugin install carpool@carpool
```

`carpool install` sets Carpool up for plain `claude` sessions, subagents included. It adds the MCP tools, the skill and the live token line. In Claude Code's own settings it adds:

- the hooks of `carpool code`: output grouping, the syntax check after edits, and the grouping hints;
- a hook at the end of each session that keeps the 5-minute prompt cache on for the next sessions only while recent pauses favour it.

`--trim` also applies the shorter startup tool list. Restart Claude Code afterwards. `carpool uninstall` removes exactly what was added, and `--minimal` installs only the MCP tools and skill. A cache setting of your own always wins. With the [plugin](#claude-code-plugin) enabled, its hooks and skill are not added twice; it brings slash commands including `/carpool:savings`. Without the plugin, the install adds `/carpool:status` on its own. In a cloud session, run the install from the environment's setup script, because the container's settings do not last.

The marketplace serves the default branch, `main`. Until `claude-code-setup` is merged into it, `main` has an older plugin without the levers measured in the [paired tests](../../README.md#claude-code-plugin-paired-tests); to try this branch's, start Claude Code with `--plugin-dir` set to a checkout of it.

In a cloud session (Claude Code on the web), plugins come from your claude.ai account: add the marketplace `nmayp/carpool` and the plugin at claude.ai/customize/plugins once, and new sessions start with it, with no setup script.

That is the whole setup for the plugin: on its first session it writes the plan itself, from your Claude Code history or, with none, the starting plan. Installed into a chat that is already running, it starts after `/reload-plugins` (no model tokens; the conversation is kept) and saves from that chat's next pause, so the cached chat is not paid for twice. From then on an update reaches every open chat on the machine by itself: when one chat loads a newer build, each other chat that runs the band reloads its plugins once, between turns, at no token cost. Over a remote connection (a cloud chat, Remote Control) Claude Code offers no `/reload-plugins`. There, new chats get the plugin from the environment's setup script (below), and a chat already open takes the band as a mod: ask it to load the plugin-authoring skill and run the three lines at the top of [scripts/session-band.sh](../../scripts/session-band.sh) (they clone this branch to `/opt/carpool` if it is not there, then run the script), and the band loads when that turn ends. Auto mode may ask you to allow that command, as the chat is loading code into itself: allow it yourself; a request from another chat is refused. Carpool's own copy in `/opt/carpool` follows its branch (`scripts/follow.sh`, at each chat's start and at most every 30 minutes), so new chats, saved containers and open chats all run the newest build. A checkout you work in is never fetched or moved. A chat with two copies of the band loaded shows only the newest, and a chat on a claude.ai plan keeps showing its plan's limits, never dollars, while the limits reload.

On the 5-minute cache, the plugin's keep-warm lever refreshes the cache just before it expires while the main thread waits on a long tool call, such as a test run or a helper agent. It makes at most 12 refreshes a call. Refreshing an idle chat was tested with a 30-minute pause and cost 17.5% more, so Carpool never does it: through a pause, the 1-hour cache is the cheaper one. [Test](../../results/keep-warm/README.md)

If you also install the CLI, run `carpool setup --agent claude --no-skill --status-line`: the plugin already
loads the carpool skill, and a second copy from setup would be listed in every chat (about 150 tokens). Setup with
`--no-skill` registers the MCP tools and the status line, and removes a skill file it installed earlier.

In Claude Code, run `/carpool:carpool` with a task that has several independent items. For example,
`/carpool:carpool find which heading mentions the deadline in each of these three docs`. The plugin
also loads the carpool skill and suggests it when a request looks like a fit for grouping.

The plugin also runs the hook `carpool code` uses after Bash, Grep, Edit and Write calls, in the main conversation
and in its subagents. It groups repetitive passing-test and numbered search lines, leaves every other output as it
was, and warns when an edited Python or JSON file no longer parses. It understands a leading `cd DIR &&` and a
trailing `2>&1` or `| tail -N` / `| head -N`. It leaves every other compound command alone. It keeps counts only, no text, in
`~/.carpool/plugin/`. `/carpool:savings` and the MCP `carpool_savings` tool show them beside the conversation's
report. In a session started by `carpool code`, the plugin's copy stays out, because that session already has the hook.

Two `carpool code` settings take effect only when Claude Code starts, so the plugin cannot apply them: the
5-minute prompt cache and the shorter startup tool list. Claude Code 2.1.352 ignores the `env` and `permissions`
in a plugin's settings. `carpool install` adds both to Claude Code's own settings. The plugin's hooks are not
added a second time.

For several related coding tasks, run `/carpool:helper` with the tasks, for example `/carpool:helper make
the failing tests pass in parser.py, lexer.py and cli.py`. Claude gives them all to one low-effort helper at
launch instead of starting a helper for each one, then runs every task's tests once the helper replies.

### MCP setup

For the latest setup commands, install from this checkout with `python -m pip install -e .`. Run the
command for your client, restart the client, then [try a lookup](#try-an-mcp-tool). The setup command
registers the MCP server and installs the carpool skill. To remove both, rerun it with `--remove`.

### Claude Code MCP

Run `carpool setup --agent claude`, then [try a lookup](#try-an-mcp-tool) inside Claude Code. The MCP
tools can be used alongside the plugin.

### Codex

Run `carpool setup --agent codex` for Codex CLI. Start a new session and [try the MCP tools](#try-an-mcp-tool).

### Cursor

Run `carpool setup --agent cursor`. Restart Cursor and [try a lookup](#try-an-mcp-tool) on a workspace file.

### Gemini CLI

Run `carpool setup --agent gemini`. Open a new Gemini CLI session and [try the MCP tools](#try-an-mcp-tool).

### OpenCode

Run `carpool setup --agent opencode`. If your OpenCode config uses JSONC, add this entry under its `mcp`
key in the existing file.

```json
{
  "carpool": { "type": "local", "command": ["carpool-mcp"], "enabled": true }
}
```

Use the full path to `carpool-mcp` if your client cannot find the command. Restart OpenCode and
[try the MCP tools](#try-an-mcp-tool).

### Other MCP clients

For Windsurf, Cline, or Claude Desktop, add the `carpool-mcp` command to the client's MCP configuration
using the [manual setup example](../../integrations/MCP.md#cursor--windsurf--cline--claude-desktop).
Restart the client and try the same tools below.

### Try an MCP tool

In a workspace your agent can read, make a small file to try an exact count.

```bash
printf 'id,status\nT1,open\nT2,closed\nT3,open\n' > tickets.csv
```

Ask your agent, “Use `carpool_lookup` on `tickets.csv` to count the open tickets with `id` as the key.”
The tool returns a count of **2** with zero model calls of its own.

For questions that need judgment, ask the agent to group several independent questions using
`carpool_prompt`, then run `carpool_verify` on its reply. To have carpool call a model itself, set
`CARPOOL_BACKEND` in the server configuration and use `carpool_run`. See the
[tool reference](../../integrations/MCP.md) for what each tool takes.

### Other chats and agents

Add the [carpool instructions](../../integrations/AGENTS.md) to your project's agent rules if you want
your agent to use that workflow. You can also [generate a grouped prompt and paste it into a chat](get-started.md#use-it-from-the-command-line).

## model backends

Use these commands from a checkout with carpool installed. They use the bundled
[example tasks](../../carpool/data/ops24.jsonl). To try your own inputs, use the
[tasks file format](get-started.md#use-it-from-the-command-line). Signed-in CLIs use the account logged
into that CLI. API backends use your provider credentials and normal billing.

### Signed-in CLIs

Install and sign in to the CLI you want to use, then run its matching command.

```bash
carpool run carpool/data/ops24.jsonl --backend claude-code
carpool run carpool/data/ops24.jsonl --backend codex
carpool run carpool/data/ops24.jsonl --backend gemini-cli
```

`claude-lean` also uses Claude Code, with a shorter system prompt and tools disabled. Use it for tasks
whose sources are already in the input.

### Anthropic API

Install `carpool-agents[anthropic]` and set `ANTHROPIC_API_KEY` in your environment.

```bash
carpool run carpool/data/ops24.jsonl --backend anthropic:claude-sonnet-5-5
```

### Anthropic Batches

Use the same Anthropic setup with `anthropic-batch` for work that can wait for an asynchronous result.

```bash
carpool run carpool/data/ops24.jsonl --backend anthropic-batch:claude-sonnet-5-5
```

### OpenAI-compatible API

Set `OPENAI_API_KEY` if your endpoint requires it. For another compatible endpoint, such as a hosted
gateway or a local vLLM server, set `OPENAI_BASE_URL` to its API base. Set `MODEL` to the model ID your
endpoint serves.

```bash
carpool run carpool/data/ops24.jsonl --backend "openai:$MODEL"
```

### Gemini API

Set `GEMINI_API_KEY` and set `MODEL` to your Gemini model ID.

```bash
carpool run carpool/data/ops24.jsonl --backend "gemini:$MODEL"
```

### Ollama

Start Ollama locally and pull the model you want to run.

```bash
ollama pull qwen3
carpool run carpool/data/ops24.jsonl --backend ollama:qwen3
```

Set `OLLAMA_HOST` if Ollama is running at a different address.

### Custom commands

Pass your own command as `--backend 'cmd:your-command'`. It receives a plain-text prompt on standard
input and writes its answer to standard output. Use `carpool run carpool/data/ops24.jsonl` with that
backend to test your wrapper. Token counts are estimated for this connection.

## import usage logs

Export your logs from Langfuse, Helicone, LangSmith, or an OpenTelemetry collector using the
[supported formats](AUDIT.md#input-formats). Convert them to carpool usage records, then audit them.

```bash
carpool import export.json --out usage.jsonl
carpool audit usage.jsonl
```

## LLMLingua

Install `llmlingua` to try its local compressor in a replay. Run this from a checkout with carpool
installed. The compressor downloads its model on first use.

```bash
python -m pip install llmlingua
carpool replay bench/suite/data/invoices/workload.json --backend mock \
  --plans direct,grouped+compress --compressor llmlingua
```

`mock` lets you try the workflow without sending a request to a hosted model. Use
[replay](REPLAY.md#what-makes-the-comparison-controlled) to compare quality and cost on your own workload.
