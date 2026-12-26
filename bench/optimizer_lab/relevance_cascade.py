"""Compare a frozen passage scorer and a class-conditional fallback on CoSQA."""
import argparse
import ast
import json
from pathlib import Path
import time

from .contrastive_code import eligible, read_rows, reference_label, sample


def pvalues(score, positives, negatives):
    positive_p = (1 + sum(s <= score for s in positives)) / (1 + len(positives))
    negative_p = (1 + sum(s >= score for s in negatives)) / (1 + len(negatives))
    return positive_p, negative_p


def classify(score, positives, negatives, alpha=0.1):
    pos, neg = pvalues(score, positives, negatives)
    accept_pos, accept_neg = pos > alpha, neg > alpha
    return accept_pos if accept_pos != accept_neg else None


def cutoff(positives, negatives):
    if not positives or not negatives:
        raise ValueError("calibration requires both classes")
    thresholds = [*positives, *negatives, float("inf"), 0.0]

    def quality(t):
        sensitivity = sum(s >= t for s in positives) / len(positives)
        specificity = sum(s < t for s in negatives) / len(negatives)
        return sensitivity + specificity, -abs(t)
    return max(thresholds, key=quality)


def score_pairs(pairs, model, tokenizer, torch):
    scores, lengths = [], []
    start = time.monotonic()
    for offset in range(0, len(pairs), 8):
        batch = pairs[offset:offset+8]
        tensors = tokenizer([q for q, _, _ in batch], [s for _, s, _ in batch],
                            truncation="only_second", padding=True, return_tensors="pt", max_length=512)
        with torch.inference_mode():
            scores.extend(model(**tensors).logits[:, 0].tolist())
        lengths.extend(tensors["attention_mask"].sum(dim=1).tolist())
    return scores, lengths, time.monotonic() - start


def source_views(code):
    lines = code.splitlines()
    try:
        function = ast.parse(code).body[0]
        if isinstance(function, (ast.FunctionDef, ast.AsyncFunctionDef)) and ast.get_docstring(function) is not None:
            doc = function.body[0]
            return ("\n".join([lines[0], *lines[doc.lineno-1:doc.end_lineno]]),
                    "\n".join([*lines[:doc.lineno-1], *lines[doc.end_lineno:]]))
    except (SyntaxError, ValueError):
        pass
    return lines[0], code


def view_votes(calibration, evaluation, model, tokenizer, torch):
    votes, resources = [], []
    evaluation_tokens = [0] * len(evaluation)
    for view in (0, 1):
        def project(pairs):
            return [(q, source_views(code)[view], gold) for q, code, gold in pairs]
        train, lengths, seconds = score_pairs(project(calibration), model, tokenizer, torch)
        pos = [s for s, item in zip(train, calibration) if item[2]]
        neg = [s for s, item in zip(train, calibration) if not item[2]]
        threshold = cutoff(pos, neg)
        scores, size, elapsed = score_pairs(project(evaluation), model, tokenizer, torch)
        votes.append([s >= threshold for s in scores])
        evaluation_tokens = [a + b for a, b in zip(evaluation_tokens, size)]
        resources.append({"calibration_tokens": sum(lengths), "evaluation_tokens": sum(size),
                          "encoding_seconds": seconds + elapsed})
    return list(zip(*votes)), resources, evaluation_tokens


def paired_data(path):
    rows = read_rows(path)
    evaluation = [(q, "\n".join(lines), gold) for lines, q, _, _, gold in sample(path, len(rows))]
    used_questions = {q for q, _, _ in evaluation}
    used_sources = {s for _, s, _ in evaluation}
    calibration = []
    for row in rows[:len(rows)//4]:
        lines = eligible(row)
        code = "\n".join(lines)
        q = row["doc"]
        if lines and q not in used_questions and code not in used_sources:
            calibration.append((q, code, reference_label(row)))
            used_questions.add(q)
            used_sources.add(code)
    return calibration, evaluation


def main():
    import torch
    from transformers import AutoModelForSequenceClassification, AutoTokenizer

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("data", type=Path)
    parser.add_argument("model", type=Path)
    parser.add_argument("--views", action="store_true")
    args = parser.parse_args()
    calibration, evaluation = paired_data(args.data)
    torch.set_num_threads(2)
    tok = AutoTokenizer.from_pretrained(args.model, local_files_only=True)
    model = AutoModelForSequenceClassification.from_pretrained(args.model, local_files_only=True).eval()
    scores, lengths, seconds = score_pairs(calibration, model, tok, torch)
    pos = [s for s, item in zip(scores, calibration) if item[2]]
    neg = [s for s, item in zip(scores, calibration) if not item[2]]
    threshold = cutoff(pos, neg)
    print(json.dumps(dict(calibration=len(scores), positives=len(pos), negatives=len(neg),
                          threshold=threshold, encoder_tokens=sum(lengths), encoding_seconds=seconds)))
    scores, lengths, seconds = score_pairs(evaluation, model, tok, torch)
    decisions = [classify(s, pos, neg) for s in scores]
    if args.views:
        votes, resources, extra_tokens = view_votes(calibration, evaluation, model, tok, torch)
        concordant = {i for i, (a,b) in enumerate(votes) if a == b and a is decisions[i]}
        def confidence(i):
            p, n = pvalues(scores[i], pos, neg)
            return abs(p-n)
        ranked = sorted((i for i, d in enumerate(decisions) if d is not None), key=confidence, reverse=True)
        matched = set(ranked[:len(concordant)])
        print(json.dumps({"views": resources}))
    for i, ((_, _, gold), score, length) in enumerate(zip(evaluation, scores, lengths), 1):
        extra = {}
        if args.views:
            extra = {"concordant": decisions[i-1] if i-1 in concordant else None,
                     "matched_confidence": decisions[i-1] if i-1 in matched else None,
                     "additional_view_tokens": extra_tokens[i-1]}
        print(json.dumps(dict(block=f"code-{i}", gold=gold, encoder=score >= threshold,
                              selective=decisions[i-1], encoder_tokens=length, **extra)))
    print(json.dumps(dict(evaluation=len(evaluation), encoding_seconds=seconds)))


if __name__ == "__main__":
    main()
