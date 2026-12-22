# keep-warm: refreshing the 5-minute cache while a chat is idle (2026-12-22)

On the 5-minute cache, a pause of 5 to 60 minutes makes the next message write the whole chat again. That rewrite
is why a lean setup saved only 1 to 4% in such pauses ([results/claude-code-universal](../claude-code-universal/README.md)).
keep-warm, a plan lever the plugin delivers, sends one fork 30 seconds before the cache would expire while the chat
is idle (`hooks/register.tsx`, `keepWarm`). The fork asks for a one-word answer over the conversation as the main
thread last sent it, so it reads the whole chat from the cache, which keeps it 5 minutes more. Limits:

- At most 12 refreshes in one pause, about 59 minutes. Twelve reads cost about what one rewrite at the 5-minute
  price does.
- It only spends what the 5-minute writes saved over 1-hour ones (0.75 of an input token per new token written).
  So a chat left open after its last turn costs at most about what the 1-hour cache would have.
- It does nothing on the 1-hour cache.
- A refresh that reads nothing from the cache is the last.
- Each refresh is logged with its token counts in `~/.carpool/keep-warm-log.jsonl`.

The plan turns it on per project only where the replay of your own chats (`carpool/session_sim.py`) says it saves.
The replay counts the refreshes that kind of session can make: up to 12 where Claude Code stays open (terminal,
desktop app, IDE), one in a cloud session, none in headless runs.

## Checks in a Claude Code cloud session (Sonnet 5.6)

One chat, every lever and 5-minute writes, commit `bce601e` (v6's all5m tree plus keep-warm):

| when | what happened |
|---|---|
| 21:07:43 | step 1 ends; context 54,457 tokens |
| 21:12:10 | refresh 1 (4.5 minutes later): read 54,635 from the cache, wrote 0, 54 in, 4 out |
| about 21:12 | the cloud lets the session's machine go (its session-end record is from then) |
| 21:17:54 | step 2 arrives on a new machine, 5 m 49 s after the refresh: the cache had expired and was written again |
| 21:19:03 | a turn ends; context 71,531 tokens |
| 21:23:31 | refresh (4.5 minutes later): read 71,531 from the cache, wrote 0 |
| 21:26:3x | a message 7.5 minutes after the turn ended, on a new machine: its first request read 71,531 from the cache |

- **The refresh keeps the chat's own cache.** Without it, the cache from 21:19:03 would have expired at 21:24:03.
  The message at 21:26 read all 71,531 tokens the refresh had read.
- **A cloud session allows one refresh a pause.** Its machine is let go about 5 minutes after a turn ends, and the
  timer goes with it. So keep-warm bridges pauses up to about 9.5 minutes there, not 30 or 60. No refresh tries to
  keep a machine alive.
- **The session's reported cost leaves the refreshes out.** The result's `modelUsage` did not include them. A
  refresh reading 71,531 tokens costs about $0.0073 at list price ($0.10 a million cache reads, plus 54 input and 4
  output tokens).
- **Cost of these checks:** $0.55 at list price for the chat's turns, plus about $0.013 for the two refreshes. They
  ran on a subscription, so no money was charged per token.

## Not measured yet

- **The paired test of a 30-minute pause** (10 pairs, lean against every lever with keep-warm) was not run. The
  cloud lets the machine go after about 5 minutes, so it would have measured that rather than keep-warm. It needs
  Claude Code left open through the pause, as in a terminal.
- **The saving itself has not been measured.** The figures are from the replay, which assumes a chat's turns stay
  the same with and without keep-warm.
- **Plan quota:** whether a subscription's limits count a 5-minute write as cheaper than a 1-hour one is not
  measured. If they count them alike, 5-minute writes and their refreshes save nothing on the limit.
