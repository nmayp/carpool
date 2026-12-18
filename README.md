# Carpool

**How much does a coding session cost when several tasks share the same chat?**

Carpool runs related tasks in one Claude Code conversation and can run your tests after each task.
If a change breaks the tests, Claude gets one chance to fix it. If the tests still fail, Carpool stops the queue.

Carpool reads the session log locally. It shows recorded token usage and estimates how much you saved
compared with **one fresh chat per task**. If you already work in one chat, you already get that reuse.

## Try it

Use Python 3.10 or later and [uv](https://docs.astral.sh/uv/). The demo uses a synthetic session and runs offline
after installation. You can try it without a Claude Code account.

```sh
uv tool install git+https://github.com/nmayp/carpool.git
carpool savings --demo
```

[Watch the 24-second walkthrough](#video-walkthrough) or [connect another agent](docs/guides/connections.md).

## Run a checked queue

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

If the initial check fails, Carpool sends no tasks. If a later check fails, Claude receives the command and up to
40 lines of output for the repair. Choose a check whose output is safe to share, then review the final diff.

## Read the report

Carpool prints a report when the queue ends. To see the latest chat in this project again, run this command.

```sh
carpool savings --latest
```

The first task costs the same in both cases, so the estimate starts with the second task. The report shows
API costs at list prices and estimated plan usage separately. A negative estimate means sharing the chat
may have cost more.

- `carpool code` opens an interactive Claude Code session.
- `carpool savings` shows the last Carpool run again.
- `carpool savings --month` summarizes project logs modified in the last 30 days.

## Video walkthrough

The clip uses simulated Claude Code sessions. It shows a successful repair, a stopped queue and two usage reports.
Select the animation for the 1080p video.

[![Queue three CSV tasks, run pytest after each change and inspect the session report](docs/assets/carpool.gif)](https://raw.githubusercontent.com/nmayp/carpool/7fffec734cf7c7ff6ee4e5cded323276fbf55dc4/docs/assets/carpool.mp4)

## How it works

The coding queue sends tasks one at a time and starts a fresh chat every 12 tasks by default.
For [independent questions](docs/guides/get-started.md#use-it-from-python),
Carpool can send a batch in one request, check each answer against its source and retry failed items individually.

![Where carpool sits: your agent or app sends tasks to the carpool policy (exact work as code, group the rest, trim the evidence, check every answer, retry what failed), which makes one call to a model backend; honest accounting runs under every path](docs/assets/architecture.svg)

## Results

In a [test of 12 small Django fixes](docs/CLAUDE-CODE-RESULTS.md#public-benchmark-checks), Claude Code working
on its own cost less per resolved issue than either helper setup. Each setup resolved 44 of 48 attempts.
[Saved results](bench/optimizer_lab/results/public-own-arm.json) · [What the estimate measures](results/savings/README.md)

To compare Carpool’s settings with your usual shared chat, run the [local randomized experiment](docs/guides/session-measurement.md#local-experiment).

## More

- [Session guide](docs/guides/session-measurement.md) · [Queue settings](docs/guides/session-measurement.md#queue-settings) · [Claude Code plugin](docs/guides/connections.md#claude-code-plugin)
- [Codex](docs/guides/connections.md#codex) · [Cursor](docs/guides/connections.md#cursor) · [Gemini CLI](docs/guides/connections.md#gemini-cli) · [Python](docs/guides/get-started.md#use-it-from-python) · [Proxy](docs/guides/SERVE.md)
- [All guides](docs/README.md) · [Results and limits](docs/CLAUDE-CODE-RESULTS.md) · [Contributing](CONTRIBUTING.md) · [MIT license](LICENSE)
