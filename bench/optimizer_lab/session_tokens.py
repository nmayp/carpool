"""Where do the non-cached tokens of a real coding-agent session go?

Reads one Claude Code transcript (JSONL) and reports aggregates only: token and byte counts by tool
name and block type. It never writes prompt, reply, command or path text.

Accounting. Each provider response carries usage: ``input`` (uncached), ``cache_creation`` (written to the
cache), ``cache_read`` and ``output``. A call has to write the part of its prompt that is new since the
last cache write. That is new content, or it is a rewrite of an earlier prompt because the cache missed
(``cache_read`` fell below the previous prompt's size), or a reset after the context was replaced
(compaction: the prompt shrank sharply). New content is split by block type; bytes are turned into
tokens with one global ratio fitted so the parts add up to the measured total.

    python -m bench.optimizer_lab.session_tokens TRANSCRIPT [TRANSCRIPT ...] --out results/session-tokens-lead.json

With several transcripts the output is pooled over sessions, plus one row of bucket shares per session.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from collections import defaultdict
from pathlib import Path

RESET_DROP = 0.7          # prompt fell below 70% of the previous prompt: context was replaced
REWRITE_FLOOR = 2000      # tokens; a smaller gap is the unaligned tail of the cache, not a miss
MIN_LINE = 20             # characters; shorter lines are too generic to count as a quotation
BIG_RESULT_TOKENS = 2000  # a tool result above this many (estimated) tokens counts as "large"
# Attachment records that become part of the next prompt. Snapshots and bookkeeping records are logged
# but not sent (a regression of new-content tokens on their bytes gives a coefficient near zero).
PROMPT_ATTACHMENTS = {"skill_listing", "deferred_tools_delta", "task_reminder", "mcp_instructions_delta",
                      "agent_listing_delta", "queued_command", "silent_turn_reminder", "tool_hosts_notice"}
SCHEMA_TOOLS = {"ToolSearch"}   # loading a deferred tool adds its schema to the prompt, not to the result text


def size(value) -> int:
    if value is None:
        return 0
    if isinstance(value, str):
        return len(value.encode())
    return len(json.dumps(value, ensure_ascii=False).encode())


def result_text(block) -> str:
    content = block.get("content")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(part.get("text", "") for part in content if isinstance(part, dict))
    return ""


SYNTHETIC_MODEL = "<synthetic>"


def keep_event(event, main_only=True):
    """Main-thread events only: subagent (sidechain) events belong to other conversations with their own caches."""
    return not (main_only and event.get("isSidechain"))


def load(path, main_only=True):
    """Ordered list of main-thread calls; each has usage, model, assistant blocks and the user-side blocks that followed it.
    Synthetic assistant messages (no model call) are skipped."""
    calls, by_id, current = [], {}, None
    for line in Path(path).read_text().splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if not keep_event(event, main_only):
            continue
        kind = event.get("type")
        message = event.get("message") or {}
        if kind == "assistant" and message.get("model") == SYNTHETIC_MODEL:
            continue
        if kind == "assistant" and message.get("usage"):
            ident = message.get("id")
            if ident not in by_id:
                current = {"id": ident, "usage": {}, "blocks": [], "after": [], "model": message.get("model")}
                by_id[ident] = current
                calls.append(current)
            else:
                current = by_id[ident]
            usage = message["usage"]
            if usage.get("output_tokens", 0) >= current["usage"].get("output_tokens", -1):
                current["usage"] = usage
            current["blocks"].extend(message.get("content") or [])
        elif current is not None and kind == "user":
            content = message.get("content")
            if isinstance(content, str):
                current["after"].append({"type": "text", "text": content})
            elif isinstance(content, list):
                current["after"].extend(content)
        elif current is not None and kind == "attachment":
            attachment = event.get("attachment") or {}
            current["after"].append({"type": "attachment", "kind": attachment.get("type", "?"),
                                     "text": json.dumps(attachment)})
    return calls


def analyse(calls):
    tool_of = {}
    for call in calls:
        for block in call["blocks"]:
            if block.get("type") == "tool_use":
                tool_of[block.get("id")] = block.get("name", "?")

    rows, prev_total, prev_out, prev_model = [], None, 0, None
    for call in calls:
        u = call["usage"]
        fresh, written = u.get("input_tokens", 0), u.get("cache_creation_input_tokens", 0)
        read, out = u.get("cache_read_input_tokens", 0), u.get("output_tokens", 0)
        total = fresh + written + read
        model = call.get("model")
        switch = prev_total is not None and model is not None and prev_model is not None and model != prev_model
        reset = prev_total is None or total < RESET_DROP * prev_total
        gap = 0 if reset else max(0, prev_total - read)
        # caches are per model: after a switch the prompt is written for the new model's cache (class S), not a miss
        rewrite = gap if gap > REWRITE_FLOOR and not switch else 0
        switch_write = gap if gap > REWRITE_FLOOR and switch and not reset else 0
        new = 0 if reset else max(0, fresh + written - rewrite - switch_write)
        rows.append({"fresh": fresh, "written": written, "read": read, "out": out, "total": total,
                     "reset": reset, "rewrite": rewrite, "switch": switch, "switch_write": switch_write,
                     "new": new, "prev_out": prev_out})
        prev_total, prev_out = total, out
        if model is not None:
            prev_model = model

    # Bytes that entered the context between call i-1 and call i, by category.
    category_bytes = defaultdict(int)
    result_tokens_by_tool = defaultdict(int)
    interval = []  # per call: dict category -> bytes
    for i, call in enumerate(calls):
        parts = defaultdict(int)
        if i > 0:
            for block in calls[i - 1]["blocks"]:
                t = block.get("type")
                if t == "text":
                    parts["assistant_text"] += size(block.get("text"))
                elif t == "tool_use":
                    parts["tool_call_input:" + block.get("name", "?")] += size(block.get("input"))
                elif t == "thinking":
                    parts["assistant_thinking"] += size(block.get("thinking"))
            for block in calls[i - 1]["after"]:
                t = block.get("type")
                if t == "tool_result":
                    parts["tool_result:" + tool_of.get(block.get("tool_use_id"), "?")] += size(result_text(block))
                elif t == "attachment":
                    if block.get("kind") in PROMPT_ATTACHMENTS:
                        parts["attachment:" + block["kind"]] += size(block.get("text"))
                    else:
                        parts["excluded_attachment_bytes"] += size(block.get("text"))
                elif t == "text":
                    parts["user_text"] += size(block.get("text"))
        if i > 0 and any(b.get("type") == "tool_use" and b.get("name") in SCHEMA_TOOLS for b in calls[i - 1]["blocks"]):
            parts["schema_load_interval"] = 1
        interval.append(parts)
    return rows, interval, tool_of


USER_SIDE = ("tool_result:", "attachment:", "user_text")


def is_user_side(key):
    return key.startswith(USER_SIDE)


def fit_ratio(rows, interval):
    """Tokens per byte for the user side (tool results, attachments, user text).

    In an interval with no rewrite or reset, new = output of the previous call (it re-enters the prompt, thinking
    included) + user-side tokens. The first term is measured, so the rest is divided by the user-side bytes.
    """
    num = den = 0
    for row, parts in zip(rows, interval):
        if row["reset"] or row["rewrite"] or parts.get("schema_load_interval"):
            continue
        num += max(0, row["new"] - row["prev_out"])
        den += sum(v for k, v in parts.items() if is_user_side(k))
    return num / den if den else 0.0


def residual_check(rows):
    """How often new < previous output (thinking not re-sent) and how large the gap is."""
    gaps = [row["new"] - row["prev_out"] for row in rows if not row["reset"] and not row["rewrite"]]
    gaps = gaps or [0]
    return {"intervals": len(gaps), "new_below_prev_output": sum(1 for g in gaps if g < 0),
            "median_user_side_tokens": sorted(gaps)[len(gaps) // 2] if gaps else 0}


def duplicates_and_quotation(calls, tool_of, quotation=True):
    """Exact repeats of a tool result, and the share of result lines quoted later in the session."""
    seen, repeat_bytes, total_bytes = {}, 0, 0
    later_text = []  # text the assistant produced after each call index (calls and prose)
    produced = []
    for call in calls:
        pieces = []
        for block in call["blocks"]:
            t = block.get("type")
            if t == "text":
                pieces.append(block.get("text") or "")
            elif t == "tool_use":
                pieces.append(json.dumps(block.get("input"), ensure_ascii=False))
        produced.append("\n".join(pieces))
    suffix = [""] * (len(calls) + 1)
    for i in range(len(calls) - 1, -1, -1):
        suffix[i] = produced[i] + "\n" + suffix[i + 1]
    quoted = unquoted = 0
    by_tool = defaultdict(lambda: [0, 0, 0, 0])  # bytes, repeat bytes, quoted bytes, unquoted bytes
    for i, call in enumerate(calls):
        for block in call["after"]:
            if block.get("type") != "tool_result":
                continue
            text = result_text(block)
            name = tool_of.get(block.get("tool_use_id"), "?")
            n = len(text.encode())
            digest = hashlib.sha1(text.encode()).hexdigest()
            total_bytes += n
            by_tool[name][0] += n
            if digest in seen and n:
                repeat_bytes += n
                by_tool[name][1] += n
            seen.setdefault(digest, i)
            later = suffix[i + 1]
            for line in (text.splitlines() if quotation else ()):
                line = line.strip()
                if len(line) < MIN_LINE:
                    continue
                if line in later:
                    quoted += len(line)
                    by_tool[name][2] += len(line)
                else:
                    unquoted += len(line)
                    by_tool[name][3] += len(line)
    return {"tool_result_bytes": total_bytes, "exact_repeat_bytes": repeat_bytes,
            "long_line_bytes_quoted_later": quoted, "long_line_bytes_never_quoted": unquoted,
            "by_tool": {k: {"bytes": v[0], "exact_repeat_bytes": v[1], "quoted": v[2], "never_quoted": v[3]}
                        for k, v in sorted(by_tool.items(), key=lambda kv: -kv[1][0])}}


def summarize(path, quotation=True):
    calls = load(path)
    rows, interval, tool_of = analyse(calls)
    ratio = fit_ratio(rows, interval)
    totals = {k: sum(r[k] for r in rows) for k in ("fresh", "written", "read", "out", "rewrite", "new")}
    totals["reset_written"] = sum(r["fresh"] + r["written"] for r in rows if r["reset"])
    noncached = totals["fresh"] + totals["written"]
    cats = defaultdict(int)
    for row, parts in zip(rows, interval):
        if row["reset"]:
            continue
        for k, v in parts.items():
            if k not in ("schema_load_interval", "excluded_attachment_bytes"):
                cats[k] += v
    # user-side categories in tokens by bytes; the assistant side re-enters as its measured output tokens
    tokens = {k: round(v * ratio) for k, v in cats.items() if is_user_side(k)}
    reentered_output = sum(r["prev_out"] for r in rows if not r["reset"])
    tokens["assistant_output_reentering_as_input"] = reentered_output
    schema_tokens = 0
    for row, parts in zip(rows, interval):
        if row["reset"] or not parts.get("schema_load_interval"):
            continue
        user_bytes = sum(v for k, v in parts.items() if is_user_side(k))
        schema_tokens += max(0, row["new"] - row["prev_out"] - round(user_bytes * ratio))
    tokens["deferred_tool_schemas_loaded"] = schema_tokens
    tool_tokens = defaultdict(int)
    for k, v in tokens.items():
        if k.startswith("tool_result:"):
            tool_tokens[k.split(":", 1)[1]] += v
    big = 0
    results = 0
    for call in calls:
        for block in call["after"]:
            if block.get("type") == "tool_result":
                tok = len(result_text(block).encode()) * ratio
                results += tok
                if tok > BIG_RESULT_TOKENS:
                    big += tok
    dup = duplicates_and_quotation(calls, tool_of, quotation)
    buckets = m_buckets(calls, rows, interval, ratio, tokens, schema_tokens)
    out = {
        "calls": len(calls), "resets": sum(1 for r in rows if r["reset"]),
        "calls_with_rewrite": sum(1 for r in rows if r["rewrite"]),
        "tokens": totals, "noncached_input": noncached, "noncached_input_plus_output": noncached + totals["out"],
        "share_of_noncached_input": {
            "new_content": round(totals["new"] / noncached, 4),
            "rewrite_after_cache_miss": round(totals["rewrite"] / noncached, 4),
            "reset_after_compaction_or_start": round(totals["reset_written"] / noncached, 4)},
        "bytes_to_tokens_ratio_user_side": round(ratio, 4),
        "residual_check": residual_check(rows),
        "new_content_tokens_by_category": dict(sorted(tokens.items(), key=lambda kv: -kv[1])),
        "category_tokens_sum_vs_new": [sum(tokens.values()), totals["new"]],
        "tool_result_tokens_by_tool": dict(sorted(tool_tokens.items(), key=lambda kv: -kv[1])),
        "tool_result_tokens_in_results_over_2000_tokens": round(big),
        "tool_result_tokens_total": round(results),
        "output_tokens_by_block": _output_split(calls, totals["out"]),
        "duplicates_and_quotation": dup,
        "M_buckets": buckets,
    }
    return out


BYTES_PER_TOKEN_ASSISTANT = 3.6


def call_output_parts(call):
    """(thinking, prose, tool-call arguments) tokens of one call. Thinking is the measured count when the usage
    reports it, otherwise output tokens minus the visible text and argument tokens (an estimate)."""
    out = call["usage"].get("output_tokens", 0)
    text = sum(size(b.get("text")) for b in call["blocks"] if b.get("type") == "text")
    args = sum(size(b.get("input")) for b in call["blocks"] if b.get("type") == "tool_use")
    prose, argument = text / BYTES_PER_TOKEN_ASSISTANT, args / BYTES_PER_TOKEN_ASSISTANT
    measured = (call["usage"].get("output_tokens_details") or {}).get("thinking_tokens")
    if measured is not None:
        thinking = measured
        visible = max(1.0, prose + argument)
        scale = max(0, out - thinking) / visible
        return thinking, prose * scale, argument * scale, True
    visible = prose + argument
    if visible > out:
        scale = out / visible if visible else 0
        return 0.0, prose * scale, argument * scale, False
    return out - visible, prose, argument, False


def m_buckets(calls, rows, interval, ratio, tokens, schema_tokens):
    """Tokens of M by bucket. An assistant message counts twice when it re-enters the next prompt."""
    thinking = prose = argument = 0.0
    measured_all = True
    for i, call in enumerate(calls):
        th, pr, ar, measured = call_output_parts(call)
        measured_all = measured_all and measured
        again = 1 if i + 1 < len(calls) and not rows[i + 1]["reset"] else 0
        thinking += th * (1 + again)
        prose += pr * (1 + again)
        argument += ar * (1 + again)
    results = defaultdict(float)
    other_user = 0.0
    for k, v in tokens.items():
        if k.startswith("tool_result:"):
            results[k.split(":", 1)[1]] += v
        elif k.startswith("attachment:") or k == "user_text":
            other_user += v
    reset = sum(r["fresh"] + r["written"] for r in rows if r["reset"])
    out = {"thinking": thinking, "tool_call_arguments": argument, "assistant_prose": prose,
           "tool_results": sum(results.values()), "attachments_schemas_user_text": other_user + schema_tokens,
           "initial_prompt_and_resets": reset}
    out = {k: round(v) for k, v in out.items()}
    out["tool_results_by_tool"] = {k: round(v) for k, v in sorted(results.items(), key=lambda kv: -kv[1])}
    out["thinking_is_measured"] = measured_all
    out["M"] = sum(out[k] for k in ("thinking", "tool_call_arguments", "assistant_prose", "tool_results",
                                    "attachments_schemas_user_text", "initial_prompt_and_resets"))
    return out


def _output_split(calls, total_out):
    """Measured thinking tokens; the rest split between prose and each tool's call arguments by bytes."""
    thinking = sum((c["usage"].get("output_tokens_details") or {}).get("thinking_tokens", 0) for c in calls)
    parts = {k: v for k, v in _output_bytes(calls).items() if k != "thinking"}
    rest = max(0, total_out - thinking)
    denom = sum(parts.values()) or 1
    split = {"thinking (measured)": thinking}
    split.update({k: round(rest * v / denom) for k, v in parts.items()})
    return dict(sorted(split.items(), key=lambda kv: -kv[1]))


