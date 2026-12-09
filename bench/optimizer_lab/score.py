"""Summarize matched benchmark rows and retain paired regressions."""
from __future__ import annotations

import argparse
from collections import defaultdict
import json
from pathlib import Path
import random


def use(rows):
    accepted = sum(len(row["accepted"]) for row in rows)
    uncached = sum(r["input"] - r["cached"] + r["output"] for r in rows)
    return uncached / accepted if accepted else None


def interval(before, after, *, seed=901, repeats=2000):
    cohorts = defaultdict(list)
    for i, row in enumerate(before):
        cohorts[row["block"].rsplit("-", 1)[-1]].append(i)
    if len(cohorts) < 10:
        return None
    population = list(cohorts.values())
    rng = random.Random(seed)
    sampled = []
    for _ in range(repeats):
        ids = [i for cohort in rng.choices(population, k=len(population)) for i in cohort]
        left = use([before[i] for i in ids])
        right = use([after[i] for i in ids])
        if not left or right is None:
            return None
        sampled.append(100 * (1 - right / left))
    sampled.sort()
    return [sampled[int(repeats * .025)], sampled[int(repeats * .975)]]


def summarize(rows, reference):
    by_arm = defaultdict(dict)
    for row in rows:
        arm, block = row["arm"], row["block"]
        if block in by_arm[arm]:
            raise ValueError(f"duplicate result for {arm} on {block}")
        by_arm[arm][block] = row
    if reference not in by_arm:
        raise ValueError("the reference arm has no results")
    baselines = by_arm[reference]
    reports = {}
    for arm, blocks in sorted(by_arm.items()):
        matched = sorted(blocks.keys() & baselines.keys())
        before = [baselines[block] for block in matched]
        after = [blocks[block] for block in matched]
        left, right = use(before), use(after)
        regressions = {
            block: sorted(set(baselines[block]["accepted"]) - set(blocks[block]["accepted"]))
            for block in matched if set(baselines[block]["accepted"]) - set(blocks[block]["accepted"])
        }
        cohorts = {row["block"].rsplit("-", 1)[-1] for row in before if row["accepted"]}
        reports[arm] = {
            "matched_blocks": len(matched),
            "unmatched_blocks": sorted(blocks.keys() ^ baselines.keys()),
            "accepted": sum(len(r["accepted"]) for r in after),
            "reference_accepted": sum(len(r["accepted"]) for r in before),
            "regressions": regressions,
            "checked_cohorts": len(cohorts),
            "regression_probability_upper_95_no_events": (
                1 - .05 ** (1 / len(cohorts)) if cohorts and not regressions else None
            ),
            "calls": sum(r["calls"] for r in after),
            "retries": sum(r.get("retries", 0) for r in after),
            "total_tokens": sum(r["input"] + r["output"] for r in after),
            "cached_input_tokens": sum(r["cached"] for r in after),
            "uncached_tokens_per_accepted": right,
            "savings_pct": 100 * (1 - right / left) if left and right is not None else None,
            "savings_95_pct_interval": interval(before, after) if left and right is not None else None,
            "seconds": sum(r["seconds"] for r in after),
        }
    return reports


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("rows", type=Path)
    parser.add_argument("--against", default="grouped")
    parser.add_argument("--layout")
    args = parser.parse_args()
    with args.rows.open() as stream:
        rows = [json.loads(line) for line in stream if line.strip()]
    if args.layout is not None:
        rows = [row for row in rows if row["layout"] == args.layout]
    print(json.dumps(summarize(rows, args.against), indent=2))


if __name__ == "__main__":
    main()
