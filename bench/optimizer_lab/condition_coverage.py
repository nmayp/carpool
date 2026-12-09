"""Bound the opportunity for explicit conditional reasoning in CoSQA."""
import argparse
import ast
import json
from pathlib import Path
import re

from .contrastive_code import read_rows
from .evidence_transfer import new_pairs
from .relevance_cascade import paired_data


CUE = re.compile(r"\b(if|when|unless|only|until|except|without|before|after|otherwise)\b", re.I)


def coverage(pairs, scores, prefix):
    rows = []
    for i, (q, code, gold) in enumerate(pairs, 1):
        try:
            branch = any(isinstance(n, (ast.If, ast.IfExp)) for n in ast.walk(ast.parse(code)))
        except SyntaxError:
            branch = None
        key = f"{prefix}-{i}"
        baseline = scores[key]
        if baseline["gold"] is not gold:
            raise ValueError(f"mismatched gold for {key}")
        rows.append(dict(block=key, cue=bool(CUE.search(q)), branch=branch,
                         late_correct=baseline["predictions"]["late"] is gold))
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dev", type=Path)
    parser.add_argument("train", type=Path)
    args = parser.parse_args()
    saved = Path(__file__).with_name("results") / "evidence-transfer-dev.jsonl"
    scores = {r["block"]: r for r in map(json.loads, saved.read_text().splitlines())}
    _, dev = paired_data(args.dev)
    fresh = new_pairs(read_rows(args.dev), args.train)
    for pairs, prefix in ((dev, "code"), (fresh, "fresh")):
        for row in coverage(pairs, scores, prefix):
            print(json.dumps(row))
