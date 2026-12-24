---
name: claude-code-find-unused-mcp-servers-and-tools-token-cost
description: Claude Code plugin command that finds the MCP servers, tools, plugins and skills you have not used, with the tokens each one adds to the start of every chat, from your own session logs. Shows what could be switched off and changes nothing by itself. Part of the free, open-source Carpool plugin.
allowed-tools: Bash(carpool startup)
disable-model-invocation: true
---

Show this Carpool result verbatim.

!`carpool startup`

It lists each part of the start-up block with its tokens and how often you used it in the last 30 days. It changes
nothing: `carpool startup --apply` in a terminal switches off the unused parts, and `--restore` takes that back.
[Guide](https://github.com/nmayp/carpool/blob/main/docs/guides/claude-code-unused-mcp-servers-and-tools.md).

Part of [Carpool](https://github.com/nmayp/carpool), a free Claude Code plugin. Install it with `/plugin install carpool --marketplace nmayp/carpool`.
