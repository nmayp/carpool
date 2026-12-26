"""Recoverable share of uncached tokens for context-side mechanisms, with the assumption that drives each number.

Reads the same transcripts as ``sizing.py`` and the sizing result for them. Tool-result sizes use a fixed 3.5 bytes per
token (sensitivity 3 and 4). A preview of K tokens per result with expansion probability q costs, per truncated result,
q times (one extra call plus the expanded tail). Aggregates only.

    python bench/optimizer_lab/headroom.py SIZING.json TRANSCRIPT [...] --out results/headroom-x.json
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

try:
    from . import session_tokens as st
except ImportError:  # run as a script
    import session_tokens as st

KS = (300, 500, 1000, 2000)
QS = (0.1, 0.3, 0.5)


def result_sizes(paths, bytes_per_token):
    sizes = []
    for path in paths:
        for call in st.load(path):
            for block in call["after"]:
                if block.get("type") == "tool_result":
                    sizes.append(len(st.result_text(block).encode()) / bytes_per_token)
    return sizes


def preview_table(sizes, call_cost):
    total = sum(sizes) or 1.0
    table = {}
    for k in KS:
        saved = sum(max(0.0, s - k) for s in sizes)
        truncated = [s for s in sizes if s > k]
        row = {"results_truncated": len(truncated), "tail_share_of_result_tokens": round(saved / total, 4)}
        for q in QS:
            # an expansion fetches the tail again (written once more) in an extra call
            cost = q * sum(call_cost + max(0.0, s - k) for s in truncated)
            row[f"net_share_of_result_tokens_q{q}"] = round((saved - cost) / total, 4)
        table[f"K={k}"] = row
    return table


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sizing")
    parser.add_argument("transcripts", nargs="+")
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    sizing = json.loads(Path(args.sizing).read_text())
    attribution = sizing["attribution"]
    output_real = sum(attribution.get(c, {}).get("share_real", 0) for c in ("thinking", "tool_call_arguments", "assistant_prose"))
    output_p0 = sum(attribution.get(c, {}).get("share_p0", 0) for c in ("thinking", "tool_call_arguments", "assistant_prose"))
    result_keys = [c for c in attribution if c.startswith("tool_results")]
    results_real = sum(attribution[c]["share_real"] for c in result_keys)
    results_p0 = sum(attribution[c]["share_p0"] for c in result_keys)
    # one extra call costs about twice the mean output of a call (generated, then written) plus a little overhead
    phases = sizing["output_by_phase"]
    calls = sum(p["calls"] for p in phases.values())
    mean_output = sum(p["calls"] * p["mean_output_per_call"] for p in phases.values()) / max(1, calls)
    call_cost = 2 * mean_output
    report = {"uncached_input_plus_output": sizing["uncached_input_plus_output"],
              "rewrite_share_of_uncached": sizing["rewrite_share_of_uncached"],
              "output_share_real": round(output_real, 4), "output_share_p0": round(output_p0, 4),
              "context_side_share_real": round(1 - output_real, 4), "context_side_share_p0": round(1 - output_p0, 4),
              "tool_results_share_real": round(results_real, 4), "tool_results_share_p0": round(results_p0, 4),
              "extra_call_cost_tokens": round(call_cost)}
    report["preview_tables_by_bytes_per_token"] = {
        str(b): preview_table(result_sizes(args.transcripts, b), call_cost) for b in (3.0, 3.5, 4.0)}
    Path(args.out).write_text(json.dumps(report, indent=1) + "\n")
    print(json.dumps(report, indent=1))


if __name__ == "__main__":
    main()
