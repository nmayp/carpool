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

See [plugins and connections](connections.md#coding-agents) for the Claude Code plugin, MCP setup for each
client, and a first task to try in your agent.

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
[model backends](connections.md#model-backends).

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
