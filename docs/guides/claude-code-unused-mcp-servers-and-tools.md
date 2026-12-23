# Find unused MCP servers and tools in Claude Code, with their token cost

`carpool startup` audits what Claude Code loads at the start of every chat. For each MCP server, built-in tool, agent, skill and plugin it shows the token
cost and how many times you used it in the last 30 days, from the session logs on your computer. Parts with zero uses are the ones you pay for and never call.

```sh
uvx --from git+https://github.com/nmayp/carpool.git carpool startup
```

```
Start-up block: about 23,725 tokens, read again by every model call
part                  tokens  used  action
tool Workflow          1,609     0  switch off
tool ScheduleWakeup    1,235     0  switch off
tool SendUserFile        845     1  kept: used
```

It ends with the share of **your own** recent cost that switching the unused parts off would have saved. It changes nothing and sends nothing. Add `--apply` to
switch them off in your Claude Code settings, and `--restore` to put them back. It needs [uv](https://docs.astral.sh/uv/) and Claude Code, and the audit is
[one file you can read](https://github.com/nmayp/carpool/blob/main/carpool/startup_audit.py). We make [Carpool](https://github.com/nmayp/carpool), which is free and open source.

| To see | Use |
| --- | --- |
| How big each part of the context is right now | `/context` in Claude Code |
| Which plugins you haven't used recently | the Installed tab of `/plugin` |
| Which share of usage went through each MCP server in the last day or week | `/usage`, on a subscription |
| Token cost and number of uses side by side, for every tool, server and skill it could switch off | `carpool startup` |

**An unused MCP server usually costs little.** Claude Code loads MCP tool definitions only when needed by default, so a server you never call costs its tool names
and instructions. If you turned tool search off, it costs its full definitions. Token counts are estimated from the size of each part.

## How much does switching them off save?

**20% of the cost in short, one-task chats** (90% range 9% to 33%), with no fewer tasks solved: 17 of 24 against 16 of 24. **In long chats, expect about 2%.**
We ran 72 Claude Code sessions on 12 public GitHub issues.

| | Normal | Unused tools off |
| --- | ---: | ---: |
| Block Claude Code sends with every call | 20,529 tokens | 13,506 tokens |
| Issues solved | 16 of 24 | 17 of 24 |
| Cost for all 24 sessions | $4.28 | $3.65 |

**What was off:** the built-in tools `Workflow`, `ScheduleWakeup`, `ReportFindings` and `ListAgents`, and long skill descriptions. **MCP servers were not part of the test.**

**Why long chats save less:** the block is the same size, but your messages and files grow past it.

**Don't copy our list.** Which tools you never use depends on how you work, and a blocked tool is one Claude can't use when you need it: without `Workflow`
there are no multi-agent workflows, and without `ScheduleWakeup` no self-paced loops. The command keeps everything you used.

## How it was measured

Claude Code 2.1.348 with Claude Opus 5.5, 12 [SWE-bench Verified](https://huggingface.co/datasets/princeton-nlp/SWE-bench_Verified) issues, two tries per issue and setup, graded with
the issues' own tests. The plan was fixed before the run. The test setup also asked for short replies; replies didn't get shorter, so the saving comes from the smaller block.
Costs are API list prices, not percent of a plan's limit. The 2% for long chats is a projection on 13 public chats, not a measurement.
[Raw results](https://github.com/nmayp/carpool/blob/main/results/savings/r62-startup-trim.json).
