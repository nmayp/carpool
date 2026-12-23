# keep-warm: keeping the 5-minute cache alive (2026-12-22)

**Result: every lever with 5-minute writes and idle refreshes lost, and the idle refreshes are gone.** keep-warm now
refreshes the cache only while the main thread waits on a long tool call. A paired test with a 30-minute pause (v7,
10 lean pairs) found that bundle **17.5% dearer** than the lean setup on the 1-hour cache. Its lower bound was
-25.7%, and the rule needed +15%. The refreshes cost $0.15 of the $0.66 gap; without them the warm arm was still
13.5% dearer, as its cache ran out in the pause and was written again (837k cache-write tokens against 414k). The
test had no arm with 5-minute writes and no refreshes, so it cannot split the loss further. No exercise was lost:
30 of 30 passed in both arms.

## Why it was tried

On the 5-minute cache, a pause of 5 to 60 minutes makes the next message write the whole chat again. That is why a
lean setup saved only 1 to 4% in such pauses ([claude-code-universal](../claude-code-universal/README.md)). The
idea: one fork 30 seconds before the cache expires reads the whole chat from the cache, which keeps it 5 minutes
more. It made at most 12 refreshes a pause, and spent only what the 5-minute writes had saved over 1-hour ones.

## The paired test (v7)

