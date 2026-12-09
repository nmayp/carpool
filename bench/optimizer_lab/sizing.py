"""Where do the uncached tokens of coding-agent sessions go? Attribution under native caching and a phase split of output.

Uncached tokens = first writes of new content + cache rewrites + output (each output token once). Each piece is
charged to a content category:

  * output is charged to thinking, tool-call arguments or prose when generated;
  * the first write of the same content (and of tool results, attachments, user text) is charged to its category;
  * a rewrite of the previous prompt's last R tokens (R = previous prompt size minus what the cache read) is charged to
    the categories that make up those last R tokens, in prompt order.

``p0`` drops the rewrites, i.e. a cache that never misses. The phase split classes each call by what arrived just
before it and reports the output (thinking, arguments, prose) that followed. Aggregates only.

    python bench/optimizer_lab/sizing.py TRANSCRIPT [TRANSCRIPT ...] --out results/sizing-x.json
"""
from __future__ import annotations

import argparse
import json
import re
from collections import defaultdict
from pathlib import Path

try:
    from . import session_tokens as st
    from . import turn_structure as ts
except ImportError:  # run as a script
    import session_tokens as st
    import turn_structure as ts

READ_TOOLS = {"Read", "Grep", "Glob", "LS", "WebFetch", "WebSearch", "ToolSearch", "NotebookRead", "Skill"}
EDIT_TOOLS = {"Edit", "Write", "MultiEdit", "NotebookEdit"}
FAILURE = re.compile(r"Traceback \(most recent call last\)|\bFAILED\b|AssertionError|\bFAIL\b|error:|Error:|npm ERR|"
                     r"command not found|No such file or directory|Exit code [1-9]")
GROUPS = {"Bash": "tool_results:Bash", "Read": "tool_results:Read", "Grep": "tool_results:search", "Glob": "tool_results:search",
          "LS": "tool_results:search", "WebFetch": "tool_results:web", "WebSearch": "tool_results:web"}


def group_of(category: str) -> str:
    if category.startswith("tool_result:"):
        tool = category.split(":", 1)[1]
        if tool.startswith("mcp__") or tool in ("ToolSearch",):
            return "tool_results:other"
        return GROUPS.get(tool, "tool_results:other")
    if category.startswith("attachment:") or category in ("user_text", "schema"):
        return "attachments_and_user_text"
    return category


def _take_tail(segments, tokens):
    """Categories of the last ``tokens`` tokens of a prompt made of ordered (category, tokens) segments."""
    taken = defaultdict(float)
    for category, size in reversed(segments):
        if tokens <= 0:
            break
        part = min(size, tokens)
        taken[category] += part
        tokens -= part
    if tokens > 0:
        taken["base_prompt"] += tokens
    return taken


def phase_of(call, previous, tool_of, first):
    if first:
        return "new_message"
    after = previous["after"]
    if any(b.get("type") == "text" for b in after):
        return "new_message"
    failing = ran = read = edited = False
    uses = {b.get("id"): b for b in previous["blocks"] if b.get("type") == "tool_use"}
    for block in after:
        if block.get("type") != "tool_result":
            continue
        use = uses.get(block.get("tool_use_id"), {})
        name = use.get("name") or tool_of.get(block.get("tool_use_id"), "?")
        text = st.result_text(block)
        if name == "Bash":
            if block.get("is_error") or FAILURE.search(text[:3000]):
                failing = True
            elif ts.shell_is_read_only((use.get("input") or {}).get("command", "")):
                read = True
            else:
                ran = True
        elif name in READ_TOOLS:
            read = True
        elif name in EDIT_TOOLS:
            edited = True
    for flag, label in ((failing, "failing_run"), (ran, "successful_run"), (read, "read_or_search"), (edited, "edit_confirmation")):
        if flag:
            return label
    return "other"


