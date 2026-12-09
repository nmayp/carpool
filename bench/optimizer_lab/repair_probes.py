"""Audit single-site repair coverage before asking a model about behavior."""
from __future__ import annotations

import argparse
import ast
from collections import Counter
import difflib
import hashlib
from itertools import combinations
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import textwrap
import time

from .shared_context import LocalModel, _object_answer


ARITHMETIC = (ast.Add, ast.Sub, ast.Mult, ast.Div, ast.FloorDiv, ast.Mod)
ORDERING = (ast.Lt, ast.LtE, ast.Gt, ast.GtE, ast.Eq, ast.NotEq)
BOOLEAN = (ast.And, ast.Or)
DATA_SHA256 = "71e2b6b09e2bac6e8b5f5b2786deb782c71650b8c43589beda942b8fc5e56f26"


def mutations(source, body_line, *, limit=64):
    tree = ast.parse(source)
    original = ast.unparse(tree)
    seen = {original}

    def candidates():
        for node in ast.walk(tree):
            if getattr(node, "lineno", 0) <= body_line:
                continue
            if isinstance(node, ast.BinOp) and type(node.op) in ARITHMETIC:
                for replacement in ARITHMETIC:
                    yield node, "op", replacement()
            if isinstance(node, ast.BoolOp) and type(node.op) in BOOLEAN:
                for replacement in BOOLEAN:
                    yield node, "op", replacement()
            if isinstance(node, ast.Compare) and all(type(op) in ORDERING for op in node.ops):
                for i in range(len(node.ops)):
                    for replacement in ORDERING:
                        yield node, "ops", [*node.ops[:i], replacement(), *node.ops[i + 1:]]
            if isinstance(node, ast.Constant):
                if type(node.value) is bool:
                    yield node, "value", not node.value
                if type(node.value) is int and abs(node.value) < 1000:
                    for value in dict.fromkeys((node.value - 1, node.value + 1, 0, 1, -1)):
                        yield node, "value", value
            if isinstance(node, ast.If):
                yield node, "test", ast.UnaryOp(op=ast.Not(), operand=node.test)
            if isinstance(node, (ast.Assign, ast.Return)):
                value = node.value
                if isinstance(value, ast.BinOp) and isinstance(value.op, ast.Sub):
                    yield node, "value", ast.Call(func=ast.Name(id="abs", ctx=ast.Load()), args=[value], keywords=[])

    for node, field, replacement in candidates():
        previous = getattr(node, field)
        setattr(node, field, replacement)
        try:
            changed = ast.unparse(tree)
        finally:
            setattr(node, field, previous)
        if changed in seen:
            continue
        seen.add(changed)
        yield changed
        if len(seen) > limit:
            break


def probe_partition(outputs):
    """Score by worst and expected variant count after observing one output."""
    counts = Counter(outputs)
    return max(counts.values()), sum(count * count for count in counts.values()) / len(outputs)


def nearby(value):
    if type(value) is bool:
        return [not value]
    if type(value) in (int, float):
        return [0, value - 1, value + 1, -value]
    if type(value) is str:
        return ["", value[::-1], value[:1], value + "a"]
    if type(value) in (list, tuple):
        return [value[:0], value[:1], value[1:], value[::-1], value + value[:1]]
    return []


def boundary_values(args, position):
    value = args[position]
    if type(value) not in (int, float):
        return []
    bounds = []
    for i, peer in enumerate(args):
        if i == position:
            continue
        if type(peer) in (int, float):
            bounds.append(peer)
        if type(peer) in (list, tuple, str):
            bounds.append(len(peer))
        if type(peer) in (list, tuple):
            numbers = [item for item in peer[:12] if type(item) in (int, float)]
            bounds.extend(abs(left - right) for left, right in combinations(numbers, 2))
    if type(value) is int:
        return [int(bound) for bound in bounds if type(bound) is int or bound.is_integer()]
    return [float(bound) for bound in bounds]


def probe_inputs(example_test, entry_point, limit=32, *, boundaries=False):
    tree = ast.parse(example_test)
    known, options = set(), {}
    for node in ast.walk(tree):
        if (not isinstance(node, ast.Call) or not isinstance(node.func, ast.Name)
                or node.func.id != entry_point or not node.args or node.keywords):
            continue
        try:
            args = [ast.literal_eval(arg) for arg in node.args]
        except (ValueError, SyntaxError):
            continue
        known.add(repr(args))
        for i, value in enumerate(args):
            values = nearby(value)
            if boundaries:
                values = [*boundary_values(args, i), *values]
            for other in values:
                option = [*args[:i], other, *args[i + 1:]]
                options.setdefault(repr(option), option)
    return [option for key, option in options.items() if key not in known][:limit]


