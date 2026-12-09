"""Combined replay estimate per session set: which stack of mechanisms reaches the 25% target, and how much thinking would
still have to be cut. Replay estimate only; each component's quality evidence is tracked separately in the diary.

Components (shares of U at the generic 0.1x read price, from saved traces):
  byte_identical    keep-alive + tail marker + per-message effort where request-equivalent (stack-*.json; quality-neutral)
  thinking_drops    miss-aware previous-step drop + end-of-turn drop (stack-*.json; quality test: gpu-thinking-drop)
  stubs_first_write argument stubs (Write/Edit inputs and Bash commands over 120 bytes) counted only for their first write,
                    so they do not overlap with the rewrite savings above (output_anatomy; quality test: protocol-arms S)
  caps_first_write  Bash and Read results capped at ingestion at CAP bytes (head and tail), first write only, before re-reads
  thinking_cut_f    generated thinking reduced by a fraction f: removes f x (thinking generated + first write) (effort, arm E)

    python -m bench.optimizer_lab.combined_estimate --data DIR --out bench/optimizer_lab/results/combined-estimate.json

DIR holds the downloaded public traces (data/cc, data/wisp_split, data/wisp_heldout_split) and lead_now.jsonl.
"""
from __future__ import annotations

import argparse
import glob
import json
from collections import defaultdict
from pathlib import Path

from bench.optimizer_lab import output_anatomy as oa
from bench.optimizer_lab import session_tokens as st
from bench.optimizer_lab import sizing

CAP = 2000
TARGET = 0.25


def caps_first_write(files, attribution):
    total, beyond = defaultdict(float), defaultdict(float)
    for f in files:
        calls = st.load(f)
        names = {b.get("id"): b.get("name") for c in calls for b in c["blocks"] if b.get("type") == "tool_use"}
        for c in calls:
            for b in c["after"]:
                if b.get("type") == "tool_result":
                    tool = names.get(b.get("tool_use_id"), "?")
                    group = "Bash" if tool == "Bash" else ("Read" if tool == "Read" else None)
                    if group:
                        n = len(st.result_text(b).encode())
                        total[group] += n
                        beyond[group] += max(0, n - CAP)
    return sum(attribution.get(f"tool_results:{g}", {}).get("share_p0", 0) * beyond[g] / total[g] for g in total if total[g])


def stubs_first_write(files):
    saved = uncached = 0.0
    for f in files:
        s = oa.session(f)
        first_per_byte = s["argument_charge"]["first_write"] / s["argument_bytes"] if s["argument_bytes"] else 0.0
        saved += (s["saved_bytes"]["stub"][1] + s["saved_bytes"]["stub_bash"][1]) * first_per_byte
        uncached += s["uncached"]
    return saved / uncached if uncached else 0.0


def estimate(name, files, stack_path, sizing_result):
    stack = json.loads(Path(stack_path).read_text())["by_read_multiplier"]["generic_0.1"]
    attribution = sizing_result["attribution"]
    thinking = attribution.get("thinking", {}).get("share_p0", 0.0)
    thinking_real = attribution.get("thinking", {}).get("share_real", 0.0)  # of U with cache-miss rewrites, as the goal counts
    parts = {"byte_identical": stack["byte_identical"],
             "thinking_drops": stack["drop_previous_step"] + stack["drop_end_of_turn"],
             "stubs_first_write": stubs_first_write(files),
             "caps_first_write": caps_first_write(files, attribution)}
    without_cut = sum(parts.values())
    need = max(0.0, (TARGET - without_cut) / thinking) if thinking else None
    return {"set": name, "components": {k: round(v, 4) for k, v in parts.items()}, "thinking_share_p0": round(thinking, 4),
            "thinking_share_real": round(thinking_real, 4),
            "total_without_thinking_cut": round(without_cut, 4),
            "total_without_drops_or_cut": round(without_cut - parts["thinking_drops"], 4),
            "thinking_cut_needed_for_25pct": round(need, 3) if need is not None else None}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", required=True, help="directory with the downloaded traces (see the module docstring)")
    parser.add_argument("--out")
    args = parser.parse_args()
    d, r = args.data, "bench/optimizer_lab/results"
    sets = [("set1", sorted(glob.glob(f"{d}/data/cc/*.jsonl")), f"{r}/stack-public-claude-code-18.json"),
            ("set2", sorted(glob.glob(f"{d}/data/wisp_split/*.jsonl")), f"{r}/stack-public-wisp.json"),
            ("heldout_short", sorted(glob.glob(f"{d}/data/wisp_heldout_split/*.jsonl")), f"{r}/stack-public-wisp-heldout-short.json"),
            ("lead", [f"{d}/lead_now.jsonl"], f"{r}/stack-lead.json")]
    out = []
    for name, files, stack_path in sets:
        sz = sizing.pool([sizing.session(f) for f in files])
        out.append(estimate(name, files, stack_path, sz))
        print(json.dumps(out[-1]), flush=True)
    result = {"label": "replay estimate on saved traces (generic 0.1x reads); components need their own quality evidence",
              "cap_bytes": CAP, "target": TARGET, "sets": out,
              "note": "lead stack-*.json is from the earlier, shorter lead transcript; the other lead components use the current one"}
    if args.out:
        Path(args.out).write_text(json.dumps(result, indent=1) + "\n")


if __name__ == "__main__":
    main()
