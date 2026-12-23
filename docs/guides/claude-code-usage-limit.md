# Claude Code usage limit: what uses it up and what helps, measured

Every message, tool call and subagent makes Claude Code read its context again. So the biggest savings come from
starting fewer contexts and making each one smaller, not from shorter prompts or replies.

We make [Carpool](https://github.com/nmayp/carpool), a free, open source Claude Code plugin, so read this as the maker's own
tests. The raw results are linked below.

## What we measured

| Change | What we measured | Effect on cost |
| --- | --- | ---: |
| Don't start one subagent per small fix | 24 sessions, 12 public bug fixes, same 44 of 48 solved | one subagent each cost **3.3×** as much as Claude Code doing them itself |
| If you want them out of your chat, give **one** subagent the whole list | same test | **55% less** than one subagent each |
| Give small tasks to one chat, not a new chat each | 7 chats of 4 to 6 small fixes, against one new chat per fix | **about 50% less** |
| Start with a smaller context: turn off tools you don't use | 72 one-task sessions on 12 public issues, 17 of 24 solved against 16 of 24 | **20% less** (90% range 9% to 33%) |
| Lower the effort setting | same test | 15% less again, but it solved the fewest: 15 of 24 |
| Ask for short replies | same test | **no saving**: replies got 7% longer |

Costs are at API list price and count every request, subagents included. Anthropic doesn't publish how a plan's limit
counts usage, so your limit may move differently.

## What to do

**1. See where your own usage goes.** `/usage` shows totals and, on a subscription, the share of subagents and MCP servers. This splits the last 30 days by cause, so you know which of the changes below is worth it for you. It is the whole
program: standard library, no network, writes nothing. Save it as `usage_split.py` and run `python3 usage_split.py`
([same file on GitHub](https://github.com/nmayp/carpool/blob/main/carpool/usage_split.py)):

```python
"""Where does your Claude Code usage go? Reads the chats on this computer (last 30 days, or: usage_split.py 7).
Standard library only. No network, writes nothing, prints no text from your chats. github.com/nmayp/carpool, MIT."""
import json, sys, time
from datetime import datetime
from pathlib import Path

WRITE_5M, WRITE_1H, OUTPUT = 1.25, 2.0, 5.0  # price of a token, against one plain input token
# USD per million tokens, December 2026: plain input, and input read from the cache
PRICE = {"haiku": (0.10, 0.01), "sonnet": (2.0, 0.10), "opus": (4.0, 0.20), "fable": (8.0, 0.20)}
SMALLER = 6000  # tokens the Carpool plugin leaves out at the start of a chat: 6,269 measured in an empty setup
cost = dict.fromkeys(("start", "history", "again", "new", "replies", "subagents"), 0.0)
chats = less = 0
since = time.time() - float((sys.argv + [30, 30])[1]) * 86400

for path in (Path.home() / ".claude" / "projects").rglob("*.jsonl"):
    seen, start, before = set(), 0, 0
    for line in path.open(encoding="utf-8", errors="replace"):
        try:
            event = json.loads(line)
            message = event["message"]
            use, name = message["usage"], message["model"]
            when = datetime.fromisoformat(event["timestamp"].replace("Z", "+00:00")).timestamp()
        except (ValueError, KeyError, TypeError):
            continue
        price, cached = next((p for family, p in PRICE.items() if family in name), (0, 0))
        if when < since or message.get("id") in seen or not price:
            continue
        seen.add(message.get("id"))  # one reply is saved on several lines
        read, written = use.get("cache_read_input_tokens") or 0, use.get("cache_creation_input_tokens") or 0
        hour = (use.get("cache_creation") or {}).get("ephemeral_1h_input_tokens") or 0
        plain, context = use.get("input_tokens") or 0, (use.get("input_tokens") or 0) + read + written
        sent = (plain + hour * WRITE_1H + (written - hour) * WRITE_5M) * price
        replies = (use.get("output_tokens") or 0) * OUTPUT * price
        if "subagents" in path.parts:
            cost["subagents"] += read * cached + sent + replies
            continue
        chats += not start
        start = start or context                                  # what the first request already carried
        repeated = min(1, max(0, min(before, context) - read) / (written + plain or 1))
        cost["again"] += sent * repeated                          # sent before, but no longer in the cache
        cost["start" if not before else "new"] += sent * (1 - repeated)
        cost["start"] += min(read, start) * cached
        less += ((0 if before else sent) + min(read, start) * cached) * min(1, SMALLER / (start or 1))
        cost["history"] += max(0, read - start) * cached
        cost["replies"] += replies
        before = context

total = sum(cost.values()) or 1
for key, what, helps in (
        ("subagents", "subagents", "do small tasks in the main chat, or give one subagent the whole list"),
        ("start", "start-up block: tools, skills, CLAUDE.md", "turn off tools and servers you don't use"),
        ("history", "earlier conversation, read again", "/clear when you change subject"),
        ("again", "sent again after a break", "finish or /clear before a long break"),
        ("new", "new files, tool output, messages", "ask for quiet test output, read parts of big files"),
        ("replies", "replies and thinking", "lower effort for easy work")):
    print(f"{cost[key] / total:4.0%}  {what:42} {helps}")
print(f"\nThe free Carpool plugin makes every new chat start about {SMALLER:,} tokens smaller. In your {chats} chats that would "
      f"have saved {less / total:.0%}.")
print("To install it, type in Claude Code: /plugin install carpool --marketplace nmayp/carpool" if less > total / 50
      else "That is too little to install it for.")
```

```
 17%  subagents                                  do small tasks in the main chat, or give one subagent the whole list
  9%  start-up block: tools, skills, CLAUDE.md   turn off tools and servers you don't use
 17%  earlier conversation, read again           /clear when you change subject
 10%  sent again after a break                   finish or /clear before a long break
 27%  new files, tool output, messages           ask for quiet test output, read parts of big files
 19%  replies and thinking                       lower effort for easy work

The free Carpool plugin makes every new chat start about 6,000 tokens smaller. In your 283 chats that would have saved 2%.
That is too little to install it for.
```

That is one of our own computers. Shares are by API list price; how a plan's limit counts usage isn't published.

The biggest line is where to start.

**2. Stop the one-subagent-per-task habit.** Put this in your `CLAUDE.md`:

```
Do small, separate tasks yourself, one after another. If you use a subagent, give one subagent the whole list.
```

**3. Turn off what you load and never use**, if the start-up block is a big line in step 1. `/mcp` turns servers off. To list the tools and servers
you never used in 30 days, run `uvx --from git+https://github.com/nmayp/carpool.git carpool startup` ([what it does](claude-code-unused-mcp-servers-and-tools.md)).

**4. Queue small tasks in one chat** instead of opening a new one for each. Use `/clear` when you move to something else.

**5. After a week, run step 1 again** as `python3 usage_split.py 7`, so it looks only at the days since then. If its last lines say a
smaller start would have saved you something, the [Carpool plugin](https://github.com/nmayp/carpool) does step 3 for you and keeps the tools you use: `/plugin install carpool --marketplace nmayp/carpool`.

## How it was measured

- **Subagents:** Claude Code 2.1.341, Claude Opus 5.5, 8 sessions per setup, six Django issues from
  [SWE-bench Verified](https://huggingface.co/datasets/princeton-nlp/SWE-bench_Verified) each, graded with the issues' own tests.
  [Page](https://github.com/nmayp/carpool/blob/main/docs/guides/claude-code-subagent-cost.md) ·
  [raw results](https://github.com/nmayp/carpool/blob/main/bench/optimizer_lab/results/public-own-arm.json)
- **Smaller start:** Claude Code 2.1.348, 12 SWE-bench Verified issues, two tries per issue and setup. The plan was fixed before the run.
  [Raw results](https://github.com/nmayp/carpool/blob/main/results/savings/r62-startup-trim.json)
- **One chat or many:** small made-up bug fixes, Claude Opus 5.5.
  [Four chats](https://github.com/nmayp/carpool/blob/main/results/savings/r78-opus-main-chats.json) ·
  [three more](https://github.com/nmayp/carpool/blob/main/results/savings/r80-opus-main-chats-v4.json)

## What this doesn't show

- Only bug fixes in Python projects. Large or parallel work can be worth a subagent.
- The numbers are dollars, not percent of a weekly limit.
- Tool lists differ by version and account, so your start-up block will differ.
