"""Replay recorded Claude Code conversations under Carpool's levers, offline: no model calls, cost only.

    carpool session simulate                      # every conversation under ~/.claude/projects
    carpool session simulate LOG.jsonl ... --json

Each conversation's model calls are rebuilt from its own log: when each call happened, how large its context was,
which tool results entered it and how long the output was. One cache model then prices the same calls under each
policy, so the percentages compare like with like:

* cache lifetime per request: always 5 minutes, always 1 hour, `adaptive` (1 hour while this conversation's last
  pause between turns was over 5 minutes) and `oracle` (the cheaper lifetime for the next gap, a bound only);
* keep-warm resends through breaks of up to 4 hours;
* startup trim (a fixed number of tokens off every call, skipped when the conversation used a trimmed tool);
* tool-output grouping (`tool_output.replace` run on the recorded outputs);
* clearing old tool results once the context passes a size (Anthropic's `clear_tool_uses` context edit), which
  breaks the cache from the first cleared result onwards.

Model and limits, stated in every report: each call is priced at its own model's list prices (carpool/claude_prices.py: a
5-minute write 1.25 times input, a 1-hour write 2, output 5, a cache read 0.025 to 0.1 by model), in units of Claude
Opus 5.5's input price, so chats on different models add up in dollars. A request's lifetime applies to its whole cached prefix. Tool
result sizes are bytes / 3.6, capped by the context growth seen in the log. Compactions happen where the log has
them. Nothing here measures quality; a cleared result is charged as fetched again in part (REREAD), the share the paired
check saw when every cleared file was asked about.
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Iterable, Optional

from . import claude_prices as prices, savings, tool_output
from .holdout_arm import TRIM_TOOLS

READ, W5, W1, OUT = prices.STANDARD_READ, prices.W5, prices.W1, prices.OUT  # READ: a call with no model
TTL = {"5m": 300.0, "1h": 3600.0}
KEEP_EVERY, KEEP_MAX = 55 * 60.0, 4 * 3600.0
# keep-warm (the plugin, on the 5-minute cache): a fork every WARM_EVERY while the main thread waits on a long tool call,
# WARM_MAX in one call at most. Never while the chat is idle: that was measured and lost (results/keep-warm).
WARM_EVERY, WARM_MAX = 270.0, 12
CHARS_PER_TOKEN = 3.6
TRIMMED = set(TRIM_TOOLS)
# The share of cleared tool output the model fetches again, paid as one more request and that part written back. The
# clear-cold paired check (results/clear-cold/README.md) asked about every cleared file: its three cleared chats fetched
# back 38%, 48% and 54% of the cleared characters, counting what they re-read of files still whole; rounded up.
REREAD = 0.5
TRIM_TOKENS = 6380  # four tools and shorter skill descriptions: 6,383 tokens on real Claude Code 2.1.352 requests (holdout_arm)
USD_PER_UNIT = 4e-6  # the unit: Claude Opus 5.5's input price per token
# The plan meter's weights per input token, fit from plan-meter readings (results/savings/README.md): cache read and
# output; input and 5-minute cache writes count 1, a 1-hour write PLAN_W1H (results/plan-meter/README.md).
PLAN_READ, PLAN_OUT = savings.load_calibration()["plan_point"]
PLAN_W1H = (savings.load_calibration().get("plan_write_1h") or [1.86])[0]


@dataclass
class Item:
    tokens: int
    saved: int = 0          # tokens grouping removes
    pos: int = 0            # where it starts in the context, in log coordinates
    cleared_at: Optional[int] = None


@dataclass
class Call:
    t: float
    context: int
    out: int
    written_1h: int
    written: int
    cr: int = 0
    items: list = field(default_factory=list)
    end_turn: bool = False
    new_segment: bool = False
    uses: list = field(default_factory=list)  # (tool name, short target) of the tool calls this call made
    rr: float = READ        # a cache read's price on this call's model, as a share of its input price
    price: float = 1.0      # this call's input price, in USD_PER_UNIT (a model the price table does not name: 1)


def priced(model, context: int) -> tuple:
    """(rr, price) of a call to `model` with `context` prompt tokens."""
    usd = prices.input_usd(model, context)
    return prices.read_ratio(model), (round(usd / USD_PER_UNIT, 12) if usd else 1.0)


@dataclass
class Policy:
    name: str
    ttl: str = "base"            # base, 5m, 1h, adaptive, oracle
    keepalive: bool = False
    warm: bool = False           # keep-warm: refreshes of the 5-minute cache in long tool calls (hooks/register.tsx keepWarm)
    trim: int = 0                # tokens off the tool list: the start-up block no longer matches what other chats cached
    group: bool = False
    text: int = 0                # tokens off the start-up text that follows the tool list and system prompt
    clear: Optional[tuple] = None  # (trigger tokens, keep last N results, clear at least tokens)


def _time(stamp: str) -> float:
    return datetime.fromisoformat(stamp.replace("Z", "+00:00")).timestamp()


def load(path: Path) -> Optional[dict]:
    """The calls of one conversation's main thread, or None when the log has fewer than two."""
    sidechain = "subagents" in Path(path).parts  # a subagent's own log is all sidechain
    uses, calls, seen, pending, used = {}, [], {}, [], set()
    issued, agents, prompts, meta, index = {}, [], [], {}, {}
    compacted = False
    for line in Path(path).read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            e = json.loads(line)
        except ValueError:
            continue
        if not isinstance(e, dict) or (e.get("isSidechain") and not sidechain):
            continue
        m = e.get("message") if isinstance(e.get("message"), dict) else {}
        for k in ("entrypoint", "cwd", "sessionId", "agentId"):
            if isinstance(e.get(k), str) and k not in meta:
                meta[k] = e[k]
        if e.get("type") == "system" and e.get("subtype") == "compact_boundary":
            compacted = True
        if e.get("type") == "assistant":
            content = m.get("content") if isinstance(m.get("content"), list) else []
            tool_uses = [b for b in content if isinstance(b, dict) and b.get("type") == "tool_use"]
            for b in tool_uses:
                uses[b.get("id")] = b
                used.add(b.get("name"))
            ident = m.get("id")
            if ident in seen:
                call = seen[ident]
                call.end_turn = m.get("stop_reason") == "end_turn" or call.end_turn
            else:
                if not isinstance(m.get("usage"), dict) or m.get("model") == savings.SYNTHETIC or "timestamp" not in e:
                    continue
                try:
                    u = savings._usage(m["usage"])
                except ValueError:
                    continue
                ctx = u["inp"] + u["cr"] + u["cw"]
                rr, price = priced(m.get("model"), ctx)
                call = Call(t=_time(e["timestamp"]), context=ctx, out=u["out"],
                            written_1h=u["cw1h"], written=u["cw"], cr=u["cr"], items=pending,
                            end_turn=m.get("stop_reason") == "end_turn", new_segment=compacted, rr=rr, price=price)
                seen[ident], index[ident] = call, len(calls)
                calls.append(call)
                pending, compacted = [], False
            for b in tool_uses:
                call.uses.append((str(b.get("name")), target(b.get("input"))))
                issued[b.get("id")] = index[ident]
        elif e.get("type") == "user" and isinstance(m.get("content"), str):
            if "timestamp" in e and not e.get("isMeta") and not m["content"].startswith("<"):
                prompts.append(_time(e["timestamp"]))  # a typed prompt (tags mark commands and their output)
        elif e.get("type") == "user" and isinstance(m.get("content"), list):
            if not any(isinstance(b, dict) and b.get("type") == "tool_result" for b in m["content"]) \
                    and "timestamp" in e and not e.get("isMeta"):
                prompts.append(_time(e["timestamp"]))
            result = e.get("toolUseResult")
            for b in m["content"]:
                if isinstance(b, dict) and b.get("type") == "tool_result" and isinstance(result, dict) \
                        and result.get("agentId") and b.get("tool_use_id") in issued:
                    agents.append((issued[b.get("tool_use_id")], str(result["agentId"])))
            for b in m["content"]:
                if not (isinstance(b, dict) and b.get("type") == "tool_result"):
                    continue
                size = len(json.dumps(b.get("content"), ensure_ascii=False).encode())
                saved = 0
                use = uses.get(b.get("tool_use_id"))
                if use and isinstance(result, dict):
                    event = {"hook_event_name": "PostToolUse", "tool_name": use.get("name"),
                             "tool_input": use.get("input"), "tool_response": result}
                    try:
                        out = tool_output.replace(event)
                    except Exception:  # a log shape the hook does not know: leave it as recorded
                        out = None
                    if out:
                        key = "stdout" if use.get("name") == "Bash" else "content"
                        before = len(result[key].encode())
                        saved = before - len(out["hookSpecificOutput"]["updatedToolOutput"][key].encode())
                pending.append(Item(tokens=int(size / CHARS_PER_TOKEN), saved=int(max(saved, 0) / CHARS_PER_TOKEN)))
    if len(calls) < 2:
        return None
    prev = 0
    for c in calls:
        if c.new_segment or c.context < 0.6 * prev:
            c.new_segment, prev = True, 0
        room, pos = max(c.context - prev, 0), prev
        for it in c.items:  # results enter after the previous context; never more than the context grew
            it.tokens = min(it.tokens, room)
            it.saved = min(it.saved, it.tokens)
            it.pos, pos, room = pos, pos + it.tokens, room - it.tokens
        prev = c.context
    total_1h = sum(c.written_1h for c in calls)
    return {"calls": calls, "base_ttl": "1h" if total_1h * 2 > sum(c.written for c in calls) else "5m",
            "trimmed_tools_used": bool(used & TRIMMED), "agents": agents, "prompts": prompts, "meta": meta}


