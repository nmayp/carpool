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
