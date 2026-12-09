"""Move a request's last cache breakpoint to the end of the last user message (prototype for a gateway; research only).

The captured client places its last breakpoint on block 0 of the last user message; blocks appended after it (injected
attachments, reminders) are then uncached and paid again at the next call (DIARY 2026-12-08 19:25 and 19:55 UTC). This
moves that marker to the message's last block. Content is unchanged byte for byte; only cache_control moves.
"""
from __future__ import annotations

import copy

MAX_BREAKPOINTS = 4


def count_markers(body) -> int:
    def walk(value):
        if isinstance(value, dict):
            return ("cache_control" in value) + sum(walk(v) for k, v in value.items() if k != "cache_control")
        if isinstance(value, list):
            return sum(walk(v) for v in value)
        return 0
    return walk(body.get("tools")) + walk(body.get("system")) + walk(body.get("messages"))


def strip_markers(value):
    if isinstance(value, dict):
        return {k: strip_markers(v) for k, v in value.items() if k != "cache_control"}
    if isinstance(value, list):
        return [strip_markers(v) for v in value]
    return value


def move_tail_marker(body):
    """Return (new_body, moved). Leaves the body unchanged when the last message has no marker or already ends with one."""
    messages = body.get("messages")
    if not isinstance(messages, list) or not messages:
        return body, False
    last = messages[-1]
    blocks = last.get("content") if isinstance(last, dict) else None
    if last.get("role") != "user" or not isinstance(blocks, list) or len(blocks) < 2:
        return body, False
    marked = [k for k, b in enumerate(blocks) if isinstance(b, dict) and "cache_control" in b]
    if not marked or marked[-1] == len(blocks) - 1 or not isinstance(blocks[-1], dict):
        return body, False
    new = copy.deepcopy(body)
    new_blocks = new["messages"][-1]["content"]
    new_blocks[-1]["cache_control"] = new_blocks[marked[-1]].pop("cache_control")
    assert count_markers(new) <= MAX_BREAKPOINTS and strip_markers(new) == strip_markers(body)
    return new, True