DATA = (".csv", ".tsv", ".json", ".jsonl", ".ndjson", ".parquet", ".xlsx", ".xls", ".xml", ".sqlite", ".db", ".log")


def target(inp) -> str:
    """A short key for what a tool call worked on (a file, a pattern, the head of a command), kept in memory only."""
    if not isinstance(inp, dict):
        return ""
    for k in ("file_path", "path", "notebook_path", "pattern", "url", "subagent_type"):
        if isinstance(inp.get(k), str):
            return inp[k][:200]
    cmd = inp.get("command")
    if isinstance(cmd, str):
        return " ".join(cmd.split()[:6])[:200]
    return ""


def _ttl(policy: Policy, base: str, calls: list, i: int, effective: list, last_pause: float) -> str:
    if policy.ttl in ("5m", "1h"):
        return policy.ttl
    if policy.ttl == "base":
        return base
    if policy.ttl == "adaptive":
        return "1h" if last_pause > TTL["5m"] else "5m"
    # oracle: the lifetime that prices this write and the next call lower, knowing the next gap
    if i + 1 >= len(calls):
        return "5m"
    gap = calls[i + 1].t - calls[i].t
    if gap <= TTL["5m"]:
        return "5m"
    if gap > TTL["1h"] and not policy.keepalive:
        return "5m"
    write = max(effective[i] - (effective[i - 1] if i else 0), 0)
    return "1h" if (W1 - W5) * write < (W5 - calls[i].rr) * effective[i] else "5m"


