# Junyir in detail

What the plugin changes in a chat and what it touches, the `junyir code` savings report and the band. The headline results and every paired test are on the [front page](../../README.md).

## What it saves, and when it doesn't

| Your chats | Saving at API prices | How we know |
| --- | ---: | --- |
| One question, one answer | 22% | [the same chat with and without it](../../results/savings/start-size.json), on Claude Sonnet 5.6 and Opus 5.6 |
| One small bug fix per chat | 20% (likely 9% to 33%) | [72 sessions on 12 public GitHub issues](../../results/savings/r62-startup-trim.json), with the same cuts made through settings; as many issues solved |
| Short chats, about 7 requests each | 10% | [281 of our own chats](../../results/savings/start-size.json), counted request by request |
| One very long chat, 934 requests | 1% | the same count |

If you mostly work in long chats, `/clear` when you change subject saves more. How a plan's limit counts usage isn't published.

**What changes after you install it.** A new chat starts with 14,698 tokens instead of 20,967 in an empty setup (Claude Code 2.1.357). Claude Code sends that
start again with every request. The plugin leaves out four built-in tools until you ask for one (`Workflow`, `ScheduleWakeup`, `ReportFindings`, `ListAgents`),
shortens long skill descriptions, and keeps unused MCP tools behind tool search. Tools you used in the last 30 days stay. Once it has seen which connectors and
skills you use, it also shortens the start-up notes of the others. When a long chat's cache has expired anyway, it drops old tool results before the cache is
written again. The full run below tested these four together. One chat in 20 runs plain, so `/junyir:status` can measure the saving. It tells you once what it changed.

**Subagents.** When Claude starts a third subagent within three minutes, it suggests one shared pass. It never blocks a subagent. Current Claude Code may not need this:
[in 16 test sessions](../RESULTS.md) with ten small tasks each, none started one.

**What it touches.** Small Python scripts run when a chat starts, when you send a message and after some tools. They read your Claude Code chats of the last 30 days to see
which tools you use, and write to `~/.junyir`. They send nothing. Turn it off or remove it in `/plugin`.

**The same start without a plugin.** Put this in `~/.claude/settings.json`. It blocks the four tools until you edit the file again, also when you ask for one:

```json
{
  "permissions": {"deny": ["Workflow", "ScheduleWakeup", "ReportFindings", "ListAgents"]},
  "skillListingMaxDescChars": 150
}
```

## See your savings when you exit

**Run `junyir code`, work in Claude Code as usual, and see your estimated savings when you exit.**

Junyir automatically shortens repetitive tool output and requests shorter cache writes for active sessions.
The report compares later tasks with **one fresh chat per task**. If you already work in one chat,
you already get that reuse.

## Video walkthrough

[![Start Claude Code with junyir code, work as usual and see the savings report on exit](../assets/carpool.gif)](https://raw.githubusercontent.com/nmayp/junyir/1318a805a13cc12c4e5b15209d07e9effa5fe2e2/docs/assets/carpool.mp4)

Select the animation for the 10-second video. It shows a simulated two-task session.

## Check your savings

Install once with [uv](https://docs.astral.sh/uv/) and Python 3.10 or later. With Claude Code signed in,
run Junyir from your project folder.

```sh
uv tool install git+https://github.com/nmayp/junyir.git
junyir code
```

The report appears automatically when you exit. To check your latest chat again, run `junyir savings --latest`.

The offline demo uses a synthetic session and needs no Claude Code account.

```sh
junyir savings --demo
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
If the range includes zero, the result is inconclusive. [How Junyir estimates savings](../../results/savings/README.md)

| To see | Run |
| --- | --- |
| Your last `junyir code` run | `junyir savings` |
| A local HTML report for your latest chat | `junyir savings --latest --html report.html` |
| Project usage for chats modified in the last 30 days | `junyir savings --month` |

## Share it with your team

`junyir share` puts the smaller start-up block in your project's own settings, so everyone who starts Claude Code
in its top folder gets it with nothing to install. It shows the change first and writes only with `--apply`. [What it changes and how to
undo it](share.md)

## The band in the Claude app

In the Claude app and the terminal the Junyir plugin shows a band above the prompt: your 5-hour limit as the app shows it, without Junyir and with it. [How the band and the plan work](claude-code-band.md)

![The Junyir band above the prompt, in a dark and a light app card and in a terminal: the 5-hour limit without Junyir and with it, each with a thin bar and its figure.](../assets/band.png)

The picture is drawn from the band's own output with Claude Code's plugin test kit, using the invented figures of `/junyir-band demo`; it is not a screenshot of the app, and its figures are not a result. claude.ai in a web browser does not draw plugins, so a chat watched only there never shows the band: type `/junyir:status` there for the same figures, or open the chat in the desktop or phone app. The band's trace (`~/.junyir/band-trace.json`) says whether an app asked it to draw.

`/junyir:status` also gives the 90% range of what this chat saved. Checked on 10 fresh bug-fix tasks run with and without Junyir (Sonnet, claude -p, hidden tests, design frozen before the runs, with the weights of the time): 9 of 10 real savings fell inside the range, and over all 10 the box predicted 9.5% where the real saving was 10.0% ([band-range](../../results/band-range/README.md); `python3 results/band-range/analyze.py` checks it).
