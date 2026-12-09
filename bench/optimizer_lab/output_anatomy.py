"""Where do generated tool-call arguments go, and how much could an output-side protocol remove? Replay estimate on
saved traces; aggregates only.

Tool-call argument tokens are charged three times under native caching: generated, written when they re-enter the next
prompt, and rewritten on later misses (`sizing.session`). Each session's three totals are spread over the argument
fields in proportion to their bytes, so a field's footprint is its byte share times the session's argument charge.
Three mechanisms are sized against that footprint (all change what the model emits or sees, so none is quality-neutral):

  stub_bash  the same for Bash.command over STUB_BYTES (heredoc scripts and file writes run through the shell).
  stub    after a tool has run, large inputs (Write.content, Edit.new_string, MultiEdit edits, NotebookEdit.new_source)
          are replaced in the history by a short stub before they are first cached: saves the first write and rewrites
          beyond STUB_BYTES; generation is unchanged.
  anchor  Edit.old_string re-emits text that is already in the file; a short anchor (first and last line, at most
          ANCHOR_BYTES) would do: saves generation, first write and rewrites of the rest.
  diff    a Write to a path whose full content is known from earlier in the session (a previous Write, an Edit applied
          to known content, or a whole-file Read) could be sent as changed lines plus a little context: saves the
          unchanged remainder in all three charges.

    python -m bench.optimizer_lab.output_anatomy TRANSCRIPT [...] --out bench/optimizer_lab/results/output-anatomy-x.json
"""
from __future__ import annotations

import argparse
import difflib
import json
import re
from collections import defaultdict

from bench.optimizer_lab import session_tokens as st
from bench.optimizer_lab import sizing

STUB_BYTES, ANCHOR_BYTES, DIFF_CONTEXT = 120, 160, 1
STUBBABLE = {("Write", "content"), ("Edit", "new_string"), ("MultiEdit", "edits"), ("NotebookEdit", "new_source")}
READ_LINE = re.compile(r"^\s*\d+(?:\t|→)(.*)$")


def read_content(text):
    """Whole-file text from a Read result in line-numbered form, else None."""
    lines = text.split("\n")
    body = [READ_LINE.match(ln) for ln in lines if ln.strip()]
    if not body or not all(body):
        return None
    return "\n".join(m.group(1) for m in body)


def diff_bytes(old, new):
    """Bytes of a hunk-style edit: changed new lines plus DIFF_CONTEXT lines of context per hunk, and a small header."""
    a, b = old.split("\n"), new.split("\n")
    total = 0
    for group in difflib.SequenceMatcher(None, a, b, autojunk=False).get_grouped_opcodes(DIFF_CONTEXT):
        total += 16  # hunk header / anchor
        for tag, i1, i2, j1, j2 in group:
            if tag == "equal":
                total += sum(len(x.encode()) + 1 for x in b[j1:j2])
            elif tag in ("replace", "insert"):
                total += sum(len(x.encode()) + 1 for x in b[j1:j2])
            else:
                total += 8  # a deletion marker per hunk part
    return min(total, len(new.encode()))


def anchor_bytes(old_string):
    """A unique-anchor replacement for old_string: its first and last line, capped at ANCHOR_BYTES."""
    lines = old_string.split("\n")
    anchor = lines[0] if len(lines) == 1 else lines[0] + "\n" + lines[-1]
    return min(len(old_string.encode()), len(anchor.encode()), ANCHOR_BYTES)


def fields_of(block):
    name, data = block.get("name", "?"), block.get("input") or {}
    if not isinstance(data, dict):
        return [(name, "_", st.size(data))]
    return [(name, key, st.size(value)) for key, value in data.items()]


