# Junyir: make LLM calls cheaper while preserving quality

Junyir is a free, open-source toolkit that makes LLM calls cheaper while preserving quality, Claude Code first. Its Claude Code plugin leaves out
the tools and start-up text a new chat never uses, so every new chat starts about 6,000 tokens smaller, and it suggests one shared pass when
Claude starts many subagents. For independent questions it can send a batch in one request, check each answer and retry failed items one by one.
It also [connects to Codex](docs/guides/connections.md#codex) and other agents. The paired tests below measure the Claude Code plugin; savings
from the other integrations are not measured here.

**Measured in paired Claude Code chats** (the same task with and without the plugin, graded by hidden tests; Sonnet 5.6, at list price):

- **46.9% lower cost** over 155 projects (310 chats) on a setup full of unused connectors (46.4% lower bound), with **0 of 154 passes lost**.
- **41.1% lower cost** on a new user's first chats (12 chats, 33.6% lower bound), with 0 of 6 lost.
- Other setups save less: a lean setup saved 1.4% to 4.4% with the 1-hour cache and 23.2% to 25.3% with 5-minute cache writes ([every test, including the ones that saved little](#claude-code-plugin-paired-tests)). One model and public exercises; nobody unaffiliated has reproduced it yet.

![Cost of 155 coding projects at list price: $67.19 without Junyir, $35.69 with it, 46.9% lower.](docs/assets/cost-before-after.svg)

Install with one command (tested with Claude Code 2.1.358):

```sh
claude plugin install junyir --marketplace nmayp/junyir
```

In Claude Code on the web, add the marketplace `nmayp/junyir` at claude.ai/customize/plugins instead
([steps](docs/guides/connections.md#claude-code-plugin)).

[![Start Claude Code with junyir code, work as usual and see the savings report on exit](docs/assets/carpool.gif)](https://raw.githubusercontent.com/nmayp/junyir/main/docs/assets/carpool.mp4)

Select the animation for the 10-second video. It shows a simulated two-task session.

**Not sure it would help you?** Check your own past chats first. This installs nothing, changes nothing and sends nothing
(it needs [uv](https://docs.astral.sh/uv/)), and shows what each change would have saved or cost you:

```sh
uvx --from git+https://github.com/nmayp/junyir.git junyir plan
```

Two more read-only checks: `junyir usage` shows your [token usage by startup, subagents and long chats](docs/guides/claude-code-token-usage-startup-subagents-long-chats.md), and `junyir startup` finds [unused MCP servers and tools, with their token cost](docs/guides/claude-code-unused-mcp-servers-and-tools.md).

More: [what it changes in a chat, what it touches, the savings report and the band](docs/guides/overview.md) · [what uses up a usage limit, and what helps](docs/guides/claude-code-usage-limit.md) · [one chat or many](docs/guides/claude-code-one-session-or-fresh-sessions.md) · [one subagent per task](docs/guides/claude-code-subagent-cost.md).

## Results

### Claude Code plugin: paired tests

Fresh Claude Code cloud chats in pairs, the same task and model (Sonnet 5.6) in both, each graded by hidden tests. In the full run, the new projects and the long chains, one chat had Junyir's levers and one had none. In the lean-setup rows a lean setup is emulated: the baseline chat runs only `startup-audit` and `startup-text`, which keep the test setup's unused connector tools behind tool search and shorten its unused skill descriptions, and the other chat has every lever. Each design was frozen before its first chat.

| test | chats | saving at list price (one-sided 95% lower bound) | baseline passes lost |
| --- | ---: | --- | --- |
| [Full run](results/claude-code-full/README.md): 155 short projects, on a setup with many unused connectors | 310 | **46.9%** (46.4%); queued 46.6%, interactive 47.2% | 0 of 154 |
| [New projects](results/claude-code-concept/README.md): 6 exercises no earlier test used (v8) | 12 | **38.9%** (33.4%); queued 34.2%, interactive 42.4% | 0 of 6 |
| [Fresh chat, no history](results/claude-code-fresh/README.md): v8's projects on day one (v9) | 12 | **8.0%** (6.9%); queued 7.9%, interactive 8.1% | 0 of 6 |
| [Fresh chat, no history](results/claude-code-fresh/README.md): v8's projects on day one, start-up text cut on (v10) | 12 | **41.1%** (33.6%); queued 36.4%, interactive 44.5% | 0 of 6 |
| [Long chains](results/claude-code-universal/README.md), five exercises a chat, same setup (v5) | 20 | **35.6%** (31.4%) | 0 of 50 |
| Lean setup, every lever, 1-hour cache writes (v5) | 40 | 1.4% (−5.5%) long, 4.4% (2.5%) short | 0 of 60 |
| Lean setup, every lever, 5-minute cache writes as `junyir code` sets them (v6) | 40 | **23.2%** (16.4%) long, **25.3%** (22.4%) short | 0 of 59 |

- Over the 153 distinct projects of the full run and v8, none lost, the lost-pass rate is at most 1.94% (1.96% over the 151 new to the arm choice), under the 2% goal.
- No money was charged: the chats ran on a subscription. Plan quota was not read from the account; estimated from the tokens it is 47.5% for the full run.
- A new user's first chats: v9's day-one chats saved 8.0%, short of the 15% goal, because the start-up text cut needed a record of what you use. It now runs from the first chat, and v10's saved 41.1% (lower bound 33.6%) on the same projects, with no pass lost.
- On a lean setup the saving comes from the 5-minute cache, which costs more in pauses of 5 to 60 minutes. Junyir turns it off where your history shows such pauses, and then a lean setup saves 1.4% to 4.4% (v5, above).
- One model, and public exercises that are likely in its training data. Independent reproduction is pending until someone unaffiliated runs it.
- Check every figure on the seven plugin result pages for free, in seconds, with Python 3.9 or later and nothing to install: `git clone https://github.com/nmayp/junyir`, then `python3 results/claude-code-full/analyze.py` ([all the checks, and what they do not cover](results/README.md#check-every-figure)).

### Other tests

In a [test of 12 small Django fixes](docs/CLAUDE-CODE-RESULTS.md#public-benchmark-checks), one shared helper
cost **54.7% less per resolved issue** than a separate helper for each issue. The shared helper still cost
**50.2% more** than letting Claude Code handle the fixes directly. Each setup resolved 44 of 48 attempts.
[Saved results](bench/optimizer_lab/results/public-own-arm.json)

To compare Junyir’s settings with your usual shared chat, run the [local randomized experiment](docs/guides/session-measurement.md#local-experiment).

## More

For [independent questions](docs/guides/get-started.md#use-it-from-python), Junyir can send a batch in
one request, check each answer against its source and retry failed items individually.

- [Junyir in detail](docs/guides/overview.md) · [Session guide](docs/guides/session-measurement.md) · [Queue settings](docs/guides/session-measurement.md#local-experiment) · [Claude Code plugin](docs/guides/connections.md#claude-code-plugin)  · [The band and the plan](docs/guides/claude-code-band.md)
- [Connect another agent](docs/guides/connections.md) · [Codex](docs/guides/connections.md#codex) · [Cursor](docs/guides/connections.md#cursor) · [Gemini CLI](docs/guides/connections.md#gemini-cli) · [Python](docs/guides/get-started.md#use-it-from-python) · [Proxy](docs/guides/SERVE.md)
- [All guides](docs/README.md) · [Results and limits](docs/CLAUDE-CODE-RESULTS.md) · [Contributing](CONTRIBUTING.md) · [MIT license](LICENSE)
