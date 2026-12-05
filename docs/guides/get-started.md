# get started

## try it offline

```bash
pip install carpool-agents
carpool bench
```

The demo uses a mock model. In the bundled run, one call per task makes 24 calls and accepts 24 answers.
Carpool accepts the same 24 answers in one grouped call, with zero paired regressions. Use the
[live reports](../README.md#results-and-limits) to see how those tradeoffs look on real models.

## use it with a coding agent

For the proxy and the latest agent setup, install from a checkout with `pip install -e .`.
Run `carpool setup` and restart the agent so it loads the new tools. Use `--agent` to select a client or
`--remove` to undo the setup. The first run backs up existing config files unless you pass `--no-backup`.

Install the plugin from Claude Code.

```bash
claude plugin marketplace add nmayp/carpool
claude plugin install carpool@carpool
```

For manual config, see the [MCP guide](../../integrations/MCP.md). `carpool_prompt` and `carpool_verify`
reuse the assistant you're already talking to. `carpool_lookup` handles exact lookups without a model call.
`carpool_run` uses the backend configured for the server.

## use it from the command line

Write one task per line. `answers` is optional and is used to score a benchmark.

```json
{"id":"T01","question":"Who maintains the pump?","sources":[{"id":"T01-a","text":"The pump is maintained by facilities."}],"answers":["facilities"]}
```

To use your own chat session, run `carpool prompt tasks.jsonl`, paste the prompt into chat, and save the
reply. Run `carpool parse tasks.jsonl reply.txt` to check the answers and see which ones need another try.

To run through a signed-in CLI, use `carpool run tasks.jsonl --backend claude-code` or `--backend codex`.
Calls use the CLI's credentials and quota. For those same tasks as a real benchmark, use
`carpool bench tasks.jsonl --backend claude-lean`. For a raw API or local model, see the
[backends and replay plans](REPLAY.md).

## use it from Python

Give each task and source a stable ID. `run_carpool` groups independent tasks, verifies each answer against
its source, and sends failed checks back individually with full evidence.

```python
from carpool import AnthropicBackend, Source, Task, run_carpool

tasks = [Task("T01", "Who maintains the pump?", [
    Source("T01-a", "The pump is maintained by facilities."),
])]
result = run_carpool(tasks, AnthropicBackend())
```

For structured records, the [extraction guide](EXTRACT.md) has a complete example and an offline run.
For exact data lookups, use `carpool.Index` with a unique key and required fields.
