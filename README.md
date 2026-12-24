# Carpool: a Claude Code plugin that makes every new chat start smaller

Carpool is a free, open-source plugin for Claude Code that helps usage limits last longer. Every new chat starts about 6,000 tokens
smaller, and small independent tasks can go in one request instead of a subagent for each. It also [connects to Codex](docs/guides/connections.md#codex).

```text
/plugin install carpool --marketplace nmayp/carpool
```

**Not sure it would help you?** Check your own past chats first. This installs nothing, changes nothing and sends nothing
(it needs [uv](https://docs.astral.sh/uv/)), and shows what each change would have saved or cost you:

```sh
uvx --from git+https://github.com/nmayp/carpool.git carpool plan
```

Two more read-only checks, one command each:

- `carpool usage` shows your [token usage by startup, subagents and long chats](docs/guides/claude-code-token-usage-startup-subagents-long-chats.md), from your local logs.
- `carpool startup` finds [unused MCP servers and tools, with their token cost](docs/guides/claude-code-unused-mcp-servers-and-tools.md).

Inside Claude Code the plugin adds commands named after what they do. They cost nothing at the start of a chat:

- `/carpool:claude-code-batch-small-tasks-into-one-request-to-save-tokens` puts many small independent tasks in one request and checks every answer.
- `/carpool:claude-code-reuse-one-subagent-instead-of-one-per-task` gives several coding tasks to one subagent instead of one each.
- `/carpool:claude-code-token-usage-breakdown-startup-overhead-subagents` runs `carpool usage`.
- `/carpool:claude-code-find-unused-mcp-servers-and-tools-token-cost` runs `carpool startup`.
- `/carpool:claude-code-usage-limit-token-usage-analysis` runs `carpool plan`.

What we measured: [what uses up a usage limit, and what helps](docs/guides/claude-code-usage-limit.md) · [one chat or many](docs/guides/claude-code-one-session-or-fresh-sessions.md) ·
[one subagent per task](docs/guides/claude-code-subagent-cost.md).

## What it saves, and when it doesn't

| Your chats | Saving at API prices | How we know |
| --- | ---: | --- |
| One question, one answer | 22% | [the same chat with and without it](results/savings/start-size.json), on Claude Sonnet 5.6 and Opus 5.6 |
| One small bug fix per chat | 20% (likely 9% to 33%) | [72 sessions on 12 public GitHub issues](results/savings/r62-startup-trim.json), with the same cuts made through settings; as many issues solved |
| Short chats, about 7 requests each | 10% | [281 of our own chats](results/savings/start-size.json), counted request by request |
| One very long chat, 934 requests | 1% | the same count |

If you mostly work in long chats, `/clear` when you change subject saves more. How a plan's limit counts usage isn't published.

**What changes after you install it.** A new chat starts with 14,698 tokens instead of 20,967 in an empty setup (Claude Code 2.1.357). Claude Code sends that
start again with every request. The plugin leaves out four built-in tools until you ask for one (`Workflow`, `ScheduleWakeup`, `ReportFindings`, `ListAgents`),
shortens long skill descriptions, and keeps unused MCP tools behind tool search. Tools you used in the last 30 days stay. It tells you once what it changed.

**Subagents.** When Claude starts a third subagent within three minutes, it suggests one shared pass. It never blocks a subagent. Current Claude Code may not need this:
[in 16 test sessions](docs/RESULTS.md) with ten small tasks each, none started one.

**What it touches.** Small Python scripts run when a chat starts, when you send a message and after some tools. They read your Claude Code chats of the last 30 days to see
which tools you use, and write to `~/.carpool`. They send nothing. Turn it off or remove it in `/plugin`.

**The same start without a plugin.** Put this in `~/.claude/settings.json`. It blocks the four tools until you edit the file again, also when you ask for one:

```json
{
  "permissions": {"deny": ["Workflow", "ScheduleWakeup", "ReportFindings", "ListAgents"]},
  "skillListingMaxDescChars": 150
}
```

## See your savings when you exit

**Run `carpool code`, work in Claude Code as usual, and see your estimated savings when you exit.**

Carpool automatically shortens repetitive tool output and requests shorter cache writes for active sessions.
The report compares later tasks with **one fresh chat per task**. If you already work in one chat,
you already get that reuse.

## Video walkthrough

[![Start Claude Code with carpool code, work as usual and see the savings report on exit](docs/assets/carpool.gif)](https://raw.githubusercontent.com/nmayp/carpool/1318a805a13cc12c4e5b15209d07e9effa5fe2e2/docs/assets/carpool.mp4)

Select the animation for the 10-second video. It shows a simulated two-task session.

## Check your savings

Install once with [uv](https://docs.astral.sh/uv/) and Python 3.10 or later. With Claude Code signed in,
run Carpool from your project folder.

```sh
uv tool install git+https://github.com/nmayp/carpool.git
carpool code
```

The report appears automatically when you exit. To check your latest chat again, run `carpool savings --latest`.

The offline demo uses a synthetic session and needs no Claude Code account.

```sh
carpool savings --demo
```

```text
Synthetic example · no live usage or measured savings.
6 tasks in one conversation, against one fresh conversation per task.
Estimated grouping effect on 5 tasks after the first.
API dollars:  49.1% ± 9.2 (list prices)
Plan usage:   52.7% ± 12.8 (inferred weights, no quota reading)
The ± is a 90% range. Negative savings mean higher cost.
```

The first task costs the same either way. A single-task chat shows usage only.
Read **API dollars** if you pay per token and **Plan usage** if you have a subscription.
If the range includes zero, the result is inconclusive. [How Carpool estimates savings](results/savings/README.md)

| To see | Run |
| --- | --- |
| Your last `carpool code` run | `carpool savings` |
| A local HTML report for your latest chat | `carpool savings --latest --html report.html` |
| Project usage for chats modified in the last 30 days | `carpool savings --month` |

## Share it with your team

`carpool share` puts the smaller start-up block in your project's own settings, so everyone who starts Claude Code
in its top folder gets it with nothing to install. It shows the change first and writes only with `--apply`. [What it changes and how to
undo it](docs/guides/share.md)

## The band in the Claude app

Inside the Claude app the Carpool plugin shows a band above the prompt: this chat's part of your 5-hour limit without and with Carpool, then the limit as the app shows it. [How the band and the plan work](docs/guides/claude-code-band.md)

![The Carpool band above the prompt in the Claude app, a dark card above a light card. Each shows this chat's part of the 5-hour limit without and with Carpool, then the limit as the app shows it, with notes.](docs/assets/band.png)

The dark and light cards come from a real chat, not a mock-up. The figures are that chat's own counted saving, not a benchmark result.

## Results

In a [test of 12 small Django fixes](docs/CLAUDE-CODE-RESULTS.md#public-benchmark-checks), one shared helper
cost **54.7% less per resolved issue** than a separate helper for each issue. The shared helper still cost
**50.2% more** than letting Claude Code handle the fixes directly. Each setup resolved 44 of 48 attempts.
[Saved results](bench/optimizer_lab/results/public-own-arm.json)

To compare Carpool’s settings with your usual shared chat, run the [local randomized experiment](docs/guides/session-measurement.md#local-experiment).

## More

For [independent questions](docs/guides/get-started.md#use-it-from-python), Carpool can send a batch in
one request, check each answer against its source and retry failed items individually.

- [Session guide](docs/guides/session-measurement.md) · [Queue settings](docs/guides/session-measurement.md#queue-settings) · [Claude Code plugin](docs/guides/connections.md#claude-code-plugin)  · [The band and the plan](docs/guides/claude-code-band.md)
- [Connect another agent](docs/guides/connections.md) · [Codex](docs/guides/connections.md#codex) · [Cursor](docs/guides/connections.md#cursor) · [Gemini CLI](docs/guides/connections.md#gemini-cli) · [Python](docs/guides/get-started.md#use-it-from-python) · [Proxy](docs/guides/SERVE.md)
- [All guides](docs/README.md) · [Results and limits](docs/CLAUDE-CODE-RESULTS.md) · [Contributing](CONTRIBUTING.md) · [MIT license](LICENSE)
