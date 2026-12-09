"""Frozen two-encoder replication on independent CoSQA query/source pairs."""
import argparse
import hashlib
import json
from pathlib import Path

import numpy as np

from .contrastive_code import eligible, read_rows, reference_label
from .relevance_cascade import cutoff, paired_data, score_pairs
from .word_evidence import features


def ceiling(scores, gold):
    pos = [s for s, y in zip(scores, gold) if y]
    neg = [s for s, y in zip(scores, gold) if not y]
    wins = sum(int(a > b) + 0.5 * int(a == b) for a in pos for b in neg)
    thresholds = [*set(scores), float("inf")]
    best = max(sum(bool(s >= t) == y for s,y in zip(scores, gold)) for t in thresholds)
    return {"auc": wins / (len(pos)*len(neg)), "best_correct": best}


def new_pairs(original, path):
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != "dc04b32c222ef320eb32b8a8ed791b1f19ba0f39d8d299e75675dacfbe27a7e5":
        raise ValueError("unexpected CoSQA training file")
    queries = {r["doc"].strip().casefold() for r in original}
    codes = {"\n".join(eligible(r)) for r in original}
    picked = []
    for r in sorted(json.loads(raw), key=lambda x: hashlib.sha256(x["idx"].encode()).digest()):
        question = r["doc"].strip().casefold()
        code = "\n".join(eligible(r))
        if not code or question in queries or code in codes:
            continue
        picked.append((r["doc"], code, reference_label(r)))
        queries.add(question)
        codes.add(code)
        if len(picked) == 64:
            return picked
    raise ValueError("insufficient independent eligible pairs")


def main():
    import torch
    from transformers import AutoModel, AutoModelForSequenceClassification, AutoTokenizer

    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("original", "fresh", "bi", "cross"):
        parser.add_argument(key, type=Path)
    parser.add_argument("--rank-ceiling", action="store_true")
    args = parser.parse_args()
    train, dev = paired_data(args.original)
    fresh = new_pairs(read_rows(args.original), args.fresh)
    pairs = train + dev + fresh
    torch.set_num_threads(2)
    tok = AutoTokenizer.from_pretrained(args.bi, local_files_only=True)
    bi = AutoModel.from_pretrained(args.bi, local_files_only=True).eval()
    local = features(pairs, tok, bi, torch)
    tok = AutoTokenizer.from_pretrained(args.cross, local_files_only=True)
    cross = AutoModelForSequenceClassification.from_pretrained(args.cross, local_files_only=True).eval()
    scores, _, _ = score_pairs(pairs, cross, tok, torch)
    neutral, _, _ = score_pairs([(q, "def function(): pass", y) for q, _, y in pairs], cross, tok, torch)
    matrix = np.array([[r["pooled"], r["late"], a-b] for r, a, b in zip(local, scores, neutral)])
    fit = matrix[:len(train)]
    z = (matrix-fit.mean(axis=0)) / np.maximum(fit.std(axis=0), 1e-12)
    heads = {"pooled": z[:,0], "late": z[:,1], "cross": z[:,2],
             "dual": z[:,:2].mean(axis=1), "triple": z.mean(axis=1)}
    predictions = {}
    for key, values in heads.items():
        pos = [s for s, row in zip(values, train) if row[2]]
        neg = [s for s, row in zip(values, train) if not row[2]]
        predictions[key] = values >= cutoff(pos, neg)
    majority = sum(r[2] for r in train)*2 > len(train)
    if args.rank_ceiling:
        for key, values in heads.items():
            print(json.dumps({"arm": key, **ceiling(values[-len(fresh):], [r[2] for r in fresh])}))
        return
    for i, (_, _, gold) in enumerate(pairs[len(train):]):
        fresh_row = i >= len(dev)
        k = i - len(dev) if fresh_row else i
        print(json.dumps({"block": f"{'fresh' if fresh_row else 'code'}-{k+1}", "gold": gold,
                          "predictions": {"majority": majority, **{a: bool(v[len(train)+i])
                                          for a,v in predictions.items()}}}))


if __name__ == "__main__":
    main()
