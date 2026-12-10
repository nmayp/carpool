"""One scorecard for every live Claude Code test: uncached-plus-output savings (U) and the price-weighted bill.

Each test compares low effort (or batching) against default effort on fresh fixture tasks, run by Claude Code
subagents. This module reads the saved aggregate results and puts them on two bases:

  U      input + cache write + output, the research goal's metric (cache reads left out)
  bill   input + 1.25 cache write + 0.05 cache read + 5 output, in units of one input token: Claude Opus 5.5's list
         prices, the model every live test ran on (`price_weighted.OPUS_5_5`). The 0.1x-read figures used before stay in
         `price-weighted.json` under "base".

Single-session tests (one subagent per arm, tasks in sequence) are scored per task from their saved rows. Their launch
write is added at 1.25 for the "with launch" figure, using the warm write where an arm paid a cold launch (as the diary
did). Launch-turn cache reads are not stored for these tests and are left out. They have one session per arm, so no
bootstrap bound is given. One-task and batched tests take their bounds from the saved results and `price-weighted.json`.

`pins` reads the Claude Code version and model of each test from its saved transcripts (aggregates only).

    python -m bench.optimizer_lab.claude_code_scorecard --out bench/optimizer_lab/results/claude-code-scorecard.json \\
        [--pins NAME=RUNS.json ...]
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from bench.optimizer_lab.price_weighted import OPUS_5_5, cost, read_share

RESULTS = Path(__file__).resolve().parent / "results"

# name, results file, family, what is compared, gate verdict as recorded in the diary
SINGLE_SESSION = [
    ("live-effort-seq", "live-effort-seq.json", "large bug fix", "exploratory: one session per arm, no gate"),
    ("live-effort-confirm-bugfix_large", "live-effort-confirm-bugfix_large.json", "large bug fix",
     "fails: 16.8% with the launch write is under 25%"),
    ("live-effort-confirm-implement", "live-effort-confirm-implement.json", "implement",
     "passes at pilot scale: 32.0% with the launch write, null spread 1.8%"),
    ("setup-live", "setup-live.json", "large bug fix", "no claim: the default repeat cost 26% more than default"),
]
ONE_TASK = [
    ("one-task-sessions", "one-task-sessions.json", "large bug fix", "passes: 24 runs per arm, lower bound 34.3%"),
    ("one-task-implement", "one-task-implement.json", "implement", "fails: 13.1%, lower bound 8.5%"),
]
NOT_FINISHED = [
    ("live-effort-pilot", "small bug fix", "paused after 6 of 48 runs to re-plan; no comparison"),
    ("seq-sessions-bugfix_large3", "large bug fix", "stopped by nmayp after task 1 of 6; no comparison"),
]
# An arm whose launch was cold is charged the warm write of another arm (diary, live-effort-confirm result).
WARM_WRITE_FROM = {"live-effort-confirm-bugfix_large": {"default": "repeat"}}


def _saving(base, other):
    return round(1 - other / base, 4) if base and other is not None else None


def _per(total, n):
    return round(total / n, 1) if n else None


def single_session(name, result, w=OPUS_5_5):
    """Per-task and with-launch U and bill for each arm of a single-session test, and savings against default."""
    arms = result["per_arm"]
    swap = WARM_WRITE_FROM.get(name, {})
    per = {}
    for arm, a in arms.items():
        rows = [r for r in result["per_task"] if r["arm"] == arm]
        acc = sum(1 for r in rows if r["accepted"])
        write = arms[swap[arm]]["fixed_write"] if arm in swap else a["fixed_write"]
        launch = write + a.get("launch_U", 0)
        task_u = sum(r["U"] for r in rows)
        task_bill = sum(cost(r, w) for r in rows)
        per[arm] = {"tasks": len(rows), "accepted": acc, "launch_write": launch,
                    "U_per_accepted_task": _per(task_u, acc), "U_per_accepted_with_launch": _per(task_u + launch, acc),
                    "bill_per_accepted_task": _per(task_bill, acc),
                    "bill_per_accepted_with_launch": _per(task_bill + w["cache_write"] * launch, acc),
                    "cache_read_share_of_bill": round(w["cache_read"] * sum(r["cache_read"] for r in rows) / task_bill, 4)}
    out = {"arms": per}
    for arm in arms:
        if arm == "default":
            continue
        d, o = per["default"], per[arm]
        out[f"{arm}_vs_default"] = {
            "U_saving_per_task": _saving(d["U_per_accepted_task"], o["U_per_accepted_task"]),
            "U_saving_with_launch": _saving(d["U_per_accepted_with_launch"], o["U_per_accepted_with_launch"]),
            "bill_saving_per_task": _saving(d["bill_per_accepted_task"], o["bill_per_accepted_task"]),
            "bill_saving_with_launch": _saving(d["bill_per_accepted_with_launch"], o["bill_per_accepted_with_launch"]),
            "regressions": result.get(f"{arm}_vs_default", {}).get("regressions", [])}
    return out


def one_task(name, result, priced, key="opus_5_5", w=OPUS_5_5):
    p = priced["one_task"][name][key]
    c = result["low_vs_default"]
    arms = {a: {"runs": v["runs"], "accepted": v["accepted"]} for a, v in result["per_arm"].items()}
    shares = {a: read_share([r for r in result["per_run"] if r["arm"] == a], w) for a in arms}
    return {"arms": arms, "read_share_of_bill": shares,
            "low_vs_default": {"U_saving": c["saving"], "U_saving_lower_90": c["saving_lower_90"],
                               "bill_saving": p["saving"], "bill_saving_lower_90": p["saving_lower_90"],
                               "regressions": c["regressions"]}}


def batched(result, priced, key="opus_5_5", w=OPUS_5_5):
    p = priced["batched"][key]
    arms = {a: {"sessions": v["sessions"], "accepted": v["accepted"]} for a, v in result["per_arm"].items()}
    launch = priced["batched"]["launch_usage"]
    shares = {a: read_share([r for r in result["per_task_run"] if r["arm"] == a]
                            + [launch[x] for x in {r["session"] for r in result["per_task_run"] if r["arm"] == a}], w)
              for a in arms}
    out = {"arms": arms, "read_share_of_bill": shares}
    for k in ("low_vs_one_task_default", "default_vs_one_task_default", "low_vs_default"):
        out[k] = {"U_saving": result[k]["saving"], "U_saving_lower_90": result[k]["saving_lower_90"],
                  "bill_saving": p[k]["saving"], "bill_saving_lower_90": p[k]["saving_lower_90"],
                  "regressions": result[k]["regressions"]}
    return out


def _transcripts(node):
    """Every "transcript" path in a runs file, however its rows are nested."""
    if isinstance(node, dict):
        if isinstance(node.get("transcript"), str):
            yield node["transcript"]
        for v in node.values():
            if isinstance(v, (dict, list)):
                yield from _transcripts(v)
    elif isinstance(node, list):
        for v in node:
            yield from _transcripts(v)


def pins(runs):
    """Claude Code versions and models seen in a runs file's transcripts (sorted lists; aggregates only)."""
    versions, models = set(), set()
    for path in set(_transcripts(runs)):
        if not Path(path).exists():
            continue
        for line in Path(path).read_text().splitlines():
            try:
                e = json.loads(line)
            except ValueError:
                continue
            if e.get("version"):
                versions.add(e["version"])
            m = e.get("message")
            if isinstance(m, dict) and m.get("model"):
                models.add(m["model"])
    return {"claude_code_versions": sorted(versions), "models": sorted(models)}


