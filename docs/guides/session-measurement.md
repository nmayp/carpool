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

## estimate one session's saving without a second run

`carpool savings` reads the transcript of one conversation that ran several tasks, sent one message at a time, and
estimates what that saved against one fresh conversation per task, in API dollars and in plan usage, printed as
S ± u (a 90% range), with no model call and no baseline run. For a Claude Code helper, pass its `subagents/agent-*.jsonl` log.

```bash
carpool savings ~/.claude/projects/<project>/<session>/subagents/agent-<id>.jsonl
```

Calibration focused on Claude Sonnet 5.5 helpers doing small bug fixes. The meter cannot split a helper that got
every task in its launch prompt. The output adds a note when a log is outside the tested setup.
[What was tested](../../results/savings/README.md)

`carpool code` runs coding tasks that way for you: each task is sent to one Claude Code conversation after the
previous one has finished (a new conversation every 12 tasks), and the saving is printed at the end. Options after
`--` go to `claude` unchanged; without a permission option, and with no `permissions.defaultMode` in your Claude Code
settings, it adds `--permission-mode acceptEdits`, so edits work but shell commands need your own option, for example
`-- --allowedTools Bash`.

```bash
carpool code --file tasks.txt -- --allowedTools Bash
```

`carpool savings` with no argument reads the last `carpool code` run; `carpool savings --latest` reads the newest
conversation of the current folder, which is what `/carpool:savings` shows inside Claude Code. These are main
conversations. In [R80](../../results/savings/r80-opus-main-chats-v4.json) the range covered three of three
held-out Opus 5.5 main chats, with a median half-width of 17.9 percentage points for dollars.

Use `carpool savings --demo` to inspect a synthetic example. Add `--html report.html` to save a local view.
Single-task reports have no grouping estimate.

### local experiment

`carpool experiment start --sessions 30` enables a randomized comparison in the current folder.
Each eligible `carpool code` queue uses one shared chat. Half the time the client keeps its defaults,
otherwise Carpool trims the startup context and requests five-minute cache writes. Only default
queues of 1–12 tasks qualify. Explicit profiles and interactive sessions stay outside the trial.

`carpool experiment results` reports costs and outcomes by group. The optional `experiment` extra
provides an exploratory range for complete trials with at least ten sessions per group.
`--export counts.json` includes costs, timings and outcomes in session order. Review it before sharing.
`carpool experiment stop` ends enrollment and keeps results. `carpool experiment delete --yes`
clears the local trial and leaves exported files and transcripts in place.

### the 5-minute cache

`carpool code` requests `FORCE_PROMPT_CACHING_5M=1` unless overridden. Check the actual write lifetimes in the report. Five minutes (listed
at 1.25 times the input price) costs less per write than one hour (2 times). Tasks are sent one after another, so the cache is reused
within seconds. Nothing Claude reads or writes changes. One real run confirmed the setting gives 5-minute writes only;
repriced, the 7 saved one-task chats would have cost 21.0% to 26.2% less at list price, and the saved 3-task
`carpool code` run 18.7% less ([`r59-cache-5m.json`](../../results/savings/r59-cache-5m.json)). The saving printed at
the end separates that hypothetical price difference from the grouping estimate.

Limits: if more than 5 minutes pass between two calls, for example during a long test run, the cache is written
again. Whether the plan meter counts 5-minute writes as cheaper is not known. The setting is read by Claude Code but
not documented, so a later version may drop it. `--long-cache` leaves the duration to the client.

### the smaller start-up block

Every Claude Code request starts with the same block: the system prompt, the tool list and the skills list. With
tasks, `carpool code` passes Claude Code a `--settings` value that leaves out four tools these runs do not use
(Workflow, ScheduleWakeup, ReportFindings, ListAgents) and cuts each skill description to 150 characters. Nothing
else changes: the same model, the same effort, the same prompts. On a local fake API (no model call), the first
request of one chat went from 123,031 to 97,359 characters (20.9% smaller).

In R62, 72 one-prompt sessions on 12 SWE-bench Verified issues (Claude Opus 5.5, effort medium, 2 tries per issue
per arm), the trimmed sessions cost 19.8% less per resolved issue (90% range 9.4% to 32.5%) and resolved 17 of 24
against 16 of 24, with no issue lost. All of the saving came from the smaller block
([`r62-startup-trim.json`](../../results/savings/r62-startup-trim.json)). That run also appended a short-reply line to
the system prompt; it made the replies 6.8% longer, not shorter, so it is not shipped.

Limits: Python bug fixes only, one prompt per chat, 24 tries per arm, so a small drop in quality would not show. The
share of the bill the block takes is largest in short chats; projected on 13 public long human chats it is about
1.8%. The tool and skills lists differ by Claude Code version and account, so the cut differs too. If you give your
own `--settings` after `--`, the trim is left out and yours is used. `--no-trim` turns it off.

### the interactive chat

