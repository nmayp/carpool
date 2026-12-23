# how much one session saved: `carpool savings`

`carpool savings LOG` reads one Claude Code transcript and estimates how much grouping the tasks into that one
conversation saved, without running anything again. It reports two currencies: API dollars at list price, and plan
(subscription) usage. Each saving is printed as S ± u, for example `62.6% ± 4.8`: S is the middle of the 90%
range and u is half its width, rounded up.

```bash
carpool savings ~/.claude/projects/<project>/<session>/subagents/agent-<id>.jsonl
carpool savings agent-<id>.jsonl --json
carpool savings            # the last `carpool code` run
carpool savings --latest   # the newest conversation of this folder (what /carpool:savings shows)
```

The MCP server has the same meter as the tool `carpool_savings` (no arguments: the last `carpool code` run; `log`: one
transcript; `folder`: its newest conversation), so any MCP client can show it.

**The baseline is one fresh conversation per task**: the same tasks given to one helper each. It is not a saving
against doing the tasks yourself in the main conversation, which the public SWE-bench check found cheaper than any way
of delegating ([`public-own-arm.json`](../../bench/optimizer_lab/results/public-own-arm.json)). The first task costs
the same either way and is not counted.

## what was tested

The goal is a range that holds at least 85% of the time with a median half-width of at most 15 points.

| Check | Sessions | Dollars: covered | Dollars: median ± | Plan %: covered at every weight | Plan %: median ± | Evidence |
| --- | --- | --- | --- | --- | --- | --- |
| **What ships (v4), held-out (R79)**: 16 sessions never used for any meter | 16 | **14/16** | 6.2 | **15/16** | 9.6 | [`r79-v4-held-out.json`](r79-v4-held-out.json) `full` |
| v4, same sessions cut to their first 2, 3, 4 or 5 tasks | 16 each | 13 to 15/16 (3 tasks: 13/16) | 6.0 to 6.1 | 13 to 14/16 (3 and 4 tasks: 13/16) | 9.3 to 9.5 | [`r79-v4-held-out.json`](r79-v4-held-out.json) `prefixes` |
| v4 on set C, fresh-only truth (not used to build v4) | 30 | 27/30 | 6.7 | 25/30 (below 85%) | 11.0 | [`r79-v4-held-out.json`](r79-v4-held-out.json) `set_C_fresh_truth` |
| **v4 on 3 new Claude Opus 5.5 main chats, live, held out (R80)**, 4 toy fixes each | 3 | **3/3** | **17.9 (wide)** | 3/3 | 19.6 | [`r80-opus-main-chats-v4.json`](r80-opus-main-chats-v4.json) |
| v4 on main chats (Claude Opus 5.5, R57 and R78; in its calibration, not held out) | 5 | 5/5 | 14.7 | 5/5 | 21.5 | [`r79-v4-held-out.json`](r79-v4-held-out.json) `development_not_held_out` |
| v3 on the same 3 new main chats (R80) | 3 | **1/3 (failed)** | 18.8 | 1/3 | 22.2 | [`r80-opus-main-chats-v4.json`](r80-opus-main-chats-v4.json) `v3` |
| v3 (shipped before) on the R79 held-out set | 16 | **8/16 (failed)** | 5.2 | 12/16 | 9.6 | [`r79-v4-held-out.json`](r79-v4-held-out.json) `v3_on_set_D` |
| **v3, R77 held-out, corrected**: the registered 27/30 was a scoring error | 30 | **14/30 (failed)** | 5.9 | 20/30 | 10.9 | [`r77-v3-held-out.json`](r77-v3-held-out.json) `correction` |
| **v3 on real Claude Opus 5.5 main chats (R78)**, 6 toy fixes each | 4 | **1/4 (failed)** | 17.1 | 4/4 | 23.9 | [`r78-opus-main-chats.json`](r78-opus-main-chats.json) |
| v3 development, chats with a small start-up block (not held out) | 36 | 31/36 | **31.4** | | | [`r77-v3-held-out.json`](r77-v3-held-out.json) `development_not_held_out` |
| First meter (v1) on those 36 small-start chats, first 6 tasks (R76) | 36 | **10/36 (failed)** | 8.5 | 10/36 | 11.8 | [`r76-old-meter-checks.json`](r76-old-meter-checks.json) `set_B` |
| v1, held-out live test (R54): 4 packages the calibration never saw | 8 | 8/8 | 5.5 | 8/8 | 10.4 | [`r54-held-out.json`](r54-held-out.json) `fresh` |
| v1 as it shipped (R55), 22 sessions left out by package | 22 | 21/22 | 5.3 | 20/22 | 10.2 | [`r55-deploy-check.json`](r55-deploy-check.json) |