def scorecard(results_dir=RESULTS, pinned=None, w=OPUS_5_5, key="opus_5_5"):
    load = lambda f: json.loads((Path(results_dir) / f).read_text())
    priced = load("price-weighted.json")
    tests = []
    for name, f, family, verdict in SINGLE_SESSION:
        tests.append({"test": name, "family": family, "design": "one subagent per arm, 6 tasks in sequence",
                      "evidence": f"bench/optimizer_lab/results/{f}", "verdict": verdict, **single_session(name, load(f), w)})
    for name, f, family, verdict in ONE_TASK:
        tests.append({"test": name, "family": family, "design": "one task per subagent, 4 runs per arm per task",
                      "evidence": f"bench/optimizer_lab/results/{f}", "verdict": verdict, **one_task(name, load(f), priced, key, w)})
    tests.append({"test": "seq-sessions-implement", "family": "implement",
                  "design": "6 tasks per subagent, 4 sessions per arm, against one task per subagent",
                  "evidence": "bench/optimizer_lab/results/seq-sessions-implement.json",
                  "verdict": "passes: 24/24 per arm, 0 regressions, U lower bound 57.5%",
                  **batched(load("seq-sessions-implement.json"), priced, key, w)})
    for name, family, verdict in NOT_FINISHED:
        tests.append({"test": name, "family": family, "verdict": verdict})
    for t in tests:
        if pinned and t["test"] in pinned:
            t.update(pinned[t["test"]])
    return {"label": "live Claude Code measurements on nmayp's subscription, re-scored from saved aggregates",
            "weights": w, "priced_block": key, "tests": tests}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--results", type=Path, default=RESULTS)
    p.add_argument("--pins", nargs="*", default=[], help="NAME=RUNS.json: read version and model from its transcripts")
    p.add_argument("--out", type=Path)
    a = p.parse_args()
    pinned = {}
    for item in a.pins:
        name, path = item.split("=", 1)
        found = pins(json.loads(Path(path).read_text()))
        for k, v in found.items():
            pinned.setdefault(name, {}).setdefault(k, [])
            pinned[name][k] = sorted(set(pinned[name][k]) | set(v))
    res = scorecard(a.results, pinned)
    if a.out:
        a.out.write_text(json.dumps(res, indent=1) + "\n")
    print(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()
