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
report. Set `BASELINE_LOG` to the path to its local log. Use the same `START_REVISION` Git hash,
`EFFORT` setting and starting `CACHE` condition, such as `cold` or `warm`, for both arms when
you know they matched. This example uses Claude Code. For Codex, use `--client codex`.

```bash
report_dir=$(mktemp -d)
carpool session check behavior -- python -m pytest -q > "$report_dir/baseline-check.json"
carpool session measure "$BASELINE_LOG" --client claude-code --task fix-01 \
  --revision "$START_REVISION" --effort "$EFFORT" --cache "$CACHE" \
  --check-result "$report_dir/baseline-check.json" > "$report_dir/baseline.json"
```

Run the same check in the candidate checkout. Set `CANDIDATE_LOG` to its log and keep the same task
and check IDs. A failed check still writes its outcome and returns a failing exit status. Check
command output goes to stderr. For a human review, add `--check review=pass` or `--check review=fail`
to each measurement after applying the same rubric.

```bash
carpool session check behavior -- python -m pytest -q > "$report_dir/candidate-check.json"
carpool session measure "$CANDIDATE_LOG" --client claude-code --task fix-01 \
  --revision "$START_REVISION" --effort "$EFFORT" --cache "$CACHE" \
  --check-result "$report_dir/candidate-check.json" > "$report_dir/candidate.json"

carpool session compare --baseline "$report_dir/baseline.json" \
  --candidate "$report_dir/candidate.json"
```

## share a comparison

