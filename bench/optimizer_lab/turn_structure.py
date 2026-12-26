"""Turn structure of coding-agent sessions: fixed per-call overhead, mergeable read-only calls, base prefix, tail.

Aggregates only; never writes prompt, reply, command or path text. Uses the accounting in ``session_tokens.py``.

  B  how much of each call's output does not grow with what was read, and how many consecutive read-only calls
     could have been issued in the same turn (their inputs do not depend on the previous result)
  C  size of the first prompt and the share of M spent on it and on resets, by session length
  E  exact repeats of an earlier tool call, error results, and how concentrated M is in the largest sessions

    python bench/optimizer_lab/turn_structure.py TRANSCRIPT [TRANSCRIPT ...] --out results/turn-structure-x.json
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

try:
    from . import session_tokens as st
except ImportError:  # run as a script
    import session_tokens as st

IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]{5,}|[\w.\-]*/[\w./\-]+")
READ_TOOLS = {"Read", "Grep", "Glob", "LS", "WebFetch", "WebSearch", "ToolSearch", "NotebookRead"}
READ_ONLY_SHELL = re.compile(r"^(ls|cat|head|tail|grep|rg|find|wc|pwd|file|stat|which|echo|sed -n|"
                             r"git (status|diff|log|show|branch|rev-parse|ls-files))\b")
REDIRECT = re.compile(r"(?<![0-9&])>|>>")
IGNORED_FOR_REPEATS = {"TaskCreate", "TaskUpdate", "TaskList", "TaskGet", "TodoWrite"}


def identifiers(text: str):
    return set(IDENT.findall(text))


def shell_is_read_only(command: str) -> bool:
    cleaned = re.sub(r"\d?>&\d|\d>\s*/dev/null|&>\s*/dev/null", "", command)
    if REDIRECT.search(cleaned):
        return False
    segments = [part.strip() for part in re.split(r"&&|\|\||;|\|", cleaned) if part.strip()]
    return bool(segments) and all(READ_ONLY_SHELL.match(part) or part.startswith("cd ") for part in segments)


def call_is_read_only(call) -> bool:
    uses = [b for b in call["blocks"] if b.get("type") == "tool_use"]
    if not uses:
        return False
    for block in uses:
        name = block.get("name", "")
        if name in READ_TOOLS:
            continue
        if name == "Bash" and shell_is_read_only((block.get("input") or {}).get("command", "")):
            continue
        return False
    return True


def call_input_text(call) -> str:
    return "\n".join(json.dumps(b.get("input"), ensure_ascii=False) for b in call["blocks"] if b.get("type") == "tool_use")


def call_result_text(call) -> str:
    return "\n".join(st.result_text(b) for b in call["after"] if b.get("type") == "tool_result")


def mergeable_calls(calls):
    """Greedy grouping of consecutive read-only calls whose inputs only use identifiers known before the group's
    results. Returns (indices of calls that could have been merged into an earlier turn, number of groups,
    indices of read-only calls)."""
    known = set()
    group_novel, group_open = set(), False
    merged, read_only, groups = [], [], 0
    for index, call in enumerate(calls):
        inputs = identifiers(call_input_text(call))
        ro = call_is_read_only(call)
        if ro:
            read_only.append(index)
        if ro and group_open and not (inputs & group_novel):
            merged.append(index)
        else:
            groups += 1
            group_novel, group_open = set(), ro
        known |= inputs
        result_ids = identifiers(call_result_text(call))
        if group_open:
            group_novel |= result_ids - known
        known |= result_ids
        for block in call["blocks"]:
            if block.get("type") == "text":
                known |= identifiers(block.get("text") or "")
    return merged, groups, read_only


def fit_fixed_overhead(points):
    """Least squares of output tokens on tokens read just before the call: (intercept, slope)."""
    import numpy as np

    if len(points) < 3:
        return 0.0, 0.0
    x = np.array([p[0] for p in points], float)
    y = np.array([p[1] for p in points], float)
    a, b = np.linalg.lstsq(np.vstack([np.ones_like(x), x]).T, y, rcond=None)[0]
    return max(0.0, float(a)), float(b)


def session(path):
    calls = st.load(path)
    rows, interval, tool_of = st.analyse(calls)
    ratio = st.fit_ratio(rows, interval)
    summary = st.summarize(path, quotation=False)
    m = summary["M_buckets"]["M"]
    points, outs = [], []
    for row, call in zip(rows, calls):
        outs.append(row["out"])
        if not row["reset"] and not row["rewrite"]:
            points.append((max(0, row["new"] - row["prev_out"]), row["out"]))
    merged, groups, read_only = mergeable_calls(calls)
    out_of = [row["out"] for row in rows]
    seen, repeats, repeat_calls = set(), 0, 0
    result_tokens = error_tokens = 0.0
    for call in calls:
        for block in call["blocks"]:
            if block.get("type") != "tool_use" or block.get("name") in IGNORED_FOR_REPEATS:
                continue
            key = (block.get("name"), json.dumps(block.get("input"), sort_keys=True))
            if key in seen:
                repeats += 1
            seen.add(key)
        for block in call["after"]:
            if block.get("type") == "tool_result":
                tokens = len(st.result_text(block).encode()) * ratio
                result_tokens += tokens
                if block.get("is_error"):
                    error_tokens += tokens
    first = rows[0] if rows else {"fresh": 0, "written": 0, "read": 0}
    return {"calls": len(calls), "M": m, "points": points, "mergeable": len(merged), "groups": groups,
            "mergeable_output": sum(out_of[i] for i in merged),
            "read_only_calls": len(read_only), "read_only_output": sum(out_of[i] for i in read_only), "exact_repeat_tool_calls": repeats, "tool_calls": sum(
                1 for c in calls for b in c["blocks"] if b.get("type") == "tool_use"),
            "result_tokens": result_tokens, "error_result_tokens": error_tokens,
            "first_prompt_tokens": first["fresh"] + first["written"] + first["read"],
            "first_prompt_cache_read": first["read"], "initial_and_reset_tokens": summary["M_buckets"]["initial_prompt_and_resets"],
            "out_total": sum(outs)}


def pool(sessions):
    points = [p for s in sessions for p in s["points"]]
    a, b = fit_fixed_overhead(points)
    n_calls = sum(s["calls"] for s in sessions)
    out_total = sum(s["out_total"] for s in sessions)
    m_total = sum(s["M"] for s in sessions)
    merged = sum(s["mergeable"] for s in sessions)
    merged_out = sum(s["mergeable_output"] for s in sessions)
    read_only_out = sum(s["read_only_output"] for s in sessions)
    outs = sorted(y for _, y in points)
    quarter = outs[len(outs) // 4] if outs else 0
    by_length = {}
    for label, low, high in (("under 20 calls", 0, 20), ("20 to 60 calls", 20, 60), ("over 60 calls", 60, 10 ** 9)):
        chosen = [s for s in sessions if low <= s["calls"] < high]
        if chosen:
            by_length[label] = {"sessions": len(chosen), "initial_and_reset_share_of_M": round(
                sum(s["initial_and_reset_tokens"] for s in chosen) / max(1, sum(s["M"] for s in chosen)), 4),
                "median_first_prompt_tokens": sorted(s["first_prompt_tokens"] for s in chosen)[len(chosen) // 2]}
    sizes = sorted((s["M"] for s in sessions), reverse=True)
    top = sizes[:max(1, -(-len(sizes) // 5))]
    tool_calls = sum(s["tool_calls"] for s in sessions)
    return {
        "sessions": len(sessions), "calls": n_calls, "M_tokens": m_total,
        "B_fixed_overhead": {"regression_intercept_output_tokens_per_call": round(a, 1),
                              "regression_slope_output_tokens_per_read_token": round(b, 4),
                              "fixed_share_of_output": round(a * n_calls / max(1, out_total), 4),
                              "output_tokens_per_call_mean": round(out_total / max(1, n_calls), 1),
                              "output_tokens_per_call_25th_percentile": quarter,
                              "read_only_calls_share": round(sum(s["read_only_calls"] for s in sessions) / max(1, n_calls), 4),
                              "mergeable_calls_share": round(merged / max(1, n_calls), 4),
                              "ceiling_share_of_M": round(merged * a * 2 / max(1, m_total), 4),
                              "measured_output_of_mergeable_calls_share_of_M": round(merged_out * 2 / max(1, m_total), 4),
                              "all_read_only_calls_output_share_of_M": round(read_only_out * 2 / max(1, m_total), 4)},
        "C_base_prefix": {"median_first_prompt_tokens": sorted(s["first_prompt_tokens"] for s in sessions)[len(sessions) // 2],
                           "first_prompts_with_cache_read": sum(1 for s in sessions if s["first_prompt_cache_read"]),
                           "initial_and_reset_share_of_M": round(sum(s["initial_and_reset_tokens"] for s in sessions) / max(1, m_total), 4),
                           "by_session_length": by_length},
        "E_tail": {"exact_repeat_share_of_tool_calls": round(sum(s["exact_repeat_tool_calls"] for s in sessions) / max(1, tool_calls), 4),
                    "error_share_of_result_tokens": round(sum(s["error_result_tokens"] for s in sessions) / max(1, sum(s["result_tokens"] for s in sessions)), 4),
                    "top_20_percent_sessions_share_of_M": round(sum(top) / max(1, m_total), 4)},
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
