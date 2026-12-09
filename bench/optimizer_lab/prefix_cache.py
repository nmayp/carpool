"""Measure true prefix cache hits and quality under identical local prompts."""
from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import replace
import json
from pathlib import Path

from carpool.compact import normalize

from .shared_context import LocalModel, _answer_schema, _object_answer, cases, rank_passages, single_question


def rank_shared_prefix(items):
    """Keep the original order and one common prefix for the aligned-window arm."""
    source = items[0][1]
    if any(blocks != source for _, blocks in items):
        raise ValueError("the ranked prefix pilot requires identical source windows")
    keep = {block for task, _ in items for block in rank_passages(task.question, source, adaptive=True)}
    retained = [block for block in source if block in keep]
    text = "\n\n".join(retained)
    return [(replace(task, sources=[replace(task.sources[0], text=text)]), retained)
            for task, _ in items]


def run(model, items, *, cache):
    model.erase_cache()
    totals = Counter()
    accepted = []
    for task, _ in items:
        response, inputs, cached, outputs, seconds = model.call(
            single_question(task), _answer_schema(("answer",)), cache=cache,
        )
        totals.update(input=inputs, cached=cached, output=outputs, calls=1, seconds=seconds)
        answer = _object_answer(response).get("answer")
        if isinstance(answer, str) and answer.strip() and normalize(answer) in {normalize(a) for a in task.answers}:
            accepted.append(task.id)
    return {**totals, "accepted": accepted}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("squad", type=Path)
    parser.add_argument("--port", type=int, default=19092)
    parser.add_argument("--ranked", action="store_true", help="compare a ranked shared prefix")
    parser.add_argument("--warm-only", action="store_true", help="omit the cold control")
    parser.add_argument("--blocks", type=int, default=1)
    parser.add_argument("--split", choices=("dev", "final"), default="dev")
    args = parser.parse_args()
    model = LocalModel(args.port)
    articles = json.loads(args.squad.read_text())["data"]
    for block, layout, items in cases(articles, args.blocks, args.split, short=True):
        if layout != "aligned":
            continue
        arms = [("individual", items, False)] if not args.warm_only else []
        arms.append(("warm-prefix", items, True))
        if args.ranked:
            arms.append(("ranked-warm-prefix", rank_shared_prefix(items), True))
        if int(block.rsplit("-", 1)[-1]) % 2 == 0:
            arms.reverse()
        for arm, selected, cache in arms:
            row = run(model, selected, cache=cache)
            print(json.dumps({"block": block, "layout": layout, "arm": arm, **row}), flush=True)


if __name__ == "__main__":
    main()
