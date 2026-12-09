"""Do fixture-level step savings transfer to real sessions? Replay sizing on saved Claude Code traces (aggregates only).

Arm V (verify on change) saves a separate test step after a file change; arm K (attach the files a task names) saves the
reads of files named in the user's message. On saved traces this measures, per set, the share of U (uncached input plus
output) those steps carry: the call's output plus its write when it re-enters the next prompt.

  v_test_cmd     calls whose only tool uses are test commands (Bash) right after a call that changed a file
  v_upper        calls whose only tool uses are Bash right after a call that changed a file (any verification a hook could
                 run; an upper bound)
  k_named_reads  calls whose only tool uses Read files named in the preceding user message

Replay estimate; no quality claim.

    python -m bench.optimizer_lab.step_transfer --data DIR --out bench/optimizer_lab/results/step-transfer.json
"""
from __future__ import annotations

import argparse
import glob
import json
import re
from pathlib import Path

from bench.optimizer_lab import session_tokens as st

TEST_CMD = re.compile(r"\b(pytest|py\.test|unittest|npm (run )?test|yarn test|pnpm test|cargo test|go test|make test|"
                      r"jest|vitest|mocha|tox|nox|ctest|bun test|deno test|phpunit|rspec|mvn test|gradle test|dotnet test)\b")
CHANGE = {"Edit", "Write", "MultiEdit", "NotebookEdit"}
NAME = re.compile(r"[\w./-]+\.[A-Za-z0-9]{1,6}\b")


def opening_text(path):
    """Text of the main-thread user messages before the first model call (the task as typed); load() starts at a call."""
    texts = []
    for line in Path(path).read_text().splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if not st.keep_event(event):
            continue
        message = event.get("message") or {}
        if event.get("type") == "assistant" and message.get("usage"):
            break
        if event.get("type") == "user":
            content = message.get("content")
            if isinstance(content, str):
                texts.append(content)
            elif isinstance(content, list):
                texts += [b.get("text", "") for b in content if b.get("type") == "text"]
    return texts


def session(path):
    calls = st.load(path)
    out = {"calls": len(calls), "uncached": 0, "v_test_cmd": 0.0, "v_upper": 0.0, "k_named_reads": 0.0,
           "n_v_test_cmd": 0, "n_v_upper": 0, "n_k_named_reads": 0}
    previous = set()
    named = {Path(m).name for t in opening_text(path) for m in NAME.findall(t)}
    for i, c in enumerate(calls):
        usage = c["usage"]
        out["uncached"] += usage.get("input_tokens", 0) + usage.get("cache_creation_input_tokens", 0) + usage.get("output_tokens", 0)
        uses = [b for b in c["blocks"] if b.get("type") == "tool_use"]
        names = {u.get("name") for u in uses}
        saved = usage.get("output_tokens", 0) * (2 if i + 1 < len(calls) else 1)
        changed_before = bool(previous & CHANGE)
        if names == {"Bash"} and changed_before:
            out["v_upper"] += saved
            out["n_v_upper"] += 1
            if all(TEST_CMD.search(str((u.get("input") or {}).get("command", ""))) for u in uses):
                out["v_test_cmd"] += saved
                out["n_v_test_cmd"] += 1
        if names == {"Read"} and named and all(Path(str((u.get("input") or {}).get("file_path", ""))).name in named for u in uses):
            out["k_named_reads"] += saved
            out["n_k_named_reads"] += 1
        else:
            named = set()
        previous = names
        texts = [b.get("text", "") for b in c["after"] if b.get("type") == "text"]
        if texts and not any(b.get("type") == "tool_result" for b in c["after"]):
            named = {Path(m).name for t in texts for m in NAME.findall(t)}
    return out


def pool(name, files):
    rows = [session(f) for f in files]
    u = sum(r["uncached"] for r in rows)
    share = lambda k: round(100 * sum(r[k] for r in rows) / u, 2) if u else None
    return {"set": name, "sessions": len(rows), "calls": sum(r["calls"] for r in rows),
            **{f"{k}_share_pct": share(k) for k in ("v_test_cmd", "v_upper", "k_named_reads")},
            **{f"{k}_calls": sum(r[f"n_{k}"] for r in rows) for k in ("v_test_cmd", "v_upper", "k_named_reads")}}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", required=True, help="directory with data/cc, data/wisp_split, data/wisp_heldout_split, lead_now.jsonl")
    parser.add_argument("--out")
    args = parser.parse_args()
    d = args.data
    sets = [("set1", sorted(glob.glob(f"{d}/data/cc/*.jsonl"))), ("set2", sorted(glob.glob(f"{d}/data/wisp_split/*.jsonl"))),
            ("heldout_short", sorted(glob.glob(f"{d}/data/wisp_heldout_split/*.jsonl"))), ("lead", [f"{d}/lead_now.jsonl"])]
    result = {"label": "replay estimate on saved traces: share of U carried by the steps arms V and K remove; no quality claim",
              "sets": [pool(n, [f for f in fs if Path(f).exists()]) for n, fs in sets]}
    text = json.dumps(result, indent=1)
    if args.out:
        Path(args.out).write_text(text + "\n")
    print(text)


if __name__ == "__main__":
    main()
