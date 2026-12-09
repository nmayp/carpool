"""Compare context layouts on the existing pinned Carpool literal-repair fixtures."""
from __future__ import annotations

import argparse
import ast
from collections import Counter
import json
import math
from pathlib import Path
import tempfile
import time

from bench.suite.dev_edits import REPAIRS, EditSession
from carpool.types import Source, Task

from .shared_context import LocalModel, _answer_schema, _object_answer, render


MANIFEST_DIR = Path(__file__).resolve().parents[1] / "suite" / "data"
OBJECTIVE = (
    "Each numbered task is an independent single-literal Python repair. "
    "Infer the correct replacement literal from the requested behavior and supplied code. "
    "Return a JSON object mapping task numbers to strings containing only their replacement Python literals. "
    "For example, the string \"False\" means the boolean literal False."
)
TYPED_OBJECTIVE = (
    "Each numbered task is an independent single-literal Python repair. "
    "Infer the correct replacement from the requested behavior and supplied code. "
    "Return a JSON object mapping task numbers to the requested scalar values. "
    "Use JSON booleans, numbers, and strings according to the response schema."
)
SCALAR_TYPES = {bool: "boolean", int: "integer", float: "number", str: "string"}


def prepare(manifest, root, work):
    data = json.loads(manifest.read_text())
    commit = data["repositories"]["carpool"]["commit"]
    specs = [spec for spec in data["tasks"] if spec["repo"] == "carpool" and spec.get("repair") in REPAIRS]
    items, sessions = [], {}
    for i, spec in enumerate(specs, 1):
        key = str(i)
        session = EditSession(REPAIRS[spec["repair"]], root, commit, work / key)
        lines = session.read().splitlines()
        # The edit window is benchmark input in every arm. It contains the same
        # neighborhood and the same header regardless of the optimizer.
        chunks = ["\n".join(lines[:20])]
        for offset in (-12, 0, 12):
            start = max(20, session.index + offset - 6)
            stop = min(len(lines), session.index + offset + 6)
            if start < stop:
                chunks.append("\n".join(lines[start:stop]))
        # Provide the repair location as part of this restricted benchmark.
        question = f"{spec['prompt']} The literal to repair is on line {session.index + 1}."
        items.append((Task(key, question, [Source(key, "\n\n".join(chunks))]), chunks))
        sessions[key] = session
    return items, sessions


def small_view(items, sessions):
    views = []
    for task, _ in items:
        session = sessions[task.id]
        lines = session.read().splitlines()
        fragment = "\n".join(lines[max(0, session.index - 4):session.index + 5])
        views.append((task, [fragment]))
    return views


def _typed_schema(ids, types):
    return {"type": "object", "properties": {key: {"type": SCALAR_TYPES[types[key]]} for key in ids},
            "required": ids, "additionalProperties": False}


def _literal(value, expected):
    if expected is float and type(value) in (int, float):
        try:
            number = float(value)
        except OverflowError:
            return None
        return repr(number) if math.isfinite(number) else None
    return repr(value) if type(value) is expected else None


def run(model, arm, items, sessions, *, typed=False):
    start_time = time.monotonic()
    totals = Counter()
    accepted = []
    types = {key: type(ast.literal_eval(session.repair.regression)) for key, session in sessions.items()} if typed else {}
    objective = TYPED_OBJECTIVE if typed else OBJECTIVE

    def attempt(selected, layout):
        ids = [task.id for task, _ in selected]
        response, inputs, cached, outputs, seconds = model.call(
            render(layout, selected, True, objective), _typed_schema(ids, types) if typed else _answer_schema(ids),
        )
        totals.update(input=inputs, cached=cached, output=outputs, calls=1, model_seconds=seconds)
        answers = _object_answer(response)
        for key in ids:
            session = sessions[key]
            value = answers.get(key)
            replacement = _literal(value, types[key]) if typed else value
            if session.edit({"line": session.index + 1, "file_path": session.repair.path,
                             "replacement": replacement}):
                totals.update(valid_edits=1)
                if session.test():
                    accepted.append(key)
            else:
                totals.update(rejected_edits=1)

    if arm != "individual":
        view = small_view(items, sessions) if arm == "sliced" else items
        attempt(view, "dedup" if arm == "sliced" else arm)
        totals.update(first_pass_accepted=len(accepted), retries=len(items) - len(accepted))
    for item in items:
        if item[0].id not in accepted:
            attempt([item], "grouped")
    return {**totals, "seconds": time.monotonic() - start_time, "accepted": accepted}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(".").resolve())
    parser.add_argument("--port", type=int, default=19092)
    parser.add_argument("--split", choices=("dev", "final"), default="dev")
    parser.add_argument("--check-fixtures", action="store_true")
    parser.add_argument("--typed", action="store_true", help="constrain the scalar type in every arm")
    parser.add_argument("--arms", nargs="+", choices=("individual", "grouped", "dedup", "guarded", "sliced"),
                        default=("individual", "grouped", "dedup", "guarded", "sliced"))
    args = parser.parse_args()
    file = "dev-repairs.json" if args.split == "dev" else "dev-repairs-holdout.json"
    manifest = MANIFEST_DIR / file
    for arm in args.arms:
        with tempfile.TemporaryDirectory() as work:
            items, sessions = prepare(manifest, args.root, Path(work))
            if args.check_fixtures:
                for session in sessions.values():
                    assert not session.test(), "the planted defect did not fail"
                    assert session.edit({"line": session.index + 1, "file_path": session.repair.path,
                                         "replacement": session.repair.value})
                    assert session.test(), "restoring the reference did not pass"
                print(f"{len(items)} fixture checks validated")
                return
            row = run(LocalModel(args.port), arm, items, sessions, typed=args.typed)
            print(json.dumps({"block": "repair-1", "layout": "repair", "arm": arm, **row}), flush=True)


if __name__ == "__main__":
    main()
