# Carpool for Claude Code

**See what a coding session cost. Run related tasks in one chat. Check each change.**

With Claude Code installed and signed in, start a session in your project with one command.

```bash
carpool code
```

Carpool keeps your model, effort and interactive tools. It requests shorter cache writes for active sessions, groups repeated labels in tests and searches, flags Python and JSON syntax errors during edits and reports local usage when you exit. Live work can change files and consume quota.

- **Queue related work** with `carpool code "add a parser test" "document the parser options"`.
- **Inspect an earlier session** with `carpool savings --latest`. Try `carpool savings --demo` for a synthetic example.

The estimate compares later tasks with **one fresh chat per task**. If you already work in one chat, you already get that reuse. A [local randomized experiment](docs/guides/session-measurement.md#local-experiment) tests what Carpool's settings add to that workflow.

[![PyPI version](https://img.shields.io/pypi/v/carpool-agents?label=PyPI&labelColor=202020&color=1840FF)](https://pypi.org/project/carpool-agents/)
[![CI](https://github.com/nmayp/carpool/actions/workflows/ci.yml/badge.svg)](https://github.com/nmayp/carpool/actions/workflows/ci.yml)
[![MIT license](https://img.shields.io/badge/license-MIT-1840FF?labelColor=202020)](LICENSE)

[Quick start](#start-here) · [30-second replay](docs/assets/claude-code-replay.mp4) · [Evidence and limits](#results) · [Compare settings](docs/guides/session-measurement.md#local-experiment) · [Python and other agents](#agent-compatibility) · [Docs](docs/README.md)

## start here

The standalone launcher needs Python 3.10+ and Claude Code. Build it once from a checkout with `python3 scripts/build_launcher.py`, which writes `dist/carpool.pyz`. Then run `python3 dist/carpool.pyz` from your project. It needs no package install, plugin, proxy or background service. The PyPI package (0.3.0) predates `carpool code`, `carpool install` and the plugin's benchmark, so install from this repository for those.

For a development checkout with [uv](https://docs.astral.sh/uv/), the offline demo needs no Claude Code account.

```bash
uv tool install .
carpool savings --demo
```

### See your own usage

```bash
carpool savings --latest
carpool savings --month
carpool savings --latest --html session.html
```

The report separates recorded tokens, requested settings and estimated savings. A short chat can have no reliable estimate. A negative number means the shared chat may have cost more. The estimate for plan usage uses inferred weights. It cannot tell you how much subscription quota remains.

### Run and check a queue

In a Python project with passing tests, try the following. Substitute the project's test command and your own tasks.

```bash
carpool code --check "python -m pytest -q" "add a parser edge case test" "document the parser options"
```

Claude Code gets edit permissions by default. Carpool runs your check before starting and after each task. A failure sends the command and the tail of its output back to Claude for one repair attempt. Use checks whose output is safe to send. Review the diff separately.

| Queued profile | Startup tools | Cache requested | Effort |
| --- | --- | --- | --- |
| `--profile safe` | Keep all | 5 minutes | Yours |
| `--profile balanced` | Trim four tools and shorten skill listings | 5 minutes | Yours |
| `--profile aggressive` | Same trim | 5 minutes | Low first, requires `--check` |

Use `--no-trim --long-cache` without a profile to leave both decisions to the client. Choose this when you need workflows, timers, review findings or the session list and expect long pauses. [Settings and limitations](docs/guides/session-measurement.md#the-5-minute-cache)

**Automatic settings.** The default queue keeps the full tool list when a prompt mentions workflows, timers or other trimmed capabilities. Explicit profiles use their fixed settings. The optional local experiment keeps its original two configurations. Use `--raw-output` when formatting matters. Syntax checks do not prove behavioral correctness.

**Idle time.** Only `--keepalive` opts into paid background resends in interactive mode. [Cache policy and privacy](docs/guides/session-measurement.md#the-interactive-chat) On the 5-minute cache, the plugin's keep-warm lever refreshes the cache just before it expires while the main thread waits on a long tool call, such as a test run or a helper agent. It makes at most 12 refreshes a call. Refreshing an idle chat was tested with a 30-minute pause and cost 17.5% more, so Carpool never does it: through a pause, the 1-hour cache is the cheaper one. [Test](results/keep-warm/README.md)

**Paid screening.** `--verify-usd USD` replaces normal work with a 32-session paired pilot. It uses synthetic file tasks, takes a list-price target and can overshoot by a final model call. It cannot certify savings or quality across real projects.

### Optional Claude Code integration

`carpool install` sets Carpool up for plain `claude` sessions, subagents included. It adds the MCP tools, the skill and the live token line. In Claude Code's own settings it adds:

- the hooks of `carpool code`: output grouping, the syntax check after edits, and the grouping hints;
- a hook at the end of each session that keeps the 5-minute prompt cache on for the next sessions only while recent pauses favour it.

`--trim` also applies the shorter startup tool list. Restart Claude Code afterwards. `carpool uninstall` removes exactly what was added, and `--minimal` installs only the MCP tools and skill. A cache setting of your own always wins. With the [plugin](docs/guides/connections.md#claude-code-plugin) enabled, its hooks and skill are not added twice; it brings slash commands including `/carpool:savings`. Without the plugin, the install adds `/carpool:status` on its own. In a cloud session, run the install from the environment's setup script, because the container's settings do not last.

```bash
claude plugin marketplace add nmayp/carpool
claude plugin install carpool@carpool
```

The marketplace serves the default branch, `main`. Until `claude-code-setup` is merged into it, `main` has an older plugin without the levers measured in the [paired tests](#claude-code-plugin-paired-tests); to try this branch's, start Claude Code with `--plugin-dir` set to a checkout of it.

In a cloud session (Claude Code on the web), plugins come from your claude.ai account: add the marketplace `nmayp/carpool` and the plugin at claude.ai/customize/plugins once, and new sessions start with it, with no setup script.

That is the whole setup for the plugin: on its first session it writes the plan itself, from your Claude Code history or, with none, the starting plan. Installed into a chat that is already running, it starts after `/reload-plugins` (no model tokens; the conversation is kept) and saves from that chat's next pause, so the cached chat is not paid for twice. From then on an update reaches every open chat on the machine by itself: when one chat loads a newer build, each other chat that runs the band reloads its plugins once, between turns, at no token cost. Over a remote connection (a cloud chat, Remote Control) Claude Code offers no `/reload-plugins`. There, new chats get the plugin from the environment's setup script (below), and a chat already open takes the band as a mod: ask it to load the plugin-authoring skill and run the three lines at the top of [scripts/session-band.sh](scripts/session-band.sh) (they clone this branch to `/opt/carpool` if it is not there, then run the script), and the band loads when that turn ends. Auto mode may ask you to allow that command, as the chat is loading code into itself: allow it yourself; a request from another chat is refused. Carpool's own copy in `/opt/carpool` follows its branch (`scripts/follow.sh`, at each chat's start and at most every 30 minutes), so new chats, saved containers and open chats all run the newest build. A checkout you work in is never fetched or moved. A chat with two copies of the band loaded shows only the newest, and a chat on a claude.ai plan keeps showing its plan's limits, never dollars, while the limits reload.

## how it works

![Where carpool sits: your agent or app sends tasks to the carpool policy (exact work as code, group the rest, trim the evidence, check every answer, retry what failed), which makes one call to a model backend; honest accounting runs under every path](docs/assets/architecture.svg)

When tasks can share a request, Carpool groups them, checks each answer against its source, and retries failures. To measure a coding session, compare two runs with the same starting revision, model, effort, cache conditions, and checks.

[Run the paired example](examples/session-comparison/README.md) · [Measure your own logs](docs/guides/session-measurement.md#measure-usage-and-quality)

## watch the demo

[Watch three Claude Code sessions in 30 seconds](docs/assets/claude-code-replay.mp4).
This walkthrough uses [published aggregate results from R80](results/savings/r80-opus-main-chats-v4.json).
It shows which fixes passed and how well the estimated range covered the fresh-chat comparison.
Reproduce the numbers offline with `python examples/claude_replay.py`. The plugin's paired tests recompute from their saved chats the same way, free: `python3 results/claude-code-full/analyze.py`, `python3 results/claude-code-concept/analyze.py` and `python3 results/claude-code-universal/analyze.py` check each frozen design's hash and every published figure.

The older terminal replay below shows one Click repair from the Anthropic SDK benchmark.

<div align="center">
  <a href="docs/assets/carpool-click-repair.mp4"><img src="docs/assets/carpool-click-repair.gif" alt="Saved Click parser repair with Claude Sonnet 5.5. The direct run used 36,366 input tokens across five model calls. The Carpool run used 18,397 across three calls. Both passed the same behavioral checks." width="820"></a>
  <br><sub><a href="docs/assets/carpool-click-repair.mp4">play the video (MP4)</a> · <a href="examples/click-repair/README.md">recorded Click repair</a> · <a href="examples/token-demo.md">offline walkthrough</a></sub>
</div>

## the theory behind carpool

Why grouping saves tokens, where retries eat into the savings, and how to check for quality regressions.

<a href="docs/paper/carpool-theory.pdf"><img src="docs/paper/carpool-theory-cover.png" alt="Theory paper first page, credited to nmayp and sam claude, with the two cover images" width="370"></a>

[Read the theory paper (PDF)](docs/paper/carpool-theory.pdf) · [Read the Markdown](docs/reference/PAPER.md)

## what it does

The Claude Code skill and MCP tools help you send less repeated work to the model. The same building blocks can also run through Python or the proxy. [Agent tools](docs/guides/connections.md#coding-agents) · [Python](docs/guides/EXTRACT.md) · [Proxy](docs/guides/SERVE.md)

<details>
<summary>tools at a glance</summary>

- **Make fewer calls.** Batching, deduplication, exact lookups, and compiled functions.
- **Send less context.** Caching, compression, prompt and history trimming, and focused file excerpts.
- **Try cheaper settings.** Provider batches, model and effort comparisons, and examples.
- **Check quality.** Paired replays, answer verification, retries, fallbacks, and rollout checks.

</details>

## agent compatibility

[Claude Code](docs/guides/connections.md#claude-code-quick-start) has a plugin and live status line. [Codex CLI](docs/guides/connections.md#codex) can use MCP tools and a [terminal summary](docs/guides/session-measurement.md#codex-cli-terminal-summary).

<details>
<summary>see all plugins and connections</summary>

- **Coding agents** (savings measured on Claude Code, plus one earlier Codex study). [Claude Code plugin](docs/guides/connections.md#claude-code-plugin) · [Claude Code MCP](docs/guides/connections.md#claude-code-mcp) · [Codex](docs/guides/connections.md#codex) · [Cursor](docs/guides/connections.md#cursor) · [Gemini CLI](docs/guides/connections.md#gemini-cli) · [OpenCode](docs/guides/connections.md#opencode) · [Windsurf, Cline, and Claude Desktop](docs/guides/connections.md#other-mcp-clients) · [Other chats and agents](docs/guides/connections.md#other-chats-and-agents)
- **Apps and gateways.** [Python](docs/guides/get-started.md#use-it-from-python) · [OpenAI-compatible proxy](docs/guides/SERVE.md) · [Anthropic Messages proxy](docs/guides/SERVE.md#cache-repeated-anthropic-system-prompts) · [LiteLLM SDK and proxy](docs/guides/GATEWAY.md)
- **Model backends.** [Signed-in Claude Code, Codex, and Gemini CLIs](docs/guides/connections.md#signed-in-clis) · [Anthropic API](docs/guides/connections.md#anthropic-api) · [Anthropic Batches](docs/guides/connections.md#anthropic-batches) · [OpenAI-compatible API](docs/guides/connections.md#openai-compatible-api) · [Gemini API](docs/guides/connections.md#gemini-api) · [Ollama](docs/guides/connections.md#ollama) · [Custom commands](docs/guides/connections.md#custom-commands)
- **Logs and extensions.** [OTLP, Langfuse, Helicone, and LangSmith imports](docs/guides/connections.md#import-usage-logs) · [Replay plugins](docs/guides/REPLAY.md#levers-are-plugins) · [LLMLingua](docs/guides/connections.md#llmlingua)
- **Session reports.** [Terminal and status line](docs/guides/session-measurement.md#show-carpool-in-your-terminal) · [Plugin and MCP clients](docs/guides/session-measurement.md#claude-code-plugin-and-mcp-clients) · [Codex App Server](docs/guides/session-measurement.md#codex-app-server-clients) · [VS Code status bar](docs/guides/session-measurement.md#vs-code-status-bar)

</details>

## results

### Claude Code plugin: paired tests

Fresh Claude Code cloud chats in pairs, the same task and model (Sonnet 5.6) in both, each graded by hidden tests. In the full run, the new projects and the long chains, one chat had Carpool's levers and one had none. In the lean-setup rows a lean setup is emulated: the baseline chat runs only `startup-audit` and `startup-text`, which keep the test setup's unused connector tools behind tool search and shorten its unused skill descriptions, and the other chat has every lever. Each design was frozen before its first chat.

| test | chats | saving at list price (one-sided 95% lower bound) | baseline passes lost |
| --- | ---: | --- | --- |
| [Full run](results/claude-code-full/README.md): 155 short projects, on a setup with many unused connectors | 310 | **46.9%** (46.4%); queued 46.6%, interactive 47.2% | 0 of 154 |
| [New projects](results/claude-code-concept/README.md): 6 exercises no earlier test used (v8) | 12 | **38.9%** (33.4%); queued 34.2%, interactive 42.4% | 0 of 6 |
| [Long chains](results/claude-code-universal/README.md), five exercises a chat, same setup (v5) | 20 | **35.6%** (31.4%) | 0 of 50 |
| Lean setup, every lever, 1-hour cache writes (v5) | 40 | 1.4% (−5.5%) long, 4.4% (2.5%) short | 0 of 60 |
| Lean setup, every lever, 5-minute cache writes as `carpool code` sets them (v6) | 40 | **23.2%** (16.4%) long, **25.3%** (22.4%) short | 0 of 59 |

- Over the 153 distinct projects of the full run and v8, none lost, the lost-pass rate is at most 1.94% (1.96% over the 151 new to the arm choice), under the 2% goal.
- No money was charged: the chats ran on a subscription. Plan quota was not read from the account; estimated from the tokens it is 47.5% for the full run.
- On a lean setup the saving comes from the 5-minute cache, which costs more in pauses of 5 to 60 minutes. Carpool turns it off where your history shows such pauses, and then a lean setup saves 1.4% to 4.4% (v5, above).
- One model, and public exercises that are likely in its training data. Independent reproduction is pending until someone unaffiliated runs it.
- Check every figure on the six plugin result pages for free, in seconds, with Python 3.9 or later and nothing to install, from a clone of this branch (`git clone -b claude-code-setup https://github.com/nmayp/carpool`; plain `main` once it is merged): `python3 results/claude-code-full/analyze.py`, `python3 results/claude-code-concept/analyze.py`, `python3 results/claude-code-universal/analyze.py`, `python3 results/keep-warm/analyze.py`, `python3 results/plan-meter/fit.py` and, for the band's range, `python3 results/band-range/analyze.py`. Each checks its frozen design's hash and exits 1 if any figure written in digits on its page, or any copy of its main figures on this front page, differs from what it recomputes; numbers written in words are not checked. The plan-meter range also has a slower check, `python3 results/plan-meter/one_change.py`, three to five minutes. A figure on its page that it does not recompute must be named in the check as an input (a price, a design choice, another test's result) or as unchecked, and each unchecked one is printed with the reason. Figures on this page from other tests, such as the tables below, come from the result files they link; these six checks do not cover them. Each hash but v8's was first committed with or after its results, so git cannot show that the design came first; v8's design was pushed before its first chat. The full run, new-projects, universality and keep-warm pages give the command to run their chats again (it spends plan quota or money and asks first); the band-range and plan-meter pages say what a new run needs. The pilot, clear-cold and startup-text pages keep no chats, so their figures cannot be checked from the repository.

### What is known about the defaults

| Change | Evidence | Where it can fail |
| --- | --- | --- |
| [Startup trim](results/savings/r62-startup-trim.json) | 19.8% lower list cost per resolved issue in a 72-session experiment on 12 SWE-bench issues. The 90% range was 9.4% to 32.5%. | That run also asked for short replies, which the shipped trim does not do, so part of the 19.8% may not carry over. Tasks that use a removed tool may suffer. |
| [Shorter writes](results/savings/r59-cache-5m.json) | Repriced, not measured: seven one-task logs priced at 5m cost 21–26% less with identical cache hits. Repricing paired runs of four tasks in one chat ([R63](results/claude_dev/README.md)) gave 18.6% overall within each arm, but only 5–7% for each task after the first; arm against arm, repriced, it was 13.6% (lower bound 3.4%), and measured with both arms on 5-minute writes the Carpool arm cost 6.6% more. | Long pauses can force new writes (+7.5% with one 400-second pause in R63). API-key sessions already use 5m, so they save nothing here. |
| [Grouping estimate](results/savings/README.md) | The nominal 90% API range covered 14 of 16 held-out helper chats and 3 of 3 additional main chats. | The main-chat sample is small. A hard first task or dependent follow-ups can inflate the estimate. |
| [Idle resends](results/savings/r68-keepalive.json) | Part of the cache survived one 70-minute break. The registered check failed. | Resends cost money and there was no control session. |
| [Keep-warm](results/keep-warm/README.md) | Every lever with 5-minute writes and idle refreshes lost a paired test: 10 lean pairs with a 30-minute pause came out 17.5% dearer (lower bound -25.7%), with 0 of 30 exercises lost. The refreshes were $0.15 of the $0.66 gap; the rest came from the cache running out in the pause. The idle refreshes were removed. What is left refreshes during long tool calls. | The tool-call saving is replayed, not measured. |

Which setup turns on which of these: [Claude Code levers by setup](docs/reference/CLAUDE-CODE-LEVERS.md).

### One plan from your own history

`carpool plan` reads every source of calls you have: Claude Code transcripts with their subagents, and usage, proxy or trace logs. It labels the work by shape (conversation, queue, fan-out, lookup, record pipeline) and shows each shape's share of your spend. Then it replays every lever that applies to each shape on your own calls, offline and free, and prints one plan per project:

- levers that cannot change answers are turned on when the replay shows a saving;
- levers that can change answers go on trial;
- plain Claude Code stays the fallback.

`carpool plan --apply` (also run by `carpool install`) delivers the plan. `carpool code` sessions get the project's plan, and `carpool install` sessions get the all-projects plan. A random 10% of sessions (50% while a trial runs) stay plain, so the saving and the check pass rate are measured, not assumed. A trial lever is kept only after the pass rate of sessions that ran tests is certified within 2 points of plain. With a 2-point margin that takes about 135 such sessions per arm. The rollout guard and drift check turn a plan off when its pass rate drops. `carpool plan --status` shows both arms. `carpool code TASKS` follows a separate queue plan, decided from queued runs only. `--keepalive` and the start-up audit are levers of the same plan. `carpool startup` and `carpool plan --detail` (also `carpool session simulate`) show the start-up block and every replayed variant in more detail.

When Claude Code 2.1.287 or later runs with a screen that draws plugins (the terminal, the desktop app, VS Code or the mobile app), the plugin draws a band above the prompt. A cloud chat shows it only while such an app has the chat open and asks it to draw: where none does, the band still counts but nothing shows. claude.ai in a web browser does not draw plugins, so a chat watched only there never shows the band; open the same chat in the desktop or phone app to see it. The band's trace (`~/.carpool/band-trace.json`) says whether an app asked it to draw (`room` and `view` stay empty until one does). The band: `C: CARPOOL` with what the bars count (`This Chat's Part Of Your 5-Hour Limit`), a thin bar for it without Carpool (sky blue, #7db4ff) and one with it (Carpool's blue, #1840ff), each with its figure, the saving on the header line (`Would Save 10.8%`), its 90% range beside the figure it moves, rounded up (`≈0.88% ± 0.06 (90% Range)`), two small braille cars in Carpool's blue where there is room, on a plan a second pair under it, `Your 5-Hour Limit In The App, All Chats` (with Carpool the limit's own reading, as the app shows it; without Carpool that reading plus what Carpool saved in this chat, never this chat's saving spread over the other chats, its range widened by one step of the limit's reading over the points it moved; both pairs drawn on the limit's own 0 to 100% scale), a note leading into that pair, and one under it that the chats without Carpool make its saving smaller that the app's 5-hour figure counts every chat on your account. On a claude.ai plan the figure is this chat's share of your 5-hour limit (until the limit moves, the bars keep the saving's proportion and read `Counting`); with no plan limits it is this chat's cost in API dollars. Before the chat's first request the saving is what the replay on your past chats expects (`Expected To Save 19.0%`, the bar `80% ± 10% (90% Range)`). The second currency and every lever are in `/carpool:status --levers` and `carpool savings`. Every word is bold and capitalized in the theme's own text colour, with no background; blue marks only the colon, the bars and the cars. The apps get no Hide button, since they draw every button in their own accent colour. When the band has fewer rows (the prompt grows as you type), the cars go first, then the app's pair, then the note; the saving and the bars stay, and a reading with no limits keeps the last ones, so the band does not switch to dollars. `~/.carpool/band-trace.json` shows what the band last counted, and `~/.carpool/band-trace-log.jsonl` its last 40 events (no paths, prompts or ids). `/carpool-band demo` shows invented figures. The saving is counted on the chat's own requests: for each request to Claude, what it used as the API counted it, and what the text Carpool took out (trim's tools and cut skill descriptions, the MCP tools the start-up audit keeps behind ToolSearch until one is searched for: only those a server asks Claude Code to always load, as it already defers the rest, and in auto or off mode loads them all whatever a hook answers; on real requests 10 such tools took 5,087 tokens where Claude Code's estimate, which the band uses, said 5,223) would have added: the tool definitions read from the cache at the price of a read (written where the request read nothing), and the cut skill text, which sits in the chat's first message, written on the chat's first request and read once the cache reaches past it. The one assumption is that Claude would have made the same requests without Carpool. Every saving comes with its range: over every weight pair the plan-meter readings fit (a cache read 0.02 to 0.04, an output token 3 to 5) and over the size of the text taken out, to within 10%, widened by 2 points for Claude doing slightly different work from one run to the next. Checked on 10 fresh bug-fix tasks run with and without Carpool (Sonnet, claude -p, hidden tests, design frozen before the runs, with the weights of the time): 9 of 10 real savings fell inside the range, and over all 10 the box predicted 9.5% where the real saving was 10.0% ([band-range](results/band-range/README.md); `python3 results/band-range/analyze.py` checks it). The one miss was a task where Claude took an extra step without Carpool. That size was measured on real requests: the same message with and without trim differed by 6,383 tokens, 2.97 characters a token, where an estimate at 4 a token had counted a quarter too few. The control arm shows what Carpool would have saved, counted the same way. On a claude.ai plan it is counted the way the plan counts (input and 5-minute cache writes 1, a 1-hour cache write 1.86, a cache read 0.03, an output token 4; the range spans a 1-hour write from 0.57 to 2.29, which the plan-meter readings fit if the use they did not log changed its rate once, and nine pairs of read and output weights fit on earlier rounds, a read from 0.02 to 0.04 and an output from 3 to 5, which the readings do not pin: [plan-meter](results/plan-meter/README.md), `results/savings/README.md`), and a row per limit shows this chat's share of it once the limit moves (Claude Code reads it to 0.1 point; the account-wide total, so other chats running at the same time count in). Each limit also has a line with the account's own reading, every chat counted, as claude.ai's usage page shows it. Before the first request it shows the replay on your past chats. With no plan limits they show dollars at list price. Each row ends with what Carpool saved. Hide closes it and `/carpool-band` shows or hides it again. Where no screen is attached, `/carpool:status` shows, in bold, what this session cost with Carpool and what it would have cost without, and the saving always comes with its 90% range. That range is measured once each arm has 10 sessions, and replayed on your own past chats until then. `/carpool:status --levers` adds every lever, each with its own share of your spend, range and reason, in four groups: applied here; not applied here (a lever this session's start could not carry, one Claude Code has no setting for, and the start-up the app running Claude Code adds beyond Claude Code's own block, which the start-up audit and your connector settings shrink); off, because on your work it costs more or saves almost nothing; and not measured on your history. A session the plan did not reach (started without `carpool code`, for a lever only the launcher applies: settings such as the shorter tool list and the cache reach both arms alike) shows the same cost on both lines, and its outcome is not logged as either arm. The plugin's mod answers the command directly, with no model turn; where the mod does not load, it falls back to `carpool plan --now`, at list price.

The plugin's mod also applies two levers itself, in any Claude Code session, including one the Claude app started, and in the plan's policy arm only. Trim leaves out four rarely used tools and cuts skill descriptions to 150 characters. The start-up audit moves every MCP tool your last 30 days never called behind ToolSearch, where it can still be found and used. On trial, the start-up text cut shortens what the app sends for connectors and skills your history never used: their notes left out, their tool names one line a server, their skill descriptions cut to 60 characters; in one container's replay of its own 17 past chats, only one of which carried such text, it took the replayed saving from 19.0% to 24.1%. Those chats are private, so that figure cannot be checked from this repository; the paired tests below measure it only together with other levers. `carpool plan --apply` records which tools, servers and skills your history used. A session in the other arm measures what the deferral would move, so the next `carpool plan --apply` can replay it. The levers go out before a session's first request. A session that began before the plugin loaded gets them only once its prompt cache has expired, so a warm cache is never broken. Only a session that had them from its start counts as plan-arm evidence. The plugin cannot drop old thinking: your logs keep no thinking text to size it by, so no replay can decide it.

A cloud container starts with no history, so `carpool plan --apply` there finds nothing to replay. `carpool plan --start` writes a starting plan in its place: trim and the start-up deferral for every project, with the same 10% kept plain. With no history, every MCP tool moves behind ToolSearch. `--estimate SAVING,LOW,HIGH` carries a saving replayed on another machine, which `/carpool:status` shows until both arms have measured sessions. An existing plan is left as it is. To have Carpool in every cloud session, add the repository to the environment and put this line in its setup script. The steps themselves live in [scripts/cloud-setup.sh](scripts/cloud-setup.sh), so a change to them never needs the environment edited again:

```bash
if [ -d carpool ]; then bash carpool/scripts/cloud-setup.sh; fi
```

It installs the package from the checkout, loads the plugin from the checkout (`--plugin-dir`) and writes the starting plan.

For every cloud session of an environment, whatever repositories it has, clone Carpool's own copy to `/opt/carpool` instead. That copy then follows its branch (`scripts/follow.sh`):

```bash
ref=claude-code-setup
git ls-remote --exit-code --heads https://github.com/nmayp/carpool "$ref" >/dev/null 2>&1 || ref=main
dir="${CARPOOL_DIR:-/opt/carpool}"
if [ ! -d "$dir/.git" ]; then git clone -q --depth 1 -b "$ref" https://github.com/nmayp/carpool "$dir" || echo "carpool setup: clone failed"; fi
# this copy follows its branch from then on (scripts/follow.sh), also in a container restored from a saved setup
if [ -d "$dir/.git" ] && [ ! -f "$dir/.carpool-follow" ]; then echo "$ref" > "$dir/.carpool-follow"; fi
if [ -f "$dir/scripts/cloud-setup.sh" ]; then bash "$dir/scripts/cloud-setup.sh"; fi
exit 0
```

Claude Code on the web saves the container a setup script made and starts later sessions from it, so a copy cloned there can be older than its branch: following its branch is what brings those sessions the newest build. In an environment whose sessions sometimes carry the repository and sometimes not, use both, in place of the one-line version:

```bash
if [ -d carpool ]; then bash carpool/scripts/cloud-setup.sh
else
  ref=claude-code-setup dir=/opt/carpool
  git ls-remote --exit-code --heads https://github.com/nmayp/carpool "$ref" >/dev/null 2>&1 || ref=main
  [ -d "$dir/.git" ] || git clone -q --depth 1 -b "$ref" https://github.com/nmayp/carpool "$dir"
  [ ! -d "$dir/.git" ] || [ -f "$dir/.carpool-follow" ] || echo "$ref" > "$dir/.carpool-follow"
  [ ! -f "$dir/scripts/cloud-setup.sh" ] || bash "$dir/scripts/cloud-setup.sh"
fi
```

A session reopened after its container was reclaimed gets a new container, and the setup script runs again, so a chat left idle has the band when you come back to it.

`--minimal` leaves the cache setting alone, since a container with no history cannot tell whether the 5-minute cache pays. `--plugin-dir` loads the plugin from the checkout itself and watches it. A container restored from a saved setup moves its checkout to the newest commit only after Claude Code has started, and the watch then reloads the mod, so every session runs the branch's current code. The container's `~/.carpool` is wiped with it, so the plan and both arms' records start again in each cloud session.

On this repository's own cloud session (one long chat and 15 subagents, $87 at list price): 72% conversation, 28% fan-out, 0.2% lookup. The plan was startup trim only, at 1.9% replayed. The 5-minute cache cost 8.5% more, because the chat's pauses outlast five minutes. Merging the subagents into one helper cost more too, because each task then carried all the earlier ones.

These results use different comparisons. Adding the percentages would double count some effects. For these plan levers, overall savings and unchanged quality across task families remain open questions. The plugin's start-up levers were measured that way in the [paired tests](#claude-code-plugin-paired-tests) above. [Results board](docs/BOARD.md)

### public benchmark checks

**One subagent per fix cost 3.3× as much as Claude Code doing the fixes itself.**
<br>**One helper given every task cost 1.5×. Measured on 12 public SWE-bench Verified issues, with the same fixes resolved.**

<img src="docs/assets/helper-v2-cost.svg" alt="Bar chart of cost per resolved issue on 12 SWE-bench Verified issues. Claude Code on its own, no helpers: $0.0435. Carpool helper with every task at launch: $0.0654, 1.5 times as much. Carpool helper with tasks sent one at a time: $0.1267, 2.9 times. One subagent per issue: $0.1443, 3.3 times. 44 of 48 issues resolved in every arm." width="820">

Measured with Claude Code 2.1.341 and Claude Opus 5.5: 8 sessions per arm, six small Django issues per session, every fix graded with the issue's tests, every call counted at list price with cache reads. Doing the issues in the main conversation was the cheapest option, so hand work to helpers when you have a reason to, such as long or parallel work or keeping your own context small. `/carpool:helper` is the cheapest way we found to delegate: one helper given every task cost 54.7% less than one subagent per issue, and still 50.2% more than not delegating. [What was measured and what was not](#public-benchmark-checks) · [Reproduce it for about $11](docs/guides/reproduce-public-test.md)

We ran real Claude Code sessions (`claude -p`, Claude Code 2.1.341, Claude Opus 5.5) on public [SWE-bench Verified](https://huggingface.co/datasets/princeton-nlp/SWE-bench_Verified) issues and graded every fix with the issue's official tests. Each session got six issues of one project. Costs count every call of the session, its helpers included, at list price with cache reads.

**Delegating, and not delegating.** One arm let Claude Code fix the issues itself: no plugin and no request for helpers. In another the prompt asked for one subagent per issue. In the third the same prompt went to `/carpool:helper`, which gives all six issues to one low-effort helper in a single launch. The 12 issues were picked by a fixed rule and were not used to design the command: Django 3.0 issues 7–12 and the first six Django 3.1 issues rated "<15 min fix". Each arm had 8 sessions.

| | On its own | One subagent per issue | `/carpool:helper` |
| --- | ---: | ---: | ---: |
| Issues resolved | 44/48 | 44/48 | 44/48 |
| Cost per resolved issue, at list price | $0.0435 | $0.1443 | $0.0654 |
| Against on its own | 1.0× | 3.3× | 1.5× |
| Helpers launched per session | 0 | 6 | 1 |

Against one subagent per issue, cost per resolved issue was **54.7% lower** with `/carpool:helper` (10th–90th percentile: 51.8% to 57.6%), with the same issues resolved. That passes the gate we set before the run. But against Claude Code doing the issues itself it was **50.2% higher** (41.8% to 59.2%). We first published only the first comparison; the third arm was added after it, with its hypothesis written down before any session ran, and its sessions ran about 1.5 hours after the others, not at the same time. The one issue no session fixed (Django 11820) failed in every arm alike. These are small fixes: delegating may pay off on long or parallel work, which this does not test. [Results](bench/optimizer_lab/results/public-own-arm.json) · [Helper test alone](bench/optimizer_lab/results/public-helper-v2.json) · [Experiment record](bench/optimizer_lab/DIARY.md)

The first version of the command sent the issues to the helper one at a time. Against one subagent per issue it saved 22.5% on the six SymPy 1.5 and six Django 3.0 issues we used to find the problem, and 12.2% on the 12 issues above, both below the gate. Each message cost the main conversation a round trip, so the main conversation made about twice as many calls as without the plugin. [First version's results](bench/optimizer_lab/results/public-helper-schedule.json)

**The plugin alone, with no request for helpers.** On those first 12 issues, with the same prompt in both arms, no session launched a helper with or without the plugin. Claude Code fixed all six issues in its main conversation, so the plugin had nothing to replace.

| | Without the plugin | With the plugin |
| --- | ---: | ---: |
| Issues resolved | 40/48 | 40/48 |
| Cost per resolved issue, at list price | $0.0527 | $0.0525 |
| Helpers launched | 0 | 0 |

Cost was 0.3% lower with the plugin (10th–90th percentile: 13.9% higher to 13.6% lower). In a pilot, adding "You may use subagents if that helps" did not change that. So in this test, run on 2026-12-10, the plugin changed nothing unless helpers were in play. Its start-up levers were first tested later, from 2026-12-22, in the [paired tests](#claude-code-plugin-paired-tests) above. When helpers are in play, the 54.7% above is a saving against one helper per task, not against doing the tasks yourself. Grading used venvs, not the official Docker harness. In those venvs, the official fixes resolve all 24 issues and an empty change resolves none. [Results](bench/optimizer_lab/results/public-plugin-test.json)

### live Claude Code subagent tests

These are paired research runs on a Claude Code subscription. Every row compares ways of handing tasks to helpers; none includes Claude Code doing the tasks itself, which the public check above found cheaper on small fixes. **Estimated cost** prices every token, including cache reads. **Uncached + output** counts new input, cache writes, and output tokens. Both columns are per accepted task.

| What changed | Estimated cost | Uncached + output | Accepted | Evidence |
| --- | ---: | ---: | --- | --- |
| Implementation · six tasks per low-effort helper vs one per default-effort helper | **35.7% lower** | 60.4% fewer | 24/24 each | [Shared-helper runs](bench/optimizer_lab/results/seq-sessions-implement.json) |
| Implementation · six tasks per default-effort helper vs one per default-effort helper | 23.5% lower | 40.6% fewer | 24/24 each | [Batching alone](bench/optimizer_lab/results/seq-sessions-implement.json) |
| Implementation · low vs default effort with six tasks per helper in both arms | 15.9% lower | 33.3% fewer | 24/24 each | [Effort within a batch](bench/optimizer_lab/results/seq-sessions-implement.json) |
| Large bug fixes · low vs default effort with one task per helper | 17.9% lower | 35.8% fewer | 24/24 each | [One-task bug fixes](bench/optimizer_lab/results/one-task-sessions.json) |
| Implementation · low vs default effort with one task per helper | 1.4% lower | 13.1% fewer | 24/24 each | [One-task implementation](bench/optimizer_lab/results/one-task-implement.json) |

We tested six authored tasks per family, with four repetitions per task and zero observed paired regressions in these comparisons. The shared-helper runs used warm launches. The one-task baselines came from earlier runs on the same fixtures, and the cold primers were reported separately. The **35.7%** estimate has a **31.2%** one-sided 90% lower bound. These figures count the helpers' tokens only, not the session that sent them their tasks. The public check above counts every call.

The figures use Claude Opus 5.5's list prices relative to new input: 1.25× for cache writes, 0.05× for cache reads, and 5× for output ([pricing](https://platform.claude.com/docs/en/about-claude/pricing)). At the 0.1× read price most other models have, the shared-helper saving would be 28.6% (lower bound 23.7%) and low effort alone would raise the one-task implementation cost by 5.6%. The one-task estimates price combined new input and writes at the write rate because the saved reports combine those counts. Every live run used Claude Code 2.1.340 with Claude Opus 5.5, as recorded in the saved session logs. [Scorecard for every live test](bench/optimizer_lab/results/claude-code-scorecard.json) · [Price-weighted calculations](bench/optimizer_lab/results/price-weighted.json) · [Experiment record](bench/optimizer_lab/DIARY.md)

These fixture tests measured the first version of the shared-helper schedule, which sends tasks one at a time. The skill and `/carpool:helper` now give the helper every task at launch, which is what the public check above measured. [Research protocol](bench/optimizer_lab/PROTOCOL.md)

<details>
<summary>earlier live pilots and repeat controls</summary>

| Test | Result | Evidence |
| --- | --- | --- |
| First one-helper-per-task pilot | Paused after 6 of 48 planned runs. Starting a helper could write about 65,000 tokens of fixed context. | [Initial pilot](bench/optimizer_lab/DIARY.md#initial-pilot) |
| Six large fixes in one helper · early low-effort pilot | 6/6 in both arms. Including setup, 29.5% fewer uncached + output tokens and 18.8% lower estimated cost. One session per arm. | [Sequential pilot](bench/optimizer_lab/results/live-effort-seq.json) |
| Low effort vs default and a default repeat | 6/6 in each arm for both families. With comparable warm setup, uncached + output fell 16.8% on large fixes and 32.0% on implementation, but estimated cost fell only 1.6% on large fixes and 21.3% on implementation. Default repeats differed by 0.8% and 1.8%. | [Large fixes](bench/optimizer_lab/results/live-effort-confirm-bugfix_large.json) · [Implementation](bench/optimizer_lab/results/live-effort-confirm-implement.json) · [Warm-cache adjustment](bench/optimizer_lab/DIARY.md#warm-cache-adjustment) |
| Reuse an identical launch across helpers | All three warmed launches recorded zero writes. Low used 24.2% fewer uncached + output tokens and cost an estimated 7.3% less, and a default repeat used 26.0% more tokens than the first default. The pilot missed the noise gate. | [Launch control](bench/optimizer_lab/results/setup-live.json) |
| Six large fixes per warm helper | The first attempt hit the usage limit. The rerun covered the first task in eight sessions and part of the second. The planned six-task comparison is incomplete. | [Stopped batching trial](bench/optimizer_lab/DIARY.md#stopped-batching-trial) |

With one session per arm, these pilots have no confidence bound. Their estimated cost adds the setup write at 1.25× and leaves out setup cache reads, which were not saved. [Per-pilot scorecard](bench/optimizer_lab/results/claude-code-scorecard.json)

</details>

<details>
<summary>installed plugin checks and lean Claude Code baselines</summary>

These earlier runs did not record the Claude Code version or model. Their write-up names Claude Sonnet 5.5 as the default model at the time. [Setup and limits](docs/RESULTS.md)

- **Ticket triage and counting:** both arms got all 20 tickets and the counts right. The warm runs gave no measurable cost improvement when Claude Code already handled the work in one pass. [Plugin trial](results/e2e-tickets-claude-code.json)
- **Fan-out and hook controls:** all large-module runs found 10/10 bugs. Controls without a hook fanned out in 6 of 8 runs. Runs with any hook, including a no-op, fanned out in 1 of 14. The small sample and no-op result leave the cause open. [Fan-out trial](docs/RESULTS.md#8-does-the-fan-out-hook-change-what-an-agent-does) · [No-op control](results/e2e-noophook-large-claude-code.json)
- **Lean one-call-per-item baseline:** the first grouped runs cost about 83% less per accepted answer on 24 short ops tasks and 78% less on 48 SQuAD questions. Strict checks passed 24/24 in both ops arms and went from 42/48 to 46/48 on SQuAD, with zero paired regressions. These are explicit per-item fan-out workloads with tools disabled in the baseline. [Ops runs](results/ops24-claude-lean.json) · [SQuAD runs](results/squad48-holdout-claude-lean.json) · [Comparison method](docs/RESULTS.md#11-against-a-fair-baseline-one-lean-call-per-task)
- **Already-cached Claude Code reviews:** both reviews passed their answer checks. Carpool preserved all eight cache-marked requests, which recorded 51,569 cache-read input tokens. [Cache checks](results/dev-workflows/existing-cache.json)

</details>

<details>
<summary>offline experiments, public trace estimates, and SDK runs</summary>

The optimizer lab also includes local-model checks, simulations, public trace replays, and incomplete trials. The trace and local-model values estimate or test mechanisms under their own conditions. [Lab results and fixture checks](bench/optimizer_lab/RESULTS.md) · [Experiment record](bench/optimizer_lab/DIARY.md) · [Saved trial data](bench/optimizer_lab/results/) · [Automated tests](tests/)

The separate Anthropic SDK benchmark used list-price cost per completed task.

| Workload | Result | Evidence |
| --- | --- | --- |
| Developer tasks with a cold cache · Sonnet 5.5 | 36.1% lower cost per completed task, 32/32 completed in both runs | [Saved comparison](results/dev-workflows/sonnet-conversation-cache.json) |
| Developer tasks with a cold cache · Haiku 5.5 | 23.3% lower cost per completed task, 31/32 completed in both runs | [Saved comparison](results/dev-workflows/haiku-conversation-cache.json) |
| SDK clients that already cache | 220 requests passed through with zero rewrites | [Saved cache checks](results/dev-workflows/existing-cache.json) |

[SDK benchmark methods](docs/guides/DEV-TRAFFIC.md) · [Earlier benchmarks](docs/RESULTS.md) · [Full results index](results/README.md)

</details>

### how much one session saved

`carpool savings LOG` reads one Claude Code transcript and estimates what doing its tasks in one conversation saved against one fresh conversation per task, with a 90% range, in API dollars and in plan usage. Nothing runs again: the fresh-chat cost is computed from the log, including the extra calls a fresh chat spends looking around the code, read from the session's own first task. Only the range's width is learned, from 63 paired sessions. In a registered check on 16 sessions no meter had used, the range held in 14 of 16 for dollars (±6.2 points, mean saving 56.7%) and 15 of 16 for plan usage (±9.6). Those were Claude Sonnet 5.5 helpers doing small bug fixes, and the plan weights were fit after the fact. One miss overstated the saving: its first task was just harder than the rest, and the output warns when a log looks like that. On 3 new main chats (Claude Opus 5.5, made by `carpool code`) it held in 3 of 3 in a live check, but wider: about ±18 points. The meter before this one failed its checks: an earlier pass (R77) turned out to be a scoring error, and on main chats it held in 1 of 4 and then 1 of 3. It is not a saving against doing the tasks yourself, which the public check above found cheaper. [What was tested and what failed](results/savings/README.md)

`carpool code` prints a report at the end. `carpool savings` shows the last run again. `/carpool:savings` reads the newest project log and the MCP tool `carpool_savings` exposes the same report to an MCP client. Those are main conversations, usually on Claude Opus 5.5, where the range held in its live check but is wider (above); the output says so. In a chat you type into, each message counts as a task (short replies like "ok go" join the one before). The saving is against one new chat per task; if you already type every task into one chat, you already get it.

## how to check that the savings are actually going through and that the savings meter is working correctly

Five checks, cheapest first. Paste each prompt into Claude Code, in the project you use Carpool in. The first four cost nothing beyond the chat you are in; the fifth makes two tiny real requests.

**1. Is Carpool on in this chat?** Type `/carpool:status --levers` yourself (it answers without a model turn), then paste:

```text
Look at the /carpool:status --levers output above. In plain words: is this chat in the Carpool arm or the plain arm, which levers are applied here, and why is each other lever not applied? If it says the plan did not reach this chat, tell me what to run to fix it.
```

**2. Did the levers really reach the request?**

```text
Find this chat's session id (the newest .jsonl under ~/.claude/projects for this folder) and run: python3 -I -m carpool.holdout_arm SESSION_ID "$PWD". From its JSON tell me: the arm, the levers, which tools trim leaves out, and which MCP tools stay loaded (deliver.defer.keep). Then check that the tools trim leaves out are not in your own tool list in this chat, and that the MCP tools not in the keep list are deferred behind ToolSearch, not loaded. Say yes or no for each.
```

**3. Does the meter count the same as the plan?** Wait until the band shows a row per limit, then paste:

```text
Run /carpool:status and read me the 5-hour and weekly percentages it says this chat used, and the account-wide readings. I will compare the account-wide ones with the usage page on claude.ai (Settings, Usage). They should match to within a point; this chat's share can only be lower, as other chats count in the account-wide one.
```

Then open claude.ai's usage page and compare. A gap of more than a point means the meter is wrong: open an issue with both numbers.

**4. Is the saving measured or only replayed?**

```text
Run carpool plan --status and tell me, for the Carpool and plain arms: how many sessions each has, the cost per session, the test pass rate, and whether the saving is measured yet (it needs 10 sessions per arm) or still replayed from my past chats. Also run carpool plan and tell me the replayed saving and its range.
```

The band's saving should sit inside the replayed range; once both arms have 10 sessions, the measured saving takes over.

**5. One real side-by-side check (two tiny requests).**

```text
Make two new session ids, one in each arm: loop python3 -I -c "import uuid; from carpool.holdout_arm import arm; s=str(uuid.uuid4()); print(s, arm(s, '$PWD'))" until you have one 'policy' and one 'control'. Run claude -p "say ok" --session-id ID --output-format json once with each, from this folder. For each, add input_tokens + cache_read_input_tokens + cache_creation_input_tokens from usage. Tell me the difference, and compare it with what python3 -I -m carpool.holdout_arm reports Carpool takes out (trim plus the deferred MCP tools). They should agree to within about 10%.
```

In our check, with a stand-in server of 10 always-load tools, they agreed to 3%: 5,087 tokens measured against 5,223 estimated, plus 6,383 for trim. The two requests cost $0.23 at list price; on a plan they use a small share of the 5-hour limit.

## docs

[All guides and repo map](docs/README.md) · [Benchmark suite and datasets](docs/reference/BENCHMARKS.md) · [Changelog](CHANGELOG.md)

## contributing

Tried Carpool? [Open an issue](https://github.com/nmayp/carpool/issues/new/choose) with your client, the task, and which checks passed.

[Contributing guide](CONTRIBUTING.md) · [MIT license](LICENSE)
