"""Audit decision coverage and compare restricted response encodings on local batches."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import random
from types import SimpleNamespace

from carpool.shots import ShotIndex
from carpool.compact import bm25_scores
from .shared_context import LocalModel


def split_records(folder):
    records = [SimpleNamespace(**json.loads(line)) for line in (folder / "records.jsonl").read_text().splitlines()]
    records.sort(key=lambda r: hashlib.sha256(r.id.encode()).digest())
    bank = records[:len(records) // 4]
    development = records[len(bank):len(records) // 2]
    return bank, development


def prepare(folder):
    bank, development = split_records(folder)
    index = ShotIndex(bank)
    available = {r.expected["intent"] for r in bank}
    rows = []
    for r in development:
        neighbors = [ex.expected["intent"] for ex in index.nearest(r.text, len(bank))]
        menu = list(dict.fromkeys(neighbors))[:3]
        rows.append((r, menu, len(set(neighbors[:3])) == 1))
    catalog = json.loads((folder / "workload.json").read_text())["schema"]["properties"]["intent"]["enum"]
    return rows, available, catalog


def audit(rows, available):
    counts = Counter()
    for r, menu, unanimous in rows:
        gold = r.expected["intent"]
        counts.update(tasks=1, in_bank=gold in available, in_menu=gold in menu,
                      first_correct=menu[0] == gold, unanimous=unanimous,
                      wrong_unanimous=unanimous and menu[0] != gold)
    return dict(counts)


def predict(model, rows, catalog, arm):
    labels = [str(i) for i in range(len(rows))]
    sparse = arm == "residual"
    full = arm in ("catalog", "grammar", "advisory", "pooled")
    lines = []
    properties = {}
    if arm == "catalog":
        lines.append("Intents: " + ", ".join(catalog))
    if arm == "pooled":
        pooled = {hint for r, menu, _ in rows for hint in suggestions(r.text, menu, catalog)}
        lines.append("Suggestions: " + ", ".join(sorted(pooled)))
    for key, (r, menu, _) in zip(labels, rows):
        options = ""
        allowed = catalog
        if not full:
            options = " | " + " / ".join(f"{i}={v}" for i, v in enumerate(menu))
            allowed = [str(i) for i in range(int(sparse), len(menu))]
        if arm == "advisory":
            hints = suggestions(r.text, menu, catalog)
            options = " | Suggestions: " + ", ".join(hints)
        lines.append(f"{key}. {r.text}{options}")
        if allowed:
            properties[key] = {"type": "string", "enum": allowed}
    instruction = "For every row return its best intent."
    if sparse:
        instruction = "Return only rows where option 0 is wrong, with the corrected option number as a string."
    elif not full:
        instruction = "For every row return its best option number as a string."
    if arm in ("advisory", "pooled"):
        instruction += " Suggestions are optional. Any allowed intent can be used."
    schema = {"type": "object", "properties": properties, "additionalProperties": False}
    if not sparse:
        schema["required"] = labels
    reply, inputs, cached, outputs, seconds = model.call(instruction + "\n" + "\n".join(lines), schema)
    try:
        answer = json.loads(reply)
        valid = isinstance(answer, dict) and set(answer) <= set(properties) and (sparse or set(answer) == set(labels))
        if valid:
            valid = all(v in properties[k]["enum"] for k, v in answer.items())
    except ValueError:
        valid = False
    accepted, repairs, spoiled = [], [], []
    for key, (r, menu, _) in zip(labels, rows):
        gold = r.expected["intent"]
        value = None
        if valid:
            value = answer[key] if full else menu[int(answer.get(key, "0"))]
        if value == gold:
            accepted.append(key)
            if menu[0] != gold:
                repairs.append(key)
        elif menu[0] == gold:
            spoiled.append(key)
    return dict(arm=arm, accepted=accepted, repairs=repairs, spoiled=spoiled, valid=valid,
                schema_bytes=len(json.dumps(schema).encode()),
                input=inputs, cached=cached, output=outputs, calls=1, seconds=seconds)


def suggestions(text, menu, catalog):
    scores = bm25_scores(text, [label.replace("_", " ") for label in catalog])
    ranked = sorted(range(len(scores)), key=lambda i: -scores[i])
    return list(dict.fromkeys([menu[0], *(catalog[i] for i in ranked if scores[i] > 0), *menu]))[:3]


def hint_coverage(rows, catalog):
    counts = Counter()
    for offset in range(0, len(rows), 6):
        batch = rows[offset:offset+6]
        hints = [suggestions(r.text, menu, catalog) for r, menu, _ in batch]
        pooled = set().union(*hints)
        for (r, _, _), own in zip(batch, hints):
            gold = r.expected["intent"]
            counts.update(own_hint=gold in own, pooled_hint=gold in pooled)
    return dict(counts)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("bench/suite/data"))
    parser.add_argument("--port", type=int, default=19092)
    parser.add_argument("--audit", action="store_true")
    parser.add_argument("--open-catalog", action="store_true")
    parser.add_argument("--pooled", action="store_true", help="run the shared dictionary ablation")
    args = parser.parse_args()
    model = LocalModel(args.port)
    for name in ("banking77", "clinc150"):
        rows, available, catalog = prepare(args.root / name)
        if args.audit:
            print(json.dumps({"family": name, **audit(rows, available), **hint_coverage(rows, catalog)}))
            continue
        for offset in (0, 6):
            arms = ["catalog", "grammar", "advisory"] if args.open_catalog else ["catalog", "dense", "residual"]
            if args.pooled:
                arms = ["pooled"]
            random.Random(1997 + offset).shuffle(arms)
            for arm in arms:
                row = predict(model, rows[offset:offset+6], catalog, arm)
                print(json.dumps(dict(block=f"{name}-{offset//6+1}", layout=name, **row)), flush=True)


if __name__ == "__main__":
    main()
