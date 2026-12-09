"""Classify cache rewrites in Claude Code transcripts by what happened just before them.

A rewrite is a call whose cache read covers much less than the previous prompt although the prompt did not
shrink (see ``session_tokens.analyse``). Only aggregates are written: counts and token totals by class.

  T  idle gap longer than the cache lifetime (3,600 s when the usage records show 1-hour writes, else 300 s)
  U  a new user message arrived since the previous call (appending cannot invalidate an earlier entry, so a miss
     here means earlier context changed, or the provider missed)
  X  the previous call was Skill or ToolSearch, or a permission-list / plan-mode / date attachment arrived
  O  everything else: the baseline

    python bench/optimizer_lab/cache_breaks.py TRANSCRIPT [TRANSCRIPT ...] --out results/cache-breaks-x.json
"""
from __future__ import annotations

import argparse
import datetime
import json
from collections import defaultdict
from pathlib import Path

try:
    from . import session_tokens as st
except ImportError:  # run as a script
    import session_tokens as st

X_TOOLS = {"Skill", "ToolSearch"}
X_ATTACHMENTS = {"command_permissions", "plan_mode", "plan_mode_exit", "date_change"}
CLASSES = ("T", "U", "X", "O", "S")


def _time(event):
    stamp = event.get("timestamp")
    if not stamp:
        return None
    try:
        return datetime.datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    except ValueError:
        return None


def _is_user_text(message):
    content = message.get("content")
    if isinstance(content, str):
        return bool(content.strip())
    return isinstance(content, list) and any(isinstance(b, dict) and b.get("type") == "text" for b in content)


def load(path, main_only=True):
    """Main-thread calls in order, each with usage, model, blocks, timestamp and what arrived since the previous call."""
    calls, by_id, pending = [], {}, {"user_text": False, "attachments": set()}
    for line in Path(path).read_text().splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if not st.keep_event(event, main_only):
            continue
        kind, message = event.get("type"), event.get("message") or {}
        if kind == "assistant" and message.get("model") == st.SYNTHETIC_MODEL:
            continue
        if kind == "assistant" and message.get("usage"):
            ident = message.get("id")
            if ident not in by_id:
                call = {"id": ident, "usage": {}, "blocks": [], "after": [], "time": _time(event), "user_text": pending["user_text"],
                        "attachments": pending["attachments"], "model": message.get("model")}
                by_id[ident] = call
                calls.append(call)
                pending = {"user_text": False, "attachments": set()}
            call = by_id[ident]
            if message["usage"].get("output_tokens", 0) >= call["usage"].get("output_tokens", -1):
                call["usage"] = message["usage"]
            call["blocks"].extend(message.get("content") or [])
        elif kind == "user" and _is_user_text(message):
            pending["user_text"] = True
        elif kind == "attachment":
            pending["attachments"].add((event.get("attachment") or {}).get("type", "?"))
    return calls


def classify(calls, rows):
    """Per call: None for resets and the first call, else (class, is_miss, gap)."""
    labels = [None] if calls else []
    for i in range(1, len(calls)):
        row, call, previous = rows[i], calls[i], calls[i - 1]
        if row["reset"]:
            labels.append(None)
            continue
        one_hour = bool((previous["usage"].get("cache_creation") or {}).get("ephemeral_1h_input_tokens"))
        lifetime = 3600 if one_hour else 300
        idle = (call["time"] - previous["time"]).total_seconds() if call["time"] and previous["time"] else 0
        previous_tools = {b.get("name") for b in previous["blocks"] if b.get("type") == "tool_use"}
        if row.get("switch"):
            labels.append(("S", row["switch_write"] > 0, row["switch_write"]))
            continue
        if idle > lifetime:
            label = "T"
        elif call["user_text"]:
            label = "U"
        elif previous_tools & X_TOOLS or call["attachments"] & X_ATTACHMENTS:
            label = "X"
        else:
            label = "O"
        labels.append((label, row["rewrite"] > 0, row["rewrite"]))
    return labels


def turn_boundaries(calls, rows):
    """For every call: prompt size at the end of the latest user message before it, and of the one before that."""
    latest = before = 0
    result = []
    for i, call in enumerate(calls):
        if call["user_text"] or i == 0:
            before, latest = latest, rows[i]["total"]
        result.append((latest, before))
    return result


