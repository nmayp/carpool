# Claude Code token usage by startup, subagents and long chats

`carpool usage` reads the session logs Claude Code keeps on your computer (`~/.claude/projects/**/*.jsonl`) and splits their cost by cause: the start-up block, subagents,
and the context growth of long chats. It also says what helps for each one.

```sh
uvx --from git+https://github.com/nmayp/carpool.git carpool usage
```

```
 17%  subagents                                  do small tasks in the main chat, or give one subagent the whole list
  9%  start-up block: tools, skills, CLAUDE.md   turn off tools and servers you don't use
 17%  earlier conversation, read again           /clear when you change subject
 10%  sent again after a break                   finish or /clear before a long break
 27%  new files, tool output, messages           ask for quiet test output, read parts of big files
 19%  replies and thinking                       lower effort for easy work
```

That is one of our own computers over 30 days. `--days 7` looks at the last week. It only reads: no network, nothing written, and no text from your chats is
printed. It needs [uv](https://docs.astral.sh/uv/), and it is [one short program you can read](https://github.com/nmayp/carpool/blob/main/carpool/usage_split.py).
We make [Carpool](https://github.com/nmayp/carpool), which is free and open source.

## What each line counts

| Line | What is in it |
| --- | --- |
| subagents | every request a subagent made, its own start-up included |
| start-up block | the system prompt, tools, skills and `CLAUDE.md`, written once and read again by every request |
| earlier conversation, read again | the old messages and files of a long chat, read from the cache with every request |
| sent again after a break | the same text at full price, because the prompt cache had expired |
| new files, tool output, messages | what entered the chat for the first time |
| replies and thinking | what the model wrote |

Claude Code's own `/usage` shows, on a subscription, which share of the last day or week went to subagents, skills, plugins and each MCP server. It doesn't separate the start-up
block or old messages read again.

## What to do about the biggest line

- **Subagents:** in our test on 12 bug fixes, one subagent per fix cost 3.3 times as much as no subagent, with as many fixes solved. [The numbers](claude-code-subagent-cost.md)
- **Start-up block:** list the tools and MCP servers you load and never use, with their token cost, using `carpool startup`. [How it works, and what it saves](claude-code-unused-mcp-servers-and-tools.md)
- **Earlier conversation:** use `/clear` when the subject changes. For several small, related tasks, one chat still cost about half as much as a new chat for
  each. [The numbers](claude-code-one-session-or-fresh-sessions.md)

## What it doesn't show

- Shares are by API list price of December 2026. How a plan's limit counts usage isn't published.
- Only the logs on this computer count. Claude Code deletes them after 30 days by default, and chats in the cloud or on other computers aren't here.
- Models it has no price for are left out.
