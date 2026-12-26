"""Small exact oracle for partitioning independent tasks with overlapping evidence."""
from __future__ import annotations

import argparse
from dataclasses import replace
from functools import lru_cache
from itertools import combinations
import json
from pathlib import Path
import random

from .shared_context import cases, render


def contiguous(n, limit):
    return [tuple(range(i, min(n, i + limit))) for i in range(0, n, limit)]


def greedy(n, limit, cost, order=None):
    remaining = list(range(n) if order is None else order)
    groups = []
    while remaining:
        group = (remaining.pop(0),)
        while remaining and len(group) < limit:
            current = cost(group)
            best = min(remaining, key=lambda j: cost(tuple(sorted((*group, j)))) - current - cost((j,)))
            combined = tuple(sorted((*group, best)))
            if cost(combined) >= current + cost((best,)):
                break
            group = combined
            remaining.remove(best)
        groups.append(group)
    return groups


def optimum(n, limit, cost):
    """Enumerate feasible groups once and solve the disjoint set partition."""
    if not 0 <= n <= 16 or limit < 1:
        raise ValueError("the oracle supports up to 16 tasks and requires a positive size limit")
    anchored = [[] for _ in range(n)]
    for size in range(1, min(n, limit) + 1):
        for group in combinations(range(n), size):
            mask = sum(1 << i for i in group)
            anchored[group[0]].append((mask, cost(group), group))

    @lru_cache(maxsize=None)
    def visit(remaining):
        if not remaining:
            return 0, ()
        first = (remaining & -remaining).bit_length() - 1
        best = None
        for mask, group_cost, group in anchored[first]:
            if mask & remaining == mask:
                tail_cost, tail = visit(remaining ^ mask)
                candidate = (group_cost + tail_cost, (group,) + tail)
                if best is None or candidate < best:
                    best = candidate
        return best

    return list(visit((1 << n) - 1)[1])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("squad", type=Path)
    parser.add_argument("--cohorts", type=int, default=3)
    args = parser.parse_args()
    articles = json.loads(args.squad.read_text())["data"]
    arrival_rng = random.Random(499)
    restart_rng = random.Random(701)
    pending = []
    for case, layout, items in cases(articles, args.cohorts, "dev"):
        pending.extend(items)
        if layout != "disjoint":
            continue
        arrival_rng.shuffle(pending)
        pending = [
            (replace(task, id=str(i), sources=[replace(source, id=str(i)) for source in task.sources]), chunks)
            for i, (task, chunks) in enumerate(pending, 1)
        ]

        @lru_cache(maxsize=None)
        def cost(indices):
            return len(render("guarded", [pending[i] for i in indices], constrained=True).encode())

        n = len(pending)
        first = greedy(n, 4, cost)
        alternatives = [first]
        for _ in range(24):
            alternatives.append(greedy(n, 4, cost, restart_rng.sample(range(n), n)))
        best_greedy = min(alternatives, key=lambda groups: sum(cost(group) for group in groups))
        plans = {"fixed": contiguous(n, 4), "greedy": first, "multistart": best_greedy,
                 "exact": optimum(n, 4, cost)}
        result = {}
        for plan, groups in plans.items():
            assert sorted(i for group in groups for i in group) == list(range(len(pending)))
            result[plan] = {"groups": len(groups), "prompt_bytes": sum(cost(group) for group in groups)}
        print(json.dumps({"cohort": case, **result}), flush=True)
        pending = []


if __name__ == "__main__":
    main()