class Judge:
    def __init__(self, runtime):
        import wasmtime

        self.api = wasmtime
        self.library = str(runtime / "lib")
        config = wasmtime.Config()
        config.consume_fuel = True
        self.engine = wasmtime.Engine(config)
        self.module = wasmtime.Module.from_file(self.engine, runtime / "python.wasm")
        self.linker = wasmtime.Linker(self.engine)
        self.linker.define_wasi()

    def run(self, source, check, *, stdout=None):
        api = self.api
        context = api.WasiConfig()
        if stdout is not None:
            context.stdout_file = stdout
        script = "import random\nrandom.seed(0)\n" + source + "\n" + check
        context.argv = ["python", "-B", "-P", "-c", script]
        context.env = [("PYTHONHOME", "/python"), ("PYTHONHASHSEED", "0")]
        context.preopen_dir(self.library, "/python/lib", api.DirPerms.READ_ONLY, api.FilePerms.READ_ONLY)
        store = api.Store(self.engine)
        store.set_limits(memory_size=128 * 1024 * 1024, instances=1)
        store.set_fuel(1_500_000_000)
        store.set_wasi(context)
        try:
            self.linker.instantiate(store, self.module).exports(store)["_start"](store)
        except api.ExitTrap as exc:
            return exc.code == 0
        except api.Trap:
            return False
        return True

    def observe(self, source, entry_point, inputs):
        check = textwrap.dedent(f"""
            _probe_results = []
            for _probe_args in {inputs!r}:
                try:
                    _probe_value = repr({entry_point}(*_probe_args))
                    _probe_results.append(_probe_value if len(_probe_value) <= 120 else None)
                except Exception:
                    _probe_results.append(None)
            print(repr(_probe_results))
        """)
        with TemporaryDirectory() as work:
            out = Path(work) / "outputs.txt"
            if not self.run(source, check, stdout=out):
                return None
            with out.open("rb") as stream:
                captured = stream.read(16_385)
        if len(captured) > 16_384:
            return None
        try:
            observed = ast.literal_eval(captured.decode())
        except (ValueError, SyntaxError):
            return None
        if isinstance(observed, list) and len(observed) == len(inputs):
            return observed
        return None


def read_tasks(path, split):
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != DATA_SHA256:
        raise ValueError("unexpected HumanEvalFix Python data digest")
    for line in raw.splitlines():
        task = json.loads(line)
        key = hashlib.sha256(task["task_id"].encode()).digest()
        if key[0] % 2 == (split == "final"):
            yield task


def audit(judge, task, model=None, *, boundaries=False):
    prefix = task["prompt"]
    original = prefix + task["buggy_solution"]
    reference = prefix + task["canonical_solution"]
    public = textwrap.dedent(task["example_test"])
    hidden = task["test"]
    entry_point = task["entry_point"]
    if f"check({entry_point})" not in public:
        public += f"\ncheck({entry_point})\n"
    if not judge.run(reference, public) or not judge.run(reference, hidden) or judge.run(original, hidden):
        return {"status": "fixture-error"}
    started = time.monotonic()
    if judge.run(original, public):
        return {"status": "no-public-failure"}
    variants = list(mutations(original, len(prefix.splitlines())))
    survivors = [variant for variant in variants if judge.run(variant, public)]
    preparation = time.monotonic() - started
    correct = [judge.run(variant, hidden) for variant in survivors]
    row = {"status": "enumerated", "variants": len(variants), "survivors": len(survivors),
           "hidden_passes": sum(correct), "seconds": time.monotonic() - started}
    if model is not None and 2 <= len(survivors) <= 8:
        row["arms"] = compare_choices(judge, model, task, original, public, survivors,
                                      preparation, boundaries=boundaries)
    return row


