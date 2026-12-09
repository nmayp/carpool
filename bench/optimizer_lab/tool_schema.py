"""Measure compact tool descriptions with identical local output constraints."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import random

from carpool.extract import same_value
from carpool.schema import validate

from .shared_context import LocalModel


TYPE_NAMES = {"integer": "integer", "float": "number", "string": "string", "boolean": "boolean"}
ARMS = ("full", "minified", "brief", "split")


def contract(row):
    functions = row.get("function", ())
    if len(functions) != 1:
        return None
    function = functions[0]
    params = function["parameters"]
    fields = params.get("properties", {})
    if not params.get("required") or any(value["type"] not in TYPE_NAMES for value in fields.values()):
        return None
    arguments = row["expected"]["arguments"]
    for field in arguments.keys() & fields.keys():
        value = arguments[field]
        kind = TYPE_NAMES[fields[field]["type"]]
        types = {"boolean": (bool,), "integer": (int,), "number": (int, float), "string": (str,)}
        if type(value) not in types[kind]:
            return None
    if row["expected"]["name"] != function["name"] or set(arguments) != set(params.get("required", [])):
        return None
    if "\n\nUser request:\n" not in row["text"]:
        return None
    return function


def schema_for(function):
    params = function["parameters"]
    return {
        "type": "object",
        "properties": {key: {"type": TYPE_NAMES[params["properties"][key]["type"]]}
                       for key in params.get("required", [])},
        "required": params.get("required", []),
        "additionalProperties": False,
    }


def render(arm, function, request):
    head = ("Return only the required JSON arguments for the single function below. "
            "Use the request and any stated defaults for required fields. "
            "Omit all optional arguments for this evaluation.\n\n")
    if arm == "full":
        description = json.dumps(function, ensure_ascii=False, indent=2)
    elif arm == "minified":
        description = json.dumps(function, ensure_ascii=False, separators=(",", ":"))
    else:
        params = function["parameters"]
        required = set(params.get("required", []))
        lines = [f"{function['name']}: {function['description']}"]
        for key, field in params["properties"].items():
            optionality = "required" if key in required else "optional"
            annotated = f"{optionality} {field['type']}" if arm == "brief" else optionality
            details = field.get("description", "").rstrip()
            extra = {k: v for k, v in field.items() if k not in ("type", "description")}
            if extra:
                details += " " + json.dumps(extra, ensure_ascii=False, separators=(",", ":"))
            lines.append(f"{key} ({annotated}) {details}")
        description = "\n".join(lines)
    return head + description + "\n\nUser request:\n" + request


def records(path, split):
    rows = (json.loads(line) for line in path.read_text().splitlines() if line)
    for row in rows:
        digest = hashlib.sha256(row["id"].encode()).digest()
        if bool(digest[0] % 2) != (split == "final"):
            continue
        if function := contract(row):
            yield row, function


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--records", type=Path, default=Path("bench/suite/data/bfcl-simple/records.jsonl"))
    parser.add_argument("--port", type=int, default=19092)
    parser.add_argument("--cases", type=int, default=8)
    parser.add_argument("--split", choices=("dev", "final"), default="dev")
    args = parser.parse_args()
    model = LocalModel(args.port)
    for index, (row, function) in enumerate(records(args.records, args.split)):
        if index >= args.cases:
            break
        request = row["text"].split("\n\nUser request:\n", 1)[1]
        arm_order = list(ARMS)
        random.Random(184 + index).shuffle(arm_order)
        schema = schema_for(function)
        for arm in arm_order:
            reply, inputs, cached, outputs, seconds = model.call(render(arm, function, request), schema)
            try:
                actual = json.loads(reply)
            except json.JSONDecodeError:
                actual = None
            expected = row["expected"]["arguments"]
            accepted = not validate(actual, schema) and same_value(actual, expected)
            print(json.dumps({"block": f"tool-{index + 1}", "layout": "tool", "arm": arm, "input": inputs,
                              "cached": cached, "output": outputs, "calls": 1, "seconds": seconds,
                              "accepted": ["1"] if accepted else []}), flush=True)


if __name__ == "__main__":
    main()
