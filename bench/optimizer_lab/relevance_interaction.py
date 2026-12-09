"""Ablate input-specific baseline scores in a local relevance cascade."""
import argparse
import json
from pathlib import Path

from .relevance_cascade import classify, cutoff, paired_data, score_pairs


def components(pairs, model, tokenizer, torch):
    query = [(q, "def function(): pass", y) for q, _, y in pairs]
    source = [("python", s, y) for _, s, y in pairs]
    return [score_pairs(part, model, tokenizer, torch) for part in (pairs, query, source)]


def combine(parts, query, source):
    direct, query_only, source_only = parts
    scores = [d - query*q - source*s for d, q, s in zip(direct[0], query_only[0], source_only[0])]
    sizes = [d + query*q + source*s for d, q, s in zip(direct[1], query_only[1], source_only[1])]
    return scores, sizes


def main():
    import torch
    from transformers import AutoModelForSequenceClassification, AutoTokenizer

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("data", type=Path)
    parser.add_argument("model", type=Path)
    args = parser.parse_args()
    train, dev = paired_data(args.data)
    torch.set_num_threads(2)
    tokenizer = AutoTokenizer.from_pretrained(args.model, local_files_only=True)
    model = AutoModelForSequenceClassification.from_pretrained(args.model, local_files_only=True).eval()
    fit = components(train, model, tokenizer, torch)
    test = components(dev, model, tokenizer, torch)
    for arm, q, s in (("original", 0, 0), ("query", 1, 0), ("source", 0, 1), ("both", 1, 1)):
        training, setup = combine(fit, q, s)
        scores, lengths = combine(test, q, s)
        pos = [v for v, row in zip(training, train) if row[2]]
        neg = [v for v, row in zip(training, train) if not row[2]]
        threshold = cutoff(pos, neg)
        print(json.dumps(dict(arm=arm, calibration_tokens=sum(setup), threshold=threshold)))
        for i, (score, size, row) in enumerate(zip(scores, lengths, dev), 1):
            print(json.dumps(dict(arm=arm, block=f"code-{i}", gold=row[2], encoder=score >= threshold,
                                  encoder_tokens=size, selective=classify(score, pos, neg))))


if __name__ == "__main__":
    main()
