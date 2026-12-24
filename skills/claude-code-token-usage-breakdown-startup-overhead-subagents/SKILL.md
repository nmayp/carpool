---
name: claude-code-token-usage-breakdown-startup-overhead-subagents
description: Claude Code plugin command that shows a token usage breakdown from your own session logs. Gives the share that goes to startup overhead (system prompt, tools, MCP servers, skills, CLAUDE.md), to subagents, to long chats and to breaks, with one thing to try for each. Reads files on your computer and sends nothing. Part of the free, open-source Carpool plugin.
allowed-tools: Bash(carpool usage)
disable-model-invocation: true
---

Show this Carpool result verbatim.

!`carpool usage`

It reads the Claude Code chats of the last 30 days on this computer and sends nothing.
[How to read it](https://github.com/nmayp/carpool/blob/main/docs/guides/claude-code-token-usage-startup-subagents-long-chats.md).

Part of [Carpool](https://github.com/nmayp/carpool), a free Claude Code plugin. Install it with `/plugin install carpool --marketplace nmayp/carpool`.