def session(path):
    calls = st.load(path)
    rows, interval, tool_of = st.analyse(calls)
    ratio = st.fit_ratio(rows, interval)
    charge = defaultdict(lambda: defaultdict(float))  # category -> {"generated","first_write","rewrite"}
    segments = []
    phases = defaultdict(lambda: {"calls": 0, "thinking": 0.0, "arguments": 0.0, "prose": 0.0})
    for i, call in enumerate(calls):
        row = rows[i]
        thinking, prose, argument, _ = st.call_output_parts(call)
        out_parts = [("thinking", thinking), ("tool_call_arguments", argument), ("assistant_prose", prose)]
        for name, tokens in out_parts:
            charge[name]["generated"] += tokens
        phase = phase_of(call, calls[i - 1] if i else None, tool_of, i == 0)
        bucket = phases[phase]
        bucket["calls"] += 1
        bucket["thinking"] += thinking
        bucket["arguments"] += argument
        bucket["prose"] += prose
        if row["reset"]:
            charge["base_prompt"]["first_write"] += row["fresh"] + row["written"]
            segments = [("base_prompt", row["total"])]
        else:
            for category, tokens in _take_tail(segments, row["rewrite"] + row.get("switch_write", 0)).items():
                charge[group_of(category)]["rewrite"] += tokens
            parts = interval[i]
            previous_out = st.call_output_parts(calls[i - 1])
            items = [("thinking", previous_out[0]), ("tool_call_arguments", previous_out[2]), ("assistant_prose", previous_out[1])]
            items += [(k, v * ratio) for k, v in parts.items() if st.is_user_side(k)]
            explained = sum(t for _, t in items)
            scale = row["new"] / explained if explained else 0.0
            for category, tokens in items:
                segments.append((group_of(category), tokens * scale))
                charge[group_of(category)]["first_write"] += tokens * scale
            if not explained and row["new"]:
                charge["unattributed"]["first_write"] += row["new"]
                segments.append(("unattributed", row["new"]))
    uncached = sum(r["fresh"] + r["written"] + r["out"] for r in rows)
    return {"calls": len(calls), "uncached": uncached, "rewrite_tokens": sum(r["rewrite"] + r.get("switch_write", 0) for r in rows),
            "switch_write_tokens": sum(r.get("switch_write", 0) for r in rows),
            "charge": {k: dict(v) for k, v in charge.items()}, "phases": {k: dict(v) for k, v in phases.items()}}


def pool(sessions):
    charge = defaultdict(lambda: defaultdict(float))
    phases = defaultdict(lambda: {"calls": 0, "thinking": 0.0, "arguments": 0.0, "prose": 0.0})
    uncached = rewrite = calls = 0
    for s in sessions:
        uncached += s["uncached"]
        rewrite += s["rewrite_tokens"]
        calls += s["calls"]
        for category, parts in s["charge"].items():
            for kind, tokens in parts.items():
                charge[category][kind] += tokens
        for phase, p in s["phases"].items():
            for k, v in p.items():
                phases[phase][k] += v
    total_real = sum(sum(p.values()) for p in charge.values())
    total_p0 = sum(p.get("generated", 0) + p.get("first_write", 0) for p in charge.values())
    shares = {}
    for category, parts in sorted(charge.items(), key=lambda kv: -sum(kv[1].values())):
        real = sum(parts.values())
        p0 = parts.get("generated", 0) + parts.get("first_write", 0)
        shares[category] = {"share_real": round(real / max(1, total_real), 4), "share_p0": round(p0 / max(1, total_p0), 4),
                             "rewrite_share_of_category_real": round(parts.get("rewrite", 0) / max(1, real), 4)}
    output_total = sum(p["thinking"] + p["arguments"] + p["prose"] for p in phases.values())
    phase_report = {}
    for phase, p in sorted(phases.items(), key=lambda kv: -(kv[1]["thinking"] + kv[1]["arguments"] + kv[1]["prose"])):
        out = p["thinking"] + p["arguments"] + p["prose"]
        phase_report[phase] = {"calls": p["calls"], "share_of_calls": round(p["calls"] / max(1, calls), 4),
                                "share_of_output": round(out / max(1, output_total), 4),
                                "mean_output_per_call": round(out / max(1, p["calls"]), 1),
                                "thinking_share_within": round(p["thinking"] / max(1, out), 3)}
    return {"sessions": len(sessions), "calls": calls, "uncached_input_plus_output": uncached,
            "rewrite_share_of_uncached": round(rewrite / max(1, uncached), 4),
            "attribution_check_total_over_uncached": round(total_real / max(1, uncached), 4),
            "attribution": shares, "output_by_phase": phase_report}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("transcripts", nargs="+")
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    result = pool([session(p) for p in args.transcripts])
    Path(args.out).write_text(json.dumps(result, indent=1) + "\n")
    print(json.dumps(result, indent=1))


if __name__ == "__main__":
    main()