def compare_choices(judge, model, task, original, public, survivors, preparation, *, boundaries):
    entry_point = task["entry_point"]
    variant_keys = [str(i + 1) for i in range(len(survivors))]
    original_lines = ast.unparse(ast.parse(original)).splitlines()
    diffs = ["\n".join(difflib.unified_diff(original_lines, variant.splitlines(), n=1, lineterm=""))
             for variant in survivors]
    options = "\n\n".join(f"Option {key}\n{change}" for key, change in zip(variant_keys, diffs))
    edit_request = ("Choose one patch that fixes the behavior in the function specification. "
                    "Return its option number in the JSON string field choice.\n\n"
                    + original + "\n\n" + options)

    def ask(prompt, keys):
        schema = {"type": "object", "properties": {"choice": {"type": "string", "enum": keys}},
                  "required": ["choice"], "additionalProperties": False}
        reply, inputs, cached, outputs, seconds = model.call(prompt, schema, max_tokens=40)
        return _object_answer(reply).get("choice"), inputs - cached + outputs, seconds

    def checked(index):
        return judge.run(survivors[index], task["test"])

    started = time.monotonic()
    inputs = probe_inputs(public, entry_point, boundaries=boundaries)
    observations = [judge.observe(variant, entry_point, inputs) for variant in survivors] if inputs else []
    candidates = []
    if observations and all(observations):
        candidates = [(i, outputs) for i, outputs in enumerate(zip(*observations))
                      if all(isinstance(value, str) for value in outputs)]
    chosen = min(candidates, key=lambda x: probe_partition(x[1]), default=None)
    probe_seconds = time.monotonic() - started
    result = {"test-only": {"passed": checked(0), "tokens": 0, "calls": 0, "seconds": preparation}}
    selected, tokens, seconds = ask(edit_request, variant_keys)
    result["edit-choice"] = {"passed": selected in variant_keys and checked(int(selected) - 1),
                             "tokens": tokens, "calls": 1, "seconds": preparation + seconds}
    if chosen is None or probe_partition(chosen[1])[0] == len(survivors):
        result["probe"] = {**result["edit-choice"], "seconds": preparation + probe_seconds + seconds,
                           "fallback": True, "reason": "no-observations" if chosen is None else "no-split"}
        return result
    i, outcomes = chosen
    answers = sorted(set(outcomes))
    keys = [str(j + 1) for j in range(len(answers))]
    call = f"{entry_point}(" + ", ".join(map(repr, inputs[i])) + ")"
    request = ("Choose the expected result for this call using the function specification. "
               "Return its option number in the JSON string field choice.\n\n"
               + task["prompt"] + "\nCall: " + call + "\n"
               + "\n".join(f"{key}. {answer}" for key, answer in zip(keys, answers)))
    selection = keys
    if boundaries:
        request += "\nIf the input violates the documented conditions, choose outside."
        selection = [*keys, "outside"]
    answer, probe_tokens, elapsed = ask(request, selection)
    matches = [j for j, observed in enumerate(outcomes)
               if answer in keys and observed == answers[int(answer) - 1]]
    if len(matches) == 1:
        result["probe"] = {"passed": checked(matches[0]), "tokens": probe_tokens, "calls": 1,
                           "seconds": preparation + probe_seconds + elapsed, "fallback": False}
    else:
        result["probe"] = {**result["edit-choice"], "tokens": tokens + probe_tokens, "calls": 2,
                           "seconds": preparation + probe_seconds + seconds + elapsed, "fallback": True,
                           "reason": "outside-domain" if answer == "outside" else "unresolved-choice"}
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("data", type=Path)
    parser.add_argument("--runtime", required=True, type=Path)
    parser.add_argument("--split", choices=("dev", "final"), default="dev")
    parser.add_argument("--limit", type=int, default=12)
    parser.add_argument("--port", type=int, help="include model patch and probe selection")
    parser.add_argument("--boundaries", action="store_true", help="include simple cross-argument boundaries")
    args = parser.parse_args()
    judge = Judge(args.runtime)
    model = LocalModel(args.port) if args.port is not None else None
    if not judge.run("assert True", "") or judge.run("assert False", ""):
        raise RuntimeError("reference judge failed its startup checks")
    if model is not None and judge.observe("def sample(x): return x + 1", "sample", [[2]]) != ["3"]:
        raise RuntimeError("reference judge could not capture a test observation")
    for index, task in enumerate(read_tasks(args.data, args.split), 1):
        if index > args.limit:
            break
        row = audit(judge, task, model, boundaries=args.boundaries)
        print(json.dumps({"block": f"repair-probe-{index}", "bug": task["bug_type"], **row}), flush=True)


if __name__ == "__main__":
    main()
