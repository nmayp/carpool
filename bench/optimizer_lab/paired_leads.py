"""Measure standalone performance, complementarity and paired losses on CoSQA."""
import argparse
import json
from pathlib import Path


def keyed(rows):
    by_key = {r["block"]: r for r in rows}
    if not rows or len(by_key) != len(rows):
        raise ValueError("empty or duplicate block set")
    return by_key


def summary(rows, encoder, generator):
    rows, encoder, generator = map(keyed, (rows, encoder, generator))
    if rows.keys() != encoder.keys() or rows.keys() != generator.keys():
        raise ValueError("unmatched block sets")
    arms = list(next(iter(rows.values()))["predictions"])
    results = {a: {"correct": 0, "gain": [], "loss": [], "joint_recovered": []} for a in arms}
    for k, row in rows.items():
        gold = row["gold"]
        if not (type(gold) is bool and gold is encoder[k]["gold"] and gold is generator[k]["gold"]):
            raise ValueError("inconsistent reference")
        if row["predictions"].keys() != results.keys():
            raise ValueError("inconsistent arms")
        base = encoder[k]["encoder"] is gold
        for arm, pred in row["predictions"].items():
            if type(pred) is not bool:
                raise ValueError("invalid prediction")
            hit = pred is gold
            r = results[arm]
            r["correct"] += hit
            if hit and not base:
                r["gain"].append(k)
                if generator[k]["prediction"] is not gold:
                    r["joint_recovered"].append(k)
            if base and not hit:
                r["loss"].append(k)
    return results


def read(path):
    return [json.loads(s) for s in path.read_text().splitlines()]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("rows", type=Path)
    parser.add_argument("--results", type=Path, default=Path(__file__).with_name("results"))
    args = parser.parse_args()
    base = [r for r in read(args.results / "relevance-interactions-dev.jsonl")
            if r.get("arm") == "query" and "block" in r]
    print(json.dumps(summary(read(args.rows), base, read(args.results / "source-full-expanded.jsonl"))))
