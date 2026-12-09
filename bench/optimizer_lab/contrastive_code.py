"""Test discrimination between similar questions as a source-selection objective."""
import argparse
import hashlib
import json
from pathlib import Path
import random
import re

from carpool.compact import bm25_scores
from .shared_context import LocalModel


def terms(line):
    return re.sub(r"([a-z])([A-Z])", r"\1 \2", line).replace("_", " ")


def read_rows(path):
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != "247d48d6072f122cdd16b38974d50bc3253d80d42c3ca89790df3a7a28627cad":
        raise ValueError("unexpected CoSQA development input")
    return sorted(json.loads(raw), key=lambda row: hashlib.sha256(row["idx"].encode()).digest())


def reference_label(row):
    label = row["label"]
    if type(label) is not int or label not in (0, 1):
        raise ValueError("expected a binary integer CoSQA label")
    return bool(label)


def eligible(row):
    lines = [s.rstrip() for s in row["code"].splitlines() if s.strip()]
    return lines if (8 <= len(lines) <= 60 and lines[0].lstrip().startswith("def ")
                     and lines[0].rstrip().endswith(":")) else []


def sample(path, count):
    rows = read_rows(path)
    bank = list(dict.fromkeys(row["doc"] for row in rows[:len(rows)//4]))
    seen_questions, seen_code = set(), set()
    for row in rows[len(rows)//4:len(rows)//2]:
        lines = eligible(row)
        if not lines:
            continue
        question = row["doc"]
        if question in seen_questions or row["code"] in seen_code:
            continue
        seen_questions.add(question)
        seen_code.add(row["code"])
        candidates = [q for q in bank if q.casefold() != question.casefold()]
        scores = bm25_scores(question, candidates)
        rival = candidates[max(range(len(scores)), key=scores.__getitem__)]
        placebo = random.Random(row["idx"]).choice([q for q in candidates if q != rival])
        yield lines, question, rival, placebo, reference_label(row)
        if len(seen_code) == count:
            break


def evidence(lines, question, rival, arm):
    if arm == "full":
        return lines
    if arm == "signature":
        return lines[:1]
    body = list(map(terms, lines[1:]))
    scores = bm25_scores(question, body)
    if arm in ("contrast", "placebo", "two-sided"):
        other = bm25_scores(rival, body)
        differences = [a - b for a, b in zip(scores, other)]
        if arm == "two-sided":
            available = list(range(len(scores)))
            selected = []
            for sign in (1, -1):
                rank = max(available, key=lambda i: sign * differences[i])
                if sign * differences[rank] <= 0:
                    rank = max(available, key=scores.__getitem__)
                selected.append(rank)
                available.remove(rank)
            selected.append(max(available, key=scores.__getitem__))
            return [lines[0], *(lines[i + 1] for i in sorted(selected))]
        scores = differences
    ranked = sorted(range(len(scores)), key=lambda i: -scores[i])
    return [lines[0], *(lines[i+1] for i in sorted(ranked[:3]))]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("data", type=Path)
    parser.add_argument("--port", type=int, default=19092)
    parser.add_argument("--count", type=int, default=16)
    parser.add_argument("--ablation", action="store_true")
    parser.add_argument("--full-after", type=int, help="run full-source control after this many initial pairs")
    parser.add_argument("--regression-audit", type=Path, help="score full-source fallbacks for erroneous commitments")
    args = parser.parse_args()
    mistakes = None
    if args.regression_audit:
        scores = [json.loads(line) for line in args.regression_audit.read_text().splitlines()]
        mistakes = {r["block"]: r["gold"] for r in scores if "block" in r
                    and r["selective"] is not None and r["selective"] != r["gold"]}
    model = LocalModel(args.port)
    schema = {"type": "object", "properties": {"match": {"type": "boolean"}},
              "required": ["match"], "additionalProperties": False}
    for i, (lines, question, rival, placebo, gold) in enumerate(sample(args.data, args.count), 1):
        arms = ["placebo", "two-sided"] if args.ablation else ["full", "signature", "lexical", "contrast"]
        if args.full_after is not None:
            if i <= args.full_after:
                continue
            arms = ["full"]
        if mistakes is not None:
            if f"code-{i}" not in mistakes:
                continue
            if gold != mistakes[f"code-{i}"]:
                raise ValueError("audit label mismatch")
            arms = ["full"]
        random.Random(671+i).shuffle(arms)
        for arm in arms:
            selected = evidence(lines, question, placebo if arm == "placebo" else rival, arm)
            request = ("Does this Python function implement the requested behavior? "
                       "Decide using the supplied source evidence. Return the Boolean match field.\n"
                       + question + "\n\n" + "\n".join(selected))
            raw, inputs, cached, outputs, seconds = model.call(request, schema, max_tokens=32)
            try:
                prediction = json.loads(raw)["match"]
            except (ValueError, KeyError, TypeError):
                prediction = None
            print(json.dumps({"block": f"code-{i}", "arm": arm, "gold": gold, "prediction": prediction,
                              "accepted": ["1"] if prediction is gold else [], "input": inputs,
                              "cached": cached, "output": outputs, "calls": 1, "seconds": seconds}), flush=True)


if __name__ == "__main__":
    main()
