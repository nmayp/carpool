"""Fit and ablate a screened graph Laplacian on reviewed label displacements."""
import argparse
import json
from pathlib import Path
import time

import numpy as np

from .residual_labels import split_records


def normalize(matrix):
    return matrix / np.maximum(np.linalg.norm(matrix, axis=1, keepdims=True), 1e-12)


def graph(names):
    weights = names @ names.T
    np.fill_diagonal(weights, -np.inf)
    nearest = np.argsort(-weights, axis=1, kind="stable")[:, :4]
    edges = np.zeros_like(weights)
    np.put_along_axis(edges, nearest, np.maximum(np.take_along_axis(weights, nearest, axis=1), 0), axis=1)
    return np.maximum(edges, edges.T)


def transport(names, examples, labels, edges):
    counts = np.bincount(labels, minlength=len(names))
    rhs = np.zeros_like(names)
    np.add.at(rhs, labels, examples - names[labels])
    system = np.diag(counts + 1 + edges.sum(axis=1)) - edges
    return normalize(names + np.linalg.solve(system, rhs))


def predictions(names, examples, labels, queries):
    lexical = queries @ names.T
    nearest = queries @ examples.T
    mixture = lexical.copy()
    for i in np.unique(labels):
        mixture[:, i] = (lexical[:, i] + nearest[:, labels == i].max(axis=1)) / 2
    edges = graph(names)
    shuffle = np.random.default_rng(418).permutation(len(names))
    out = {"name": lexical.argmax(axis=1), "neighbor": labels[nearest.argmax(axis=1)],
           "mixture": mixture.argmax(axis=1)}
    for arm, network in (("shrink", np.zeros_like(edges)), ("diffuse", edges),
                         ("shuffled", edges[np.ix_(shuffle, shuffle)])):
        out[arm] = (queries @ transport(names, examples, labels, network).T).argmax(axis=1)
    return out


def encode(texts, model, tokenizer, torch):
    vectors = []
    tokens = 0
    for start in range(0, len(texts), 32):
        batch = tokenizer(texts[start:start+32], return_tensors="pt", padding=True,
                          truncation=True, max_length=256)
        mask = batch["attention_mask"].unsqueeze(-1)
        with torch.inference_mode():
            hidden = model(**batch).last_hidden_state
            mean = (hidden * mask).sum(dim=1) / mask.sum(dim=1)
        vectors.extend(mean.numpy())
        tokens += int(mask.sum())
    return normalize(np.asarray(vectors, dtype=float)), tokens


def main():
    import torch
    from transformers import AutoModel, AutoTokenizer

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", type=Path)
    parser.add_argument("--root", type=Path, default=Path("bench/suite/data"))
    args = parser.parse_args()
    torch.set_num_threads(2)
    tokenizer = AutoTokenizer.from_pretrained(args.model, local_files_only=True)
    model = AutoModel.from_pretrained(args.model, local_files_only=True).eval()
    for family in ("banking77", "clinc150"):
        folder = args.root / family
        bank, rows = split_records(folder)
        catalog = json.loads((folder / "workload.json").read_text())["schema"]["properties"]["intent"]["enum"]
        labels = np.array([catalog.index(r.expected["intent"]) for r in bank])
        started = time.monotonic()
        names, nt = encode([s.replace("_", " ") if s != "oos" else "out of scope" for s in catalog],
                           model, tokenizer, torch)
        examples, bt = encode([r.text for r in bank], model, tokenizer, torch)
        queries, qt = encode([r.text for r in rows], model, tokenizer, torch)
        elapsed = time.monotonic() - started
        routes = predictions(names, examples, labels, queries)
        for i, row in enumerate(rows):
            gold = catalog.index(row.expected["intent"])
            print(json.dumps({"family": family, "row": i, "seen": bool(gold in labels),
                              "passed": [arm for arm, pred in routes.items() if pred[i] == gold]}))
        print(json.dumps({"family": family, "encoder_name_tokens": nt, "encoder_bank_tokens": bt,
                          "encoder_query_tokens": qt, "encoding_seconds": elapsed}), flush=True)


if __name__ == "__main__":
    main()
