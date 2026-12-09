"""Simulate bounded lookahead scheduling for exact prefix reuse across dependent stages."""
from __future__ import annotations

import argparse
from dataclasses import dataclass
from functools import lru_cache
import json
import random


@dataclass(frozen=True)
class Stage:
    tokens: tuple[int, ...]
    parents: tuple[int, ...] = ()


def common_prefix(left, right):
    for i, (a, b) in enumerate(zip(left, right)):
        if a != b:
            return i
    return min(len(left), len(right))


class Schedule:
    """One cache slot. Stage numbering follows a feasible arrival order."""

    def __init__(self, stages, max_lag=8):
        if not stages or max_lag < 0:
            raise ValueError("expected stages and a nonnegative dispatch lag")
        self.stages = stages
        self.max_lag = max_lag
        self.finished = (1 << len(stages)) - 1
        self.parents = []
        for i, stage in enumerate(stages):
            if any(not 0 <= parent < i for parent in stage.parents):
                raise ValueError("parents must precede their stage in arrival order")
            self.parents.append(sum(1 << parent for parent in set(stage.parents)))
        self.prefill = [[len(b.tokens) - common_prefix(a.tokens, b.tokens) for b in stages]
                        for a in stages]
        self.prefill.append([len(stage.tokens) for stage in stages])

    def ready(self, done):
        remaining = self.finished ^ done
        if not remaining:
            return []
        oldest = (remaining & -remaining).bit_length() - 1
        if done.bit_count() >= oldest + self.max_lag:
            return [oldest]
        ready = []
        while remaining:
            bit = remaining & -remaining
            i = bit.bit_length() - 1
            if self.parents[i] & done == self.parents[i]:
                ready.append(i)
            remaining ^= bit
        return ready

    def choose(self, done, previous, horizon, width):
        # Deduplicate paths with an identical remaining set and cache state.
        frontier = [(0, (), done, previous)]
        for _ in range(min(horizon, len(self.stages) - done.bit_count())):
            best = {}
            for cost, path, mask, last in frontier:
                for i in self.ready(mask):
                    state = (mask | 1 << i, i)
                    trial = (cost + self.prefill[last][i], path + (i,))
                    if state not in best or trial < best[state]:
                        best[state] = trial
            order = sorted((cost, path, mask, last) for (mask, last), (cost, path) in best.items())
            frontier = order[:width]
        return frontier[0][1][0]

    def plan(self, arm):
        horizon, width = {"fifo": (1, 1), "prefix": (1, 1), "shortest": (1, 1),
                          "lookahead": (2, 32), "beam": (5, 24)}[arm]
        done, previous, order = 0, len(self.stages), []
        while done != self.finished:
            if arm == "fifo":
                i = len(order)
            elif arm == "prefix":
                i = min(self.ready(done), key=lambda j: self.prefill[previous][j] - len(self.stages[j].tokens))
            else:
                i = self.choose(done, previous, horizon, width)
            order.append(i)
            done |= 1 << i
            previous = i
        return order

    def optimum(self):
        if len(self.stages) > 15:
            raise ValueError("the exact oracle supports at most 15 stages")

        @lru_cache(maxsize=None)
        def visit(done, previous):
            if done == self.finished:
                return 0, ()
            options = []
            for i in self.ready(done):
                suffix, order = visit(done | 1 << i, i)
                options.append((self.prefill[previous][i] + suffix, (i,) + order))
            return min(options)

        return list(visit(0, len(self.stages))[1])

    def metrics(self, order):
        done, prev, cost, times = 0, len(self.stages), 0, {}
        for step, i in enumerate(order):
            if done == self.finished or i not in self.ready(done):
                raise ValueError("schedule violates precedence or dispatch lag")
            cost += self.prefill[prev][i]
            times[i] = cost + 32 * (step + 1)  # fixed generated-token proxy
            done |= 1 << i
            prev = i
        if done != self.finished:
            raise ValueError("schedule did not cover all stages")
        final = sorted(times.values())
        return {"prefill": cost, "p95_completion_work": final[(95 * len(final) + 99) // 100 - 1]}


def synthetic(seed, layout, count):
    rng = random.Random(seed)
    sizes = [rng.randint(96, 512) for _ in range(6)]
    families, stages = [], []
    for i in range(count):
        family = rng.randrange(6)
        parents = ()
        if i and layout != "independent" and rng.random() < 0.75:
            parents = (rng.randrange(max(0, i - 12), i),)
            if layout == "affinity" and rng.random() < 0.8:
                family = families[parents[0]]
        families.append(family)
        # Shared headers and unequal family payloads, with unique query suffixes.
        group = (100 + family,) * sizes[family]
        stages.append(Stage((1,) * 24 + group + (1000 + i,) * rng.randint(8, 64), parents))
    return stages


def experiment(cohorts, count, seed):
    for layout in ("independent", "crossing", "affinity"):
        for i in range(cohorts):
            schedule = Schedule(synthetic(seed + i, layout, count))
            arms = {arm: schedule.metrics(schedule.plan(arm))
                    for arm in ("fifo", "prefix", "shortest", "lookahead", "beam")}
            if count <= 15:
                arms["oracle"] = schedule.metrics(schedule.optimum())
            yield {"cohort": f"{layout}-{i+1}", **arms}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cohorts", type=int, default=10)
    parser.add_argument("--stages", type=int, default=24)
    parser.add_argument("--seed", type=int, default=184)
    args = parser.parse_args()
    for row in experiment(args.cohorts, args.stages, args.seed):
        print(json.dumps(row), flush=True)


if __name__ == "__main__":
    main()
