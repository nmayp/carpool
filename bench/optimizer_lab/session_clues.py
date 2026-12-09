"""Where the uncached tokens of a one-task subagent session go: reminders the harness injects mid-task, tool results, and
output. Offline analysis of saved Claude Code subagent transcripts (live runs already made; no new requests).

Every model call writes to the cache what is new since the previous call: that call's output and whatever arrived after it
(tool results, user text, and attachments the harness renders into the prompt). A least-squares fit of each task call's
cache write on those parts gives tokens per character for each kind. The injected U of a run is the attachment
coefficient times the attachment characters that reached its task calls. Attachments with no rendered text are not sent
and are skipped.

    python -m bench.optimizer_lab.session_clues --runs RUNS.json --root WORKSPACE --out bench/optimizer_lab/results/X.json
RUNS.json: [{"task", "arm", "session", "transcript"}, ...]; a run's task starts at the first user text that contains its
workspace folder (live_pilot.folder(task, session) under --root). Only aggregates and public fixture ids are written.
"""
from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path

import numpy as np

from bench.optimizer_lab import live_pilot as lp

PARTS = ("prev_output", "result", "user", "attach")


def text_len(value) -> int:
    """Characters of the text a block carries (tool results and rendered attachments nest their text in lists of dicts)."""
    if value is None:
        return 0
    if isinstance(value, str):
        return len(value)
    if isinstance(value, list):
        return sum(text_len(v) for v in value)
    if isinstance(value, dict):
        for key in ("text", "content"):
            if key in value:
                return text_len(value[key])
    return len(json.dumps(value, ensure_ascii=False))


def _empty():
    return {"result": 0, "user": 0, "attach": Counter(), "texts": []}


def calls(path):
    """Ordered model calls of one transcript (records of one response are merged by message id). Each call has its usage,
    the names of the tools it called, and `before`: the characters that arrived since the previous call."""
    out, by_id, pending = [], {}, _empty()
    for line in Path(path).read_text().splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        kind, message = event.get("type"), event.get("message") or {}
        if kind == "assistant" and message.get("usage") and message.get("model") != "<synthetic>":
            ident = message.get("id")
            if ident not in by_id:
                by_id[ident] = {"usage": message["usage"], "tools": [], "before": pending}
                out.append(by_id[ident])
                pending = _empty()
            call = by_id[ident]
            if message["usage"].get("output_tokens", 0) >= call["usage"].get("output_tokens", 0):
                call["usage"] = message["usage"]
            call["tools"] += [b.get("name") for b in message.get("content") or [] if b.get("type") == "tool_use"]
        elif kind == "user":
            content = message.get("content")
            if isinstance(content, str):
                pending["user"] += len(content)
                pending["texts"].append(content)
            elif isinstance(content, list):
                for block in content:
                    if block.get("type") == "tool_result":
                        pending["result"] += text_len(block.get("content"))
                    elif block.get("type") == "text":
                        pending["user"] += len(block.get("text", ""))
                        pending["texts"].append(block.get("text", ""))
        elif kind == "attachment" and event.get("rendered") is not None:
            pending["attach"][(event.get("attachment") or {}).get("type", "?")] += text_len(event["rendered"])
    return out


def task_calls(cs, marker):
    """The calls from the first one whose preceding user text contains `marker` onwards, each with the parts it wrote."""
    start = next((k for k, c in enumerate(cs) if any(marker in t for t in c["before"]["texts"])), None)
    if start is None:
        return []
    rows = []
    for k in range(start, len(cs)):
        c, u = cs[k], cs[k]["usage"]
        rows.append({"write": u.get("cache_creation_input_tokens", 0) + u.get("input_tokens", 0),
                     "output": u.get("output_tokens", 0), "tools": c["tools"],
                     "prev_output": cs[k - 1]["usage"].get("output_tokens", 0) if k else 0,
                     "result": c["before"]["result"], "user": c["before"]["user"],
                     "attach": sum(c["before"]["attach"].values()), "attach_by_kind": dict(c["before"]["attach"])})
    return rows


def fit(rows):
    """Least squares of each call's write on PARTS plus an intercept: {part: tokens per unit, "const", "r2", "n"}."""
    x = np.array([[r[p] for p in PARTS] + [1.0] for r in rows], dtype=float)
    y = np.array([r["write"] for r in rows], dtype=float)
    coef, *_ = np.linalg.lstsq(x, y, rcond=None)
    resid = y - x @ coef
    r2 = 1 - float(resid @ resid) / float(((y - y.mean()) ** 2).sum()) if len(y) > 1 else 1.0
    return {p: round(float(c), 4) for p, c in zip(PARTS, coef)} | {"const": round(float(coef[-1]), 1),
                                                                    "r2": round(r2, 4), "n": len(rows)}


