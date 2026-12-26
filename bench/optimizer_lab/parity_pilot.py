"""Measure an error-correction hypothesis using generated Python predicates."""
import argparse
import json
import random

from .shared_context import LocalModel


def expressions(seed):
    rng = random.Random(seed)
    tasks = []
    for _ in range(7):
        values = [rng.randrange(-5, 6) for _ in range(5)]
        divisor = rng.choice([2, 3])
        residue = rng.randrange(divisor)
        target = rng.randrange(2)
        expression = f"sum(x < 0 for x in {values} if x % {divisor} == {residue}) % 2 == {target}"
        expected = sum(x < 0 for x in values if x % divisor == residue) % 2 == target
        tasks.append((expression, expected))
    return tasks


def correct(bits, parities):
    position = 0
    for bit, expected in enumerate(parities):
        actual = sum(value for i, value in enumerate(bits, 1) if i & (1 << bit)) % 2
        if actual != expected:
            position |= 1 << bit
    result = list(bits)
    if position:
        result[position - 1] = not result[position - 1]
    return result


def ask(model, prompt, labels):
    schema = {"type": "object", "properties": {k: {"type": "boolean"} for k in labels},
              "required": labels, "additionalProperties": False}
    raw, inputs, cached, outputs, _ = model.call(prompt, schema, max_tokens=120)
    data = json.loads(raw)
    if any(type(data.get(k)) is not bool for k in labels):
        raise ValueError("invalid trial response")
    return [data[k] for k in labels], inputs - cached + outputs


def trial(model, seed):
    tasks = expressions(seed)
    lines = [f"{i}. {expression}" for i, (expression, _) in enumerate(tasks, 1)]
    gold = [expected for _, expected in tasks]
    predictions, base = ask(model, "Evaluate each Python expression. Return its Boolean value.\n"
                            + "\n".join(lines), [str(i) for i in range(1, 8)])
    parities, cost, wrong_checks = [], base, 0
    for bit in range(3):
        indices = [i for i in range(7) if (i + 1) & (1 << bit)]
        question = "Return true if an odd number of these Python expressions evaluate to true.\n"
        values, used = ask(model, question + "\n".join(lines[i] for i in indices), ["odd"])
        parities.extend(values)
        cost += used
        wrong_checks += values[0] != (sum(gold[i] for i in indices) % 2)
    corrected = correct(predictions, parities)
    return {"seed": seed, "base_tokens": base, "corrected_tokens": cost, "wrong_checks": wrong_checks,
            "base_errors": [i for i in range(7) if predictions[i] != gold[i]],
            "corrected_errors": [i for i in range(7) if corrected[i] != gold[i]]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=19092)
    model = LocalModel(parser.parse_args().port)
    for seed in (619, 773):
        print(json.dumps(trial(model, seed)), flush=True)