`carpool code` opens Claude Code directly with all interactive tools. It reports usage for the new chat on exit.
Without an explicit cache setting, it initially asks for five-minute writes. A local heuristic estimates the
write benefit and possible reload cost of pauses between five minutes and an hour. It keeps six aggregate
scores per project under the Carpool state folder. A negative total leaves the next duration to Claude Code.
This is a routing heuristic. The report prices cache writes separately, holding cache hits fixed.

The per-session hook groups repeated test labels and numbered search paths only when the text shrinks by
at least 20%. It preserves test names and matches. Use `--raw-output` for tasks requiring the original layout.
Python and JSON syntax checks cover files up to 1 MiB written through Edit and Write in the project.
The client's hook input limit, disabled hooks or custom settings may prevent checks or grouping.

`carpool code --keepalive` enables a relay on `127.0.0.1` (the same as `carpool keepalive`).
The relay forwards every request unchanged except in the
two cases below, writes nothing to disk, and prints what it did when the chat ends.

- **A warm cache through breaks.** It asks Claude Code for the 1-hour cache, which an API key does not get by
  default. When the chat has been idle for 55 minutes, it sends the last request again with no output
  (`max_tokens` 0), which reads the cache and renews it; it stops after 4 hours without activity. In the live check
  (R68, Claude Opus 5.5) the resend read the whole 17,970-token chat at 55 minutes and cost $0.0036; after a
  70-minute break the next message read 14,011 tokens from the cache and wrote 4,004 again. Without the resend all
  of it would have been written again: about $0.10 kept on that break, estimated, since there was no control run.
  The registered check failed on that partial re-write, which after the fact looks like Claude Code changing its own
  second request: a later check (R70) saw the same re-write with no break ([`r68-keepalive.json`](../../results/savings/r68-keepalive.json)).
- **Old thinking left out after a long break.** Claude Code asks the API to keep every turn's thinking. When a
  break outlasted the cache anyway, the whole chat is written again; at that request the relay asks the API to
  keep thinking only from that turn on, and keeps that starting turn afterwards, so the cache prefix stays the same.
  In a three-turn live check (R73) the API left out 919 tokens and every later request read the whole cache. That is
  under 1.5% of that chat's bill. In R72, 8 two-turn bug fixes were resolved with and without the thinking dropped
  ([`r72-thinking-drop.json`](../../results/savings/r72-thinking-drop.json)). `--keep-thinking` turns it off.

`--trim` adds the smaller start-up block to the chat. It is off by default here, because in your own chats you may
use the four tools it leaves out: workflows, `/loop` timers, review findings and the session list.

Limits: checked only with Claude Code 2.1.348 and Claude Opus 5.5, and not with a claude.ai subscription login,
where Claude Code may reach the API differently. Idle resends can incur read and write costs. `carpool code --no-resends` disables them. The savings
depend on how often you take long breaks; no long chat was run live.

### a check after every task

`--check CMD` runs CMD in the project folder before the first task and after each task. If it fails before any task,
Carpool sends no tasks. If a check fails after a task, Claude receives the command, exit code and the last
40 lines of output (up to 4,000 characters) in the same conversation. Carpool asks Claude to fix the cause
without weakening or skipping the check. If the check still fails, the task counts as failed and the queue
stops. Carpool keeps counts in the run record and includes the repair in the original task’s usage.

```bash
carpool code --check "pytest -q" --file tasks.txt -- --allowedTools Bash
```

A check is not useful for tasks that are meant to leave tests failing until a later task, and it adds the time of
one check run per task.

### Queue settings

| Profile | Startup tools | Cache requested | Effort |
| --- | --- | --- | --- |
| `--profile safe` | Keep all | 5 minutes | Yours |
| `--profile balanced` | Trim four tools and shorten skill listings | 5 minutes | Yours |
| `--profile aggressive` | Same trim | 5 minutes | Low first, requires `--check` |

Without a profile, the queue keeps the full tool list when a prompt mentions workflows, timers or other
capabilities that trimming would remove. Use `--no-trim --long-cache` to leave both choices to the client.
Use `--raw-output` when you need the original formatting. Review the diff even when all checks pass.

`--verify-usd USD` replaces normal work with a paid 32-session pilot using synthetic file tasks.
Its list-price target can be exceeded by a final model call. The pilot cannot establish savings across projects.

### cheaper first tries

Both options below need `--check`, so a task the cheaper try gets wrong is redone the normal way. They trade time for
money: a redo costs more than getting it right the first time.

- `--cheap` sends each task at `--effort low`. The redo uses your `--effort` after `--`, or `medium`, Claude Code's
  default for Claude Opus 5.5.
- `--first-model MODEL` sends each task to MODEL first. The redo uses your `--model` after `--`, which is required.
  Switching models in a conversation means the cache is written again for the other model.

Not yet tested on real code. In 7 earlier tests of Claude Code helpers on small fixture tasks (Claude Opus 5.5),
low effort cut the bill by 1.4% to 23.7% depending on the task, and every task was accepted at both efforts
([`claude-code-scorecard.json`](../../bench/optimizer_lab/results/claude-code-scorecard.json)). Real code is harder;
with a check and redos the saving can be smaller, or a loss when many tasks need a redo.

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