**Why the meter changed.** The first meter (v1) multiplied a replay by a factor fit on 22 sessions. R76 checked it on
36 paired sessions it was never fit on, from rounds whose Claude Code start-up block was about 17k tokens instead of
about 72k, and it held in only 10 of 36 (at their first 6 tasks, the most all 36 have; 6 to 10 of 36 at 2 to 5 tasks). A fresh Claude Code chat writes part of its cache again at its second call
(12k to 26k tokens with the big block, 0.6k to 10k with the small one); v1's factor had absorbed the big-block amount.
Main chats, a person typing on Claude Opus 5.5, start small too (about 20k).

**What v3 does.** It computes the fresh-chat cost from the log instead of fitting it: for each task after the first,
the context carried over from earlier tasks comes off every cache read, and a fresh chat's first-call write and
second-call extra write, read from the session's own first task, are put back. There is no fitted factor. The 90%
range is that cost plus or minus q times the tasks' own work (their cost without the fixed fresh-chat start), where q
is the split-conformal quantile of |solo cost − computed cost| / own work over 58 paired sessions (the 22 v1 sessions
and the 36 small-start ones). R77 registered the method, predictions and code with hashes before scoring it once on
30 sessions never used for it (rounds 22 to 24, Claude Sonnet 5.5 helpers, small bug fixes, truth meant to come from
12 or 2 solo runs per task; see the correction below). It cost nothing: saved data only. Per-session calibration values (no text):
[`carpool/data/savings_calibration_v3.json`](../../carpool/data/savings_calibration_v3.json).
[`tests/test_savings.py`](../../tests/test_savings.py) recomputes a range from that file by hand.

**R77 was a scoring error.** Its truth for set C mixed one grouped-chat row into each task's solo runs (1 of 15
rows for one fixture, 1 of 3 for the other); grouped rows are cheaper, so the true saving read too low. Found while
setting up R79. With fresh rows only, the same code covers 14 of 30 in dollars and 20 of 30 in plan: v3 **failed**,
not passed. The fresh chats cost about 16% more than v3's replay (mean log ratio +0.15), the same direction as R78
below. The registered numbers stay in [`r77-v3-held-out.json`](r77-v3-held-out.json), with the corrected ones under
`correction`.

**R78: the live check on main chats failed.** 4 Claude Opus 5.5 chats made by `carpool code` (2 with the 5-minute
cache, 2 with the 1-hour one), 6 toy bug fixes each, and every task also run alone once. All 36 fixes passed. The
dollar range held in 1 of 4; in the other 3 the actual saving (47.7%, 47.1%, 56.3%) was 0.7 to 1.2 points above the
top of the range. The plan range held in 4 of 4 but was ±23.9 points wide. Cost USD 1.99. After scoring: in all 20
judged tasks the fresh chat cost more than the meter's replay, because alone a task took 4 or 5 calls and 33% to 45%
more output than in the warm chat (3 calls); a fresh chat looks around the package first, and the replay keeps the
warm chat's steps. So v3 under-counts the saving there.

**R79: v4 adds the look-around, and passes on 16 sessions no meter had used.** A session's first task is itself a
fresh start, so v4 takes that task's own work above the median of the later tasks' own work as what each fresh chat
spends looking around, and adds it to every fresh chat. The range is calibrated again on 63 sessions: the 58 before
plus the 5 main chats of R57 and R78 ([`savings_calibration_v4.json`](../../carpool/data/savings_calibration_v4.json)).
The plan, predictions and code were hashed before it was scored once on set D: the 16 six-task helper sessions of
rounds 13, 15, 16 and 20, with truth from the same rounds' one-task runs. Dollars 14 of 16 at ±6.2, plan 15 of 16 at
±9.6: PASS, and all 8 predictions held; v3 covered 8 of 16. Two misses. One was 0.4 points out. In the other the
first task was simply hard (18 calls, against 4 to 13 later), v4 counted all of it as look-around, and the range
(31.8% to 71.9%) overstated a true 1.1% saving. After scoring: a look-around above 40% of the fresh-chat cost came
up in 5 of 109 checked sessions, and 4 of those 5 missed, so the output adds a note then. Cost nothing.

**R80: v4 on 3 new main chats, live.** These were 3 Claude Opus 5.5 chats made by `carpool code` on a toy package
no meter had seen, 4 bug fixes each, each chat starting with a different task, and every task also run alone once.
All 16 fixes passed. The v4 range held in 3 of 3, in dollars and in plan, but at ±17.9 and ±19.6 points, wider than
the 15-point target: COVERS, WIDE. v3 held in 1 of 3, with the real saving above its middle every time, as in R78.
All 7 predictions held. After scoring: v4's middle was 2.6 to 9.6 points above the real saving each time, so the
look-around slightly overshoots on these chats. Three chats cannot show 85% coverage; they show that R78's failure
did not come back. Cost USD 0.83.

## limits and failures

