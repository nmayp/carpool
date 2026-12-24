---
name: claude-code-usage-limit-token-usage-analysis
description: Claude Code plugin command that shows what uses up your usage limit. An analysis of the token usage in your own past chats, with what each change (smaller start, fewer subagents, cache settings) would have saved or cost you. Installs nothing, changes nothing and sends nothing. Part of the free, open-source Carpool plugin.
allowed-tools: Bash(carpool plan)
disable-model-invocation: true
---

Show this Carpool result verbatim.

!`carpool plan`

It replays your own Claude Code chats on this computer and shows, lever by lever, what each change would have saved
or cost. It changes nothing. [What uses up a usage limit, and what helps](https://github.com/nmayp/carpool/blob/main/docs/guides/claude-code-usage-limit.md).

Part of [Carpool](https://github.com/nmayp/carpool), a free Claude Code plugin. Install it with `/plugin install carpool --marketplace nmayp/carpool`.
