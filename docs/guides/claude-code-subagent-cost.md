# One Claude Code subagent per task, or one for all of them? Cost measured on 12 bug fixes

For small fixes, the cheapest way was no subagent at all. If you do hand work off, give one subagent all the
tasks. That cost **54.7% less** than starting one subagent per task, with the same number of fixes solved.

| Six small fixes in one session | Claude Code itself | One helper for all six | One subagent each |
| --- | ---: | ---: | ---: |
| Cost per session, at list price | $0.24 | $0.36 | $0.79 |
| Compared with doing them itself | 1.0× | 1.5× | 3.3× |
| Tokens per session, cache reads included | 214,000 | 287,000 | 699,000 |
| Requests to the model | 8 | 12 | 38 |
| Fixes solved | 44 of 48 | 44 of 48 | 44 of 48 |

**What one subagent added:** about $0.09 and 81,000 tokens each, mostly cache reads. That is the difference
between the first and last columns, divided by six.

This page is written by the maker of [Carpool](https://github.com/nmayp/carpool), a free Claude Code plugin. Its
`/carpool:helper` command is the middle column.

## What to do

**1. See how much of your own usage goes to subagents, before you change anything.** Test runs before and after use up your limit, and two runs of the same task differ. This reads the chats you already had. It is the whole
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

If your subagent share is only a few percent, a rule about subagents won't save much, and the other lines show where to look.

**2. If the share is high, put this in `CLAUDE.md`:**

```
Do small, separate tasks yourself, one after another. If you use a subagent, give one subagent the whole list.
```

**You may not need the rule.** On 23 December 2026 we gave Claude Code 2.1.357 ten separate files to check and allowed subagents. In 16 sessions
out of 16 (12 with Claude Sonnet 5.6, 4 with Claude Opus 5.6) it did all ten itself, with the rule, with our plugin and with neither ([counts](https://github.com/nmayp/carpool/blob/main/docs/RESULTS.md)). An older version
started subagents on the same task in 3 sessions of 4. So go by your own share in step 1.

**3. After a week, check that Claude follows it.** A line in `CLAUDE.md` is advice, not a limit, and we couldn't measure how often it is followed: in our test there was nothing to stop. `python3 usage_split.py 7`
looks only at the last 7 days.

**If it isn't followed, or you want them out of your chat:** the [Carpool plugin](https://github.com/nmayp/carpool) reminds Claude at the moment it starts its third subagent
in three minutes, and `/carpool:helper` followed by your tasks gives them all to one subagent. It suggests, it never blocks:

```
/plugin install carpool --marketplace nmayp/carpool
```

## How it was measured

- 24 real Claude Code sessions, 8 for each column, in December 2026. Claude Code 2.1.341 with Claude Opus 5.5.
- 12 public [SWE-bench Verified](https://huggingface.co/datasets/princeton-nlp/SWE-bench_Verified) issues from
  Django, picked by a fixed rule and rated under 15 minutes each. Every session got six.
- Each fix was graded with the issue's own tests. Costs count every request of the session, subagents included.

[Raw results](https://github.com/nmayp/carpool/blob/main/bench/optimizer_lab/results/public-own-arm.json) ·
[Run it yourself for about $11](https://github.com/nmayp/carpool/blob/main/docs/guides/reproduce-public-test.md) ·
[All results, including the failed ones](https://github.com/nmayp/carpool/blob/main/docs/CLAUDE-CODE-RESULTS.md)

## What it doesn't show

- **The helper also worked at low effort.** Part of its saving may come from that, not only from sharing one subagent.
- **Only small fixes in one project.** Long or parallel work can be worth a subagent. This didn't test it.
- **Dollars, not your plan's limit.** How a subscription counts usage isn't published, so the limit may move
  differently.
- **The "itself" sessions ran about 1.5 hours after the others,** not at the same time.
- **One version of Claude Code and one model.** Newer versions can start subagents differently.