def analyse(runs, root: Path, threshold=1500):
    per_run = []
    for r in runs:
        rows = task_calls(calls(r["transcript"]), str(Path(root) / lp.folder(r["task"], r["session"])))
        per_run.append({"task": r["task"], "arm": r["arm"], "rows": rows})
    model = fit([row for pr in per_run for row in pr["rows"]])
    out = {"label": "offline analysis of saved live transcripts (Claude Code subagents); injected-U and no-injection figures "
                    "are replay estimates, not live measurements",
           "fit": model, "per_arm": {}}
    for arm in sorted({pr["arm"] for pr in per_run}):
        prs = [pr for pr in per_run if pr["arm"] == arm]
        kinds, tools, injected, task_u = Counter(), Counter(), [], []
        for pr in prs:
            for row in pr["rows"]:
                kinds.update(row["attach_by_kind"])
                tools.update(row["tools"])
            injected.append(model["attach"] * sum(row["attach"] for row in pr["rows"]))
            task_u.append(sum(row["write"] + row["output"] for row in pr["rows"]))
        n, ncalls = len(prs), sum(len(pr["rows"]) for pr in prs)
        rows = [row for pr in prs for row in pr["rows"]]
        parts = {"output": sum(row["output"] for row in rows)} | {
            f"written_{p}": model[p] * sum(row[p] for row in rows) for p in PARTS} | {"written_const": model["const"] * ncalls}
        out["per_arm"][arm] = {
            "runs": n,
            "task_U_per_run": round(sum(task_u) / n, 1),
            "task_U_parts_per_run": {k: round(v / n, 1) for k, v in parts.items()},
            "attach_chars_per_run_by_kind": {k: round(v / n, 1) for k, v in sorted(kinds.items())},
            "injected_U_per_run": round(sum(injected) / n, 1),
            "injected_U_min": round(min(injected), 1),
            "runs_with_injected_U_at_least": {str(threshold): sum(i >= threshold for i in injected)},
            "injected_share_of_task_U": round(sum(injected) / sum(task_u), 4),
            "tool_calls_per_run_by_name": {k: round(v / n, 2) for k, v in sorted(tools.items())},
            "result_chars_per_run": round(sum(row["result"] for pr in prs for row in pr["rows"]) / n, 1),
            "output_per_call": round(sum(row["output"] for pr in prs for row in pr["rows"]) / ncalls, 1),
            "calls_per_run": round(ncalls / n, 2)}
    return out


def combined(clues, report, base="default", arm="low"):
    """Replay estimate: U per accepted task of `arm` with no mid-task injection against `base` as measured (both with the
    launch turn). `report`: a live_pilot session_report result for the same runs."""
    a, b = report["per_arm"][base], report["per_arm"][arm]
    inj_a, inj_b = clues["per_arm"][base]["injected_U_per_run"], clues["per_arm"][arm]["injected_U_per_run"]
    u_a_free = a["U_per_run"] - inj_a
    u_b_free = b["U_per_run"] - inj_b
    return {"base_U_per_run": a["U_per_run"], f"{arm}_U_per_run": b["U_per_run"],
            "base_without_injection": round(u_a_free, 1), f"{arm}_without_injection": round(u_b_free, 1),
            "saving_injection_only": round(1 - u_a_free / a["U_per_run"], 4),
            f"saving_{arm}_only": round(1 - b["U_per_run"] / a["U_per_run"], 4),
            f"saving_{arm}_and_no_injection": round(1 - u_b_free / a["U_per_run"], 4)}


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--runs", type=Path, required=True)
    p.add_argument("--root", type=Path, required=True)
    p.add_argument("--report", type=Path, help="live_pilot session-report result for the same runs, for the combined estimate")
    p.add_argument("--out", type=Path)
    args = p.parse_args(argv)
    result = analyse(json.loads(args.runs.read_text()), args.root)
    if args.report:
        result["combined_estimate"] = combined(result, json.loads(args.report.read_text()))
    text = json.dumps(result, indent=1)
    if args.out:
        args.out.write_text(text + "\n")
    print(text)


if __name__ == "__main__":
    main()
