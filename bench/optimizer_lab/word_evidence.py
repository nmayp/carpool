"""Small frozen-encoder tests for missing query features and source structure."""
import argparse
import json
from pathlib import Path

import numpy as np

from .relevance_cascade import cutoff, paired_data
from .return_slice import views


def vectors(texts, tokenizer, model, torch):
    encoded = []
    for i in range(0, len(texts), 8):
        batch = tokenizer(texts[i:i+8], truncation=True, max_length=256, padding=True,
                          return_special_tokens_mask=True, return_tensors="pt")
        mask = batch.pop("special_tokens_mask").bool() | ~batch.attention_mask.bool()
        with torch.inference_mode():
            hidden = model(**batch).last_hidden_state
        for row, excluded in zip(hidden, mask):
            words = row[~excluded]
            pooled = torch.nn.functional.normalize(words.mean(dim=0), dim=0)
            unit = torch.nn.functional.normalize(words, dim=1)
            encoded.append((pooled.numpy(), unit.numpy()))
    return encoded


def alignment(similarity, constrained):
    n, m = similarity.shape
    kernel = np.exp((similarity.astype(float) - similarity.max(axis=1, keepdims=True)) / 0.05)
    weights = np.ones(m)
    capacity = max(2 / n, 1 / m)
    for _ in range(512):
        scale = 1 / (n * (kernel @ weights))
        if not constrained:
            break
        column_mass = scale @ kernel
        updated = np.minimum(1, capacity / column_mass)
        if np.max(np.abs(np.log(updated / weights))) < 1e-9:
            break
        weights = updated
    plan = kernel * weights
    plan /= n * plan.sum(axis=1, keepdims=True)
    if constrained and plan.sum(axis=0).max() > capacity + 1e-5:
        raise ArithmeticError("capacity solver did not converge")
    return float((plan * similarity).sum())


def features(pairs, tokenizer, model, torch, transport=False):
    questions = vectors([q for q, _, _ in pairs], tokenizer, model, torch)
    sources = vectors([s for _, s, _ in pairs], tokenizer, model, torch)
    rows = []
    for (q_mean, q), (s_mean, s) in zip(questions, sources):
        similarity = q @ s.T
        maxima = similarity.max(axis=1)
        weakest = np.sort(maxima)[:max(1, int(np.ceil(len(maxima)/4)))]
        rows.append(dict(pooled=float(q_mean @ s_mean), late=float(maxima.mean()),
                         weakest=float(weakest.mean())))
        if transport:
            rows[-1].update(soft=alignment(similarity, False), capped=alignment(similarity, True))
    return rows


def score(train, dev, train_features, dev_features):
    decisions = {}
    for key in train_features[0]:
        pos = [r[key] for r, item in zip(train_features, train) if item[2]]
        neg = [r[key] for r, item in zip(train_features, train) if not item[2]]
        threshold = cutoff(pos, neg)
        decisions[key] = [r[key] >= threshold for r in dev_features]
    for i, (_, _, gold) in enumerate(dev):
        print(json.dumps({"block": f"code-{i+1}", "gold": gold,
                          "predictions": {k: bool(v[i]) for k, v in decisions.items()}}))


def structural(pairs, tokenizer, model, torch):
    parts = [views(s) for _, s, _ in pairs]
    queries = vectors([q for q, _, _ in pairs], tokenizer, model, torch)
    rows = [{} for _ in pairs]
    for arm in parts[0]:
        passages = vectors([v[arm] for v in parts], tokenizer, model, torch)
        for i, ((qmean, q), (smean, s)) in enumerate(zip(queries, passages)):
            rows[i][arm] = float(qmean @ smean)
            rows[i][arm + "_late"] = float((q @ s.T).max(axis=1).mean())
            if arm == "slice":
                rows[i]["rotated"] = float(qmean @ passages[(i+1) % len(pairs)][0])
    return rows


def main():
    import torch
    from transformers import AutoModel, AutoTokenizer

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("data", type=Path)
    parser.add_argument("model", type=Path)
    parser.add_argument("--transport", action="store_true")
    parser.add_argument("--structure", action="store_true")
    args = parser.parse_args()
    train, dev = paired_data(args.data)
    torch.set_num_threads(2)
    tok = AutoTokenizer.from_pretrained(args.model, local_files_only=True)
    model = AutoModel.from_pretrained(args.model, local_files_only=True).eval()
    if args.structure:
        score(train, dev, structural(train, tok, model, torch), structural(dev, tok, model, torch))
        return
    combined = features(train + dev, tok, model, torch, args.transport)
    if args.transport:
        values = np.array([[r["pooled"], r["late"]] for r in combined])
        fit = values[:len(train)]
        standardized = (values - fit.mean(axis=0)) / np.maximum(fit.std(axis=0), 1e-12)
        for r, value in zip(combined, standardized.mean(axis=1)):
            r["fusion"] = float(value)
    score(train, dev, combined[:len(train)], combined[len(train):])


if __name__ == "__main__":
    main()
