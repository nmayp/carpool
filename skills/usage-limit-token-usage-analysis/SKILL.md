---
name: usage-limit-token-usage-analysis
description: See what uses up your Claude Code usage limit. An analysis of the token usage in your own past chats, with what each change (smaller start, fewer subagents, cache settings) would have saved or cost you. Installs nothing, changes nothing and sends nothing. Part of the free, open-source Carpool plugin.
allowed-tools: Bash(carpool plan)
disable-model-invocation: true
---

Show this Carpool result verbatim.

!`carpool plan`

It replays your own Claude Code chats on this computer and shows, lever by lever, what each change would have saved
or cost. It changes nothing. [What uses up a usage limit, and what helps](https://github.com/nmayp/carpool/blob/main/docs/guides/claude-code-usage-limit.md).
