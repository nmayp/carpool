"""Measure explicit scalar extraction and residual argument generation on local BFCL rows."""
from __future__ import annotations

import argparse
from collections import Counter
import json
import math
from pathlib import Path
import random
import re
import time

from carpool.extract import same_value
from carpool.schema import validate

from .shared_context import LocalModel
from .tool_schema import render, records, schema_for


ARMS = ("brief", "exact-first", "residual")
SCALARS = {
    "integer": r"[+-]?\d+",
    "number": r"[+-]?(?:\d+(?:\.\d+)?|\.\d+)",
    "boolean": r"(?:true|false)",
    "string": r'"[^"\n]+"',
}


def witnesses(request, schema):
    result = {}
    for key, prop in schema["properties"].items():
        kind = prop["type"]
        label = r"[\s_-]+".join(re.escape(part) for part in key.split("_"))
        matches = re.findall(rf"(?<!\w){label}(?!\w)\s*(?:[:=]|\bis\b|\bof\b)\s*"
                             rf"({SCALARS[kind]})(?=$|\s|[;!?]|[.,](?!\d))", request, re.I)
        # Repeated labels can express a change of value. Decline even equal repeats.
        mentions = re.findall(rf"(?<!\w){label}(?!\w)", request, re.I)
        if len(matches) != 1 or len(mentions) != 1:
            continue
        value = matches[0]
        if kind in ("integer", "number"):
            try:
                parsed = int(value) if kind == "integer" else float(value)
            except ValueError:
                continue
            if kind == "integer" or math.isfinite(parsed):
                result[key] = parsed
        elif kind == "boolean":
            result[key] = value.casefold() == "true"
        else:
            result[key] = value[1:-1]
    return result


def short_function(function, known):
    params = function["parameters"]
    return {**function, "parameters": {
        **params,
        "properties": {key: field for key, field in params["properties"].items() if key not in known},
        "required": [key for key in params["required"] if key not in known],
    }}


def predict(model, arm, function, request, schema, known):
    totals = Counter(input=0, cached=0, output=0, calls=0)
    start = time.monotonic()

    def generate(spec):
        requested = schema_for(spec)
        raw, inputs, cached, outputs, _ = model.call(render("brief", spec, request), requested)
        totals.update(input=inputs, cached=cached, output=outputs, calls=1)
        try:
            result = json.loads(raw)
        except json.JSONDecodeError:
            return None
        return result if not validate(result, requested) else None

    value = None
    if arm != "brief" and set(known) == set(schema["required"]):
        value = known
    elif arm == "residual" and known:
        remainder = generate(short_function(function, known))
        if remainder is not None:
            value = {**known, **remainder}
    if value is None or validate(value, schema):
        value = generate(function)
    return value, {**totals, "seconds": time.monotonic() - start}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--records", type=Path, default=Path("bench/suite/data/bfcl-simple/records.jsonl"))
    parser.add_argument("--port", type=int, default=19092)
    parser.add_argument("--split", choices=("dev", "final"), default="dev")
    parser.add_argument("--audit", action="store_true", help="count bindings and test them without inference")
    parser.add_argument("--controls", type=int, default=4, help="sample this many rows without witnesses")
    args = parser.parse_args()
    model = LocalModel(args.port)
    items = []
    counts = Counter()
    for row, function in records(args.records, args.split):
        request = row["text"].split("\n\nUser request:\n", 1)[1]
        schema = schema_for(function)
        start = time.monotonic()
        known = witnesses(request, schema)
        witness_seconds = time.monotonic() - start
        kind = "all" if len(known) == len(schema["required"]) else "partial" if known else "none"
        counts[kind] += 1
        if known and not same_value(known, {key: row["expected"]["arguments"][key] for key in known}):
            counts["witness_mismatches"] += 1
        if known or counts["none"] <= args.controls:
            items.append((row, function, request, schema, known, kind, witness_seconds))
    if args.audit:
        print(json.dumps(counts), flush=True)
        return
    for i, (row, function, request, schema, known, kind, witness_seconds) in enumerate(items, 1):
        order = list(ARMS)
        random.Random(1601 + i).shuffle(order)
        for arm in order:
            value, usage = predict(model, arm, function, request, schema, known)
            if arm != "brief":
                usage["seconds"] += witness_seconds
            accepted = same_value(value, row["expected"]["arguments"])
            print(json.dumps({"block": f"field-{i}", "layout": kind, "arm": arm, **usage,
                              "accepted": ["1"] if accepted else []}), flush=True)


if __name__ == "__main__":
    main()