Use the two [measurements above](#measure-usage-and-quality) to write a Markdown report you can paste
into an issue or a post.

```bash
carpool session compare --share --baseline "$report_dir/baseline.json" \
  --candidate "$report_dir/candidate.json" > "$report_dir/comparison.md"
```

The report shows both token counts, cache reads and writes, how many checks passed, and how many
regressed. It includes aggregate cache conditions, with task and check names, revision hashes, and
other local labels kept private. The source logs and measurements stay on your machine.

Each pair needs nonzero recorded usage and at least one check per run. Both arms need matching
clients, log types, known models, starting revisions, effort settings, and starting cache labels.
When the export lacks a model ID, supply the known model with `--model` at measurement time.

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

## see what your helpers cost

Claude Code records each session in `~/.claude/projects/<project>/<session>.jsonl`, and each subagent it launched in
`<session>/subagents/agent-*.jsonl`. `carpool session delegation` reads them and splits the bill of every session into
the main conversation and its helpers:

```bash
carpool session delegation                  # every session under ~/.claude/projects
carpool session delegation --since-days 14  # recent sessions only
carpool session delegation --sessions       # also the sessions where helpers cost the most
carpool session delegation --json           # aggregate JSON
```

This is the layout, for three synthetic transcripts:

```text
Claude Code sessions read: 3; 1 used helpers (3 launches, 3 helper transcripts), 2 did not.
Bill in weighted input tokens (uncached input 1, cache write 1.25 or 2, cache read 0.05, output 5; every call once):

                           sessions   main conversation     helpers  helpers share
sessions with helpers             1              191.6k      252.5k            57%
sessions without helpers          2              176.6k           0             0%

Average bill per helper launch: 84.2k.
Average session without helpers: 88.3k. These are different tasks, so this is a scale, not a saving.
```

How it counts:

- Each model call once. A streamed response repeats its message ID with growing counters, so the largest is kept. A call
  that is in both the main transcript and a subagent transcript is counted in the main one.
- Subagent transcripts, and events marked as sidechain, are helpers. A session counts as using helpers if it launched
  one (`Agent` or `Task` in the main conversation) or has helper calls.
- Weighted input tokens use the list multipliers of Claude Opus 5.5 and Sonnet 5.5. Other models differ, and helpers
  are often on a cheaper model, so with more than one model in the logs pass dollars instead:
  `--prices FILE` (a [price file](../../carpool/pricing.py) in USD per million tokens, one entry per model) prices each
  model apart (a 1-hour cache write is priced at twice the model's input price), and models missing from it are listed as not priced rather than guessed. `--usd-per-mtok-input RATE`
  shows dollars at one rate for every model.

What it does not tell you: whether a task would have been cheaper without the helpers. One log cannot show that. It
shows what the helpers cost. For a paired comparison, see [the public test](reproduce-public-test.md), where small
fixes cost 1.5 to 3.3 times as much with helpers as without. The command reads transcripts locally, prints no prompt,
reply, command or path text, hashes session names when you ask for `--sessions`, and makes no network call.

## show Carpool in your terminal

### Claude Code status line

Opt in by adding this setting to your Claude Code user settings, or to local settings for a
specific project. The installed `carpool` executable must be on Claude Code's PATH. If you already
use a custom status line, call the Carpool command from your existing script and forward the
original JSON on stdin to it.

```json
{
  "statusLine": {
    "type": "command",
    "command": "carpool session status --claude-statusline"
  }
}
```

Claude Code sends the current transcript path on stdin. The command reads the log locally and
prints a line such as `carpool · 28,000 tokens used · checks pending`. The count covers usage
written to that transcript and its subagent logs at refresh time. Remove the setting to turn it off.
See [Claude Code's status-line documentation](https://code.claude.com/docs/en/statusline).

### Codex CLI terminal summary

Codex CLI's footer offers predefined items. Its hooks can surface output as warnings. Run Carpool
on demand from a terminal to see usage so far, or use the completed comparison below.
See [Codex configuration](https://developers.openai.com/codex/config-reference)
and [Codex hooks](https://developers.openai.com/codex/hooks).

```bash
carpool session status --log "$CANDIDATE_LOG"
```

### Compare finished runs in either client

Record the starting Git commit (for example, from `git rev-parse HEAD` before each run), the actual
effort setting (`default` if you used the provider default in both), and a short label for the
starting cache conditions. Use the same cache label only when the starting conditions were
comparable. These fields describe the experiment as recorded by you.

Add `--revision`, `--effort`, and `--cache` to each finished `measure` command above. Include the
check results from each run and add `--model` if the log omits the model. For example, the candidate
command for a Claude Code run could look like this:

```bash
carpool session measure "$CANDIDATE_LOG" --client claude-code --task fix-01 \
  --revision "$CANDIDATE_START_REVISION" --effort default --cache fresh-session \
  --check-result "$report_dir/candidate-check.json" > "$report_dir/candidate.json"

carpool session status --baseline "$report_dir/baseline.json" \
  --candidate "$report_dir/candidate.json"
```

The summary checks that the reports match on task, client, usage source, known models, starting
revision, effort, cache label, and check IDs. It shows failed candidate checks alongside token
savings, including failures that were already present in the baseline. Use `session compare` for
a detailed report with individual regressions and tokens per accepted task.

### Claude Code plugin and MCP clients

Set `CARPOOL_SESSION_REPORT_DIR` to an absolute directory containing the finished
`baseline.json` and `candidate.json` measurement reports.

- In Claude Code with the Carpool plugin installed, set the variable in the environment
  that launches Claude Code and run `/carpool:session-status`.
- For Codex, Claude Code, Cursor, Windsurf, Cline, Claude Desktop, or Gemini CLI, pass
  the variable to the local MCP server. Ask the client to call `carpool_session_status`.
  See [MCP configuration examples](../../integrations/MCP.md).
- To open a snapshot in an editor or preview it as Markdown, run
  `carpool session status --configured-reports > carpool-status.md` and open the file locally.

MCP clients receive the summary as tool output. A hosted client can include tool output in its
model context. Use the terminal or editor display if the summary should stay out of that context.

### Record a Codex CLI session-end snapshot

In Codex, use `/statusline` to choose built-in token counters during a session. On versions
that support the `SessionEnd` hook, add this opt-in entry to your local `hooks.json`. Merge it
with any existing hooks and choose a private output file for the session.

```json
{
  "hooks": {
    "SessionEnd": [
      {
        "hooks": [
          {
            "type": "command",
            "command": "carpool session status --codex-session-end > '/absolute/path/carpool-last-session.md'"
          }
        ]
      }
    ]
  }
}
```

Open the file after the session to see the usage snapshot. Use a distinct output file for each
concurrent session. Run your quality checks and create both measurement reports for the savings
summary. See [Codex hooks](https://learn.chatgpt.com/docs/hooks).

### Codex App Server clients

A custom local client can save its `thread/tokenUsage/updated` JSON-RPC notifications, one per line
in a private JSONL file for each fresh thread. Pass that file to `session status --log` for current
usage or to `session measure --client codex --model MODEL` with the usual task and check arguments
for a finished report. Carpool uses the most recent cumulative usage. Use App Server captures in
both arms of a comparison. See [Codex App Server](https://learn.chatgpt.com/docs/app-server).

A local App Server client can also pipe a **single thread's** JSONL notifications to Carpool over
stdin and close the stream after the last update. For a comparison, provide the recorded
starting conditions and check results when running the command.

```bash
carpool session measure - --client codex --model "$MODEL" --task fix-01 \
  --revision "$START_REVISION" --effort default --cache fresh-session \
  --check-result "$report_dir/candidate-check.json" > "$report_dir/candidate.json"
```

In this mode the client supplies the stream and Carpool writes only the aggregate report. The
client can forward just usage notifications and avoid saving a raw transcript. The terminal,
MCP tool, and editor extension can use the resulting report. This operates on sessions the
local client can access through App Server. Hosted chats still need their own usage export.

### VS Code status bar

The [local VS Code extension](../../integrations/vscode/README.md) shows the comparison from
`baseline.json` and `candidate.json` in the status bar. It uses the same local CLI as the terminal
summary and refreshes on request.
