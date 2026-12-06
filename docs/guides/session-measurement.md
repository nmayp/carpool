# measure a subscription coding session

Use the token counts already recorded by Codex CLI or Claude Code. Carpool reads them locally and
outputs aggregate counts. Run the same task twice to compare how much each session uses and whether
the finished work passes the same checks.

## find your usage log

| client | for an ordinary interactive session | for a scripted session |
| --- | --- | --- |
| Codex CLI | A thread JSONL containing `token_count` events, usually under `~/.codex/sessions/` or the configured Codex home. | Redirect stdout from `codex exec --json` to one `.jsonl` per fresh session. |
| Claude Code | The session `.jsonl` under `~/.claude/projects/`. Keep its sibling session directory in place so Carpool can include the `subagents/agent-*.jsonl` logs. | Redirect stdout from `claude -p --output-format json` to a `.json` file, or use `--output-format stream-json --verbose` and capture a `.jsonl` with the final `result` event. |

Keep raw logs private. They can contain prompts, replies, paths, and tool output. The exported
measurement contains the client, model IDs when known, token counts, and the task and check IDs you
choose. Use generic IDs such as `fix-01` and `behavior` when sharing a report.

Codex thread logs use the latest cumulative count. A Codex exec capture uses the completed event
from that invocation. Claude Code uses the final aggregate result when present, or counts each
recorded assistant response once in a native transcript. The scope is what the client logged for
the supplied session. For tasks that delegate to separate threads, keep the setup comparable and
check which activity your client includes. Hosted chats need a supported usage export to be measured.

## measure usage and quality

Install from a checkout with `python -m pip install -e .`. For a single session, run `measure` with the
log and client. Add `--model` if the capture omits the model and you know which one ran.

To compare sessions, start two fresh sessions from the same repo revision and use the same task, client,
model, effort, and starting cache conditions. Use your normal setup for the baseline. Enable the
[Carpool plugin or MCP tools](connections.md#coding-agents) in the candidate and use the same finishing
criteria in both. Choose the checks before starting. They can cover tests, lint, or a manual rubric
for behavior that takes judgment.

After the baseline, run the checks from its finished checkout and attach their results to its usage
report. Set `BASELINE_LOG` to the path to its session log. This example uses Codex, with `claude-code`
as the client value for Claude Code.

```bash
report_dir=$(mktemp -d)
carpool session check behavior -- python -m pytest -q > "$report_dir/baseline-check.json"
carpool session measure "$BASELINE_LOG" --client codex --task fix-01 \
  --check-result "$report_dir/baseline-check.json" > "$report_dir/baseline.json"
```

Run the same check in the candidate checkout. Set `CANDIDATE_LOG` to its log and keep the same task
and check IDs. A failed check still writes its outcome and returns a failing exit status. Check
command output goes to stderr. For a human review, add `--check review=pass` or `--check review=fail`
to each measurement after applying the same rubric.

```bash
carpool session check behavior -- python -m pytest -q > "$report_dir/candidate-check.json"
carpool session measure "$CANDIDATE_LOG" --client codex --task fix-01 \
  --check-result "$report_dir/candidate-check.json" > "$report_dir/candidate.json"

carpool session compare --baseline "$report_dir/baseline.json" \
  --candidate "$report_dir/candidate.json"
```

## read the comparison

- **Token use.** Total tokens are input plus output. Cache reads and writes are part of input, and
  reasoning tokens are part of output when the client includes them. The report also compares
  uncached input plus output and flags pairs with different or unknown models. These figures are
  token counts. Subscription limits and charges follow the provider's own rules.
- **Quality.** Each arm reports how many checks passed and how many tasks passed all their checks.
  A check that passed in the baseline and failed in the candidate is listed as a regression, even
  when another check improved. The report includes tokens per accepted task when every pair has
  checks and the arm accepted at least one task.

Repeat on representative tasks with a different task ID for each pair. Pass `--baseline` and
`--candidate` once per report to compare a batch. Quality is measured by the checks you ran, so
include checks for the behavior you want to preserve and keep differences in model or cache setup
in mind when interpreting savings.
