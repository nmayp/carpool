# Carpool

**Estimate how much you save by running related tasks in one Claude Code chat.**

Carpool queues tasks in one conversation so Claude can reuse project context across a fix, its tests
and its documentation. It estimates the difference in **API cost** and **plan usage** compared with
**one fresh chat per task**. If you already work in one chat, you already get that reuse.

## Check your savings

Install with [uv](https://docs.astral.sh/uv/) and Python 3.10 or later. Run this in a project where you’ve used
Claude Code. Carpool reads your latest session log locally without calling a model or rerunning the tasks.

```sh
uv tool install git+https://github.com/nmayp/carpool.git
carpool savings --latest
```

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

[Watch the 24-second walkthrough](#video-walkthrough) · [Connect another agent](docs/guides/connections.md)

## Run a checked queue

With `--check`, Carpool runs your tests after each task and prints a savings report when the queue ends.
It sends tasks one at a time and starts a fresh chat every 12 tasks by default.

**1. Save one task per line in `tasks.txt`.** Try these examples in a CSV parser project.

```text
Reject empty input
Test quoted commas
Document CSV options
```

**2. Run the queue from your project folder.** Sign in to Claude Code first. Live runs can edit files and use
your quota. Replace `pytest -q` with a command that passes before you start.

```sh
carpool code --file tasks.txt --check "pytest -q"
```

If the initial check fails, Carpool sends no tasks. If a later check fails, Claude gets one repair attempt
with the command and up to 40 lines of output. Carpool stops if the check still fails. Choose a check
whose output is safe to share, then review the final diff.

For an interactive session, run `carpool code` without arguments.

## Video walkthrough

The clip uses simulated Claude Code sessions. It shows a successful repair, a stopped queue and two usage reports.
Select the animation for the 1080p video.

[![Queue three CSV tasks, run pytest after each change and inspect the session report](docs/assets/carpool.gif)](https://raw.githubusercontent.com/nmayp/carpool/7fffec734cf7c7ff6ee4e5cded323276fbf55dc4/docs/assets/carpool.mp4)

## Results

In a [test of 12 small Django fixes](docs/CLAUDE-CODE-RESULTS.md#public-benchmark-checks), one shared helper
cost **54.7% less per resolved issue** than a separate helper for each issue. The shared helper still cost
**50.2% more** than letting Claude Code handle the fixes directly. Each setup resolved 44 of 48 attempts.
[Saved results](bench/optimizer_lab/results/public-own-arm.json)

To compare Carpool’s settings with your usual shared chat, run the [local randomized experiment](docs/guides/session-measurement.md#local-experiment).

## More

For [independent questions](docs/guides/get-started.md#use-it-from-python), Carpool can send a batch in
one request, check each answer against its source and retry failed items individually.

- [Session guide](docs/guides/session-measurement.md) · [Queue settings](docs/guides/session-measurement.md#queue-settings) · [Claude Code plugin](docs/guides/connections.md#claude-code-plugin)
- [Codex](docs/guides/connections.md#codex) · [Cursor](docs/guides/connections.md#cursor) · [Gemini CLI](docs/guides/connections.md#gemini-cli) · [Python](docs/guides/get-started.md#use-it-from-python) · [Proxy](docs/guides/SERVE.md)
- [All guides](docs/README.md) · [Results and limits](docs/CLAUDE-CODE-RESULTS.md) · [Contributing](CONTRIBUTING.md) · [MIT license](LICENSE)
