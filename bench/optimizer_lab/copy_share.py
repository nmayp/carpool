"""How much of what an agent writes copies its context, and how much of what tools return is removable without loss?

For each session, in order:
  * tool-call arguments: the share of argument bytes, in lines of at least 20 characters, that already appear verbatim in an
    earlier tool result, tool input or assistant text of the same session (a ceiling for reference-coded edits), by tool;
    for Edit also the share of old strings found verbatim in an earlier result;
  * tool results: bytes removable by deterministic lossless rewrites (ANSI escapes, progress-bar redraws, trailing
    spaces, blank-line runs, runs of identical lines), Read line-number prefixes separately, and the share of result
    bytes in lines already seen in an earlier result.
Only counts and shares are written, never text.

    python bench/optimizer_lab/copy_share.py TRANSCRIPT [TRANSCRIPT ...] --out results/copy-share-x.json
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

MIN_LINE = 20
LONG_LEAF = 120
ANSI = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]")
LINE_NUMBER = re.compile(r"^\s*\d+[→\t]")


def leaves(value, key=""):
    """String leaves of a tool input with the key they sit under."""
    if isinstance(value, str):
        yield key, value
    elif isinstance(value, dict):
        for k, v in value.items():
            yield from leaves(v, k)
    elif isinstance(value, list):
        for v in value:
            yield from leaves(v, key)


def norm(line: str) -> str:
    return LINE_NUMBER.sub("", line).strip()


def known_lines(text: str):
    for line in text.split("\n"):
        stripped = norm(line)
        if len(stripped) >= MIN_LINE:
            yield stripped


def copied_bytes(text: str, seen) -> int:
    total = 0
    for line in text.split("\n"):
        stripped = line.strip()
        if len(stripped) >= MIN_LINE and stripped in seen:
            total += len(line.encode()) + 1
    return total


WINDOW = 20


def strip_prefixes(text: str) -> str:
    return "\n".join(LINE_NUMBER.sub("", line) for line in text.split("\n"))


def windows_of(text: str):
    flat = " ".join(text.split())
    return {hash(flat[i:i + WINDOW]) for i in range(len(flat) - WINDOW + 1)}


def near_copied(text: str, seen_windows):
    """Secondary measure, not the pre-registered one: (characters inside any 20-character window seen earlier,
    characters), whitespace collapsed. Unlike the whole-line measure it also counts lines edited a little."""
    flat = " ".join(text.split())
    covered = bytearray(len(flat))
    for i in range(len(flat) - WINDOW + 1):
        if hash(flat[i:i + WINDOW]) in seen_windows:
            covered[i:i + WINDOW] = b"\x01" * WINDOW
    return sum(covered), len(flat)


def removable(text: str):
    """Bytes removed by each lossless stage, applied in order, and the cleaned text."""
    sizes = {}
    start = len(text.encode())
    cleaned = ANSI.sub("", text)
    sizes["ansi"] = start - len(cleaned.encode())
    before = len(cleaned.encode())
    cleaned = "\n".join(line[:-1] if line.endswith("\r") else line for line in cleaned.split("\n"))
    sizes["crlf"] = before - len(cleaned.encode())
    before = len(cleaned.encode())
    cleaned = "\n".join(line.split("\r")[-1] for line in cleaned.split("\n"))
    sizes["progress_redraws"] = before - len(cleaned.encode())
    before = len(cleaned.encode())
    cleaned = "\n".join(line.rstrip() for line in cleaned.split("\n"))
    sizes["trailing_spaces"] = before - len(cleaned.encode())
    before = len(cleaned.encode())
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    sizes["blank_runs"] = before - len(cleaned.encode())
    before = len(cleaned.encode())
    lines, out, i = cleaned.split("\n"), [], 0
    while i < len(lines):
        j = i
        while j + 1 < len(lines) and lines[j + 1] == lines[i] and lines[i].strip():
            j += 1
        run = j - i + 1
        out.append(lines[i])
        if run >= 3:  # collapse to one line plus a marker; shorter runs would not pay for the marker
            out.append(f"(x{run})")
        else:
            out.extend(lines[i + 1:j + 1])
        i = j + 1
    cleaned = "\n".join(out)
    sizes["identical_runs"] = before - len(cleaned.encode())
    return sizes, cleaned


def session(path):
    calls = st.load(path)
    tool_of = {b.get("id"): b.get("name", "?") for c in calls for b in c["blocks"] if b.get("type") == "tool_use"}
    seen_any, seen_results, seen_windows = set(), set(), set()
    result_texts = []
    args = defaultdict(lambda: {"bytes": 0, "copied": 0, "near": 0, "near_total": 0, "long_bytes": 0, "long_copied": 0})
    edits = {"old_strings": 0, "old_bytes": 0, "old_found": 0, "old_found_bytes": 0, "old_short": 0,
             "old_in_context_bytes": 0}
    input_texts = []
    results = defaultdict(lambda: {"bytes": 0, "repeated": 0, "removed": defaultdict(int)})
    prefix_bytes = 0
    read_bytes = 0
    for call in calls:
        for block in call["blocks"]:
            if block.get("type") == "text":
                seen_any.update(known_lines(block.get("text") or ""))
                seen_windows |= windows_of(block.get("text") or "")
        for block in call["blocks"]:
            if block.get("type") != "tool_use":
                continue
            name = block.get("name", "?")
            for key, text in leaves(block.get("input")):
                size = len(text.encode())
                copied = copied_bytes(text, seen_any)
                entry = args[name]
                entry["bytes"] += size
                entry["copied"] += copied
                covered, flat = near_copied(text, seen_windows)
                entry["near"] += covered
                entry["near_total"] += flat
                if size >= LONG_LEAF:
                    entry["long_bytes"] += size
                    entry["long_copied"] += copied
                if name == "Edit" and key == "old_string":
                    edits["old_strings"] += 1
                    edits["old_bytes"] += size
                    edits["old_short"] += size < 40
                    if text and any(text in earlier for earlier in result_texts):
                        edits["old_found"] += 1
                        edits["old_found_bytes"] += size
                    if text and (any(text in earlier for earlier in result_texts)
                                 or any(text in earlier for earlier in input_texts)):
                        edits["old_in_context_bytes"] += size
            for key, text in leaves(block.get("input")):
                input_texts.append(text)
                seen_any.update(known_lines(text))
                seen_windows |= windows_of(text)
        for block in call["after"]:
            if block.get("type") != "tool_result":
                continue
            text = st.result_text(block)
            name = tool_of.get(block.get("tool_use_id"), "?")
            group = "Bash" if name == "Bash" else ("Read" if name == "Read" else "other")
            entry = results[group]
            size = len(text.encode())
            entry["bytes"] += size
            entry["repeated"] += copied_bytes("\n".join(norm(l) for l in text.split("\n")), seen_results)
            sizes, _ = removable(text)
            for k, v in sizes.items():
                entry["removed"][k] += v
            if name == "Read":
                read_bytes += size
                prefix_bytes += sum(len(m.group(0).encode()) for m in (LINE_NUMBER.match(l) for l in text.split("\n")) if m)
            plain = strip_prefixes(text)
            result_texts.append(plain)
            seen_results.update(known_lines(text))
            seen_any.update(known_lines(text))
            seen_windows |= windows_of(plain)
    return {"args": {k: dict(v) for k, v in args.items()}, "edits": edits,
            "results": {k: {"bytes": v["bytes"], "repeated": v["repeated"], "removed": dict(v["removed"])} for k, v in results.items()},
            "read_bytes": read_bytes, "read_prefix_bytes": prefix_bytes}


def pool(sessions):
    args = defaultdict(lambda: defaultdict(int))
    edits = defaultdict(int)
    results = defaultdict(lambda: {"bytes": 0, "repeated": 0, "removed": defaultdict(int)})
    read_bytes = prefix = 0
    for s in sessions:
        for name, v in s["args"].items():
            for k, x in v.items():
                args[name][k] += x
        for k, x in s["edits"].items():
            edits[k] += x
        for name, v in s["results"].items():
            results[name]["bytes"] += v["bytes"]
            results[name]["repeated"] += v["repeated"]
            for k, x in v["removed"].items():
                results[name]["removed"][k] += x
        read_bytes += s["read_bytes"]
        prefix += s["read_prefix_bytes"]
    total_args = sum(v["bytes"] for v in args.values()) or 1
    report_args = {name: {"share_of_argument_bytes": round(v["bytes"] / total_args, 4),
                          "copied_share": round(v["copied"] / max(1, v["bytes"]), 4),
                          "near_copy_share_secondary": round(v["near"] / max(1, v["near_total"]), 4),
                          "share_in_strings_of_120_bytes_or_more": round(v["long_bytes"] / max(1, v["bytes"]), 4),
                          "copied_share_within_those": round(v["long_copied"] / max(1, v["long_bytes"]), 4)}
                   for name, v in sorted(args.items(), key=lambda kv: -kv[1]["bytes"])[:6]}
    edit_write = sum(args[t]["copied"] for t in ("Edit", "Write", "MultiEdit"))
    edit_write_near = sum(args[t]["near"] for t in ("Edit", "Write", "MultiEdit"))
    edit_write_flat = sum(args[t]["near_total"] for t in ("Edit", "Write", "MultiEdit")) or 1
    edit_write_bytes = sum(args[t]["bytes"] for t in ("Edit", "Write", "MultiEdit")) or 1
    result_bytes = sum(v["bytes"] for v in results.values()) or 1
    removed = defaultdict(int)
    for v in results.values():
        for k, x in v["removed"].items():
            removed[k] += x
    return {"sessions": len(sessions), "argument_bytes": total_args, "arguments_by_tool": report_args,
            "copied_share_overall": round(sum(v["copied"] for v in args.values()) / total_args, 4),
            "copied_share_edit_write_multiedit": round(edit_write / edit_write_bytes, 4),
            "near_copy_share_edit_write_multiedit_secondary": round(edit_write_near / edit_write_flat, 4),
            "near_copy_share_overall_secondary": round(sum(v["near"] for v in args.values()) / max(1, sum(v["near_total"] for v in args.values())), 4),
            "edit_write_multiedit_share_of_argument_bytes": round(edit_write_bytes / total_args, 4),
            "edit_old_strings": {"count": edits["old_strings"], "shorter_than_40_bytes": round(edits["old_short"] / max(1, edits["old_strings"]), 4),
                                 "found_verbatim_in_earlier_result_share_of_bytes": round(edits["old_found_bytes"] / max(1, edits["old_bytes"]), 4),
                                 "found_in_earlier_result_or_tool_input_share_of_bytes": round(edits["old_in_context_bytes"] / max(1, edits["old_bytes"]), 4),
                                 "share_of_all_argument_bytes": round(edits["old_bytes"] / total_args, 4),
                                 "found_share_of_count": round(edits["old_found"] / max(1, edits["old_strings"]), 4)},
            "result_bytes": result_bytes,
            "results_by_tool": {k: {"share_of_result_bytes": round(v["bytes"] / result_bytes, 4),
                                    "repeated_line_share": round(v["repeated"] / max(1, v["bytes"]), 4),
                                    "lossless_removable_share": round(sum(v["removed"].values()) / max(1, v["bytes"]), 4)}
                                for k, v in sorted(results.items(), key=lambda kv: -kv[1]["bytes"])},
            "lossless_removable_share_overall": round(sum(removed.values()) / result_bytes, 4),
            "lossless_removable_by_stage_share": {k: round(v / result_bytes, 4) for k, v in sorted(removed.items(), key=lambda kv: -kv[1])},
            "repeated_line_share_overall": round(sum(v["repeated"] for v in results.values()) / result_bytes, 4),
            "read_line_number_prefix_share_of_read_bytes": round(prefix / max(1, read_bytes), 4)}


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
