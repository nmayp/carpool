# Carpool: a Claude Code plugin that makes every new chat start smaller

Carpool is a free, open-source plugin for Claude Code that lowers what your chats cost and helps usage limits last longer. It leaves out
the tools and start-up text a new chat never uses, so every new chat starts about 6,000 tokens smaller. It also
[connects to Codex](docs/guides/connections.md#codex).

**Measured in paired Claude Code chats** (the same task with and without the plugin, graded by hidden tests; Sonnet 5.6, at list price):

- **46.9% lower cost** over 155 projects (310 chats) on a setup full of unused connectors (46.4% lower bound), with **0 of 154 passes lost**.
- **41.1% lower cost** on a new user's first chats (12 chats, 33.6% lower bound), with 0 of 6 lost.
- Other setups save less: a lean setup saved 1.4% to 4.4% with the 1-hour cache and 23.2% to 25.3% with 5-minute cache writes ([every test, including the ones that saved little](#claude-code-plugin-paired-tests)). One model and public exercises; nobody unaffiliated has reproduced it yet.

![Cost of 155 coding projects at list price: $67.19 without Carpool, $35.69 with it, 46.9% lower.](docs/assets/cost-before-after.svg)

Install with one command (tested with Claude Code 2.1.358):

```sh
claude plugin install carpool --marketplace nmayp/carpool
```

In Claude Code on the web, add the marketplace `nmayp/carpool` at claude.ai/customize/plugins instead
([steps](docs/guides/connections.md#claude-code-plugin)).

**Not sure it would help you?** Check your own past chats first. This installs nothing, changes nothing and sends nothing
(it needs [uv](https://docs.astral.sh/uv/)), and shows what each change would have saved or cost you:

```sh
uvx --from git+https://github.com/nmayp/carpool.git carpool plan
```

Two more read-only checks, one command each:

- `carpool usage` shows your [token usage by startup, subagents and long chats](docs/guides/claude-code-token-usage-startup-subagents-long-chats.md), from your local logs.
- `carpool startup` finds [unused MCP servers and tools, with their token cost](docs/guides/claude-code-unused-mcp-servers-and-tools.md).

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
shortens long skill descriptions, and keeps unused MCP tools behind tool search. Tools you used in the last 30 days stay. Once it has seen which connectors and
skills you use, it also shortens the start-up notes of the others. When a long chat's cache has expired anyway, it drops old tool results before the cache is
written again. The full run below tested these four together. One chat in 20 runs plain, so `/carpool:status` can measure the saving. It tells you once what it changed.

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

In the Claude app and the terminal the Carpool plugin shows a band above the prompt: your 5-hour limit as the app shows it, without Carpool and with it. [How the band and the plan work](docs/guides/claude-code-band.md)

![The Carpool band above the prompt, in a dark and a light app card and in a terminal: the 5-hour limit without Carpool and with it, each with a thin bar and its figure.](docs/assets/band.png)

The picture is drawn from the band's own output with Claude Code's plugin test kit, using the invented figures of `/carpool-band demo`; it is not a screenshot of the app, and its figures are not a result. claude.ai in a web browser does not draw plugins, so a chat watched only there never shows the band: type `/carpool:status` there for the same figures, or open the chat in the desktop or phone app. The band's trace (`~/.carpool/band-trace.json`) says whether an app asked it to draw.

`/carpool:status` also gives the 90% range of what this chat saved. Checked on 10 fresh bug-fix tasks run with and without Carpool (Sonnet, claude -p, hidden tests, design frozen before the runs, with the weights of the time): 9 of 10 real savings fell inside the range, and over all 10 the box predicted 9.5% where the real saving was 10.0% ([band-range](results/band-range/README.md); `python3 results/band-range/analyze.py` checks it).

## Results

### Claude Code plugin: paired tests

Fresh Claude Code cloud chats in pairs, the same task and model (Sonnet 5.6) in both, each graded by hidden tests. In the full run, the new projects and the long chains, one chat had Carpool's levers and one had none. In the lean-setup rows a lean setup is emulated: the baseline chat runs only `startup-audit` and `startup-text`, which keep the test setup's unused connector tools behind tool search and shorten its unused skill descriptions, and the other chat has every lever. Each design was frozen before its first chat.

| test | chats | saving at list price (one-sided 95% lower bound) | baseline passes lost |
| --- | ---: | --- | --- |
| [Full run](results/claude-code-full/README.md): 155 short projects, on a setup with many unused connectors | 310 | **46.9%** (46.4%); queued 46.6%, interactive 47.2% | 0 of 154 |
| [New projects](results/claude-code-concept/README.md): 6 exercises no earlier test used (v8) | 12 | **38.9%** (33.4%); queued 34.2%, interactive 42.4% | 0 of 6 |
| [Fresh chat, no history](results/claude-code-fresh/README.md): v8's projects on day one (v9) | 12 | **8.0%** (6.9%); queued 7.9%, interactive 8.1% | 0 of 6 |
| [Fresh chat, no history](results/claude-code-fresh/README.md): v8's projects on day one, start-up text cut on (v10) | 12 | **41.1%** (33.6%); queued 36.4%, interactive 44.5% | 0 of 6 |
| [Long chains](results/claude-code-universal/README.md), five exercises a chat, same setup (v5) | 20 | **35.6%** (31.4%) | 0 of 50 |
| Lean setup, every lever, 1-hour cache writes (v5) | 40 | 1.4% (−5.5%) long, 4.4% (2.5%) short | 0 of 60 |
| Lean setup, every lever, 5-minute cache writes as `carpool code` sets them (v6) | 40 | **23.2%** (16.4%) long, **25.3%** (22.4%) short | 0 of 59 |

- Over the 153 distinct projects of the full run and v8, none lost, the lost-pass rate is at most 1.94% (1.96% over the 151 new to the arm choice), under the 2% goal.
- No money was charged: the chats ran on a subscription. Plan quota was not read from the account; estimated from the tokens it is 47.5% for the full run.
- A new user's first chats: v9's day-one chats saved 8.0%, short of the 15% goal, because the start-up text cut needed a record of what you use. It now runs from the first chat, and v10's saved 41.1% (lower bound 33.6%) on the same projects, with no pass lost.
- On a lean setup the saving comes from the 5-minute cache, which costs more in pauses of 5 to 60 minutes. Carpool turns it off where your history shows such pauses, and then a lean setup saves 1.4% to 4.4% (v5, above).
- One model, and public exercises that are likely in its training data. Independent reproduction is pending until someone unaffiliated runs it.
- Check every figure on the seven plugin result pages for free, in seconds, with Python 3.9 or later and nothing to install, from a clone (`git clone https://github.com/nmayp/carpool`): `python3 results/claude-code-full/analyze.py`, `python3 results/claude-code-concept/analyze.py`, `python3 results/claude-code-fresh/analyze.py`, `python3 results/claude-code-universal/analyze.py`, `python3 results/keep-warm/analyze.py`, `python3 results/plan-meter/fit.py` and, for the band's range, `python3 results/band-range/analyze.py`. Each checks its frozen design's hash and exits 1 if any figure written in digits on its page, or any copy of its main figures on this front page, differs from what it recomputes; numbers written in words are not checked. The plan-meter range also has a slower check, `python3 results/plan-meter/one_change.py`, three to five minutes. A figure on its page that it does not recompute must be named in the check as an input (a price, a design choice, another test's result) or as unchecked, and each unchecked one is printed with the reason. Figures on this page from other tests, such as the tables below, come from the result files they link; these six checks do not cover them. Each hash but v8's and v9's was first committed with or after its results, so git cannot show that the design came first; v8's and v9's designs were pushed before their first chats. The full run, new-projects, universality and keep-warm pages give the command to run their chats again (it spends plan quota or money and asks first); the band-range and plan-meter pages say what a new run needs. The pilot, clear-cold and startup-text pages keep no chats, so their figures cannot be checked from the repository.

### Other tests

In a [test of 12 small Django fixes](docs/CLAUDE-CODE-RESULTS.md#public-benchmark-checks), one shared helper
cost **54.7% less per resolved issue** than a separate helper for each issue. The shared helper still cost
**50.2% more** than letting Claude Code handle the fixes directly. Each setup resolved 44 of 48 attempts.
[Saved results](bench/optimizer_lab/results/public-own-arm.json)

To compare Carpool’s settings with your usual shared chat, run the [local randomized experiment](docs/guides/session-measurement.md#local-experiment).

## More

For [independent questions](docs/guides/get-started.md#use-it-from-python), Carpool can send a batch in
one request, check each answer against its source and retry failed items individually.

- [Session guide](docs/guides/session-measurement.md) · [Queue settings](docs/guides/session-measurement.md#local-experiment) · [Claude Code plugin](docs/guides/connections.md#claude-code-plugin)  · [The band and the plan](docs/guides/claude-code-band.md)
- [Connect another agent](docs/guides/connections.md) · [Codex](docs/guides/connections.md#codex) · [Cursor](docs/guides/connections.md#cursor) · [Gemini CLI](docs/guides/connections.md#gemini-cli) · [Python](docs/guides/get-started.md#use-it-from-python) · [Proxy](docs/guides/SERVE.md)
- [All guides](docs/README.md) · [Results and limits](docs/CLAUDE-CODE-RESULTS.md) · [Contributing](CONTRIBUTING.md) · [MIT license](LICENSE)
