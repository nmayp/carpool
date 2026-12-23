# One Claude Code chat for several small tasks, or a new chat for each?

**One chat cost about half as much**, and every fix passed in both. That is for 4 to 6 small, related fixes in a row. We make
[Carpool](https://github.com/nmayp/carpool), a free plugin, so read this as the maker's own test.

| Test | Chats | Fixes per chat | One chat instead of one each | Fixes that passed |
| --- | ---: | ---: | ---: | ---: |
| [First](https://github.com/nmayp/carpool/blob/main/results/savings/r78-opus-main-chats.json) | 4 | 6 | **51% less** (47% to 56%) | 24 of 24 |
| [Second](https://github.com/nmayp/carpool/blob/main/results/savings/r80-opus-main-chats-v4.json) | 3 | 4 | **50% less** (42% to 56%) | 12 of 12 |

**Why:** a new chat pays for the start again (13,000 tokens in this test, 20,000 or more normally) and looks around the project before it works. Alone, a fix took 4 or 5 model
calls. In a chat that already knew the project it took 3.

**When to start a new chat anyway:** the next task has nothing to do with the last one, the chat has grown long, or you were away long enough for the cache to
expire (5 minutes or 1 hour, depending on your setup). Then every call carries history you don't need. We didn't measure where it turns around.

## Which side are you on? Check your own chats

Two lines decide it: `start-up block` grows when you open many chats, and `earlier conversation, read again` grows when chats get long. This shows both for your last 30 days. It is the whole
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

If the start-up block is the bigger of the two, put more small tasks in one chat. If it is the conversation, use `/clear` sooner.

## How it was measured

Small made-up bugs in a Python package, Claude Opus 5.5 in Claude Code 2.1.350, API list prices. The same fixes were also run alone, one chat each, to get the real
difference. 7 chats is a small sample, and big or unrelated tasks can behave differently.