- **Arms:** lean (commit `f7bd608`: start-up audit and start-up text, 1-hour cache, as in v5 and v6) against warm
  (`fbc4f2c`: v6's every-lever tree with 5-minute writes, plus keep-warm). Within a pair, the arm started first
  alternated.
- **Tasks:** pairs 0 to 4 of v6's lean-long and lean-short families, with the same exercises and prompts.
- **The pause:** a cloud session lets its machine go about 5 minutes after a turn, and keep-warm's timer with it.
  So each chat held its own machine with a 30-minute background `sleep`, which stands in for a terminal left open.
  The same message went to both arms. A probe checked this first: refreshes ran at 4.5, 9 and 13.5 minutes, each
  read 52,025 tokens, and the next turn read them from the cache.
- **Cost:** Claude Code's list price for steps 1 and 2 and the pause turns. Refreshes were added from each chat's
  own log, because Claude Code's cost leaves them out.
- **Frozen first:** design, plan and scripts were hashed before any chat started. The deviations are listed at the
  end.

| family | pairs | lean | warm | saving | 95% lower bound | refreshes ($) | passes (lean / warm) |
|---|---|---|---|---|---|---|---|
| lean-long | 5 | $2.21 | $2.62 | -18.8% | -28.6% | $0.083 | 25 / 25 |
| lean-short | 5 | $1.57 | $1.81 | -15.7% | -30.2% | $0.067 | 5 / 5 |
| overall | 10 | $3.78 | $4.44 | **-17.5%** | **-25.7%** | $0.149 | 30 / 30 |

The cost per pass is the same as the total spend, as no pass differed. No exercise was lost. With none lost, the
any-loss rate is at most 9.5% from this test alone (30 exercise pairs), or 0.84% pooled with v4 to v6 (355). Those
are the same exercises run again, so they are not independent: over the 147 distinct projects of all four tests the
bound is 2.02%, above the 2% goal ([v8](../claude-code-concept/README.md) later brought it under, with six new
projects). The
frozen analyzer counted v4 to v6 as 320, as v6's design did (it said 55 exercise pairs for its 60), and printed 0.85%.
Per-chat figures (no transcripts or session ids): [`v7-pairs.json`](v7-pairs.json).

## Why it lost

- **The budget ran out mid-pause.** Every warm chat stopped refreshing after 1 to 3 refreshes in the pause (2 to 3 in all) ("saving spent"). The
  cache then expired before step 2, and the whole chat was written again.
- **The budget was small** because the warm chats ran together and read their shared start-up block from each
  other's cache. A chat's own new writes were only 20,000 to 30,000 tokens, so 0.75 of them paid for 2 or 3 reads
  of a 60,000 to 80,000-token chat.
- **The budget also priced each refresh at twice its list price.** The tested build (`fbc4f2c`) charged a refresh's
  read at 0.1 of input, where Sonnet 5.6's list price is 0.05. Charged at list price, the same budget would have paid
  for about 4 to 6 refreshes in all, where bridging the pause took about 6. The next section estimates the warm arm
  with the budget out of the way.
- **The other levers' clear-cold compaction** then ran in the warm chats once the cache had expired. Its cost is in
  the warm arm's cost.

**Without the budget it would not have worked either.** These are estimates from the same chats, not measurements:

- With 6 refreshes and no rewrite after the pause, the warm arm would have cost $3.09, an 18.0% saving.
- A terminal left open after the last message would then pay 12 more refreshes for nothing. That brings the warm arm
  to about $4.15, 10.0% dearer.

Per million tokens of context at list price, the 5-minute cache costs $2.50 to write, then $0.10 a refresh every 4.5
minutes; the 1-hour cache costs $4.00 to write and nothing to hold. So for a person who comes back within about 70
minutes (15 refreshes), holding the 5-minute cache is the cheaper one. For a chat nobody comes back to, every refresh
is paid for nothing, and a plugin cannot tell which chat that will be. The idle refreshes were taken out.

An earlier version of this page put the turn at about 40 minutes: it counted a read at 0.1 of input, the dollar price
per million, where at list price it is 0.05.

## What stays: long tool calls

A test run, a build or a helper agent can outlast the 5-minute cache while the main thread's request waits for its
result. The result always comes back to the conversation. A refresh reads it (0.05 of input a token at list price) and
the next request reads it again; without the refreshes that request writes it again (1.25). So even the most a call
pays, 12 refreshes over about 59 minutes, costs about half the rewrite it saves.

- keep-warm arms the timer while the main thread's tool calls run, and stops when the last one ends.
- A call that ends within 4.5 minutes costs nothing.
- It makes at most 12 refreshes a call. A refresh that reads nothing from the cache is the last.
- It works the same in a terminal, the cloud and headless runs, as Claude Code waits for the call in all of them.
- The plan turns it on, with the 5-minute cache, only where the replay of your own chats says it saves.
- **Not measured:** this tool-call saving is replayed only. The v7 exercises have no long tool calls.

## Cloud checks (Sonnet 5.6)

One chat on commit `bce601e` (v6's every-lever tree plus keep-warm), first version:

| when | what happened |
|---|---|
| 21:07:43 | step 1 ends; context 54,457 tokens |
| 21:12:10 | refresh (4.5 minutes later): read 54,635 from the cache, wrote 0 |
| about 21:12 | the cloud lets the session's machine go |
| 21:17:54 | step 2 arrives on a new machine: the cache had expired and was written again |
| 21:19:03 | a turn ends; context 71,531 tokens |
| 21:23:31 | refresh: read 71,531, wrote 0 |
| 21:26:3x | a message 7.5 minutes after the turn: its first request read 71,531 from the cache |

- A refresh keeps the chat's own cache.
- A cloud machine is let go about 5 minutes after a turn, unless a background task runs.
- Claude Code's reported cost leaves refreshes out. Each one cost about $0.006 to $0.008 at list price.

## Reproduce

Check the published figures, free, in a few seconds (Python 3.9 or later, nothing to install):

```bash
git clone -b claude-code-setup https://github.com/nmayp/carpool && cd carpool   # leave out -b once it is merged into main
python3 results/keep-warm/analyze.py
```

It checks the hashes of the four frozen files published in `frozen/` (the design's sha256 begins `b2432a2dae3173c9`; `frozen/SHA256SUMS` lists all six hashed at
22:03:38Z, before the first chat; the helpers' brief and the recorder name private paths, so only their hashes are
public). It then runs the frozen analyzer unchanged on `results-v7.jsonl` (the 20 chats as recorded, session ids
removed) and compares every figure on this page. It exits 1 if any differs. The hashes were not committed before the
test; they are published here only after its results, so git cannot show that the files came first. An earlier
version of this page gave $0.150 for the refreshes, rounded twice from $0.1495, and $8.22 for the total, the sum of two
rounded figures; the check caught both.

To run the test again (paid), with Claude Code signed in and this checkout installed with Python 3.10 or later:

```bash
pip install -e .
carpool code-bench --plan results/keep-warm/frozen/runplan-v7.jsonl --published-code --model claude-sonnet-5-6 --out keep-warm.jsonl
carpool code-bench --report --out keep-warm.jsonl
```

`--published-code` runs each chat on its arm's commit: `f7bd608` (lean) and `fbc4f2c` (warm, which still has the idle
refreshes). The bench reads the plan's `pause30` as its open mode with a 30-minute pause, and its `warm` arm as
`all5m`, the same arm file and 5-minute cache. The bench estimates about $7 (at $0.35 a chat) and asks before it
spends; the published run came to $8.21 at list price, refreshes included. Leave out `--published-code` to measure
this checkout, where keep-warm no longer refreshes an idle chat.

`--modes open` (here set by the plan) sends both steps through one Claude Code process kept open through a
30-minute pause (`--open-pause`), as a terminal would be. Each chat gets its own CARPOOL_HOME, and its keep-warm
refreshes are added to its cost.

- This open mode has been tested offline only, with a fake Claude Code. The v7 numbers come from cloud sessions,
  where a 30-minute background `sleep` held each chat's machine open.
- It will not give the same numbers: your machine's start-up block is not the cloud environment's.

## Costs, charges and quota

- **v7:** $8.21 at list price for the measured steps and refreshes. The probe cost $0.17, the first checks $0.55, and the grade
  and log turns are not counted. Everything ran on a subscription, so no money was charged per token.
- **Plan quota was not measured.** Every chat on an account draws on one usage meter, and it reads whole percents.
  So whether a subscription's limits count a 5-minute write as cheaper than a 1-hour one could not be told apart
  from the other chats running.

## Deviations from the frozen design

1. The design said 50 exercise pairs. Lean-short chats are graded on one exercise each, so there are 30.
2. The helpers paged back through older events to find grade lines. These were read-only reads of their own chats.
3. Three chats were refused at first by the account's limit on chats at once, and started 44 minutes later.
4. The warm chats' clear-cold compaction ran during the pause. It is part of that arm.
