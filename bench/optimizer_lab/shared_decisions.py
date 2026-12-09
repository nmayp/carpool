"""Measure whether independent local repair menus admit common selectors."""
import argparse
import ast
from difflib import SequenceMatcher
from itertools import combinations, islice
import json
from math import comb
from pathlib import Path
import random
import textwrap

from .repair_probes import Judge, mutations, read_tasks


SELECTORS = ("first", "last", "shortest", "longest", "earliest", "latest")


def edits(old, new):
    opcodes = SequenceMatcher(None, old.splitlines(), new.splitlines(), autojunk=False).get_opcodes()
    changed = [op for op in opcodes if op[0] != "equal"]
    # Character insertions and deletions in the deterministic matched subsequence.
    blocks = SequenceMatcher(None, old, new, autojunk=False).get_matching_blocks()
    distance = len(old) + len(new) - 2 * sum(b.size for b in blocks)
    return distance, changed[0][1]


def choices(order, features):
    if not order:
        return {}
    return dict(zip(SELECTORS, (order[0], order[-1],
                min(order, key=lambda i: features[i][0]), max(order, key=lambda i: features[i][0]),
                min(order, key=lambda i: features[i][1]), max(order, key=lambda i: features[i][1]))))


def measure(judge, task):
    public = textwrap.dedent(task["example_test"])
    check = f"check({task['entry_point']})"
    if check not in public:
        public += "\n" + check
    prefix = task["prompt"]
    source = prefix + task["buggy_solution"]
    correct = prefix + task["canonical_solution"]
    if not judge.run(correct, public) or not judge.run(correct, task["test"]) or judge.run(source, task["test"]):
        return {"status": "invalid-fixture"}
    if judge.run(source, public):
        return {"status": "no-public-failure"}
    original = ast.unparse(ast.parse(source))
    menu = [v for v in mutations(source, len(prefix.splitlines())) if judge.run(v, public)]
    features = [edits(original, v) for v in menu]
    passed = [judge.run(v, task["test"]) for v in menu]
    row = {"status": "evaluated", "menu": len(menu), "oracle": any(passed)}
    for layout, order in (("normal", list(range(len(menu)))), ("reverse", list(reversed(range(len(menu)))))):
        row[layout] = [s for s, i in choices(order, features).items() if passed[i]]
    return row


def best(rows):
    return max(SELECTORS, key=lambda s: sum(s in r for r in rows))


def cover(rows):
    reachable = [row for row in rows if row]
    for size in range(len(SELECTORS) + 1):
        for subset in combinations(SELECTORS, size):
            if all(set(subset).intersection(row) for row in reachable):
                return subset


def null_intersection(sizes, vocabulary):
    """Exact intersection-size distribution after uniform independent row shuffles."""
    distribution = {vocabulary: 1.0}
    for size in sizes:
        updated = {}
        for remaining, probability in distribution.items():
            lower = max(0, size - (vocabulary - remaining))
            for keep in range(lower, min(remaining, size) + 1):
                ways = comb(remaining, keep) * comb(vocabulary - remaining, size - keep)
                updated[keep] = updated.get(keep, 0) + probability * ways / comb(vocabulary, size)
        distribution = updated
    return distribution


def summarize(rows, layout):
    outcomes = [r.get(layout, []) for r in rows]
    learned = best(outcomes[:12])
    fresh = outcomes[12:]
    observed = sum(best(outcomes) in r for r in outcomes)
    sizes = [len(row) for row in outcomes if row]
    null_intersections = null_intersection(sizes, len(SELECTORS))
    rng = random.Random(971)
    null = 0
    for _ in range(2000):
        shuffled = [rng.sample(SELECTORS, len(r)) for r in outcomes]
        winner = best(shuffled)
        null += sum(winner in r for r in shuffled) >= observed
    return {"discovery_choice": learned, "fresh_rows": len(fresh),
            "fresh_passes": sum(learned in r for r in fresh),
            "fresh_first": sum("first" in r for r in fresh),
            "fresh_patch_oracle": sum(r.get("oracle", False) for r in rows[12:]),
            "fresh_regressions_vs_first": [i for i, r in enumerate(fresh, 13) if "first" in r and learned not in r],
            "individual": {s: sum(s in r for r in outcomes) for s in SELECTORS},
            "any_selector": sum(bool(r) for r in outcomes), "oracle_cover": cover(outcomes),
            "guaranteed_common_selectors": max(0, len(SELECTORS) - sum(len(SELECTORS) - n for n in sizes)),
            "null_probability_common_selector": 1 - null_intersections.get(0, 0),
            "null_fraction_matching_best": null / 2000}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("data", type=Path)
    parser.add_argument("--runtime", required=True, type=Path)
    args = parser.parse_args()
    judge = Judge(args.runtime)
    rows = []
    for i, task in enumerate(islice(read_tasks(args.data, "dev"), 24), 1):
        row = {"row": i, **measure(judge, task)}
        print(json.dumps(row), flush=True)
        rows.append(row)
    print(json.dumps({layout: summarize(rows, layout) for layout in ("normal", "reverse")}))


if __name__ == "__main__":
    main()