def session(path):
    calls = load(path)
    rows, _, _ = st.analyse(calls)
    labels = classify(calls, rows)
    boundaries = turn_boundaries(calls, rows)
    stats = {c: {"calls": 0, "misses": 0, "tokens": 0} for c in CLASSES}
    after_miss = [0, 0]
    thinking_turns = {"with_thinking": [0, 0], "without_thinking": [0, 0]}
    conservative = optimistic = 0
    uncached = sum(r["fresh"] + r["written"] + r["out"] for r in rows)
    previous_missed, turn_thinking = False, False
    for i, label in enumerate(labels):
        new_turn = i > 0 and calls[i]["user_text"]
        previous_turn_thinking = turn_thinking
        if new_turn:
            turn_thinking = False
        turn_thinking = turn_thinking or any(b.get("type") == "thinking" for b in calls[i]["blocks"])
        if label is None:
            previous_missed = False
            continue
        cls, miss, gap = label
        stats[cls]["calls"] += 1
        stats[cls]["misses"] += miss
        stats[cls]["tokens"] += gap
        if previous_missed:
            after_miss[0] += 1
            after_miss[1] += miss
        if cls == "U":
            key = "with_thinking" if previous_turn_thinking else "without_thinking"
            thinking_turns[key][0] += 1
            thinking_turns[key][1] += miss
        if miss:
            latest, before = boundaries[i]
            boundary = before if cls == "U" else latest
            kept = max(0, min(boundary, rows[i - 1]["total"]) - rows[i]["read"]) if boundary else 0
            optimistic += kept
            if cls == "U":
                conservative += kept
        previous_missed = bool(miss)
    return {"calls": len(calls), "uncached": uncached, "classes": stats, "after_miss": after_miss,
            "thinking_turns": thinking_turns, "marker_conservative": conservative, "marker_optimistic": optimistic}


def pool(sessions):
    total = {c: {"calls": 0, "misses": 0, "tokens": 0} for c in CLASSES}
    after_miss, uncached, conservative, optimistic = [0, 0], 0, 0, 0
    thinking = {"with_thinking": [0, 0], "without_thinking": [0, 0]}
    for s in sessions:
        uncached += s["uncached"]
        conservative += s["marker_conservative"]
        optimistic += s["marker_optimistic"]
        after_miss[0] += s["after_miss"][0]
        after_miss[1] += s["after_miss"][1]
        for key in thinking:
            thinking[key][0] += s["thinking_turns"][key][0]
            thinking[key][1] += s["thinking_turns"][key][1]
        for c in CLASSES:
            for k in total[c]:
                total[c][k] += s["classes"][c][k]
    rewrite = sum(total[c]["tokens"] for c in CLASSES)
    baseline = total["O"]["misses"] / max(1, total["O"]["calls"])
    report = {}
    for c in CLASSES:
        v = total[c]
        rate = v["misses"] / max(1, v["calls"])
        mean_size = v["tokens"] / max(1, v["misses"])
        excess = max(0.0, rate - baseline) * v["calls"] * mean_size if c != "O" else 0.0
        report[c] = {"calls": v["calls"], "misses": v["misses"], "miss_rate": round(rate, 4),
                     "rewrite_tokens": v["tokens"], "share_of_rewrite_tokens": round(v["tokens"] / max(1, rewrite), 4),
                     "excess_over_baseline_tokens": round(excess),
                     "excess_share_of_rewrite_tokens": round(excess / max(1, rewrite), 4)}
    return {
        "sessions": len(sessions), "uncached_input_plus_output": uncached, "rewrite_tokens": rewrite,
        "rewrite_share_of_uncached": round(rewrite / max(1, uncached), 4), "classes": report,
        "baseline_miss_rate": round(baseline, 4),
        "miss_after_a_miss": {"calls": after_miss[0], "misses": after_miss[1],
                               "rate": round(after_miss[1] / max(1, after_miss[0]), 4)},
        "miss_rate_after_user_message_by_thinking_in_previous_turn": {
            k: {"calls": v[0], "misses": v[1], "rate": round(v[1] / max(1, v[0]), 4)} for k, v in thinking.items()},
        "marker_bound_share_of_uncached": {"conservative_user_message_misses_only": round(conservative / max(1, uncached), 4),
                                            "optimistic_all_misses": round(optimistic / max(1, uncached), 4)},
        "assumptions": "a marker at the end of each user message would have been written by the call that answered it "
                        "and still be alive; a miss after a user message is assumed to change context only after the "
                        "previous user message (conservative); for other misses the latest user message is the boundary "
                        "(optimistic)",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("transcripts", nargs="+")
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    result = pool([session(path) for path in args.transcripts])
    Path(args.out).write_text(json.dumps(result, indent=1) + "\n")
    print(json.dumps(result, indent=1))


if __name__ == "__main__":
    main()
