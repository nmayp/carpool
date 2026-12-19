# Carpool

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
