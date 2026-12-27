# Claude Code results and limits

[Back to the walkthrough](guides/overview.md#video-walkthrough) · [Session measurement](guides/session-measurement.md)

## What is known about the defaults

| Change | Evidence | Where it can fail |
| --- | --- | --- |
| [Startup trim](../results/savings/r62-startup-trim.json) | 19.8% lower list cost per resolved issue in a 72-session experiment on 12 SWE-bench issues. The 90% range was 9.4% to 32.5%. | That run also asked for short replies, which the shipped trim does not do, so part of the 19.8% may not carry over. Tasks that use a removed tool may suffer. |
| [Shorter writes](../results/savings/r59-cache-5m.json) | Repriced, not measured: seven one-task logs priced at 5m cost 21–26% less with identical cache hits. Repricing paired runs of four tasks in one chat ([R63](../results/claude_dev/README.md)) gave 18.6% overall within each arm, but only 5–7% for each task after the first; arm against arm, repriced, it was 13.6% (lower bound 3.4%), and measured with both arms on 5-minute writes the Junyir arm cost 6.6% more. | Long pauses can force new writes (+7.5% with one 400-second pause in R63). API-key sessions already use 5m, so they save nothing here. |
| [Grouping estimate](../results/savings/README.md) | The nominal 90% API range covered 14 of 16 held-out helper chats and 3 of 3 additional main chats. | The main-chat sample is small. A hard first task or dependent follow-ups can inflate the estimate. |
| [Idle resends](../results/savings/r68-keepalive.json) | Part of the cache survived one 70-minute break. The registered check failed. | Resends cost money and there was no control session. |
| [Keep-warm](../results/keep-warm/README.md) | Every lever with 5-minute writes and idle refreshes lost a paired test: 10 lean pairs with a 30-minute pause came out 17.5% dearer (lower bound -25.7%), with 0 of 30 exercises lost. The refreshes were $0.15 of the $0.66 gap; the rest came from the cache running out in the pause. The idle refreshes were removed, and later the tool-call refreshes, which were only replayed. | No arm had 5-minute writes without refreshes, so the test cannot split the loss further. |

These results use different comparisons. Adding the percentages would double count some effects. Overall savings and unchanged quality across task families remain open questions. [Results board](BOARD.md)

## Public benchmark checks

[The short version of this test](guides/claude-code-subagent-cost.md)

**One subagent per fix cost 3.3× as much as Claude Code doing the fixes itself.**
<br>**One helper given every task cost 1.5×. Measured on 12 public SWE-bench Verified issues, with the same fixes resolved.**

Every arm resolved 44 of 48 issues. Doing the issues in the main conversation was the cheapest option. Among the two delegation strategies, one helper given every task cost 54.7% less than one subagent per issue, and still 50.2% more than not delegating. [Reproduce it for about $11](guides/reproduce-public-test.md)

We ran real Claude Code sessions (`claude -p`, Claude Code 2.1.341, Claude Opus 5.5) on public [SWE-bench Verified](https://huggingface.co/datasets/princeton-nlp/SWE-bench_Verified) issues and graded every fix with the issue's official tests. Each session got six issues of one project. Costs count every call of the session, its helpers included, at list price with cache reads.

**How the three setups differed.** One arm let Claude Code fix the issues itself: no plugin and no request for helpers. In another the prompt asked for one subagent per issue. In the third the same prompt went to `/junyir:helper`, which gives all six issues to one low-effort helper in a single launch. The 12 issues were picked by a fixed rule and were not used to design the command: Django 3.0 issues 7–12 and the first six Django 3.1 issues rated "<15 min fix". Each arm had 8 sessions.

| | On its own | One subagent per issue | `/junyir:helper` |
| --- | ---: | ---: | ---: |
| Issues resolved | 44/48 | 44/48 | 44/48 |
| Cost per resolved issue, at list price | $0.0435 | $0.1443 | $0.0654 |
| Against on its own | 1.0× | 3.3× | 1.5× |
| Helpers launched per session | 0 | 6 | 1 |

Against one subagent per issue, cost per resolved issue was **54.7% lower** with `/junyir:helper` (10th–90th percentile: 51.8% to 57.6%), with the same issues resolved. That passes the gate we set before the run. But against Claude Code doing the issues itself it was **50.2% higher** (41.8% to 59.2%). We first published only the first comparison; the third arm was added after it, with its hypothesis written down before any session ran, and its sessions ran about 1.5 hours after the others, not at the same time. The one issue no session fixed (Django 11820) failed in every arm alike. These are small fixes: delegating may pay off on long or parallel work, which this does not test. [Results](../bench/optimizer_lab/results/public-own-arm.json) · [Helper test alone](../bench/optimizer_lab/results/public-helper-v2.json) · [Experiment record](../bench/optimizer_lab/DIARY.md)

The first version of the command sent the issues to the helper one at a time. On the held-out issues, that cost $0.1267 per resolved issue, 2.9× the cost of Claude Code on its own. Against one subagent per issue it saved 22.5% on the six SymPy 1.5 and six Django 3.0 issues we used to find the problem, and 12.2% on the 12 issues above, both below the gate. Each message cost the main conversation a round trip, so the main conversation made about twice as many calls as without the plugin. [First version's results](../bench/optimizer_lab/results/public-helper-schedule.json)

**The plugin alone, with no request for helpers.** On those first 12 issues, with the same prompt in both arms, no session launched a helper with or without the plugin. Claude Code fixed all six issues in its main conversation, so the plugin had nothing to replace.

| | Without the plugin | With the plugin |
| --- | ---: | ---: |
| Issues resolved | 40/48 | 40/48 |
| Cost per resolved issue, at list price | $0.0527 | $0.0525 |
| Helpers launched | 0 | 0 |

Cost was 0.3% lower with the plugin (10th–90th percentile: 13.9% higher to 13.6% lower). In a pilot, adding "You may use subagents if that helps" did not change that. So in this test, run on 2026-12-10, the plugin changed nothing unless helpers were in play. Its start-up levers were first tested later, from 2026-12-22, in the [paired tests](../README.md#claude-code-plugin-paired-tests) above. When helpers are in play, the 54.7% above is a saving against one helper per task, not against doing the tasks yourself. Grading used venvs, not the official Docker harness. In those venvs, the official fixes resolve all 24 issues and an empty change resolves none. [Results](../bench/optimizer_lab/results/public-plugin-test.json)

## Live Claude Code subagent tests

These are paired research runs on a Claude Code subscription. Every row compares ways of handing tasks to helpers; none includes Claude Code doing the tasks itself, which the public check above found cheaper on small fixes. **Estimated cost** prices every token, including cache reads. **Uncached + output** counts new input, cache writes, and output tokens. Both columns are per accepted task.

| What changed | Estimated cost | Uncached + output | Accepted | Evidence |
| --- | ---: | ---: | --- | --- |
| Implementation · six tasks per low-effort helper vs one per default-effort helper | **35.7% lower** | 60.4% fewer | 24/24 each | [Shared-helper runs](../bench/optimizer_lab/results/seq-sessions-implement.json) |
| Implementation · six tasks per default-effort helper vs one per default-effort helper | 23.5% lower | 40.6% fewer | 24/24 each | [Batching alone](../bench/optimizer_lab/results/seq-sessions-implement.json) |
| Implementation · low vs default effort with six tasks per helper in both arms | 15.9% lower | 33.3% fewer | 24/24 each | [Effort within a batch](../bench/optimizer_lab/results/seq-sessions-implement.json) |
| Large bug fixes · low vs default effort with one task per helper | 17.9% lower | 35.8% fewer | 24/24 each | [One-task bug fixes](../bench/optimizer_lab/results/one-task-sessions.json) |
| Implementation · low vs default effort with one task per helper | 1.4% lower | 13.1% fewer | 24/24 each | [One-task implementation](../bench/optimizer_lab/results/one-task-implement.json) |

We tested six authored tasks per family, with four repetitions per task and zero observed paired regressions in these comparisons. The shared-helper runs used warm launches. The one-task baselines came from earlier runs on the same fixtures, and the cold primers were reported separately. The **35.7%** estimate has a **31.2%** one-sided 90% lower bound. These figures count the helpers' tokens only, not the session that sent them their tasks. The public check above counts every call.

The figures use Claude Opus 5.5's list prices relative to new input: 1.25× for cache writes, 0.05× for cache reads, and 5× for output ([pricing](https://platform.claude.com/docs/en/about-claude/pricing)). At the 0.1× read price most other models have, the shared-helper saving would be 28.6% (lower bound 23.7%) and low effort alone would raise the one-task implementation cost by 5.6%. The one-task estimates price combined new input and writes at the write rate because the saved reports combine those counts. Every live run used Claude Code 2.1.340 with Claude Opus 5.5, as recorded in the saved session logs. [Scorecard for every live test](../bench/optimizer_lab/results/claude-code-scorecard.json) · [Price-weighted calculations](../bench/optimizer_lab/results/price-weighted.json) · [Experiment record](../bench/optimizer_lab/DIARY.md)

These fixture tests measured the first version of the shared-helper schedule, which sends tasks one at a time. The skill and `/junyir:helper` now give the helper every task at launch, which is what the public check above measured. [Research protocol](../bench/optimizer_lab/PROTOCOL.md)

<details>
<summary>earlier live pilots and repeat controls</summary>

| Test | Result | Evidence |
| --- | --- | --- |
| First one-helper-per-task pilot | Paused after 6 of 48 planned runs. Starting a helper could write about 65,000 tokens of fixed context. | [Initial pilot](../bench/optimizer_lab/DIARY.md#initial-pilot) |
| Six large fixes in one helper · early low-effort pilot | 6/6 in both arms. Including setup, 29.5% fewer uncached + output tokens and 18.8% lower estimated cost. One session per arm. | [Sequential pilot](../bench/optimizer_lab/results/live-effort-seq.json) |
| Low effort vs default and a default repeat | 6/6 in each arm for both families. With comparable warm setup, uncached + output fell 16.8% on large fixes and 32.0% on implementation, but estimated cost fell only 1.6% on large fixes and 21.3% on implementation. Default repeats differed by 0.8% and 1.8%. | [Large fixes](../bench/optimizer_lab/results/live-effort-confirm-bugfix_large.json) · [Implementation](../bench/optimizer_lab/results/live-effort-confirm-implement.json) · [Warm-cache adjustment](../bench/optimizer_lab/DIARY.md#warm-cache-adjustment) |
| Reuse an identical launch across helpers | All three warmed launches recorded zero writes. Low used 24.2% fewer uncached + output tokens and cost an estimated 7.3% less, and a default repeat used 26.0% more tokens than the first default. The pilot missed the noise gate. | [Launch control](../bench/optimizer_lab/results/setup-live.json) |
| Six large fixes per warm helper | The first attempt hit the usage limit. The rerun covered the first task in eight sessions and part of the second. The planned six-task comparison is incomplete. | [Stopped batching trial](../bench/optimizer_lab/DIARY.md#stopped-batching-trial) |

With one session per arm, these pilots have no confidence bound. Their estimated cost adds the setup write at 1.25× and leaves out setup cache reads, which were not saved. [Per-pilot scorecard](../bench/optimizer_lab/results/claude-code-scorecard.json)

</details>

<details>
<summary>installed plugin checks and lean Claude Code baselines</summary>

These earlier runs did not record the Claude Code version or model. Their write-up names Claude Sonnet 5.5 as the default model at the time. [Setup and limits](RESULTS.md)

- **Ticket triage and counting:** both arms got all 20 tickets and the counts right. The warm runs gave no measurable cost improvement when Claude Code already handled the work in one pass. [Plugin trial](../results/e2e-tickets-claude-code.json)
- **Fan-out and hook controls:** all large-module runs found 10/10 bugs. Controls without a hook fanned out in 6 of 8 runs. Runs with any hook, including a no-op, fanned out in 1 of 14. The small sample and no-op result leave the cause open. [Fan-out trial](RESULTS.md#8-does-the-fan-out-hook-change-what-an-agent-does) · [No-op control](../results/e2e-noophook-large-claude-code.json)
- **Lean one-call-per-item baseline:** the first grouped runs cost about 83% less per accepted answer on 24 short ops tasks and 78% less on 48 SQuAD questions. Strict checks passed 24/24 in both ops arms and went from 42/48 to 46/48 on SQuAD, with zero paired regressions. These are explicit per-item fan-out workloads with tools disabled in the baseline. [Ops runs](../results/ops24-claude-lean.json) · [SQuAD runs](../results/squad48-holdout-claude-lean.json) · [Comparison method](RESULTS.md#11-against-a-fair-baseline-one-lean-call-per-task)
- **Already-cached Claude Code reviews:** both reviews passed their answer checks. Junyir preserved all eight cache-marked requests, which recorded 51,569 cache-read input tokens. [Cache checks](../results/dev-workflows/existing-cache.json)

</details>

<details>
<summary>offline experiments, public trace estimates, and SDK runs</summary>

The optimizer lab also includes local-model checks, simulations, public trace replays, and incomplete trials. The trace and local-model values estimate or test mechanisms under their own conditions. [Lab results and fixture checks](../bench/optimizer_lab/RESULTS.md) · [Experiment record](../bench/optimizer_lab/DIARY.md) · [Saved trial data](../bench/optimizer_lab/results/) · [Automated tests](../tests/)

The separate Anthropic SDK benchmark used list-price cost per completed task.

| Workload | Result | Evidence |
| --- | --- | --- |
| Developer tasks with a cold cache · Sonnet 5.5 | 36.1% lower cost per completed task, 32/32 completed in both runs | [Saved comparison](../results/dev-workflows/sonnet-conversation-cache.json) |
| Developer tasks with a cold cache · Haiku 5.5 | 23.3% lower cost per completed task, 31/32 completed in both runs | [Saved comparison](../results/dev-workflows/haiku-conversation-cache.json) |
| SDK clients that already cache | 220 requests passed through with zero rewrites | [Saved cache checks](../results/dev-workflows/existing-cache.json) |

[SDK benchmark methods](guides/DEV-TRAFFIC.md) · [Earlier benchmarks](RESULTS.md) · [Full results index](../results/README.md)

</details>

## How much one session saved

`junyir savings LOG` reads one Claude Code transcript and estimates what doing its tasks in one conversation saved against one fresh conversation per task, with a 90% range, in API dollars and in plan usage. Nothing runs again: the fresh-chat cost is computed from the log, including the extra calls a fresh chat spends looking around the code, read from the session's own first task. Only the range's width is learned, from 63 paired sessions. In a registered check on 16 sessions no meter had used, the range held in 14 of 16 for dollars (±6.2 points, mean saving 56.7%) and 15 of 16 for plan usage (±9.6). Those were Claude Sonnet 5.5 helpers doing small bug fixes, and the plan weights were fit after the fact. One miss overstated the saving: its first task was just harder than the rest, and the output warns when a log looks like that. On 3 new main chats (Claude Opus 5.5, made by `junyir code`) it held in 3 of 3 in a live check, but wider: about ±18 points. The meter before this one failed its checks: an earlier pass (R77) turned out to be a scoring error, and on main chats it held in 1 of 4 and then 1 of 3. It is not a saving against doing the tasks yourself, which the public check above found cheaper. [What was tested and what failed](../results/savings/README.md)

`junyir code` prints a report at the end. `junyir savings` shows the last run again. `/junyir:savings` reads the newest project log and the MCP tool `junyir_savings` exposes the same report to an MCP client. Those are main conversations, usually on Claude Opus 5.5, where the range held in its live check but is wider (above); the output says so. In a chat you type into, each message counts as a task (short replies like "ok go" join the one before). The saving is against one new chat per task; if you already type every task into one chat, you already get it.

## Replay the comparisons

- [Three Claude Code sessions](assets/claude-code-replay.mp4) use [published R80 aggregates](../results/savings/r80-opus-main-chats-v4.json). Run `python examples/claude_replay.py` from the checkout to reproduce the numbers offline.
- [Click repair](../examples/click-repair/README.md) compares two runs on the same parser regression.
- [Offline token demo](../examples/token-demo.md) uses a mock model for both runs.
