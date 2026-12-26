"""Replay of speculative verification: after a successful edit, run the most recent verification command and append its
result, skipping the next call when the model would only have repeated that command.

Replay estimate on saved traces. It assumes the model would behave the same when the result is already appended, which a
trace cannot show. Only counts, token totals and shares are written, never text.

    python -m bench.optimizer_lab.speculate TRANSCRIPT [TRANSCRIPT ...] --out results/speculate-x.json
"""
from __future__ import annotations

import argparse
import json
import re
from collections import defaultdict
from pathlib import Path

try:
    from . import session_tokens as st
except ImportError:  # run as a script
    import session_tokens as st

EDIT_TOOLS = {"Edit", "Write", "MultiEdit", "NotebookEdit"}
READ_TOOLS = {"Read", "Grep", "Glob", "LS", "WebFetch", "WebSearch", "ToolSearch", "NotebookRead", "Skill"}
VERIFY = re.compile(r"\b(pytest|unittest|py\.test|tox|nox|npm (run )?(test|build|lint)|(yarn|pnpm) (run )?(test|build|lint)|"
                    r"cargo (test|build|check|clippy)|go (test|build|vet)|make|tsc|mypy|ruff|flake8|eslint|jest|vitest|"
                    r"mvn|gradle|ctest|cmake --build)\b")
HEADER_TOKENS = 30
BYTES_PER_TOKEN = 3.5


def core(command: str) -> str:
    """The command without a leading cd, 2>&1 and trailing pipes to tail, head, grep or wc, whitespace collapsed."""
    text = re.sub(r"^\s*cd\s+\S+\s*(&&|;)\s*", "", command or "")
    text = text.replace("2>&1", " ")
    while True:
        trimmed = re.sub(r"\s*\|\s*(tail|head|grep|wc)\b[^|]*$", "", text)
        if trimmed == text:
            break
        text = trimmed
    return " ".join(text.split())


def tool_uses(call):
    return [b for b in call["blocks"] if b.get("type") == "tool_use"]


def is_verify(use) -> bool:
    return use.get("name") == "Bash" and bool(VERIFY.search(core((use.get("input") or {}).get("command", ""))))


def next_class(call, speculated):
    uses = tool_uses(call)
    if not uses:
        return "stop"
    if len(uses) == 1 and uses[0].get("name") == "Bash":
        c = core((uses[0].get("input") or {}).get("command", ""))
        if c == speculated:
            return "repeat_check"
        return "other_check" if is_verify(uses[0]) else "other_bash"
    names = {u.get("name") for u in uses}
    if names & EDIT_TOOLS:
        return "edit"
    if names <= READ_TOOLS:
        return "read"
    return "mixed"


def session(path, any_bash=False):
    """any_bash (secondary reading): every Bash command counts as the check to speculate, not only verification ones."""
    checks = (lambda use: use.get("name") == "Bash") if any_bash else is_verify
    calls = st.load(path)
    total = 0
    for call in calls:
        u = call["usage"]
        total += u.get("input_tokens", 0) + u.get("cache_creation_input_tokens", 0) + u.get("output_tokens", 0)
    result_tokens, edit_ok = {}, {}
    for call in calls:
        for block in call["after"]:
            if block.get("type") == "tool_result":
                result_tokens[block.get("tool_use_id")] = len(st.result_text(block).encode()) / BYTES_PER_TOKEN
                edit_ok[block.get("tool_use_id")] = not block.get("is_error")
    last_core, last_size = None, {}
    firings = hits = 0
    saved = wasted = 0.0
    classes = defaultdict(lambda: {"calls": 0, "output": 0})
    for i, call in enumerate(calls):
        uses = tool_uses(call)
        for use in uses:
            if checks(use):
                c = core((use.get("input") or {}).get("command", ""))
                last_core = c
                last_size[c] = result_tokens.get(use.get("id"), 0.0)
        fired = (last_core is not None
                 and any(u.get("name") in EDIT_TOOLS and edit_ok.get(u.get("id"), False) for u in uses)
                 and not any(checks(u) for u in uses))
        if not fired:
            continue
        firings += 1
        wasted += HEADER_TOKENS
        if i + 1 >= len(calls):
            wasted += last_size.get(last_core, 0.0)
            continue
        following = calls[i + 1]
        kind = next_class(following, last_core)
        out = following["usage"].get("output_tokens", 0)
        classes[kind]["calls"] += 1
        classes[kind]["output"] += out
        if kind == "repeat_check":
            hits += 1
            saved += 2 * out
        else:
            wasted += last_size.get(last_core, 0.0)
    return {"uncached_total": total, "calls": len(calls), "firings": firings, "hits": hits, "saved": saved,
            "wasted": wasted, "classes": {k: dict(v) for k, v in classes.items()}}


def pool(sessions):
    total = sum(s["uncached_total"] for s in sessions) or 1
    firings = sum(s["firings"] for s in sessions)
    hits = sum(s["hits"] for s in sessions)
    saved = sum(s["saved"] for s in sessions)
    wasted = sum(s["wasted"] for s in sessions)
    classes = defaultdict(lambda: {"calls": 0, "output": 0})
    for s in sessions:
        for k, v in s["classes"].items():
            classes[k]["calls"] += v["calls"]
            classes[k]["output"] += v["output"]
    misses = max(1, firings - hits)
    saved_per_hit = saved / hits if hits else 0.0
    waste_per_miss = (wasted - HEADER_TOKENS * firings) / misses
    breakeven = waste_per_miss / (waste_per_miss + saved_per_hit) if saved_per_hit else None
    return {"sessions": len(sessions), "calls": sum(s["calls"] for s in sessions), "uncached_total": total,
            "firings": firings, "hits": hits, "hit_rate": round(hits / firings, 4) if firings else None,
            "saved_tokens": round(saved), "wasted_tokens": round(wasted),
            "hit_only_ceiling_share_of_u": round(saved / total, 4),
            "net_share_of_u": round((saved - wasted) / total, 4),
            "saved_per_hit": round(saved_per_hit, 1), "waste_per_miss": round(waste_per_miss, 1),
            "breakeven_hit_rate": round(breakeven, 3) if breakeven is not None else None,
            "next_call_after_successful_edit": {
                k: {"calls": v["calls"], "share": round(v["calls"] / max(1, firings), 4),
                    "twice_output_share_of_u": round(2 * v["output"] / total, 4)}
                for k, v in sorted(classes.items(), key=lambda kv: -kv[1]["calls"])}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("transcripts", nargs="+")
    parser.add_argument("--out", required=True)
    parser.add_argument("--any-bash", action="store_true", help="secondary reading: speculate the last Bash command of any kind")
    args = parser.parse_args()
    result = pool([session(p, args.any_bash) for p in args.transcripts])
    Path(args.out).write_text(json.dumps(result, indent=1) + "\n")
    print(json.dumps(result, indent=1))


if __name__ == "__main__":
    main()