def session(path):
    calls = st.load(path)
    charge = sizing.session(path)["charge"].get("tool_call_arguments", {})
    gen, first, rewrite = (charge.get(k, 0.0) for k in ("generated", "first_write", "rewrite"))
    by_field = defaultdict(float)
    savings_bytes = {"stub": [0.0, 0.0], "stub_bash": [0.0, 0.0], "anchor": [0.0, 0.0], "diff": [0.0, 0.0]}  # [gen, writes]
    writes = {"known_prior": 0, "partial_or_unseen": 0, "known_prior_bytes": 0, "other_bytes": 0, "unchanged_bytes": 0}
    known = {}  # path -> full content known so far
    pending_reads = {}  # tool_use id -> path of a whole-file Read
    for call in calls:
        for block in call["blocks"]:
            if block.get("type") != "tool_use":
                continue
            name, data = block.get("name", "?"), block.get("input") or {}
            for tool, key, size in fields_of(block):
                by_field[f"{tool}.{key}"] += size
                if (tool, key) in STUBBABLE and size > STUB_BYTES:
                    savings_bytes["stub"][1] += size - STUB_BYTES
                if (tool, key) == ("Bash", "command") and size > STUB_BYTES:
                    savings_bytes["stub_bash"][1] += size - STUB_BYTES
            if not isinstance(data, dict):
                continue
            target = data.get("file_path") or data.get("path") or data.get("notebook_path")
            if name == "Read" and target and not data.get("offset") and not data.get("limit"):
                pending_reads[block.get("id")] = target
            elif name == "Edit" and isinstance(data.get("old_string"), str):
                old, new = data["old_string"], data.get("new_string") or ""
                saved = len(old.encode()) - anchor_bytes(old)
                savings_bytes["anchor"][0] += saved
                savings_bytes["anchor"][1] += saved
                if target in known:
                    text = known[target]
                    if old in text:
                        known[target] = text.replace(old, new) if data.get("replace_all") else text.replace(old, new, 1)
                    else:
                        known.pop(target)
            elif name == "Write" and isinstance(data.get("content"), str):
                new = data["content"]
                size = len(new.encode())
                if target in known:
                    edit = diff_bytes(known[target], new)
                    writes["known_prior"] += 1
                    writes["known_prior_bytes"] += size
                    writes["unchanged_bytes"] += size - edit
                    savings_bytes["diff"][0] += size - edit
                    savings_bytes["diff"][1] += size - edit
                else:
                    writes["partial_or_unseen"] += 1
                    writes["other_bytes"] += size
                if target:
                    known[target] = new
        for block in call["after"]:  # tool results arrive in the user message after the call
            if block.get("type") == "tool_result":
                path_read = pending_reads.pop(block.get("tool_use_id"), None)
                if path_read:
                    content = read_content(st.result_text(block))
                    if content is not None:
                        known[path_read] = content
    arg_bytes = sum(by_field.values())
    per_byte = {"generated": gen / arg_bytes if arg_bytes else 0.0,
                "writes": (first + rewrite) / arg_bytes if arg_bytes else 0.0}
    tokens = {m: b[0] * per_byte["generated"] + b[1] * per_byte["writes"] for m, b in savings_bytes.items()}
    # stub and diff overlap on Write.content: count the union once (diff first, stub on what is left of the writes)
    rows = st.analyse(calls)[0]
    uncached = sum(r["fresh"] + r["written"] + r["out"] for r in rows)
    return {"calls": len(calls), "uncached": uncached, "argument_charge": {"generated": gen, "first_write": first, "rewrite": rewrite},
            "argument_bytes": arg_bytes, "field_bytes": dict(by_field), "saved_tokens": tokens,
            "saved_bytes": {m: list(b) for m, b in savings_bytes.items()}, "writes": writes, "per_byte": per_byte}


def pool(sessions):
    uncached = sum(s["uncached"] for s in sessions)
    arg = defaultdict(float)
    fields = defaultdict(float)
    saved = defaultdict(float)
    writes = defaultdict(float)
    for s in sessions:
        for k, v in s["argument_charge"].items():
            arg[k] += v
        for k, v in s["field_bytes"].items():
            fields[k] += v
        for k, v in s["saved_tokens"].items():
            saved[k] += v
        for k, v in s["writes"].items():
            writes[k] += v
    arg_bytes = sum(fields.values())
    top = sorted(fields.items(), key=lambda kv: -kv[1])[:12]
    # union of diff and stub on Write.content: stub applies only to the writes part of what diff leaves
    diff_writes = sum(s["saved_bytes"]["diff"][1] * s["per_byte"]["writes"] for s in sessions)
    stub_after_diff = max(0.0, saved["stub"] - diff_writes)
    combined = saved["anchor"] + saved["diff"] + stub_after_diff
    pct = lambda x: round(100 * x / uncached, 2) if uncached else None
    return {"sessions": len(sessions), "uncached_input_plus_output": uncached,
            "argument_share_pct": {k: pct(v) for k, v in arg.items()},
            "top_fields_share_of_argument_bytes_pct": {k: round(100 * v / arg_bytes, 1) for k, v in top},
            "writes": dict(writes),
            "write_unchanged_share_of_known_prior_pct": round(100 * writes["unchanged_bytes"] / writes["known_prior_bytes"], 1)
            if writes["known_prior_bytes"] else None,
            "saving_pct_of_U": {"stub": pct(saved["stub"]), "stub_bash": pct(saved["stub_bash"]), "anchor": pct(saved["anchor"]),
                                "diff": pct(saved["diff"]), "combined_anchor_diff_stub": pct(combined),
                                "combined_with_bash_stub": pct(combined + saved["stub_bash"])},
            "label": "replay estimate on saved traces; changes model inputs and outputs, so no quality claim"}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("transcripts", nargs="+")
    parser.add_argument("--out")
    args = parser.parse_args()
    result = pool([session(p) for p in args.transcripts])
    text = json.dumps(result, indent=1)
    if args.out:
        with open(args.out, "w") as f:
            f.write(text + "\n")
    print(text)


if __name__ == "__main__":
    main()