- **Held-out tested:** Claude Code helper sessions on Claude Sonnet 5.5, small bug fixes, six tasks sent one message
  at a time, a start-up block of about 72k tokens (R79). Cut to 3 or 4 tasks it held in 13 of 16, just under the
  target. The command adds a note for other models, task counts, start-up sizes, an empty first cache, 1-hour cache
  writes, and a first task much bigger than the rest.
- **A hard first task** makes v4 overstate the saving: it reads the extra work as looking around. The output says so
  when that part is above 40% of the fresh-chat cost (4 of 5 such sessions missed, picked after the fact).
- **Main conversations** (`carpool code`, `/carpool:savings`, usually Claude Opus 5.5): v3 **failed** its live check
  there (R78, 1 of 4 inside, the real saving a little higher than the range). v4 adds the look-around those chats
  showed. In a live held-out check on 3 new main chats it held in 3 of 3, but about ±18 points wide, and its middle
  was a few points high each time (R80, [`r80-opus-main-chats-v4.json`](r80-opus-main-chats-v4.json)). The output
  says so.
- **Typed follow-ups.** In a chat you type into, each message counts as a new task, except replies under 4 words
  ("yes", "ok go"), which join the task before. If a task built on an earlier one ("now add tests"), a fresh chat
  could not have done it alone and the saving shown is too high; the output says so. `carpool code` logs are exact.
- **1-hour cache writes** are priced at 2× input in dollars, as billed, and at 1.86× input on the plan, a weight measured
  once (0.57 to 2.29× fit if the use it did not log changed rate once, [`../plan-meter/README.md`](../plan-meter/README.md)). The calibration sessions wrote 5-minute
  ones; the output says so.
- **A helper given every task in one launch prompt cannot be measured yet.** The transcript then has one prompt, so
  there are no task boundaries; the command stops with an error. This is how `/carpool:helper` works now.
- **Plan weights were fit after the fact** from plan-meter readings on earlier rounds (read weight 0.02 to 0.04,
  output 3 to 5); the plan range is the union over that set. The live meter check during R54 could not confirm them:
  other sessions on the same account used the same 5-hour window, so none of its 35 readings was clean.
- **Dollar percentages assume Anthropic's current price ratios** (cache write 1.25× input, or 2× for 1-hour writes,
  cache read 0.05×, output 5×, as for Claude Opus 5.5 and 5.6 and Sonnet 5.5 and 5.6). At other ratios they are not
  calibrated, and `carpool savings` says so for a session on another model.
  - Until 2026-12-23 `carpool savings` priced an uncached input token at 1.25× input, like a cache write. The
    calibration sessions' ratios were computed that way, and their raw rows are not kept here, so they cannot be
    refit. Uncached input is a small share of a Claude Code chat's cost: 0.13% at list price over the full run's 310
    chats, where the extra weight added 0.03%.
- **No range for tool calls or total tokens.** Grouping used more calls and tokens than one helper per task, yet cost
  less, because cached context is cheap. No per-session method reached the targets set for calls (±20) and total
  tokens (±25) in the form a user has, so the command does not report them.
- R54 cost about $48 at list price: $21.31 for the helper sessions and $26.82 for the session that handed out the tasks.
  R76, R77 and R79 cost nothing; R78 cost USD 1.99 and R80 USD 0.83.

## the other savers in `carpool code`

These change what one conversation costs, not the grouping saving above, and the printed saving does not include
them. Each file holds usage numbers only.

| What | Where it is on | Result | Evidence |
| --- | --- | --- | --- |
| Smaller start-up block (4 tools left out, skill descriptions cut to 150 characters) | with tasks; `--trim` in the chat | R62: 19.8% less per resolved issue (90% range 9.4% to 32.5%), 17 vs 16 of 24 resolved, none lost | [`r62-startup-trim.json`](r62-startup-trim.json) |
| 5-minute cache | with tasks | R59: 21.0% to 26.2% less, repriced (not measured) one-task chats; R63 repriced four-task chats: 18.6% overall, 5–7% per task after the first | [`r59-cache-5m.json`](r59-cache-5m.json) |
| No-output resend every 55 minutes of a break | opt-in: `carpool code --keepalive`, `carpool keepalive` | R68: registered check **failed** (part of the chat written again on the second message); the cache was still warm after 70 minutes, about $0.10 kept, estimated | [`r68-keepalive.json`](r68-keepalive.json) |
| Old thinking left out after a break that outlasted the cache | opt-in: `carpool code --keepalive` or `--no-resends`, `carpool keepalive` | R73: passed, later turns read the whole cache, 919 tokens left out (under 1.5% of that chat). R72: 8 of 8 resolved either way; **failed** its size rule (thinking 3 times smaller than planned) | [`r72-thinking-drop.json`](r72-thinking-drop.json) |
