"""Small controlled test of conditional code relevance with truth-table witnesses."""
import argparse
from itertools import product
import json
import random

from .shared_context import LocalModel


STATES = list(product((False, True), repeat=2))
DOMAINS = [
    ("available", "reserved", "allocate"),
    ("visible", "selected", "highlight"),
    ("enabled", "muted", "notify"),
    ("complete", "archived", "publish"),
]


def fixture(domain, style):
    a, b, op = DOMAINS[domain]
    positive_a = (domain + style) % 2 == 0
    positive_b = (domain // 2 + style) % 2 == 1

    def literal(name, positive):
        return name if positive else "not " + name

    left, right = literal(a, positive_a), literal(b, positive_b)
    action = f"{op}()"
    bodies = [
        f"    if {left}:\n        if {right}:\n            {action}",
        f"    if {literal(a, not positive_a)}:\n        return\n    if {right}:\n        {action}",
        f"    if {literal(b, not positive_b)}:\n        pass\n    elif {left}:\n        {action}",
        f"    if not ({literal(a, not positive_a)} or {literal(b, not positive_b)}):\n        {action}",
    ]
    source = f"def process({a}, {b}):\n" + bodies[style]
    observed = []
    # Only the four fixed source templates above are executable.
    calls = []
    scope = {op: lambda: calls.append(True), "__builtins__": {}}
    exec(source, scope)
    for x, y in STATES:
        calls.clear()
        scope["process"](x, y)
        observed.append(bool(calls))

    def question(pos):
        x = f"{a} is {str(pos).lower()}"
        y = f"{b} is {str(positive_b).lower()}"
        return f"Call {op} exactly when {x} and {y}."

    options = [positive_a, not positive_a]
    random.Random(901 + domain*4 + style).shuffle(options)
    gold = [observed == [x == pos and y == positive_b for x,y in STATES] for pos in options]
    if sum(gold) != 1:
        raise ValueError("fixture does not have a unique matching condition")

    def table(bits):
        rows = [f"{int(x)} {int(y)} {int(v)}" for (x,y), v in zip(STATES, bits)]
        return f"{a} {b} call_{op} (0=false, 1=true)\n" + "\n".join(rows)

    return {"source": source, "table": table(observed), "permuted": table(observed[2:]+observed[:2])}, [
        question(pos) for pos in options], gold


def run(model, count):
    schema = {"type": "object", "properties": {k: {"type": "boolean"} for k in ("a", "b")},
              "required": ["a", "b"], "additionalProperties": False}
    for i in range(count):
        views, questions, gold = fixture(i//4, i%4)
        arms = list(views)
        random.Random(182+i).shuffle(arms)
        for arm in arms:
            prompt = ("Which descriptions match the behavior exactly? Judge a and b independently.\n"
                      + views[arm] + "\na. " + questions[0] + "\nb. " + questions[1])
            raw, inputs, cached, outputs, seconds = model.call(prompt, schema, max_tokens=50)
            try:
                reply = json.loads(raw)
                pred = [reply[k] for k in ("a", "b")]
            except (TypeError, KeyError, ValueError):
                pred = [None, None]
            print(json.dumps(dict(block=i+1, style=i%4, arm=arm, gold=gold, prediction=pred,
                                  input=inputs,cached=cached,output=outputs,seconds=seconds)),flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=19092)
    parser.add_argument("--count", type=int, choices=range(1,17), default=16)
    args = parser.parse_args()
    run(LocalModel(args.port), args.count)