def _warm(gap: float) -> tuple:
    """keep-warm over one long tool call: (refreshes made, whether the cache is still there after `gap` seconds). A
    refresh goes WARM_EVERY after the last read and keeps the cache 5 minutes more, WARM_MAX at most."""
    n = 0
    while n < WARM_MAX and gap > TTL["5m"] + n * WARM_EVERY:
        n += 1
    return n, gap <= TTL["5m"] + n * WARM_EVERY


# A memory gap: where a chat starts over, its cache gone whatever the cache's lifetime (a pause past the longest one) or
# its context compacted. The calls between two gaps are one chat for counting and for the replay's range; the replay
# itself still runs over the whole file, so a lever that bridges a pause (keep-warm) keeps its saving.
GAP = TTL["1h"]


def starts(conv: dict) -> list:
    """The index of each chat's first call in one transcript: 0, then every call after a memory gap."""
    calls = conv["calls"]
    return [0] + [i for i in range(1, len(calls)) if calls[i].new_segment or calls[i].t - calls[i - 1].t > GAP]


def chats(conv: dict) -> int:
    return len(starts(conv))


def simulate(conv: dict, policy: Policy) -> dict:
    calls, base = conv["calls"], conv["base_ttl"]
    trim = policy.trim if not conv["trimmed_tools_used"] else 0
    trim_all = trim + policy.text
    trigger, keep, at_least, cold_only = policy.clear or (math.inf, 0, 0, False)
    cleared: dict = {}  # id(item) -> call index it was cleared at

    def gone(it, i):  # tokens of a result no longer in the context at call i
        if id(it) in cleared and cleared[id(it)] <= i:
            return it.tokens
        return it.saved if policy.group else 0

    units = {"read": 0.0, "write": 0.0, "out": 0.0, "keepalive": 0.0}
    plan = 0.0  # the same calls in plan-meter units
    seg, effective = [], []
    cached, ttl_prev, last_pause, resends, clearings = 0, base, 0.0, 0, 0
    back = 0.0  # tokens of cleared results fetched again (REREAD), in the context until the next compaction
    heads = set(starts(conv))
    pieces: list = []  # each chat's [units, plan units]: what its calls cost, a keep-warm before its first call too
    for i, c in enumerate(calls):
        if i in heads:
            pieces.append([sum(units.values()), plan])
        if c.new_segment:
            seg, back = [], 0.0
        seg.extend(c.items)
        cold = i == 0 or c.new_segment
        if i == 0:
            # the start-up block may already be cached by an earlier conversation; a chat whose tool list was cut
            # sends another block, which nobody else cached (measured in paired cloud chats: one with a cut tool list
            # read 0 of the 64.5k that the uncut chats read)
            avail = 0 if trim else c.cr
        else:
            last = calls[i - 1]  # the call whose cache a keep-alive or keep-warm refresh reads
            gap = c.t - last.t
            if calls[i - 1].end_turn:
                last_pause = gap
            avail = cached
            if gap > TTL[ttl_prev]:
                if policy.keepalive and ttl_prev == "1h":
                    # a resend every KEEP_EVERY while nobody writes, for KEEP_MAX at most: a longer pause pays for
                    # them all and still finds the cache gone
                    n = int(min(gap, KEEP_MAX) // KEEP_EVERY)
                    units["keepalive"] += n * cached * last.rr * last.price
                    plan += n * cached * PLAN_READ
                    resends += n
                    if gap > KEEP_MAX:
                        avail, cold = 0, True
                elif policy.warm and ttl_prev == "5m" and not calls[i - 1].end_turn:
                    # a long tool call: Claude Code runs it and waits, and its result always comes back
                    n, kept = _warm(gap)
                    units["keepalive"] += n * cached * last.rr * last.price
                    plan += n * cached * PLAN_READ
                    resends += n
                    if not kept:
                        avail, cold = 0, True
                else:
                    avail, cold = 0, True
            if c.new_segment:
                avail = min(avail, c.cr)  # after a compaction only the start-up block is still cached
        size = c.context - trim_all - sum(gone(it, i) for it in seg) + back
        if size > trigger and (cold or not cold_only):
            open_items = [it for it in seg if id(it) not in cleared]
            open_items = open_items[:len(open_items) - keep] if keep else open_items
            gain, chosen = 0, []
            for it in open_items:
                if gain >= at_least and not cold_only:
                    break
                gain += it.tokens - gone(it, i)
                chosen.append(it)
            if chosen and gain >= at_least:
                first = min(it.pos for it in chosen)
                avail = min(avail, max(first - trim_all - sum(gone(it, i) for it in seg if it.pos < first), 0))
                for it in chosen:
                    cleared[id(it)] = i
                size -= gain
                clearings += 1
                if REREAD:  # the model fetches part of it again: one more request, and that part back in the context
                    units["read"] += size * c.rr * c.price
                    plan += size * PLAN_READ
                    back += REREAD * gain
                    size += REREAD * gain
        size = max(size, 1)
        effective.append(size)
        read = min(avail, size)
        ttl = _ttl(policy, base, calls, i, effective, last_pause)
        units["read"] += read * c.rr * c.price
        units["write"] += (size - read) * (W1 if ttl == "1h" else W5) * c.price
        units["out"] += c.out * OUT * c.price
        plan += read * PLAN_READ + (size - read) * (PLAN_W1H if ttl == "1h" else 1) + c.out * PLAN_OUT
        cached, ttl_prev = size, ttl
    if policy.keepalive and calls and ttl_prev == "1h":  # after the last call the resends go on: nothing says it is the last
        n = int(KEEP_MAX // KEEP_EVERY)
        units["keepalive"] += n * cached * calls[-1].rr * calls[-1].price
        plan += n * cached * PLAN_READ
        resends += n
    ends = [p[:] for p in pieces[1:]] + [[sum(units.values()), plan]]
    pieces = [[e[0] - p[0], e[1] - p[1]] for p, e in zip(pieces, ends)]
    return {"units": sum(units.values()), "plan_units": plan, "parts": units, "resends": resends, "cleared": clearings,
            "pieces": pieces}


def policies(trim: int = TRIM_TOKENS) -> list[Policy]:
    out = [Policy("client default"), Policy("5m always", ttl="5m"), Policy("1h always", ttl="1h"),
           Policy("adaptive lifetime", ttl="adaptive"), Policy("lifetime oracle (bound)", ttl="oracle"),
           Policy("keep-warm resends", ttl="1h", keepalive=True), Policy("startup trim", trim=trim),
           Policy("output grouping", group=True)]
    for trigger in (60_000, 100_000, 150_000):
        for at_least in (20_000, 50_000):
            out.append(Policy(f"clear tool results >{trigger // 1000}k, min {at_least // 1000}k",
                              clear=(trigger, 3, at_least, False)))
    for trigger in (30_000, 60_000):
        out.append(Policy(f"clear tool results on a cold cache >{trigger // 1000}k", clear=(trigger, 3, 1, True)))
    return out


def combined(ttl: str, best_clear: Optional[Policy], trim: int = TRIM_TOKENS) -> Policy:
    """Every lever a relay could apply without knowing the future: the lifetime rule only if it beat the client
    default, and the best clearing rule only if it saved anything."""
    parts = (["adaptive lifetime"] if ttl == "adaptive" else []) + ["trim", "grouping"]
    parts += [best_clear.name] if best_clear else []
    return Policy("all: " + " + ".join(parts), ttl=ttl, trim=trim, group=True,
                  clear=best_clear.clear if best_clear else None)


def conversations(paths: Iterable[Path], subagents: bool = True) -> list[tuple[Path, dict]]:
    found = []
    for p in paths:
        p = Path(p)
        files = sorted(p.rglob("*.jsonl")) if p.is_dir() else [p]
        for f in files:
            if not subagents and "subagents" in f.parts:
                continue
            try:
                conv = load(f)
            except (OSError, ValueError, KeyError, TypeError):
                continue
            if conv:
                found.append((f, conv))
    return found


def observed(conv_path: Path) -> float:
    """List-price units the log reports, at its own write lifetimes."""
    seen, units = set(), 0.0
    for line in Path(conv_path).read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            e = json.loads(line)
        except ValueError:
            continue
        m = e.get("message") if isinstance(e, dict) and isinstance(e.get("message"), dict) else {}
        if e.get("type") != "assistant" or (e.get("isSidechain") and "subagents" not in Path(conv_path).parts) or m.get("id") in seen or not isinstance(m.get("usage"), dict):
            continue
        if m.get("model") == savings.SYNTHETIC:
            continue
        seen.add(m.get("id"))
        try:
            u = savings._usage(m["usage"])
        except ValueError:
            continue
        rr, price = priced(m.get("model"), u["inp"] + u["cr"] + u["cw"])
        units += (u["inp"] + u["cr"] * rr + u["cw1h"] * W1 + (u["cw"] - u["cw1h"]) * W5 + u["out"] * OUT) * price
    return units


def report(paths: Iterable[Path], *, subagents: bool = True, trim: int = TRIM_TOKENS) -> dict:
    convs = conversations(paths, subagents)
    if not convs:
        raise ValueError("no Claude Code conversation with two or more model calls found")
    pols = policies(trim)
    base = [simulate(c, Policy("client default"))["units"] for _, c in convs]
    rows, by_policy = [], {}
    for pol in pols:
        res = [simulate(c, pol) for _, c in convs]
        by_policy[pol.name] = res
    total_base = sum(base)
    cost = lambda name: sum(r["units"] for r in by_policy[name])
    clears = [p for p in pols if p.clear]
    best = min(clears, key=lambda p: cost(p.name)) if clears else None
    best = best if best and cost(best.name) < total_base else None
    allp = combined("adaptive" if cost("adaptive lifetime") < total_base else "base", best, trim)
    by_policy[allp.name] = [simulate(c, allp) for _, c in convs]
    pols.append(allp)
    for pol in pols:
        res = by_policy[pol.name]
        per = [1 - r["units"] / b for r, b in zip(res, base) if b > 0]
        rows.append({"policy": pol.name, "saving": round(1 - sum(r["units"] for r in res) / total_base, 4),
                     "median_conversation": round(sorted(per)[len(per) // 2], 4) if per else None,
                     "worst_conversation": round(min(per), 4) if per else None,
                     "conversations_worse": sum(1 for x in per if x < -0.001),
                     "resends": sum(r["resends"] for r in res), "clearings": sum(r["cleared"] for r in res)})
    fit = sum(observed(p) for p, _ in convs)
    main = [c for p, c in convs if "subagents" not in p.parts]
    return {"format": "carpool-session-sim/1", "conversations": len(convs),
            "subagent_conversations": len(convs) - len(main),
            "calls": sum(len(c["calls"]) for _, c in convs),
            "client_default": {"1h": sum(1 for _, c in convs if c["base_ttl"] == "1h"),
                               "5m": sum(1 for _, c in convs if c["base_ttl"] == "5m")},
            "model_usd_list": round(total_base * USD_PER_UNIT, 2),
            "log_usd_list": round(fit * USD_PER_UNIT, 2),
            "rows": rows,
            "limits": ("Cost only, from each log's own calls; quality effects are not simulated. Each call at its "
                       "model's list prices; a request's cache lifetime applies to its whole prefix; tool results sized at "
                       "bytes/3.6. Percentages are against the same model's client-default replay.")}


def render(rep: dict) -> str:
    lines = [f"{rep['conversations']} conversations ({rep['subagent_conversations']} subagent), {rep['calls']} model calls. "
             f"Client default cache: 1h in {rep['client_default']['1h']}, 5m in {rep['client_default']['5m']}.",
             f"List price: ${rep['log_usd_list']:.2f} from the logs, ${rep['model_usd_list']:.2f} as replayed (the fit).",
             "", f"{'policy':48} {'saving':>7} {'median':>7} {'worst':>7} {'worse':>6}"]
    for r in rep["rows"][1:]:
        lines.append(f"{r['policy']:48} {r['saving']:>7.1%} {r['median_conversation']:>7.1%} "
                     f"{r['worst_conversation']:>7.1%} {r['conversations_worse']:>6}")
    lines += ["", rep["limits"]]
    return "\n".join(lines)