def _output_bytes(calls):
    parts = defaultdict(int)
    for call in calls:
        for block in call["blocks"]:
            t = block.get("type")
            if t == "text":
                parts["text"] += size(block.get("text"))
            elif t == "thinking":
                parts["thinking"] += size(block.get("thinking"))
            elif t == "tool_use":
                parts["tool_call_input:" + block.get("name", "?")] += size(block.get("input"))
    return dict(sorted(parts.items(), key=lambda kv: -kv[1]))


def pool(summaries):
    keys = ("thinking", "tool_call_arguments", "assistant_prose", "tool_results", "attachments_schemas_user_text",
            "initial_prompt_and_resets", "M")
    pooled = {k: sum(x["M_buckets"][k] for x in summaries) for k in keys}
    by_tool = defaultdict(int)
    for x in summaries:
        for tool, v in x["M_buckets"]["tool_results_by_tool"].items():
            by_tool[tool] += v
    shares = {k: round(pooled[k] / pooled["M"], 4) for k in keys if k != "M"}
    per_session = []
    for x in summaries:
        b = x["M_buckets"]
        per_session.append({"calls": x["calls"], "M": b["M"],
                            **{k: round(b[k] / b["M"], 4) if b["M"] else 0 for k in keys if k != "M"},
                            "exact_repeat_share_of_result_bytes": round(
                                x["duplicates_and_quotation"]["exact_repeat_bytes"]
                                / max(1, x["duplicates_and_quotation"]["tool_result_bytes"]), 4)})
    pooled_repeat = sum(x["duplicates_and_quotation"]["exact_repeat_bytes"] for x in summaries)
    pooled_bytes = sum(x["duplicates_and_quotation"]["tool_result_bytes"] for x in summaries)
    return {"sessions": len(summaries), "calls": sum(x["calls"] for x in summaries), "M_tokens": pooled["M"],
            "pooled_share_of_M": shares,
            "pooled_tool_result_tokens_by_tool_share_of_M": {k: round(v / pooled["M"], 4)
                                                            for k, v in sorted(by_tool.items(), key=lambda kv: -kv[1])[:8]},
            "pooled_exact_repeat_share_of_result_bytes": round(pooled_repeat / max(1, pooled_bytes), 4),
            "thinking_measured_in_all_sessions": all(x["M_buckets"]["thinking_is_measured"] for x in summaries),
            "per_session": per_session}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("transcripts", nargs="+")
    parser.add_argument("--out", required=True)
    parser.add_argument("--quotation", action="store_true", help="also run the (slow, weak) quoted-later proxy")
    args = parser.parse_args()
    if len(args.transcripts) == 1:
        result = summarize(args.transcripts[0], quotation=True)
    else:
        result = pool([summarize(path, quotation=args.quotation) for path in args.transcripts])
    Path(args.out).write_text(json.dumps(result, indent=1) + "\n")
    shown = {k: v for k, v in result.items() if k not in ("duplicates_and_quotation", "per_session")}
    print(json.dumps(shown, indent=1))


if __name__ == "__main__":
    main()
