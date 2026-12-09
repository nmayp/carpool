"""Measure reference-based revision prompts under real warm prefix caching."""
from __future__ import annotations

import argparse
import difflib
import hashlib
import json
from pathlib import Path
import random

from carpool.compact import normalize

from .shared_context import LocalModel, _answer_schema, _object_answer, rank_passages


ARMS = ("full", "latest-only", "exact-dedup", "diff", "overlay")
ARMS_WITH_RETRIEVAL = (*ARMS, "latest-bm25")
LAYOUTS = ("repeated", "replaced-start", "replaced-middle", "unrelated")
RULES = (
    "Copy the shortest verbatim answer using only the current document. "
    "Return a JSON object with its answer field containing just the answer.\n\n"
)


def paragraphs(article):
    return [p for p in article["paragraphs"] if 60 <= len(p["context"].split()) <= 155]


def examples(articles, limit, split):
    pool = sorted(
        ((hashlib.sha256(a["title"].encode()).digest(), paragraphs(a)) for a in articles),
        key=lambda item: item[0],
    )
    pool = [ps for key, ps in pool if key[0] % 2 == (split == "final") and len(ps) >= 4]
    if not 1 <= limit <= len(pool) // 2:
        raise ValueError(f"{split} supports 1 to {len(pool) // 2} independent cohorts")
    for group in range(limit):
        source, control = pool[2 * group : 2 * group + 2]
        before = source[:3]
        cases = {
            "repeated": (before, before[1]),
            "replaced-start": ([source[3], *before[1:]], source[3]),
            "replaced-middle": ([before[0], source[3], before[2]], before[2]),
            "unrelated": (control[:3], control[1]),
        }
        for layout, (current, gold) in cases.items():
            short = [qa for qa in gold["qas"] if any(len(a["text"].split()) <= 5 for a in qa["answers"])]
            qa = (short or gold["qas"])[0]
            old_text = [" ".join(p["context"].split()) for p in before]
            current_text = [" ".join(p["context"].split()) for p in current]
            yield f"{layout}-{group + 1}", layout, old_text, current_text, qa


def snapshot(blocks):
    return RULES + "Stored passages:\n" + "\n".join(f"[P{i}] {text}" for i, text in enumerate(blocks, 1))


def patch_view(before, current):
    stored = {}
    for i, text in enumerate(before, 1):
        stored.setdefault(text, f"P{i}")
    additions, refs = {}, []
    for text in current:
        refs.append(stored[text] if text in stored else additions.setdefault(text, f"N{len(additions)+1}"))
    return refs, {key: text for text, key in additions.items()}


def revisions(before, current, question):
    base = snapshot(before)
    suffix = f"\n\nQuestion: {question}"
    full = base + "\n\nUse this full current document. Ignore superseded stored passages.\n" + "\n".join(current) + suffix
    latest = snapshot(current) + "\n\nThe stored passages above are the complete current document." + suffix
    relevant = rank_passages(question, current, adaptive=False)
    lexical = snapshot(relevant) + "\n\nUse the passages above from the current document." + suffix
    duplicate = base + "\n\nThe stored passages above are unchanged and are the complete current document." + suffix
    dedup = duplicate if current == before else full
    if current == before:
        return {"full": full, "latest-only": latest, "exact-dedup": dedup,
                "latest-bm25": lexical, "diff": duplicate, "overlay": duplicate}
    changes = "\n".join(difflib.unified_diff(before, current, fromfile="stored", tofile="current", n=0, lineterm=""))
    diff = (base + "\n\nThe current document is the stored document after applying this unified diff. "
            "Use only the current document.\n" + changes + suffix)
    refs, additions = patch_view(before, current)
    overlay = (base + "\n\nThe current document contains exactly these passages in order: " + ", ".join(refs)
               + ". Ignore any passage not listed here.\n"
               + "\n".join(f"[{key}] {value}" for key, value in additions.items()) + suffix)
    if not set(before) & set(current):
        overlay = latest
    return {"full": full, "latest-only": latest, "exact-dedup": dedup,
            "latest-bm25": lexical, "diff": diff, "overlay": overlay}


def run(model, before, current, qa, arms):
    plans = revisions(before, current, qa["question"])
    gold = {normalize(a["text"]) for a in qa["answers"]}
    for arm in arms:
        model.erase_cache()
        prime = model.call(snapshot(before) + "\n\nAcknowledge this snapshot with an empty JSON object.",
                           {"type": "object", "properties": {}, "additionalProperties": False},
                           cache=True, max_tokens=8)
        reply, inputs, cached, outputs, seconds = model.call(
            plans[arm], _answer_schema(("answer",)), cache=True, max_tokens=100,
        )
        answer = _object_answer(reply).get("answer")
        correct = isinstance(answer, str) and answer.strip() and normalize(answer) in gold
        yield {
            "arm": arm, "input": prime[1] + inputs, "cached": prime[2] + cached,
            "output": prime[3] + outputs, "calls": 2, "seconds": prime[4] + seconds,
            "followup_uncached": inputs - cached + outputs, "accepted": ["1"] if correct else [],
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("squad", type=Path)
    parser.add_argument("--port", type=int, default=19097)
    parser.add_argument("--cohorts", type=int, default=1)
    parser.add_argument("--split", choices=("dev", "final"), default="dev")
    parser.add_argument("--layouts", choices=LAYOUTS, nargs="+", default=LAYOUTS)
    parser.add_argument("--arms", choices=ARMS_WITH_RETRIEVAL, nargs="+", default=ARMS)
    args = parser.parse_args()
    articles = json.loads(args.squad.read_text())["data"]
    model = LocalModel(args.port)
    for index, (block, layout, before, current, qa) in enumerate(examples(articles, args.cohorts, args.split)):
        if layout not in args.layouts:
            continue
        arms = list(args.arms)
        random.Random(2691 + index).shuffle(arms)
        for row in run(model, before, current, qa, arms):
            print(json.dumps({"block": block, "layout": layout, **row}), flush=True)


if __name__ == "__main__":
    main()
